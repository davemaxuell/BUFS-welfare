"""A portal that is not there: its browser, its reader and its planner."""

import json
from uuid import uuid4

import pytest

from app import main
from app.features.notices import routes as notices_routes
from app.features.student_portal.container.boundary import valid_action
from app.features.student_portal.container.catalog import REPORTS
from app.features.student_portal.reasoning import Access, MenuChoice, Purpose, Reading, Selection, Verification
from app.features.student_portal.research import Effect, Step

from .private import request_private

AUDIT = 'credit_audit'

MISSING = Reading(result='Missing', evidence=[], reply='')


def observation(state, options=(), **extra):
	return {'state': state, 'options': list(options), 'cursor': uuid4().hex, **extra}


def page(*lines, key=AUDIT, **extra):
	return {'state': 'page', 'cursor': uuid4().hex, **screen(key, *lines, **extra)}


def link(key=AUDIT):
	return observation('link', [REPORTS[key].title])


def control(kind, label, usable=True, **extra):
	return {'kind': kind, 'label': label, 'usable': usable, **extra}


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


class ScriptedBrowser(Window):
	def __init__(self, *views):
		super().__init__()
		self.views = list(views)
		self.last = None
		self.opened_manually = False

	async def navigate(self, op, key, *, cursor=None, choice=None, option=None, text=None, filling=False, lookup=False):
		assert self.signed_in and not self.closed and self.views
		assert valid_action(op, key, cursor, choice, option, text, filling, lookup)
		assert cursor == (None if op in ('survey', 'look') else self.last)
		self.visits.append((key, op, choice, *(value for value in (option, text) if value is not None)))
		view = self.views.pop(0)
		self.last = view.get('cursor')
		return view

	async def assist(self, key):
		assert self.signed_in
		self.opened_manually = True
		return {'state': 'manual'}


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


class Planner(Local):
	"""Plays back moves. With none left it keeps every line and answers."""

	def __init__(self, *moves, menus=(), related=(), readings=(), checks=(), effects=()):
		super().__init__()
		self.moves = list(moves)
		self.menus = list(menus)
		self.related = list(related)
		self.readings = list(readings)
		self.checks = list(checks)
		self.effects = list(effects)

	async def structured(self, messages, schema, **kwargs):
		data = json.loads(messages[-1]['content'])
		if schema is MenuChoice:
			reply = MenuChoice(index=self.menus.pop(0))
		elif issubclass(schema, Step) and self.moves:
			move = dict(self.moves.pop(0))
			if label := move.pop('press', None):
				move['control'] = next(int(i) for i, words in data['controls'].items() if words.startswith(label))
			reply = schema(**{'seen': 'A page.', 'keep': [], **move})
		elif schema is Selection:
			reply = Selection(source=self.source, related=self.related)
		elif schema is Reading and self.readings:
			reply = self.readings.pop(0)
		elif schema is Verification and self.checks:
			reply = Verification(result=self.checks.pop(0))
		elif schema is Effect and self.effects:
			reply = Effect(effect=self.effects.pop(0))
		else:
			return await super().structured(messages, schema, **kwargs)
		self.inputs.append((schema.__name__, data))
		return reply

	def given(self, name):
		return [data for kind, data in self.inputs if kind == name]


def press(words):
	"""Use whichever control is described with these words on the page in front of the model."""
	return {'move': 'use', 'press': words}


ANSWER = {'move': 'answer', 'keep': [1]}
STOP = {'move': 'stop'}


def notes(data):
	return ' / '.join(item['note'] for item in data['so_far'] if 'note' in item)


def start(client, model, window):
	b = Browser(client)
	client.app.state.private_interpreter = model
	client.app.state.portal_factory = lambda: window
	offer = b.act('plan', 'consent', text=CREDITS)
	assert not window.opened
	signin = b.act('connect', 'waiting', pause_after_signin=True)
	assert signin.get('related') == offer.get('related')
	window.signed_in = True
	verified = b.act('resume', 'consent')
	assert verified['signed_in'] and not window.visits
	assert verified.get('related') == offer.get('related')
	return b, offer


CREDITS = 'how many credits do I need to take more to graduate'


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


@pytest.fixture
def web_records(tmp_path, monkeypatch):
	# Exercise the single web application, including its actual message and
	# history APIs. Only model responses and notice polling are replaced.
	async def driver(question, steps, emit):
		return {'type': 'done', 'success': True, 'offer': 'student_records', 'portal_only': True, 'answer': 'Report.'}

	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	app = main.build_app(database=tmp_path / 'web.db', driver=driver, private_interpreter=Local())
	app.state.keepers = ()
	return app
