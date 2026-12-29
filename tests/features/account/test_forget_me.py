"""A student deletes everything that the app has saved about them. No Chrome."""

from uuid import uuid4

import pytest
from starlette.testclient import TestClient

from app.core.web_policy import COOKIE
from app.main import build_app
from app.research.evidence.answer_images import AnswerImage
from app.research.memory.notes import ResearchBatch, SearchAttempt
from tests.support.chat_page import assert_absent_from_disk
from tests.support.private import request_private
from tests.support.research import FARE, GOAL, READ, question

CODE = 'Spring-2027'
MARKS = ('leftover', '남은 글')
JSON = {'content-type': 'application/json'}


async def thorough(asked, steps, emit):
	"""An answer that leaves something in every table that belongs to a run."""
	emit(GOAL)
	emit('leftover step, 남은 글')
	emit(ResearchBatch(1, (FARE,)))
	emit(SearchAttempt(id=1, check_id=1, origin='browser', query='leftover', source='Site', page=1, outcome='blocked'))
	emit(READ)
	asked.answer_images.selected = [AnswerImage('https://www.bufs.ac.kr/p.png', 'leftover', 1, 8, 8, b'leftover', b'leftover')]
	return {'type': 'done', 'status': 'completed', 'answer': 'leftover answer, 남은 글'}


@pytest.fixture
def client(tmp_path):
	app = build_app(database=tmp_path / 'chats.sqlite3', driver=thorough, invitation_code=CODE)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1', headers={'Origin': 'http://127.0.0.1'}) as client:
		yield client


def new_student(client):
	"""A browser that has given the code, saved a profile and named a chat. Returns its cookie."""
	client.cookies.clear()
	client.get('/')
	assert client.post('/api/invitation', json={'code': CODE}).status_code == 204
	assert client.patch('/api/profile', json={'name': '남은 글', 'note': 'leftover note'}).status_code == 200
	chat = client.post('/api/messages', json=question('leftover question, 남은 글')).json()
	assert 'leftover answer' in client.get(f'/api/runs/{chat["run_id"]}/events').text
	assert client.patch(f'/api/conversations/{chat["conversation_id"]}', json={'title': 'leftover title'}).status_code == 200
	return client.cookies[COOKIE]


def rows(client):
	"""How many rows each table of the database holds."""

	def count():
		db = client.app.state.runs.store.db
		names = [name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'") if 'sqlite_' not in name]
		return {name: db.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0] for name in names}

	return client.portal.call(count)


def test_nothing_of_the_student_is_left_in_any_table_or_in_the_file(client, tmp_path):
	new_student(client)
	before = rows(client)
	assert all(before.values()), f'a table is empty, so this test proves nothing about it: {before}'

	answer = client.request('DELETE', '/api/me', headers=JSON)
	assert answer.status_code == 204 and answer.headers['cache-control'] == 'no-store'
	assert COOKIE not in client.cookies

	# What this student has cost today still counts for everybody, so that deleting does not give the money back.
	assert rows(client) == dict.fromkeys(before, 0) | {'spending': 1}
	assert_absent_from_disk(tmp_path, *(mark.encode() for mark in MARKS))


def test_other_students_keep_everything(client):
	first = new_student(client)
	before = rows(client)
	new_student(client)
	assert client.request('DELETE', '/api/me', headers=JSON).status_code == 204
	assert rows(client) == before | {'spending': 2}
	client.cookies.set(COOKIE, first)
	assert client.get('/api/profile').json()['note'] == 'leftover note'
	assert [chat['title'] for chat in client.get('/api/conversations').json()] == ['leftover title']


def test_a_private_sign_in_ends_with_it(client):
	student = new_student(client)
	proof = request_private(client, 'start', source='pine').json()['proof']
	assert client.app.state.private_sessions.active
	assert client.request('DELETE', '/api/me', headers=JSON).status_code == 204
	assert not client.app.state.private_sessions.active
	client.cookies.set(COOKIE, student)
	assert client.post('/api/invitation', json={'code': CODE}).status_code == 204
	assert request_private(client, 'status', proof).status_code == 401


def test_deleting_twice_or_without_anything_saved_changes_nothing(client):
	new_student(client)
	for _ in range(2):
		assert client.request('DELETE', '/api/me', headers=JSON).status_code == 204
	client.cookies.set(COOKIE, str(uuid4()))
	assert client.request('DELETE', '/api/me', headers=JSON).status_code == 204


def test_another_site_cannot_delete_for_the_student(client):
	new_student(client)
	before = rows(client)
	assert client.request('DELETE', '/api/me').status_code == 415
	client.app.state.public_origin = 'https://assistant.example.edu'
	assert client.request('DELETE', '/api/me', headers=JSON).status_code == 403
	assert rows(client) == before


def test_a_student_whose_code_is_no_longer_good_can_still_delete(client):
	new_student(client)
	client.app.state.invitations.code = 'the hash of another code'
	assert client.get('/api/profile').status_code == 401
	assert client.request('DELETE', '/api/me', headers=JSON).status_code == 204
	assert rows(client)['turns'] == rows(client)['profiles'] == rows(client)['invitations'] == 0
