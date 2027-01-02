"""The library card in the real chat page, with a scripted server side that answers the card's requests. No network."""

import asyncio
import json
import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from starlette.responses import JSONResponse
from starlette.routing import Route

from app import main
from app.features.notices import routes as notices_routes
from tests.support.calendar import written_day, written_hour
from tests.support.chat_page import click, serve_app, submit, visible, wait_for

pytestmark = pytest.mark.browser

KST = timezone(timedelta(hours=9))
QUESTION = {'ko': '내가 빌린 책 언제까지야?', 'en': 'When are my library books due?'}
CHARGES = 'https://library.bufs.ac.kr/mylibrary/charge/charges'
HOLDS = 'https://library.bufs.ac.kr/mylibrary/charge/holds'
SIGN_IN = 'https://library.bufs.ac.kr/login'
ROOMS = 'https://library.bufs.ac.kr/library-services/room/reservation/rooms'
BOOKINGS = 'https://library.bufs.ac.kr/mylibrary/room/reservations'


def on(days):
	return datetime.now(KST).date() + timedelta(days=days)


def written(days, language):
	"""A day as the page writes it, such as 3월 11일 (수) or Wed, Mar 11."""
	return written_day(on(days), language, on(0).year)


def loan(title, days, **facts):
	due = None if days is None else on(days).isoformat()
	return {'title': title, 'due': due, 'days': days, 'charged': None, 'extend': None, 'extended': None, 'waiting': None} | facts


def rows(*items, whole=True):
	return {'whole': whole, 'rows': list(items)}


def shelf(loans=(), holds=(), blocks=()):
	"""A list given as a dict or None is sent as it is."""
	lists = {'loans': loans, 'holds': holds, 'blocks': blocks}
	return {'taken': '2026-12-23T14:20:00Z'} | {
		name: rows(*value) if isinstance(value, (tuple, list)) else value for name, value in lists.items()
	}


def usual():
	return shelf(
		loans=[
			loan('늦은 책', -3, extend=False, extended=0, waiting=0),
			loan('곧 낼 책', 2, extend=True, extended=0, waiting=0),
			loan('한 번 늘린 책', 9, extend=False, extended=1, waiting=1),
		],
		holds=[{'title': '기다린 책', 'state': '대출 대기', 'until': on(3).isoformat(), 'order': 1}],
		blocks=[{'reason': '연체', 'first': on(-3).isoformat(), 'last': on(6).isoformat()}],
	)


def room(number, *free, least=2, most=4, why=None, floor='3층', name=None):
	return {
		'id': number,
		'name': name or f'스터디룸 {number:02}',
		'floor': floor,
		'least': least,
		'most': most,
		'open': why is None,
		'why': why,
		'free': [{'first': first, 'last': last} for first, last in free],
	}


def study(rows=None, *, day=0, mine=(), whole=True, missed=1):
	"""One day's reading. The days are the library's eight, from today."""
	if rows is None:
		rows = [
			room(6, ('15:00', '18:00')),
			room(2, ('09:00', '10:00'), ('14:00', '18:00')),
			room(12, ('23:00', '25:00'), least=4, most=8, floor='4층'),
			room(13, ('11:00', '12:00'), least=5, most=6, floor='4층'),
			room(8, why='시설 점검 중'),
		]
	return {
		'taken': '2026-12-23T14:20:00Z',
		'day': on(day).isoformat(),
		'days': [on(ahead).isoformat() for ahead in range(8)],
		'whole': whole,
		'rows': rows,
		'mine': mine if mine is None else {'whole': True, 'rows': list(mine)},
		'missed': None if missed is None else {'count': missed, 'limit': 3},
	}


class Library:
	"""The server's side of the contract. A test sets what the next reading finds."""

	def __init__(self):
		self.shelf, self.unread, self.refused, self.status = usual(), False, None, 200
		self.live, self.asked, self.connected = False, [], False
		self.disconnected = threading.Event()
		# What the rooms tab gets, by the number of days from today, and the tab the server last read.
		self.rooms, self.tab, self.bodies = {0: study()}, 'loans', []
		# The action whose reply is kept waiting, and the progress the server reports meanwhile.
		self.hold, self.progress = None, ''

	def view(self, stage, **extra):
		return {'stage': stage, 'step': str(uuid.uuid4()), 'connected': self.connected, 'live': self.live, 'issue': None} | extra

	def answer(self, body):
		op = body['op']
		self.asked.append(body.get('action', op))
		if op == 'disconnect':
			self.disconnected.set()
		if op == 'start_library':
			self.tab = body.get('first', 'loans')
			self.bodies.append(body)
			return {'proof': 'p' * 32, 'step': str(uuid.uuid4())}
		if op in ('status', 'progress'):
			return {'expires_in': 900, 'progress': self.progress}
		if op != 'library':
			return {}
		action = body['action']
		self.bodies.append(body)
		if action in ('loans', 'rooms'):
			self.tab = action
		if action == 'rooms':
			self.day = body['day']
		if action == 'connect':
			result = self.view('consent', issue=self.refused) if self.refused else self.view('waiting')
		else:
			self.connected = True
			ahead = 0 if not getattr(self, 'day', None) else (datetime.fromisoformat(self.day).date() - on(0)).days
			read = {'rooms': self.rooms.get(ahead)} if self.tab == 'rooms' else {'shelf': self.shelf}
			unread = self.unread or None in read.values()
			result = self.view('ready', issue='unread') if unread else self.view('ready', **read)
		return {'result': result, 'expires_in': 900}


@pytest.fixture
def card(chrome, tmp_path, monkeypatch):
	"""Asks on the chat page and stops where the card asks for consent."""
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})

	offer = ['library']

	async def driver(question, steps, emit):
		return {'type': 'done', 'success': True, 'offer': offer[0], 'portal_only': True, 'answer': '도서관.'}

	tab, _ = chrome
	library = Library()
	app = main.build_app(database=tmp_path / 'web.db', driver=driver, portal_demo=True)
	app.state.keepers = ()

	async def scripted(request):
		body = await request.json()
		if body['op'] == 'library' and library.status != 200:
			return JSONResponse({'error': 'browser_error'}, status_code=library.status)
		while body.get('action') and body['action'] == library.hold:
			await asyncio.sleep(0.05)
		return JSONResponse(library.answer(body))

	# Ahead of the real route, so that no request reaches the server's own handling.
	app.router.routes.insert(0, Route('/api/portal', scripted, methods=['POST']))

	def ask(language='ko', width=1150, offered='library'):
		offer[0] = offered
		tab.send('Emulation.setDeviceMetricsOverride', width=width, height=820, deviceScaleFactor=1, mobile=False)
		tab.goto(base, '!!document.querySelector("#ask-text")')
		click(tab, f'[data-lang={language}]')
		wait_for(tab, f'document.documentElement.lang === "{language}"')
		submit(tab, QUESTION[language])
		wait_for(tab, '!!document.querySelector("#record-connect")')
		return tab, library

	with serve_app(app) as base:
		yield ask
		library.hold = None
		tab.goto('about:blank')
		tab.send('Emulation.clearDeviceMetricsOverride')


def sign_in(tab):
	click(tab, '#record-connect')
	wait_for(tab, '!!document.querySelector(".lib-board .private-head h3")')


def text(tab, selector='.lib-board'):
	return tab.js(f'document.querySelector({json.dumps(selector)})?.innerText ?? null')


def headline(tab):
	return text(tab, '.lib-board h3')


def loans(tab):
	return tab.js("""[...document.querySelectorAll('#lib-loans li')].map(row => ({
		title: row.querySelector('strong').textContent,
		left: row.querySelector('.lib-left')?.textContent ?? null,
		icon: row.querySelector('.lib-left use')?.getAttribute('href') ?? null,
		due: row.querySelector('.lib-due > span:not(.lib-left)')?.textContent ?? null,
		facts: row.querySelector('.lib-facts')?.textContent ?? null,
		fixed: row.querySelector('.lib-fixed')?.textContent ?? null,
		link: row.querySelector('a')?.href ?? null,
	}))""")


@pytest.mark.parametrize(
	'language, terms, button, first, reopen',
	[
		(
			'ko',
			[
				'비밀번호는 저장하지 않고 AI에게도 보내지 않아요',
				'연장이나 예약은 대신 하지 않아요',
				'AI에게 보내지 않아요',
				'닫으면 모두 잊어요',
			],
			'도서관 로그인',
			'빌린 책 3권 중 1권이 3일 늦었어요.',
			'도서관에서 다시 확인',
		),
		(
			'en',
			[
				'password is never saved or sent to the AI',
				'don’t extend or reserve',
				'sent to the AI',
				'forgotten when you close',
			],
			'Sign in to the library',
			'1 of your 3 books is 3 days late.',
			'Check the library',
		),
	],
)
def test_after_consent_and_sign_in_the_loans_appear_and_closing_forgets_them(card, language, terms, button, first, reopen):
	tab, library = card(language)
	for term in terms:
		visible(tab, term)
	assert text(tab, '#record-connect') == button
	assert library.asked == []
	# A student who is not typing is taken to the answer.
	tab.js('document.activeElement.blur()')
	sign_in(tab)
	assert headline(tab) == first
	assert tab.js('document.activeElement.textContent') == first
	assert [op for op in library.asked if op not in ('progress', 'status')] == ['start_library', 'connect', 'resume']
	# 14:20 UTC is 23:20 in Korea.
	assert written_hour('23:20', language) in text(tab, '.library-taken')
	click(tab, '#my-close')
	wait_for(tab, '!!document.querySelector(".portal-reopen") && !document.querySelector(".lib-board")')
	wait_for(tab, f'document.querySelector(".portal-reopen").textContent === {json.dumps(reopen)}')
	# The card disappears immediately. Its keepalive request reaches this server on another thread.
	assert library.disconnected.wait(timeout=10)
	assert library.asked[-1] == 'disconnect'
	assert '늦은 책' not in tab.js('document.body.innerText')


def test_each_loan_says_its_date_its_state_and_whether_it_can_be_extended(card):
	tab, library = card()
	library.shelf = shelf(
		loans=[
			loan('늦은 책', -3, extend=False, extended=0, waiting=0),
			loan('오늘 낼 책', 0, extend=True, extended=0, waiting=0),
			loan('내일 낼 책', 1, extend=False, extended=1, waiting=2),
			loan('여유 있는 책', 9, extend=False),
			loan('모르는 책', None),
		]
	)
	sign_in(tab)
	none = {'facts': None, 'fixed': None, 'link': None}
	assert loans(tab) == [
		none
		| {'title': '늦은 책', 'left': '3일 늦음', 'icon': '#i-warning', 'due': f'반납일 {written(-3, "ko")}'}
		| {'fixed': '연장할 수 없어요 (늦은 책)'},
		none
		| {'title': '오늘 낼 책', 'left': '오늘까지', 'icon': '#i-warning', 'due': f'반납일 {written(0, "ko")}', 'link': CHARGES},
		none
		| {'title': '내일 낼 책', 'left': '1일 남음', 'icon': '#i-calendar', 'due': f'반납일 {written(1, "ko")}'}
		| {'facts': '연장 1회 함 · 예약한 사람 2명', 'fixed': '연장할 수 없어요 (이미 연장함, 예약 있음)'},
		# Nothing shows why this one is fixed, so no reason is made up.
		none
		| {'title': '여유 있는 책', 'left': '9일 남음', 'icon': '#i-calendar', 'due': f'반납일 {written(9, "ko")}'}
		| {'fixed': '연장할 수 없어요'},
		none | {'title': '모르는 책', 'left': None, 'icon': None, 'due': None},
	]
	# What the button there does is said once.
	assert tab.js('document.querySelectorAll(".lib-how").length') == 1
	assert '누른 날부터' in text(tab, '.lib-how')


def test_reservations_and_restrictions_are_listed_and_every_link_opens_the_library(card):
	tab, _ = card()
	sign_in(tab)
	assert '대출 대기 · 대기 순번 1번' in text(tab, '#lib-holds') and f'{written(3, "ko")}까지' in text(tab, '#lib-holds')
	assert '연체' in text(tab, '#lib-blocks') and f'{written(-3, "ko")} ~ {written(6, "ko")}' in text(tab, '#lib-blocks')
	assert text(tab, '.lib-quiet') is None
	links = tab.js('[...document.querySelectorAll("#portal-session a")].map(a => [a.href, a.target, a.rel])')
	assert {tuple(link) for link in links} == {
		(CHARGES, '_blank', 'noopener noreferrer'),
		(HOLDS, '_blank', 'noopener noreferrer'),
	}
	assert tab.js('document.querySelector("#lib-holds a").href') == HOLDS
	assert tab.js('document.querySelector("#lib-loans a").href') == CHARGES


@pytest.mark.parametrize(
	'days, language, said',
	[
		((2, 9), 'ko', '가장 빠른 반납일은 {date}, 2일 남았어요.'),
		((1, 9), 'ko', '가장 빠른 반납일은 {date}, 내일이에요.'),
		((0, 9), 'ko', '오늘 {date}까지 반납할 책이 있어요.'),
		((2, 9), 'en', 'Your earliest due date is {date}, 2 days left.'),
		((-1,), 'ko', '빌린 책 1권이 1일 늦었어요.'),
		((-1,), 'en', 'Your book is 1 day late.'),
		((-5, -2, 4), 'ko', '빌린 책 3권 중 2권이 늦었어요. 가장 늦은 책은 5일째예요.'),
		((-5, -2, 4), 'en', '2 of your 3 books are late, the oldest by 5 days.'),
	],
)
def test_the_first_sentence_answers_from_the_dates(card, days, language, said):
	tab, library = card(language)
	library.shelf = shelf(loans=[loan(f'책 {i}', value) for i, value in enumerate(days)])
	sign_in(tab)
	assert headline(tab) == said.format(date=written(days[0], language))


def test_an_empty_account_is_two_quiet_lines(card):
	tab, library = card()
	library.shelf = shelf()
	sign_in(tab)
	assert headline(tab) == '지금 빌린 책이 없어요.'
	assert text(tab, '.lib-quiet') == '예약한 책과 대출 제한은 없어요.'
	assert tab.js('document.querySelectorAll(".lib-part, .lib-how, .lib-board .record-warning").length') == 0


def test_a_list_that_could_not_be_read_says_so_and_is_read_again(card):
	tab, library = card()
	library.shelf = shelf(loans=None, holds=None, blocks=None)
	sign_in(tab)
	assert headline(tab) == '빌린 책은 지금 확인하지 못했어요.'
	assert '빌린 책 목록을 읽지 못했어요.' in text(tab, '#lib-loans')
	assert '예약한 책 목록을 읽지 못했어요.' in text(tab, '#lib-holds')
	assert '대출 제한은 확인하지 못했어요.' in text(tab, '#lib-blocks')
	assert '없어요.' not in text(tab)
	library.shelf = usual()
	click(tab, '#lib-holds .private-again')
	wait_for(tab, '!!document.querySelector("#lib-holds li")')
	assert library.asked.count('refresh') == 1


@pytest.mark.parametrize('empty', [True, False])
def test_an_incomplete_list_says_so_and_links_to_the_library(card, empty):
	tab, library = card()
	some = [] if empty else [loan('곧 낼 책', 2)]
	library.shelf = shelf(loans=rows(*some, whole=False), holds=rows(whole=False), blocks=rows(whole=False))
	sign_in(tab)
	expected = '빌린 책을 다 읽지 못했어요.' if empty else f'읽은 것만 보면, 가장 빠른 반납일은 {written(2, "ko")}, 2일 남았어요.'
	assert headline(tab) == expected
	links = tab.js("""[...document.querySelectorAll('.lib-part')].map(part =>
		[part.id, part.querySelector('.record-warning').innerText.includes('다 안 보일 수'), part.querySelector('.record-warning a').href])""")
	assert links == [['lib-loans', True, CHARGES], ['lib-holds', True, HOLDS], ['lib-blocks', True, CHARGES]]
	assert text(tab, '.lib-quiet') is None


def test_checking_again_shows_the_new_date(card):
	tab, library = card()
	sign_in(tab)
	library.shelf = shelf(loans=[loan('곧 낼 책', 12, extend=False, extended=1, waiting=0)])
	click(tab, '#library-refresh')
	wait_for(tab, f'document.querySelector("#lib-loans").innerText.includes({json.dumps(written(12, "ko"))})')
	assert headline(tab) == f'가장 빠른 반납일은 {written(12, "ko")}, 12일 남았어요.'
	assert loans(tab)[0]['facts'] == '연장 1회 함'


def test_when_the_library_does_not_answer_a_refresh_the_earlier_list_stays(card):
	tab, library = card()
	sign_in(tab)
	before = loans(tab)
	library.unread = True
	click(tab, '#library-refresh')
	visible(tab, '아까 확인한 내용을 그대로')
	assert loans(tab) == before
	library.unread = False
	wait_for(tab, '!document.querySelector("#library-refresh").disabled')
	click(tab, '#library-refresh')
	wait_for(tab, '!document.querySelector(".library-stale")')


def test_a_first_reading_that_fails_shows_no_list(card):
	tab, library = card()
	library.unread = True
	sign_in(tab)
	assert headline(tab) == '도서관이 응답하지 않아요'
	assert tab.js('document.querySelector(".lib-board a").href') == CHARGES
	assert '없어요' not in text(tab)
	library.unread = False
	click(tab, '#library-refresh')
	wait_for(tab, '!!document.querySelector("#lib-loans")')


@pytest.mark.parametrize(
	'issue, said',
	[
		('browser', '도서관을 열지 못했어요'),
		('browser_error', '응답하지 않아요. 다시 로그인'),
		('unconfirmed', '로그인 화면이 예상과 달라'),
		('login', '시간 안에 끝나지 않았어요'),
		('signed_out', '도서관 로그인이 끝나'),
		('unfinished', '도서관 사이트에서 한 번 마친 뒤'),
		('something_new', '문제가 생겨 멈췄어요'),
	],
)
def test_each_failure_returns_to_consent_with_its_reason(card, issue, said):
	tab, library = card()
	library.refused = issue
	click(tab, '#record-connect')
	visible(tab, said)
	link = tab.js('document.querySelector("#portal-session a")?.href ?? null')
	assert link == (SIGN_IN if issue == 'unfinished' else None)
	library.refused = None
	wait_for(tab, '!document.querySelector("#record-connect").disabled')
	sign_in(tab)


def test_a_session_the_server_dropped_clears_the_card(card):
	tab, library = card()
	sign_in(tab)
	library.status = 503
	click(tab, '#library-refresh')
	wait_for(tab, '!!document.querySelector("#my-restart")')
	assert '늦은 책' not in text(tab, '#portal-session')


def test_the_sign_in_page_is_the_librarys_and_a_pending_login_can_be_checked(card):
	tab, library = card()
	library.live, library.hold, library.progress = True, 'resume', 'login_pending'
	click(tab, '#record-connect')
	wait_for(tab, 'document.querySelector("#record-continue")?.disabled === false')
	assert tab.js('document.querySelector(".record-host").firstChild.textContent') == 'library.bufs.ac.kr'
	assert tab.js('document.querySelector("#record-display").title') == '비공개 브라우저의 도서관 로그인 화면'
	visible(tab, '아직 로그인이 확인되지 않았어요')
	click(tab, '#record-continue')
	wait_for(tab, 'document.querySelector("#record-continue").disabled')
	assert 'check_login' in library.asked
	library.hold, library.progress = None, ''
	wait_for(tab, '!!document.querySelector("#lib-loans") && !document.querySelector("#record-display")')
	assert '체험용' not in text(tab)


def test_the_list_stays_still_while_it_is_checked_again(card):
	tab, library = card()
	sign_in(tab)
	top = 'document.querySelector("#lib-loans").getBoundingClientRect().top - document.querySelector(".lib-board").getBoundingClientRect().top'
	wait_for(tab, 'document.querySelector(".lib-board").getAnimations({subtree: true}).every(a => a.playState === "finished")')
	before = tab.js(top)
	library.hold, library.progress = 'refresh', 'reading'
	click(tab, '#library-refresh')
	wait_for(tab, '!!document.querySelector(".library-head .record-busy")')
	# Long enough for the progress line to be asked for, which must not take the list away.
	wait_for(
		tab,
		f'performance.getEntriesByType("resource").filter(e => e.name.endsWith("/api/portal")).length >= {len(library.asked)}',
	)
	tab.js('new Promise(done => setTimeout(done, 900))')
	assert 'progress' in library.asked
	assert abs(tab.js(top) - before) < 1
	assert tab.js('document.querySelector("#library-refresh").disabled')
	library.hold = None
	wait_for(tab, '!document.querySelector(".record-busy") && !document.querySelector("#library-refresh").disabled')


def test_the_home_screen_can_suggest_a_library_question(card):
	tab, _ = card()
	tab.goto(tab.js('location.origin') + '/', '!!document.querySelector("#ask-text")')
	found = tab.js(
		'EXAMPLES.myLibrary.ko.label + "|" + EXAMPLES.myLibrary.icon + "|" + !!document.getElementById(EXAMPLES.myLibrary.icon)'
	)
	assert found == '빌린 책 반납일|i-site-library|true'


@pytest.mark.parametrize('language', ['ko', 'en'])
def test_nothing_runs_past_the_edge_of_a_narrow_phone(card, language):
	tab, library = card(language, width=320)
	wide = """[...document.querySelectorAll('#portal-session, #portal-session *')]
		.filter(node => node.getBoundingClientRect().right > innerWidth + 0.5 || node.scrollWidth > node.clientWidth + 1 && node.clientWidth)
		.map(node => node.tagName + '.' + node.className)"""
	assert tab.js(wide) == []
	long = '아주긴제목' * 20 + ' A very long book title that goes on and on'
	library.shelf = usual()
	library.shelf['loans']['rows'][0]['title'] = long
	library.shelf['holds']['rows'][0]['title'] = long
	sign_in(tab)
	assert tab.js(wide) == []
	assert tab.js('document.documentElement.scrollWidth <= innerWidth')


# ───────────────────────────────────────────────────────────── study rooms


def listed(tab):
	return tab.js("""[...document.querySelectorAll('.lib-room-list li')].map(row => ({
		name: row.querySelector('strong').textContent,
		facts: row.querySelector('.lib-facts').textContent,
		free: [...row.querySelectorAll('.lib-free span')].map(s => s.textContent),
		link: row.querySelector('a').href,
	}))""")


def names(tab):
	return [row['name'][-2:] for row in listed(tab)]


def asked(library):
	return [op for op in library.asked if op not in ('progress', 'status')]


def rooms_card(card, language='ko', width=1150, rooms=None):
	tab, library = card(language, width, offered='study_rooms')
	if rooms:
		library.rooms = rooms
	click(tab, '#record-connect')
	wait_for(tab, '!!document.querySelector(".lib-rooms .lib-days button")')
	return tab, library


def choose(tab, people):
	now = int(tab.js('parseInt(document.querySelector("#lib-people output").textContent)'))
	for _ in range(abs(people - now)):
		click(tab, f'#lib-people [data-by="{1 if people > now else -1}"]')


@pytest.mark.parametrize('language, title', [('ko', '빈 스터디룸을 확인해'), ('en', 'free study rooms')])
def test_the_study_room_offer_starts_on_the_rooms(card, language, title):
	tab, library = card(language, offered='study_rooms')
	assert title in text(tab, '#portal-session h3')
	assert ('스터디룸' if language == 'ko' else 'study rooms') in text(tab, '#portal-session .private-card')
	click(tab, '#record-connect')
	wait_for(tab, '!!document.querySelector(".lib-rooms .lib-room-list")')
	assert library.bodies[0]['first'] == 'rooms'
	assert asked(library) == ['start_library', 'connect', 'resume']
	pressed = '[...document.querySelectorAll(".lib-tabs button")].map(b => [b.dataset.tab, b.getAttribute("aria-pressed")])'
	assert tab.js(pressed) == [['loans', 'false'], ['rooms', 'true']]
	chips = '[...document.querySelectorAll(".lib-days button")].map(b => [b.dataset.day, b.getAttribute("aria-pressed")])'
	assert tab.js(chips) == [[on(n).isoformat(), 'true' if n == 0 else 'false'] for n in range(8)]
	assert text(tab, '#lib-people output') == ('4명' if language == 'ko' else '4 people')
	assert tab.js('document.querySelector(".lib-hours [aria-pressed=true]").dataset.hours') == '1'


def test_the_rooms_that_fit_come_earliest_first_with_their_times_and_forms(card):
	tab, _ = rooms_card(card)
	day = on(0).isoformat()
	assert listed(tab) == [
		{'name': '스터디룸 02', 'facts': '3층 · 2–4명', 'free': ['09:00–10:00', '14:00–18:00'], 'link': f'{ROOMS}/2/{day}'},
		{'name': '스터디룸 06', 'facts': '3층 · 2–4명', 'free': ['15:00–18:00'], 'link': f'{ROOMS}/6/{day}'},
		{'name': '스터디룸 12', 'facts': '4층 · 4–8명', 'free': ['23:00–다음 날 01:00'], 'link': f'{ROOMS}/12/{day}'},
	]
	assert headline_of(tab) == '오늘, 4명이 1시간 쓸 수 있는 방이 3곳 있어요.'
	quiet = text(tab, '.lib-rooms .lib-quiet')
	assert quiet == '4명은 안 되는 방: 스터디룸 13 · 예약을 안 받는 방: 스터디룸 08 (시설 점검 중)'
	links = tab.js('[...document.querySelectorAll(".lib-rooms a")].map(a => [a.target, a.rel])')
	assert set(map(tuple, links)) == {('_blank', 'noopener noreferrer')}
	note = text(tab, '.lib-rooms .lib-how')
	assert all(word in note for word in ('용도', '학번', '1명 이상', '‘신청’을 누르면 바로 예약', '1회', '한도 3회'))
	assert tab.js('document.querySelectorAll(".lib-rooms .lib-how").length') == 1


def headline_of(tab):
	return text(tab, '.lib-rooms h3')


@pytest.mark.parametrize(
	'free, ko, en',
	[
		(('14:00', '18:00'), '14:00–18:00', '14:00–18:00'),
		(('22:00', '24:00'), '22:00–24:00', '22:00–24:00'),
		(('23:00', '25:00'), '23:00–다음 날 01:00', '23:00–01:00 next day'),
		(('25:00', '27:00'), '다음 날 01:00–03:00', '01:00–03:00 next day'),
	],
)
def test_hours_after_midnight_say_the_next_day(card, free, ko, en):
	for language, said in (('ko', ko), ('en', en)):
		tab, _ = rooms_card(card, language, rooms={0: study([room(2, free)])})
		assert listed(tab)[0]['free'] == [said]


def test_people_and_length_narrow_what_was_read_without_a_request(card):
	tab, library = rooms_card(card)
	before = list(library.asked)
	choose(tab, 6)
	assert names(tab) == ['13', '12']
	assert '스터디룸 02' in text(tab, '.lib-rooms .lib-quiet')
	choose(tab, 2)
	assert names(tab) == ['02', '06']
	click(tab, '.lib-hours [data-hours="3"]')
	assert names(tab) == ['02', '06']
	assert listed(tab)[0]['free'] == ['14:00–18:00']
	assert '3시간' in headline_of(tab)
	assert asked(library) == [op for op in before if op not in ('progress', 'status')]


def test_when_nothing_fits_the_nearest_thing_that_would_is_offered(card):
	tab, library = rooms_card(
		card, rooms={0: study([room(2, ('14:00', '15:30'))]), 1: study([room(2, ('10:00', '13:00'))], day=1)}
	)
	click(tab, '.lib-hours [data-hours="3"]')
	assert headline_of(tab).endswith('방이 없어요.')
	assert text(tab, '.lib-instead') == '1시간으로 보기'
	click(tab, '.lib-instead')
	assert names(tab) == ['02'] and tab.js('document.querySelector(".lib-hours [aria-pressed=true]").dataset.hours') == '1'
	# Nobody holds eight, so the next day would not help. The largest number that a room does take is offered.
	choose(tab, 8)
	assert '8명이 쓸 수 있는 스터디룸은 없어요.' in text(tab, '.lib-none')
	assert text(tab, '.lib-instead') == '4명으로 보기'
	click(tab, '.lib-instead')
	assert names(tab) == ['02']


def test_when_the_day_has_no_time_left_the_next_day_is_read(card):
	tab, library = rooms_card(card, rooms={0: study([room(2)]), 1: study([room(2, ('10:00', '13:00'))], day=1)})
	assert text(tab, '.lib-instead') == f'{written(1, "ko")} 확인해 보기'
	click(tab, '.lib-instead')
	wait_for(tab, '!!document.querySelector(".lib-room-list li")')
	assert library.bodies[-1] == library.bodies[-1] | {'action': 'rooms', 'day': on(1).isoformat()}
	assert listed(tab)[0]['link'] == f'{ROOMS}/2/{on(1).isoformat()}'


def test_another_day_is_read_again_and_keeps_the_focus_and_the_choices(card):
	tab, library = rooms_card(card, rooms={0: study(), 3: study([room(6, ('10:00', '12:00'))], day=3)})
	click(tab, '.lib-hours [data-hours="2"]')
	library.hold = 'rooms'
	chip = f'.lib-days [data-day="{on(3).isoformat()}"]'
	tab.js(f'document.querySelector({json.dumps(chip)}).focus()')
	click(tab, chip)
	wait_for(tab, '!!document.querySelector(".lib-rooms .record-busy")')
	# The earlier day's rooms do not stand under the new day.
	assert listed(tab) == []
	assert tab.js(f'document.querySelector({json.dumps(chip)}).getAttribute("aria-pressed")') == 'true'
	library.hold = None
	wait_for(tab, '!!document.querySelector(".lib-room-list li")')
	assert [body['day'] for body in library.bodies if body.get('action') == 'rooms'] == [on(3).isoformat()]
	assert tab.js(f'document.activeElement === document.querySelector({json.dumps(chip)})')
	assert names(tab) == ['06'] and headline_of(tab).startswith(f'{written(3, "ko")}, 4명이 2시간')


def test_a_day_that_could_not_be_read_shows_no_rooms(card):
	tab, library = rooms_card(card, rooms={0: study()})
	click(tab, f'.lib-days [data-day="{on(2).isoformat()}"]')
	visible(tab, '이 날은 읽지 못했어요')
	assert listed(tab) == [] and '없어요.' not in text(tab, '.lib-rooms')
	library.rooms[2] = study([room(6, ('10:00', '12:00'))], day=2)
	wait_for(tab, '!document.querySelector("#library-refresh").disabled')
	click(tab, '#library-refresh')
	wait_for(tab, '!!document.querySelector(".lib-room-list li")')
	assert names(tab) == ['06']


def test_each_tab_is_read_when_it_is_opened_and_switching_does_not_jump(card):
	tab, library = card()
	sign_in(tab)
	top = 'document.querySelector(".lib-tabs").getBoundingClientRect().top'
	wait_for(tab, 'document.querySelector(".lib-board").getAnimations({subtree: true}).every(a => a.playState === "finished")')
	library.hold = 'rooms'
	tab.js('document.querySelector(".lib-tabs [data-tab=rooms]").focus()')
	before = tab.js(top)
	click(tab, '.lib-tabs [data-tab=rooms]')
	wait_for(tab, '!!document.querySelector(".lib-rooms .record-busy")')
	assert abs(tab.js(top) - before) < 1
	# A second press while it reads changes nothing.
	click(tab, '.lib-tabs [data-tab=loans]')
	assert tab.js('document.querySelector(".lib-tabs [aria-pressed=true]").dataset.tab') == 'rooms'
	library.hold = None
	wait_for(tab, '!!document.querySelector(".lib-room-list li")')
	assert tab.js('document.activeElement.dataset.tab') == 'rooms' and abs(tab.js(top) - before) < 1
	assert not tab.js('document.querySelector("#lib-loans")')
	library.hold = 'loans'
	click(tab, '.lib-tabs [data-tab=loans]')
	# What was read before stays while it is read again.
	assert tab.js('!!document.querySelector("#lib-loans li")') and not tab.js('document.querySelector(".lib-rooms")')
	library.hold = None
	wait_for(tab, '!document.querySelector(".record-busy")')
	assert [op for op in asked(library) if op in ('loans', 'rooms')] == ['rooms', 'loans']
	assert tab.js('document.querySelectorAll("#library-refresh").length') == 1


def test_my_bookings_come_first_and_link_to_the_library(card):
	booking = {'room': '스터디룸 06', 'day': on(2).isoformat(), 'first': '23:00', 'last': '25:00', 'state': '예약'}
	tab, _ = rooms_card(card, rooms={0: study(mine=[booking])})
	assert f'{written(2, "ko")} 23:00–다음 날 01:00 · 예약' in text(tab, '#lib-mine')
	assert tab.js('document.querySelector("#lib-mine > a").href') == BOOKINGS
	assert tab.js('!!(document.querySelector("#lib-mine").compareDocumentPosition(document.querySelector(".lib-days")) & 4)')


def test_what_could_not_be_read_about_rooms_is_said(card):
	tab, library = rooms_card(card, rooms={0: study(mine=None, whole=False, missed=None)})
	assert '내 예약은 읽지 못했어요' in text(tab, '#lib-mine')
	assert '읽지 못한 방이 있어요' in text(tab, '.lib-rooms')
	assert headline_of(tab).startswith('읽은 것만 보면, ')
	assert '안 간 횟수' not in text(tab, '.lib-rooms .lib-how')


def test_the_number_of_people_stops_at_the_smallest_and_the_largest_room(card):
	tab, library = rooms_card(card)
	before = len(asked(library))
	marked = '[...document.querySelectorAll("#lib-people button")].map(b => b.getAttribute("aria-disabled"))'
	for people, ends in ((2, ['true', 'false']), (8, ['false', 'true'])):
		choose(tab, people)
		click(tab, f'#lib-people [data-by="{-1 if people == 2 else 1}"]')
		assert text(tab, '#lib-people output') == f'{people}명'
		assert tab.js(marked) == ends
	assert len(asked(library)) == before


def test_a_first_reading_of_rooms_that_fails_shows_no_list(card):
	tab, library = card(offered='study_rooms')
	library.unread = True
	click(tab, '#record-connect')
	visible(tab, '스터디룸을 읽지 못했어요')
	assert tab.js('document.querySelector(".lib-rooms a").href') == ROOMS
	library.unread = False
	click(tab, '#library-refresh')
	wait_for(tab, '!!document.querySelector(".lib-room-list li")')


@pytest.mark.parametrize('language', ['ko', 'en'])
def test_the_rooms_fit_a_narrow_phone(card, language):
	long = '아주긴방이름' * 12 + ' A very long study room name'
	rows_ = [room(2, ('09:00', '10:00'), ('11:00', '13:00'), ('23:00', '25:00'), name=long), room(8, why=long)]
	booking = {'room': long, 'day': on(2).isoformat(), 'first': '23:00', 'last': '25:00', 'state': '예약'}
	tab, _ = rooms_card(card, language, width=320, rooms={0: study(rows_, mine=[booking])})
	wide = """[...document.querySelectorAll('#portal-session, #portal-session *')]
		.filter(node => node.getBoundingClientRect().right > innerWidth + 0.5 || node.scrollWidth > node.clientWidth + 1 && node.clientWidth)
		.map(node => node.tagName + '.' + node.className)"""
	assert tab.js(wide) == []
	assert tab.js('document.documentElement.scrollWidth <= innerWidth')


@pytest.mark.parametrize(
	'language, heading, deny',
	[('ko', '도서관 이용 정보에 접근할까요?', '거절'), ('en', 'Allow access to your library account?', 'Deny')],
)
def test_library_permission_fits_a_phone_and_deny_never_starts_sign_in(card, language, heading, deny):
	tab, library = card(language, width=320)
	visible(tab, heading)
	assert text(tab, 'bufs-permission [data-action=deny]') == deny
	assert tab.js("""(() => {
		const panel = document.querySelector('bufs-permission');
		const buttons = [...panel.querySelectorAll('button')];
		return panel.scrollWidth <= panel.clientWidth && buttons.length === 2
			&& buttons.every(button => button.offsetHeight >= 44 && button.getBoundingClientRect().right <= innerWidth)
			&& panel.querySelector('[data-slot=duration]').innerText.includes('15');
	})()""")
	click(tab, 'bufs-permission [data-action=deny]')
	wait_for(tab, "document.querySelector('#portal-session').hidden")
	assert library.asked == []
