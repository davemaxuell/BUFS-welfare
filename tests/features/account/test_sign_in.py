"""Students sign in with a made-up Google. No Chrome and no network."""

import logging
import os
import re
import sys
import time
from functools import partial
from hashlib import sha256
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from starlette.testclient import TestClient

from app import main
from app.core.clock import seoul_now
from app.core.developer import DeveloperLogin
from app.core.misuse import DAY
from app.core.spending import DailyLimits
from app.core.web_policy import COOKIE
from app.features.account.accounts import SIGNED_IN_SECONDS, account_of
from app.features.profile.profiles import Profile
from app.main import build_app
from tests.support.chat_page import assert_absent_from_disk, idle_driver
from tests.support.google import MadeUpGoogle, sign_in
from tests.support.private import BASE, block, request_private, use_up
from tests.support.research import question

JSON = {'content-type': 'application/json'}
FAILED = '#sign-in-failed'


@pytest.fixture
def google():
	return MadeUpGoogle()


@pytest.fixture
def serve(tmp_path, google):
	"""Starts the server. A second call stops it first and starts it again with the same saved chats and other options."""
	running = []

	def stop():
		while running:
			running.pop().__exit__(None, None, None)

	def start(*, base=BASE, **options):
		stop()
		options = {'google': google.client(), 'daily_limits': DailyLimits(student=1)} | options
		app = build_app(database=tmp_path / 'chats.sqlite3', driver=idle_driver, **options)
		app.state.keepers = ()
		running.append(TestClient(app, base_url=base, headers={'Origin': base}))
		return running[-1].__enter__()

	yield start
	stop()


@pytest.fixture
def client(serve):
	client = serve()
	client.get('/')
	return client


def on_another_device(client):
	"""A second browser at the same server. The first one stays open."""
	other = TestClient(client.app, base_url=BASE, headers={'Origin': BASE})
	other.portal = client.portal
	other.get('/')
	return other


def ask(client, text='a question'):
	answer = client.post('/api/messages', json=question(text))
	assert answer.status_code == 201
	client.get(f'/api/runs/{answer.json()["run_id"]}/events')
	return answer.json()


def titles(client):
	answer = client.get('/api/conversations')
	return [chat['title'] for chat in answer.json()] if answer.status_code == 200 else answer.json()['reason']


def test_without_a_sign_in_the_notices_are_open_and_a_question_is_not(client):
	for address in ('/', '/privacy', '/api/notices', '/api/calendar'):
		assert client.get(address).status_code == 200
	for answer in (
		client.post('/api/messages', json=question('may I?')),
		client.get('/api/conversations'),
		client.get('/api/daily-limit'),
		client.get('/api/profile'),
		client.patch('/api/profile', json={'note': 'mine'}),
		client.get('/api/notices/mine'),
		client.get('/api/plans'),
		client.get('/api/notices/watches'),
		client.post('/api/notices/watches', json={'topic': 'Exchange', 'days': 7}),
		client.post('/api/portal', json={'op': 'start', 'source': 'pine'}),
	):
		assert (answer.status_code, answer.json()['reason']) == (401, 'sign_in')
		assert answer.headers['cache-control'] == 'no-store'


def test_no_page_of_a_notice_is_opened_for_somebody_who_may_not_ask(client):
	async def look_up_notice(key):
		raise AssertionError('the notice was opened')

	client.app.state.notice_background = look_up_notice
	answer = client.post('/api/messages', json=question('about this one') | {'notice_keys': ['fake.a:1']})
	assert (answer.status_code, answer.json()['reason']) == (401, 'sign_in')


def test_after_the_sign_in_the_student_can_ask_and_the_page_knows_it(client, google):
	assert '<html data-account="out" ' in client.get('/').text
	done = sign_in(client, google)
	assert (done.status_code, done.headers['location'], done.headers['cache-control']) == (303, '/', 'no-store')
	assert mark(client) not in (None, 'out')
	ask(client, 'mine')
	assert titles(client) == ['mine']


def mark(client, address='/'):
	"""The word in the first tag of a page that says who is signed in."""
	found = re.search('<html data-account="([^"]+)" ', client.get(address).text)
	return found and found[1]


def test_a_page_can_tell_one_account_from_another_and_gives_no_number_away(client, google):
	marks = []
	for number in ('1001', '1002', '1001'):
		sign_in(client, google, number)
		marks.append(mark(client))
		assert mark(client, '/privacy') == marks[-1]
	assert marks[0] == marks[2] != marks[1]
	assert marks[0] not in account_of('1001') and '1001' not in marks[0]


def test_google_is_asked_for_the_number_of_the_account_and_for_nothing_else(client):
	first, second = (client.get('/account/google', follow_redirects=False) for _ in range(2))
	asked = [parse_qs(urlsplit(answer.headers['location']).query) for answer in (first, second)]
	assert asked[0]['scope'] == ['openid']
	assert asked[0]['redirect_uri'] == [f'{BASE}/account/google/done']
	assert not {'login_hint', 'access_type'} & asked[0].keys()
	assert asked[0]['state'] != asked[1]['state'] and asked[0]['nonce'] != asked[1]['nonce']
	kept = first.headers['set-cookie']
	assert 'HttpOnly' in kept and 'SameSite=lax' in kept and 'Path=/account/google' in kept and 'Max-Age=600' in kept


def test_on_a_public_server_the_way_back_is_its_https_address(serve, google):
	client = serve(base='https://assistant.example.edu', public_origin='https://assistant.example.edu')
	leaving = client.get('/account/google', follow_redirects=False)
	assert parse_qs(urlsplit(leaving.headers['location']).query)['redirect_uri'] == [
		'https://assistant.example.edu/account/google/done'
	]
	assert 'Secure' in leaving.headers['set-cookie']
	done = sign_in(client, google)
	assert all('Secure' in cookie for cookie in done.headers.get_list('set-cookie') if cookie.startswith(COOKIE))
	assert titles(client) == []


def test_whoever_knew_the_cookie_before_is_not_signed_in(client, google):
	known_to_somebody = client.cookies[COOKIE]
	sign_in(client, google)
	assert client.cookies[COOKIE] != known_to_somebody
	other = on_another_device(client)
	other.cookies.set(COOKIE, known_to_somebody)
	assert titles(other) == 'sign_in'


def test_an_account_has_the_same_chats_on_every_device_and_nobody_else_sees_them(client, google):
	sign_in(client, google, '1001')
	chat = ask(client, 'from the first device')
	other = on_another_device(client)
	sign_in(other, google, '1001')
	assert titles(other) == ['from the first device']
	assert other.get(f'/api/messages/{chat["message_id"]}').status_code == 200
	sign_in(other, google, '1002')
	assert titles(other) == []
	assert other.get(f'/api/messages/{chat["message_id"]}').status_code == 404


def test_the_number_of_the_account_is_nowhere_on_the_disk(client, google, tmp_path):
	number = '100200300400500600700'
	sign_in(client, google, number)
	ask(client)
	assert_absent_from_disk(tmp_path, number.encode())


def test_the_number_of_somebody_in_a_cookie_does_not_open_their_chats(serve, google):
	client = serve()
	sign_in(client, google, '1001')
	ask(client, 'private')
	client.cookies.clear()
	client.cookies.set(COOKIE, '1001')
	assert titles(client) == 'sign_in'
	without = serve(google=None)
	without.cookies.set(COOKIE, '1001')
	assert titles(without) == []


@pytest.mark.parametrize(
	'changes',
	[
		{'nonce': 'of another sign-in'},
		{'aud': 'another-app'},
		{'iss': 'https://google.example'},
		{'exp': 1_700_000_000},
		{'sub': None},
		{'sub': ''},
	],
	ids=lambda changes: f'{next(iter(changes))}={next(iter(changes.values()))!r}'[:30],
)
def test_an_answer_that_is_not_about_this_sign_in_signs_nobody_in(client, google, changes):
	google.changes = changes
	assert sign_in(client, google).headers['location'] == '/' + FAILED
	assert titles(client) == 'sign_in'


def test_a_way_back_that_did_not_begin_here_signs_nobody_in(client, google):
	"""Somebody sends a student the end of their own sign-in. The student would then ask in that person's account."""
	other = on_another_device(client)
	theirs = google.agree(other.get('/account/google', follow_redirects=False).headers['location'], '1002')
	assert client.get(theirs, follow_redirects=False).headers['location'] == '/' + FAILED
	client.get('/account/google', follow_redirects=False)
	assert client.get(theirs, follow_redirects=False).headers['location'] == '/' + FAILED
	assert titles(client) == 'sign_in'


def test_the_same_way_back_works_only_once(client, google):
	back = google.agree(client.get('/account/google', follow_redirects=False).headers['location'], '1001')
	assert client.get(back, follow_redirects=False).headers['location'] == '/'
	signed_in_as = client.cookies[COOKIE]
	assert client.get(back, follow_redirects=False).headers['location'] == '/' + FAILED
	assert client.cookies[COOKIE] == signed_in_as and titles(client) == []


def test_a_student_who_changes_their_mind_is_only_back(client, google):
	leaving = client.get('/account/google', params={'back': '/'}, follow_redirects=False)
	done = client.get(google.refuse(leaving.headers['location']), follow_redirects=False)
	assert (done.status_code, done.headers['location']) == (303, '/')
	assert titles(client) == 'sign_in'


@pytest.mark.parametrize('trouble', ['no network', 'wrong secret', 'no JSON'])
def test_the_log_says_what_is_wrong_and_quotes_nothing_private(serve, google, caplog, trouble):
	def answer(request):
		if trouble == 'no network':
			raise httpx.ConnectError('quotes the code 4/secret')
		if trouble == 'wrong secret':
			return httpx.Response(
				401, json={'error': 'invalid_client', 'error_description': 'The secret made-up-secret is wrong.'}
			)
		return httpx.Response(200, text='<h1>Hello</h1>')

	wired = google.client()
	client = serve(google=type(wired)(wired.client_id, wired.client_secret, transport=httpx.MockTransport(answer)))
	with caplog.at_level(logging.INFO):
		assert sign_in(client, google).headers['location'] == '/' + FAILED
	expected = {
		'no network': 'ConnectError',
		'wrong secret': '401 invalid_client',
		'no JSON': 'a form that the app does not know',
	}
	assert expected[trouble] in caplog.text
	assert 'made-up-secret' not in caplog.text and '4/secret' not in caplog.text and '1001' not in caplog.text
	assert 'made-up-secret' not in repr(wired)


CHAT = '/t/0b8a1c5e-6f0d-4d0e-9a51-3c1f3f0f7a11'


@pytest.mark.parametrize(
	('wanted', 'back'),
	[
		('/', '/'),
		(CHAT, CHAT),
		('/privacy#en-delete', '/privacy#en-delete'),
		('https://evil.example/', '/'),
		('//evil.example/', '/'),
		('/\\evil.example', '/'),
		('/t/../../evil', '/'),
		(f'{CHAT}.evil.example', '/'),
		('/\r\nSet-Cookie: bufs_browser=x', '/'),
		('/api/me', '/'),
		('', '/'),
	],
)
def test_the_way_back_leads_only_to_a_page_of_this_app(client, google, wanted, back):
	done = sign_in(client, google, back=wanted)
	assert done.headers['location'] == back
	assert [cookie.partition('=')[0] for cookie in done.headers.get_list('set-cookie')] == ['bufs_google', COOKIE]


def test_signing_out_closes_this_device_and_leaves_the_account_and_the_other_device_alone(client, google):
	sign_in(client, google)
	ask(client, 'kept')
	other = on_another_device(client)
	sign_in(other, google)
	before = client.cookies[COOKIE]
	proof = request_private(client, 'start', source='pine').json()['proof']

	assert client.delete('/api/me/sign-in').status_code == 415
	assert client.request('DELETE', '/api/me/sign-in', headers=JSON).status_code == 204
	assert COOKIE not in client.cookies and not client.app.state.private_sessions.active
	client.cookies.set(COOKIE, before)
	assert titles(client) == 'sign_in'
	assert request_private_status(client, proof) == 401
	assert titles(other) == ['kept']
	sign_in(client, google)
	assert titles(client) == ['kept']


def request_private_status(client, proof):
	return client.post('/api/portal', json={'op': 'status'}, headers={'X-Bufs-Session': proof}).status_code


def test_a_sign_in_is_off_the_disk_as_soon_as_the_student_signs_out(client, google, tmp_path):
	"""Otherwise a power cut could bring it back."""
	sign_in(client, google)
	assert client.request('DELETE', '/api/me/sign-in', headers=JSON).status_code == 204
	assert_absent_from_disk(tmp_path, account_of('1001').encode())


def test_another_site_cannot_sign_a_student_out(serve, google):
	origin = 'https://assistant.example.edu'
	client = serve(base=origin, public_origin=origin)
	sign_in(client, google)
	from_elsewhere = JSON | {'Origin': 'https://evil.example'}
	assert client.request('DELETE', '/api/me/sign-in', headers=from_elsewhere).status_code == 403
	assert titles(client) == []


def test_another_account_in_the_same_browser_ends_the_private_sign_in_there(client, google):
	sign_in(client, google, '1001')
	request_private(client, 'start', source='pine')
	assert client.app.state.private_sessions.active
	sign_in(client, google, '1002')
	assert not client.app.state.private_sessions.active


def later(seconds):
	return lambda: time.time() + seconds


def test_a_sign_in_ends_after_ninety_days_and_the_chats_stay(client, google):
	sign_in(client, google)
	ask(client, 'kept')
	saved = client.app.state.accounts
	saved.clock = later(SIGNED_IN_SECONDS - 60)
	assert titles(client) == ['kept']
	saved.clock = later(SIGNED_IN_SECONDS + 60)
	assert titles(client) == 'sign_in'
	sign_in(client, google)
	assert titles(client) == ['kept']
	left = client.portal.call(lambda: saved.db.execute('SELECT COUNT(*) FROM sign_ins').fetchone()[0])
	assert left == 1, 'a sign-in that has ended is still saved'


def tables(client, owner=None):
	"""The tables that say whose something is. With `owner` only those that hold something of theirs."""

	def look():
		db = client.app.state.accounts.db
		names = {row['name'] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
		owned = {name for name in names if 'owner' in {column['name'] for column in db.execute(f'PRAGMA table_info({name})')}}
		return {name for name in owned if not owner or db.execute(f'SELECT 1 FROM {name} WHERE owner = ?', (owner,)).fetchone()}

	return client.portal.call(look)


def test_what_a_browser_had_before_there_were_accounts_moves_into_the_account(serve, google):
	login = {'username': 'tester', 'password': 'made-up'}
	without = serve(google=None, developer=DeveloperLogin(**login))
	without.get('/')
	chat = ask(without, 'from before')
	assert without.patch(f'/api/conversations/{chat["conversation_id"]}', json={'title': 'Named', 'pinned': True}).is_success
	without.patch('/api/profile', json={'note': 'from before'})
	assert without.post('/api/notices/watches', json={'topic': 'Exchange', 'days': 7}).is_success
	block(without)
	cookie = without.cookies[COOKIE]
	browser = sha256(cookie.encode()).hexdigest()
	without.portal.call(partial(without.app.state.spending.large, browser, 0.5, began=seoul_now().date(), done=True))
	assert without.post('/api/me/developer', json=login).is_success
	assert tables(without, browser) == tables(without), 'a table is empty, so this test proves nothing about it'

	client = serve(developer=DeveloperLogin(**login))
	client.cookies.set(COOKIE, cookie)
	assert titles(client) == 'sign_in'
	sign_in(client, google)
	(moved,) = client.get('/api/conversations').json()
	assert (moved['title'], moved['pinned']) == ('Named', True)
	assert client.get(f'/api/messages/{chat["message_id"]}').json()['turns'][0]['task'] == 'from before'
	assert client.get('/api/profile').json()['note'] == 'from before'
	assert client.get('/api/notices/watches').json()[0]['topic'] == 'Exchange'
	ends_by_itself = {'spending', 'large_jobs'}  # within a day
	assert tables(client, browser) == ends_by_itself, 'something stayed behind. Hand it over in `sign_in` in app/main.py'
	assert 'data-developer="on"' in client.get('/').text
	assert client.request('DELETE', '/api/me/developer', headers=JSON).is_success
	more = question('and more') | {'parent_id': chat['message_id']}
	assert client.post('/api/messages', json=more).status_code == 429, 'the block has moved too'
	client.app.state.misuse.clock = lambda: time.time() + DAY
	assert client.post('/api/messages', json=more).status_code == 201


def test_the_profile_of_the_account_wins_over_that_of_the_browser(serve, google):
	client = serve()
	sign_in(client, google)
	client.patch('/api/profile', json={'note': 'of the account'})
	without = serve(google=None)
	without.get('/')
	without.patch('/api/profile', json={'note': 'of the browser'})
	cookie = without.cookies[COOKIE]
	client = serve()
	client.cookies.set(COOKIE, cookie)
	sign_in(client, google)
	assert client.get('/api/profile').json()['note'] == 'of the account'
	left = client.portal.call(lambda: client.app.state.accounts.db.execute('SELECT COUNT(*) FROM profiles').fetchone()[0])
	assert left == 1


def test_a_student_keeps_their_chats_when_the_owner_takes_google_away_again(serve, google):
	client = serve()
	sign_in(client, google)
	ask(client, 'kept')
	cookie = client.cookies[COOKIE]
	without = serve(google=None)
	without.cookies.set(COOKIE, cookie)
	without.app.state.accounts.clock = later(2 * SIGNED_IN_SECONDS)
	assert titles(without) == ['kept']
	assert 'data-account' not in without.get('/').text

	again = serve()
	again.cookies.set(COOKIE, cookie)
	assert titles(again) == ['kept']
	again.app.state.accounts.clock = later(SIGNED_IN_SECONDS + 60)
	assert titles(again) == 'sign_in', 'with Google back, a sign-in ends again'


def test_a_sign_in_that_has_ended_does_not_come_back_when_google_is_taken_away(serve, google):
	client = serve()
	sign_in(client, google)
	ask(client, 'on a shared computer')
	cookie = client.cookies[COOKIE]

	def the_ninety_days_pass():
		with client.app.state.accounts.db as db:
			db.execute('UPDATE sign_ins SET until = 1')

	client.portal.call(the_ninety_days_pass)
	without = serve(google=None)
	without.cookies.set(COOKIE, cookie)
	assert titles(without) == []


def test_deleting_everything_signs_out_every_device(client, google):
	sign_in(client, google)
	other = on_another_device(client)
	sign_in(other, google)
	ask(client, 'gone')
	request_private(other, 'start', source='pine')
	assert client.request('DELETE', '/api/me', headers=JSON).status_code == 204
	assert not client.app.state.private_sessions.active
	assert titles(other) == 'sign_in'
	sign_in(other, google)
	assert titles(other) == []


def test_what_another_device_saves_while_everything_is_being_deleted_stays(client, google):
	"""Deleting waits a few seconds for a question that is still running."""
	sign_in(client, google)
	client.patch('/api/profile', json={'note': 'old'})
	other = on_another_device(client)
	state = client.app.state
	delete_all = state.runs.delete_all

	async def slowly(owner):
		await delete_all(owner)
		state.sign_in(None, sha256(other.cookies[COOKIE].encode()).hexdigest(), account_of('1001'))
		state.profiles.save(account_of('1001'), Profile(note='new'))

	state.runs.delete_all = slowly
	assert client.request('DELETE', '/api/me', headers=JSON).status_code == 204
	assert other.get('/api/profile').json()['note'] == 'new'


def test_a_signed_out_browser_never_reads_that_everything_is_deleted(client, google):
	sign_in(client, google)
	ask(client, 'still there')
	client.request('DELETE', '/api/me/sign-in', headers=JSON)
	for visit in ('without a cookie', 'with a new one'):
		answer = client.request('DELETE', '/api/me', headers=JSON)
		assert (answer.status_code, answer.json()['reason']) == (401, 'sign_in'), visit
		client.get('/')
	sign_in(client, google)
	assert titles(client) == ['still there']


def test_deleting_and_signing_in_again_gives_no_new_amount_for_the_day(client, google):
	sign_in(client, google)
	day = client.app.state.spending
	client.portal.call(day.add, account_of('1001'), 1.0)
	assert client.post('/api/messages', json=question('more')).status_code == 429
	assert client.request('DELETE', '/api/me', headers=JSON).status_code == 204
	sign_in(client, google)
	assert client.post('/api/messages', json=question('more')).status_code == 429
	sign_in(client, google, '1002')
	assert client.post('/api/messages', json=question('of somebody else')).status_code == 201


def test_an_account_has_the_same_rest_of_the_day_on_every_device_and_nobody_has_none(client, google):
	assert 'data-daily-limit' not in client.get('/').text
	sign_in(client, google)
	client.portal.call(client.app.state.spending.add, account_of('1001'), 0.5)
	other = on_another_device(client)
	sign_in(other, google)
	for device in (client, other):
		assert device.get('/api/daily-limit').json()['left']['questions'] == 3
		assert 'data-daily-limit' in device.get('/').text


def test_a_server_without_google_has_no_sign_in_and_every_browser_is_a_student(serve):
	client = serve(google=None)
	assert 'data-account' not in client.get('/').text
	assert client.get('/account/google', follow_redirects=False).status_code == 404
	assert client.get('/account/google/done?code=x&state=x', follow_redirects=False).status_code == 404
	ask(client, 'mine')
	assert titles(client) == ['mine']
	use_up(client)
	assert client.post('/api/messages', json=question('more')).status_code == 429


@pytest.fixture
def start(monkeypatch):
	"""Starts the server as the command line does, up to the point where it would listen. Returns the app."""

	def start(client_id, client_secret):
		monkeypatch.setenv('GOOGLE_CLIENT_ID', client_id)
		monkeypatch.setenv('GOOGLE_CLIENT_SECRET', client_secret)
		monkeypatch.setattr(sys, 'argv', ['app.main'])
		started = []
		monkeypatch.setattr(main.uvicorn, 'run', lambda app, **options: started.append(app))
		main.main()
		return started[0]

	return start


def test_two_settings_switch_the_accounts_on_and_no_other_program_can_read_them(start):
	assert start('', '').state.google is None
	google = start('an-id', 'a-secret').state.google
	assert (google.client_id, google.client_secret) == ('an-id', 'a-secret')
	assert 'GOOGLE_CLIENT_ID' not in os.environ and 'GOOGLE_CLIENT_SECRET' not in os.environ


@pytest.mark.parametrize('half', [('an-id', ''), ('', 'a-secret')])
def test_one_setting_without_the_other_stops_the_start_and_says_why(start, half, capsys):
	with pytest.raises(SystemExit):
		start(*half)
	said = capsys.readouterr().err
	assert 'Set both GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET' in said and 'a-secret' not in said


def test_the_privacy_page_speaks_of_accounts_only_where_there_are_some(serve, google):
	client = serve()
	out = client.get('/privacy').text
	sign_in(client, google)
	signed_in = client.get('/privacy').text
	without = serve(google=None).get('/privacy').text
	button = re.compile(r'<div class="forget">')
	assert 'There are no accounts' in without and 'The number of your Google account' not in without
	assert 'There are no accounts' not in out and out.count('/account/google?back=/privacy%23') == 2
	assert [len(button.findall(page)) for page in (out, signed_in, without)] == [0, 2, 2]
	assert '/account/google' not in signed_in and '/account/google' not in without
