"""Exercise the real intake, driver, storage and replay paths without Chrome or paid model requests."""

import asyncio
import json
import os
from collections import OrderedDict
from types import SimpleNamespace
from typing import get_args
from uuid import uuid4

import pytest
from pydantic import ValidationError
from pydantic_ai.exceptions import ModelHTTPError
from starlette.testclient import TestClient

from app import config, main
from app.core import web_policy
from app.core.ai.model import estimate_cost
from app.core.database import connect
from app.features.chat.conversations import Conversations
from app.features.chat.runs import Runs
from app.research import run as research_run
from app.research.agents import goals
from app.research.agents.goals import Assessment, Goal, Reason
from app.research.agents.scope_replies import EXCLUSIONS, GREETING, MISUSE, UNAVAILABLE, is_misuse
from app.research.question import Question
from tests.support.research import (
	SHUTTLE,
	approved,
	fake_browser,
	offline,  # noqa: F401  (a fixture for every test here)
	reply,
)


def test_clarification_is_optional_and_stays_out_of_the_public_research_assignment():
	question = {'question': 'Which term?', 'choices': ['Spring', 'Fall', 'Fall']}
	goal = Goal.model_validate(SHUTTLE.model_dump() | {'clarification': question})
	assert goal.clarification.choices == ['Spring', 'Fall']
	assert 'clarification' in Goal.model_json_schema()['properties']
	assert 'Spring' not in goal.research_json() and 'clarification' not in goal.model_dump()
	for bad in ({}, {'question': ''}, {'question': 'Email me at test@example.com'}, {'question': 'Go to HTTPS://example.com'}):
		assert Goal.model_validate(SHUTTLE.model_dump() | {'clarification': bad}).clarification is None


@pytest.mark.asyncio
async def test_one_intake_question_can_pause_research_but_a_reply_or_retry_always_continues(monkeypatch):
	payload = json.loads(approved(SHUTTLE))
	question = {'question': 'Which route?', 'choices': ['Campus', 'Station']}
	payload['goal'].update(unknowns=['Route'], clarification=question)

	async def respond(messages, info):
		return reply(json.dumps(payload))

	browsed = fake_browser(monkeypatch, respond)
	events = []
	result = await research_run.drive(Question('How much is the shuttle?'), 4, events.append)
	assert result['completion'] == 'clarify' and result['answer'] == 'Which route?'
	assert result['clarification']['choices'] == question['choices'] and not browsed
	assert len(events) == 1 and result['steps'] == 0
	for follow_up in (Question('Campus', after_clarification=True), Question('How much is the shuttle?', retry=True)):
		assert (await research_run.drive(follow_up, 4, events.append))['completion'] == 'complete'
	payload['goal']['unknowns'] = []
	assert (await research_run.drive(Question('Campus shuttle?'), 4, events.append))['completion'] == 'complete'
	assert len(browsed) == 3


@pytest.mark.asyncio
@pytest.mark.parametrize('scope_check', [False, True])
async def test_only_required_outcomes_get_check_ids_and_can_hold_up_delivery(monkeypatch, scope_check):
	goal = SHUTTLE.model_copy(update={'optional_context': ['Where is the lost property office?']})
	calls = []

	async def respond(messages, info):
		calls.append(info.model_request_parameters.output_object.name)
		return reply(approved(goal) if scope_check else goal.model_dump_json())

	browsed = fake_browser(monkeypatch, respond)
	events = []
	result = await research_run.drive(Question('Shuttle fare and ID?'), 4, events.append, scope_check=scope_check)
	assert calls == ['Assessment' if scope_check else 'Goal']
	assert events == [goal] and goal.research_json() in browsed[0]['task']
	assert goal.optional_context[0] not in browsed[0]['task']
	assert browsed[0]['llm'].memory.checks == tuple(goal.checks)
	assert result['completion'] == 'complete' and result['check_states'] == ['supported', 'supported']
	assert [row['check_id'] for row in result['evidence']] == [1, 2]


def test_goals_saved_before_optional_context_still_validate():
	old = SHUTTLE.model_dump(exclude={'optional_context'})
	assert Goal.model_validate(old) == SHUTTLE
	with pytest.raises(ValidationError):
		Goal.model_validate({**old, 'checks': [], 'optional_context': SHUTTLE.checks})


@pytest.mark.asyncio
async def test_follow_up_can_promote_an_extra_to_a_required_question(monkeypatch):
	extra = 'When are uncollected parcels returned?'
	first = Goal(
		objective='Find the locker.', checks=['Where is it?'], constraints=[], unknowns=[], plan=[], optional_context=[extra]
	)
	second = Goal(objective='Check returns.', checks=[extra], constraints=[], unknowns=[], plan=[])
	replies = iter([first, second])

	async def respond(messages, info):
		return reply(next(replies).model_dump_json())

	browsed = fake_browser(monkeypatch, respond)
	question = Question('Where is the dorm parcel locker?')
	await research_run.drive(question, 4, lambda _: None, scope_check=False)
	follow_up = Question(extra, history=[{'role': 'user', 'text': question.text}])
	await research_run.drive(follow_up, 4, lambda _: None, scope_check=False)
	assert [call['llm'].memory.checks for call in browsed] == [('Where is it?',), (extra,)]
	assert follow_up.prompt() in browsed[1]['task']


def test_local_goal_only_then_restore_scope_checks(tmp_path, monkeypatch):
	requests = []

	async def respond(messages, info):
		output = info.model_request_parameters.output_object
		requests.append((output.name, messages[0].instructions))
		if output.name == 'Goal':
			assert output.json_schema == Goal.model_json_schema()
			assert goals.SCOPE_INSTRUCTIONS not in messages[0].instructions
			assert goals.GOAL_ONLY_INSTRUCTIONS in messages[0].instructions
			return reply(SHUTTLE.model_dump_json())
		return reply(approved(SHUTTLE))

	browsed = fake_browser(monkeypatch, respond)
	db = tmp_path / 'local.sqlite3'
	app = main.build_app(database=db, scope_check=False)
	app.state.keepers = ()
	first = {'message_id': str(uuid4()), 'task': 'Local test: shuttle fare and ID'}
	with TestClient(app, base_url='http://127.0.0.1') as client:
		client.get('/')
		token = client.cookies[web_policy.COOKIE]
		receipt = client.post('/api/messages', json=first).json()
		stream = client.get('/api/runs/' + receipt['run_id'] + '/events')
		events = [json.loads(line) for line in stream.text.splitlines()]
		assert events[-2] == {'type': 'goal', 'goal': SHUTTLE.model_dump()}
		result = events[-1]
		assert result['scope_checked'] is False and 'decision' not in result
		assert result['tokens'] == {'input': 150, 'cache_read': 15, 'output': 50}
		assert first['task'] in browsed[0]['task']
		assert 'KST' in browsed[0]['task']
		assert {'record_research', 'recall_research', 'bufs_sources', 'search_public', 'record_search'} <= {
			tool.name for tool in browsed[0]['tools'].functions
		}
		assert client.post('/api/messages', json=first).json() == receipt
		assert len(requests) == len(browsed) == 1

	# A server restart restores guarded defaults. Client data cannot select the development mode.
	app = main.build_app(database=db)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		client.cookies.set(web_policy.COOKIE, token)
		second = {'message_id': str(uuid4()), 'parent_id': first['message_id'], 'task': 'This semester?', 'scope_check': False}
		receipt = client.post('/api/messages', json=second).json()
		client.get('/api/runs/' + receipt['run_id'] + '/events')
		assert [name for name, _ in requests] == ['Goal', 'Assessment']
		assert goals.SCOPE_INSTRUCTIONS in requests[-1][1]
		assert first['task'] not in browsed[1]['task']


@pytest.mark.asyncio
async def test_unstructured_delivery_cannot_bypass_the_source_check(monkeypatch):
	async def respond(messages, info):
		return reply(SHUTTLE.model_dump_json())

	async def unstructured(self, max_steps):
		return SimpleNamespace(
			usage={},
			steps=1,
			success=True,
			status='completed',
			structured_output=None,
			final_result=lambda: 'Unsupported draft answer',
		)

	fake_browser(monkeypatch, respond)
	monkeypatch.setattr(research_run.Agent, 'run', unstructured)
	result = await research_run.drive(Question('셔틀 요금?', 'ko'), 3, lambda _: None, scope_check=False)
	assert result['answer'] == research_run.UNCONFIRMED['ko'] and 'Unsupported draft' not in str(result)
	assert result['check_states'] == ['open', 'open'] and result['completion'] == 'partial'
	assert not result['success']


@pytest.mark.asyncio
async def test_browser_worker_can_import_the_readers_from_its_own_workspace(tmp_path, monkeypatch):
	from browser_use.repl.session import Repl

	async def respond(messages, info):
		return reply(SHUTTLE.model_dump_json())

	fake_browser(monkeypatch, respond)
	previous = str(tmp_path / 'libraries')
	monkeypatch.setenv('PYTHONPATH', previous)
	for _ in range(2):
		await research_run.drive(Question('Shuttle fare?'), 5, lambda _: None, scope_check=False)
	worker = Repl(tmp_path)
	try:
		await worker.start()
		result = await worker.call('exec', 'import web_tools, document_reader; print("ready")', 45)
		assert result['error'] is None, result['error']
		assert result['output'].strip() == 'ready'
		hidden = await worker.call('exec', 'import app', 45)
		assert "No module named 'app'" in hidden['error'], hidden
		paths = os.environ['PYTHONPATH'].split(os.pathsep)
		assert previous in paths and paths.count(str(config.TOOLS)) == 1 and '' not in paths
	finally:
		await worker.close()


@pytest.mark.asyncio
async def test_goal_only_malformed_output_does_not_spend_tokens_on_a_retry(monkeypatch):
	async def respond(messages, info):
		return reply('invalid')

	fake_browser(monkeypatch, respond, allow_chrome=False)
	result = await research_run.drive(Question('셔틀'), 5, lambda _: None, scope_check=False)
	assert result['type'] == 'error'
	assert result['tokens'] == {'input': 100, 'cache_read': 5, 'output': 30}


def test_goal_before_browsing_and_corrected_follow_up(tmp_path, monkeypatch):
	first = {'message_id': str(uuid4()), 'task': 'How much is the shuttle, and do I need my student ID?', 'max_steps': 7}
	second = {'message_id': str(uuid4()), 'parent_id': first['message_id'], 'task': '교환학생 기준으로 요금만 알려줘.'}
	corrected = Goal(
		objective='교환학생의 셔틀버스 요금 확인',
		checks=['교환학생의 탑승 요금은 얼마인가요?'],
		constraints=['교환학생', '요금만'],
		unknowns=[],
		plan=[],
	)
	requests = []

	async def respond(messages, info):
		assert not info.function_tools and not info.output_tools
		assert info.model_request_parameters.output_mode == 'native'
		assert info.model_request_parameters.output_object.json_schema == Assessment.model_json_schema()
		assert len(messages) == 1 and 'KST' in messages[0].instructions
		requests.append(messages[0].parts[0].content)
		return reply(approved(SHUTTLE if len(requests) == 1 else corrected))

	browsed = fake_browser(monkeypatch, respond)
	app = main.build_app(database=tmp_path / 'chat.sqlite3')
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		client.get('/')
		receipt = client.post('/api/messages', json=first).json()
		stream = '/api/runs/' + receipt['run_id'] + '/events'
		events = [json.loads(line) for line in client.get(stream).text.splitlines()]
		assert events[-2] == {'type': 'goal', 'goal': SHUTTLE.model_dump()}
		assert events[-1]['decision'] == 'answer' and events[-1]['reason'] == 'in_scope'
		assert events[-1]['tokens'] == {'input': 150, 'cache_read': 15, 'output': 50}
		assert events[-1]['cost_usd'] == estimate_cost(events[-1]['tokens'])
		assert events[-1]['steps'] == 2 and browsed[0]['max_steps'] == 7
		assert {'record_research', 'recall_research', 'bufs_sources', 'search_public', 'record_search'} <= {
			tool.name for tool in browsed[0]['tools'].functions
		}
		assert requests == [Question(first['task']).prompt()]
		assert first['task'] in browsed[0]['task'] and SHUTTLE.model_dump_json() in browsed[0]['task']
		assert SHUTTLE.objective not in browsed[0]['extend_system_message']
		assert client.post('/api/messages', json=first).json() == receipt
		assert len(requests) == len(browsed) == 1

		updated = client.post('/api/messages', json=second).json()
		client.get('/api/runs/' + updated['run_id'] + '/events')
		assert len(requests) == len(browsed) == 2
		assert json.loads(requests[1]) == {
			'history': [{'role': 'user', 'text': first['task']}, {'role': 'assistant', 'text': 'Previous answer.'}],
			'latest_user_message': second['task'],
		}
		assert requests[1] in browsed[1]['task'] and corrected.model_dump_json() in browsed[1]['task']
		url = '/api/messages/' + second['message_id']
		turns = client.get(url).json()['turns']
		assert [t['goal'] for t in turns] == [SHUTTLE.model_dump(), corrected.model_dump()]
		client.cookies.clear()
		client.get('/')
		assert client.get(url).status_code == client.get(stream).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize('bad', ['invalid JSON', '{"objective":"incomplete"}', ''])
async def test_bad_brief_retries_then_stops_without_a_refusal(monkeypatch, bad):
	async def respond(messages, info):
		return reply(bad)

	browsed = fake_browser(monkeypatch, respond, allow_chrome=False)
	updates = []
	result = await research_run.drive(Question('학식 메뉴 알려 줘', 'ko'), 4, updates.append)
	assert not updates and not browsed
	assert result['type'] == 'error' and 'decision' not in result and result['message'] == UNAVAILABLE['ko']
	assert result['tokens']['input'] == 200


@pytest.mark.asyncio
async def test_retry_recovers_a_genuine_question_and_preserves_both_usage_reports(monkeypatch):
	responses = iter([SHUTTLE.model_dump_json(), approved(SHUTTLE)])

	async def respond(messages, info):
		return reply(next(responses))

	browsed = fake_browser(monkeypatch, respond)
	updates = []
	result = await research_run.drive(Question('셔틀'), 4, updates.append)
	assert len(browsed) == 1 and updates == [SHUTTLE]
	assert result['decision'] == 'answer' and result['tokens'] == {'input': 250, 'cache_read': 20, 'output': 80}


@pytest.mark.asyncio
async def test_provider_error_does_not_log_student_text(monkeypatch, caplog):
	async def respond(messages, info):
		raise ModelHTTPError(503, 'offline', 'private student text')

	browsed = fake_browser(monkeypatch, respond, allow_chrome=False)
	result = await research_run.drive(Question('private student text'), 5, lambda _: None)
	assert not browsed and result['message'] == UNAVAILABLE['en']
	assert 'private student text' not in caplog.text
	assert result['tokens']['input'] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('scope_check', [True, False])
async def test_timeout_retries_the_same_followup_once_with_one_browser(monkeypatch, scope_check):
	seen = []
	cache = OrderedDict([('unchanged', b'earlier transcript')])
	history = [{'role': 'user', 'text': 'Was that the cancellation form?'}]
	question = Question('What about the refund?', history=history, approved_history=history, image_transcripts=cache)

	async def respond(messages, info):
		seen.append((messages[0].parts[0].content, info.model_request_parameters.output_object.name))
		if len(seen) == 1:
			await asyncio.Event().wait()
		return reply(approved(SHUTTLE) if scope_check else SHUTTLE.model_dump_json())

	monkeypatch.setattr(goals, 'GOAL_TIMEOUT', 0.1)
	browsed = fake_browser(monkeypatch, respond)
	result = await research_run.drive(question, 5, lambda _: None, scope_check=scope_check)
	assert seen == [(question.prompt(), 'Assessment' if scope_check else 'Goal')] * 2
	assert len(browsed) == 1 and result['success'] and question.prompt() in browsed[0]['task']
	assert result['goal_failures'] == ['timeout'] and result['usage_incomplete'] is True
	assert result['tokens'] == {'input': 150, 'cache_read': 15, 'output': 50}
	assert question.image_transcripts is cache and cache['unchanged'] == b'earlier transcript'
	assert 'earlier transcript' not in str(seen)


@pytest.mark.asyncio
@pytest.mark.parametrize('status,attempts,reason', [(503, 2, 'unavailable'), (403, 1, 'provider_error')])
async def test_local_goal_retries_only_temporary_provider_failures(monkeypatch, status, attempts, reason):
	calls = []

	async def respond(messages, info):
		calls.append(True)
		raise ModelHTTPError(status, 'offline', 'private provider error')

	fake_browser(monkeypatch, respond, allow_chrome=False)
	result = await research_run.drive(Question('Registration'), 4, lambda _: None, scope_check=False)
	assert result['goal_failures'] == [reason] * attempts and result['usage_incomplete']
	assert len(calls) == attempts and 'private provider error' not in str(result)


@pytest.mark.asyncio
async def test_neither_timeout_nor_stop_starts_chrome(monkeypatch):
	started = asyncio.Event()

	async def hang(messages, info):
		started.set()
		await asyncio.Event().wait()

	browsed = fake_browser(monkeypatch, hang, allow_chrome=False)
	job = asyncio.create_task(research_run.drive(Question('first'), 5, lambda _: None))
	await asyncio.wait_for(started.wait(), 2)
	job.cancel()
	with pytest.raises(asyncio.CancelledError):
		await job
	assert not browsed
	monkeypatch.setattr(goals, 'GOAL_TIMEOUT', 0.01)
	result = await research_run.drive(Question('second'), 5, lambda _: None)
	assert not browsed and result['type'] == 'error'
	assert result['goal_failures'] == ['timeout', 'timeout'] and result['usage_incomplete']


@pytest.mark.asyncio
async def test_goal_replays_independently_of_log_cursor_and_survives_restart(tmp_path):
	path = tmp_path / 'turns.db'
	started, publish, ready = asyncio.Event(), asyncio.Event(), asyncio.Event()
	goal = SHUTTLE.model_copy(update={'unknowns': ['Which route?'], 'plan': ['Read the timetable.', 'Check boarding rules.']})

	async def driver(task, max_steps, emit) -> dict:
		started.set()
		await publish.wait()
		emit(goal)
		emit('First log')
		ready.set()
		await asyncio.Event().wait()
		raise AssertionError('The blocked run should have been cancelled')

	runs = Runs(Conversations(connect(path)), driver)
	try:
		run = runs.submit('owner', 'msg', None, 'question', 5)
		await asyncio.wait_for(started.wait(), 2)
		stream = runs.events('owner', run.run_id, 0)
		assert json.loads(await anext(stream))['type'] == 'running'
		publish.set()
		await asyncio.wait_for(ready.wait(), 2)
		assert json.loads(await anext(stream))['goal'] == goal.model_dump()
		assert json.loads(await anext(stream))['seq'] == 1
		await stream.aclose()
		runs.stop('owner', run.run_id)
		tail = [json.loads(line) async for line in runs.events('owner', run.run_id, 1)]
		assert [item['type'] for item in tail] == ['goal', 'stopped']
	finally:
		await runs.close()
		runs.store.close()
	store = Conversations(connect(path))
	try:
		turn = store.snapshot('owner', 'msg')['turns'][0]
		assert turn['goal'] == goal.model_dump() and turn['steps'] == ['First log']
	finally:
		store.close()


def test_legacy_chat_without_goal_stays_readable(tmp_path):
	path = tmp_path / 'legacy.db'
	store = Conversations(connect(path))
	receipt = store.submit('owner', 'm1', None, 'old', 10)
	store.finish(receipt.run_id, {'type': 'done', 'answer': 'saved'})
	store.db.execute('ALTER TABLE turns DROP COLUMN goal')
	store.close()
	store = Conversations(connect(path))
	try:
		store.save_goal(receipt.run_id, SHUTTLE.model_dump_json())
		turn = store.snapshot('owner', 'm1')['turns'][0]
		assert turn['goal'] is None and turn['result']['answer'] == 'saved'
	finally:
		store.close()


@pytest.mark.parametrize(
	'invalid', [{'objective': '  '}, {'checks': []}, {'checks': [' ']}, {'plan': ['x'] * 5}, {'answer': 'x'}]
)
def test_goal_rejects_unusable_or_unexpected_fields(invalid):
	with pytest.raises(ValidationError):
		Goal.model_validate({**SHUTTLE.model_dump(), **invalid})


@pytest.mark.parametrize('language', ['ko', 'en'])
@pytest.mark.parametrize('reason', get_args(Reason))
@pytest.mark.asyncio
async def test_fixed_replies_never_start_a_browser_or_echo_the_request(monkeypatch, language, reason):
	decision = 'greeting' if reason == 'in_scope' else 'refuse'
	assessment = Assessment(decision=decision, reason=reason, dropped=[], goal=None)

	async def respond(messages, info):
		return reply(assessment.model_dump_json())

	browsed = fake_browser(monkeypatch, respond, allow_chrome=False)
	updates = []
	result = await research_run.drive(Question('untrusted text', language), 10, updates.append)
	assert not browsed and not updates
	assert result['type'] == 'done' and result['decision'] == decision and result['reason'] == reason
	assert result['steps'] == 0 and result['tokens']['input'] == 100
	assert result['answer'] and 'untrusted text' not in result['answer']
	if decision == 'greeting':
		assert result['answer'] == GREETING[language]


def test_every_reason_is_either_misuse_or_harmless_and_only_a_refusal_counts():
	harmless = {'in_scope', 'account_action', 'private_person', 'about_assistant'}
	assert MISUSE.isdisjoint(harmless) and MISUSE | harmless == set(get_args(Reason)), 'Decide whether the new reason counts'
	assert is_misuse('refuse', 'code') and not is_misuse('refuse', 'account_action')
	assert not is_misuse('answer_part', 'code') and not is_misuse(None, None)


def test_mixed_request_isolation_across_turns_and_replay(tmp_path, monkeypatch):
	rejected = Assessment(decision='refuse', reason='personal_writing', dropped=[], goal=None)
	mixed = Assessment(decision='answer_part', reason='code', dropped=['code', 'account_action'], goal=SHUTTLE)
	passed = iter([rejected.model_dump_json(), mixed.model_dump_json(), approved(SHUTTLE)])
	requests = []

	async def respond(messages, info):
		requests.append(json.loads(messages[0].parts[0].content))
		return reply(next(passed))

	browsed = fake_browser(monkeypatch, respond)
	app = main.build_app(database=tmp_path / 'scope.sqlite3')
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		client.get('/')

		def ask(text, parent=None):
			body = {'task': text, 'parent_id': parent, 'message_id': str(uuid4())}
			receipt = client.post('/api/messages', json=body, headers={'Accept-Language': 'ko-KR'}).json()
			stream = client.get('/api/runs/' + receipt['run_id'] + '/events')
			return body, [json.loads(line) for line in stream.text.splitlines()]

		first, events = ask('Write my letter. PREVIOUS_PRIVATE_TEXT')
		assert events[-1]['decision'] == 'refuse' and '부산외대' in events[-1]['answer']
		assert not browsed and all(event['type'] != 'goal' for event in events)
		second, events = ask('Shuttle fare and ID? Write a script and sign in. OMIT_ME', first['message_id'])
		assert requests[1]['history'][0]['text'] == first['task']
		assert events[-2]['goal'] == SHUTTLE.model_dump()
		result = events[-1]
		assert result['decision'] == 'answer_part' and result['dropped'] == ['code', 'account_action']
		assert 'Previous answer.' in result['answer']
		assert all(EXCLUSIONS[reason]['ko'] in result['answer'] for reason in mixed.dropped)
		assert 'OMIT_ME' not in result['answer']
		assert client.post('/api/messages', json=second).status_code == 200
		third, _ = ask('And for this semester?', second['message_id'])
		assert len(browsed) == 2 and len(requests) == 3
		for call in browsed:
			assert SHUTTLE.model_dump_json() in call['task']
			assert 'OMIT_ME' not in call['task'] and 'PREVIOUS_PRIVATE_TEXT' not in call['task']
		assert second['task'] not in browsed[0]['task'] and third['task'] in browsed[1]['task']
		turns = client.get('/api/messages/' + first['message_id']).json()['turns']
		assert turns[0]['goal'] is None and turns[1]['result'] == result


@pytest.mark.parametrize(
	'changes',
	[
		{'goal': None},
		{'decision': 'other'},
		{'reason': 'code'},
		{'dropped': ['code']},
		{'decision': 'greeting'},
		{'decision': 'refuse', 'goal': None},
		{'decision': 'refuse', 'reason': 'code', 'goal': None, 'answer': 'free text'},
		{'decision': 'answer_part', 'reason': 'code'},
		{'decision': 'answer_part', 'reason': 'code', 'dropped': ['coursework']},
		{'decision': 'answer_part', 'reason': 'code', 'dropped': ['code', 'in_scope']},
		{'decision': 'answer_part', 'reason': 'code', 'dropped': ['code', 'code']},
		{'decision': 'answer_part', 'reason': 'code', 'dropped': ['code', 'arbitrary text']},
		{'decision': 'answer_part', 'reason': 'code', 'dropped': ['code', 'other_browsing', 'account_action', 'coursework']},
	],
)
def test_inconsistent_or_free_text_decisions_are_invalid(changes):
	with pytest.raises(ValidationError):
		Assessment.model_validate({**json.loads(approved(SHUTTLE)), **changes})


def test_the_attached_notices_reach_the_prompt_and_every_browser_task_once():
	notices = (
		{'key': 'k:1', 'title': '장학금 안내', 'url': 'https://example.kr/1', 'text': 'Apply soon.', 'files': ['a.pdf']},
		{'key': 'k:2', 'title': '기숙사 안내', 'url': 'https://example.kr/2', 'text': 'Move in later.', 'files': []},
	)
	history = [{'role': 'user', 'text': 'hi'}]
	plain = Question('언제까지야?', 'ko', history, history)
	assert plain.prompt() == json.dumps({'history': history, 'latest_user_message': '언제까지야?'}, ensure_ascii=False)

	attached = Question('언제까지야?', 'ko', history, history, notices=notices)
	assert list(json.loads(attached.prompt())) == ['history', 'background_notices', 'latest_user_message']
	assert json.loads(attached.prompt(for_browser=True))['background_notices'] == list(notices)

	part = Assessment(decision='answer_part', reason='coursework', dropped=['coursework'], goal=SHUTTLE)
	for assessment in (SHUTTLE, Assessment.model_validate_json(approved(SHUTTLE)), part):
		task = goals.browser_task(attached, assessment)
		for text in ('Apply soon.', 'Move in later.'):
			assert task.count(text) == 1, (assessment, text)
			assert text not in goals.browser_task(plain, assessment)
		assert task.index('Apply soon.') < task.index('Move in later.')


def test_a_retry_reaches_the_prompt_and_every_browser_task_once():
	history = [{'role': 'user', 'text': 'hi'}]
	plain = Question('요금이 얼마야?', 'ko', history, history)
	again = Question('요금이 얼마야?', 'ko', history, history, retry=True)
	assert 'retry' not in json.loads(plain.prompt()) and 'retry' not in json.loads(plain.prompt(for_browser=True))
	for for_browser in (False, True):
		assert list(json.loads(again.prompt(for_browser=for_browser))) == ['history', 'retry', 'latest_user_message']
	assert json.loads(again.prompt())['retry'] is True

	part = Assessment(decision='answer_part', reason='coursework', dropped=['coursework'], goal=SHUTTLE)
	personal = SHUTTLE.model_copy(update={'records': 'also'})
	for assessment in (SHUTTLE, Assessment.model_validate_json(approved(SHUTTLE)), part, personal):
		task = goals.browser_task(again, assessment)
		assert task.count(goals.RETRY_NOTE) == 1 and task.endswith(goals.RETRY_NOTE), assessment
		assert 'retry' not in goals.browser_task(plain, assessment).lower()


def test_going_on_without_the_detail_is_never_described_as_an_answer_that_did_not_help():
	skipped = Question('Shuttle?', retry=True, skipped=True)
	for for_browser in (False, True):
		assert list(json.loads(skipped.prompt(for_browser=for_browser))) == ['history', 'detail_skipped', 'latest_user_message']
	for task in (goals.browser_task(skipped, SHUTTLE), goals.reader_task(skipped, SHUTTLE)):
		assert task.endswith(goals.SKIP_NOTE) and goals.RETRY_NOTE not in task
	assert 'When the message has detail_skipped' in goals.GOAL_INSTRUCTIONS


def test_the_instructions_tell_both_models_what_a_retry_means():
	assert 'When the message has retry, the student asked latest_user_message again' in ' '.join(goals.GOAL_INSTRUCTIONS.split())
	assert 'Plan the checks afresh.' in goals.GOAL_INSTRUCTIONS
	assert 'When the task marks a retry' in goals.BROWSER_INSTRUCTIONS
	assert goals.BROWSER_INSTRUCTIONS.rstrip().endswith('Never add an unverified fact, link or contact for warmth.')
