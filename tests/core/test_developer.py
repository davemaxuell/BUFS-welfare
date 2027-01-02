"""Developer mode on a server that others can reach: who gets in, when it ends and which limits it lifts. Nothing is asked or paid."""

import os
import sys

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import main
from app.core.clock import seoul_now
from app.core.database import connect
from app.core.developer import (
	DEVELOPER_SECONDS,
	WRONG_LOGINS,
	WRONG_SECONDS,
	DeveloperLogin,
	Developers,
	TooManyTries,
	WrongLogin,
)
from app.core.misuse import REFUSALS, Misuse
from app.core.spending import DailyLimitReached, DailyLimits, Spending, payer
from tests.support.chat_page import assert_absent_from_disk, idle_driver
from tests.support.google import MadeUpGoogle, sign_in
from tests.support.private import block
from tests.support.research import question

ORIGIN = 'https://assistant.example.edu'
LOGIN = {'username': 'tester', 'password': 'only-a-made-up-password'}
JSON = {'content-type': 'application/json'}
ADDRESS = '/api/me/developer'


@pytest.fixture
def serve(tmp_path):
	"""A hosted server with this login, open to everybody. Each browser that comes along is a student of its own."""
	running = []

	def start(login=LOGIN, **options):
		options = {'driver': idle_driver, 'sample_records': True} | options
		app = main.build_app(
			public_origin=ORIGIN, database=tmp_path / 'hosted.sqlite3', developer=login and DeveloperLogin(**login), **options
		)
		app.state.keepers = ()
		running.append(TestClient(app, base_url=ORIGIN, headers={'Origin': ORIGIN}))
		return running[-1].__enter__()

	yield start
	for client in running:
		client.__exit__(None, None, None)


def another_student(client):
	other = TestClient(client.app, base_url=ORIGIN, headers={'Origin': ORIGIN})
	other.portal = client.portal
	other.get('/')
	return other


def turn_on(client, **login):
	return client.post(ADDRESS, json=LOGIN | login)


def turn_off(client):
	return client.request('DELETE', ADDRESS, headers=JSON)


def is_on(client):
	"""What the first tag of the page says."""
	tag = client.get('/').text.partition('<html ')[2].partition('>')[0]
	return {'data-developer="on"': True, 'data-developer="off"': False}.get(tag.split(' ')[0])


def ask(client, text='A question'):
	answer = client.post('/api/messages', json=question(text))
	if answer.status_code == 201:
		client.get(f'/api/runs/{answer.json()["run_id"]}/events')
	return answer.status_code, answer.json().get('limit')


def test_everybody_can_open_the_site_and_nobody_is_asked_for_a_login(serve):
	client = serve()
	for path in ('/api/conversations', '/api/profile'):
		answer = client.get(path)
		assert answer.status_code == 401 and 'www-authenticate' not in answer.headers, 'only the page makes a browser known'
	with pytest.raises(WebSocketDisconnect) as denied, client.websocket_connect('wss://assistant.example.edu/api/portal/display'):
		pytest.fail('A connection opened for a browser that the server does not know.')
	assert denied.value.code == 1008
	assert client.get('/healthz').text == 'ok'
	for path in ('/static/index.html', '/privacy', '/api/calendar', '/', '/api/conversations'):
		assert client.get(path).status_code == 200, path
	assert ask(client) == (201, None)


def test_only_the_right_login_turns_it_on_and_only_for_this_student(serve):
	client = serve()
	other = another_student(client)
	assert is_on(client) is False
	for wrong in ({'password': 'wrong'}, {'username': 'other'}, {'password': ''}, {'username': 'TESTER'}):
		answer = turn_on(client, **wrong)
		assert answer.status_code == 403 and is_on(client) is False
		assert answer.json() == {'message': 'Wrong username or password.'}, 'nobody hears which one is wrong'
	for broken in ({'username': 'tester'}, [], {'username': 1, 'password': None}, LOGIN | {'password': 'x' * 201}):
		answer = client.post(ADDRESS, json=broken)
		assert answer.status_code == 400 and 'tester' not in answer.text

	answer = turn_on(client)
	assert answer.status_code == 200 and answer.headers['cache-control'] == 'no-store'
	assert answer.json() == {'on': True, 'left': None, 'blocked_until': None}
	assert is_on(client) is True and is_on(other) is False
	assert turn_off(client).json()['on'] is False and is_on(client) is False
	assert turn_off(client).status_code == 200, 'twice is not wrong'


def test_neither_an_unknown_browser_nor_another_site_can_turn_it_on(serve):
	client = serve()
	assert turn_on(client).status_code == 401, 'the login alone is not enough, because nobody would have it'
	client.get('/')
	assert client.post(ADDRESS, json=LOGIN, headers={'Origin': 'https://evil.example'}).status_code == 403
	assert client.post(ADDRESS, content='{}', headers={'content-type': 'text/plain'}).status_code == 415
	assert is_on(client) is False


def test_with_accounts_it_belongs_to_the_account_and_is_on_at_every_device(serve):
	google = MadeUpGoogle()
	phone = serve(google=google.client())
	phone.get('/')
	answer = turn_on(phone)
	assert (answer.status_code, answer.json()['reason']) == (401, 'sign_in') and is_on(phone) is False
	sign_in(phone, google)
	assert turn_on(phone).is_success
	laptop, stranger = another_student(phone), another_student(phone)
	assert is_on(laptop) is False
	sign_in(laptop, google)
	sign_in(stranger, google, '1002')
	assert is_on(laptop) is True and is_on(stranger) is False
	assert turn_off(laptop).is_success and is_on(phone) is False


def test_a_hosted_server_without_a_login_has_no_developer_mode(serve):
	client = serve(login=None)
	assert is_on(client) is None
	assert turn_on(client).status_code == 404 and is_on(client) is None


@pytest.fixture
def clock():
	return [1_800_000_000.0]


@pytest.fixture
def developers(tmp_path, clock):
	return Developers(connect(tmp_path / 'developers.db'), DeveloperLogin(**LOGIN), lambda: clock[0])


def guess(developers, times):
	for _ in range(times):
		with pytest.raises(WrongLogin):
			developers.turn_on('A', 'tester', 'a guess')


def test_after_many_wrong_logins_nobody_can_try_for_a_while(developers, clock, caplog):
	guess(developers, WRONG_LOGINS - 1)
	clock[0] += WRONG_SECONDS + 1
	guess(developers, WRONG_LOGINS - 1)
	assert not caplog.records, 'those of a longer time ago do not count'
	guess(developers, 1)
	assert len(caplog.records) == 1, 'the owner hears of it'
	for login in (LOGIN, {'username': 'tester', 'password': 'a guess'}):
		with pytest.raises(TooManyTries):
			developers.turn_on('A', **login)
	clock[0] += WRONG_SECONDS
	developers.turn_on('A', **LOGIN)
	assert 'A' in developers


def test_the_page_hears_that_it_has_to_wait(serve):
	client = serve()
	client.get('/')
	for _ in range(WRONG_LOGINS):
		assert turn_on(client, password='a guess').status_code == 403
	answer = turn_on(another_student(client))
	assert (answer.status_code, answer.headers['retry-after']) == (429, str(WRONG_SECONDS)), 'a new browser does not help'


def test_it_ends_by_itself_and_with_a_new_password_but_not_with_a_restart(developers, clock):
	def restart(**login):
		return Developers(developers.db, DeveloperLogin(**LOGIN | login), lambda: clock[0])

	developers.turn_on('A', **LOGIN)
	assert 'A' in developers and 'A' in restart()
	assert 'A' not in restart(password='another-made-up-password')
	assert 'A' not in restart(), 'the old password does not bring it back'

	developers.turn_on('A', **LOGIN)
	clock[0] += DEVELOPER_SECONDS - 1
	assert 'A' in developers
	clock[0] += 1
	assert 'A' not in developers
	restart()
	assert not developers.db.execute('SELECT * FROM developers').fetchall(), 'nothing that has ended stays saved'


def test_the_login_is_neither_in_the_file_nor_in_the_log(serve, tmp_path, caplog):
	client = serve()
	client.get('/')
	turn_on(client, password='a-wrong-made-up-password')
	assert turn_on(client).status_code == 200
	assert 'It is on for 1 now' in caplog.text, 'the owner can see if the login has gone round'
	assert LOGIN['password'] not in caplog.text and 'a-wrong' not in caplog.text
	assert_absent_from_disk(tmp_path, LOGIN['password'].encode())


def test_in_developer_mode_nothing_ends_and_nothing_is_taken_from_the_students(tmp_path, caplog):
	limits = DailyLimits(student=1, everyone=2, large_each=1, large_usd=2)
	day = Spending(connect(tmp_path / 'spending.db'), limits, developers={'D'})

	def make_a_roadmap(student, usd):
		day.ask(student)
		day.may_begin_large(student)
		day.add(student, usd)
		day.large(student, usd, began=seoul_now().date(), done=True)

	for _ in range(3):
		make_a_roadmap('D', 50)
	assert day.left('D') is None and day.reached('D') is None
	assert day.left('A').share == 1 and day.today('A') == (0, 0) and not caplog.records

	for student in 'AB':
		make_a_roadmap(student, 1)
	with pytest.raises(DailyLimitReached, match='everyone'):
		day.ask('C')
	with pytest.raises(DailyLimitReached, match='large_everyone'):
		day.may_begin_large('C')
	assert len(caplog.records) == 1, 'the log says once that the day is over for everybody'
	make_a_roadmap('D', 50)
	with day.by('D'):
		assert not payer().must_stop()
	assert len(caplog.records) == 1
	noted = day.db.execute("SELECT usd FROM spending WHERE owner = 'developers'").fetchone()['usd']
	assert noted >= 200, 'the cost is still noted'


def test_whoever_reaches_the_limit_can_go_on_there_and_finds_it_again_afterwards(serve):
	async def drive(asked, steps, emit):
		payer().pay(1)
		return {'type': 'done', 'answer': 'A made-up answer.'}

	client = serve(driver=drive, daily_limits=DailyLimits(student=1, everyone=1.5))
	client.get('/')
	assert ask(client) == (201, None) and ask(client) == (429, 'student')
	assert turn_on(client).json()['left'] is None
	assert client.get('/api/daily-limit').json() == {'left': None}
	assert [ask(client) for _ in range(3)] == [(201, None)] * 3
	assert ask(another_student(client)) == (201, None), 'the three took nothing from the others'

	left = turn_off(client).json()['left']
	assert (left['whose'], left['questions']) == ('student', 0)
	assert ask(client) == (429, 'student')


def test_refusals_do_not_count_there(tmp_path):
	misuse = Misuse(connect(tmp_path / 'misuse.db'), developers={'D'})
	for _ in range(2 * REFUSALS):
		answer = misuse.refused('D', misuse.clock(), 'code')
		misuse.warned('D', answer)
		assert answer == {}, 'so the answer warns of nothing'
	assert misuse.until('D') is None and not misuse.db.execute('SELECT * FROM misuse').fetchall()


def test_a_blocked_student_can_ask_there_and_is_blocked_again_afterwards(serve):
	client = serve()
	client.get('/')
	block(client)
	assert ask(client) == (429, 'misuse')
	assert turn_on(client).json()['blocked_until'] is None
	assert 'data-blocked-until' not in client.get('/').text and ask(client) == (201, None)
	assert turn_off(client).json()['blocked_until'] > client.app.state.misuse.clock()
	assert ask(client) == (429, 'misuse')


@pytest.fixture
def start(monkeypatch):
	"""Starts the program with these names in the environment. Returns the app, which nobody serves."""

	def run(**names):
		started = []
		monkeypatch.setattr(main.uvicorn, 'run', lambda app, **_: started.append(app))
		monkeypatch.setattr(sys, 'argv', ['app.main', '--public-origin', ORIGIN])
		for name in [name for name in os.environ if name.startswith('BUFS_')]:
			monkeypatch.delenv(name)
		for name, value in names.items():
			monkeypatch.setenv(name, value)
		main.main()
		return started[0].state.developer_login

	return run


def test_the_two_names_from_the_environment_are_the_login_and_no_other_program_can_read_them(start):
	login = start(BUFS_STAGING_USERNAME='reviewer', BUFS_STAGING_PASSWORD='fictional-%-value@only')
	assert login.fits('reviewer', 'fictional-%-value@only') and not login.fits('tester', 'fictional-%-value@only')
	assert not [name for name in os.environ if name.startswith('BUFS_STAGING_')]
	assert start(BUFS_STAGING_PASSWORD='fictional').fits('tester', 'fictional'), 'the usual username'
	assert start() is None and start(BUFS_STAGING_USERNAME='', BUFS_STAGING_PASSWORD='') is None


@pytest.mark.parametrize(
	'names',
	[
		{'BUFS_STAGING_USERNAME': 'reviewer'},
		{'BUFS_STAGING_PASSWORD': '   '},
		{'BUFS_STAGING_USERNAME': '   ', 'BUFS_STAGING_PASSWORD': 'fictional'},
		{'BUFS_STAGING_USERNAME': 'a:b', 'BUFS_STAGING_PASSWORD': 'fictional'},
		{'BUFS_STAGING_USERNAME': 'trial\n', 'BUFS_STAGING_PASSWORD': 'fictional'},
		{'BUFS_STAGING_USERNAME': '사용자', 'BUFS_STAGING_PASSWORD': 'fictional'},
		{'BUFS_STAGING_PASSWORD': '비밀번호'},
	],
)
def test_half_a_login_or_one_that_nobody_can_type_stops_the_start_and_says_why(start, names, capsys):
	with pytest.raises(SystemExit):
		start(**names)
	assert 'Developer mode needs' in capsys.readouterr().err
