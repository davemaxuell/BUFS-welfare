"""Per-turn accounting at the model boundary. Only numeric receipts leave this module."""

import asyncio
import math
import time
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, PositiveFloat, PositiveInt
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model, ModelRequestParameters
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings
from pydantic_ai.usage import RequestUsage

from app.core.ai.gemini_pictures import for_gemini
from app.core.ai.model import FLASH, Band, price_band
from app.core.ai.usage import Charges
from app.core.spending import payer

ROADMAP_SECONDS = 360  # three teams and a plan take longer than an answer
DEFAULT_STEPS = 30
STEPS_LIMIT = 100

Stage = Literal['goal', 'research', 'vision']
Limit = Literal['time', 'tokens', 'cost', 'usage_unknown', 'steps']
COUNTERS = ('input', 'cache_read', 'output')


class RunLimits(BaseModel):
	"""Server-owned settings. A request already in progress can exceed a usage threshold."""

	model_config = ConfigDict(frozen=True, strict=True, extra='forbid', allow_inf_nan=False)
	max_seconds: PositiveFloat | None = 210
	max_tokens: PositiveInt | None = None
	max_usd: PositiveFloat | None = None

	def with_time_for(self, seconds: float) -> Self:
		"""At least this long. Without a time limit there is none afterwards either."""
		return self.model_copy(update={'max_seconds': self.max_seconds and max(self.max_seconds, seconds)})


@dataclass(frozen=True)
class UsageUpdate:
	data: dict


class LimitReached(Exception):
	"""Stop before starting more work. Browser Use may convert this into an error result."""

	def __init__(self, reason: Limit):
		super().__init__(reason)
		self.reason: Limit = reason


def counts(usage: RequestUsage) -> dict[str, int]:
	return dict(input=usage.input_tokens, cache_read=usage.cache_read_tokens, output=usage.output_tokens)


def token_count(tokens: dict[str, int]) -> int:
	# Provider input already includes cached input.
	return tokens['input'] + tokens['output']


class RunMeter:
	"""Shared by goal extraction, the research team, the browser agent (including summaries) and the image reader."""

	def __init__(
		self,
		limits: RunLimits,
		max_steps: int,
		publish: Callable[[UsageUpdate], None],
		*,
		clock: Callable[[], float] = time.monotonic,
	):
		self.limits = limits
		self.max_steps = max_steps
		self.publish = publish
		self.clock = clock
		self.start = clock()
		self.stages = {stage: dict(input=0, cache_read=0, output=0, requests=0) for stage in ('goal', 'research', 'vision')}
		self.steps = 0
		self.pending = 0
		self.incomplete = False
		self.last_research: dict[str, int] | None = None
		self.last_cost = 0.0
		self.charges = Charges()
		self.jobs: dict[str, dict[str, float]] = {}
		self.final_reason: Limit | None = None
		# Kept from the start, because the browser agent can start tasks that do not know the student any more.
		self.payer = payer()
		# A spend-limited run checks the receipt of one call before admitting another, even for concurrent images.
		self.gate = asyncio.Lock() if limits.max_tokens is not None or limits.max_usd is not None else None

	@property
	def seconds(self) -> float:
		return max(0.0, self.clock() - self.start)

	@property
	def tokens(self) -> dict[str, int]:
		return {k: sum(stage[k] for stage in self.stages.values()) for k in COUNTERS}

	def remaining(self) -> dict[str, float]:
		left = {}
		if self.limits.max_seconds is not None:
			left['time'] = self.limits.max_seconds - self.seconds
		if self.limits.max_tokens is not None:
			left['tokens'] = self.limits.max_tokens - token_count(self.tokens)
		if self.limits.max_usd is not None:
			left['cost'] = self.limits.max_usd - self.charges.usd
		return left

	def research_seconds(self) -> float:
		"""Time left before the last 30 seconds, which are kept for the reply."""
		seconds = self.limits.max_seconds
		return math.inf if seconds is None else seconds - self.seconds - min(30, seconds / 2)

	def reached(self) -> Limit | None:
		if self.incomplete and self.gate is not None:
			return 'usage_unknown'
		left = self.remaining()
		for key in ('time', 'tokens', 'cost'):
			if key in left and left[key] <= 0:
				return key
		return None

	def check(self) -> None:
		if reason := self.reached():
			raise LimitReached(reason)

	def reserve(self) -> Limit | None:
		"""Could another research turn and a delivery both fit? Use the most recent browser receipt."""
		if self.steps >= self.max_steps:
			return 'steps'
		left = self.remaining()
		if self.research_seconds() <= 0:
			return 'time'
		if self.last_research:
			if 'tokens' in left and left['tokens'] <= 2 * token_count(self.last_research):
				return 'tokens'
			if 'cost' in left and left['cost'] <= 2 * self.last_cost:
				return 'cost'
		return None

	def guidance(self) -> str:
		"""Transient context for the current agent request only."""
		left = self.remaining()
		items = []
		if 'time' in left:
			items.append(f'{left["time"]:.0f}s')
		if 'tokens' in left:
			items.append(f'{left["tokens"]} tokens')
		if 'cost' in left:
			items.append(f'USD {left["cost"]:.5f}')
		return 'Remaining for this turn (estimated): ' + ', '.join(items) if items else ''

	def snapshot(self) -> dict:
		tokens = self.tokens
		return {
			'seconds': round(self.seconds, 1),
			'steps': self.steps,
			'max_steps': self.max_steps,
			'tokens': tokens,
			'cost_usd': self.charges.usd,
			'model_usage': {name: dict(row) for name, row in self.jobs.items()},
			'requests': sum(s['requests'] for s in self.stages.values()),
			'in_flight': self.pending,
			'usage_incomplete': self.incomplete,
			'stages': {name: dict(s) for name, s in self.stages.items()},
			'limits': self.limits.model_dump(exclude_none=True),
			'limit_reason': self.reached() or self.final_reason,
		}

	def emit(self):
		self.publish(UsageUpdate(self.snapshot()))

	def totals(self, browser_usage: dict | None = None, vision: dict | None = None, *, band: Band = 'gemini-helium') -> dict:
		"""Use end-of-run counters only for adapters which did not issue observable model requests."""
		for stage, usage in (('research', browser_usage), ('vision', vision)):
			if usage and not self.stages[stage]['requests']:
				self.stages[stage].update({k: usage.get(k, 0) for k in COUNTERS})
		# Aggregates from legacy adapters have no individual receipts. Recomputing totals must be idempotent.
		total = Charges()
		total.fees = self.charges.fees
		for billed, amounts in self.charges.bands.items():
			total.add(billed, amounts)
		for stage in self.stages.values():
			if not stage['requests']:
				total.add(band, stage)
		tokens = self.tokens
		images = {key: self.stages['vision'][key] for key in COUNTERS}
		return {
			'tokens': tokens,
			'cost_usd': total.usd,
			'seconds': round(self.seconds, 1),
			**({'vision_tokens': images} if any(images.values()) else {}),
			**({'usage_incomplete': True} if self.incomplete or self.pending else {}),
		}

	def _row(self, name: str) -> dict[str, float]:
		row = self.jobs.setdefault(name, dict(requests=0, input=0, cache_read=0, output=0, cost_usd=0.0))
		row['requests'] += 1
		return row

	def fee(self, job: str, usd: float):
		"""One request to a service that charges for each and not by tokens, such as the web search."""
		self._row(job)['cost_usd'] += usd
		self.charges.fees += usd
		if self.payer:
			self.payer.pay(usd)
		self.emit()

	def receipt(self, stage: Stage, reply: ModelResponse | None, band: Band = 'gemini-helium', job: str = ''):
		self.pending -= 1
		row = self._row(f'{job or stage}/{band}')
		reported = counts(reply.usage) if reply is not None and reply.usage else None
		if (
			not reported
			or not (0 <= reported['cache_read'] <= reported['input'])
			or reported['output'] < 0
			or not token_count(reported)
		):
			self.incomplete = True
		else:
			for key in COUNTERS:
				self.stages[stage][key] += reported[key]
				row[key] += reported[key]
			cost = self.charges.add(band, reported)
			row['cost_usd'] += cost
			if stage == 'research':
				self.last_research = reported
				self.last_cost = cost
			if self.payer:
				self.payer.pay(cost)
		self.emit()


class MeteredModel(WrapperModel):
	"""Observe the original request, including retries made by the goal and vision agents."""

	def __init__(self, model: Model, meter: RunMeter | None, stage: Stage, job: str = ''):
		super().__init__(model)
		self.meter = meter
		self.stage: Stage = stage
		self.job = job

	async def request(
		self, messages: list[ModelMessage], model_settings: ModelSettings | None, model_request_parameters: ModelRequestParameters
	) -> ModelResponse:
		# The goal agent and Browser Use supply a generic thinking level. Flash has an explicit effort for each role.
		if self.model_name == FLASH and model_settings and 'thinking' in model_settings:
			model_settings = model_settings.copy()
			model_settings.pop('thinking')
		if self.model_name != FLASH:
			messages = for_gemini(messages)
		meter = self.meter
		if meter is None:
			return await self.wrapped.request(messages, model_settings, model_request_parameters)
		async with meter.gate or nullcontext():
			meter.check()
			if meter.gate is not None:
				# Do not let the provider SDK retry outside the shared admission check.
				model_settings = {**(model_settings or {}), 'max_retries': 0}
			meter.stages[self.stage]['requests'] += 1
			meter.pending += 1
			meter.emit()
			reply = None
			band = price_band(self.model_name)
			try:
				reply = await self.wrapped.request(messages, model_settings, model_request_parameters)
				return reply
			except asyncio.CancelledError:
				if meter.payer:
					meter.payer.cut_off()
				raise
			finally:
				job = self.job
				if self.stage == 'research' and not job:
					action = any(tool.name == 'finish' for tool in model_request_parameters.output_tools)
					job = 'browser' if action else 'summary'
				meter.receipt(self.stage, reply, band, job)
