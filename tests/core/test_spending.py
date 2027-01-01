"""The amounts for one day: who pays, what stops, and what goes on. No model is asked and nothing is paid."""

import asyncio
import contextvars
import json
import os
import re
import sys
from datetime import datetime, timedelta
from hashlib import sha256
from html import unescape
from uuid import uuid4

import httpx
import pytest
from pydantic_ai.messages import ModelRequest, UserPromptPart
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.models.function import FunctionModel
from starlette.testclient import TestClient

from app import main
from app.core import spending
from app.core.ai import private_gemini
from app.core.ai.model import estimate_cost
from app.core.clock import KST, seoul_now
from app.core.database import connect
from app.core.spending import UNKNOWN_USD, DailyLimitReached, DailyLimits, Spending, payer
from app.core.web_policy import COOKIE
from app.features.notices import Matcher
from app.features.notices._match import Chosen
from app.features.timetable.language import GeminiInterpreter
from app.research.limits import MeteredModel, RunLimits, RunMeter
from app.research.search import public_search
from tests.support import eclass, notices, portal
from tests.support.private import Decisions, refused, request_private, use_up
from tests.support.research import question, reply

# What the made-up replies below cost.
PUBLIC = estimate_cost({'input': 100, 'cache_read': 5, 'output': 30})
PRIVATE = estimate_cost({'input': 250, 'cache_read': 25, 'output': 50})


def ledger(tmp_path, **limits):
	return Spending(connect(tmp_path / 'spending.db'), DailyLimits(**limits))


async def respond(messages, info):
	return reply('A made-up answer.')


async def ask_publicly(meter, respond=respond):
	messages = [ModelRequest(parts=[UserPromptPart('How much?')])]
	await MeteredModel(FunctionModel(respond), meter, 'research').request(messages, None, ModelRequestParameters())


def private_model(answer):
	return GeminiInterpreter(api_key='fictional-test-key', transport=httpx.MockTransport(answer))


def test_a_student_and_everybody_have_amounts_that_start_again_at_midnight_in_korea(tmp_path, monkeypatch, caplog):
	now = [datetime(2027, 3, 2, 23, 59, tzinfo=KST)]
	monkeypatch.setattr(spending, 'seoul_now', lambda: now[0])
	day = ledger(tmp_path, student=1, everyone=2)
	day.add('A', 0.6)
	assert day.reached('A') is None
	day.add('A', 0.5)
	assert day.reached('A') == 'student' and day.reached('B') is None
	with pytest.raises(DailyLimitReached, match='student'):
		day.begin('A')
	assert not caplog.records
	day.add('B', 0.95)
	assert day.reached('B') == day.reached('C') == 'everyone'
	day.add('B', 0.01)
	assert len(caplog.records) == 1, 'The owner hears once that the day is over'

	now[0] += timedelta(minutes=1)
	day.begin('A')
	assert day.today('A') == (UNKNOWN_USD, UNKNOWN_USD)
	assert [row['day'] for row in day.db.execute('SELECT day FROM spending')] == ['2027-03-03']


def test_zero_stops_every_new_question_and_no_amount_stops_none(tmp_path):
	day = ledger(tmp_path, everyone=0)
	with pytest.raises(DailyLimitReached, match='everyone'):
		day.begin('A')
	day.limits = DailyLimits()
	day.add('A', 1000)
	day.begin('A')


def test_what_is_left_goes_from_a_whole_day_to_nothing_and_follows_the_amount_that_ends_first(tmp_path, monkeypatch):
	monkeypatch.setattr(spending, 'seoul_now', lambda: datetime(2027, 3, 2, 21, 30, tzinfo=KST))
	day = ledger(tmp_path, student=1, everyone=5)

	def left(owner):
		rest = day.left(owner)
		assert (rest.questions == 0) == (day.reached(owner) is not None) and rest.ends_in == 2.5 * 60 * 60
		return rest.whose, rest.share, rest.questions

	assert left('A') == ('student', 1, 6)
	day.add('A', 0.5)
	assert left('A') == ('student', 0.5, 3) and left('B') == ('student', 1, 6)
	day.add('A', 0.49)
	assert left('A') == ('student', 0.01, 1), 'one more question can start, however little is left'
	day.add('A', 0.2)
	assert left('A') == ('student', 0, 0)

	day.add('B', 3.41)
	assert left('C') == ('everyone', 0.4, 2), 'C has a whole day, but all students together have 40 cents'
	day.add('B', 1)
	assert left('C') == ('everyone', 0, 0) and left('A') == ('student', 0, 0)


def test_without_an_amount_there_is_nothing_to_show_and_an_amount_of_zero_is_used_up(tmp_path):
	day = ledger(tmp_path)
	assert day.left('A') is None
	day.limits = DailyLimits(everyone=2)
	assert (day.left('A').whose, day.left('A').share) == ('everyone', 1)
	day.limits = DailyLimits(student=0, everyone=5)
	assert (day.left('A').whose, day.left('A').share, day.left('A').questions) == ('student', 0, 0)


def test_the_page_brings_along_what_is_left_and_its_address_says_the_same(tmp_path):
	app = main.build_app(database=tmp_path / 'test.db', daily_limits=DailyLimits(student=1, everyone=5))
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:

		def on_the_page():
			found = re.search(r'<html[^>]* data-daily-limit="([^"]+)"', client.get('/').text)
			return json.loads(unescape(found[1])) if found else None

		assert client.get('/api/daily-limit').status_code == 401, 'only the page makes a browser known'
		assert on_the_page()['questions'] == 6
		client.portal.call(app.state.spending.add, sha256(client.cookies[COOKIE].encode()).hexdigest(), 0.5)
		answer = client.get('/api/daily-limit')
		assert answer.headers['cache-control'] == 'no-store'
		for left in (answer.json()['left'], on_the_page()):
			assert 0 < left.pop('ends_in') <= 24 * 60 * 60
			assert left == {'whose': 'student', 'share': 0.5, 'questions': 3}
		app.state.spending.limits = DailyLimits()
		assert client.get('/api/daily-limit').json() == {'left': None} and on_the_page() is None


@pytest.mark.parametrize('bad', [{'student': -1}, {'everyone': float('nan')}, {'everyone': float('inf')}, {'teacher': 1}])
def test_an_amount_is_zero_or_more(bad):
	with pytest.raises(ValueError):
		DailyLimits(**bad)


@pytest.mark.parametrize(
	('options', 'names', 'limits'),
	[
		([], {}, (None, None, None, None)),
		([], {'BUFS_DAILY_USD': '3', 'BUFS_DAILY_USD_ROADMAPS': '1.5'}, (None, 3, None, 1.5)),
		(['--public-origin', 'https://chat.test'], {'BUFS_DAILY_USD': ''}, (1, 5, 1, 2.5)),
		(['--public-origin', 'https://chat.test'], {'BUFS_DAILY_USD_PER_STUDENT': '0.5'}, (0.5, 5, 1, 2.5)),
		(['--public-origin', 'https://chat.test'], {'BUFS_DAILY_ROADMAPS_PER_STUDENT': '2'}, (1, 5, 2, 2.5)),
		(['--public-origin', 'https://chat.test', '--daily-usd', '0'], {'BUFS_DAILY_USD': '3'}, (1, 0, 1, 2.5)),
		(['--public-origin', 'https://chat.test', '--daily-usd-roadmaps', '0'], {}, (1, 5, 1, 0)),
	],
)
def test_an_app_that_others_can_reach_never_starts_without_amounts(monkeypatch, options, names, limits):
	started = []
	monkeypatch.setattr(main.uvicorn, 'run', lambda app, **_: started.append(app.state.daily_limits))
	monkeypatch.setattr(sys, 'argv', ['app', *options])
	for name in [name for name in os.environ if name.startswith('BUFS_')]:
		monkeypatch.delenv(name)
	for name, value in names.items():
		monkeypatch.setenv(name, value)
	main.main()
	assert started == [DailyLimits(**dict(zip(('student', 'everyone', 'large_each', 'large_usd'), limits, strict=True)))]


@pytest.mark.asyncio
async def test_a_question_is_paid_by_its_student_also_from_a_task_that_does_not_know_them(tmp_path):
	day = ledger(tmp_path)
	with day.by('A'):
		meter = RunMeter(RunLimits(), 5, lambda _: None)
	# The browser agent starts its own Python like this.
	await asyncio.create_task(ask_publicly(meter), context=contextvars.Context())
	assert day.today('A')[0] == pytest.approx(PUBLIC)

	await ask_publicly(RunMeter(RunLimits(), 5, lambda _: None))
	assert day.today('A')[1] == pytest.approx(PUBLIC), 'What no student asked is not on this list'


@pytest.mark.asyncio
async def test_an_open_card_is_paid_too_and_ends_at_twice_the_amount(tmp_path):
	asked = []

	def answer(request):
		asked.append(request)
		usage = {'promptTokenCount': 250, 'cachedContentTokenCount': 25, 'candidatesTokenCount': 20, 'totalTokenCount': 300}
		parts = [{'text': json.dumps({'action': 'Today'})}]
		return httpx.Response(
			200, json={'candidates': [{'finishReason': 'STOP', 'content': {'parts': parts}}], 'usageMetadata': usage}
		)

	model = private_model(answer)
	day = ledger(tmp_path, student=PRIVATE)
	with day.by('A'):
		assert await model.decide('오늘 수업은?', None) == 'today'
		assert day.today('A')[0] == pytest.approx(PRIVATE) and day.reached('A')
		assert await model.decide('오늘 수업은?', None) == 'today'
		assert await model.decide('오늘 수업은?', None) is None
	assert len(asked) == 2
	with day.by('B'):
		assert await model.decide('오늘 수업은?', None) == 'today'


@pytest.mark.asyncio
async def test_a_request_that_is_cut_off_counts_although_nobody_says_what_it_cost(tmp_path, monkeypatch):
	sent = asyncio.Event()

	async def silence(*_):
		sent.set()
		await asyncio.Event().wait()

	day, private = ledger(tmp_path), private_model(silence)
	with day.by('A'):
		for asking in (private.decide('오늘 수업은?', None), ask_publicly(RunMeter(RunLimits(), 5, lambda _: None), silence)):
			task = asyncio.create_task(asking)
			await sent.wait()
			sent.clear()
			task.cancel()
			await asyncio.wait([task])
			assert task.cancelled()
		assert day.today('A')[0] == pytest.approx(2 * UNKNOWN_USD)
		monkeypatch.setattr(private_gemini, 'TURN_SECONDS', 0.01)
		assert await private.decide('오늘 수업은?', None) is None
	assert day.today('A')[0] == pytest.approx(3 * UNKNOWN_USD)


@pytest.mark.asyncio
async def test_notice_labels_stop_at_the_amount_also_when_they_are_asked_for_all_at_once(tmp_path):
	notices.keep(tmp_path, notices.pick(1, '4학년'))
	asked = []

	async def ask(facts, picks, today):
		asked.append(facts)
		await asyncio.sleep(0.01)
		if facts['note'] == '0':
			raise TimeoutError
		return Chosen(keys=['fake.a:1'])

	day, matcher = ledger(tmp_path, student=2.5 * UNKNOWN_USD), Matcher(tmp_path, ask)

	async def labels(note):
		return await matcher.labels({'note': note}, notices.NOW)

	with day.by('A'):
		found = await asyncio.gather(*(labels(str(n)) for n in range(10)))
		assert len(asked) == 3 and [bool(labels) for labels in found] == [False, True, True] + [False] * 7
		assert day.today('A')[0] == pytest.approx(3 * UNKNOWN_USD), 'the one without an answer counts too'
		assert await labels('1') == {'fake.a:1': 'group'}, 'what is known stays'


def test_a_question_that_passes_the_amount_is_answered_and_the_next_one_is_refused(tmp_path):
	async def drive(question, steps, emit):
		await ask_publicly(RunMeter(RunLimits(), steps, emit))
		return {'type': 'done', 'answer': 'A made-up answer.'}

	# One question counts its start and its request. Neither reaches the amount alone.
	limits = DailyLimits(student=UNKNOWN_USD + PUBLIC / 2, everyone=2 * UNKNOWN_USD)
	app = main.build_app(database=tmp_path / 'test.db', driver=drive, daily_limits=limits)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:

		def ask(message):
			response = client.post('/api/messages', json=message)
			if response.status_code == 201:
				events = client.get('/api/runs/' + response.json()['run_id'] + '/events').text.splitlines()
				assert json.loads(events[-1])['answer'] == 'A made-up answer.'
			return response.status_code, response.json().get('limit')

		client.get('/')
		first = question('First')
		assert ask(first) == (201, None)
		assert ask(question('Second', first['message_id'])) == (429, 'student')
		assert ask(first) == (200, None), 'The same message sent again still gets its answer'
		assert len(client.get('/api/messages/' + first['message_id']).json()['turns']) == 1
		for expected in [(201, None), (429, 'everyone')]:
			client.cookies.clear()
			client.get('/')
			assert ask(question('Another student')) == expected
		assert client.get('/api/conversations').json() == []


def test_a_question_that_had_to_wait_is_not_asked_when_the_amount_is_used_up_by_then(tmp_path):
	asked, go_on = [], asyncio.Event()

	async def drive(question, steps, emit):
		asked.append(question.text)
		await go_on.wait()
		return {'type': 'done', 'answer': 'A made-up answer.'}

	app = main.build_app(database=tmp_path / 'test.db', driver=drive, daily_limits=DailyLimits(student=1.5 * UNKNOWN_USD))
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:

		def ask(text):
			response = client.post('/api/messages', json=question(text))
			assert response.status_code == 201
			return response.json()['run_id']

		def end(run):
			return json.loads(client.get(f'/api/runs/{run}/events').text.splitlines()[-1])

		client.get('/')
		first, second = ask('First'), ask('Second')
		client.portal.call(go_on.set)
		assert end(first)['answer'] == 'A made-up answer.'
		assert (end(second)['type'], end(second)['limit']) == ('error', 'student') and asked == ['First']

		# A question that starts at once is not stopped by the cent that it counts itself.
		client.cookies.clear()
		client.get('/')
		app.state.spending.limits = DailyLimits(student=UNKNOWN_USD / 2)
		assert end(ask('Third'))['answer'] == 'A made-up answer.'


def test_large_jobs_have_their_own_limits_and_nothing_of_them_outlasts_the_first_question_of_the_next_day(tmp_path, monkeypatch):
	now = [datetime(2027, 3, 2, 23, 59, tzinfo=KST)]
	monkeypatch.setattr(spending, 'seoul_now', lambda: now[0])
	day = ledger(tmp_path, large_each=1, large_usd=1)
	began = now[0].date()
	day.large('A', 0.4, began=began, done=True)
	with pytest.raises(DailyLimitReached, match='large_student'):
		day.may_begin_large('A')
	day.large('B', 0.5, began=began, done=False)
	day.may_begin_large('B')
	day.large('B', 0.1, began=began, done=False)
	with pytest.raises(DailyLimitReached, match='large_everyone'):
		day.may_begin_large('B')

	now[0] += timedelta(minutes=1)
	day.large('A', 0.4, began=began, done=True)  # it ends after midnight
	day.may_begin_large('A')
	day.add('C', 0.01)
	assert not day.db.execute('SELECT * FROM large_jobs').fetchall()


def test_a_second_large_job_is_refused_before_it_waits_unless_it_may_change_the_first(tmp_path, monkeypatch):
	monkeypatch.setattr(public_search, 'credentials', lambda: 'made-up-key')

	async def drive(question, steps, emit):
		if not question.wants_roadmap:
			return {'type': 'done', 'answer': 'A made-up answer.'}
		payer().large(0.5, began=seoul_now().date(), done=True)
		return {'type': 'done', 'answer': 'A made-up plan.', 'roadmap': {'goal': 'Marketer'}, 'sources': []}

	limits = DailyLimits(large_each=1, large_usd=1)
	app = main.build_app(database=tmp_path / 'test.db', driver=drive, daily_limits=limits)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:

		def ask(text, parent=None):
			message = question(text, parent)
			response = client.post('/api/messages', json=message)
			if response.status_code == 201:
				events = client.get('/api/runs/' + response.json()['run_id'] + '/events').text.splitlines()
				assert json.loads(events[-1])['type'] == 'done'
			return message['message_id'], (response.status_code, response.json().get('limit'))

		client.get('/')
		first, accepted = ask('@roadmap Marketer in Japan')
		assert accepted == (201, None)
		assert ask('@로드맵 한국에서 마케터')[1] == (429, 'large_student')
		assert ask('When does the semester start?')[1] == (201, None), 'an ordinary question goes on'
		deleted = client.request('DELETE', '/api/conversations', headers={'content-type': 'application/json'})
		assert deleted.status_code == 204
		assert ask('@roadmap Marketer in Korea')[1] == (429, 'large_student'), 'deleting the chats gives no second one'

		client.cookies.clear()
		client.get('/')
		own, accepted = ask('@roadmap Nurse in Germany')
		assert accepted == (201, None)
		assert ask('@roadmap I have passed B1', own)[1] == (201, None), 'only the intake can tell that it is a change'
		client.cookies.clear()
		client.get('/')
		assert ask('@roadmap Pilot')[1] == (429, 'large_everyone')


def test_the_portal_card_finishes_what_was_asked_and_starts_nothing_new(client):
	b = portal.Browser(client)
	b.connect()
	use_up(client)
	b.window.signed_in = True
	b.act('verify', 'review')
	b.act('approve', 'answered', selected=[0])
	assert refused(b.post(b.payload('plan', text=portal.CREDITS)))
	assert request_private(client, 'status', b.proof).status_code == 200
	client.app.state.spending.limits = DailyLimits(student=5)
	b.act('plan', 'answered', text=portal.CREDITS)


def test_e_class_shows_its_dates_without_gemini_when_the_amount_is_spent(client):
	visit = eclass.Visit(client)
	use_up(client)
	assert visit.signed_in()['board']['notices']
	assert set(visit.notes().json()['notes'].values()) <= {None}
	assert refused(visit.post(visit.command('ask', text='뭐 해야 해?')))
	assert not visit.model.shown and visit.status().status_code == 200


def test_reading_e_class_again_counts_each_request_that_it_cuts_off(client):
	asked = []

	async def silence(request):
		asked.append(request)
		await asyncio.Event().wait()

	visit = eclass.Visit(client)
	client.app.state.private_interpreter = private_model(silence)
	client.app.state.spending.limits = DailyLimits(student=2.5 * UNKNOWN_USD)
	visit.signed_in()
	for sent in range(1, 5):
		while len(asked) < sent:
			client.portal.call(asyncio.sleep, 0.01)
		visit.act('refresh')
	assert set(visit.notes().json()['notes'].values()) <= {None} and len(asked) == 4


def test_the_timetable_answers_its_buttons_when_the_amount_is_spent(client):
	model = client.app.state.private_interpreter = Decisions('today')
	proof = request_private(client, 'start', source='pine').json()['proof']
	proof = request_private(client, 'confirm', proof).json()['proof']
	use_up(client)
	assert refused(request_private(client, 'ask', proof, text='오늘 수업은?', message_id=str(uuid4())))
	assert not model.calls
	assert request_private(client, 'ask', proof, action='next', message_id=str(uuid4())).json()['result']['classes']
