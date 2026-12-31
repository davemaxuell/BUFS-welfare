import asyncio
import json
from contextlib import closing
from uuid import uuid4

import pytest

from app.core.database import connect
from app.features.chat.conversations import Conversations
from evaluation.loader import load_cases
from evaluation.runner import OWNER, Settings, run_turn

CONFIG = Settings(build='test', model='scripted', steps=6, timeout_seconds=18)


def test_all_student_turns_use_real_history_and_isolated_ids(tmp_path):
	calls = []

	async def driver(name, *, question, steps, timeout, simulate_empty):
		assert not simulate_empty
		calls.append(question)
		return dict(
			case=name,
			model='scripted',
			question=question.text,
			step_limit=steps,
			timeout_seconds=timeout,
			result=dict(
				type='done',
				status='completed',
				success=True,
				completion='complete',
				answer='Reply to ' + question.text,
				scope_checked=False,
			),
		)

	async def run():
		with closing(Conversations(connect(tmp_path / 'test.sqlite'))) as chat:
			for case in load_cases():
				parent = None
				history = []
				for turn, text in enumerate(case.messages, 1):
					receipt = chat.submit(OWNER, str(uuid4()), parent, text, CONFIG.steps)
					result = await run_turn(chat, receipt, case, turn, CONFIG, driver)
					assert result.run_id == receipt.run_id and result.turn == turn
					assert calls[-1].language == ('en' if case.language == 'en' else 'ko')
					assert json.loads(calls[-1].prompt()) == {'history': history, 'latest_user_message': text}
					assert case.evaluation_intent not in result.model_dump_json()
					assert chat.finish(receipt.run_id, result.result.model_dump(exclude_none=True))
					parent = receipt.message_id
					history.extend([dict(role='user', text=text), dict(role='assistant', text='Reply to ' + text)])

	assert asyncio.run(run()) is None
	assert len(calls) == 46


def test_a_reply_that_comes_with_an_offer_of_help_is_recorded(tmp_path):
	case = load_cases()[0]
	offered = {'offer': 'library', 'portal_only': True, 'wish': 'Renew a book'}

	async def driver(name, *, question, steps, timeout, simulate_empty):
		return dict(
			case=name,
			model='scripted',
			question=question.text,
			step_limit=steps,
			timeout_seconds=timeout,
			result=dict(type='done', status='completed', success=True, answer='The library card can do this.', **offered),
		)

	with closing(Conversations(connect(tmp_path / 'test.sqlite'))) as chat:
		receipt = chat.submit(OWNER, 'message', None, case.student_message(1), CONFIG.steps)
		result = asyncio.run(run_turn(chat, receipt, case, 1, CONFIG, driver)).result
	assert result.type == 'done' and result.model_dump(exclude_none=True).items() >= offered.items()


def test_failure_and_transport_retry_do_not_repeat_a_call(tmp_path):
	case = load_cases()[0].model_copy(update={'id': 'empty', 'language': 'mixed'})
	calls = []

	async def fail(name, **kwargs):
		calls.append((name, kwargs['question'].language, kwargs['simulate_empty']))
		raise RuntimeError('sensitive provider text')

	with closing(Conversations(connect(tmp_path / 'test.sqlite'))) as chat:
		config = CONFIG.model_copy(update={'mixed_language': 'en'})
		receipt = chat.submit(OWNER, 'message', None, case.student_message(1), config.steps)
		result = asyncio.run(run_turn(chat, receipt, case, 1, config, fail))
		assert result.result.type == 'error' and result.result.cost_usd is None
		assert 'sensitive' not in result.model_dump_json()
		retry = chat.submit(OWNER, 'message', None, case.student_message(1), config.steps)
		for old in (retry, receipt):
			with pytest.raises(ValueError, match='newly queued'):
				asyncio.run(run_turn(chat, old, case, 1, config, fail))
	assert calls == [('empty', 'en', False)]
