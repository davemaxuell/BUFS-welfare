"""Consent, response provenance and isolation tests. Every record below is fictional."""

import asyncio
import json
from uuid import uuid4

import httpx
import pytest
from pydantic import ValidationError
from pydantic_ai.models import override_allow_model_requests

import server
import test_private_api
from conversations import Conversations, Question
from goals import Goal, browser_task
from student_portal.language import GeminiInterpreter
from student_portal.records.bridge import PrivateBrowser
from student_portal.records.catalog import REPORTS, public_question
from student_portal.records.examples import SAMPLES
from student_portal.records.reasoning import (
	Access,
	MenuChoice,
	Purpose,
	Reading,
	Row,
	Selection,
	Verification,
	grounded,
)
from student_portal.records.research import Effect, Step
from student_portal.records.workflow import Command, Records
from student_portal.sessions import Expired
from test_goals import SHUTTLE, approved, fake_browser, reply
from test_private_api import request_private

client = test_private_api.client
CREDITS = 'how many credits do I need to take more to graduate'


class Local:
	def __init__(self):
		self.inputs = []
		self.intent = 'Own'
		self.source = 'credit_audit'
		self.reading = Reading(evidence=[1], reply='The report shows 22 credits remaining.', result='Direct')
		self.verdict = 'Supported'
		self.purpose = Purpose(actor='Self', operation='Read')
		self.offline = False
		self.found = True

	async def structured(self, messages, schema, **kwargs):
		self.inputs.append((schema.__name__, json.loads(messages[-1]['content'])))
		if self.offline:
			return None
		if schema is Access:
			return Access(intent=self.intent)
		if schema is Purpose:
			return self.purpose
		if schema is Verification:
			return Verification(result=self.verdict)
		if schema is Selection:
			return Selection(source=self.source)
		if schema is Reading:
			return self.reading
		if schema is Effect:
			return Effect(effect='Search' if self.inputs[-1][1].get('button') == '조회' else 'Shows')
		if issubclass(schema, Step):
			lines = json.loads(messages[-1]['content']).get('lines', {})
			return schema(seen='The report.', keep=[int(i) for i in lines], move='answer' if self.found else 'stop')
		raise AssertionError(schema.__name__)


def screen(key, *lines, controls=(), part=(1, 1), notices=(), inner=False, entry=0, turn=0, born=None):
	"""A page as the reader reports it, without its cursor. Turn counts replies, and born says which one brought a line."""
	return {
		'page': key,
		'inner': inner,
		'entry': entry,
		'turn': turn,
		'lines': list(lines),
		'born': [turn] * len(lines) if born is None else list(born),
		'controls': list(controls),
		'part': list(part),
		'sought': '',
		'notices': list(notices),
	}


class Window:
	# Whether a student who has a form sent nothing at all from it.
	nothing_sent = False

	def __init__(self):
		self.opened = 0
		self.signed_in = False
		self.closed = False
		self.checks = 0
		self.visits = []
		self.targeted = True
		self.rows = ['전체 부족학점 · 22', 'unreleased-canary · 772', '전공 부족학점 · 6']

	async def open(self):
		self.opened += 1

	async def verify(self, *, refresh=False):
		self.checks += 1
		return self.signed_in

	async def valid(self):
		return self.signed_in and not self.closed

	async def navigate(self, op, key, *, cursor=None, choice=None, option=None, text=None, filling=False, lookup=False):
		assert self.signed_in
		token = uuid4().hex
		if op == 'survey':
			self.pending_menu = False
			return {'state': 'link', 'cursor': token, 'options': [REPORTS[key].title]}
		assert op == 'follow' and cursor
		reply = await self.explore(key, choice) if self.pending_menu else await self.read(key, navigate=True)
		if reply['state'] == 'menu':
			self.pending_menu = True
			return {'state': 'branches', 'cursor': token, 'options': reply['options']}
		return {'state': 'page', 'cursor': token, **screen(key, *reply.get('rows', []))}

	async def read(self, key, navigate=False):
		assert self.signed_in
		self.visits.append((key, navigate))
		return {'state': 'review', 'rows': list(self.rows), 'targeted': self.targeted} if self.rows else {'state': 'manual'}

	async def unsent(self):
		return self.nothing_sent

	async def close(self):
		self.closed = True


class Browser:
	def __init__(self, client, language='en'):
		self.client = client
		self.window = Window()
		self.model = Local()
		client.app.state.private_interpreter = self.model
		client.app.state.portal_factory = lambda: self.window
		start = request_private(client, 'start_records', language=language).json()
		assert start['status'] == 'ready'
		self.proof = start['proof']
		self.step = start['step']

	def payload(self, action, **kwargs):
		return {'step': self.step, 'message_id': str(uuid4()), 'action': action, **kwargs}

	def post(self, cmd):
		return request_private(self.client, 'records', self.proof, **cmd)

	def act(self, action, stage, **kwargs):
		self.last = self.payload(action, **kwargs)
		reply = self.post(self.last)
		assert reply.status_code == 200, reply.text
		result = reply.json()['result']
		assert result['stage'] == stage, result
		assert result['step'] != self.step
		self.step = result['step']
		return result

	def connect(self, question=CREDITS):
		offer = self.act('plan', 'consent', text=question)
		assert not self.window.opened
		assert offer['report']['id'] == self.model.source
		self.act('connect', 'waiting')
		assert not self.window.checks and self.window.opened == 1

	def review(self):
		self.connect()
		self.window.signed_in = True
		self.act('verify', 'review')


@pytest.mark.parametrize('mode', ['only', 'also'])
@pytest.mark.parametrize('scope', [True, False])
@pytest.mark.asyncio
async def test_goal_offers_private_handoff_without_researching_personal_part(monkeypatch, scope, mode):
	goal = SHUTTLE.model_copy(update={'records': mode})
	seen = []

	async def respond(messages, info):
		seen.append(messages)
		return reply(approved(goal) if scope else goal.model_dump_json())

	browser = fake_browser(monkeypatch, respond, allow_chrome=mode != 'only')
	question = Question(CREDITS, 'ko' if scope else 'en', history=[{'role': 'user', 'text': 'previous-canary'}])
	with override_allow_model_requests(False):
		result = await server.drive(question, 3, lambda _: None, scope_check=scope)
	assert len(seen) == 1
	assert result.get('offer') == 'student_records' and 'My BUFS' not in result['answer']
	if mode == 'only':
		assert result['steps'] == 0 and result['success'] and not browser
		with pytest.raises(ValueError):
			browser_task(question, goal)
	else:
		assert len(browser) == 1 and goal.research_json() in browser[0]['task']
		assert not any(item in browser[0]['task'] for item in (CREDITS, 'previous-canary', '"records"'))


def test_single_channel_and_report_inventory():
	assert set(SAMPLES) <= set(REPORTS)
	with pytest.raises(ValidationError):
		Goal.model_validate({**SHUTTLE.model_dump(), 'timetable': 'only', 'records': 'only'})


def test_web_demo_pauses_without_granting_record_access(client):
	b = Browser(client)
	assert b.post(b.payload('connect', pause_after_signin=True)).status_code == 409
	b.act('plan', 'consent', text=CREDITS)
	assert b.post(b.payload('connect', window='separate')).status_code == 400
	waiting = b.act('connect', 'waiting', pause_after_signin=True)
	assert waiting['demo'] and waiting['sign_in_only'] and b.window.opened == 1
	before = list(b.model.inputs)
	b.window.signed_in = True
	offer = b.act('resume', 'consent')
	assert offer['signed_in'] and offer['connected'] and not b.window.visits and b.model.inputs == before
	assert b.post(b.payload('connect', pause_after_signin=True)).status_code == 409
	b.act('lookup', 'answered')
	assert b.window.opened == 1 and b.window.visits == [('credit_audit', True)]


def test_real_interpreter_sends_only_approved_rows_after_sign_in(client, caplog):
	gemini = client.app.state.private_interpreter
	assert isinstance(gemini, GeminiInterpreter)
	b = Browser(client)
	requests = []
	replies = {
		'Access': {'intent': 'Own'},
		'Selection': {'source': 'credit_audit', 'related': []},
		'Reading': {'evidence': [1], 'reply': '22 credits left.', 'result': 'Direct'},
		'Verification': {'result': 'Supported'},
	}

	def handler(request):
		body = json.loads(request.content)
		assert 'cookie' not in request.headers
		assert b.proof not in request.content.decode() and b.step not in request.content.decode()
		kind = body['generationConfig']['responseJsonSchema']['title']
		requests.append((kind, json.loads(body['contents'][0]['parts'][0]['text'])))
		return httpx.Response(
			200, json={'candidates': [{'finishReason': 'STOP', 'content': {'parts': [{'text': json.dumps(replies[kind])}]}}]}
		)

	gemini._key = 'fictional-token'
	gemini._transport = httpx.MockTransport(handler)
	client.app.state.private_interpreter = gemini
	b.act('plan', 'consent', text=CREDITS)
	b.act('connect', 'waiting', pause_after_signin=True)
	b.window.signed_in = True
	b.act('resume', 'consent')
	assert not b.window.visits
	b.act('connect', 'review')
	assert [kind for kind, _ in requests] == ['Access', 'Selection']
	assert all('rows' not in data for _, data in requests)
	result = b.act('approve', 'answered', selected=[0])
	assert result['answer'] == '22 credits left.'
	assert [kind for kind, _ in requests[2:]] == ['Reading', 'Verification']
	assert all(data['rows'] == {'1': b.window.rows[0]} for _, data in requests[2:])
	assert 'unreleased-canary' not in str(requests) and b.window.rows[2] not in str(requests)
	assert 'fictional-token' not in caplog.text and b.window.rows[0] not in caplog.text


def test_browser_can_authenticate_without_a_report_grant(client):
	b = Browser(client)
	b.act('plan', 'consent', text=CREDITS)
	assert b.post(b.payload('research', pause_after_signin=True)).status_code == 400
	assert b.post(b.payload('connect', pause_after_signin='yes')).status_code == 400
	assert not b.window.opened
	waiting = b.act('connect', 'waiting', pause_after_signin=True)
	assert waiting['sign_in_only'] and waiting['demo']
	b.window.signed_in = True
	offer = b.act('resume', 'consent')
	assert offer['signed_in'] and not b.window.visits
	assert b.post(b.payload('connect', pause_after_signin=True)).status_code == 409
	b.act('research', 'answered')
	assert b.window.opened == 1 and b.window.visits == [('credit_audit', True)]


def test_progress_is_passive_private_and_expires_with_the_session(client):
	b = Browser(client)
	b.connect()
	session = next(iter(client.app.state.private_sessions.active.values()))
	deadline = session.deadline
	assert request_private(client, 'progress', 'wrong').status_code == 401
	assert request_private(client, 'progress', b.proof).json() == {'progress': 'waiting'}
	assert not b.window.checks and not b.window.visits
	assert session.deadline == deadline
	request_private(client, 'disconnect', b.proof)
	assert request_private(client, 'progress', b.proof).status_code == 401


def test_manual_check_only_wakes_current_sign_in_and_preserves_review_and_deadline(client):
	b = Browser(client)
	assert request_private(client, 'check_login', b.proof, step=b.step).status_code == 409
	b.connect()
	session = next(iter(client.app.state.private_sessions.active.values()))
	flow = session.records
	step, deadline, login_deadline = b.step, session.deadline, flow.login_deadline
	assert request_private(client, 'check_login', 'wrong', step=step).status_code == 401
	assert request_private(client, 'check_login', b.proof, step=str(uuid4())).status_code == 409
	assert request_private(client, 'check_login', b.proof, step=step, verified=True).status_code == 400
	assert not flow.recheck.is_set()
	for _ in range(2):
		assert request_private(client, 'check_login', b.proof, step=step).json() == {'status': 'checking'}
	assert flow.recheck.is_set() and flow.progress == 'checking_login' and not flow.verified
	assert not b.window.checks and not b.window.visits
	assert session.deadline == deadline and flow.login_deadline == login_deadline
	b.window.signed_in = True
	assert b.act('resume', 'review')['connected']
	assert b.window.checks == 1 and b.window.visits == [('credit_audit', True)]
	assert not flow.approved and not flow.recheck.is_set()
	assert request_private(client, 'check_login', b.proof, step=step).status_code == 409
	request_private(client, 'disconnect', b.proof)
	assert request_private(client, 'check_login', b.proof, step=step).status_code == 401


def test_unavailable_transport_rejects_browser_launch_and_forged_signin(client):
	b = Browser(client)
	client.app.state.portal_factory = None
	result = request_private(client, 'start_records', language='en').json()
	b.step, b.proof = result['step'], result['proof']
	assert 'demo' not in b.act('plan', 'consent', text=CREDITS)
	for action in ('connect', 'research', 'lookup', 'resume'):
		assert b.post(b.payload(action)).status_code == 409
	for fields in ({'window': 'separate'}, {'demo': True}, {'verified': True}):
		assert b.post(b.payload('connect', **fields)).status_code == 400
	assert not b.window.opened
	b.act('share', 'review', text='전체 부족학점 · 22')
	assert '22' in b.act('approve', 'answered', selected=[0])['answer']


def test_one_report_grant_auto_answers_once_and_is_never_inherited(client):
	b = Browser(client)
	b.act('plan', 'consent', text=CREDITS)
	assert b.post(b.payload('resume')).status_code == 409
	b.act('lookup', 'waiting')
	assert b.post(b.payload('verify')).status_code == 409
	assert not b.window.visits and not b.window.checks
	b.window.signed_in = True
	answer = b.act('resume', 'answered')
	assert b.post(b.last).json()['result'] == answer
	assert b.window.visits == [('credit_audit', True)] and len(answer['evidence']) == 1
	assert 'unreleased-canary' not in str(answer)
	b.model.reading = Reading(evidence=[], reply='', result='Missing')
	b.model.source = 'grades'
	b.act('plan', 'consent', text='What is my GPA?')
	assert b.window.visits == [('credit_audit', True)]
	b.act('connect', 'review')
	assert b.window.visits[-1] == ('grades', True) and b.window.opened == 1


@pytest.mark.parametrize('issue', ['manual', 'uncertain', 'oversize', 'identifier'])
def test_automatic_read_cannot_expand_to_unapproved_data(client, issue, monkeypatch):
	monkeypatch.setattr('student_portal.records.workflow.MAX_EVIDENCE', 6000)
	b = Browser(client)
	b.act('plan', 'consent', text=CREDITS)
	b.act('lookup', 'waiting')
	if issue == 'manual':
		b.window.rows = []
	elif issue == 'uncertain':
		b.window.targeted = False
	elif issue == 'oversize':
		b.window.rows = ['x' * 230] * 32
	else:
		b.window.rows = ['student 000000000']
	b.window.signed_in = True
	result = b.act('resume', 'manual' if issue in ('manual', 'identifier') else 'review')
	assert '000000000' not in str(result)
	if issue == 'identifier':
		assert b.post(b.payload('approve', selected=[0])).status_code == 409
	assert 'Reading' not in str(b.model.inputs)


def test_closed_screen_cannot_receive_auto_permission(client):
	b = Browser(client)
	b.model.source = 'contact_details'
	b.act('plan', 'consent', text='What is my address on file?')
	assert b.post(b.payload('lookup')).status_code == 409
	assert b.post(b.payload('sample')).status_code == 409
	assert not b.window.opened


@pytest.mark.asyncio
@pytest.mark.parametrize('picked,expected', [(2, 2), (None, 0), (0, 0), (3, 0)])
async def test_menu_choice_never_expands_the_approved_report_or_row_scope(picked, expected):
	class Reader(Window):
		async def read(self, key, navigate=False):
			assert key == 'credit_audit' and navigate
			return {'state': 'menu', 'options': ['Facilities', 'Degree progress']}

		async def explore(self, key, choice):
			self.visits.append((key, choice))
			return {'state': 'review', 'rows': self.rows, 'targeted': True} if choice else {'state': 'manual'}

	class Selector(Local):
		async def structured(self, messages, schema, **kwargs):
			assert schema is MenuChoice
			assert 'private-canary' not in str(messages)
			return MenuChoice(index=picked) if picked is not None else None

	window = Reader()
	window.signed_in = True
	flow = Records('en', demo=True, report='credit_audit', question='private-canary', stage='consent')
	model = Selector()
	await flow.connect(lambda: window, model, False)
	result = await flow.resume(model)
	assert window.visits == [('credit_audit', expected)]
	assert result['stage'] == ('review' if expected else 'manual')
	assert 'Degree progress' not in str(result)
	assert not flow.approved and not flow.authorized_report


@pytest.mark.asyncio
async def test_disconnect_during_menu_selection_stops_before_any_navigation():
	window = Window()
	window.signed_in = True
	flow = Records('en', demo=True, report='credit_audit', question=CREDITS)

	async def menu(*args, **kwargs):
		return {'state': 'menu', 'options': ['Degree progress']}

	class Cancelled(Local):
		async def structured(self, messages, schema, **kwargs):
			await flow.revoke()
			return MenuChoice(index=1)

	window.read = menu
	model = Cancelled()
	await flow.connect(lambda: window, model, True)
	with pytest.raises(Expired):
		await flow.resume(model)
	assert window.closed and not window.visits and not flow.approved and not flow.authorized_report


def test_abandoned_login_expires_without_reading(client, monkeypatch):
	from student_portal.records import workflow

	monkeypatch.setattr(workflow, 'SIGN_IN_SECONDS', 0.04)
	b = Browser(client)
	b.act('plan', 'consent', text=CREDITS)
	b.act('lookup', 'waiting')
	assert b.act('resume', 'consent')['issue'] == 'login'
	assert b.window.closed and not b.window.visits
	assert b.post(b.payload('resume')).status_code == 409


def test_manual_retries_cannot_renew_login_or_accept_a_late_success(client):
	b = Browser(client)
	b.connect()
	flow = next(iter(client.app.state.private_sessions.active.values())).records
	deadline = flow.login_deadline
	b.act('verify', 'waiting')
	assert flow.login_deadline == deadline
	flow.login_deadline = 1
	b.window.signed_in = True
	assert request_private(client, 'check_login', b.proof, step=b.step).status_code == 401
	assert b.act('verify', 'consent')['issue'] == 'login'
	assert b.window.closed and not b.window.visits and not flow.verified


def test_disappearing_tab_cannot_leave_a_sign_in_window_open(client):
	b = Browser(client)
	b.connect()
	sessions = client.app.state.private_sessions
	flow = next(iter(sessions.active.values())).records
	flow.login_deadline = 1
	client.portal.call(sessions.reap)
	assert request_private(client, 'status', b.proof).status_code == 401
	assert b.window.closed and not b.window.visits and not flow.question


@pytest.mark.asyncio
async def test_manual_check_during_automatic_return_cannot_repeat_the_approved_read():
	checking, release = asyncio.Event(), asyncio.Event()

	class Returning(Window):
		async def verify(self, *, refresh=False):
			assert not refresh
			checking.set()
			await release.wait()
			return await super().verify()

	window, model = Returning(), Local()
	flow = Records('en', report='credit_audit', question=CREDITS)
	await flow.connect(lambda: window, model, True)
	job = asyncio.create_task(flow.resume(model))
	await checking.wait()
	flow.request_recheck(flow.step)
	flow.request_recheck(flow.step)
	window.signed_in = True
	release.set()
	assert (await job)['stage'] == 'answered'
	assert window.checks == 1 and window.visits == [('credit_audit', True)]
	assert not flow.recheck.is_set() and not flow.authorized_report
	await flow.revoke()


@pytest.mark.asyncio
async def test_disconnect_during_login_confirmation_cannot_restore_the_grant():
	started, release = asyncio.Event(), asyncio.Event()

	class Delayed(Window):
		async def verify(self, *, refresh=False):
			started.set()
			await release.wait()
			return True

	browser, model = Delayed(), Local()
	flow = Records('en', report='credit_audit', question=CREDITS)
	await flow.connect(lambda: browser, model, True)
	task = asyncio.create_task(flow.resume(model))
	await started.wait()
	await flow.revoke()
	release.set()
	with pytest.raises(Expired):
		await task
	assert not flow.verified and not flow.authorized_report and not flow.progress
	assert not model.inputs and not browser.visits and browser.closed


def test_two_phase_login_review_and_exactly_once_transport(client):
	b = Browser(client)
	b.connect()
	assert b.post(b.last).json()['result']['stage'] == 'waiting'
	assert b.window.opened == 1
	assert b.post({**b.last, 'message_id': str(uuid4())}).status_code == 409
	assert b.post(b.payload('scan')).status_code == 409
	assert b.post(b.payload('approve', selected=[0])).status_code == 409
	assert b.act('verify', 'waiting')['issue'] == 'login'
	assert not b.window.visits
	b.window.signed_in = True
	preview = b.act('verify', 'review')
	previous = b.last
	assert b.window.visits == [('credit_audit', True)] and preview['rows'] == b.window.rows
	assert preview['origin'] == 'portal'
	assert 'unreleased-canary' not in str(b.model.inputs)
	assert b.post(b.payload('approve', selected=[7])).status_code == 409
	result = b.act('approve', 'answered', selected=[0])
	assert result['evidence'] == [{'report': '졸업 → 학업성적사정표', 'text': b.window.rows[0], 'origin': 'portal'}]
	assert all('unreleased-canary' not in str(x) for x in [b.model.inputs, result])
	assert b.post(previous).status_code == 409
	session = next(iter(client.app.state.private_sessions.active.values()))
	assert not session.records.candidates and list(session.jobs) == [b.last['message_id']]
	assert previous['message_id'] in session.retired
	assert b.post(b.last).json()['result'] == result
	assert b.window.visits == [('credit_audit', True)]
	b.window.signed_in = False
	assert b.post(b.last).status_code == 401
	assert b.window.closed and not client.app.state.private_sessions.active


def test_entering_an_excerpt_discards_the_demo_and_prevents_rescanning(client):
	b = Browser(client)
	b.review()
	view = b.act('share', 'review', text='전체 부족학점 · 22')
	assert b.window.closed and not view['connected'] and not view['can_scan']
	assert 'demo' not in view and view['mode'] == 'shared'
	assert b.post(b.payload('scan')).status_code == 409
	result = b.act('approve', 'answered', selected=[0])
	assert [row['origin'] for row in result['evidence']] == ['shared']
	assert 'unreleased-canary' not in str(b.model.inputs)


def test_student_can_leave_a_blocked_sign_in_without_reading_the_window(client):
	b = Browser(client)
	b.connect()
	current = b.act('excerpt', 'consent')
	assert current['mode'] == 'shared' and current['question'] == CREDITS
	assert b.window.closed and not b.window.checks and not b.window.visits
	assert b.post(b.payload('connect')).status_code == 409
	assert b.post(b.payload('verify')).status_code == 409
	b.act('share', 'review', text='전체 부족학점 22')
	assert b.act('approve', 'answered', selected=[0])['evidence'][0]['origin'] == 'shared'


@pytest.mark.parametrize('code', ['unconfirmed', 'signed_out', 'restricted', 'browser_error', 'secret-canary'])
def test_diagnostics_only_return_fixed_codes_and_revoke_before_disclosure(client, code):
	b = Browser(client)
	b.connect()
	b.window.signed_in = True
	b.window.failure = code

	async def invalid():
		return False

	b.window.valid = invalid
	result = b.post(b.payload('resume'))
	assert result.status_code == (503 if code == 'browser_error' else 401)
	assert result.json() == {'error': 'expired' if code == 'secret-canary' else code}
	assert not b.window.visits and not client.app.state.private_sessions.active
	assert request_private(client, 'status', b.proof).status_code == 401


@pytest.mark.asyncio
async def test_rechecking_suspends_work_and_disconnect_cannot_revive_a_grant():
	class Reader(PrivateBrowser):
		def __init__(self):
			self.calls = 0
			self.closed = False

		async def open(self):
			pass

		async def close(self):
			self.closed = True

		async def _run(self, op, key='', **params):
			assert op == 'valid' and not key and not params
			self.calls += 1
			if self.closed:
				return {'state': 'expired'}
			return {'state': 'uncertain' if self.calls == 1 else 'verified'}

	for revoke in (False, True):
		reader = Reader()
		flow = Records('en', question=CREDITS, bridge=reader, verified=True, progress='exploring')
		job = asyncio.create_task(flow.check())
		await asyncio.sleep(0)
		assert flow.current_progress() == 'revalidating' and not job.done()
		if revoke:
			await flow.revoke()
			with pytest.raises(Expired):
				await job
			assert not flow.question and reader.closed
		else:
			await job
			assert flow.current_progress() == 'exploring' and reader.calls == 2
			assert flow.question == CREDITS and flow.verified
			await flow.revoke()


def test_expiry_on_status_drops_rows_and_closes_the_window(client):
	b = Browser(client)
	b.review()
	session = next(iter(client.app.state.private_sessions.active.values()))
	flow = session.records
	assert flow.candidates and flow.question
	session.deadline = 0
	assert request_private(client, 'status', b.proof).status_code == 401
	assert not session.jobs and not session.retired and not session.records
	assert b.window.closed and not flow.bridge and not flow.candidates and not flow.question


@pytest.mark.parametrize(
	'intent,stage', [('General', 'general'), ('Forbidden', 'unsupported'), ('Unclear', 'clarify'), (None, 'offline')]
)
def test_unapproved_and_unavailable_never_open_a_browser(client, intent, stage):
	b = Browser(client)
	b.model.intent = intent
	b.model.offline = intent is None
	b.act('plan', stage, text='same wording for every scripted decision')
	assert b.post(b.payload('connect')).status_code == 409
	assert not b.window.opened and not b.window.visits


@pytest.mark.parametrize(
	'inputs',
	[
		{'password': 'never'},
		{'username': 'never'},
		{'report': 'grades'},
		{'url': 'https://test.invalid'},
		{'selected': []},
		{'selected': [0, 0]},
		{'selected': [True]},
		{'selected': [-1]},
		{'selected': [120]},
		{'selected': [0], 'text': 'invented'},
		{'public_message_id': str(uuid4())},
	],
)
def test_client_cannot_send_login_fields_or_choose_its_own_page_or_rows(inputs):
	with pytest.raises(ValidationError):
		Command.model_validate({'op': 'records', 'action': 'approve', 'message_id': uuid4(), 'step': uuid4(), **inputs})


def test_scans_do_not_initiate_a_different_lookup(client):
	b = Browser(client)
	b.window.rows = []
	b.connect()
	b.window.signed_in = True
	assert b.act('verify', 'manual')['connected']
	b.window.rows = ['The first value is 22.']
	b.act('scan', 'review')
	assert b.window.visits == [('credit_audit', True), ('credit_audit', False)]
	b.model.reading = Reading(evidence=[], reply='', result='Missing')
	b.model.source = 'graduation_result'
	partial = b.act('approve', 'missing', selected=[0])
	assert partial['alternate']['id'] == 'graduation_result'
	assert 'credit_audit' not in b.model.inputs[-1][1]['catalog']
	assert len(b.window.visits) == 2
	b.act('next', 'consent')
	assert len(b.window.visits) == 2 and b.window.opened == 1
	b.act('connect', 'review')
	assert b.window.visits[-1] == ('graduation_result', True) and b.window.opened == 1
	b.model.source = 'Unknown'
	assert 'alternate' not in b.act('approve', 'missing', selected=[0])
	assert b.act('again', 'review')['rows'] == b.window.rows
	assert len(b.window.visits) == 3


def test_same_question_can_resolve_to_a_different_source_and_preview_only_the_excerpt(client):
	b = Browser(client, 'ko')
	b.model.source = 'dorm'
	r = b.act('plan', 'consent', text=CREDITS)
	assert r['report']['id'] == 'dorm' and not r['report']['automatic']
	# That page is closed to the assistant because of what is on it, so its lines are not asked for either.
	assert b.post(b.payload('share', text='합계 · 22')).status_code == 409
	b.model.source = 'scholarship'
	r = b.act('plan', 'consent', text=CREDITS)
	assert r['report']['id'] == 'scholarship'
	assert r['public_question'] == public_question('scholarship', 'ko')
	assert CREDITS not in r['public_question']
	for text in ['student 12345678', 'https://x.test/', 'never@school.test', '050-1234-5678']:
		res = b.post(b.payload('share', text=text))
		assert res.status_code == 400 and text not in res.text
	b.act('share', 'review', text='합계 · 22\npreview-only')
	assert 'preview-only' not in str(b.model.inputs)
	receipt = b.act('approve', 'answered', selected=[0])
	assert receipt['evidence'][0]['origin'] == 'shared'
	assert not b.window.opened and 'preview-only' not in str(b.model.inputs)


def test_sample_stays_fictional_offline_and_does_not_turn_into_a_real_portal_session(client):
	b = Browser(client)
	b.act('plan', 'consent', text=CREDITS)
	preview = b.act('sample', 'review')
	assert preview['rows'] == list(SAMPLES['credit_audit']) and preview['mode'] == 'sample'
	assert b.post(b.payload('share', text='other')).status_code == 409
	b.model.offline = True
	b.act('approve', 'offline_answer', selected=[2])
	b.model.offline = False
	result = b.act('retry', 'answered')
	assert result['evidence'][0]['origin'] == 'sample'
	assert not b.window.opened


def test_timetable_and_portal_permissions_cannot_be_interchanged(client):
	b = Browser(client)
	assert request_private(client, 'confirm', b.proof).status_code == 409
	assert request_private(client, 'ask', b.proof, message_id=str(uuid4()), action='today').status_code == 409
	assert request_private(client, 'records', 'not-mine', **b.payload('plan', text='No')).status_code == 401
	b.review()
	new = request_private(client, 'start', source='pine').json()
	assert b.window.closed
	assert request_private(client, 'records', new['proof'], **b.payload('approve', selected=[0])).status_code == 409
	assert b.post(b.last).status_code == 401


@pytest.mark.asyncio
async def test_revoked_before_model_finishes_cannot_release_an_answer():
	prompt = Records('en')
	model = Local()
	window = Window()
	window.signed_in = True
	prompt.stage = 'review'
	prompt.mode = 'portal'
	prompt.verified = True
	prompt.report = 'credit_audit'
	prompt.question = CREDITS
	prompt.bridge = window
	prompt.candidates = [Row('credit_audit', '전체 부족학점 · 22', 'portal')]
	cmd = Command(op='records', step=prompt.step, action='approve', selected=[0], message_id=uuid4())
	started = asyncio.Event()
	finish = asyncio.Event()
	real = model.structured

	async def slow(*args, **kwargs):
		started.set()
		await finish.wait()
		return await real(*args, **kwargs)

	model.structured = slow
	pending = asyncio.create_task(prompt.advance(cmd, model))
	await asyncio.wait_for(started.wait(), 2)
	await prompt.revoke()
	finish.set()
	with pytest.raises(Expired):
		await pending
	assert window.closed and not prompt.approved and not prompt.candidates


def test_a_general_question_reaches_a_guide_only_after_the_web(client):
	b = Browser(client)
	b.model.intent, b.model.source = 'General', 'enrolment_guide'
	b.act('plan', 'general', text='How do I register for courses?')
	offer = b.act('plan', 'consent', text='How do I register for courses?', searched=True)
	assert offer['report']['id'] == 'enrolment_guide' and 'public_question' not in offer
	assert not b.window.opened and not b.window.visits
	# The web having been searched allows nothing else, and does not carry over to the next question.
	b.model.intent = 'Forbidden'
	b2 = Browser(client)
	b2.model.intent = 'Forbidden'
	b2.act('plan', 'unsupported', text='Send the absence request for me.', searched=True)
	b2.model.intent = 'General'
	b2.act('plan', 'general', text='How do I register for courses?')
	assert b2.post(b2.payload('personal', searched=True)).status_code == 400


def test_user_clarifies_a_misread_without_opening_the_browser(client):
	b = Browser(client)
	b.model.intent = 'General'
	assert b.act('plan', 'general', text='Which room did they assign me?')['can_clarify']
	b.model.intent = 'Own'
	b.model.source = 'exam_room'
	assert b.act('personal', 'consent')['report']['id'] == 'exam_room'
	assert not b.window.opened
	assert b.post(b.payload('personal')).status_code == 409


@pytest.mark.parametrize('actor,operation', [('Other', 'Read'), ('Self', 'Change'), ('Self', 'Unsafe')])
def test_clarification_cannot_decide_the_ownership_or_action(client, actor, operation):
	b = Browser(client)
	b.model.intent = 'Forbidden'
	b.act('plan', 'unsupported', text='The original request')
	b.model.intent = 'Own'
	b.model.purpose = Purpose(actor=actor, operation=operation)
	assert 'report' not in b.act('personal', 'unsupported')
	assert b.post(b.payload('connect')).status_code == 409 and not b.window.opened


@pytest.mark.parametrize(
	'reading,verdict,expected',
	[
		('Direct', 'Supported', 'answered'),
		('Missing', 'Supported', 'missing'),
		('Direct', 'Unverified', 'missing'),
		('Direct', 'Conflict', 'missing'),
	],
)
def test_draft_requires_direct_evidence_and_independent_verification(client, reading, verdict, expected):
	b = Browser(client)
	b.review()
	b.model.source = 'Unknown'
	b.model.verdict = verdict
	b.model.reading = Reading(evidence=[1], reply='22 credits remaining.', result=reading)
	result = b.act('approve', expected, selected=[0, 2])
	assert ('answer' in result) == (expected == 'answered')
	assert 'unreleased-canary' not in str(result)
	if expected == 'missing':
		assert len(result['selected_rows']) == 2
		assert b.act('again', 'review')['rows'] == [b.window.rows[0], b.window.rows[2]]
		assert len(b.window.visits) == 1


def test_scope_mismatch_is_not_an_answer(client):
	b = Browser(client)
	b.review()
	b.model.source = 'Unknown'
	b.model.verdict = 'DifferentMeasure'
	b.model.reading = Reading(evidence=[1], reply='You need 6 credits.', result='Direct')
	missing = b.act('approve', 'missing', selected=[2])
	assert 'answer' not in missing and 'evidence' not in missing


@pytest.mark.parametrize(
	'evidence,reply_text',
	[
		([1], 'You need 99 credits.'),
		([0], '22'),
		([3], '22'),
		([1], 'https://wrong.test'),
		([], '22'),
		([1], ''),
	],
)
def test_missing_evidence_or_ungrounded_numbers_must_not_be_displayed(evidence, reply_text):
	reading = Reading(evidence=evidence, reply=reply_text, result='Direct')
	assert not grounded(reading, [Row('credit_audit', '전체 부족학점 22', 'portal')])[0]


def test_public_supplement_is_cited_standalone_and_bound_to_the_owner(tmp_path):
	store = Conversations(tmp_path / 'records.db')
	try:
		text = public_question('credit_audit', 'en')
		done = {
			'type': 'done',
			'status': 'completed',
			'answer': 'Official source.',
			'success': True,
			'evidence': [{'verdict': 'supported', 'read_ids': [1]}],
		}

		def ask(task=text, parent=None, result=None):
			msg = store.submit('owner', str(uuid4()), parent, task, 2)
			store.finish(msg.run_id, result or done)
			return msg.message_id

		msg = ask()
		assert store.record_guidance('owner', msg, text) == done['answer']
		assert not store.record_guidance('else', msg, text)
		assert not store.record_guidance('owner', msg, 'other question')
		assert not store.record_guidance('owner', ask(parent=msg), text)
		assert not store.record_guidance('owner', ask(result={**done, 'evidence': []}), text)
		assert not store.record_guidance('owner', ask(result={**done, 'offer': 'student_records'}), text)
		assert not store.record_guidance('owner', ask(result={**done, 'success': False}), text)
		private = ask('private prompt', result={**done, 'offer': 'student_records'})
		q = store.submit('owner', str(uuid4()), private, 'another question', 2)
		assert 'private prompt' not in store.question('owner', q, 'another question', 'en').prompt()
	finally:
		store.close()
