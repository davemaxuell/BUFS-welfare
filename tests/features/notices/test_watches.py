"""Opt-in watches use only the public lineup and the student's stated interest."""

from datetime import timedelta

import pytest
from starlette.testclient import TestClient

from app.core.database import connect
from app.core.spending import UNKNOWN_USD, DailyLimits, Spending, payer
from app.features.notices import watches
from app.features.notices._match import Chosen
from app.features.notices.watches import Topic, Watches
from app.main import build_app
from tests.support.chat_page import assert_absent_from_disk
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
async def test_a_failed_check_can_retry_and_stopping_during_the_comparison_cannot_bring_the_watch_back(
	topics, caplog, monkeypatch
):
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
	monkeypatch.setattr(watches, 'seoul_now', lambda: NOW + timedelta(minutes=10))
	await store.tick()
	assert calls == [True]
	assert store.list_for('a') == store.list_for('b') == []


@pytest.mark.asyncio
async def test_a_topic_that_fails_all_day_waits_longer_each_time_and_holds_up_no_other(topics, monkeypatch):
	"""Every try may cost something, so a long outage must not use up what the student needs for questions."""
	store, _ = topics
	limits = DailyLimits(student=1, everyone=5)
	store.spending = Spending(store.db, limits)
	keep(store.home, pick(1, 'All'))
	store.add('a', TOPIC)
	store.add('b', TOPIC)
	tries = []

	async def ask(facts, picks, today):
		tries.append(payer().owner)
		if payer().owner == 'a':
			raise TimeoutError
		return Chosen(keys=[], suits=[])

	store.ask = ask
	morning = NOW.replace(hour=0, minute=0)
	for ten_minutes in range(24 * 6):
		monkeypatch.setattr(watches, 'seoul_now', lambda now=morning + timedelta(minutes=10 * ten_minutes): now)
		await store.tick()
	assert tries.count('b') == 1 and 5 <= tries.count('a') <= 10
	assert [store.list_for(who)[0]['status'] for who in 'ab'] == ['delayed', 'ready']


@pytest.mark.asyncio
@pytest.mark.parametrize(('spender', 'spent', 'status'), [('a', 0.49, 'ready'), ('a', 0.5, 'limit'), ('b', 2.5, 'limit')])
async def test_checks_leave_half_of_each_daily_amount_to_questions(topics, spender, spent, status):
	store, calls = topics
	store.spending = Spending(store.db, DailyLimits(student=1, everyone=5))
	keep(store.home, pick(1, 'All'))
	store.add('a', TOPIC)
	store.spending.add(spender, spent)
	await store.tick()
	assert store.list_for('a')[0]['status'] == status and len(calls) == (status == 'ready')
	store.spending.may_ask('a')


@pytest.mark.asyncio
async def test_a_check_costs_what_gemini_reports_and_a_failed_one_a_guess(topics, monkeypatch):
	store, _ = topics
	keep(store.home, pick(1, 'All'))
	store.add('a', TOPIC)

	async def ask(facts, picks, today):
		payer().pay(0.002)
		return Chosen(keys=[], suits=[])

	store.ask = ask
	await store.tick()
	assert store.spending.today('a')[0] == pytest.approx(0.002)

	async def failed(facts, picks, today):
		raise TimeoutError

	store.ask = failed
	keep(store.home, pick(2, 'All'))
	await store.tick()
	assert store.spending.today('a')[0] == pytest.approx(0.002 + UNKNOWN_USD)


@pytest.mark.asyncio
async def test_a_match_stays_listed_while_its_correction_waits_for_a_check(topics, monkeypatch):
	store, calls = topics
	keep(store.home, pick(1, 'All', title='Exchange'))
	store.add('a', TOPIC)
	await store.tick()
	keep(store.home, pick(1, 'All', title='Exchange (corrected)'))
	compare = store.ask

	async def failed(facts, picks, today):
		raise TimeoutError

	store.ask = failed
	await store.tick()
	(watch,) = store.list_for('a')
	assert watch['status'] == 'delayed' and [match['key'] for match in watch['matches']] == ['fake.a:1']
	before = watch['matches'][0]['version']
	store.ask = compare
	monkeypatch.setattr(watches, 'seoul_now', lambda: NOW + timedelta(minutes=10))
	await store.tick()
	assert len(calls) == 2 and store.list_for('a')[0]['matches'][0]['version'] != before


@pytest.mark.asyncio
async def test_topics_from_before_the_wait_after_a_failure_are_still_checked(tmp_path, topics):
	_, calls = topics
	db = connect(tmp_path / 'earlier.sqlite3')
	db.execute(
		'CREATE TABLE notice_watches (id TEXT PRIMARY KEY, owner TEXT NOT NULL, topic TEXT NOT NULL, until TEXT NOT NULL,'
		" reviewed TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'pending')"
	)
	with db:
		db.execute("INSERT INTO notice_watches (id, owner, topic, until) VALUES ('1', 'a', 'Study abroad', '2026-12-28')")
	store = Watches(db, Spending(db), tmp_path / 'notices', topics[0].ask)
	keep(store.home, pick(1, 'All'))
	await store.tick()
	assert len(calls) == 1 and store.list_for('a')[0]['status'] == 'ready'
	db.close()


@pytest.mark.parametrize('stop', [lambda store: store.remove('a', store.list_for('a')[0]['id']), lambda store: store.forget('a')])
def test_a_topic_is_off_the_disk_as_soon_as_its_watch_has_stopped(topics, tmp_path, stop):
	store, _ = topics
	store.add('a', TOPIC)
	stop(store)
	assert_absent_from_disk(tmp_path, TOPIC.topic.encode())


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
