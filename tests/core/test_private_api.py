"""HTTP boundary shared by both guard modes, including deliberately malformed input."""

import asyncio
from typing import Literal, get_args
from uuid import UUID, uuid4

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.core.sessions import api
from app.core.sessions.api import Commands
from app.core.sessions.wire import Input
from app.core.web_policy import COOKIE
from app.features.student_portal.bridge import LivePortalBridge
from app.main import PRIVATE_COMMANDS, build_app
from tests.support.private import BASE, ENDPOINT, Decisions, request_private


def connect(client, source='pine', manual=None):
	start = request_private(client, 'start', source=source).json()
	assert start['status'] == 'waiting'
	reply = request_private(client, 'confirm', start['proof'], manual=manual).json()
	assert reply['status'] == 'ready' and reply['proof'] != start['proof']
	return reply['proof']


def test_hosted_origin_cookie_and_portal_access(tmp_path):
	origin = 'https://assistant.example.edu'
	app = build_app(public_origin=origin, database=tmp_path / 'hosted.db')
	app.state.keepers = ()
	with TestClient(app, base_url=origin, headers={'Origin': origin}) as client:
		page = client.get('/')
		assert page.status_code == 200 and 'Secure' in page.headers['set-cookie']
		assert (
			'data-hosted' in page.text
			and 'data-local-only' not in page.text
			and 'frame-ancestors' in page.headers['Content-Security-Policy']
		)
		assert client.get('/', headers={'host': 'untrusted.example.edu'}).status_code == 400
		assert client.post(ENDPOINT, headers={'Origin': 'https://another.example.edu'}, json={'op': 'status'}).status_code == 403
		assert client.post('/api/messages', headers={'Origin': 'https://another.example.edu'}, json={}).status_code == 403
		assert app.state.portal_factory is LivePortalBridge
		proof = connect(client)
		result = request_private(client, 'ask', proof, action='next', message_id=str(uuid4())).json()
		assert result['result']['classes'][0]['room'] == 'B204'
		assert client.get('/api/conversations').json() == []


@pytest.mark.parametrize('origin', ['*', 'https://*.test', 'http://chat.test', 'https://chat.test/path', 'https://me@chat.test'])
def test_hosted_requires_one_explicit_https_origin(origin):
	with pytest.raises(ValueError):
		build_app(public_origin=origin)


def test_two_features_cannot_claim_the_same_command():
	class Mine(Input):
		op: Literal['open']

	class Theirs(Input):
		op: Literal['open']

	with pytest.raises(TypeError, match='open'):
		Commands({Mine: None}, {Theirs: None})


def test_only_same_origin_with_cookie_and_tab_secret(client):
	for origin in ['http://localhost', BASE + ':9090', 'null', 'https://fake.invalid']:
		assert client.post(ENDPOINT, headers={'Origin': origin}, json={'op': 'start', 'source': 'pine'}).status_code == 403
	assert (
		client.post(ENDPOINT, headers={'Sec-Fetch-Site': 'cross-site'}, json={'op': 'start', 'source': 'sea'}).status_code == 403
	)
	assert client.post(ENDPOINT, data={'op': 'start'}).status_code == 415
	assert client.get(ENDPOINT).status_code == 405
	token = connect(client)
	assert request_private(client, 'status', token).status_code == 200
	assert request_private(client, 'status').status_code == 401
	assert request_private(client, 'disconnect', 'wrong').status_code == 401
	client.cookies.clear()
	assert request_private(client, 'status', token).status_code == 401
	client.get('/')
	assert client.cookies.get(COOKIE)
	assert request_private(client, 'status', token).status_code == 401


def test_a_sign_in_stays_on_its_device_when_two_devices_belong_to_one_student(client, monkeypatch):
	# Without accounts every browser is a student of its own. This is what an account will change.
	monkeypatch.setattr(api, 'owner', lambda request: 'one student')
	computer, proof = client.cookies[COOKIE], connect(client)
	client.cookies.clear()
	client.get('/')
	assert request_private(client, 'status', proof).status_code == 401
	assert request_private(client, 'disconnect', connect(client, 'sea')).status_code == 200
	client.cookies.clear()
	client.cookies.set(COOKIE, computer)
	assert request_private(client, 'status', proof).json()['status'] == 'ready'


# These open a session, so they need no secret. Every other command belongs to a session and must check it.
OPENS_A_SESSION = {'start', 'start_records', 'start_eclass', 'start_library'}
# Where the first action of a command needs more than the command itself.
SIMPLE_ACTION = {'ask': 'next', 'records': 'resume'}


def smallest(command: type[Input]) -> dict:
	"""A valid body with only what the command needs."""
	needed = {name: field.annotation for name, field in command.model_fields.items() if field.is_required()}
	body = {name: str(uuid4()) if kind is UUID else get_args(kind)[0] for name, kind in needed.items()}
	return body | ({'action': SIMPLE_ACTION[body['op']]} if body['op'] in SIMPLE_ACTION else {})


@pytest.mark.parametrize('command', PRIVATE_COMMANDS.handlers, ids=lambda command: command.__name__)
def test_a_command_with_another_secret_is_refused_and_leaves_the_session_alone(client, command):
	proof, body = connect(client), smallest(command)
	refused = client.post(ENDPOINT, json=body, headers={'X-Bufs-Session': 'a' * len(proof)})
	if body['op'] in OPENS_A_SESSION:
		assert refused.status_code == 200 and refused.json()['proof'] != proof
	else:
		assert (refused.status_code, refused.json()) == (401, {'error': 'expired'})
		assert request_private(client, 'status', proof).status_code == 200


def test_input_is_closed_and_never_reflected(client):
	assert request_private(client, 'start', source='live').status_code == 400
	assert request_private(client, 'start', source='pine', url='https://example.test').status_code == 400
	proof = request_private(client, 'start', source='pine').json()['proof']
	bad = request_private(client, 'confirm', proof, student_id='id-canary', password='secret-canary', verified=True)
	assert bad.status_code == 400 and 'canary' not in bad.text
	assert request_private(client, 'confirm', proof, manual={'year': 2027, 'season': 'spring', 'rows': []}).status_code == 400
	assert request_private(client, 'confirm', proof, junk='a' * 66000).status_code == 413
	new = request_private(client, 'confirm', proof).json()['proof']
	assert request_private(client, 'confirm', proof).status_code == 401
	assert request_private(client, 'confirm', new).status_code == 409
	assert request_private(client, 'disconnect', new).json() == {'status': 'closed'}
	assert request_private(client, 'status', new).status_code == 401


def test_switching_revokes_the_previous_tab_and_cancelling_leaves_no_grant(client):
	proof = connect(client)
	pending = request_private(client, 'start', source='sea').json()['proof']
	assert request_private(client, 'status', proof).status_code == 401
	assert request_private(client, 'disconnect', pending).status_code == 200
	assert request_private(client, 'confirm', pending).status_code == 401


def test_private_next_class_and_retry_never_create_a_public_thread(client):
	proof = connect(client)
	key = str(uuid4())
	first = request_private(client, 'ask', proof, message_id=key, action='next')
	assert first.status_code == 200
	receipt = first.json()
	assert receipt['result']['classes'][0]['room'] == 'B204'
	assert 'proof' not in receipt
	assert request_private(client, 'ask', proof, message_id=key, action='next').json()['run_id'] == receipt['run_id']
	assert request_private(client, 'ask', proof, message_id=key, action='tomorrow').status_code == 409
	assert client.get('/api/messages/' + key).status_code == 404
	assert client.get('/api/runs/' + receipt['run_id'] + '/research').status_code == 404
	assert request_private(client, 'ask', proof, message_id=key, action='open-url').status_code == 400
	assert request_private(client, 'ask', proof, message_id=key, action='next', student_id='sea').status_code == 400
	assert request_private(client, 'disconnect', proof).status_code == 200
	assert request_private(client, 'ask', proof, message_id=key, action='next').status_code == 401


def test_missing_dates_offer_only_the_term_and_never_send_a_public_question_automatically(client):
	manual = {
		'year': 2029,
		'season': 'spring',
		'rows': [{'weekday': 0, 'title': 'course-canary', 'start': '07:47', 'room': 'room-canary'}],
	}
	proof = connect(client, 'manual', manual)
	answer = request_private(client, 'ask', proof, action='next', message_id=str(uuid4())).json()['result']
	questions = answer['public_questions']
	assert '2029' in questions['en'] and '2029' in questions['ko']
	assert all('canary' not in q and '07:47' not in q and proof not in q for q in questions.values())
	week = request_private(client, 'ask', proof, action='week', message_id=str(uuid4())).json()['result']
	assert 'public_questions' not in week and 'calendar' not in week


def test_interpreter_receives_no_records_only_the_previous_operation(client):
	interpreter = client.app.state.private_interpreter = Decisions('tomorrow', 'repeat', 'wednesday', 'next')
	proof = connect(client)

	def ask(question):
		return request_private(client, 'ask', proof, text=question, message_id=str(uuid4())).json()['result']

	tomorrow = ask('내일은?')
	assert tomorrow['date'] == '2026-09-16'
	assert ask('Where are they?') == tomorrow
	assert ask('수요일 시간표')['status'] == 'weekly'
	proof = connect(client, 'sea')
	assert ask('Where is my next class?')['classes'][0]['room'] == 'D301'
	assert interpreter.calls == [
		('내일은?', None),
		('Where are they?', 'tomorrow'),
		('수요일 시간표', 'tomorrow'),
		('Where is my next class?', None),
	]


def test_unavailable_invalid_ambiguous_and_non_timetable_requests_never_read(client, monkeypatch):
	from app.features.timetable.access import LocalReader

	async def forbidden(self):
		pytest.fail('An unsupported operation reached the timetable reader')

	monkeypatch.setattr(LocalReader, 'read_timetable', forbidden)
	client.app.state.private_interpreter = Decisions('exam', 'guide', 'clarify', 'repeat', 'unsupported', None, 'execute')
	proof = connect(client)
	for expected in ('exam', 'guide', 'clarify', 'clarify', 'unsupported', 'unavailable', 'unavailable'):
		reply = request_private(client, 'ask', proof, text='Synthetic question', message_id=str(uuid4()))
		assert reply.json()['result'] == {'status': expected, 'classes': []}


def test_invalid_private_turns_are_rejected_before_local_inference(client):
	model = client.app.state.private_interpreter = Decisions()
	proof = connect(client)
	for invalid in ({}, {'text': '  '}, {'text': 'x' * 501}, {'text': 'query', 'action': 'next'}, {'action': 'delete'}):
		assert request_private(client, 'ask', proof, message_id=str(uuid4()), **invalid).status_code == 400
	assert request_private(client, 'ask', 'wrong', text='test', message_id=str(uuid4())).status_code == 401
	assert not model.calls


def test_referenced_answer_survives_a_clock_change_but_a_new_question_uses_the_new_time(client, monkeypatch):
	from app.features.timetable import commands
	from app.features.timetable.demo import DEMO_NOW

	client.app.state.private_interpreter = Decisions('repeat')
	proof = connect(client)

	def turn(**query):
		return request_private(client, 'ask', proof, message_id=str(uuid4()), **query).json()['result']

	first = turn(action='next')
	assert first['classes'][0]['room'] == 'B204'
	monkeypatch.setattr(commands, 'DEMO_NOW', DEMO_NOW.replace(hour=11))
	assert turn(text='Where was that again?') == first
	assert turn(action='next')['classes'][0]['online']


def test_use_question_time_if_a_class_starts_during_inference(client, monkeypatch):
	from app.features.timetable import commands
	from app.features.timetable.demo import DEMO_NOW

	before = DEMO_NOW.replace(hour=9, minute=59, second=59)
	clock = [before]
	monkeypatch.setattr(commands, 'seoul_now', lambda: clock[0])

	class Slow:
		async def decide(self, text, previous):
			clock[0] = before.replace(hour=10, minute=0, second=1)
			return 'next'

	client.app.state.private_interpreter = Slow()
	row = {'weekday': before.weekday(), 'title': 'One', 'start': '10:00'}
	proof = connect(client, 'manual', {'year': 2026, 'season': 'fall', 'rows': [row, row, {**row, 'start': '11:00'}]})
	first = request_private(client, 'ask', proof, text='Next class?', message_id=str(uuid4())).json()['result']
	assert [item['start'] for item in first['classes']] == ['10:00']
	second = request_private(client, 'ask', proof, action='next', message_id=str(uuid4())).json()['result']
	assert [item['start'] for item in second['classes']] == ['11:00']


def test_reader_failure_is_generic_and_retryable_with_no_sensitive_logs(client, caplog):
	class Broken:
		async def decide(self, text, previous):
			raise RuntimeError('DO-NOT-LOG-INPUT ' + text)

	client.app.state.private_interpreter = Broken()
	proof = connect(client)
	key = str(uuid4())
	reply = request_private(client, 'ask', proof, text='SECRET-VALUE', message_id=key)
	assert reply.status_code == 503
	assert 'SECRET-VALUE' not in caplog.text + reply.text
	assert proof not in caplog.text + reply.text
	client.app.state.private_interpreter = Decisions('today')
	assert request_private(client, 'ask', proof, text='SECRET-VALUE', message_id=key).status_code == 200


def test_server_rejects_draft_for_missing_read_permission(client):
	waiting = request_private(client, 'start', source='manual').json()
	assert (
		request_private(client, 'ask', waiting['proof'], text='private-turn-canary', message_id=str(uuid4())).status_code == 401
	)
	assert 'proof' not in request_private(client, 'status', waiting['proof']).json()
	assert request_private(client, 'disconnect', waiting['proof']).status_code == 200


def test_only_one_verified_tab_can_open_a_waiting_display(client):
	from tests.support.portal import CREDITS, Local, Window

	class FakeDisplay(Window):
		live = True
		view_finished = False
		opens = 0

		async def display(self):
			self.opens += 1
			reader = asyncio.StreamReader()
			reader.feed_data(b'RFB test')

			class Sink:
				def close(self):
					pass

			class FakeProcess:
				stdin = Sink()
				stdout = reader
				returncode = 0

				async def wait(self):
					return 0

			return FakeProcess()

	window = FakeDisplay()

	class Transport:
		live = True

		def __new__(cls):
			return window

	client.app.state.portal_factory = Transport
	client.app.state.private_interpreter = Local()
	start = request_private(client, 'start_records', language='en').json()
	proof = start['proof']

	def step(previous, action, **extra):
		return request_private(
			client, 'records', proof, step=previous['step'], message_id=str(uuid4()), action=action, **extra
		).json()['result']

	consent = step(start, 'plan', text=CREDITS)
	assert consent['live'] and 'demo' not in consent and not window.opened
	waiting = step(consent, 'connect', pause_after_signin=True)
	assert waiting['stage'] == 'waiting'
	url = 'ws://127.0.0.1/api/portal/display'
	auth = {'proof': proof, 'step': waiting['step']}

	def rejected(payload, origin=BASE):
		with pytest.raises(WebSocketDisconnect), client.websocket_connect(url, headers={'Origin': origin}) as sock:
			sock.send_json(payload)
			sock.receive_bytes()

	rejected(auth, 'https://evil.example')
	rejected({**auth, 'proof': 'other-tab'})
	rejected({**auth, 'step': consent['step']})
	assert not window.opens
	with client.websocket_connect(url, headers={'Origin': BASE}) as old:
		old.send_json(auth)
		assert old.receive_bytes() == b'RFB test'
		# The same tab comes back on another network, before anyone knows that its first line is dead. There is still only one.
		with client.websocket_connect(url, headers={'Origin': BASE}) as new:
			new.send_json(auth)
			assert new.receive_bytes() == b'RFB test'
			with pytest.raises(WebSocketDisconnect):
				old.receive_bytes()
	window.signed_in = True
	assert step(waiting, 'resume')['signed_in']
	rejected(auth)
	assert not window.visits and window.opens == 2
	request_private(client, 'disconnect', proof)
	rejected(auth)
