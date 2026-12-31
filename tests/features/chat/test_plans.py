"""The student can track just the steps of one of their own checked answers."""

import pytest
from starlette.testclient import TestClient

from app.core.database import connect
from app.core.web_policy import COOKIE
from app.features.chat.conversations import Conversations
from app.main import build_app
from tests.support.research import question


def test_old_chats_still_open_without_a_plan_progress_column(tmp_path):
	path = tmp_path / 'old.sqlite3'
	store = Conversations(connect(path))
	receipt = store.submit('a', 'old-message', None, 'My question', 10)
	store.finish(receipt.run_id, {'type': 'done', 'answer': 'Original answer.'})
	store.db.execute('ALTER TABLE turns DROP COLUMN plan_progress')
	store.close()
	store = Conversations(connect(path))
	try:
		assert store.plans('a') == []
		assert store.snapshot('a', 'old-message')['turns'][0]['result']['answer'] == 'Original answer.'
	finally:
		store.close()


@pytest.fixture
def client(tmp_path):
	async def driver(task, max_steps, emit):
		return {
			'type': 'done',
			'answer': 'Apply on campus.',
			'application': {'title': 'Exchange', 'steps': [{'action': 'Get the form'}, {'action': 'Sign it'}]},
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
