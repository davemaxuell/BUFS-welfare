"""A student deletes everything that the app has saved about them. No Chrome."""

import asyncio
import contextlib
from uuid import uuid4

import httpx
import pytest
from starlette.testclient import TestClient

from app.core.clock import seoul_now
from app.core.developer import DeveloperLogin
from app.core.spending import payer
from app.core.web_policy import COOKIE
from app.main import build_app
from app.research.evidence.answer_images import AnswerImage
from app.research.memory.notes import ResearchBatch, SearchAttempt
from tests.support.chat_page import assert_absent_from_disk
from tests.support.google import MadeUpGoogle, sign_in
from tests.support.private import BASE, request_private
from tests.support.research import FARE, GOAL, READ, question

MARKS = ('leftover', '남은 글')
JSON = {'content-type': 'application/json'}
LOGIN = {'username': 'tester', 'password': 'made-up'}


async def thorough(asked, steps, emit):
	"""An answer that leaves something in every table that a question can fill. So it is refused as well."""
	emit(GOAL)
	emit('leftover step, 남은 글')
	emit(ResearchBatch(1, (FARE,)))
	emit(SearchAttempt(id=1, check_id=1, origin='browser', query='leftover', source='Site', page=1, outcome='blocked'))
	emit(READ)
	asked.answer_images.selected = [AnswerImage('https://www.bufs.ac.kr/p.png', 'leftover', 1, 8, 8, b'leftover', b'leftover')]
	payer().large(0.5, began=seoul_now().date(), done=True)  # as after a roadmap
	refused = {'decision': 'refuse', 'reason': 'code'}
	return {'type': 'done', 'status': 'completed', 'answer': 'leftover answer, 남은 글'} | refused


@pytest.fixture(params=[False, True], ids=['without accounts', 'with accounts'])
def client(request, tmp_path):
	google = MadeUpGoogle() if request.param else None
	app = build_app(
		database=tmp_path / 'chats.sqlite3',
		driver=thorough,
		google=google and google.client(),
		developer=DeveloperLogin(**LOGIN),
	)
	app.state.keepers = ()
	app.state.made_up_google = google
	with TestClient(app, base_url=BASE, headers={'Origin': BASE}) as client:
		yield client


only_without_accounts = pytest.mark.parametrize('client', [False], indirect=True, ids=['without accounts'])


@contextlib.asynccontextmanager
async def two_tabs(tmp_path, driver):
	"""One browser with two tabs, whose requests can overlap. Yields the app too."""
	app = build_app(database=tmp_path / 'chats.sqlite3', driver=driver)
	app.state.keepers = ()
	as_page = {'transport': httpx.ASGITransport(app), 'base_url': BASE, 'headers': {'Origin': BASE}}
	async with app.router.lifespan_context(app), httpx.AsyncClient(**as_page) as one:
		await one.get('/')
		async with httpx.AsyncClient(**as_page, cookies=one.cookies) as other:
			yield app, one, other


def saved(app):
	db = app.state.runs.store.db
	return [table for table in ('turns', 'profiles') if db.execute(f'SELECT 1 FROM {table}').fetchone()]


def new_student(client):
	"""A browser that has saved a profile and named a chat. With accounts another one is signed in each time. Returns its cookie."""
	client.cookies.clear()
	client.get('/')
	if google := client.app.state.made_up_google:
		google.signed_in = getattr(google, 'signed_in', 0) + 1
		sign_in(client, google, str(google.signed_in))
	assert client.patch('/api/profile', json={'name': '남은 글', 'note': 'leftover note'}).status_code == 200
	assert client.post('/api/notices/watches', json={'topic': 'leftover topic', 'days': 7}).status_code == 200
	chat = client.post('/api/messages', json=question('leftover question, 남은 글')).json()
	assert 'leftover answer' in client.get(f'/api/runs/{chat["run_id"]}/events').text
	assert client.patch(f'/api/conversations/{chat["conversation_id"]}', json={'title': 'leftover title'}).status_code == 200
	# Only now, because nothing of the day is noted for a student in developer mode.
	assert client.post('/api/me/developer', json=LOGIN).status_code == 200
	return client.cookies[COOKIE]


def rows(client):
	"""How many rows each table of the database holds."""

	def count():
		db = client.app.state.runs.store.db
		names = {name for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'") if 'sqlite_' not in name}
		if not client.app.state.made_up_google:
			names.remove('sign_ins')  # nobody can sign in
		return {name: db.execute(f'SELECT COUNT(*) FROM {name}').fetchone()[0] for name in names}

	return client.portal.call(count)


def test_nothing_of_the_student_is_left_in_any_table_or_in_the_file(client, tmp_path):
	new_student(client)
	before = rows(client)
	assert all(before.values()), f'a table is empty, so this test proves nothing about it: {before}'

	answer = client.request('DELETE', '/api/me', headers=JSON)
	assert answer.status_code == 204 and answer.headers['cache-control'] == 'no-store'
	assert COOKIE not in client.cookies

	# What this student has cost today still counts for everybody, so that deleting gives back neither the money nor the roadmap of
	# the day. The refusals stay too, so that an account cannot lift its block. The block itself is tested in tests/core/test_misuse.py.
	assert rows(client) == dict.fromkeys(before, 0) | {'spending': 1, 'large_jobs': 1, 'misuse': 1}
	assert_absent_from_disk(tmp_path, *(mark.encode() for mark in MARKS))


def test_other_students_keep_everything(client):
	first = new_student(client)
	before = rows(client)
	new_student(client)
	assert client.request('DELETE', '/api/me', headers=JSON).status_code == 204
	assert rows(client) == before | {'spending': 2, 'large_jobs': 2, 'misuse': 2}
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
	assert request_private(client, 'status', proof).status_code == 401


@only_without_accounts  # with accounts whoever is not signed in is asked to, see test_sign_in.py
def test_deleting_twice_or_without_anything_saved_changes_nothing(client):
	student = new_student(client)
	for cookie in (None, None, student, str(uuid4())):
		if cookie:
			client.cookies.set(COOKIE, cookie)
		assert client.request('DELETE', '/api/me', headers=JSON).status_code == 204


def test_the_old_cookie_opens_nothing_any_more_and_the_page_gives_a_new_one(client):
	student = new_student(client)
	assert client.request('DELETE', '/api/me', headers=JSON).status_code == 204
	client.cookies.set(COOKIE, student)
	assert client.get('/api/conversations').status_code == 401
	assert client.patch('/api/profile', json={'note': 'back again'}).status_code == 401
	assert client.get('/').headers['set-cookie'].startswith(f'{COOKIE}=')


def test_after_a_failure_the_same_browser_can_try_again(client, monkeypatch):
	def broken(*args):
		raise RuntimeError('a full disk')

	new_student(client)
	with monkeypatch.context() as failing:
		failing.setattr(client.app.state.profiles, 'save', broken)
		with pytest.raises(RuntimeError, match='a full disk'):
			client.request('DELETE', '/api/me', headers=JSON)
	assert client.get('/api/profile').json()['note'] == 'leftover note'
	assert client.request('DELETE', '/api/me', headers=JSON).status_code == 204
	assert not client.portal.call(saved, client.app)


@pytest.mark.asyncio
async def test_what_another_tab_starts_during_the_deletion_is_refused(tmp_path):
	asked, stopping, stopped = asyncio.Queue(), asyncio.Event(), asyncio.Event()

	async def drive(asking, steps, emit):
		asked.put_nowait(asking.text)
		try:
			await asyncio.Event().wait()
		finally:
			stopping.set()
			await stopped.wait()

	async with two_tabs(tmp_path, drive) as (app, one, other):
		assert (await one.post('/api/messages', json=question('running'))).status_code == 201
		assert await asked.get() == 'running'
		deleting = asyncio.create_task(one.request('DELETE', '/api/me', headers=JSON))
		await stopping.wait()
		for address, body in [('/api/messages', question('late')), ('/api/portal', {'op': 'start', 'source': 'pine'})]:
			assert (await other.post(address, json=body)).status_code == 401
		stopped.set()
		assert (await deleting).status_code == 204
		assert asked.empty() and not saved(app) and not app.state.private_sessions.active


@pytest.mark.asyncio
@pytest.mark.parametrize('late', ['a question with a notice', 'a profile'])
async def test_what_was_on_its_way_when_the_student_deleted_is_not_saved_afterwards(tmp_path, late):
	begun, go_on = asyncio.Event(), asyncio.Event()

	async def drive(asking, steps, emit):
		raise AssertionError('nobody waits for this answer')

	async def look_up_notice(key):
		begun.set()
		await go_on.wait()
		return {'key': key, 'url': 'https://www.bufs.ac.kr/1', 'title': 'One', 'board': 'Academic'}

	async def slowly(line):
		yield line[:5]
		begun.set()
		await go_on.wait()
		yield line[5:]

	async with two_tabs(tmp_path, drive) as (app, one, other):
		app.state.notice_background = look_up_notice
		if late == 'a profile':
			sending = other.patch('/api/profile', content=slowly(b'{"note": "leftover"}'), headers=JSON)
		else:
			sending = other.post('/api/messages', json=question('leftover') | {'notice_keys': ['fake.a:1']})
		sending = asyncio.create_task(sending)
		await begun.wait()
		assert (await one.request('DELETE', '/api/me', headers=JSON)).status_code == 204
		go_on.set()
		assert (await sending).status_code == 401
		assert not saved(app)


def test_another_site_cannot_delete_for_the_student(client):
	new_student(client)
	before = rows(client)
	assert client.request('DELETE', '/api/me').status_code == 415
	client.app.state.public_origin = 'https://assistant.example.edu'
	assert client.request('DELETE', '/api/me', headers=JSON).status_code == 403
	assert rows(client) == before
