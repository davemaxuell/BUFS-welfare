"""Three refusals block a student for a day: what counts, what stops, and what goes on. No model is asked and nothing is paid."""

import asyncio
import json
import re
import time
from uuid import uuid4

import pytest
from starlette.testclient import TestClient

from app import main
from app.core.database import connect
from app.core.misuse import DAY, Misuse
from app.core.spending import Spending
from app.core.web_policy import COOKIE
from app.features.notices import Matcher
from app.features.notices._match import Chosen
from tests.support import eclass, notices, portal
from tests.support.google import ACCOUNTS, MadeUpGoogle, sign_in
from tests.support.private import Decisions, block, request_private
from tests.support.research import question

BLOCKED = {'limit': 'misuse'}


class Clock:
	now = 1_000_000.0

	def __call__(self):
		return self.now


@pytest.fixture
def clock():
	return Clock()


@pytest.fixture
def misuse(tmp_path, clock):
	return Misuse(connect(tmp_path / 'misuse.db'), clock)


def refuse(misuse, owner='A', times=1):
	"""Refuse this many messages, each sent a second after the student got the answer before. Returns the numbers in the answers."""
	told = []
	for _ in range(times):
		misuse.clock.now += 1
		told.append(misuse.refused(owner, misuse.clock.now, 'code'))
		misuse.warned(owner, told[-1])
	return [answer['refusals'] for answer in told]


def test_the_third_refusal_blocks_for_exactly_a_day_and_the_count_starts_again(misuse, clock, caplog):
	assert refuse(misuse, times=3) == [1, 2, 3]
	end = clock.now + DAY
	assert misuse.until('A') == end
	assert misuse.until('B') is None
	assert [record.getMessage() for record in caplog.records] == [
		'A student can ask nothing new for a day. The last refusal: code'
	]
	clock.now += 3600
	assert misuse.refused('A', clock.now, 'code') == {'refusals': 3, 'until': end}, 'a block never gets longer'
	clock.now = end - 0.1
	assert misuse.until('A')
	clock.now = end
	assert misuse.until('A') is None and refuse(misuse) == [1]


def test_refusals_count_for_a_day_from_the_first_one(misuse, clock):
	refuse(misuse, times=2)
	clock.now += DAY - 3
	assert misuse.refused('A', clock.now, 'code')['refusals'] == 3
	refuse(misuse, 'B', times=2)
	clock.now += DAY - 1
	assert refuse(misuse, 'B') == [1]


def test_a_refusal_counts_only_if_the_student_had_got_the_warning_before_it(misuse, clock):
	def sent(at):
		return misuse.refused('A', at, 'code')

	first = sent(clock.now)
	clock.now += 60
	assert sent(clock.now) == first and first['refusals'] == 1, 'nobody has seen the first warning yet'
	misuse.warned('A', first)
	assert sent(clock.now - 1) == first, 'sent before it came'
	second = sent(clock.now)
	clock.now += 60
	misuse.warned('A', first)
	assert sent(clock.now) == second and second['refusals'] == 2, 'an old chat shows the first warning once more'
	misuse.warned('A', second)
	assert sent(clock.now)['refusals'] == 3


def test_a_restart_lifts_nothing_and_removes_what_has_ended(misuse, clock):
	refuse(misuse, times=3)
	clock.now += DAY / 2
	refuse(misuse, 'B')
	assert Misuse(misuse.db, clock).until('A')
	clock.now += DAY / 2
	again = Misuse(misuse.db, clock)
	assert again.until('A') is None
	assert [row['owner'] for row in again.db.execute('SELECT owner FROM misuse')] == ['B']


async def drive(asked, steps, emit):
	"""The text of a question is the decision about it."""
	decision, reason = asked.text.split()
	return {'type': 'done', 'success': True, 'answer': 'A made-up reply.', 'decision': decision, 'reason': reason, 'dropped': []}


class Student:
	"""A browser with one chat after the other."""

	def __init__(self, client):
		self.client = client
		client.get('/')

	def send(self, text='refuse code', **extra):
		body = question(text) | extra
		if 'retry_of' in extra:
			del body['task']
		return self.client.post('/api/messages', json=body)

	def end(self, sent):
		assert sent.status_code in (200, 201), sent.text
		return json.loads(self.client.get(f'/api/runs/{sent.json()["run_id"]}/events').text.splitlines()[-1])

	def ask(self, text='refuse code', **extra):
		return self.end(self.send(text, **extra))

	def closed(self):
		"""Until when the server lets this student ask nothing new, as a new question and the page itself say."""
		answer = self.send('answer in_scope')
		on_page = re.search(r'<html[^>]* data-blocked-until="(\d+)"', self.client.get('/').text)
		assert bool(on_page) == (answer.status_code == 429)
		if on_page:
			assert answer.json().items() >= BLOCKED.items() and 0 <= int(on_page[1]) - answer.json()['until'] <= 1
			return answer.json()['until']


@pytest.fixture
def server(tmp_path):
	google = MadeUpGoogle()

	def start(driver=drive, accounts=False, **options):
		app = main.build_app(
			database=tmp_path / 'chats.db', driver=driver, google=google.client() if accounts else None, **options
		)
		app.state.keepers = ()
		app.state.made_up_google = google
		return TestClient(app, base_url='http://127.0.0.1')

	return start


def test_the_chat_says_which_refusal_it_was_and_takes_no_question_after_the_third(server):
	with server() as client:
		student = Student(client)
		assert [student.ask().get('refusals') for _ in range(2)] == [1, 2] and not student.closed()
		last = student.send()
		told = student.end(last)
		assert told['refusals'] == 3 and student.closed() == told['until']
		assert student.end(client.post('/api/messages', json=json.loads(last.request.content))) == told, 'sent twice, asked once'
		assert client.get(last.json()['url'].replace('/t/', '/api/messages/')).json()['turns'][-1]['result'] == told
		client.cookies.clear()
		assert not Student(client).closed(), 'somebody else'


@pytest.mark.parametrize(
	'text',
	[
		'refuse account_action',
		'refuse private_person',
		'refuse about_assistant',
		'answer_part code',
		'greeting in_scope',
		'answer in_scope',
	],
)
def test_only_misuse_counts(server, text):
	with server() as client:
		student = Student(client)
		assert not any('refusals' in student.ask(text) for _ in range(4)) and not student.closed()


def test_asking_again_and_the_words_of_a_card_do_not_count(server):
	def does_not_count(answer):
		return answer['decision'] == 'refuse' and 'refusals' not in answer

	with server() as client:
		student = Student(client)
		first = student.send()
		assert student.end(first)['refusals'] == 1
		parent = first.json()['message_id']
		for _ in range(3):
			again = student.send(retry_of=parent, parent_id=parent)
			assert does_not_count(student.end(again))
			parent = again.json()['message_id']
			assert does_not_count(student.ask(from_card=True))
		assert student.ask()['refusals'] == 2
		assert student.send(from_card='yes').status_code == 400


def held():
	"""A driver that waits, what it was asked, and the event that lets it go on."""
	asked, go_on = [], asyncio.Event()

	async def waiting(question, steps, emit):
		asked.append(question.text)
		await go_on.wait()
		return await drive(question, steps, emit)

	return waiting, asked, go_on


def test_messages_sent_at_the_same_time_count_as_one_and_each_answer_has_the_warning(server):
	waiting, asked, go_on = held()
	with server(waiting) as client:
		student = Student(client)
		sent = [student.send() for _ in range(4)]
		client.portal.call(go_on.set)
		assert [student.end(one)['refusals'] for one in sent] == [1] * 4 and len(asked) == 4
		assert student.ask()['refusals'] == 2


def test_a_warning_that_comes_while_a_notice_is_opened_is_too_late_for_that_question(server):
	"""The server opens the page of an attached notice before it saves the question, and that can take seconds."""
	with server() as client:
		student = Student(client)
		student.ask()
		second = student.send()

		async def opens_slowly(key):
			await asyncio.sleep(0.05)
			assert (await asyncio.to_thread(student.end, second))['refusals'] == 2
			return {'key': key, 'url': 'https://www.bufs.ac.kr/1', 'title': 'Notice', 'board': 'Board', 'text': 'Words.'}

		client.app.state.notice_background = opens_slowly
		assert student.ask(notice_keys=['fake.a:1'])['refusals'] == 2 and not student.closed()
		assert student.ask()['refusals'] == 3


def test_a_chat_of_another_day_is_no_warning_for_today(server):
	with server() as client:
		student, misuse = Student(client), client.app.state.misuse
		misuse.clock = lambda: time.time() - 2 * DAY
		student.ask()
		old = student.send()
		assert student.end(old)['refusals'] == 2
		misuse.clock = time.time
		assert student.ask()['refusals'] == 1
		all_ended(client, student.send())
		opened = client.get(old.json()['url'].replace('/t/', '/api/messages/')).json()
		assert opened['turns'][-1]['result']['refusals'] == 2
		assert student.ask()['refusals'] == 2, 'the second warning of today has not gone to any page'
		assert student.ask()['refusals'] == 3


def all_ended(client, sent):
	assert sent.status_code == 201, sent.text
	while any(chat['status'] in ('queued', 'running') for chat in client.get('/api/conversations').json()):
		time.sleep(0.01)


def test_nobody_is_blocked_who_has_never_got_a_warning(server):
	"""This student goes on in a new chat each time and never looks at an answer. The list of the chats tells them nothing."""
	with server() as client:
		student = Student(client)
		for _ in range(4):
			sent = student.send()
			all_ended(client, sent)
		assert not student.closed()
		opened = client.get(sent.json()['url'].replace('/t/', '/api/messages/')).json()
		assert opened['turns'][-1]['result']['refusals'] == 1 and student.ask()['refusals'] == 2


def test_a_question_that_was_stopped_replaced_or_failed_does_not_count(server):
	waiting, _, go_on = held()
	with server(waiting) as client:
		student = Student(client)
		client.portal.call(go_on.set)
		student.ask(), student.ask()
		client.portal.call(go_on.clear)
		stopped = student.send()
		client.post(f'/api/runs/{stopped.json()["run_id"]}/stop', json={})
		replaced = student.send()
		failed = student.send('unreadable', parent_id=replaced.json()['message_id'])
		client.portal.call(go_on.set)
		assert [student.end(one)['type'] for one in (stopped, replaced, failed)] == ['stopped', 'superseded', 'error']
		assert not student.closed() and student.ask()['refusals'] == 3


def test_a_question_that_waits_when_the_block_begins_is_not_asked(server):
	waiting, asked, go_on = held()
	with server(waiting) as client:
		student = Student(client)
		client.portal.call(go_on.set)
		student.ask(), student.ask()
		client.portal.call(go_on.clear)
		third, waits = student.send(), student.send('answer in_scope')
		client.portal.call(go_on.set)
		until = student.end(third)['until']
		assert student.end(waits).items() >= {'type': 'error', 'until': until, **BLOCKED}.items()
		assert asked == ['refuse code'] * 3


def test_the_block_belongs_to_the_account_and_outlives_signing_out_and_deleting_everything(server):
	with server(accounts=True) as client:
		google = client.app.state.made_up_google

		def student(number):
			client.cookies.clear()
			client.get('/')
			sign_in(client, google, number)
			return Student(client)

		one = student(ACCOUNTS[0])
		for _ in range(3):
			one.ask()
		assert student(ACCOUNTS[0]).closed(), 'another browser'
		client.request('DELETE', '/api/me/sign-in', headers={'content-type': 'application/json'})
		assert 'data-blocked-until' not in client.get('/').text, 'nobody is signed in'
		one = student(ACCOUNTS[0])
		assert client.request('DELETE', '/api/me', headers={'content-type': 'application/json'}).status_code == 204
		assert student(ACCOUNTS[0]).closed(), 'everything was deleted'
		assert not student(ACCOUNTS[1]).closed()


def test_an_owner_who_tried_the_block_can_use_the_app_without_the_scope_check(server):
	with server() as client:
		student = Student(client)
		for _ in range(3):
			student.ask()
		assert student.closed()
		cookie = client.cookies[COOKIE]
	for scope_check in (False, True):
		with server(scope_check=scope_check) as client:
			client.cookies.set(COOKIE, cookie)
			assert bool(Student(client).closed()) == scope_check


with_scope_check = pytest.mark.parametrize('client', [True], indirect=True, ids=['guarded'])


def stopped(response):
	return (
		response.status_code == 429
		and response.json().items() >= {'error': 'limit', **BLOCKED}.items()
		and response.json()['until']
	)


@with_scope_check
def test_the_portal_card_finishes_what_was_asked_and_starts_nothing_new(client):
	b = portal.Browser(client)
	b.connect()
	block(client)
	b.window.signed_in = True
	b.act('verify', 'review')
	b.act('approve', 'answered', selected=[0])
	assert stopped(b.post(b.payload('plan', text=portal.CREDITS)))
	assert request_private(client, 'status', b.proof).status_code == 200


@with_scope_check
def test_e_class_shows_its_dates_and_notes_and_refuses_only_the_question(client):
	visit = eclass.Visit(client)
	block(client)
	assert visit.signed_in()['board']['notices']
	assert any(visit.notes().json()['notes'].values()), 'Gemini still reads the notices for the board'
	shown = len(visit.model.shown)
	assert stopped(visit.post(visit.command('ask', text='뭐 해야 해?'))) and len(visit.model.shown) == shown


@with_scope_check
def test_the_timetable_answers_its_buttons_and_no_question(client):
	model = client.app.state.private_interpreter = Decisions('today')
	proof = request_private(client, 'start', source='pine').json()['proof']
	proof = request_private(client, 'confirm', proof).json()['proof']
	block(client)
	assert stopped(request_private(client, 'ask', proof, text='오늘 수업은?', message_id=str(uuid4()))) and not model.calls
	assert request_private(client, 'ask', proof, action='next', message_id=str(uuid4())).json()['result']['classes']


@pytest.mark.asyncio
async def test_the_labels_of_the_notices_go_on_during_a_block(tmp_path, misuse):
	notices.keep(tmp_path, notices.pick(1, '4학년'))

	async def ask(facts, picks, today):
		return Chosen(keys=['fake.a:1'])

	refuse(misuse, times=3)
	with Spending(misuse.db, misuse=misuse).by('A'):
		assert await Matcher(tmp_path, ask).labels({'note': '4학년'}, notices.NOW) == {'fake.a:1': 'group'}
