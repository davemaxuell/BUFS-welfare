"""The student can track just the steps of one of their own checked answers."""

from datetime import datetime, timedelta

import pytest
from starlette.testclient import TestClient

from app.core.clock import KST
from app.core.database import connect
from app.core.web_policy import COOKIE
from app.features import notices
from app.features.chat import plan_dates
from app.features.chat.conversations import Conversations
from app.main import build_app
from tests.support.research import question

NOTICE = {'key': 'board:7', 'url': 'https://example.org/post?id=7', 'deadline': '2027-04-01', 'closes_at': '13:00'}
NOW = datetime(2027, 1, 2, 9, tzinfo=KST)


@pytest.fixture(autouse=True)
def before_every_deadline(monkeypatch):
	monkeypatch.setattr(plan_dates, 'seoul_now', lambda: NOW)


def track(store, *steps):
	"""A tracked plan whose steps all cite the notice."""
	receipt = store.submit('a', 'message', None, 'How to apply?', 10)
	application = {'title': 'Exchange', 'steps': [{'action': 'Apply', 'source': 0} | step for step in steps]}
	store.finish(receipt.run_id, {'type': 'done', 'answer': 'Apply', 'sources': [NOTICE], 'application': application})
	store.change_plan('a', receipt.run_id)
	return receipt.run_id


@pytest.fixture
def store(tmp_path):
	store = Conversations(connect(tmp_path / 'store.sqlite'))
	yield store
	store.close()


def test_old_chats_still_open_without_a_plan_progress_column(tmp_path):
	path = tmp_path / 'old.sqlite3'
	store = Conversations(connect(path))
	receipt = store.submit('a', 'old-message', None, 'My question', 10)
	store.finish(receipt.run_id, {'type': 'done', 'answer': 'Original answer.'})
	store.db.execute('ALTER TABLE turns DROP COLUMN plan_progress')
	store.db.execute('ALTER TABLE turns DROP COLUMN plan_dates')
	store.close()
	store = Conversations(connect(path))
	try:
		assert store.plans('a') == []
		assert store.snapshot('a', 'old-message')['turns'][0]['result']['answer'] == 'Original answer.'
	finally:
		store.close()


def test_an_older_tracked_plan_keeps_its_progress_and_follows_the_notice_after_sign_in(tmp_path, monkeypatch):
	path = tmp_path / 'tracked.sqlite'
	store = Conversations(connect(path))
	receipt = store.submit('a', 'original', None, 'What do I need?', 10)
	step = {'source': 0, 'action': 'Sign it', 'due': NOTICE['deadline'], 'time': NOTICE['closes_at']}
	result = {'type': 'done', 'answer': 'Sign it.', 'sources': [NOTICE], 'application': {'title': 'Exchange', 'steps': [step]}}
	store.finish(receipt.run_id, result)
	with store.db:
		store.db.execute("UPDATE turns SET plan_progress = '[0]'")
		store.db.execute('ALTER TABLE turns DROP COLUMN plan_dates')
	store.close()
	item = NOTICE.copy()
	monkeypatch.setattr(notices, 'view', lambda: {'items': [item]})
	store = Conversations(connect(path))
	try:
		item.update(closes_at='14:00')
		store.hand_over('a', 'b')
		assert store.plans('a') == []
		plan = store.plans('b')[0]
		assert plan['done'] == [0] and plan['application']['steps'][0]['proposal']['time'] == '14:00'
		store.delete_all('b')
		assert store.plans('b') == []
	finally:
		store.close()


@pytest.fixture
def client(tmp_path):
	async def driver(task, max_steps, emit):
		return {
			'type': 'done',
			'answer': 'Apply on campus.',
			'sources': [{'url': NOTICE['url'] + '#details'}, {'url': 'https://example.org/post?id=8'}],
			'application': {
				'title': 'Exchange',
				'steps': [
					{'action': 'Get the form', 'source': 1, 'due': '2027-04-01'},
					{'action': 'Sign it', 'source': 0, 'due': '2027-04-01', 'time': '13:00'},
				],
			},
		}

	app = build_app(database=tmp_path / 'plans.sqlite3', driver=driver)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		client.get('/')
		yield client


def test_a_plan_survives_reopening_and_dies_with_its_own_chat(client):
	receipt = client.post('/api/messages', json=question()).json()
	client.get(f'/api/runs/{receipt["run_id"]}/events')
	url = '/api/plans/' + receipt['run_id']
	assert client.get('/api/plans').json() == []
	assert client.patch(url, json={'step': 0, 'done': True}).status_code == 404
	assert client.patch(url, json={'tracking': True}).json()[0]['done'] == []
	for step in (1, 1, 0):
		assert client.patch(url, json={'step': step, 'done': True}).status_code == 200
	plan = client.get('/api/plans').json()[0]
	assert plan['message_id'] == receipt['message_id']
	assert plan['application']['title'] == 'Exchange'
	assert plan['done'] == [0, 1]
	assert client.patch(url, json={'step': 1, 'done': False}).json()[0]['done'] == [0]
	assert client.patch(url, json={'step': 2, 'done': False}).status_code == 404
	assert client.patch(url, json={'tracking': False}).json() == []
	assert client.patch(url, json={'tracking': True}).json()[0]['done'] == []
	client.delete('/api/conversations/' + receipt['conversation_id'], headers={'content-type': 'application/json'})
	assert client.get('/api/plans').json() == []
	assert client.patch(url, json={'tracking': True}).status_code == 404


def test_no_other_student_can_read_or_change_a_plan_and_no_text_is_accepted(client):
	receipt = client.post('/api/messages', json=question()).json()
	client.get(f'/api/runs/{receipt["run_id"]}/events')
	url = '/api/plans/' + receipt['run_id']
	assert client.patch(url, json={'tracking': True}).status_code == 200
	for bad in ({'tracking': 'true'}, {'step': True, 'done': True}, {'action': 'submit'}, {'step': 0}, {}):
		assert client.patch(url, json=bad).status_code == 400
	del client.cookies[COOKIE]
	client.get('/')
	assert client.get('/api/plans').json() == []
	assert client.patch(url, json={'tracking': True}).status_code == 404


def test_accept_only_the_current_proposal_for_the_cited_notice_without_rewriting_the_answer(client, monkeypatch):
	item = NOTICE.copy()
	panel = {'items': [item]}
	monkeypatch.setattr(notices, 'view', lambda: panel)
	receipt = client.post('/api/messages', json=question()).json()
	client.get(f'/api/runs/{receipt["run_id"]}/events')
	url = '/api/plans/' + receipt['run_id']
	client.patch(url, json={'tracking': True})
	client.patch(url, json={'step': 1, 'done': True})
	panel.update(items=[], standby=[item])
	item.update(deadline='2027-04-03')
	steps = client.get('/api/plans').json()[0]['application']['steps']
	assert 'proposal' not in steps[0] and steps[1]['due'] == '2027-04-01'
	assert steps[1]['proposal']['due'] == '2027-04-03'
	accept = {'step': 1, 'accept': steps[1]['proposal']['version']}
	assert client.patch(url, json=accept | {'due': '2030-01-01'}).status_code == 400
	assert client.patch(url, json=accept | {'step': 0}).status_code == 409
	item.update(closes_at='12:00')
	assert client.patch(url, json=accept).status_code == 409
	new = client.get('/api/plans').json()[0]['application']['steps'][1]['proposal']
	assert client.patch(url, json={'step': 1, 'accept': new['version']}).status_code == 200
	plan = client.get('/api/plans').json()[0]
	updated = plan['application']['steps'][1]
	assert plan['done'] == [1] and 'proposal' not in updated
	assert updated['revised'] and updated['time'] == '12:00' and updated['due'] == '2027-04-03'
	original = client.get('/api/messages/' + receipt['message_id']).json()['turns'][0]['result']
	assert original['application']['steps'][1]['due'] == '2027-04-01'
	for change in ({'deadline': None}, {'key': 'other:7'}, {'next_steps': [{'day': '2027-04-03'}]}):
		panel['standby'] = [item | change]
		step = client.get('/api/plans').json()[0]['application']['steps'][1]
		assert step['unconfirmed'] and 'proposal' not in step
	client.patch(url, json={'tracking': False})
	assert client.patch(url, json=accept).status_code == 404


def test_a_notice_attached_before_tracking_can_already_have_moved(tmp_path, monkeypatch):
	store = Conversations(connect(tmp_path / 'plans.sqlite'))
	try:
		receipt = store.submit('a', 'old-message', None, 'How to apply?', 10, [NOTICE])
		first = {'action': 'Apply', 'source': 0, 'due': NOTICE['deadline'], 'time': NOTICE['closes_at']}
		steps = [first, first | {'time': '08:00'}, first | {'due': '2027-04-06'}]
		application = {'title': 'Exchange', 'steps': steps}
		store.finish(receipt.run_id, {'type': 'done', 'answer': 'Apply', 'sources': [NOTICE], 'application': application})
		monkeypatch.setattr(notices, 'view', lambda: {'items': [NOTICE | {'deadline': '2027-04-02'}]})
		store.change_plan('a', receipt.run_id)
		changed = store.plans('a')[0]['application']['steps']
		assert ['proposal' in step for step in changed] == [True, False, False]

		def unavailable():
			raise notices.StateUnreadable

		monkeypatch.setattr(notices, 'view', unavailable)
		assert store.plans('a')[0]['application']['steps'][0]['unconfirmed']
	finally:
		store.close()


@pytest.mark.parametrize('tracked_before_the_fix', [False, True])
def test_a_reply_to_our_question_follows_the_notice_that_was_attached_before_it(store, monkeypatch, tracked_before_the_fix):
	asks = {'type': 'done', 'answer': 'Which one?', 'clarification': {'choices': ['Leave', 'Return']}}
	first = store.submit('a', 'first', None, 'Until when?', 10, [NOTICE])
	store.finish(first.run_id, asks)
	reply = store.submit('a', 'reply', 'first', 'Leave', 10)
	step = {'source': 0, 'action': 'Apply', 'due': NOTICE['deadline'], 'time': NOTICE['closes_at']}
	result = {'type': 'done', 'answer': 'Apply.', 'sources': [NOTICE], 'application': {'title': 'Leave', 'steps': [step]}}
	store.finish(reply.run_id, result)
	monkeypatch.setattr(notices, 'view', lambda: {'items': [NOTICE | {'deadline': '2027-04-08'}]})
	store.change_plan('a', reply.run_id)
	if tracked_before_the_fix:
		with store.db:
			store.db.execute("UPDATE turns SET plan_dates = '{}' WHERE run_id = ?", (reply.run_id,))
	assert store.plans('a')[0]['application']['steps'][0]['proposal']['due'] == '2027-04-08'


def test_an_hour_that_only_the_notice_states_is_shown_and_is_no_change_to_review(store, monkeypatch):
	item = NOTICE.copy()
	monkeypatch.setattr(notices, 'view', lambda: {'items': [item]})
	run = track(store, {'due': NOTICE['deadline']})
	step = store.plans('a')[0]['application']['steps'][0]
	assert (step['due'], step['time']) == ('2027-04-01', '13:00')
	assert 'proposal' not in step and 'unconfirmed' not in step
	item.update(closes_at='12:00')
	proposal = store.plans('a')[0]['application']['steps'][0]['proposal']
	assert proposal['time'] == '12:00'
	store.change_plan('a', run, step=0, accept=proposal['version'])
	assert 'proposal' not in store.plans('a')[0]['application']['steps'][0]


def test_a_deadline_that_is_over_needs_no_confirmation(store, monkeypatch):
	panel = {'items': [NOTICE]}
	monkeypatch.setattr(notices, 'view', lambda: panel)
	track(store, {'due': NOTICE['deadline']})
	panel.update(items=[])  # The list drops a notice the day after its deadline.
	last_day = datetime(2027, 4, 1, 23, 59, tzinfo=KST)
	for now, waits in ((last_day, True), (last_day + timedelta(minutes=1), False)):
		monkeypatch.setattr(plan_dates, 'seoul_now', lambda now=now: now)
		assert ('unconfirmed' in store.plans('a')[0]['application']['steps'][0]) == waits


@pytest.mark.parametrize('unreadable', [False, True])
def test_a_notice_listed_after_tracking_began_is_still_followed(store, monkeypatch, unreadable):
	item, panel = NOTICE.copy(), {'items': []}

	def view():
		if panel is None:
			raise notices.StateUnreadable
		return panel

	monkeypatch.setattr(notices, 'view', view)
	if unreadable:
		panel = None
	run = track(store, {'due': NOTICE['deadline']}, {'due': '2027-05-01'})
	store.change_plan('a', run, step=1, done=True)
	assert 'notice' not in store.plans('a')[0]['application']['steps'][0]
	panel = {'items': [item]}
	first, other = store.plans('a')[0]['application']['steps']
	assert first['notice'] == NOTICE['key'] and 'proposal' not in first and 'notice' not in other
	item.update(deadline='2027-04-03')
	plan = store.plans('a')[0]
	assert plan['application']['steps'][0]['proposal']['due'] == '2027-04-03' and plan['done'] == [1]
