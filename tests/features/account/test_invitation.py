"""A server with an invitation code shows a stranger the page that asks for it, and nothing else. No Chrome."""

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.database import connect
from app.core.web_policy import COOKIE
from app.features.account.invitation import WRONG_TRIES, Invitations, TooManyTries
from app.main import build_app
from tests.support.chat_page import idle_driver

CODE = 'Spring-2027'
QUESTION = '/t/3f0e7a52-6f4b-4a0e-9a53-5f0c0f6b8a11'


def server(folder, code=CODE, **options):
	app = build_app(database=folder / 'chats.sqlite3', driver=idle_driver, invitation_code=code, **options)
	app.state.keepers = ()
	return TestClient(app, base_url=options.get('public_origin', 'http://127.0.0.1'))


def asks_for_the_code(answer):
	return answer.status_code == 200 and 'id="door"' in answer.text


def give(client, code, **headers):
	return client.post('/api/invitation', json={'code': code}, headers=headers)


def test_a_stranger_reaches_only_the_page_that_asks_for_the_code(tmp_path):
	with server(tmp_path) as client:
		for path in ('/', QUESTION):
			page = client.get(path)
			assert asks_for_the_code(page) and "script-src 'self'" in page.headers['content-security-policy']
		assert client.get('/static/features/account/door.js').status_code == 200
		for method, path in [
			('GET', '/api/conversations'),
			('GET', '/api/notices'),
			('GET', '/api/calendar'),
			('GET', '/api/profile'),
			('PATCH', '/api/profile'),
			('POST', '/api/messages'),
			('POST', '/api/portal'),
			('GET', '/portal/sign-in'),
			('POST', '/'),
			('GET', '/no-such-page'),
			('GET', '/api/me/'),
			('GET', '/staticky'),
		]:
			assert client.request(method, path, json={}).status_code == 401, (method, path)
		for line in ('/api/portal/display', '/api/portal/files'):
			with pytest.raises(WebSocketDisconnect) as closed, client.websocket_connect(f'ws://127.0.0.1{line}'):
				pytest.fail('A line opened without an invitation.')
			assert getattr(closed.value, 'code', None) == 1008, 'refused by the door itself'


def test_every_address_of_the_app_is_closed_to_a_stranger_unless_it_is_meant_to_be_open(tmp_path):
	"""A new address is closed without anybody thinking of it."""
	with server(tmp_path) as client:
		client.get('/')
		answered = set()
		for route in client.app.routes:
			path = route.path.replace('{message_id:uuid}', QUESTION[3:]).replace('{conversation_id:uuid}', QUESTION[3:])
			path = path.replace('{run_id:uuid}', QUESTION[3:]).replace('{slot:int}', '0')
			for method in getattr(route, 'methods', None) or ():
				answer = client.request(method, path)
				if answer.status_code != 401 and not asks_for_the_code(answer) and method != 'HEAD':
					answered.add((method, route.path))
		assert answered == {('GET', '/privacy'), ('POST', '/api/invitation'), ('DELETE', '/api/me')}


def test_the_code_opens_the_app_for_this_browser_and_stays_given(tmp_path):
	with server(tmp_path) as client:
		client.get(QUESTION)
		assert give(client, 'summer-2027').status_code == 403
		assert asks_for_the_code(client.get('/'))
		assert give(client, '  sPRING-2027 ').status_code == 204, 'people type it on a phone'
		assert 'id="ask"' in client.get('/').text
		assert client.get('/api/conversations').json() == []
		token = client.cookies[COOKIE]

		client.cookies.clear()
		assert asks_for_the_code(client.get('/')), 'another browser gives the code itself'

	with server(tmp_path) as client:
		client.cookies.set(COOKIE, token)
		assert client.get('/api/conversations').status_code == 200, 'after a restart too'

	with server(tmp_path, 'autumn-2027') as client:
		client.cookies.set(COOKIE, token)
		assert client.get('/api/conversations').status_code == 401, 'a new code closes the door for the old one'
		assert give(client, CODE).status_code == 403
		assert give(client, 'autumn-2027').status_code == 204
		assert client.get('/api/conversations').status_code == 200


def test_without_a_code_everybody_may_come_in(tmp_path):
	with server(tmp_path, None) as client:
		assert 'id="ask"' in client.get('/').text
		assert client.get('/api/conversations').status_code == 200
		assert give(client, 'anything at all').status_code == 204


@pytest.mark.parametrize('code', ['', '       ', 'short', '  seven77  '])
def test_a_code_that_is_missing_or_easy_to_guess_stops_the_start(tmp_path, code):
	with pytest.raises(ValueError, match='at least 8'):
		server(tmp_path, code)


def test_the_code_has_to_come_from_the_page_itself(tmp_path):
	origin = 'https://assistant.example.edu'
	with server(tmp_path, public_origin=origin) as client:
		assert give(client, CODE, origin=origin).status_code == 401, 'a browser without cookies is told so'
		assert 'Secure' in client.get('/').headers['set-cookie']
		assert give(client, CODE).status_code == 403
		assert give(client, CODE, origin='https://elsewhere.example').status_code == 403
		assert client.get('/api/conversations').status_code == 401
		assert give(client, CODE, origin=origin).status_code == 204


@pytest.mark.parametrize('body', [b'', b'[]', b'{}', b'{"code": 5}', b'{"code": "Spring-2027", "more": 1}', b'\xff'])
def test_nothing_but_a_code_is_read(tmp_path, body):
	with server(tmp_path) as client:
		client.get('/')
		assert client.post('/api/invitation', content=body, headers={'content-type': 'application/json'}).status_code == 400


def test_a_stranger_cannot_fill_the_memory_of_the_server(tmp_path):
	with server(tmp_path) as client:
		client.get('/')
		sent = []

		def endless():
			while len(sent) < 1000:
				sent.append(1)
				yield b' ' * 1000

		answer = client.post('/api/invitation', content=endless(), headers={'content-type': 'application/json'})
		assert answer.status_code == 413


def test_guessing_gets_slow_and_comes_to_an_end(tmp_path):
	now = [0.0]
	db = connect(tmp_path / 'chats.sqlite3')
	door = Invitations(db, CODE, clock=lambda: now[0])
	for second in range(WRONG_TRIES):
		now[0] = second
		assert not door.accept('guesser', f'guess number {second}')
	with pytest.raises(TooManyTries):
		door.accept('guesser', CODE)
	assert not door.admits('guesser')
	now[0] = 60
	assert door.accept('friend', CODE), 'the first wrong try is a minute old'
	assert not door.accept('guesser', 'one more guess')
	with pytest.raises(TooManyTries):
		door.accept('guesser', 'and another')
	db.close()


def test_too_many_wrong_codes_are_told_as_such(tmp_path):
	with server(tmp_path) as client:
		client.get('/')
		answers = [give(client, f'wrong code {number}') for number in range(WRONG_TRIES + 1)]
		assert [answer.status_code for answer in answers] == [403] * WRONG_TRIES + [429]
		assert answers[-1].headers['retry-after'] == '60'
