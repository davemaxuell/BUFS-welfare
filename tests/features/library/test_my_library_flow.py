"""The library card over the real private channel, with a fake browser. The student is made up, and no model may be called."""

import asyncio
import json
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from pydantic_ai.models import override_allow_model_requests

from app import config, main
from app.core.database import connect
from app.features.chat.conversations import Conversations
from app.features.library import demo
from app.features.library.bridge import DemoLibrary, LiveLibrary
from app.features.library.container.site import ADDRESSES, Site
from app.research import run as research_run
from app.research.question import Question
from tests.support import eclass
from tests.support.private import request_private
from tests.support.research import SHUTTLE, fake_browser, reply

SHELF = {'taken', 'loans', 'holds', 'blocks'}


class Browser:
	"""Follows the LibraryBrowser protocol over the made-up student."""

	live = False

	def __init__(self, **how):
		self.failure = ''
		self.site = Site(demo.get)
		self.log = []
		self.signed_in = [True]
		# Readings that the library does not answer, and how the sign-in ends.
		self.unreadable, self.ends, self.refuses = 0, '', False
		self.closed, self.reading, self.release = threading.Event(), threading.Event(), None
		vars(self).update(how)

	async def open(self):
		self.log.append('open')
		if self.refuses:
			raise RuntimeError('https://library.bufs.ac.kr/login?ticket=secret')

	async def verify(self, *, refresh=False):
		self.log.append('verify')
		if self.ends and not self.failure:
			self.failure = self.ends
			raise RuntimeError('ended')
		return self.signed_in.pop(0) if self.signed_in else False

	async def shelf(self):
		self.log.append('shelf')
		self.reading.set()
		if self.release:
			while not self.release.is_set():  # noqa: ASYNC110
				await asyncio.sleep(0.01)
		if self.unreadable:
			self.unreadable -= 1
			return None
		return await self.site.shelf()

	async def rooms(self, day):
		self.log.append(('rooms', day))
		if self.unreadable:
			self.unreadable -= 1
			return None
		return await self.site.rooms(day)

	async def close(self):
		self.closed.set()


class Silent:
	"""Any call to a model is a failure."""

	def __getattr__(self, name):
		raise AssertionError(f'The library card asked a model: {name}')


class Visit:
	def __init__(self, client, language='ko', first=None, **how):
		self.client, self.browsers = client, []
		client.app.state.private_interpreter = Silent()

		def factory():
			self.browsers.append(Browser(**how))
			return self.browsers[-1]

		client.app.state.library_factory = factory
		started = request_private(client, 'start_library', language=language, **({'first': first} if first else {})).json()
		self.proof, self.step = started['proof'], started['step']

	@property
	def browser(self):
		return self.browsers[-1]

	def command(self, action, **extra):
		return {'step': self.step, 'message_id': str(uuid4()), 'action': action, **extra}

	def post(self, command, proof=None):
		return request_private(self.client, 'library', self.proof if proof is None else proof, **command)

	def act(self, action):
		response = self.post(self.command(action))
		assert response.status_code == 200, response.text
		result = response.json()['result']
		self.step = result['step']
		return result

	def signed_in(self):
		self.act('connect')
		return self.act('resume')


def test_nothing_is_read_before_the_sign_in_and_the_loans_follow_it(client):
	visit = Visit(client, signed_in=[False, True])
	assert not visit.browsers
	waiting = visit.act('connect')
	assert (waiting['stage'], waiting['connected'], waiting['live']) == ('waiting', False, False) and 'shelf' not in waiting
	assert visit.post(visit.command('refresh')).status_code == 409
	ready = visit.act('resume')
	assert visit.browser.log == ['open', 'verify', 'verify', 'shelf']
	assert (ready['stage'], ready['connected']) == ('ready', True) and ready['shelf'].keys() == SHELF
	assert [row['days'] for row in ready['shelf']['loans']['rows']] == [-3, 2, 9]
	assert ready['shelf']['loans']['rows'][0].keys() == {'title', 'due', 'days', 'charged', 'extend', 'extended', 'waiting'}
	assert ready['shelf']['holds']['rows'][0].keys() == {'title', 'state', 'until', 'order'}
	assert ready['shelf']['blocks']['rows'][0].keys() == {'reason', 'first', 'last'}


def test_a_repeated_request_does_nothing_twice(client):
	visit = Visit(client)
	visit.act('connect')
	command = visit.command('resume')
	first, second = visit.post(command), visit.post(command)
	assert first.json()['result'] == second.json()['result'] and visit.browser.log.count('shelf') == 1


def test_an_old_step_and_a_wrong_proof_are_refused(client):
	visit = Visit(client)
	old = visit.step
	visit.signed_in()
	assert visit.post({**visit.command('refresh'), 'step': old}).status_code == 409
	assert visit.post(visit.command('refresh'), proof='somebody-else').status_code == 401
	assert visit.browser.log.count('shelf') == 1
	assert visit.act('refresh')['shelf']


@pytest.mark.parametrize('wrong', [{'action': 'ask', 'text': 'x'}, {'action': 'extend'}, {'action': 'refresh', 'loan': 1}])
def test_the_card_has_no_command_that_asks_or_changes(client, wrong):
	visit = Visit(client)
	visit.signed_in()
	assert visit.post({**visit.command('refresh'), **wrong}).status_code == 400


def test_a_library_that_does_not_answer_keeps_the_sign_in(client):
	visit = Visit(client)
	visit.signed_in()
	visit.browser.unreadable = 1
	result = visit.act('refresh')
	assert (result['stage'], result['issue'], result['connected']) == ('ready', 'unread', True) and 'shelf' not in result
	assert visit.act('refresh')['shelf'] and not visit.browser.closed.is_set()


def test_a_sign_in_that_ended_ends_the_visit_and_says_why(client):
	visit = Visit(client)
	visit.signed_in()
	visit.browser.unreadable, visit.browser.failure = 1, 'signed_out'
	response = visit.post(visit.command('refresh'))
	assert (response.status_code, response.json()) == (401, {'error': 'signed_out'})
	assert visit.browser.closed.wait(5)
	assert request_private(client, 'status', visit.proof).status_code == 401


@pytest.mark.parametrize('how, issue', [({'ends': 'unfinished'}, 'unfinished'), ({'ends': 'unconfirmed'}, 'unconfirmed')])
def test_a_sign_in_that_the_library_stops_says_why_and_can_start_again(client, how, issue):
	visit = Visit(client, **how)
	result = visit.signed_in()
	assert (result['stage'], result['issue'], result['connected']) == ('consent', issue, False)
	assert visit.browser.closed.is_set() and 'shelf' not in visit.browser.log
	assert visit.act('connect')['stage'] == 'waiting'


def test_a_browser_that_does_not_open_says_so_without_an_address(client):
	visit = Visit(client, refuses=True)
	response = visit.post(visit.command('connect'))
	assert response.json()['result']['issue'] == 'browser' and 'secret' not in response.text


def test_a_sign_in_that_is_never_confirmed_ends(client, monkeypatch):
	monkeypatch.setattr('app.features.library.flow.SIGN_IN_SECONDS', 0.3)
	visit = Visit(client, signed_in=[])
	result = visit.signed_in()
	assert (result['stage'], result['issue']) == ('consent', 'login') and visit.browser.closed.is_set()


def test_disconnect_while_the_loans_are_read_gives_no_answer(client):
	release = threading.Event()
	visit = Visit(client, release=release)
	visit.act('connect')
	with ThreadPoolExecutor(1) as other:
		reading = other.submit(visit.post, visit.command('resume'))
		try:
			assert visit.browser.reading.wait(5)
			assert request_private(client, 'progress', visit.proof).json() == {'progress': 'reading'}
			assert request_private(client, 'disconnect', visit.proof).status_code == 200
			assert reading.result(10).status_code == 401
		finally:
			release.set()
	assert visit.browser.closed.wait(5)


def test_each_card_takes_only_its_own_commands(client):
	visit = Visit(client)
	foreign = {'step': visit.step, 'message_id': str(uuid4()), 'action': 'connect'}
	assert request_private(client, 'records', visit.proof, **foreign).status_code == 409
	assert request_private(client, 'eclass', visit.proof, **foreign).status_code == 409
	assert request_private(client, 'eclass_notes', visit.proof).status_code == 409
	assert not visit.browsers
	other = eclass.Visit(client)
	assert request_private(client, 'library', other.proof, **{**foreign, 'step': other.step}).status_code == 409
	assert not other.browsers and not visit.browsers


def test_nothing_is_written_to_the_saved_chats(client):
	visit = Visit(client)
	visit.signed_in()
	assert client.get('/api/conversations').json() == []
	database = client.app.state.database
	for stored in database.parent.glob(f'{database.name}*'):
		assert '등대지기'.encode() not in stored.read_bytes()


def test_the_demo_goes_from_the_first_step_to_the_loans(client, tmp_path):
	assert client.app.state.library_factory is LiveLibrary
	assert main.build_app(database=tmp_path / 'demo.db', portal_demo=True).state.library_factory is DemoLibrary
	client.app.state.library_factory, client.app.state.private_interpreter = DemoLibrary, Silent()
	started = request_private(client, 'start_library', language='en').json()
	step = started['step']
	for action in ('connect', 'resume', 'refresh'):
		command = {'step': step, 'message_id': str(uuid4()), 'action': action}
		result = request_private(client, 'library', started['proof'], **command).json()['result']
		step = result['step']
	assert len(result['shelf']['loans']['rows']) == 3 and not result['live']


@pytest.mark.asyncio
@pytest.mark.parametrize('language, said', [('ko', '도서관 대출 현황을 확인해야'), ('en', 'I need to check your library')])
async def test_a_goal_about_ones_own_loans_opens_the_library_card(monkeypatch, language, said):
	goal = SHUTTLE.model_copy(update={'records': 'only', 'records_on': 'library'})

	async def respond(messages, info):
		return reply(goal.model_dump_json())

	fake_browser(monkeypatch, respond, allow_chrome=False)
	with override_allow_model_requests(False):
		result = await research_run.drive(Question('When is my book due?', language), 3, lambda _: None, scope_check=False)
	assert (result['offer'], result['portal_only']) == ('library', True) and said in result['answer']


def test_a_question_about_ones_loans_does_not_reach_later_public_research(tmp_path):
	store = Conversations(connect(tmp_path / 'messages.db'))
	try:
		first = store.submit('owner', str(uuid4()), None, 'PRIVATE-LOANS', 2)
		store.finish(first.run_id, {'type': 'done', 'offer': 'library', 'decision': 'answer', 'answer': 'Open the card.'})
		second = store.submit('owner', str(uuid4()), first.message_id, 'Next question', 3)
		assert 'PRIVATE-LOANS' not in store.question('owner', second, 'Next question', 'en').prompt()
	finally:
		store.close()


def today():
	return datetime.now(demo.KST).date()


def test_each_tab_is_read_when_it_is_opened_and_checking_again_reads_the_last_one(client):
	visit = Visit(client)
	visit.signed_in()
	tomorrow = today() + timedelta(days=1)
	ready = visit.act('rooms')
	assert ready.keys() >= {'rooms'} and 'shelf' not in ready and ready['rooms']['day'] == today().isoformat()
	assert visit.act('rooms') and visit.act('refresh')['rooms']
	command = {**visit.command('rooms'), 'day': tomorrow.isoformat()}
	result = visit.post(command).json()['result']
	visit.step = result['step']
	assert result['rooms']['day'] == tomorrow.isoformat()
	assert visit.act('refresh')['rooms']['day'] == tomorrow.isoformat()
	assert visit.act('loans')['shelf'] and visit.act('refresh')['shelf']
	assert visit.browser.log[2:] == [
		'shelf',
		*[('rooms', today())] * 3,
		*[('rooms', tomorrow)] * 2,
		'shelf',
		'shelf',
	]


def test_the_study_room_offer_reads_the_rooms_first(client):
	visit = Visit(client, first='rooms')
	ready = visit.signed_in()
	assert ready['rooms']['rows'] and 'shelf' not in ready
	assert visit.browser.log == ['open', 'verify', ('rooms', today())]
	visit.browser.unreadable = 1
	result = visit.act('refresh')
	assert (result['stage'], result['issue']) == ('ready', 'unread') and 'rooms' not in result


@pytest.mark.parametrize(
	'day',
	[
		None,
		'2000-01-01',
		'2999-12-31',
		'2026-02-30',
		'2026-12-25&roomTypeId=3',
		'2026-12-25/../../room-charges/7',
		'2026-12-25#',
		'2026-12-25\n',
		'20261225',
		'../',
		'',
		7,
		['2026-12-25'],
	],
)
def test_whatever_day_a_browser_sends_every_request_is_a_get_from_the_fixed_table(client, day):
	"""A request is a path handed to Get, which the window can only send as a GET (test_my_library_window.py)."""
	asked = []

	async def get(path):
		asked.append(path)
		return await demo.get(path)

	visit = Visit(client, site=Site(get))
	visit.signed_in()
	for action in ('rooms', 'refresh', 'loans', 'refresh'):
		command = visit.command(action) | ({'day': day} if action == 'rooms' else {})
		response = visit.post(command)
		assert response.status_code in (200, 400), response.text
		if response.status_code == 200:
			visit.step = response.json()['result']['step']
	offered = [(today() + timedelta(days=n)).isoformat() for n in range(8)]
	allowed = {ADDRESSES[name] for name in ADDRESSES if name != 'rooms'} | {ADDRESSES['rooms'].format(day=d) for d in offered}
	assert asked and set(asked) <= allowed


@pytest.mark.parametrize('wrong', [{'action': 'loans', 'day': '2026-12-25'}, {'action': 'rooms', 'room': 6}, {'action': 'book'}])
def test_the_rooms_have_no_command_that_books(client, wrong):
	visit = Visit(client)
	visit.signed_in()
	assert visit.post({**visit.command('refresh'), **wrong}).status_code == 400


def test_the_library_cards_code_holds_no_address_that_books_changes_or_cancels():
	"""Every library address in it is in the fixed table, but for the sign-in that the guard lets through."""
	found = set()
	card = config.FRONTEND / 'features/library/my-library.js'
	for path in [
		*(config.ROOT / 'app/features/library').rglob('*.py'),
		card,
		config.FRONTEND / 'components/sign_in/private-card.js',
	]:
		found.update(re.findall(r'/pyxis-api/[^\s\'"`{}]*(?:\{day\})?', path.read_text(encoding='utf-8')))
	assert found - {'/pyxis-api/api/login'} == set(ADDRESSES.values())
	page_links = re.findall(r'https://library\.bufs\.ac\.kr[^\s\'"`]*', card.read_text(encoding='utf-8'))
	assert {link.removeprefix('https://library.bufs.ac.kr') for link in page_links} == {
		'/mylibrary/charge/charges',
		'/mylibrary/charge/holds',
		'/mylibrary/room/reservations',
		'/library-services/room/reservation/rooms',
		'/login',
	}


@pytest.mark.asyncio
async def test_a_checked_reading_of_the_rooms_arrives_from_the_container(monkeypatch):
	rooms = await Site(demo.get).rooms(today())
	library = await opened(monkeypatch, rooms={'state': 'rooms', 'rooms': rooms.model_dump(mode='json')})
	assert (await library.rooms(today())).rows == rooms.rows
	assert library.process.command.items() >= {'op': 'rooms', 'day': today().isoformat()}.items()
	leaked = rooms.model_dump(mode='json')
	leaked['mine']['rows'][0]['companionNames'] = '가상친구'
	library = await opened(monkeypatch, rooms={'state': 'rooms', 'rooms': leaked})
	assert await library.rooms(today()) is None and library.failure


@pytest.mark.asyncio
@pytest.mark.parametrize('language, said', [('ko', '도서관에 로그인해야'), ('en', 'only after a library sign-in')])
async def test_a_goal_about_free_study_rooms_opens_the_card_on_the_rooms(monkeypatch, language, said):
	goal = SHUTTLE.model_copy(update={'records': 'only', 'records_on': 'study_rooms'})

	async def respond(messages, info):
		return reply(goal.model_dump_json())

	fake_browser(monkeypatch, respond, allow_chrome=False)
	with override_allow_model_requests(False):
		result = await research_run.drive(
			Question('Is a study room free tomorrow?', language), 3, lambda _: None, scope_check=False
		)
	assert (result['offer'], result['portal_only']) == ('study_rooms', True) and said in result['answer']


class Container:
	"""Stands in for the container's process and answers like app/features/library/container/worker.py, over the made-up student."""

	returncode = None

	def __init__(self, replies):
		self.stdin = self.stdout = self
		self.replies = replies

	def write(self, line):
		self.command = json.loads(line)

	async def drain(self):
		pass

	async def readline(self):
		return json.dumps(self.replies[self.command['op']]).encode() + b'\n'

	def close(self):
		self.returncode = 0

	async def wait(self):
		return self.returncode


async def opened(monkeypatch, **replies):
	shelf = (await Site(demo.get).shelf()).model_dump(mode='json')
	known = {
		'open': {'state': 'waiting'},
		'verify': {'state': 'verified'},
		'shelf': {'state': 'shelf', 'shelf': shelf},
		**replies,
	}

	async def spawn(_):
		return Container(known)

	monkeypatch.setattr(LiveLibrary, '_spawn', spawn)
	library = LiveLibrary()
	await library.open()
	return library


@pytest.mark.asyncio
async def test_the_container_answers_through_the_channel_shared_with_the_portal(monkeypatch):
	library = await opened(monkeypatch)
	assert await library.verify()
	assert (await library.shelf()).loans == (await Site(demo.get).shelf()).loans
	assert not library.failure


@pytest.mark.asyncio
@pytest.mark.parametrize('state', ['unfinished', 'unconfirmed', 'browser_error'])
async def test_a_reason_from_the_container_arrives(monkeypatch, state):
	library = await opened(monkeypatch, verify={'state': state})
	with pytest.raises(RuntimeError):
		await library.verify()
	assert library.failure == state


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'answer, failure',
	[
		({'state': 'unread'}, ''),
		({'state': 'signed_out'}, 'signed_out'),
		({'state': 'shelf', 'shelf': {'name': 'x'}}, 'unconfirmed'),
	],
)
async def test_what_is_not_a_checked_shelf_is_no_shelf(monkeypatch, answer, failure):
	library = await opened(monkeypatch, shelf=answer)
	assert await library.shelf() is None
	assert library.failure == failure
