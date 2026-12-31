"""Reading through our extension in the student's own Chrome. The test plays the page and the extension, so nothing goes out."""

import asyncio
import base64
import contextlib
import json
import threading
import time
from uuid import uuid4

import pytest
from starlette.websockets import WebSocketDisconnect

from app.core.browser import own_chrome
from app.core.browser.own_chrome import OwnChrome
from app.core.web_policy import COOKIE
from app.features.eclass import bridge
from app.features.eclass import demo as classes
from app.features.eclass.bridge import OwnChromeEclass
from app.features.eclass.container.site import ADDRESSES
from app.features.library import demo as books
from app.features.library.bridge import DemoLibrary, OwnChromeLibrary
from app.features.student_portal.bridge import OwnChromePortal
from app.main import build_app
from tests.support.eclass import Model
from tests.support.private import BASE, request_private

LINE, PICTURE = 'ws://127.0.0.1/api/portal/own-chrome', 'ws://127.0.0.1/api/portal/display'
SITES = {'eclass': classes.get, 'library': books.get}
# What each site says to a visitor who is not signed in.
STRANGER = {'eclass': (401, {'errors': []}), 'library': (200, {'success': False, 'code': 'error.authentication.needLogin'})}


@pytest.fixture
def own(client):
	client.app.state.eclass_factory, client.app.state.library_factory = OwnChromeEclass, OwnChromeLibrary
	client.app.state.private_interpreter = Model()
	client.pages = []
	yield client
	# The test client waits for every open line before it stops, so each visit ends first.
	for page in client.pages:
		request_private(client, 'disconnect', page.proof)
		if page.line:
			page.line.join(5)


class Page:
	"""The student's page with the extension behind it. The student signs in as soon as the window opens."""

	def __init__(self, client, card, *, signed_in=False, breaks_after=None):
		self.client, self.card, self.signed_in, self.breaks_after = client, card, signed_in, breaks_after
		self.asked, self.line, self.student = [], None, {}
		client.pages.append(self)
		start = request_private(client, f'start_{card}', language='ko').json()
		self.proof, self.step = start['proof'], start['step']

	def post(self, action):
		return request_private(self.client, self.card, self.proof, step=self.step, message_id=str(uuid4()), action=action)

	def act(self, action):
		result = self.post(action).json()['result']
		self.step = result['step']
		return result

	def answer(self, op, path):
		if op == 'open':
			self.signed_in = True
		if op != 'read':
			return {'status': 200}
		status, held, *_ = asyncio.run(SITES[self.card](path)) if self.signed_in else STRANGER[self.card]
		if path == ADDRESSES['me'] and self.signed_in:
			held = held | self.student
		return {'status': status, 'body': base64.b64encode(json.dumps(held).encode()).decode()}

	def carry(self):
		with contextlib.suppress(WebSocketDisconnect), self.client.websocket_connect(LINE, headers={'Origin': BASE}) as line:
			line.send_json({'proof': self.proof})
			while self.breaks_after is None or len(self.asked) < self.breaks_after:
				asked = line.receive_json()
				self.asked.append((asked['op'], asked['path']))
				if len(self.asked) != self.breaks_after:
					line.send_json({'id': asked['id'], **self.answer(asked['op'], asked['path'])})
				else:
					line.send_json({'id': asked['id'], 'body': 'AAAA'})
		if self.breaks_after:
			self.breaks_after = None
			self.carry()

	def sign_in(self):
		waiting = self.act('connect')
		assert (waiting['stage'], waiting['live'], waiting['connected']) == ('waiting', True, False) and not self.asked
		self.line = threading.Thread(target=self.carry, daemon=True)
		self.line.start()
		return self.act('resume')


@pytest.mark.parametrize('card, shown', [('eclass', 'board'), ('library', 'shelf')])
def test_the_window_opens_for_a_student_who_is_not_signed_in_and_closes_before_anything_is_read(own, card, shown):
	page = Page(own, card)
	ready = page.sign_in()
	assert (ready['stage'], ready['connected']) == ('ready', True) and ready[shown]
	ops = [op for op, _ in page.asked]
	assert ops[:4] == ['read', 'open', 'read', 'close'] and set(ops[4:]) == {'read'}


@pytest.mark.parametrize('card', SITES)
def test_a_chrome_that_is_signed_in_already_needs_no_window(own, card):
	page = Page(own, card, signed_in=True)
	assert page.sign_in()['stage'] == 'ready' and 'open' not in [op for op, _ in page.asked]


def test_a_line_that_breaks_in_the_middle_of_a_reading_loses_nothing(own):
	whole = Page(own, 'library', signed_in=True).sign_in()['shelf']
	page = Page(own, 'library', signed_in=True, breaks_after=4)
	found = page.sign_in()['shelf']
	assert page.breaks_after is None and {**found, 'taken': ''} == {**whole, 'taken': ''}


def test_what_another_student_has_is_dropped_when_they_sign_in_in_the_same_chrome(own):
	page = Page(own, 'eclass', signed_in=True)
	page.sign_in()
	page.student = {'id': 20889999, 'name': '최누구'}
	told = page.post('refresh')
	assert (told.status_code, told.json()) == (401, {'error': 'signed_out'})


@pytest.mark.parametrize('card', SITES)
def test_a_student_who_has_signed_out_is_told_so(own, card):
	page = Page(own, card, signed_in=True)
	page.sign_in()
	page.signed_in = False
	told = page.post('refresh')
	assert (told.status_code, told.json()) == (401, {'error': 'signed_out'})


def test_the_line_ends_with_the_visit(own):
	page = Page(own, 'library', signed_in=True)
	page.sign_in()
	assert page.line.is_alive()
	request_private(own, 'disconnect', page.proof)
	page.line.join(5)
	assert not page.line.is_alive()


def test_only_the_tab_that_owns_the_visit_gets_the_line(own):
	page = Page(own, 'library')
	page.act('connect')

	def refused(first, origin=BASE):
		with pytest.raises(WebSocketDisconnect) as ended, own.websocket_connect(LINE, headers={'Origin': origin}) as line:
			line.send_json(first)
			line.receive_json()
		return ended.value.code == 1008

	assert refused({'proof': page.proof}, 'https://evil.example')
	mine = own.cookies[COOKIE]
	own.cookies.set(COOKIE, 'x' * len(mine), domain='127.0.0.1')
	assert refused({'proof': page.proof}), 'the right proof in another browser'
	own.cookies.set(COOKIE, mine, domain='127.0.0.1')
	assert refused({'proof': 'another-tab'}) and refused({'proof': page.proof, 'step': page.step}) and refused([])
	assert refused({'proof': page.proof, 'seen': '1'})
	own.app.state.library_factory = DemoLibrary
	other = Page(own, 'library')
	other.act('connect')
	assert refused({'proof': other.proof})


def test_a_visit_without_a_container_has_no_picture_to_show(own):
	page = Page(own, 'library')
	step = page.act('connect')['step']
	with pytest.raises(WebSocketDisconnect), own.websocket_connect(PICTURE, headers={'Origin': BASE}) as line:
		line.send_json({'proof': page.proof, 'step': step})
		line.receive_bytes()


class Wire:
	"""One line of the page, without a browser or a server."""

	def __init__(self):
		self.sent, self.pieces = asyncio.Queue(), asyncio.Queue()

	async def send_json(self, message):
		self.sent.put_nowait(message)

	async def receive_text(self):
		return json.dumps(await self.pieces.get())

	async def close(self, code):
		pass


@pytest.mark.asyncio
async def test_the_server_goes_on_while_a_reply_is_taken_apart(monkeypatch):
	goes_on, seen = threading.Event(), []
	monkeypatch.setattr(bridge, 'unguarded', lambda body: seen.append(goes_on.wait(5)))
	wire, visit = Wire(), OwnChromeEclass()
	line = asyncio.create_task(visit.serve(wire))
	signing_in = asyncio.create_task(visit.verify())
	wire.pieces.put_nowait({'id': (await wire.sent.get())['id'], 'status': 200})
	await asyncio.sleep(0.1)
	goes_on.set()
	assert (await wire.sent.get())['op'] == 'open' and seen == [True]
	for task in (signing_in, line):
		task.cancel()


@pytest.mark.asyncio
async def test_a_reading_ends_with_the_visit():
	wire, visit = Wire(), OwnChromeLibrary()
	line = asyncio.create_task(visit.serve(wire))
	reading = asyncio.create_task(visit.shelf())
	await wire.sent.get()
	await visit.close()
	assert await asyncio.wait_for(reading, 5) is None and not visit.asked
	line.cancel()


@pytest.mark.asyncio
async def test_a_file_arrives_in_pieces_and_one_that_is_too_large_is_no_reply(monkeypatch):
	monkeypatch.setattr(own_chrome, 'REPLY_CHARS', 3000)
	wire, visit = Wire(), OwnChrome()
	line = asyncio.create_task(visit.serve(wire))
	for data, fits in ((bytes(range(256)) * 8, True), (bytes(4000), False)):
		reading = asyncio.create_task(visit.ask('read', '/files/1/download'))
		text, number = base64.b64encode(data).decode(), (await wire.sent.get())['id']
		for at in range(0, len(text), 1000):
			wire.pieces.put_nowait({'id': number, 'body': text[at : at + 1000]})
		wire.pieces.put_nowait({'id': number, 'status': 200, 'link': '<x>'})
		if fits:
			assert await reading == (200, data, '<x>')
		else:
			with pytest.raises(OSError, match='too large'):
				await reading
	assert not line.done()
	line.cancel()


@pytest.mark.asyncio
async def test_a_page_of_text_may_not_be_as_large_as_a_file():
	wire, visit = Wire(), OwnChrome()
	line = asyncio.create_task(visit.serve(wire))
	large = bytes(own_chrome.TEXT_BYTES + 1)
	for most, fits in (((), False), ((own_chrome.REPLY_CHARS,), True)):
		reading = asyncio.create_task(visit.read('/files/1/download', *most))
		wire.pieces.put_nowait({'id': (await wire.sent.get())['id'], 'status': 200, 'body': base64.b64encode(large).decode()})
		if fits:
			assert (await reading).body == large
		else:
			with pytest.raises(OSError, match='too large'):
				await reading
	line.cancel()


def test_a_student_who_fills_in_a_page_by_hand_keeps_the_session(own, monkeypatch):
	monkeypatch.setattr(own_chrome, 'KEEP_SECONDS', 0.05)
	page = Page(own, 'library', signed_in=True)
	page.sign_in()
	(session,) = own.app.state.private_sessions.active.values()
	early = session.deadline = session.deadline - 600
	time.sleep(0.3)
	assert session.deadline == early
	session.records.stage = 'submit'
	time.sleep(0.3)
	assert session.deadline > early + 500


def test_the_option_is_for_every_site_with_a_sign_in_and_tells_the_page(tmp_path):
	from starlette.testclient import TestClient

	app = build_app(database=tmp_path / 'own.sqlite3', own_chrome=True, sample_records=True)
	app.state.keepers = ()
	assert (app.state.eclass_factory, app.state.library_factory) == (OwnChromeEclass, OwnChromeLibrary)
	assert app.state.portal_factory is OwnChromePortal
	with TestClient(app, base_url=BASE) as browser:
		assert '<html data-own-chrome ' in browser.get('/').text
	assert 'data-own-chrome' not in TestClient(build_app(database=tmp_path / 'usual.sqlite3'), base_url=BASE).get('/').text
