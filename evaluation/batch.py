"""Durable batches. The plan and chat database stay local. Only runs/*.json are inspector exports."""

from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Self
from uuid import uuid4

from pydantic import UUID4, BaseModel, ConfigDict, Field, PositiveFloat, model_validator

from app.core.database import connect
from app.features.chat.conversations import Conversations
from app.research.memory.notes import PositiveID

from .metrics import usage
from .recorder import commit, export, recover, write_json
from .runner import OWNER, Driver, Settings, run_turn
from .schemas import EvaluationCase, EvaluationRun

DATABASE = 'evaluation.sqlite3'


class Budget(BaseModel):
	model_config = ConfigDict(extra='forbid', frozen=True, allow_inf_nan=False)
	max_usd: PositiveFloat | None = None
	max_tokens: PositiveID | None = None


class Plan(BaseModel):
	model_config = ConfigDict(extra='forbid', frozen=True)
	config: Settings
	budget: Budget
	cases: tuple[EvaluationCase, ...] = Field(min_length=1)
	message_ids: tuple[UUID4, ...]

	@model_validator(mode='after')
	def check_ids(self) -> Self:
		if len({c.id for c in self.cases}) != len(self.cases):
			raise ValueError('Duplicate case ID in plan.')
		if len(set(self.message_ids)) != len(self.message_ids) or len(self.message_ids) != sum(
			len(c.messages) for c in self.cases
		):
			raise ValueError('Each planned turn needs one unique message ID.')
		return self


def create(folder: Path, cases: list[EvaluationCase], config: Settings, budget: Budget) -> Plan:
	plan = Plan(
		config=config, budget=budget, cases=tuple(cases), message_ids=tuple(uuid4() for case in cases for _ in case.messages)
	)
	folder.mkdir(parents=True, exist_ok=False)
	Conversations(connect(folder / DATABASE)).close()
	write_json(folder / 'plan.json', plan.model_dump(mode='json'))
	return plan


def load_plan(folder: Path) -> Plan:
	if not (folder / DATABASE).is_file():
		raise ValueError('Missing evaluation database. Cannot safely resume.')
	return Plan.model_validate_json((folder / 'plan.json').read_bytes())


def stop_reason(runs: list[EvaluationRun], budget: Budget) -> str | None:
	used = usage(runs)
	for cap, resource in ((budget.max_usd, 'cost'), (budget.max_tokens, 'token')):
		if cap is None:
			continue
		if used[f'unknown_{resource}_runs']:
			return 'unknown_' + resource
		if used['known_tokens' if resource == 'token' else 'known_cost_usd'] >= cap:
			return resource + '_limit'
	return None


async def execute(
	folder: Path,
	driver: Driver,
	*,
	max_turns: int | None = None,
	budget: Budget | None = None,
	on_record: Callable[[EvaluationRun], None] | None = None,
) -> dict:
	"""Check ceilings before each new call. Reopening never replays a started message."""
	if max_turns is not None and max_turns < 1:
		raise ValueError('max-turns must be positive.')
	plan = load_plan(folder)
	config = plan.config
	runs: list[EvaluationRun] = []
	skipped = []
	new = 0

	def status(reason=None):
		return dict(
			run=folder.name,
			build=config.build,
			recorded=len(runs),
			new_turns=new,
			failed=sum(r.result.status != 'completed' or r.result.type != 'done' for r in runs),
			skipped_followups=skipped,
			remaining=len(plan.message_ids) - len(runs) - len(skipped),
			pause_reason=reason,
			**usage(runs),
		)

	with closing(Conversations(connect(folder / DATABASE))) as chat:
		# The exclusive SQLite connection serializes two concurrent resume attempts.
		existing = {row[0] for row in chat.db.execute('SELECT message_id FROM turns WHERE owner=?', (OWNER,))}
		if not existing.issubset({str(i) for i in plan.message_ids}):
			raise ValueError('The plan and saved chat database disagree.')
		if budget is not None and budget != plan.budget:
			plan = plan.model_copy(update={'budget': budget})
			write_json(folder / 'plan.json', plan.model_dump(mode='json'))
		ids = iter(plan.message_ids)
		for case in plan.cases:
			parent = None
			failed = False
			for turn in range(1, len(case.messages) + 1):
				message_id = str(next(ids))
				if failed:
					skipped.append({'case': case.id, 'turn': turn})
					continue
				if message_id not in existing:
					if max_turns is not None and new >= max_turns:
						return status('turn_limit')
					if reason := stop_reason(runs, plan.budget):
						return status(reason)
				receipt = chat.submit(OWNER, message_id, parent, case.student_message(turn), config.steps)
				if receipt.created:
					run = await run_turn(chat, receipt, case, turn, config, driver)
					commit(chat, run)
					new += 1
				else:
					run = recover(chat, receipt, case, turn, config)
				export(folder, run)
				runs.append(run)
				if receipt.created and on_record:
					on_record(run)
				parent = message_id
				failed = run.result.type != 'done' or run.result.status != 'completed'
	return status()
