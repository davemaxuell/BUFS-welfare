import asyncio
import json
from contextlib import closing

import pytest

from app.core.ai.model import MODEL
from app.core.database import connect
from app.features.chat.conversations import Conversations
from app.research import run as research_run
from app.research.agents.goals import Goal
from app.research.memory.notes import SourceRead
from evaluation import search
from evaluation.loader import load_cases
from evaluation.recorder import commit, export, recover
from evaluation.runner import OWNER, Settings, run_turn
from evaluation.schemas import EvaluationRun


def test_crash_after_commit_and_before_export(tmp_path, monkeypatch):
	case = load_cases()[0]
	config = Settings(model=MODEL, build='offline')

	async def broken(question, limit, capture, *, scope_check, limits):
		assert not scope_check
		capture(Goal(objective='Test', checks=['One?'], constraints=[], unknowns=[], plan=[]))
		capture(
			SourceRead.model_validate(
				dict(id=1, kind='page', check_id=1, source_url='https://campus.test/notice', detail='Read 1', outcome='read')
			)
		)
		raise RuntimeError('raw provider text')

	monkeypatch.setattr(research_run, 'drive', broken)

	async def drive(*args, **kwargs):
		return await search.evaluate(*args, record=True, **kwargs)

	path = tmp_path / 'recordings.sqlite'
	with closing(Conversations(connect(path))) as chat:
		receipt = chat.submit(OWNER, 'msg', None, case.student_message(1), config.steps)
		run = asyncio.run(run_turn(chat, receipt, case, 1, config, drive))
		assert len(run.reads) == 1 and run.result.type == 'error' and run.result.message == 'RuntimeError'
		assert run.prompts and 'goal_template' in run.prompts
		commit(chat, run)
		with pytest.raises(ValueError, match='overwrite'):
			commit(chat, run)
	with closing(Conversations(connect(path))) as chat:
		prior = chat.submit(OWNER, 'msg', None, case.student_message(1), config.steps)
		restored = recover(chat, prior, case, 1, config)
		assert run == restored
		raw = export(tmp_path, restored).read_text(encoding='utf8')
		assert EvaluationRun.model_validate_json(raw) == run
		assert 'raw provider text' not in raw and 'review' not in json.loads(raw)
		assert case.evaluation_intent not in raw


def test_interrupted_charge_stays_unknown(tmp_path):
	case = load_cases()[0]
	config = Settings(model='test', build='test')
	path = tmp_path / 'recordings.sqlite'
	with closing(Conversations(connect(path))) as chat:
		receipt = chat.submit(OWNER, 'msg', None, case.student_message(1), config.steps)
		chat.start(receipt.run_id)
	with closing(Conversations(connect(path))) as chat:
		run = recover(chat, receipt, case, 1, config)
		assert run.result.type == 'interrupted'
		assert run.result.cost_usd is None and run.result.seconds is None
