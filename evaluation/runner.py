"""Run one student turn against the existing instrumented research driver."""

import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field

from app.features.chat.conversations import Conversations, Receipt
from app.research.memory.notes import PositiveID
from app.research.question import Language

from .schemas import EvaluationCase, EvaluationRun, Text

OWNER = 'evaluation'
Driver = Callable[..., Awaitable[dict]]


class Settings(BaseModel):
	model_config = ConfigDict(extra='forbid', frozen=True)
	build: Text
	model: Text
	steps: PositiveID = Field(default=8, le=100)
	timeout_seconds: PositiveID = 210
	mixed_language: Language = 'ko'


def record(case: EvaluationCase, turn: int, receipt: Receipt, config: Settings, started: datetime, report: dict) -> EvaluationRun:
	run = EvaluationRun.model_validate(
		{
			**report,
			'build': config.build,
			'turn': turn,
			'started_at': started,
			'conversation_id': receipt.conversation_id,
			'message_id': receipt.message_id,
			'run_id': receipt.run_id,
		}
	)
	run.check_case(case)
	if (run.model, run.step_limit, run.timeout_seconds) != (config.model, config.steps, config.timeout_seconds):
		raise ValueError('Recorded model or limits differ from the evaluation settings.')
	return run


def failure(
	case: EvaluationCase, turn: int, receipt: Receipt, config: Settings, started: datetime, result: dict
) -> EvaluationRun:
	return record(
		case,
		turn,
		receipt,
		config,
		started,
		{
			'case': case.id,
			'model': config.model,
			'question': case.student_message(turn),
			'step_limit': config.steps,
			'timeout_seconds': config.timeout_seconds,
			'result': result,
		},
	)


async def run_turn(
	chat: Conversations, receipt: Receipt, case: EvaluationCase, turn: int, config: Settings, driver: Driver
) -> EvaluationRun:
	"""The caller persists the result before submitting another message in this conversation."""
	if not receipt.created or chat.run(OWNER, receipt.run_id)['status'] != 'queued':
		raise ValueError('Only newly queued turns can start research.')
	text = case.student_message(turn)
	language: Language = config.mixed_language if case.language == 'mixed' else 'en' if case.language == 'en' else 'ko'
	question = chat.question(OWNER, receipt, text, language)
	chat.start(receipt.run_id)
	started = datetime.now(timezone.utc)
	start = time.monotonic()
	try:
		# An arbitrary case ID must never activate the old "empty" search simulation.
		report = await driver(
			case.id, question=question, steps=config.steps, timeout=config.timeout_seconds, simulate_empty=False
		)
		return record(case, turn, receipt, config, started, report)
	except Exception as error:
		# Avoid writing raw provider exceptions (which can contain credentials) to shareable results.
		return failure(
			case,
			turn,
			receipt,
			config,
			started,
			{
				'type': 'error',
				'message': type(error).__name__,
				'seconds': round(time.monotonic() - start, 3),
			},
		)
