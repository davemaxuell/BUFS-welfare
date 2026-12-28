"""The e-Class card over the real private channel, with a fake browser and a scripted model. The student is made up."""

import asyncio
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest

import test_eclass_papers
import test_private_api
import test_private_records
from eclass.board import KST
from eclass.bridge import DemoEclass, LiveEclass
from eclass.flow import Eclass
from eclass.worker import READS
from syllabus_site import Syllabus, Week
from test_eclass_papers import MATE, PLAN_LINK, SNAPSHOT
from test_private_api import request_private

client = test_private_api.client


class Browser(test_eclass_papers.Bridge):
	"""Follows the EclassBrowser protocol over the made-up student of the reading tests."""

	live = False

	def __init__(self, **how):
		self.failure = ''
		self.signed_in = True
		self.readings = 0
		# Replies of e-Class that are lost, and reads after which the sign-in is over.
		self.unreadable = 0
		self.ends_on = ()
		self.closed = threading.Event()
		super().__init__(**how)

	async def open(self):
		self.log.append('open')

	async def verify(self, *, refresh=False):
		confirmed = self.signed_in.pop(0) if isinstance(self.signed_in, list) else self.signed_in
		self.log.append(('verify', confirmed))
		return confirmed

	async def overview(self):
		self.log.append('overview')
		if 'overview' in self.ends_on:
			self.failure = 'signed_out'
			return None
		if self.unreadable:
			self.unreadable -= 1
			return None
		self.readings += 1
		if self.readings == 1:
			return SNAPSHOT
		# A later reading is told apart by the names of its classes.
		courses = tuple(course.model_copy(update={'name': f'{course.name} (새로 읽음)'}) for course in SNAPSHOT.courses)
		return SNAPSHOT.model_copy(update={'courses': courses})

	async def details(self, course):
		if 'details' in self.ends_on:
			self.failure = 'signed_out'
			return None
		return await super().details(course)

	async def close(self):
		self.closed.set()


class Model:
	"""Every notice is one to know about. A question looks where it is told and finds nothing, unless scripted."""

	def __init__(self):
		self.shown = []
		self.places = [{'number': 0, 'room': 'todo'}]
		self.holding = ''
		# What it answers, and a word of the lines that say so.
		self.answer = None
		# The notices cannot be judged.
		self.deaf = False
		self.held, self.cancelled = threading.Event(), threading.Event()
		self.release = threading.Event()

	async def structured(self, messages, schema, **options):
		data = json.loads(messages[-1]['content'])
		self.shown.append((schema.__name__, data))
		if schema.__name__ == self.holding:
			self.held.set()
			try:
				# The test thread sets it, so it cannot be an asyncio.Event.
				while not self.release.is_set():  # noqa: ASYNC110
					await asyncio.sleep(0.01)
			except asyncio.CancelledError:
				self.cancelled.set()
				raise
		if schema.__name__ == 'Faults':
			return schema(gists=[], dates=[])
		if schema.__name__ == 'Notes':
			if self.deaf:
				return None
			return schema(
				notices=[
					{'notice': int(key), 'matters': 'Know', 'gist': '확인해 주세요.', 'dates': []} for key in data['notices']
				]
			)
		if schema.__name__ == 'Plan':
			return schema(request='Look', places=self.places)
		if schema.__name__ == 'Check':
			return schema(result='Supported', fault='')
		if self.answer:
			reply, word = self.answer
			evidence = [int(key) for key, line in data['lines'].items() if word in line]
			return schema(result='Answer', evidence=evidence, reply=reply, places=[], open=[])
		return schema(result='Missing', evidence=[], reply='', places=[], open=[])

	def asked(self, schema):
		return sum(name == schema for name, _ in self.shown)


class Visit:
	def __init__(self, client, **how):
		self.client, self.browsers = client, []
		self.model = client.app.state.private_interpreter = Model()

		def factory():
			self.browsers.append(Browser(**how))
			return self.browsers[-1]

		client.app.state.eclass_factory = factory
		self.start()

	def start(self):
		start = request_private(self.client, 'start_eclass', language='ko').json()
		self.proof, self.step = start['proof'], start['step']

	@property
	def browser(self):
		return self.browsers[-1]

	def command(self, action, **extra):
		return {'step': self.step, 'message_id': str(uuid4()), 'action': action, **extra}

	def post(self, command):
		return request_private(self.client, 'eclass', self.proof, **command)

	def act(self, action, **extra):
		response = self.post(self.command(action, **extra))
		assert response.status_code == 200, response.text
		result = response.json()['result']
		self.step = result['step']
		return result

	def signed_in(self):
		self.act('connect')
		return self.act('resume')

	def notes(self):
		return request_private(self.client, 'eclass_notes', self.proof)

	def status(self):
		return request_private(self.client, 'status', self.proof)


def test_nothing_is_read_before_the_sign_in_is_confirmed_and_the_board_follows_it(client):
	visit = Visit(client, signed_in=[False, True])
	assert not visit.browsers
	waiting = visit.act('connect')
	assert waiting['stage'] == 'waiting' and not waiting['connected'] and 'board' not in waiting
	assert visit.post(visit.command('ask', text='뭐 해야 해?')).status_code == 409
	assert visit.post(visit.command('refresh')).status_code == 409
	assert visit.notes().status_code == 409
	assert visit.browser.log == ['open'] and not visit.model.shown

	ready = visit.act('resume')
	assert visit.browser.log[:4] == ['open', ('verify', False), ('verify', True), 'overview']
	assert ready['stage'] == 'ready' and ready['connected']
	assert ready['board']['classes'] == len(SNAPSHOT.courses) and ready['board']['notices']
	found = visit.notes().json()
	assert set(found['notes']) == {str(notice['id']) for notice in ready['board']['notices']}


def test_a_sign_in_that_is_never_confirmed_reads_nothing(client, monkeypatch):
	monkeypatch.setattr('eclass.flow.SIGN_IN_SECONDS', 0.3)
	visit = Visit(client, signed_in=False)
	visit.act('connect')
	result = visit.act('resume')
	assert (result['stage'], result['issue'], result['connected']) == ('consent', 'login', False)
	assert visit.browser.closed.is_set() and 'overview' not in visit.browser.log and not visit.model.shown


def test_the_summaries_arrive_while_a_question_is_still_running(client):
	visit = Visit(client)
	visit.signed_in()
	visit.model.holding = 'Plan'
	with ThreadPoolExecutor(1) as other:
		question = other.submit(visit.post, visit.command('ask', text='뭐 해야 해?'))
		try:
			assert visit.model.held.wait(5)
			found = visit.notes()
			assert found.status_code == 200 and found.json()['notes']
			assert not question.done()
		finally:
			visit.model.release.set()
		assert question.result(10).json()['result']['reply']['kind'] == 'missing'


def test_disconnect_drops_the_visit_stops_its_work_and_closes_the_browser(client):
	visit = Visit(client)
	visit.model.holding = 'Notes'
	visit.signed_in()
	assert visit.model.held.wait(5)
	assert request_private(client, 'disconnect', visit.proof).status_code == 200
	assert visit.browser.closed.wait(5) and visit.model.cancelled.wait(5)
	assert visit.status().status_code == 401
	assert visit.notes().status_code == 401
	assert visit.post(visit.command('ask', text='뭐 해야 해?')).status_code == 401

	visit.start()
	assert visit.post(visit.command('ask', text='뭐 해야 해?')).status_code == 409
	assert visit.notes().status_code == 409


def test_disconnect_while_a_question_runs_gives_no_answer(client):
	visit = Visit(client)
	visit.signed_in()
	visit.model.holding = 'Plan'
	with ThreadPoolExecutor(1) as other:
		question = other.submit(visit.post, visit.command('ask', text='뭐 해야 해?'))
		try:
			assert visit.model.held.wait(5)
			request_private(client, 'disconnect', visit.proof)
			assert question.result(10).status_code == 401
		finally:
			visit.model.release.set()
	assert visit.browser.closed.wait(5) and visit.model.cancelled.wait(5)
	assert not visit.model.asked('Reading')


def test_a_repeated_request_returns_the_same_result_without_doing_it_again(client):
	visit = Visit(client)

	def twice(command):
		first, second = visit.post(command), visit.post(command)
		assert first.status_code == second.status_code == 200, second.text
		assert second.json()['result'] == first.json()['result'] and second.json()['run_id'] == first.json()['run_id']
		visit.step = first.json()['result']['step']

	twice(visit.command('connect'))
	twice(visit.command('resume'))
	question = visit.command('ask', text='뭐 해야 해?')
	twice(question)
	assert len(visit.browsers) == 1
	assert visit.browser.log.count('open') == visit.browser.log.count('overview') == 1
	assert visit.model.asked('Plan') == 1
	assert visit.post({**question, 'text': '다른 질문'}).status_code == 409


def test_an_old_step_is_refused_and_the_visit_goes_on(client):
	visit = Visit(client)
	old = visit.step
	visit.signed_in()
	assert visit.post({**visit.command('refresh'), 'step': old}).status_code == 409
	assert visit.browser.log.count('overview') == 1
	assert visit.act('refresh')['board']


@pytest.mark.parametrize(
	'ends_on, action, extra',
	[('details', 'ask', {'text': '과목 메뉴 어디 있어?'}), ('overview', 'refresh', {})],
	ids=['during-a-question', 'during-a-refresh'],
)
def test_a_sign_in_that_ended_ends_the_visit_and_says_why(client, ends_on, action, extra):
	visit = Visit(client)
	visit.signed_in()
	visit.browser.ends_on = (ends_on,)
	visit.model.places = [{'number': 1, 'room': 'guide'}]
	response = visit.post(visit.command(action, **extra))
	assert (response.status_code, response.json()) == (401, {'error': 'signed_out'})
	assert visit.browser.closed.wait(5)
	assert visit.status().status_code == 401
	assert visit.notes().status_code == 401


def test_each_card_takes_only_its_own_commands(client):
	visit = Visit(client)
	# Each foreign command comes at a step where the other card would take that word and open its sign-in.
	foreign = {'step': visit.step, 'message_id': str(uuid4()), 'action': 'connect'}
	assert request_private(client, 'records', visit.proof, **foreign).status_code == 409
	assert not visit.browsers
	visit.signed_in()
	assert request_private(client, 'ask', visit.proof, message_id=str(uuid4()), action='next').status_code == 409
	assert request_private(client, 'confirm', visit.proof).status_code == 409
	assert visit.act('refresh')['board']

	portal = test_private_records.Browser(client)
	# Opening the other card ended the e-Class visit.
	assert visit.browser.closed.wait(5) and len(visit.browsers) == 1
	assert visit.status().status_code == 401
	portal.act('plan', 'consent', text=test_private_records.CREDITS)
	foreign = {'step': portal.step, 'message_id': str(uuid4()), 'action': 'connect'}
	assert request_private(client, 'eclass', portal.proof, **foreign).status_code == 409
	assert request_private(client, 'eclass_notes', portal.proof).status_code == 409
	assert not portal.window.opened


def test_eclass_that_cannot_be_read_for_a_moment_keeps_the_visit(client):
	visit = Visit(client, unreadable=1)
	result = visit.signed_in()
	assert (result['stage'], result['issue'], result['connected']) == ('ready', 'unread', True)
	assert 'board' not in result
	assert visit.post(visit.command('ask', text='뭐 해야 해?')).status_code == 409
	assert not visit.browser.closed.is_set()
	assert visit.act('refresh')['board']['classes'] == len(SNAPSHOT.courses)
	assert len(visit.browsers) == 1


def test_nothing_is_written_to_the_saved_chats(client):
	visit = Visit(client)
	visit.signed_in()
	visit.notes()
	visit.act('ask', text='PRIVATE-QUESTION-CANARY')
	visit.act('refresh')
	request_private(client, 'disconnect', visit.proof)
	assert client.get('/api/conversations').json() == []
	database = client.app.state.database
	for stored in database.parent.glob(f'{database.name}*'):
		content = stored.read_bytes()
		assert b'PRIVATE-QUESTION-CANARY' not in content and '바다와 문화'.encode() not in content


def test_each_summary_carries_what_matters_and_a_sentence(client):
	visit = Visit(client)
	ready = visit.signed_in()
	expected = {
		str(notice['id']): {'matters': 'Know', 'gist': '확인해 주세요.', 'dates': [], 'unchecked': False}
		for notice in ready['board']['notices']
	}
	assert visit.notes().json()['notes'] == expected


def test_the_messages_come_with_the_summaries_and_a_silent_inbox_costs_no_summary(client):
	visit = Visit(client)
	visit.signed_in()
	found = visit.notes().json()
	assert found['messages'] == {'gap': False, 'unread': []} and all(found['notes'].values())
	assert visit.browser.log.count(('inbox', 1)) == 1
	# The room of the messages is read already.
	visit.model.places = [{'number': 0, 'room': 'messages'}]
	visit.act('ask', text='메시지 있어?')
	assert visit.browser.log.count(('inbox', 1)) == 1

	visit = Visit(client, silent=('inbox',))
	visit.signed_in()
	found = visit.notes().json()
	assert found['messages'] == {'gap': True, 'unread': []} and all(found['notes'].values())


def test_the_course_plans_come_with_the_summaries_and_are_read_once(client, monkeypatch):
	today, asked = datetime.now(KST).date(), []
	week = Week('13주차', today, today + timedelta(days=6), ('13주차\n내용: 발표',), (('내용', '발표'),), '기말고사')

	async def read(get, url):
		asked.append(url)
		return Syllabus('https://sugang.bufs.ac.kr/', '수업계획서', week.lines, (), (week,))

	site = SimpleNamespace(find=lambda text: PLAN_LINK if PLAN_LINK in text else None, read=read, Unreadable=LookupError)
	monkeypatch.setattr('eclass.papers.syllabus_site', site)
	visit = Visit(client)
	visit.signed_in()
	found = visit.notes().json()['plans']
	assert [(one['course'], one['said'], one['event']) for one in found['weeks']] == [
		('바다와 문화', [['내용', '발표']], '기말고사')
	]
	assert found['days'] == found['unchecked'] == found['lost'] == []
	visit.act('refresh')
	assert visit.notes().json()['plans']['weeks'] and asked == [PLAN_LINK]


def test_a_course_plan_that_was_not_read_is_named(client):
	visit = Visit(client)
	visit.signed_in()
	assert visit.notes().json()['plans'] == {'weeks': [], 'lost': ['바다와 문화'], 'days': [], 'unchecked': []}


def test_when_no_notice_can_be_judged_every_summary_is_empty(client):
	visit = Visit(client)
	visit.model.deaf = True
	ready = visit.signed_in()
	assert visit.notes().json()['notes'] == dict.fromkeys(str(notice['id']) for notice in ready['board']['notices'])


def classes_shown(visit):
	return json.dumps([data['classes'] for name, data in visit.model.shown if name == 'Plan'], ensure_ascii=False)


def test_a_refresh_that_eclass_does_not_answer_keeps_the_earlier_reading(client):
	visit = Visit(client)
	visit.signed_in()
	visit.browser.unreadable = 1
	result = visit.act('refresh')
	assert (result['stage'], result['issue'], result['connected']) == ('ready', 'unread', True)
	assert visit.act('ask', text='뭐 해야 해?')['reply']['kind'] == 'missing'
	assert '바다와 문화' in classes_shown(visit)


@pytest.fixture
def later(monkeypatch):
	"""Moves the clocks that the card reads."""
	ahead = [0.0]

	class Ahead(datetime):
		@classmethod
		def now(cls, tz=None):
			return datetime.now(tz) + timedelta(seconds=ahead[0])

	clocks = SimpleNamespace(monotonic=lambda: time.monotonic() + ahead[0], time=lambda: time.time() + ahead[0])
	monkeypatch.setattr('eclass.flow.datetime', Ahead, raising=False)
	monkeypatch.setattr('eclass.flow.time', clocks, raising=False)

	def move(minutes):
		ahead[0] += minutes * 60

	return move


@pytest.mark.parametrize('minutes, reads', [(4, 1), (6, 2)], ids=['soon', 'after-five-minutes'])
def test_a_question_long_after_the_last_reading_reads_eclass_again_first(client, later, minutes, reads):
	visit = Visit(client)
	visit.signed_in()
	later(minutes)
	result = visit.act('ask', text='뭐 해야 해?')
	assert result['reply']['kind'] == 'missing'
	assert visit.browser.log.count('overview') == reads
	assert ('새로 읽음' in classes_shown(visit)) == ('board' in result) == (reads == 2)


def test_a_question_is_answered_from_the_earlier_reading_when_reading_again_fails(client, later):
	visit = Visit(client)
	visit.signed_in()
	later(6)
	visit.browser.unreadable = 1
	assert visit.act('ask', text='뭐 해야 해?')['reply']['kind'] == 'missing'
	assert visit.browser.log.count('overview') == 2
	assert '바다와 문화' in classes_shown(visit) and '새로 읽음' not in classes_shown(visit)


class Container:
	"""Stands in for the container's process and answers like eclass/worker.py, over the made-up student."""

	returncode = None

	def __init__(self, site):
		self.site = site
		self.stdin = self.stdout = self

	def write(self, line):
		self.command = json.loads(line)

	async def drain(self):
		pass

	async def readline(self):
		op = self.command['op']
		if op in READS:
			reply = {'state': op, 'found': (await READS[op](self.site, self.command)).model_dump(mode='json')}
		else:
			reply = {'state': 'waiting' if op == 'open' else 'verified'}
		return json.dumps(reply).encode() + b'\n'

	def close(self):
		self.returncode = 0

	async def wait(self):
		return self.returncode


@pytest.mark.asyncio
async def test_every_reply_of_the_container_arrives_through_the_channel_shared_with_the_portal(monkeypatch):
	"""A change to the student portal's channel once stopped e-Class from opening while every other test passed."""

	async def spawn(_):
		return Container(DemoEclass().site)

	monkeypatch.setattr(LiveEclass, '_spawn', spawn)
	browser, direct = LiveEclass(), DemoEclass()
	await browser.open()
	assert await browser.verify() and await browser.verify(refresh=True)
	snapshot = await browser.overview()
	assert snapshot.model_copy(update={'taken': None}) == (await direct.overview()).model_copy(update={'taken': None})
	course = snapshot.courses[0].id
	details = await direct.details(course)
	topic = next(post.id for post in details.posts if post.kind == 'discussion')
	reads = {
		'details': (course,),
		'inbox': (1,),
		'thread': ((await direct.inbox(1)).posts[0].id,),
		'replies': (course, topic),
		'page': (course, next(page.id for page in details.pages if page.id)),
		'file': (next(file.id for notice in snapshot.notices for file in notice.files),),
		'hide': (['한바다 학생의 글', '다른 글'],),
	}
	assert {'overview', *reads} == READS.keys()
	for read, given in reads.items():
		found = await getattr(browser, read)(*given)
		assert found and found == await getattr(direct, read)(*given), read
	assert not browser.failure
	await browser.close()


class Slow(Browser):
	"""A container that is hurt by what the real one is hurt by: a read that is stopped, or a second one beside it."""

	def __init__(self, seconds, **how):
		super().__init__(**how)
		self.seconds, self.busy, self.hurt = seconds, False, []

	async def details(self, course):
		if self.busy:
			self.hurt.append('two reads at once')
		self.busy = True
		try:
			await asyncio.sleep(self.seconds)
			return await super().details(course)
		except asyncio.CancelledError:
			self.hurt.append('a read was stopped')
			raise
		finally:
			self.busy = False

	async def overview(self):
		if self.busy:
			self.hurt.append('two reads at once')
		return await super().overview()

	async def hide(self, lines):
		if self.busy:
			self.hurt.append('two reads at once')
		return await super().hide(lines)


async def signed_in(browser, model):
	visit = Eclass('ko', lambda: browser)
	await visit.connect(5)
	assert await visit.resume() is None
	await visit.look(model)
	return visit


@pytest.mark.asyncio
async def test_a_read_that_outlives_its_question_ends_by_itself_and_serves_the_next_question(monkeypatch):
	monkeypatch.setattr('eclass.assistant.QUESTION_SECONDS', 0.3)
	browser, model = Slow(0.45), Model()
	model.places = [{'number': 1, 'room': 'scores'}]
	visit = await signed_in(browser, model)

	first = await visit.ask('성적 어때?', model)
	assert first['reply']['kind'] == 'offline' and browser.busy
	second = await visit.ask('성적 어때?', model)
	assert second['reply']['kind'] == 'missing' and not second['reply']['unread']
	assert any(
		'지금까지의 합계 87.5%' in line
		for line in [data for name, data in model.shown if name == 'Reading'][-1]['lines'].values()
	)
	assert browser.log.count(('details', 101)) == 1 and not browser.hurt and not browser.closed.is_set()
	await visit.revoke()


@pytest.mark.asyncio
async def test_a_read_that_was_left_behind_and_failed_is_asked_for_again(monkeypatch):
	monkeypatch.setattr('eclass.assistant.QUESTION_SECONDS', 0.1)
	browser, model = Slow(0.2, silent=('details',)), Model()
	model.places = [{'number': 1, 'room': 'scores'}]
	visit = await signed_in(browser, model)

	assert (await visit.ask('성적 어때?', model))['reply']['kind'] == 'offline'
	await asyncio.sleep(0.2)
	browser.silent, browser.seconds = (), 0
	assert not (await visit.ask('성적 어때?', model))['reply']['unread']
	assert browser.log.count(('details', 101)) == 2 and not browser.hurt
	await visit.revoke()


@pytest.mark.asyncio
async def test_a_classmate_in_an_earlier_reply_stays_hidden_after_a_refresh():
	browser, model = Browser(), Model()
	model.places = [{'number': 1, 'room': 'boards'}]
	model.answer = '[이름 A] 님이 물었어요.', '5장도 시험에'
	visit = await signed_in(browser, model)

	assert (await visit.ask('누가 질문했어?', model))['reply']['text'] == f'{MATE} 님이 물었어요.'
	await visit.look(model)
	model.places = [{'number': 0, 'room': 'todo'}]
	await visit.ask('그 사람은 뭐가 궁금했어?', model)
	asked = model.shown[-1][1]
	assert asked['previous'][0]['reply'] == '[이름 A] 님이 물었어요.'
	assert MATE not in json.dumps(model.shown, ensure_ascii=False)
	await visit.revoke()


@pytest.mark.asyncio
async def test_a_refresh_waits_for_a_read_that_a_question_left_behind(monkeypatch):
	monkeypatch.setattr('eclass.assistant.QUESTION_SECONDS', 0.1)
	browser, model = Slow(0.4), Model()
	model.places = [{'number': 1, 'room': 'boards'}]
	visit = await signed_in(browser, model)

	assert (await visit.ask('게시판에 뭐 있어?', model))['reply']['kind'] == 'offline'
	assert browser.busy
	assert (await visit.look(model))['board']['classes'] == 2
	assert not browser.hurt and not browser.closed.is_set() and browser.log.count('overview') == 2
	await visit.revoke()
