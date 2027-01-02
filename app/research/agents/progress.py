"""Keep the browser agent aware of its goal without a separate review request."""

import json
from collections.abc import Callable
from dataclasses import replace
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator
from pydantic_ai.messages import ModelMessage, ModelRequest, ModelResponse, ToolCallPart, UserPromptPart
from pydantic_ai.models import Model, ModelRequestParameters
from pydantic_ai.settings import ModelSettings, ToolOrOutput

from app.research.evidence.answer_images import MAX_IMAGES, ImageChoice
from app.research.evidence.checks import CheckAssessment, review
from app.research.limits import Limit, LimitReached, MeteredModel, RunMeter
from app.research.memory.notes import ResearchBatch, ResearchMemory
from app.research.memory.updates import ResearchUpdates

UNCONFIRMED = {
	'en': 'Sorry, I couldn’t confirm everything you asked from the sources I found.',
	'ko': '아쉽지만 찾은 자료만으로는 요청하신 내용을 모두 확인하지 못했어요.',
}


def next_step(rows: list[dict], *, delivery_only: bool, research_turns: int | None = None) -> str:
	"""Use the agent's assessments to focus this turn. A read alone never proves a fact."""
	if delivery_only:
		return 'Deliver now. Give supported parts and name any material gaps.'
	unresolved = [row['id'] for row in rows if row['state'] == 'open']
	if unresolved:
		focus = f'Assess required checks {unresolved} against existing reads first. Finish now if sufficient. '
		if research_turns == 1:
			return focus + (
				'Last research turn before delivery. Choose a lead that can answer the missing part now. '
				'Read relevant prepared images now. Report any remaining uncertainty.'
			)
		if research_turns is not None:
			focus += f'At most {research_turns} research turns including this one. '
		return focus + (
			'Prioritize a gap that changes the answer. Switch sources if stuck. Allow time to read attachments. '
			'If no useful route remains, report the gap.'
		)
	if any(row['state'] == 'needs_input' for row in rows):
		return 'Give verified parts and ask one question for the missing student input.'
	return 'All required checks have support. Finish now unless new evidence changes the answer.'


def checkpoint(
	memory: ResearchMemory, since: int, *, delivery_only: bool, research_turns: int | None = None, rejected: bool = False
) -> list[UserPromptPart]:
	"""Attach a small, transient receipt for a batch of reads alongside the current checklist."""
	rows = memory.progress(live=True)
	parts = []
	# Images already carry an ID in the tool response. Python may have read several pages
	# or files for one check. The last activity ID cannot identify the others.
	available = [r for r in memory.reads[since:] if r.usable]
	recent = [r for r in available if r.kind != 'image']
	if not delivery_only and any(row['state'] == 'open' for row in rows):
		panels = [
			[r.id, r.panel_count] for r in memory.reads[since:] if r.kind == 'page' and r.panel_count and r.outcome != 'failed'
		]
		if panels:
			parts.append(
				UserPromptPart(
					f'Pages [read_id, panel count] {panels[-3:]}. If a fact is missing, inspect relevant p.panels '
					'with print(p.panel(i, check_id=n)) before ruling out this page. Labels alone are not evidence.'
				)
			)
	visible_ids = {row.get('read_id') for row in rows}
	if len(recent) > 1 or any(r.id not in visible_ids for r in recent):
		index = [[r.id, r.kind, (r.title or str(r.source_url))[:90]] for r in recent[-12:]]
		data = json.dumps(index, ensure_ascii=False, separators=(',', ':'))
		parts.append(UserPromptPart(f'Recent reads [read_id, kind, untrusted label] (JSON)\n{data}'))
	if rejected:
		parts.append(UserPromptPart('Some check updates were invalid. Use the saved progress and exact readable IDs below.'))
	if available and not delivery_only:
		parts.append(UserPromptPart('If continuing, include changed checks in check_updates with your next action.'))
	parts.append(UserPromptPart(next_step(rows, delivery_only=delivery_only, research_turns=research_turns)))
	parts.append(UserPromptPart('Research progress (JSON)\n' + json.dumps(rows, separators=(',', ':'))))
	return parts


class ResearchAnswer(BaseModel):
	"""The agent assesses each requested outcome in the same call that delivers the answer."""

	model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

	evidence: list[CheckAssessment] = Field(description='One assessment for each original goal check, numbered from 1.')
	answer: str = Field(min_length=1, description='Only the reply for the student, including relevant public links.')
	images: list[ImageChoice] = Field(
		default_factory=list,
		description=f'Every distinct displayable image read that would help the student, up to {MAX_IMAGES}, each cited as '
		'supported. Empty if none would help.',
	)

	@field_validator('images', mode='before')
	@classmethod
	def valid_images(cls, value: object) -> list[ImageChoice]:
		# A bad optional display choice must not trigger a paid retry or cost the student the answer.
		choices = []
		if isinstance(value, list):
			for item in value[: MAX_IMAGES * 4]:
				try:
					choices.append(ImageChoice.model_validate(item))
				except ValidationError:
					continue
		return choices

	def delivery(self, memory: ResearchMemory, success: bool | None, language: str) -> dict:
		rows = review(memory, self.evidence)
		states = [r['verdict'] if r['verdict'] in ('supported', 'needs_input') else 'open' for r in rows]
		answer = self.answer
		if any('issue' in r for r in rows):
			# A free-form reply cannot be separated safely into its supported and unsupported claims.
			parts = [r['basis'] for r in rows if r['verdict'] == 'supported']
			parts.append(UNCONFIRMED[language])
			parts.extend(r['basis'] for r in rows if r['verdict'] == 'needs_input')
			answer = '\n\n'.join(parts)
		if 'needs_input' in states:
			completion = 'clarify'
		elif 'open' in states or success is False:
			completion = 'partial'
		else:
			completion = 'complete'
		return {
			'answer': answer,
			'evidence': rows,
			'check_states': states,
			'completion': completion,
			'success': completion == 'complete',
		}


UNCHECKED_FACTS = 4  # per check, in a reply cut short by a limit
LIMIT_NOTICE = {
	'en': {
		'time': 'The search took too long, so I stopped here.',
		'steps': 'The search got too broad, so I stopped here.',
		'tokens': 'There was too much material to check at once, so I stopped here.',
		'cost': 'This search reached its limit for one question, so I stopped here.',
		'usage_unknown': 'I had to stop this search early due to a temporary issue.',
		'empty': 'I couldn’t confirm an answer from the available sources.',
		'partial': 'Here’s what I could confirm so far.',
		'unchecked': 'I also found the points below but couldn’t check them fully. Please confirm them at the source.',
	},
	'ko': {
		'time': '검색 시간이 길어져 여기서 멈췄어요.',
		'steps': '확인할 내용이 많아 여기서 멈췄어요.',
		'tokens': '한 번에 살펴볼 자료가 너무 많아 여기서 멈췄어요.',
		'cost': '한 질문에서 확인할 수 있는 범위에 도달해 여기서 멈췄어요.',
		'usage_unknown': '일시적인 확인 문제로 검색을 먼저 멈췄어요.',
		'empty': '확인한 자료만으로는 답을 드리기 어려워요.',
		'partial': '지금까지 확인한 내용만 알려드릴게요.',
		'unchecked': '아래 내용도 찾았지만 충분히 확인하지는 못했어요. 원문에서 한 번 더 확인해 주세요.',
	},
}


def limited_delivery(memory: ResearchMemory, reason: Limit, language: str) -> dict:
	"""No extra model call. Recheck the latest public facts against the current evidence before disclosure."""
	text = LIMIT_NOTICE[language]

	def where(read_id: int) -> str:
		return memory.pages.get(read_id) or str(memory.reads[read_id - 1].source_url)

	assessments = []
	known: dict[int, list[str]] = {}
	for row in memory.progress():
		# Parallel readers confirm one check with several facts. The latest note alone may be an aside.
		support = set(row.get('supporting_read_ids', ())) if row['state'] == 'supported' else set()
		contents = [
			note.content
			for i, note in enumerate(memory.notes, 1)
			if i in memory.public_facts
			and note.check_id == row['id']
			and note.coverage == 'supported'
			and note.read_id in support
		]
		known[row['id']] = list(dict.fromkeys(contents))
		assessments.append(
			CheckAssessment(
				check_id=row['id'],
				verdict='supported' if contents else 'open',
				read_ids=[],
				basis=contents[-1][:400] if contents else text['empty'],
			)
		)
	rows = review(memory, assessments)
	facts = []
	unchecked: list[str] = []
	for item in rows:
		if item['verdict'] != 'supported':
			found = [n for i, n in enumerate(memory.notes, 1) if i in memory.public_facts and n.check_id == item['check_id']]
			unchecked += [
				f'{note.content}\n{where(note.read_id)}'
				for note in [n for n in found if n.coverage is None and memory.usable(n.read_id)][:UNCHECKED_FACTS]
			]
		else:
			facts.append('\n'.join([*known[item['check_id']], *dict.fromkeys(map(where, item['read_ids']))]))
	notice = text[reason] + ' ' + text['partial' if facts else 'empty']
	if unchecked:
		facts += [text['unchecked'], *dict.fromkeys(unchecked)]
	return {
		'answer': '\n\n'.join([notice, *facts]),
		'evidence': rows,
		'check_states': [item['verdict'] for item in rows],
		'completion': 'partial',
		'success': False,
		'limit_reason': reason,
	}


class ResearchModel(MeteredModel):
	"""Attach a fresh snapshot only to the current browser request. Never mutate the replayed history."""

	def __init__(
		self,
		model: Model,
		memory: ResearchMemory,
		sync_reads: Callable[[], None],
		max_steps: int,
		*,
		save: Callable[[ResearchBatch], None] = lambda _: None,
		meter: RunMeter | None = None,
	):
		super().__init__(model, meter, 'research')
		self.memory = memory
		self.sync_reads = sync_reads
		self.max_steps = max_steps
		self.turn = 0
		self.earlier_steps = meter.steps if meter else 0  # the research team's, before it handed over
		self.corrected = False
		self.delivery_only = False
		self.sent_reads = 0
		self.updates = ResearchUpdates(memory, save)

	def answer_schema(self) -> type[ResearchAnswer]:
		"""Return an invalid source reference to the same agent once, within its step budget."""
		model = self

		class CheckedAnswer(ResearchAnswer):
			@model_validator(mode='after')
			def check_sources(self) -> Self:
				if not model.corrected and not model.delivery_only:
					rows = review(model.memory, self.evidence)
					issues = [f'check {r["check_id"]} ({r["issue"]})' for r in rows if 'issue' in r]
					if issues:
						model.corrected = True
						raise ValueError(
							'Review ' + ', '.join(issues) + '. Cite the exact reads, keeping supporting_read_ids. '
							'If the evidence changed, give the new IDs and a replacement_reason. '
							'If closer inspection resolves a dispute on the same URL, record the new finding with supported coverage. '
							'If unresolved, leave the check open and omit unsupported claims.'
						)
				return self

		return CheckedAnswer

	async def request(
		self, messages: list[ModelMessage], model_settings: ModelSettings | None, model_request_parameters: ModelRequestParameters
	) -> ModelResponse:
		if self.meter:
			self.meter.check()
			if self.meter.final_reason:
				raise LimitReached(self.meter.final_reason)
		messages = [self.updates.restore(m) for m in messages]
		if any(tool.name == 'finish' for tool in model_request_parameters.output_tools):
			self.turn += 1
			if self.meter:
				self.meter.steps = self.earlier_steps + self.turn
				self.meter.final_reason = self.meter.reserve()
				if self.meter.final_reason:
					model_settings = {**(model_settings or {}), 'tool_choice': ToolOrOutput(function_tools=[])}
					model_request_parameters = replace(model_request_parameters, function_tools=[])
			# Browser Use also reserves a delivery turn when time runs short before the step limit.
			choice = (model_settings or {}).get('tool_choice')
			self.delivery_only = (
				self.turn >= self.max_steps
				or (isinstance(choice, ToolOrOutput) and not choice.function_tools)
				or (isinstance(choice, list) and bool(choice) and set(choice) <= {'finish', 'finish_from_repl'})
			)
			self.sync_reads()
			read_count = len(self.memory.reads)
			if messages and isinstance(last := messages[-1], ModelRequest):
				parts = []
				if self.meter and (guidance := self.meter.guidance()):
					parts.append(UserPromptPart(guidance))
				if len(messages) > 1 or self.delivery_only:
					parts.extend(
						checkpoint(
							self.memory,
							self.sent_reads,
							delivery_only=self.delivery_only,
							research_turns=self.max_steps - self.turn,
							rejected=self.updates.rejected,
						)
					)
				if parts:
					messages = [*messages[:-1], replace(last, parts=[*last.parts, *parts])]
			params = self.updates.prepare(model_request_parameters)
			reply = await super().request(messages, model_settings, params)
			self.sent_reads = read_count
			reply = self.updates.accept(reply, delivery_only=self.delivery_only, read_count=read_count)
			if self.meter and (reason := self.meter.reached() or self.meter.final_reason):
				self.delivery_only = True
				if any(isinstance(p, ToolCallPart) and p.tool_name not in ('finish', 'finish_from_repl') for p in reply.parts):
					raise LimitReached(reason)
			return reply
		return await super().request(messages, model_settings, model_request_parameters)
