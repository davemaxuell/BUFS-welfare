"""Commit the trace together with its reply, then publish an inspector-readable JSON copy."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

from app.features.chat.conversations import Conversations, Receipt

from .runner import OWNER, Settings, failure
from .schemas import EvaluationCase, EvaluationRun


def write_json(path: Path, data: object) -> None:
	path.parent.mkdir(parents=True, exist_ok=True)
	raw = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + '\n'
	stream = NamedTemporaryFile(mode='w', dir=path.parent, encoding='utf-8', delete=False)
	tmp = Path(stream.name)
	try:
		with stream:
			stream.write(raw)
			stream.flush()
			os.fsync(stream.fileno())
		tmp.replace(path)
	finally:
		tmp.unlink(missing_ok=True)


def commit(chat: Conversations, run: EvaluationRun) -> None:
	# This connection belongs only to an evaluation. Conversations.question selects
	# the previous answer and decision, never the stored trace.
	fields = run.model_dump(mode='json', exclude_none=True)
	result = fields.pop('result')
	if not chat.finish(run.run_id, {**result, 'evaluation': fields}):
		raise ValueError('Cannot overwrite a finished evaluation turn.')


def recover(chat: Conversations, receipt: Receipt, case: EvaluationCase, turn: int, config: Settings) -> EvaluationRun:
	row = chat.run(OWNER, receipt.run_id)
	if not row['result']:
		raise ValueError('This evaluation turn is still running.')
	result = json.loads(row['result'])
	fields = result.pop('evaluation', None)
	if fields is None:
		# On reopening SQLite, Conversations marks in-flight turns interrupted.
		# There is no trustworthy provider usage or elapsed time after a crash.
		if result['type'] != 'interrupted':
			raise ValueError('Saved turn is missing its evaluation trace.')
		started = datetime.fromtimestamp(row['started_at'] or row['created_at'], tz=timezone.utc)
		return failure(case, turn, receipt, config, started, {'type': 'interrupted'})
	run = EvaluationRun.model_validate({**fields, 'result': result})
	run.check_case(case)
	if run.run_id != receipt.run_id or run.turn != turn or run.build != config.build:
		raise ValueError('Saved evaluation belongs to a different run.')
	return run


def export(folder: Path, run: EvaluationRun) -> Path:
	path = folder / 'runs' / f'{UUID(run.run_id)}.json'
	write_json(path, run.model_dump(mode='json', exclude_none=True))
	return path
