"""Offline tests for IDs, private links, background work and reconnects."""

import asyncio
import json
import sqlite3
import threading
from contextlib import contextmanager
from dataclasses import replace
from uuid import uuid4

import pytest
from starlette.testclient import TestClient

from app import main
from app.core.database import connect
from app.core.queue import QueueFull
from app.core.web_policy import COOKIE
from app.features.chat.conversations import Conflict, Conversations, NotFound
from app.features.chat.runs import Runs
from app.main import build_app
from app.research.agents.goals import RETRY_NOTE, Goal, browser_task
from app.research.evidence.answer_images import AnswerImage
from app.research.memory.notes import ResearchBatch, SearchAttempt
from app.research.question import Question
from tests.support.chat_page import assert_absent_from_disk
from tests.support.research import FARE, GOAL, READ, question


@contextmanager
def assistant(directory, calls):
	async def driver(task, max_steps, emit):
		calls.append(task)
		emit('Step 1')
		emit('Step 2')
		return {'type': 'done', 'answer': 'A previous answer.'}

	app = build_app(database=directory / 'test.sqlite3', driver=driver)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		assert client.get('/').status_code == 200
		yield client


def test_deepseek_key_never_leaks_to_the_page_and_keeps_the_saved_profile_in_chat(tmp_path, monkeypatch):
	calls = []
	monkeypatch.setenv('DEEPSEEK_API_KEY', 'made-up-provider-key')
	with assistant(tmp_path, calls) as client:
		page = client.get('/').text
		assert 'data-deepseek' not in page and 'made-up-provider-key' not in page
		assert client.patch('/api/profile', json={'department': '영어학부'}).status_code == 200
		data = question('Shuttle fares?')
		first = client.post('/api/messages', json=data).json()
		client.get(f'/api/runs/{first["run_id"]}/events')
		assert calls[0].profile.department == '영어학부'
		follow = question('And on Sundays?', first['message_id'])
		second = client.post('/api/messages', json=follow).json()
		client.get(f'/api/runs/{second["run_id"]}/events')
		assert calls[1].profile.department == '영어학부'


def test_retry_reopen_and_follow_up(tmp_path):
	calls, data = [], question()
	with assistant(tmp_path, calls) as client:
		token = client.cookies[COOKIE]
		response = client.post('/api/messages', json=data)
		assert response.status_code == 201
		first = response.json()
		assert len({first['message_id'], first['conversation_id'], first['run_id']}) == 3
		assert first['url'] == '/t/' + data['message_id']
		assert client.get(first['url']).status_code == 200
		stream = client.get('/api/runs/' + first['run_id'] + '/events?after=1')
		events = [json.loads(line) for line in stream.text.splitlines()]
		assert [e['text'] for e in events if e['type'] == 'step'] == ['Step 2']
		assert events[-1]['answer'] == 'A previous answer.'
		assert client.post('/api/messages', json={**data, 'task': 'changed'}).status_code == 409
		assert client.post('/api/messages', json={**data, 'max_steps': 2}).status_code == 409

	with assistant(tmp_path, calls) as client:
		client.cookies.clear()
		client.cookies.set(COOKIE, token)
		again = client.post('/api/messages', json=data)
		assert again.status_code == 200 and again.json() == first
		assert calls == [Question(data['task'])]
		reply = question('유학생도 가능해?', first['message_id'])
		second = client.post('/api/messages', json=reply).json()
		assert first['conversation_id'] == second['conversation_id']
		assert first['run_id'] != second['run_id']
		assert client.post('/api/messages', json=question('stale', first['message_id'])).status_code == 409
		assert client.post('/api/messages', json=data).json() == first
		turns = client.get('/api/messages/' + first['message_id']).json()['turns']
		assert [t['message_id'] for t in turns] == [first['message_id'], second['message_id']]
		assert turns[0]['steps'] == ['Step 1', 'Step 2']
		assert calls[1].text == reply['task']
		assert calls[1].history == [{'role': 'user', 'text': data['task']}, {'role': 'assistant', 'text': 'A previous answer.'}]
		assert 'Step 1' not in calls[1].prompt()
		assert client.get('/api/conversations').json()[0]['message_id'] == second['message_id']
		other = client.post('/api/messages', json=question('New question')).json()
		assert first['conversation_id'] != other['conversation_id']
		assert calls[-1] == Question('New question')


def test_the_questions_of_a_server_share_what_they_download_until_it_stops(tmp_path, monkeypatch):
	given = []

	async def drive(question, max_steps, emit, *, downloads, **options):
		given.append(downloads.get('https://www.bufs.ac.kr/'))
		downloads.put('https://www.bufs.ac.kr/', '', 'https://www.bufs.ac.kr/main', b'page')
		return {'type': 'done', 'answer': 'An answer.'}

	monkeypatch.setattr(main, 'drive', drive)
	app = build_app(database=tmp_path / 'test.sqlite3')
	app.state.keepers = ()
	for _ in range(2):
		with TestClient(app, base_url='http://127.0.0.1') as client:
			client.get('/')
			for _ in range(2):
				client.get(f'/api/runs/{client.post("/api/messages", json=question()).json()["run_id"]}/events')
	assert given == [None, ('https://www.bufs.ac.kr/main', b'page')] * 2


def test_links_are_private_and_input_is_validated(tmp_path):
	with assistant(tmp_path, []) as client:
		assert client.post('/api/messages', data={'task': 'test'}).status_code == 415
		for invalid in [{}, question('  '), {**question(), 'message_id': 'bad'}, {**question(), 'max_steps': False}]:
			assert client.post('/api/messages', json=invalid).status_code == 400
		data = question()
		first = client.post('/api/messages', json=data).json()
		client.cookies.clear()
		assert client.get('/api/conversations').status_code == 401
		client.get(first['url'])
		assert client.get('/api/conversations').json() == []
		assert client.get('/api/messages/' + first['message_id']).status_code == 404
		assert client.get('/api/runs/' + first['run_id'] + '/events').status_code == 404
		assert client.post('/api/runs/' + first['run_id'] + '/stop', json={}).status_code == 404
		assert client.post('/api/messages', json=question('test', first['message_id'])).status_code == 404


@pytest.mark.asyncio
async def test_disconnect_update_and_stop(tmp_path):
	calls = []
	ready = asyncio.Event()

	async def driver(task, max_steps, emit):
		calls.append(task)
		emit('looked at a page')
		ready.set()
		await asyncio.Event().wait()

	store = Conversations(connect(tmp_path / 'runs.db'))
	runs = Runs(store, driver)
	try:
		first = runs.submit('owner', 'm1', None, 'scholarships', 30)
		await asyncio.wait_for(ready.wait(), 2)
		ready.clear()
		stream = runs.events('owner', first.run_id, 0)
		assert json.loads(await anext(stream))['type'] == 'running'
		await stream.aclose()
		assert not runs.submit('owner', 'm1', None, 'scholarships', 30).created
		assert store.run('owner', first.run_id)['status'] == 'running'
		queued = runs.submit('owner', 'other', None, 'unrelated', 30)
		assert store.run('owner', queued.run_id)['status'] == 'queued'
		runs.stop('owner', queued.run_id)
		update = runs.submit('owner', 'm2', 'm1', 'exchange student', 30)
		await asyncio.wait_for(ready.wait(), 2)
		assert len(calls) == 2 and calls[-1] == Question('exchange student', history=[{'role': 'user', 'text': 'scholarships'}])
		assert store.run('owner', first.run_id)['status'] == 'superseded'
		assert store.run('owner', queued.run_id)['status'] == 'stopped'
		runs.stop('owner', update.run_id)
		assert not store.finish(update.run_id, {'type': 'done'})
		events = [json.loads(line) async for line in runs.events('owner', update.run_id, 0)]
		assert [e['type'] for e in events] == ['step', 'stopped']
	finally:
		await runs.close()
		runs.store.close()


def test_crash_does_not_repeat_work(tmp_path):
	path = tmp_path / 'tasks.db'
	store = Conversations(connect(path))
	first = store.submit('owner', 'm1', None, 'example', 30)
	store.start(first.run_id)
	store.step(first.run_id, 1, 'Saved before restart')
	store.close()
	store = Conversations(connect(path))
	try:
		assert store.run('owner', first.run_id)['status'] == 'interrupted'
		assert not store.submit('owner', 'm1', None, 'example', 30).created
		assert store.snapshot('owner', 'm1')['turns'][0]['steps'] == ['Saved before restart']
	finally:
		store.close()


def test_starting_a_second_worker_does_not_interrupt_live_work(tmp_path):
	path = tmp_path / 'tasks.db'
	store = Conversations(connect(path))
	try:
		first = store.submit('owner', 'm1', None, 'example', 30)
		store.start(first.run_id)
		with pytest.raises(sqlite3.OperationalError, match='locked'):
			Conversations(connect(path))
		assert store.run('owner', first.run_id)['status'] == 'running'
	finally:
		store.close()


@pytest.mark.asyncio
async def test_two_readers_can_replay_and_resume_without_a_second_run(tmp_path):
	ready, finish = asyncio.Event(), asyncio.Event()
	calls = []

	async def driver(task, max_steps, emit):
		calls.append(task)
		emit('first')
		ready.set()
		await finish.wait()
		emit('second')
		return {'type': 'done', 'answer': 'found'}

	runs = Runs(Conversations(connect(tmp_path / 'replay.db')), driver)
	try:
		first = runs.submit('owner', 'm1', None, 'question', 30)
		await asyncio.wait_for(ready.wait(), 2)
		stream = runs.events('owner', first.run_id, 0)
		assert json.loads(await anext(stream))['type'] == 'running'
		assert json.loads(await anext(stream))['seq'] == 1
		await stream.aclose()
		reconnected = runs.events('owner', first.run_id, 1)
		assert json.loads(await anext(reconnected))['type'] == 'running'
		finish.set()
		async with asyncio.timeout(2):
			tail = [json.loads(line) async for line in reconnected]
			replay = [json.loads(line) async for line in runs.events('owner', first.run_id, 0)]
		assert [item['type'] for item in tail] == ['step', 'done']
		assert tail[0]['seq'] == 2 and tail[-1]['answer'] == 'found'
		assert replay[1:] == tail and calls == [Question('question')]
	finally:
		await runs.close()
		runs.store.close()


NOTICE = {
	'key': 'www.notice_uni:2735',
	'title': '장학금 안내',
	'url': 'https://www.bufs.ac.kr/notice/2735',
	'board': '학사공지',
	'posted': '2026-12-01',
	'deadline': '2026-12-31',
	'text': 'Apply by the end of December.',
	'files': ['form.hwp'],
}
OTHER_NOTICE = {
	'key': 'www.notice_uni:2736',
	'title': '기숙사 안내',
	'title_en': 'Dormitory guide',
	'url': 'https://www.bufs.ac.kr/notice/2736',
	'board': '학사공지',
	'board_en': 'Academic notices',
	'posted': '2026-12-02',
	'deadline': None,
	'text': 'Move in by the first of March.',
	'files': [],
}
BOTH = [NOTICE, OTHER_NOTICE]
# NOTICE has no English labels, like a row stored before they were kept, so English falls back to Korean.
NOTICE_LABEL = {
	'url': NOTICE['url'],
	'title': {'ko': NOTICE['title'], 'en': NOTICE['title']},
	'board': {'ko': NOTICE['board'], 'en': NOTICE['board']},
}
OTHER_LABEL = {
	'url': OTHER_NOTICE['url'],
	'title': {'ko': OTHER_NOTICE['title'], 'en': OTHER_NOTICE['title_en']},
	'board': {'ko': OTHER_NOTICE['board'], 'en': OTHER_NOTICE['board_en']},
}


def test_notices_ride_with_their_turn_and_into_later_history(tmp_path):
	store = Conversations(connect(tmp_path / 'notice.db'))
	try:
		first = store.submit('o', 'm1', None, '언제까지야?', 10, notices=BOTH)
		edited = [{**NOTICE, 'text': 'edited'}, OTHER_NOTICE]
		assert store.submit('o', 'm1', None, '언제까지야?', 10, notices=edited) == replace(first, created=False)
		for different in ([OTHER_NOTICE, NOTICE], [NOTICE], [NOTICE, {**OTHER_NOTICE, 'key': 'other:1'}], []):
			with pytest.raises(Conflict):
				store.submit('o', 'm1', None, '언제까지야?', 10, notices=different)
		with pytest.raises(Conflict):
			store.submit('o', 'm1', None, '언제까지야?', 10)
		attached = store.question('o', first, '언제까지야?', 'ko')
		assert attached.notices == tuple(BOTH)
		prompt = json.loads(attached.prompt())
		assert list(prompt) == ['history', 'background_notices', 'latest_user_message']
		assert prompt['background_notices'] == BOTH
		store.finish(first.run_id, {'type': 'done', 'decision': 'answer', 'answer': '12월 31일이에요.'})

		second = store.submit('o', 'm2', 'm1', '서류는?', 10)
		follow_up = store.question('o', second, '서류는?', 'ko')
		assert follow_up.notices == ()
		assert 'background_notices' not in json.loads(follow_up.prompt())
		entry = {'role': 'user', 'text': '언제까지야?', 'notices': BOTH}
		assert follow_up.history[0] == entry and follow_up.approved_history[0] == entry
		assert [n['text'] for n in json.loads(follow_up.prompt())['history'][0]['notices']] == [n['text'] for n in BOTH]

		turns = store.snapshot('o', 'm2')['turns']
		assert turns[0]['notices'] == [NOTICE_LABEL, OTHER_LABEL]
		assert turns[1]['notices'] == []
		assert 'notice' not in turns[0] and 'notice' not in turns[1]
	finally:
		store.close()


def test_a_row_saved_with_one_notice_reads_back_as_a_list(tmp_path):
	store = Conversations(connect(tmp_path / 'single.db'))
	try:
		first = store.submit('o', 'm1', None, '언제까지야?', 10)
		with store.db:
			store.db.execute("UPDATE turns SET notice = ? WHERE message_id = 'm1'", (json.dumps(NOTICE, ensure_ascii=False),))
		assert store.snapshot('o', 'm1')['turns'][0]['notices'] == [NOTICE_LABEL]
		assert store.question('o', first, '언제까지야?', 'ko').notices == (NOTICE,)
		assert store.submit('o', 'm1', None, '언제까지야?', 10, notices=[NOTICE]) == replace(first, created=False)
		store.finish(first.run_id, {'type': 'done', 'decision': 'answer', 'answer': '12월 31일이에요.'})

		second = store.submit('o', 'm2', 'm1', '서류는?', 10)
		assert store.question('o', second, '서류는?', 'ko').history[0]['notices'] == [NOTICE]
	finally:
		store.close()


def test_a_database_from_before_notices_still_opens(tmp_path):
	path = tmp_path / 'legacy.db'
	store = Conversations(connect(path))
	receipt = store.submit('o', 'm1', None, 'old', 10)
	store.db.execute('ALTER TABLE turns DROP COLUMN notice')
	store.close()
	store = Conversations(connect(path))
	try:
		assert store.question('o', receipt, 'old', 'en') == Question('old')
		assert store.snapshot('o', 'm1')['turns'][0]['notices'] == []
	finally:
		store.close()


def test_the_server_attaches_known_notices_in_order_and_rejects_the_rest(tmp_path):
	calls, asked = [], []
	crowd = [{**NOTICE, 'key': f'crowd:{n}'} for n in range(6)]
	known = {notice['key']: notice for notice in [*BOTH, *crowd]}

	async def background(key):
		asked.append(key)
		return known.get(key)

	both = [OTHER_NOTICE['key'], NOTICE['key']]
	crowd_keys = [notice['key'] for notice in crowd]
	with assistant(tmp_path, calls) as client:
		client.app.state.notice_background = background

		def post(text, **fields):
			return client.post('/api/messages', json={**question(text), **fields})

		refused_before_lookup = [
			NOTICE['key'],
			5,
			{NOTICE['key']: 1},
			[5],
			[''],
			['x' * 101],
			[None],
			crowd_keys,
			[NOTICE['key'], NOTICE['key']],
		]
		for bad in refused_before_lookup:
			assert post('bad', notice_keys=bad).status_code == 400
		assert asked == []
		assert post('unknown', notice_keys=['unknown:1']).status_code == 400
		assert post('one unknown', notice_keys=[NOTICE['key'], 'unknown:1']).status_code == 400
		assert sorted(asked) == sorted(['unknown:1', NOTICE['key'], 'unknown:1'])

		data = {**question('both'), 'notice_keys': both}
		assert client.post('/api/messages', json=data).status_code == 201
		assert client.post('/api/messages', json=data).status_code == 200
		assert client.post('/api/messages', json={**data, 'notice_keys': both[::-1]}).status_code == 409
		assert client.post('/api/messages', json={**data, 'notice_keys': both[:1]}).status_code == 409
		assert client.post('/api/messages', json={**data, 'notice_keys': []}).status_code == 409
		assert client.post('/api/messages', json={k: v for k, v in data.items() if k != 'notice_keys'}).status_code == 409
		assert post('five', notice_keys=crowd_keys[:5]).status_code == 201
		assert post('empty', notice_keys=[]).status_code == 201
		assert post('null', notice_keys=None).status_code == 201
		assert post('absent').status_code == 201
	attached = {call.text: call.notices for call in calls}
	assert attached['both'] == (OTHER_NOTICE, NOTICE)
	assert attached['five'] == tuple(crowd[:5])
	assert attached['empty'] == attached['null'] == attached['absent'] == ()
	assert set(attached) == {'both', 'five', 'empty', 'null', 'absent'}


def test_the_page_files_are_checked_for_a_newer_copy_on_every_load(tmp_path):
	with assistant(tmp_path, []) as client:
		first = client.get('/static/start.js')
		again = client.get('/static/start.js', headers={'If-None-Match': first.headers['etag']})
	assert first.status_code == 200 and first.headers['cache-control'] == 'no-cache'
	assert again.status_code == 304 and again.headers['cache-control'] == 'no-cache', 'an unchanged file is not sent twice'


def test_a_notice_that_cannot_ride_along_is_named_with_its_reason(tmp_path):
	from app.features.notices import Unreachable

	calls = []

	async def background(key):
		if key.startswith('down:'):
			raise Unreachable(key)
		return None if key.startswith('gone:') else NOTICE

	with assistant(tmp_path, calls) as client:
		client.app.state.notice_background = background

		def post(*keys):
			response = client.post('/api/messages', json={**question('q'), 'notice_keys': list(keys)})
			return response.status_code, response.json()['reason'], response.json()['notice_keys']

		assert post('gone:2', NOTICE['key'], 'gone:1') == (400, 'gone', ['gone:2', 'gone:1'])
		assert post('down:1', 'gone:1') == (400, 'gone', ['gone:1']), 'what can be taken off comes first'
		assert post(NOTICE['key'], 'down:1', 'down:2') == (503, 'unreachable', ['down:1', 'down:2'])
	assert calls == [], 'nothing was asked'


def delete_request(client, conversation_id, **headers):
	return client.request(
		'DELETE', f'/api/conversations/{conversation_id}', headers=headers or {'Content-Type': 'application/json'}
	)


def run_tables(store):
	return [
		name
		for (name,) in store.db.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
		if any(column['name'] == 'run_id' for column in store.db.execute(f'PRAGMA table_info({name})'))
	]


def saved_rows(store, run_ids):
	marks = ','.join('?' * len(run_ids))
	return {
		table: store.db.execute(f'SELECT COUNT(*) FROM {table} WHERE run_id IN ({marks})', run_ids).fetchone()[0]
		for table in run_tables(store)
	}


def worked_turn(store, owner, message_id, parent=None):
	"""A finished turn with a step, research notes, a search, a read and an answer image saved against it."""
	receipt = store.submit(owner, message_id, parent, f'question {message_id}', 10)
	run_id = receipt.run_id
	store.start(run_id)
	store.step(run_id, 1, f'step of {message_id}')
	store.save_goal(run_id, GOAL.model_dump_json())
	store.save_research(run_id, ResearchBatch(1, (FARE,)))
	store.save_search(
		run_id, SearchAttempt(id=1, check_id=1, origin='browser', query='fare', source='Site', page=1, outcome='blocked')
	)
	store.save_read(run_id, READ)
	image = AnswerImage(
		'https://www.bufs.ac.kr/p.png', 'Poster', 1, 8, 8, b'preview-' + message_id.encode(), b'full-' + message_id.encode()
	)
	assert store.finish(run_id, {'type': 'done', 'status': 'completed', 'answer': f'answer {message_id}'}, [image])
	return receipt


def test_deleting_a_conversation_removes_everything_saved_for_it_and_nothing_else(tmp_path):
	store = Conversations(connect(tmp_path / 'delete.db'))
	try:
		first = worked_turn(store, 'o', 'a1')
		second = worked_turn(store, 'o', 'a2', 'a1')
		other = worked_turn(store, 'o', 'b1')
		theirs = worked_turn(store, 'x', 'c1')
		doomed = [first.run_id, second.run_id]
		assert all(count == 2 for count in saved_rows(store, doomed).values())
		assert len(saved_rows(store, doomed)) == 6

		assert store.delete('x', first.conversation_id) == []
		assert store.delete('o', 'not-a-conversation') == []
		assert [t['message_id'] for t in store.snapshot('o', 'a2')['turns']] == ['a1', 'a2']

		assert sorted(store.delete('o', first.conversation_id)) == sorted(doomed)
		assert set(saved_rows(store, doomed).values()) == {0}
		assert [chat['message_id'] for chat in store.recent('o')] == ['b1']
		assert [chat['message_id'] for chat in store.recent('x')] == ['c1']
		for message_id, run_id in [('a1', first.run_id), ('a2', second.run_id)]:
			with pytest.raises(NotFound):
				store.snapshot('o', message_id)
			with pytest.raises(NotFound):
				store.research('o', run_id)
			with pytest.raises(NotFound):
				store.image('o', run_id, 1, preview=True)
			assert store.steps(run_id) == []

		for owner, message_id, receipt in [('o', 'b1', other), ('x', 'c1', theirs)]:
			turn = store.snapshot(owner, message_id)['turns'][0]
			assert turn['steps'] == [f'step of {message_id}'] and turn['result']['images'][0]['slot'] == 1
			view = store.research(owner, receipt.run_id)
			assert len(view['notes']) == len(view['searches']) == len(view['reads']) == 1
			assert store.image(owner, receipt.run_id, 1, preview=False) == b'full-' + message_id.encode()
		assert set(saved_rows(store, [other.run_id, theirs.run_id]).values()) == {2}

		assert store.delete('o', first.conversation_id) == []
		with pytest.raises(NotFound):
			store.submit('o', 'late', 'a2', 'follow-up to a deleted chat', 10)
	finally:
		store.close()


def test_a_deleted_chat_is_off_the_disk_at_once(tmp_path):
	store = Conversations(connect(tmp_path / 'gone.db'))
	try:
		gone = store.submit('o', 'm1', None, '지울 질문', 10)
		store.submit('o', 'm2', None, '남는 질문', 10)
		assert '지울 질문'.encode() in (tmp_path / 'gone.db-wal').read_bytes()
		store.delete('o', gone.conversation_id)
		assert_absent_from_disk(tmp_path, '지울 질문'.encode())
		assert [chat['message_id'] for chat in store.recent('o')] == ['m2']
	finally:
		store.close()


def test_a_job_that_finishes_after_its_chat_was_deleted_changes_nothing(tmp_path):
	store = Conversations(connect(tmp_path / 'late.db'))
	try:
		receipt = worked_turn(store, 'o', 'm1')
		followup = store.submit('o', 'm2', 'm1', 'still running', 10)
		store.start(followup.run_id)
		store.delete('o', receipt.conversation_id)
		run_id = followup.run_id
		store.start(run_id)
		store.save_usage(run_id, {'steps': 1})
		store.save_goal(run_id, GOAL.model_dump_json())
		store.step(run_id, 2, 'late step')
		store.save_research(run_id, ResearchBatch(2, (FARE,)))
		store.save_search(
			run_id, SearchAttempt(id=2, check_id=1, origin='tool', query='late', source='Site', page=1, outcome='blocked')
		)
		store.save_read(run_id, READ)
		assert not store.finish(run_id, {'type': 'done', 'status': 'completed'})
		assert set(saved_rows(store, [run_id, receipt.run_id]).values()) == {0}
		assert store.recent('o') == []
	finally:
		store.close()


def test_the_delete_route_removes_a_whole_chat_for_its_owner_only(tmp_path):
	with assistant(tmp_path, []) as client:

		def finish(posted):
			client.get('/api/runs/' + posted['run_id'] + '/events')
			return posted

		first = finish(client.post('/api/messages', json=question('first')).json())
		second = finish(client.post('/api/messages', json=question('again', first['message_id'])).json())
		keep = finish(client.post('/api/messages', json=question('keep')).json())
		token = client.cookies[COOKIE]
		path = '/api/conversations/' + first['conversation_id']

		assert client.request('DELETE', path).status_code == 415
		assert client.request('DELETE', path, headers={'Content-Type': 'text/plain'}).status_code == 415
		assert client.get('/api/messages/' + first['message_id']).status_code == 200

		client.cookies.clear()
		assert delete_request(client, first['conversation_id']).status_code == 401
		client.get('/')
		stranger = delete_request(client, first['conversation_id'])
		assert stranger.status_code == 204 and stranger.content == b''
		client.cookies.clear()
		client.cookies.set(COOKIE, token)
		assert len(client.get('/api/messages/' + first['message_id']).json()['turns']) == 2
		assert [chat['message_id'] for chat in client.get('/api/conversations').json()] == [
			keep['message_id'],
			second['message_id'],
		]

		gone = delete_request(client, first['conversation_id'])
		assert gone.status_code == 204 and gone.content == b'' and gone.headers['Cache-Control'] == 'no-store'
		assert [chat['message_id'] for chat in client.get('/api/conversations').json()] == [keep['message_id']]
		for posted in (first, second):
			assert client.get('/api/messages/' + posted['message_id']).status_code == 404
			assert client.get('/api/runs/' + posted['run_id'] + '/events').status_code == 404
			assert client.get('/api/runs/' + posted['run_id'] + '/research').status_code == 404
		assert client.post('/api/messages', json=question('too late', second['message_id'])).status_code == 404
		assert delete_request(client, first['conversation_id']).status_code == 204
		assert client.get('/api/messages/' + keep['message_id']).status_code == 200


def test_deleting_a_chat_that_is_running_stops_its_browser(tmp_path):
	started, cancelled = threading.Event(), threading.Event()

	async def driver(task, max_steps, emit):
		emit('Looking')
		started.set()
		try:
			await asyncio.Event().wait()
		finally:
			emit('Too late')
			cancelled.set()

	app = build_app(database=tmp_path / 'live.sqlite3', driver=driver)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		client.get('/')
		posted = client.post('/api/messages', json=question('slow one')).json()
		assert started.wait(5)
		assert client.get('/api/conversations').json()[0]['status'] == 'running'
		assert delete_request(client, posted['conversation_id']).status_code == 204
		assert cancelled.is_set()
		assert client.get('/api/conversations').json() == []
		assert client.get('/api/messages/' + posted['message_id']).status_code == 404
		assert client.post('/api/runs/' + posted['run_id'] + '/stop', json={}).status_code == 404
		again = client.post('/api/messages', json=question('next')).json()
		assert client.get('/api/messages/' + again['message_id']).status_code == 200


@pytest.mark.asyncio
async def test_deleting_a_running_chat_cancels_the_driver_and_ends_open_streams(tmp_path):
	ready, stopped = asyncio.Event(), []

	async def driver(question, steps, emit):
		emit('searching')
		ready.set()
		try:
			await asyncio.Event().wait()
		finally:
			stopped.append(question.text)
			emit('too late')

	store = Conversations(connect(tmp_path / 'stream.db'))
	runs = Runs(store, driver)
	try:
		first = runs.submit('o', 'm1', None, 'scholarships', 30)
		await asyncio.wait_for(ready.wait(), 2)
		job = runs.queue.jobs[first.run_id]
		stream = runs.events('o', first.run_id, 0)
		assert json.loads(await anext(stream))['type'] == 'running'

		async def rest():
			return [json.loads(line) async for line in stream]

		reader = asyncio.create_task(rest())
		await runs.delete('intruder', first.conversation_id)
		assert not job.done() and stopped == [] and store.run('o', first.run_id)['status'] == 'running'

		await runs.delete('o', first.conversation_id)
		tail = await asyncio.wait_for(reader, 2)
		assert not {'done', 'stopped', 'interrupted', 'error'} & {event['type'] for event in tail}
		assert stopped == ['scholarships'] and job.done() and job.exception() is None
		assert not runs.queue.jobs and not runs.queue.active
		with pytest.raises(NotFound):
			store.snapshot('o', 'm1')
		with pytest.raises(NotFound):
			await anext(runs.events('o', first.run_id, 0))

		ready.clear()
		runs.submit('o', 'm2', None, 'next', 30)
		await asyncio.wait_for(ready.wait(), 2)
		await runs.delete('o', first.conversation_id)
		assert store.run('o', next(iter(runs.queue.jobs)))['status'] == 'running'
	finally:
		await runs.close()
		runs.store.close()


@pytest.mark.asyncio
async def test_deleting_a_queued_chat_frees_its_place_and_it_never_starts(tmp_path):
	started = asyncio.Queue()

	async def driver(question, steps, emit):
		await started.put(question.text)
		await asyncio.Event().wait()

	store = Conversations(connect(tmp_path / 'queue.db'))
	runs = Runs(store, driver, workers=1, queue_size=1)
	try:
		busy = runs.submit('A', 'm', None, 'a', 3)
		waiting = runs.submit('B', 'm', None, 'b', 3)
		assert await asyncio.wait_for(started.get(), 2) == 'a'
		with pytest.raises(QueueFull):
			runs.submit('C', 'm', None, 'c', 3)
		assert runs.queue.position(waiting.run_id) == 1

		await runs.delete('B', waiting.conversation_id)
		assert runs.queue.position(waiting.run_id) is None
		with pytest.raises(NotFound):
			store.run('B', waiting.run_id)
		runs.submit('C', 'm', None, 'c', 3)
		runs.stop('A', busy.run_id)
		assert await asyncio.wait_for(started.get(), 2) == 'c'
		assert started.empty()
	finally:
		await runs.close()
		runs.store.close()


@pytest.mark.asyncio
async def test_a_browser_that_ignores_the_cancel_cannot_hang_the_delete_or_break_when_it_ends(tmp_path, monkeypatch):
	monkeypatch.setattr('app.features.chat.runs.SETTLE_SECONDS', 0.05)
	ready, release = asyncio.Event(), asyncio.Event()

	async def driver(question, steps, emit):
		ready.set()
		try:
			await asyncio.Event().wait()
		except asyncio.CancelledError:
			await release.wait()
			emit('late step')
			return {'type': 'done', 'status': 'completed', 'answer': 'too late'}

	store = Conversations(connect(tmp_path / 'stubborn.db'))
	runs = Runs(store, driver)
	try:
		first = runs.submit('o', 'm1', None, 'question', 30)
		await asyncio.wait_for(ready.wait(), 2)
		job = runs.queue.jobs[first.run_id]
		await asyncio.wait_for(runs.delete('o', first.conversation_id), 2)
		assert not job.done()
		release.set()
		await asyncio.wait_for(job, 2)
		assert job.exception() is None
		assert set(saved_rows(store, [first.run_id]).values()) == {0}
		assert store.recent('o') == []
	finally:
		await runs.close()
		runs.store.close()


JSON = {'Content-Type': 'application/json'}
ITEM_FIELDS = {'conversation_id', 'message_id', 'status', 'title', 'renamed', 'pinned', 'updated_at'}


def make_chat(store, owner, *questions):
	"""One finished conversation with a turn per question. Returns the receipt of the last turn."""
	parent = None
	for text in questions:
		receipt = store.submit(owner, str(uuid4()), parent, text, 10)
		assert store.finish(receipt.run_id, {'type': 'done', 'answer': 'ok'})
		parent = receipt.message_id
	return receipt


def settle(client, posted):
	client.get('/api/runs/' + posted['run_id'] + '/events')
	return posted


def start_chat(client, text, parent=None, **fields):
	response = client.post('/api/messages', json={**question(text, parent), **fields})
	assert response.status_code == 201, response.text
	return settle(client, response.json())


def edit_chat(client, posted, body):
	return client.patch('/api/conversations/' + posted['conversation_id'], json=body)


def listed(client, **params):
	response = client.get('/api/conversations', params=params)
	assert response.status_code == 200, response.text
	return [chat['message_id'] for chat in response.json()]


def become(client, token=None):
	"""Use the browser credential `token`, or a new student's when there is none. Returns the credential in use."""
	client.cookies.clear()
	if token:
		client.cookies.set(COOKIE, token)
	else:
		client.get('/')
	return client.cookies[COOKIE]


def test_a_chat_is_renamed_and_the_name_undone(tmp_path):
	with assistant(tmp_path, []) as client:
		first = start_chat(client, 'Where is the scholarship office?')
		second = start_chat(client, 'And its phone number?', first['message_id'])

		renamed = edit_chat(client, first, {'title': '  장학금 상담  '})
		assert renamed.status_code == 200 and renamed.headers['Cache-Control'] == 'no-store'
		item = renamed.json()
		assert set(item) == ITEM_FIELDS
		assert (item['title'], item['renamed'], item['pinned']) == ('장학금 상담', True, False)
		assert item['conversation_id'] == first['conversation_id'] and item['message_id'] == second['message_id']
		assert client.get('/api/conversations').json() == [item]
		assert [turn['task'] for turn in client.get('/api/messages/' + second['message_id']).json()['turns']] == [
			'Where is the scholarship office?',
			'And its phone number?',
		]

		start_chat(client, 'One more thing', second['message_id'])
		assert client.get('/api/conversations').json()[0]['title'] == '장학금 상담'

		for edge in ('x', 'x' * 80, ' ' + 'x' * 80 + ' '):
			assert edit_chat(client, first, {'title': edge}).json()['title'] == edge.strip()

		undone = edit_chat(client, first, {'title': None}).json()
		assert (undone['title'], undone['renamed']) == ('Where is the scholarship office?', False)
		assert client.get('/api/conversations').json() == [undone]


BAD_EDITS = [
	{},
	[],
	'title',
	None,
	{'title': ''},
	{'title': '   '},
	{'title': 'x' * 81},
	{'title': 5},
	{'title': ['a']},
	{'title': True},
	{'pinned': 'yes'},
	{'pinned': 1},
	{'pinned': None},
	{'name': 'x'},
	{'title': 'fine', 'color': 'red'},
	{'title': 'fine', 'pinned': 'no'},
]


def test_a_bad_chat_edit_is_refused_and_changes_nothing(tmp_path):
	with assistant(tmp_path, []) as client:
		posted = start_chat(client, 'question')
		url = '/api/conversations/' + posted['conversation_id']
		for body in BAD_EDITS:
			assert client.request('PATCH', url, content=json.dumps(body), headers=JSON).status_code == 400, body
		assert client.request('PATCH', url, content='{not json', headers=JSON).status_code == 400
		assert client.request('PATCH', url, content='{"title": "x"}').status_code == 415
		assert client.request('PATCH', url, content='{"title": "x"}', headers={'Content-Type': 'text/plain'}).status_code == 415
		[item] = client.get('/api/conversations').json()
		assert (item['title'], item['renamed'], item['pinned']) == ('question', False, False)


def test_only_the_owner_can_edit_a_chat(tmp_path):
	with assistant(tmp_path, []) as client:
		posted = start_chat(client, 'mine')
		edit_chat(client, posted, {'title': 'kept', 'pinned': True})
		before = client.get('/api/conversations').json()

		mine = client.cookies[COOKIE]
		become(client)
		assert edit_chat(client, posted, {'title': 'taken', 'pinned': False}).status_code == 404
		assert edit_chat(client, {'conversation_id': str(uuid4())}, {'title': 'x'}).status_code == 404
		assert client.get('/api/conversations').json() == []
		client.cookies.clear()
		assert edit_chat(client, posted, {'title': 'taken'}).status_code == 401

		become(client, mine)
		assert client.get('/api/conversations').json() == before
		assert client.request('PATCH', '/api/conversations/not-a-uuid', content='{}', headers=JSON).status_code == 404


def test_pinned_chats_come_first_the_newest_pin_first_then_the_rest_by_latest_activity(tmp_path):
	with assistant(tmp_path, []) as client:
		a, b, c, d = (start_chat(client, name) for name in ('alpha', 'bravo', 'charlie', 'delta'))

		def ids(*posted):
			return [p['message_id'] for p in posted]

		assert listed(client) == ids(d, c, b, a)

		pinned = edit_chat(client, a, {'pinned': True}).json()
		assert (pinned['pinned'], pinned['renamed']) == (True, False)
		edit_chat(client, c, {'pinned': True})
		assert listed(client) == ids(c, a, d, b)
		edit_chat(client, a, {'pinned': True})
		assert listed(client) == ids(c, a, d, b)

		a2 = start_chat(client, 'alpha again', a['message_id'])
		b2 = start_chat(client, 'bravo again', b['message_id'])
		assert listed(client) == ids(c, a2, b2, d)
		assert [chat['pinned'] for chat in client.get('/api/conversations').json()] == [True, True, False, False]

		edit_chat(client, a, {'title': 'Alpha'})
		assert client.get('/api/conversations').json()[1]['pinned'] is True
		edit_chat(client, c, {'pinned': False})
		assert listed(client) == ids(a2, b2, d, c)
		assert edit_chat(client, c, {'pinned': False}).json()['pinned'] is False


def test_the_list_orders_by_the_latest_turns_time_and_reports_it(tmp_path):
	store = Conversations(connect(tmp_path / 'order.db'))
	try:
		old = make_chat(store, 'o', 'x' * 200)
		new = make_chat(store, 'o', 'new question')
		both = make_chat(store, 'o', 'asked early', 'answered late')
		with store.db:
			store.db.execute('UPDATE turns SET created_at = ? WHERE run_id = ?', (2000.0, old.run_id))
			store.db.execute('UPDATE turns SET created_at = ? WHERE run_id = ?', (1000.0, new.run_id))
			store.db.execute(
				'UPDATE turns SET created_at = ? WHERE conversation_id = ? AND parent_id IS NULL', (500.0, both.conversation_id)
			)
			store.db.execute('UPDATE turns SET created_at = ? WHERE run_id = ?', (3000.0, both.run_id))
		items = store.recent('o')
		assert [item['message_id'] for item in items] == [both.message_id, old.message_id, new.message_id]
		assert [item['updated_at'] for item in items] == [3000.0, 2000.0, 1000.0]
		assert all(set(item) == ITEM_FIELDS and item['status'] == 'done' for item in items)
		assert items[1]['title'] == 'x' * 120 and items[0]['title'] == 'asked early'
	finally:
		store.close()


def test_the_list_keeps_every_pinned_chat_and_the_latest_fifty_others(tmp_path):
	store = Conversations(connect(tmp_path / 'fifty.db'))
	try:
		made = [make_chat(store, 'o', f'question {n}') for n in range(60)]
		for receipt in made[:2]:
			store.edit_chat('o', receipt.conversation_id, {'pinned': True})
		items = store.recent('o')
		assert [item['message_id'] for item in items] == [made[1].message_id, made[0].message_id] + [
			receipt.message_id for receipt in reversed(made[10:])
		]
	finally:
		store.close()


def test_search_looks_in_titles_and_every_question_ignoring_case_and_taking_wildcards_literally(tmp_path):
	store = Conversations(connect(tmp_path / 'search.db'))
	try:
		dorm = make_chat(store, 'o', 'Dormitory fees?', 'And the SCHOLARSHIP deadline?')
		bus = make_chat(store, 'o', 'Shuttle bus times')
		plan = make_chat(store, 'o', 'unrelated first question')
		store.edit_chat('o', plan.conversation_id, {'title': 'My 100% plan'})
		under = make_chat(store, 'o', 'file a_b please')
		plain = make_chat(store, 'o', 'file axb please')
		cafe = make_chat(store, 'o', 'Café hours')
		theirs = make_chat(store, 'x', 'Scholarship secrets', 'Dormitory secrets')

		def found(query, owner='o'):
			return [item['message_id'] for item in store.recent(owner, query)]

		assert found('scholarship') == [dorm.message_id]
		assert found('DORMITORY FEES') == [dorm.message_id]
		assert found('shuttle') == [bus.message_id]
		assert found('plan') == [plan.message_id]
		assert found('UNRELATED') == [plan.message_id]
		assert found('%') == found('100%') == [plan.message_id]
		assert found('a_b') == found('_') == [under.message_id]
		assert found('axb') == [plain.message_id] and found('file') == [plain.message_id, under.message_id]
		assert found('CAFÉ') == [cafe.message_id]
		assert found('no such chat') == []
		assert found('secrets') == [] and found('secrets', 'x') == [theirs.message_id]
		assert store.recent('o', 'dorm')[0].keys() == ITEM_FIELDS
		assert store.recent('o', 'dorm')[0]['title'] == 'Dormitory fees?'
		assert [item['message_id'] for item in store.recent('o', None)] == [
			cafe.message_id,
			plain.message_id,
			under.message_id,
			plan.message_id,
			bus.message_id,
			dorm.message_id,
		]
	finally:
		store.close()


def test_a_search_shows_the_pinned_matches_first_and_at_most_fifty_chats(tmp_path):
	store = Conversations(connect(tmp_path / 'found.db'))
	try:
		made = [make_chat(store, 'o', f'match {n}') for n in range(60)]
		bystander = make_chat(store, 'o', 'something else')
		for receipt in (made[3], bystander):
			store.edit_chat('o', receipt.conversation_id, {'pinned': True})
		assert [item['pinned'] for item in store.recent('o', 'match')] == [True] + [False] * 49
		found = [item['message_id'] for item in store.recent('o', 'match')]
		assert found == [made[3].message_id] + [receipt.message_id for receipt in reversed(made[11:])]
		assert [item['message_id'] for item in store.recent('o', 'else')] == [bystander.message_id]
	finally:
		store.close()


def test_the_list_route_takes_a_trimmed_search_of_up_to_a_hundred_characters(tmp_path):
	with assistant(tmp_path, []) as client:
		scholarship = start_chat(client, 'Scholarship deadline')
		shuttle = start_chat(client, 'Shuttle times')
		assert listed(client, q='schol') == [scholarship['message_id']]
		assert listed(client, q='  SHUTTLE  ') == [shuttle['message_id']]
		assert listed(client, q='nothing') == []
		for blank in ('', '   '):
			assert listed(client, q=blank) == [shuttle['message_id'], scholarship['message_id']]
		assert listed(client, q='x' * 100) == [] and listed(client, q=' ' + 'x' * 100 + ' ') == []
		too_long = client.get('/api/conversations', params={'q': 'x' * 101})
		assert too_long.status_code == 400 and 'message' in too_long.json()

		client.cookies.clear()
		assert client.get('/api/conversations', params={'q': 'schol'}).status_code == 401
		client.get('/')
		assert listed(client, q='schol') == []


def test_deleting_chats_removes_their_names_and_pins_too(tmp_path):
	store = Conversations(connect(tmp_path / 'names.db'))
	try:
		first, second, theirs = make_chat(store, 'o', 'a'), make_chat(store, 'o', 'b'), make_chat(store, 'x', 'c')
		for owner, receipt in (('o', first), ('o', second), ('x', theirs)):
			store.edit_chat(owner, receipt.conversation_id, {'title': 'named', 'pinned': True})

		def named(owner):
			return [row[0] for row in store.db.execute('SELECT conversation_id FROM chats WHERE owner = ?', (owner,))]

		store.delete('o', first.conversation_id)
		assert named('o') == [second.conversation_id] and named('x') == [theirs.conversation_id]
		with pytest.raises(NotFound):
			store.edit_chat('o', first.conversation_id, {'title': 'back from the dead'})
		assert named('o') == [second.conversation_id]

		assert store.delete_all('o') == [second.run_id]
		assert named('o') == [] and named('x') == [theirs.conversation_id]
		assert store.recent('o') == [] and [item['message_id'] for item in store.recent('x')] == [theirs.message_id]
		assert store.delete_all('o') == []
	finally:
		store.close()


def test_deleting_every_chat_removes_all_that_was_saved_for_this_owner_only(tmp_path):
	store = Conversations(connect(tmp_path / 'everything.db'))
	try:
		first = worked_turn(store, 'o', 'a1')
		second = worked_turn(store, 'o', 'a2', 'a1')
		other = worked_turn(store, 'o', 'b1')
		theirs = worked_turn(store, 'x', 'c1')
		assert sorted(store.delete_all('o')) == sorted([first.run_id, second.run_id, other.run_id])
		assert set(saved_rows(store, [first.run_id, second.run_id, other.run_id]).values()) == {0}
		assert set(saved_rows(store, [theirs.run_id]).values()) == {1}
		assert store.snapshot('x', 'c1')['turns'][0]['steps'] == ['step of c1']
	finally:
		store.close()


def delete_all_request(client, **headers):
	return client.request('DELETE', '/api/conversations', headers=headers or JSON)


def test_deleting_every_chat_stops_running_and_queued_work_and_leaves_other_students_alone(tmp_path):
	started, cancelled = threading.Event(), threading.Event()

	async def driver(task, max_steps, emit):
		if task.text != 'slow one':
			return {'type': 'done', 'answer': 'quick'}
		emit('Looking')
		started.set()
		try:
			await asyncio.Event().wait()
		finally:
			cancelled.set()

	app = build_app(database=tmp_path / 'all.sqlite3', driver=driver)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		client.get('/')
		finished = start_chat(client, 'quick one')
		edit_chat(client, finished, {'title': 'named', 'pinned': True})
		running = client.post('/api/messages', json=question('slow one')).json()
		assert started.wait(5)
		queued = client.post('/api/messages', json=question('queued one')).json()
		statuses = {chat['message_id']: chat['status'] for chat in client.get('/api/conversations').json()}
		assert statuses[running['message_id']] == 'running' and statuses[queued['message_id']] == 'queued'

		mine = client.cookies[COOKIE]
		theirs_token = become(client)
		theirs = start_chat(client, 'their quick one')
		edit_chat(client, theirs, {'pinned': True})
		become(client, mine)

		assert client.request('DELETE', '/api/conversations').status_code == 415
		client.cookies.clear()
		assert delete_all_request(client).status_code == 401
		become(client, mine)
		assert len(client.get('/api/conversations').json()) == 3 and not cancelled.is_set()

		gone = delete_all_request(client)
		assert gone.status_code == 204 and gone.content == b'' and gone.headers['Cache-Control'] == 'no-store'
		assert cancelled.is_set()
		assert client.get('/api/conversations').json() == []
		for posted in (finished, running, queued):
			assert client.get('/api/messages/' + posted['message_id']).status_code == 404
			assert client.get('/api/runs/' + posted['run_id'] + '/events').status_code == 404
		assert edit_chat(client, finished, {'pinned': False}).status_code == 404
		assert delete_all_request(client).status_code == 204

		again = start_chat(client, 'quick one again')
		assert listed(client) == [again['message_id']]

		become(client, theirs_token)
		assert listed(client) == [theirs['message_id']]
		assert client.get('/api/conversations').json()[0]['pinned'] is True


def test_a_database_from_before_chat_names_and_retries_still_opens(tmp_path):
	path = tmp_path / 'old.db'
	store = Conversations(connect(path))
	receipt = make_chat(store, 'o', 'old')
	store.db.execute('ALTER TABLE turns DROP COLUMN retry')
	store.db.execute('ALTER TABLE turns DROP COLUMN public_only')
	store.db.execute('DROP TABLE chats')
	store.close()
	store = Conversations(connect(path))
	try:
		assert [(item['title'], item['renamed'], item['pinned']) for item in store.recent('o')] == [('old', False, False)]
		assert store.snapshot('o', receipt.message_id)['turns'][0]['retry'] is False
		assert store.question('o', receipt, 'old', 'en') == Question('old')
		assert store.edit_chat('o', receipt.conversation_id, {'pinned': True})['pinned'] is True
		again = store.submit('o', 'm2', receipt.message_id, 'old', 10, retry=True)
		assert store.question('o', again, 'old', 'en').retry is True
	finally:
		store.close()


def retry_request(posted, **fields):
	return {'message_id': str(uuid4()), 'parent_id': posted['message_id'], 'retry_of': posted['message_id'], **fields}


def test_a_retry_asks_the_same_question_again_with_the_same_notices_and_a_flag(tmp_path):
	calls, asked = [], []
	known = {notice['key']: notice for notice in BOTH}

	async def background(key):
		asked.append(key)
		return known.get(key)

	keys = [notice['key'] for notice in BOTH]
	with assistant(tmp_path, calls) as client:
		client.app.state.notice_background = background
		first = start_chat(client, '언제까지야?', notice_keys=keys)
		assert asked == keys

		reply = client.post('/api/messages', json=retry_request(first))
		assert reply.status_code == 201
		again = settle(client, reply.json())
		assert again['conversation_id'] == first['conversation_id'] and again['message_id'] != first['message_id']
		assert asked == keys

		assert [call.retry for call in calls] == [False, True]
		assert (calls[1].text, calls[1].notices) == ('언제까지야?', tuple(BOTH))
		prompt = json.loads(calls[1].prompt())
		assert prompt['retry'] is True and prompt['latest_user_message'] == '언제까지야?' and prompt['background_notices'] == BOTH
		assert 'retry' not in json.loads(calls[0].prompt())
		goal = Goal(objective='ask', checks=['when?'], constraints=[], unknowns=[], plan=[])
		assert browser_task(calls[1], goal).count(RETRY_NOTE) == 1 and RETRY_NOTE not in browser_task(calls[0], goal)

		turns = client.get('/api/messages/' + again['message_id']).json()['turns']
		assert [(turn['retry'], turn['task']) for turn in turns] == [(False, '언제까지야?'), (True, '언제까지야?')]
		assert turns[0]['notices'] == turns[1]['notices'] == [NOTICE_LABEL, OTHER_LABEL]
		assert listed(client) == [again['message_id']]

		third = client.post(
			'/api/messages',
			json=retry_request(again, task='something else', notice_keys=['unknown:1'], max_steps=7),
		)
		assert third.status_code == 201
		settle(client, third.json())
		assert (calls[2].text, calls[2].notices, calls[2].retry) == ('언제까지야?', tuple(BOTH), True)
		assert client.get('/api/runs/' + third.json()['run_id'] + '/research').json()['max_steps'] == 7
		assert asked == keys


def test_a_retry_is_refused_unless_it_repeats_the_message_it_follows(tmp_path):
	calls = []
	with assistant(tmp_path, calls) as client:
		first = start_chat(client, 'first question')
		latest = start_chat(client, 'second question', first['message_id'])
		message, unknown = str(uuid4()), str(uuid4())
		refused = [
			{'message_id': message, 'retry_of': latest['message_id']},
			{'message_id': message, 'parent_id': None, 'retry_of': latest['message_id']},
			{'message_id': message, 'parent_id': latest['message_id'], 'retry_of': first['message_id']},
			{'message_id': message, 'parent_id': first['message_id'], 'retry_of': latest['message_id']},
			{'message_id': message, 'parent_id': latest['message_id'], 'retry_of': 'bad'},
			{'message_id': message, 'parent_id': latest['message_id'], 'retry_of': 5},
			{'message_id': message, 'parent_id': unknown, 'retry_of': unknown},
			{**retry_request(latest), 'max_steps': 0},
			{**retry_request(latest), 'max_steps': False},
			{'message_id': message, 'parent_id': latest['message_id'], 'retry_of': None},
		]
		for body in refused:
			assert client.post('/api/messages', json=body).status_code == 400, body
		assert client.post('/api/messages', json=retry_request(first)).status_code == 409
		assert len(calls) == 2

		mine = client.cookies[COOKIE]
		become(client)
		assert client.post('/api/messages', json=retry_request(latest)).status_code == 400
		assert listed(client) == []
		become(client, mine)
		assert listed(client) == [latest['message_id']] and len(calls) == 2

		reply = client.post('/api/messages', json=retry_request(latest))
		assert reply.status_code == 201
		settle(client, reply.json())
		assert len(calls) == 3 and calls[2].retry and calls[2].text == 'second question'


def test_the_search_is_as_thorough_as_the_student_chose_for_this_message(tmp_path):
	calls = []
	with assistant(tmp_path, calls) as client:
		usual = start_chat(client, 'When is the deadline?')
		chosen = start_chat(client, 'And for transfers?', usual['message_id'], thorough=True)
		again = client.post('/api/messages', json=retry_request(chosen, thorough=True))
		settle(client, again.json())
		settle(client, client.post('/api/messages', json=retry_request(again.json())).json())
		assert [(call.thorough, call.retry) for call in calls] == [(False, False), (True, False), (True, True), (False, True)]
		refused = {**question('And the fee?'), 'thorough': 'yes'}
		assert client.post('/api/messages', json=refused).status_code == 400 and len(calls) == 4


def test_a_retry_is_idempotent_by_message_id(tmp_path):
	calls = []
	with assistant(tmp_path, calls) as client:
		first = start_chat(client, 'first question')
		body = retry_request(first)
		created = client.post('/api/messages', json=body)
		assert created.status_code == 201
		settle(client, created.json())
		replay = client.post('/api/messages', json=body)
		assert replay.status_code == 200 and replay.json() == created.json() and len(calls) == 2
		assert client.post('/api/messages', json={**body, 'max_steps': 3}).status_code == 409
		plain = {'message_id': body['message_id'], 'parent_id': first['message_id'], 'task': 'first question'}
		assert client.post('/api/messages', json=plain).status_code == 409
		assert len(calls) == 2


def test_a_retry_waits_for_a_turn_that_is_still_being_researched(tmp_path):
	started = threading.Event()

	async def driver(task, max_steps, emit):
		started.set()
		if task.retry:
			return {'type': 'done', 'answer': 'again'}
		await asyncio.Event().wait()

	app = build_app(database=tmp_path / 'busy.sqlite3', driver=driver)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		client.get('/')
		first = client.post('/api/messages', json=question('slow one')).json()
		assert started.wait(5)
		body = retry_request(first)
		busy = client.post('/api/messages', json=body)
		assert busy.status_code == 409
		assert client.get('/api/conversations').json()[0]['status'] == 'running'

		assert client.post('/api/runs/' + first['run_id'] + '/stop', json={}).status_code == 204
		reply = client.post('/api/messages', json=body)
		assert reply.status_code == 201
		events = [json.loads(line) for line in client.get('/api/runs/' + reply.json()['run_id'] + '/events').text.splitlines()]
		assert events[-1]['answer'] == 'again'


ASKS = {
	'type': 'done',
	'decision': 'answer',
	'completion': 'clarify',
	'answer': 'Which route?',
	'clarification': {'choices': ['Campus', 'Station']},
}
ANSWERED = {'type': 'done', 'decision': 'answer', 'answer': 'Every ten minutes.'}


@pytest.fixture
def paused(tmp_path):
	"""A chat that waits for a detail about an attached notice, and a way to go on with it."""
	store = Conversations(connect(tmp_path / 'paused.sqlite'))
	last = store.submit('o', 'm0', None, 'Shuttle?', 10, [NOTICE])
	store.finish(last.run_id, ASKS)

	def send(text, result=None, **options):
		nonlocal last
		last = store.submit('o', str(uuid4()), last.message_id, text, 10, **options)
		question = store.question('o', last, text, 'en')
		if result:
			store.finish(last.run_id, result)
		return question

	yield send
	store.close()


def test_a_reply_can_point_at_one_of_the_suggested_choices(paused):
	question = paused('the second one')
	asked = {'role': 'assistant', 'text': 'Which route?', 'suggested_replies': ['Campus', 'Station']}
	assert question.history[-1] == question.approved_history[-1] == asked


def test_a_reply_to_our_question_is_still_about_the_attached_notice(paused):
	assert [n['key'] for n in paused('Campus', ANSWERED).notices] == [NOTICE['key']]
	assert [n['key'] for n in paused('Campus', ANSWERED, retry=True).notices] == [NOTICE['key']]
	assert paused('And the library?').notices == ()


@pytest.mark.parametrize('ending', ['superseded', 'stopped', 'error', 'interrupted'])
def test_a_reply_without_an_answer_does_not_let_the_app_ask_again(paused, ending):
	paused('Campus', {'type': ending})
	question = paused('Campus, today please', ANSWERED)
	assert question.after_clarification and [n['key'] for n in question.notices] == [NOTICE['key']]
	assert not paused('And the library?').after_clarification


def test_a_skill_also_counts_for_a_reply_to_our_question_and_for_asking_again(tmp_path):
	store = Conversations(connect(tmp_path / 'skills.sqlite'))
	last = None

	def skill(text, result, **options):
		nonlocal last
		last = store.submit('o', str(uuid4()), last and last.message_id, text, 10, **options)
		question = store.question('o', last, text, 'ko')
		store.finish(last.run_id, result)
		assert question.text == text
		return question.skill and question.skill.names[1]

	try:
		assert skill('/요약', ASKS) == 'summary'
		assert skill('장학금 공지', {'type': 'stopped'}) == 'summary'
		assert skill('장학금 공지요', ANSWERED) == 'summary'
		assert skill('장학금 공지요', ANSWERED, retry=True) == 'summary'
		assert skill('버스는 언제 와?', ANSWERED) is None
		assert skill('/eligible 근로', ASKS) == 'eligible'
		assert skill('/checklist 국가근로', ANSWERED) == 'checklist'
	finally:
		store.close()


def test_every_later_message_of_a_chat_can_change_its_latest_roadmap(tmp_path):
	store = Conversations(connect(tmp_path / 'roadmaps.sqlite'))

	def ask(owner, text, parent=None, **result):
		turn = store.submit(owner, str(uuid4()), parent, text, 10)
		question = store.question(owner, turn, text, 'en')
		store.finish(turn.run_id, ANSWERED | result)
		return turn.message_id, question

	def drawn(goal):
		return {'roadmap': {'goal': goal}, 'sources': [{'url': f'https://example.org/{goal}'}], 'application': {'title': goal}}

	try:
		first, question = ask('o', '@roadmap Marketer', **drawn('Marketer'))
		assert question.roadmap is None and store.has_roadmap('o', first)
		second, question = ask('o', 'Which bus goes there?', first)
		assert question.roadmap == {name: drawn('Marketer')[name] for name in ('roadmap', 'sources')}
		# The next question of any kind gets the words of the answer, and never the form in which it is kept.
		assert 'example.org' not in question.prompt() and question.history[-1] == {
			'role': 'assistant',
			'text': ANSWERED['answer'],
		}
		third, _ = ask('o', '@roadmap I passed N2', second, **drawn('Marketer with N2'))
		_, question = ask('o', '@roadmap No exchange', third)
		assert question.roadmap['roadmap'] == {'goal': 'Marketer with N2'}
		other, question = ask('o', '@roadmap Pilot')
		assert question.roadmap is None and not store.has_roadmap('o', other)
		assert not store.has_roadmap('somebody else', first)
	finally:
		store.close()


def test_only_repeating_the_paused_question_counts_as_going_on_without_the_detail(paused):
	stopped = {'type': 'stopped'}
	assert not paused('Campus', stopped).skipped
	assert not paused('Campus', stopped, retry=True).skipped
	assert paused('Shuttle?', stopped, retry=True, notices=[NOTICE]).skipped
	assert paused('Shuttle?', ANSWERED, retry=True, notices=[NOTICE]).skipped
	assert not paused('Shuttle?', retry=True, notices=[NOTICE]).skipped
