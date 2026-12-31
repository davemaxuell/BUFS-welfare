"""Opt-in watches use only the public lineup and the student's stated interest."""

from datetime import timedelta

import pytest
from starlette.testclient import TestClient

from app.core.database import connect
from app.core.spending import DailyLimits, Spending, payer
from app.features.notices import watches
from app.features.notices._match import Chosen
from app.features.notices.watches import Topic, Watches
from app.main import build_app
from tests.support.notices import NOW, keep, pick

TOPIC = Topic(topic='Study abroad', days=7)


@pytest.fixture
def topics(tmp_path, monkeypatch):
	monkeypatch.setattr(watches, 'seoul_now', lambda: NOW)
	monkeypatch.setattr(watches, 'BY_ID', {'fake.a'})
	db = connect(tmp_path / 'test.sqlite3')
	calls = []

	async def compare(facts, picks, today):
		assert payer() is not None
		calls.append((facts, [p.post.key for p in picks], today))
		return Chosen(keys=['fake.a:2'], suits=['fake.a:1', 'fake.a:3', 'invented'])

	store = Watches(db, Spending(db), tmp_path / 'notices', compare)
	try:
		yield store, calls
	finally:
		db.close()


@pytest.mark.asyncio
async def test_watches_only_compare_new_or_changed_open_notices_and_keep_the_read_state_across_restarts(topics):
	store, calls = topics
	one, two = pick(1, 'All', title='Exchange'), pick(2, 'Seniors')
	keep(store.home, one, two, pick(4, 'Closed', deadline=NOW.date() - timedelta(days=1)))
	await store.tick()
	assert calls == []
	store.add('a', TOPIC)
	await store.tick()
	assert calls == [({'note': 'Study abroad'}, ['fake.a:1', 'fake.a:2'], NOW.date())]
	(watch,) = store.list_for('a')
	assert watch['status'] == 'ready' and watch['until'] == '2026-12-28'
	(match,) = watch['matches']
	assert match['key'] == 'fake.a:1' and match['unread']
	assert store.read('a', watch['id'], {match['version']})
	store = Watches(store.db, store.spending, store.home, store.ask)
	await store.tick()
	assert len(calls) == 1 and not store.list_for('a')[0]['matches'][0]['unread']
	keep(store.home, one, pick(2, 'All'), pick(3, 'Anyone'))
	await store.tick()
	assert calls[-1][1] == ['fake.a:2', 'fake.a:3']
	assert [m['unread'] for m in store.list_for('a')[0]['matches']] == [False, True]
	keep(store.home, pick(1, 'All', title='Updated exchange'))
	await store.tick()
	assert store.read('a', watch['id'], {match['version']})
	(updated,) = store.list_for('a')[0]['matches']
	assert updated['version'] != match['version'] and updated['unread']


@pytest.mark.asyncio
async def test_expiry_and_the_daily_limit_prevent_new_requests(topics, monkeypatch):
	store, calls = topics
	keep(store.home, pick(1, 'All'))
	store.add('a', TOPIC)
	store.spending = Spending(store.db, DailyLimits(student=0))
	await store.tick()
	assert store.list_for('a')[0]['status'] == 'limit'
	store.spending = Spending(store.db)
	monkeypatch.setattr(watches, 'seoul_now', lambda: NOW + timedelta(days=7))
	assert store.list_for('a') == []
	await store.tick()
	assert calls == []
	assert not store.db.execute('SELECT * FROM notice_watches').fetchall()


@pytest.mark.asyncio
async def test_a_failed_check_can_retry_and_stopping_during_the_comparison_cannot_bring_the_watch_back(topics, caplog):
	store, calls = topics
	keep(store.home, pick(1, 'All'))
	store.add('a', TOPIC)
	store.add('b', TOPIC)

	async def failed(*args):
		raise ValueError('Student text')

	store.ask = failed
	await store.tick()
	assert store.list_for('a')[0]['status'] == 'delayed'
	assert 'Student text' not in caplog.text

	async def stopped(*args):
		calls.append(True)
		store.remove('a', store.list_for('a')[0]['id'])
		store.forget('b')
		return Chosen(keys=[], suits=['fake.a:1'])

	store.ask = stopped
	await store.tick()
	assert calls == [True]
	assert store.list_for('a') == store.list_for('b') == []


def test_watches_are_private_bounded_and_require_an_explicit_topic(tmp_path):
	app = build_app(database=tmp_path / 'app.sqlite3')
	app.state.keepers = ()
	path = '/api/notices/watches'
	with TestClient(app, base_url='http://127.0.0.1') as client:
		client.get('/')
		for topic, days in [(' ', 7), ('a' * 241, 7), ('Exchange', 999), ('Exchange', '7')]:
			assert client.post(path, json={'topic': topic, 'days': days}).status_code == 400
		for i in range(5):
			response = client.post(path, json={'topic': f' Exchange {i} ', 'days': 30})
			assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
			assert response.json()[0]['topic'] == f'Exchange {i}'
			assert client.post(path, json={'topic': f'Exchange {i}', 'days': 90}).status_code == 409
		assert client.post(path, json=TOPIC.model_dump()).status_code == 409
		watch = path + '/' + response.json()[0]['id']
		client.cookies.clear()
		client.get('/')
		assert client.get(path).json() == []
		assert client.patch(watch, json={'versions': ['one']}).status_code == 404
		assert client.delete(watch, headers={'content-type': 'application/json'}).status_code == 404
