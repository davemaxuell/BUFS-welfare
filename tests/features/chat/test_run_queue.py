"""Bounded scheduling, private stream replay and interrupted usage. No model or browser needed."""

import asyncio
import json
import sqlite3
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient

from app.core.database import connect
from app.core.queue import QueueFull
from app.features.chat import conversations
from app.features.chat.conversations import Conflict, Conversations, NotFound
from app.features.chat.runs import ROADMAPS_WAITING, Runs
from app.main import build_app
from app.research.limits import RunLimits, RunMeter
from app.research.search import public_search
from tests.support.research import question, reply


def record_usage(emit, *, pending=False):
	meter = RunMeter(RunLimits(max_tokens=500), 6, emit)
	meter.pending = 1
	meter.stages['goal']['requests'] = 1
	meter.receipt('goal', reply('Never stream this.'))
	if pending:
		meter.steps = 1
		meter.pending = 1
		meter.stages['research']['requests'] = 1
		meter.emit()
	return meter


@pytest.mark.parametrize(('workers', 'size'), [(0, 4), (1.5, 4), (True, 2), (1, -1), (1, False)])
def test_bad_capacity_rejected_before_opening_database(tmp_path, workers, size):
	path = tmp_path / 'invalid.db'
	with pytest.raises(ValueError):
		build_app(database=path, workers=workers, queue_size=size)
	assert not path.exists()


@pytest.mark.asyncio
async def test_fifo_skips_busy_owner_and_holds_slot_through_cleanup(tmp_path):
	started = asyncio.Queue()
	cleanup, closing = asyncio.Event(), asyncio.Event()

	async def drive(question, steps, emit):
		await started.put(question.text)
		try:
			await asyncio.Event().wait()
		finally:
			if question.text == 'a':
				closing.set()
				await cleanup.wait()

	store = Conversations(connect(tmp_path / 'queue.db'))
	runs = Runs(store, drive, workers=2, queue_size=3)
	try:
		async with asyncio.timeout(5):
			a = runs.submit('A', 'm', None, 'a', 6)
			a2 = runs.submit('A', 'n', None, 'a2', 6)
			b = runs.submit('B', 'm', None, 'b', 6)
			c = runs.submit('C', 'm', None, 'c', 6)
			d = runs.submit('D', 'm', None, 'd', 6)
			assert [await started.get(), await started.get()] == ['a', 'b']
			assert runs.queue.position(a2.run_id) == 1 and runs.queue.position(c.run_id) == 2
			assert store.run('A', a2.run_id)['started_at'] is None
			stream = runs.events('D', d.run_id, 0)
			assert json.loads(await anext(stream))['queue_position'] == 3
			runs.stop('A', a.run_id)
			await closing.wait()
			runs.stop('A', a.run_id)
			assert len(runs.queue.active) == 2 and started.empty()
			runs.stop('B', b.run_id)
			assert await started.get() == 'c'
			assert json.loads(await anext(stream))['queue_position'] == 2
			assert store.run('A', a2.run_id)['status'] == 'queued'
			cleanup.set()
			assert await started.get() == 'a2'
			assert json.loads(await anext(stream))['queue_position'] == 1
			runs.stop('D', d.run_id)
			assert json.loads(await anext(stream))['type'] == 'stopped'
			assert started.empty()
	finally:
		cleanup.set()
		await runs.close()
		runs.store.close()
	assert not runs.queue.active and not runs.queue.waiting and not runs.queue.jobs


@pytest.mark.asyncio
async def test_capacity_is_atomic_and_replacing_a_waiting_turn_reuses_its_place(tmp_path):
	calls = asyncio.Queue()

	async def drive(question, steps, emit):
		await calls.put(question)
		await asyncio.Event().wait()

	store = Conversations(connect(tmp_path / 'full.db'))
	runs = Runs(store, drive, workers=1, queue_size=1)
	try:
		async with asyncio.timeout(5):
			a = runs.submit('A', 'm', None, 'a', 3)
			b = runs.submit('B', 'm', None, 'b', 3)
			assert (await calls.get()).text == 'a'
			assert runs.submit('B', 'm', None, 'b', 3).run_id == b.run_id
			with pytest.raises(Conflict):
				runs.submit('B', 'm', None, 'x', 3)
			with pytest.raises(QueueFull):
				runs.submit('C', 'm', None, 'c', 3)
			with pytest.raises(QueueFull):
				runs.submit('A', 'new', 'm', 'a2', 3)
			assert store.run('A', a.run_id)['status'] == 'running'
			with pytest.raises(NotFound):
				store.snapshot('A', 'new')
			with pytest.raises(NotFound):
				store.snapshot('C', 'm')
			b2 = runs.submit('B', 'new', 'm', 'b2', 3)
			assert store.run('B', b.run_id)['status'] == 'superseded'
			assert list(runs.queue.waiting) == [b2.run_id]
			runs.stop('A', a.run_id)
			start = await calls.get()
			assert start.text == 'b2' and start.history == [{'role': 'user', 'text': 'b'}]
			assert calls.empty()
	finally:
		await runs.close()
		runs.store.close()


@pytest.mark.asyncio
async def test_nobody_waits_for_a_roadmap_except_another_roadmap(tmp_path, monkeypatch):
	monkeypatch.setattr(public_search, 'credentials', lambda: 'made-up-key')
	started = asyncio.Queue()

	async def drive(question, steps, emit):
		emit('Roadmap: the plan')
		await started.put(question.text)
		if question.text == '@roadmap':
			return {'type': 'done', 'answer': 'Which job?', 'clarification': {'choices': []}}
		await asyncio.Event().wait()

	store = Conversations(connect(tmp_path / 'roadmaps.db'))
	runs = Runs(store, drive, workers=1, queue_size=1)
	try:
		async with asyncio.timeout(5):
			asked = runs.submit('A', 'bare', None, '@roadmap', 6)
			assert await started.get() == '@roadmap'
			await runs.roadmaps.jobs[asked.run_id]
			# The reply to our question is a roadmap too, although it does not name it.
			first = runs.submit('A', 'goal', 'bare', 'Marketer in Japan', 6)
			assert await started.get() == 'Marketer in Japan'
			assert [row['text'] for row in store.steps(first.run_id)] == ['Roadmap: the plan']
			second = runs.submit('B', 'm', None, '@로드맵 간호사 in Germany', 6)
			assert (runs.position(first.run_id), runs.position(second.run_id)) == (None, 1)
			assert json.loads(await anext(runs.events('B', second.run_id, 0)))['queue_position'] == 1
			# The same student can ask something else meanwhile.
			runs.submit('A', 'other', None, 'When does the semester start?', 6)
			assert await started.get() == 'When does the semester start?'
			runs.stop('A', first.run_id)
			assert await started.get() == '@로드맵 간호사 in Germany'
			# Another message in the chat ends the roadmap, and is an ordinary question unless it says otherwise.
			working = runs.roadmaps.jobs[second.run_id]
			instead = runs.submit('B', 'n', 'm', 'Never mind. When is the library open?', 6)
			await asyncio.wait([working])
			assert store.run('B', second.run_id)['status'] == 'superseded' and runs.position(instead.run_id) == 1
			for n in range(1 + ROADMAPS_WAITING):
				runs.submit(f'student {n}', 'm', None, '@roadmap Pilot', 6)
			with pytest.raises(QueueFull):
				runs.submit('one more', 'm', None, '@roadmap Pilot', 6)
	finally:
		await runs.close()
		runs.store.close()
	assert not runs.roadmaps.active and not runs.roadmaps.waiting and not runs.roadmaps.jobs


@pytest.mark.asyncio
async def test_cancel_before_first_await_and_shutdown_do_not_leave_slots_or_retry(tmp_path):
	path = tmp_path / 'immediate.db'
	calls = asyncio.Queue()

	async def drive(question, steps, emit):
		await calls.put(question.text)
		await asyncio.Event().wait()

	runs = Runs(Conversations(connect(path)), drive, workers=1, queue_size=1)
	try:
		a = runs.submit('A', 'm', None, 'a', 6)
		runs.stop('A', a.run_id)
		b = runs.submit('B', 'm', None, 'b', 6)
		assert await asyncio.wait_for(calls.get(), 2) == 'b'
		c = runs.submit('C', 'm', None, 'c', 6)
	finally:
		await runs.close()
		runs.store.close()
	assert calls.empty() and not runs.queue.jobs
	store = Conversations(connect(path))
	try:
		for owner, receipt, status in [('A', a, 'stopped'), ('B', b, 'interrupted'), ('C', c, 'interrupted')]:
			assert store.run(owner, receipt.run_id)['status'] == status
			assert not store.submit(owner, 'm', None, owner.lower(), 6).created
	finally:
		store.close()


@pytest.mark.asyncio
async def test_running_receipts_resume_independently_of_step_cursor_and_stop_is_final(tmp_path):
	ready = asyncio.Event()

	async def drive(question, steps, emit):
		emit('step one')
		meter = record_usage(emit, pending=True)
		ready.set()
		try:
			await asyncio.Event().wait()
		finally:
			meter.receipt('research', reply('not part of a stopped run'))

	store = Conversations(connect(tmp_path / 'events.db'))
	runs = Runs(store, drive)
	try:
		receipt = runs.submit('A', 'm', None, 'hello', 6)
		key = receipt.run_id
		await asyncio.wait_for(ready.wait(), 2)
		with pytest.raises(NotFound):
			await anext(runs.events('B', key, 0))
		for _ in range(2):
			stream = runs.events('A', key, 1)
			assert json.loads(await anext(stream))['type'] == 'running'
			usage = json.loads(await anext(stream))
			assert usage['type'] == 'usage' and usage['in_flight'] == 1 and usage['steps'] == 1
			assert usage['requests'] == 2 and 'Never stream' not in str(usage)
			await stream.aclose()
		assert store.research('A', key)['steps_used'] == 1
		runs.stop('A', key)
		await runs.queue.jobs[key]
		result = store.snapshot('A', 'm')['turns'][0]['result']
		assert result['type'] == 'stopped' and result['usage_incomplete']
		assert result['tokens'] == usage['tokens'] and result['cost_usd'] == usage['cost_usd']
		assert result['queue_seconds'] >= 0 and result['steps'] == 1
		assert [json.loads(line) async for line in runs.events('A', key, 1)] == [result]
	finally:
		await runs.close()
		runs.store.close()


def test_queue_wait_excludes_active_time_and_queued_stops_have_no_model_usage(tmp_path, monkeypatch):
	now = 1000
	monkeypatch.setattr(conversations, 'time', SimpleNamespace(time=lambda: now))
	store = Conversations(connect(tmp_path / 'clock.db'))
	try:
		a = store.submit('A', 'm', None, 'a', 6)
		b = store.submit('B', 'm', None, 'b', 6)
		now += 19
		store.finish(a.run_id, {'type': 'stopped'})
		store.start(b.run_id)
		now += 7
		meter = record_usage(lambda update: store.save_usage(b.run_id, update.data))
		meter.pending = 1
		meter.stages['vision']['requests'] = 1
		meter.receipt('vision', reply('image'))
		store.finish(b.run_id, {'type': 'stopped'})
		queued = store.snapshot('A', 'm')['turns'][0]['result']
		active = store.snapshot('B', 'm')['turns'][0]['result']
		assert queued['queue_seconds'] == active['queue_seconds'] == 19
		assert queued['seconds'] == 0 and 'tokens' not in queued and 'cost_usd' not in queued
		assert active['seconds'] == 7 and active['vision_tokens']['input'] == 100 and active['tokens']['input'] == 200
	finally:
		store.close()


def test_restart_migrates_older_links_and_retains_last_known_usage(tmp_path):
	path = tmp_path / 'restart.db'
	store = Conversations(connect(path))
	earlier = store.submit('A', 'old', None, 'old', 6)
	store.finish(earlier.run_id, {'type': 'done', 'answer': 'saved'})
	store.close()
	with sqlite3.connect(path) as db:
		db.execute('ALTER TABLE turns DROP COLUMN usage')
	db.close()
	store = Conversations(connect(path))
	try:
		receipt = store.submit('A', 'new', 'old', 'follow up', 6)
		store.start(receipt.run_id)
		meter = record_usage(lambda update: store.save_usage(receipt.run_id, update.data), pending=True)
	finally:
		store.close()
	store = Conversations(connect(path))
	try:
		old, new = store.snapshot('A', 'new')['turns']
		assert old['usage'] is None and old['result']['answer'] == 'saved'
		assert new['status'] == 'interrupted' and new['result']['tokens'] == meter.tokens
		assert new['result']['usage_incomplete'] and new['usage']['usage_incomplete'] and not new['usage']['in_flight']
		assert not store.submit('A', 'new', 'old', 'follow up', 6).created
	finally:
		store.close()


def test_json_queue_rejection_is_retryable_does_not_create_a_turn_and_preserves_the_parent(tmp_path):
	async def drive(question, steps, emit):
		await asyncio.Event().wait()

	app = build_app(database=tmp_path / 'http.db', driver=drive, workers=1, queue_size=0)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		client.get('/')
		first = question('First')
		response = client.post('/api/messages', json=first)
		assert response.status_code == 201
		key = response.json()['run_id']
		assert client.post('/api/messages', json=first).status_code == 200
		second = question('Retry me', first['message_id'])
		rejected = client.post('/api/messages', json=second)
		assert rejected.status_code == 429 and int(rejected.headers['Retry-After']) > 0
		assert rejected.headers['Cache-Control'] == 'no-store'
		assert client.get('/api/messages/' + second['message_id']).status_code == 404
		assert client.get('/api/messages/' + first['message_id']).json()['turns'][0]['status'] == 'running'
		assert client.post('/api/runs/' + key + '/stop', json={}).status_code == 204
		assert client.post('/api/messages', json=second).status_code == 201
