"""What a student sees of the amount for the day, and when it is used up. The page is real, the answers are made up and nothing is paid."""

import asyncio
import json
import threading
from datetime import datetime, timedelta
from queue import SimpleQueue

import pytest

from app import main
from app.core import spending
from app.core.clock import KST
from app.core.misuse import REFUSALS
from app.core.spending import DailyLimits, payer
from app.features.notices import routes as notices_routes
from tests.support.chat_page import answers, click, draft, in_the_chat, language, seed, serve_app, submit, visible, wait_for
from tests.support.chrome import another_tab
from tests.support.eclass import Model
from tests.support.portal import Local

pytestmark = pytest.mark.browser

USED_UP = {
	('ko', 'student'): '오늘 물어볼 수 있는 만큼 모두 물어보셨어요. 자정이 지나면 다시 물어볼 수 있어요.',
	('ko', 'everyone'): '오늘은 다른 학생들과 함께 쓰는 질문 한도를 모두 썼어요. 자정이 지나면 다시 물어볼 수 있어요.',
	('en', 'student'): 'You’ve asked as much as you can today. You can ask again after midnight, Korean time.',
	('en', 'everyone'): 'Today’s questions for all students together are used up. You can ask again after midnight, Korean time.',
}


@pytest.fixture
def page(chrome, tmp_path, monkeypatch):
	"""The home screen. The first answer waits for a card to offer, and it is the last one that the amount of the day pays."""
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	offers = SimpleQueue()

	async def driver(question, steps, emit):
		offer = await asyncio.to_thread(offers.get)
		app.state.spending.limits = DailyLimits(student=0)
		return {'type': 'done', 'success': True, 'offer': offer, 'portal_only': True, 'answer': 'A made-up answer.'}

	app = main.build_app(database=tmp_path / 'web.db', driver=driver, private_interpreter=Local(), portal_demo=True)
	app.state.keepers = ()
	with serve_app(app) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		yield tab, app, offers
		tab.goto('about:blank')


def test_a_refused_question_stays_in_the_field_with_the_time_to_come_back(page):
	tab, app, _ = page
	for whose in ('student', 'everyone'):
		app.state.spending.limits = DailyLimits(**{whose: 0})
		language(tab, 'ko')
		submit(tab, 'When is the fee due?')
		wait_for(tab, f'document.querySelector("#message-status").innerText.trim() === "{USED_UP["ko", whose]}"')
		language(tab, 'en')
		wait_for(tab, f'document.querySelector("#message-status").innerText.trim() === "{USED_UP["en", whose]}"')
		assert draft(tab) == 'When is the fee due?' and tab.js('location.pathname') == '/'


def test_a_question_whose_turn_comes_too_late_says_so_in_its_chat(page):
	tab, _, offers = page
	opened = 'location.pathname.startsWith("/t/")'
	language(tab, 'ko')
	submit(tab, 'The first question')
	wait_for(tab, opened)
	with another_tab(tab, tab.js('location.origin') + '/') as other:
		wait_for(other, '!!document.querySelector("#ask-text")')
		submit(other, 'The question that waits')
		wait_for(other, opened)
		offers.put('eclass')
		in_the_chat(other, USED_UP['ko', 'student'])
		language(other, 'en')
		in_the_chat(other, USED_UP['en', 'student'])
		other.goto(other.js('location.href'))
		in_the_chat(other, USED_UP['en', 'student'])


def test_the_student_portal_card_says_the_same_and_keeps_the_words(page):
	tab, _, offers = page
	offers.put('student_records')
	language(tab, 'ko')
	submit(tab, '내 학점 알려줘')
	visible(tab, USED_UP['ko', 'student'])
	assert draft(tab) == '내 학점 알려줘' and not tab.js('!!document.querySelector("#record-retry")')


def test_the_e_class_card_shows_its_dates_and_refuses_only_the_question(page):
	tab, _, offers = page
	offers.put('eclass')
	language(tab, 'ko')
	submit(tab, '이번 주에 뭐부터 해야 해?')
	wait_for(tab, '!!document.querySelector("#record-connect")')
	click(tab, '#record-connect')
	visible(tab, 'e-Class 한눈에 보기')
	visible(tab, USED_UP['ko', 'student'])
	assert draft(tab) == '이번 주에 뭐부터 해야 해?' and not tab.js('!!document.querySelector("#record-retry")')
	assert tab.js('document.querySelectorAll(".eclass-board .eclass-row").length') > 3


CARD, ESSAY = 'What is due this week?', 'Write my essay about whales'
FULL = {'ko': '오늘 약 6번 더 물어볼 수 있어요.', 'en': 'About 6 more questions today.'}
HALF = {'ko': '오늘 약 3번 더 물어볼 수 있어요.', 'en': 'About 3 more questions today.'}
LAST = {'ko': '오늘 약 1번 더 물어볼 수 있어요.', 'en': 'About 1 more question today.'}
NONE = {'ko': '오늘 한도를 모두 썼어요. 자정에 다시 채워져요.', 'en': 'You’re out of questions until midnight, Korean time.'}
TOGETHER = {'ko': '오늘 학생 모두 합쳐 약 2번 남았어요.', 'en': 'About 2 questions left today for all students.'}
NONE_TOGETHER = {
	'ko': '오늘 함께 쓰는 한도를 모두 썼어요. 자정에 다시 채워져요.',
	'en': 'All students are out of questions until midnight, Korean time.',
}
BAR = 'document.querySelector("#daily-limit")'
# How much of the bar is filled, in percent, and its colour.
FILLED = """(() => {
	const [whole, filled] = ['.daily-bar', '.daily-bar > span'].map((part) => document.querySelector(part).getBoundingClientRect());
	return Math.round(100 * (filled.right - whole.left) / whole.width);
})()"""
COLOUR = 'getComputedStyle(document.querySelector(".daily-bar > span")).backgroundColor'


@pytest.fixture
def counted(chrome, tmp_path, monkeypatch):
	"""The home screen of a student who can spend one dollar a day. `costs` holds what the next requests to the AI cost. Each question
	counts one cent more by itself. One question opens the card of e-Class, and one blocks the student."""
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	costs = []

	def pay():
		payer().pay(costs.pop(0) if costs else 0)

	class Paid(Model):
		async def structured(self, messages, schema, **options):
			pay()
			return await super().structured(messages, schema, **options)

	async def driver(question, steps, emit):
		await asyncio.to_thread(app.state.may_answer.wait, 30)
		pay()
		if question.text == ESSAY:
			misuse, student = app.state.misuse, payer().owner
			for _ in range(REFUSALS):
				misuse.warned(student, misuse.refused(student, misuse.clock(), 'code'))
		card = {'offer': 'eclass', 'portal_only': True} if question.text == CARD else {}
		return {'type': 'done', 'success': True, 'answer': 'A made-up answer.'} | card

	limits = DailyLimits(student=1, everyone=5)
	app = main.build_app(
		database=tmp_path / 'web.db', driver=driver, private_interpreter=Paid(), portal_demo=True, daily_limits=limits
	)
	app.state.keepers = ()
	app.state.may_answer = threading.Event()
	app.state.may_answer.set()
	with serve_app(app) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		yield tab, app, costs
		app.state.may_answer.set()
		tab.send('Emulation.clearDeviceMetricsOverride')
		tab.goto('about:blank')


def shows(tab, words, percent):
	wait_for(tab, f'{BAR}.checkVisibility() && {BAR}.innerText.trim() === {json.dumps(words)}')
	wait_for(tab, f'{FILLED} === {percent}')


def look_again(tab):
	"""The page asks again, as when the student comes back to it."""
	tab.js('document.dispatchEvent(new Event("visibilitychange"))')


def open_again(tab):
	tab.js('window.old = true')
	tab.goto(tab.js('location.origin') + '/', '!window.old && !!document.querySelector("#ask-text")')


def test_the_bar_goes_down_with_each_answer_and_warns_before_the_end(counted):
	tab, app, costs = counted
	language(tab, 'ko')
	shows(tab, FULL['ko'], 100)
	assert 'daily-left' in tab.js('document.querySelector("#ask-text").getAttribute("aria-describedby")').split()
	usual = tab.js(COLOUR)
	costs += [0.49, 0.25, 0.3]
	# The page follows the first answer to its end. The others are there before it can.
	app.state.may_answer.clear()
	submit(tab, 'The first question')
	wait_for(tab, '!!document.querySelector(".dock > .wait:not([hidden])")')
	app.state.may_answer.set()
	shows(tab, HALF['ko'], 50)
	assert tab.js(COLOUR) == usual
	submit(tab, 'The second question')
	shows(tab, LAST['ko'], 24)
	wait_for(tab, f'{COLOUR} !== "{usual}"')
	language(tab, 'en')
	shows(tab, LAST['en'], 24)
	submit(tab, 'The last question')
	answers(tab, 3)
	shows(tab, NONE['en'], 0)

	# A page that is opened again knows it without asking, and the home screen shows it too.
	open_again(tab)
	shows(tab, NONE['en'], 0)
	language(tab, 'ko')
	shows(tab, NONE['ko'], 0)
	assert tab.js('performance.getEntriesByName(location.origin + "/api/daily-limit").length') == 0


def test_the_bar_goes_down_together_with_the_box_when_a_question_leaves_the_home_screen(counted):
	tab, *_ = counted
	language(tab, 'en')
	shows(tab, FULL['en'], 100)
	tab.js("""(() => {
		const [box, bar] = ['#ask', '#daily-limit'].map((part) => document.querySelector(part));
		window.seen = [];
		const look = () => {
			const end = box.getBoundingClientRect().bottom;
			window.seen.push([Math.round(end), Math.round(bar.getBoundingClientRect().top - end)]);
			requestAnimationFrame(look);
		};
		look();
	})()""")
	submit(tab, 'A question')
	answers(tab, 1)
	places = tab.js('window.seen')
	assert max(place for place, _ in places) - min(place for place, _ in places) > 50, 'the box moves down'
	assert max(away for _, away in places) - min(away for _, away in places) <= 1, places


def test_the_bar_says_when_all_students_share_what_is_left(counted):
	tab, app, costs = counted
	app.state.spending.limits = DailyLimits(student=1, everyone=0.5)
	costs += [0.09, 0.39]
	for words, percent in ((TOGETHER, 80), (NONE_TOGETHER, 0)):
		submit(tab, 'A question')
		for lang in ('ko', 'en'):
			language(tab, lang)
			shows(tab, words[lang], percent)


def test_the_bar_fills_up_by_itself_at_midnight_in_korea(counted, monkeypatch):
	tab, _, costs = counted
	now = [datetime(2027, 3, 2, 23, 59, 58, tzinfo=KST)]
	monkeypatch.setattr(spending, 'seoul_now', lambda: now[0])
	language(tab, 'en')
	costs.append(1)
	submit(tab, 'The last question of the day')
	shows(tab, NONE['en'], 0)
	now[0] += timedelta(seconds=2)
	shows(tab, FULL['en'], 100)


def test_a_student_who_comes_back_to_a_tab_sees_what_another_one_has_spent(counted):
	tab, _, costs = counted
	language(tab, 'en')
	shows(tab, FULL['en'], 100)
	with another_tab(tab, tab.js('location.href')) as other:
		wait_for(other, '!!document.querySelector("#ask-text")')
		costs.append(0.49)
		submit(other, 'A question')
		shows(other, HALF['en'], 50)
		tab.send('Page.bringToFront')
		shows(tab, HALF['en'], 50)


def test_the_next_chat_brings_the_bar_up_to_date_although_the_page_is_not_loaded_again(counted):
	tab, _, costs = counted
	language(tab, 'en')
	shows(tab, FULL['en'], 100)
	costs += [0.49, 0.25]
	seed(tab, 'A question on another device')
	tab.js("window.same = true; document.querySelector('#recent-disclosure').open = true")
	wait_for(tab, 'document.querySelectorAll("#recent-list a").length === 1')
	click(tab, '#recent-list a')
	answers(tab, 1)
	shows(tab, HALF['en'], 50)
	seed(tab, 'One more')
	click(tab, '#new-chat')
	wait_for(tab, 'location.pathname === "/"')
	shows(tab, LAST['en'], 24)
	assert tab.js('window.same'), 'the page is still the same one'


def test_a_refused_question_empties_the_bar_when_others_were_faster(counted):
	tab, app, _ = counted
	language(tab, 'en')
	shows(tab, FULL['en'], 100)
	app.state.spending.limits = DailyLimits(student=1, everyone=0)
	submit(tab, 'When is the fee due?')
	shows(tab, NONE_TOGETHER['en'], 0)
	assert draft(tab) == 'When is the fee due?'


def test_the_bar_goes_down_when_a_private_card_asks_the_ai(counted):
	tab, _, costs = counted
	language(tab, 'en')
	submit(tab, CARD)
	wait_for(tab, '!!document.querySelector("#record-connect")')
	shows(tab, FULL['en'], 99)
	costs.append(0.48)
	click(tab, '#record-connect')
	wait_for(tab, '!!document.querySelector("#portal-session .eclass-board .eclass-row")')
	wait_for(tab, f'{BAR}.innerText.trim() === {json.dumps(HALF["en"])}')


def test_a_server_without_an_amount_has_no_bar(page):
	tab, *_ = page
	assert not tab.js(f'{BAR}.checkVisibility()')


def test_a_blocked_student_has_no_bar(counted):
	tab, *_ = counted
	language(tab, 'en')
	shows(tab, FULL['en'], 100)
	submit(tab, ESSAY)
	answers(tab, 1)
	open_again(tab)
	wait_for(tab, 'document.querySelector("#ask-text").readOnly')
	assert not tab.js(f'{BAR}.checkVisibility()')


def test_the_bar_fits_on_every_screen_and_no_answer_ends_behind_the_box(counted):
	tab, app, _ = counted

	def screen(width, height):
		tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=width < 600)
		# The menu folds with the first picture in the new size. A page at rest can need seconds for that picture on a busy computer.
		tab.js('new Promise((drawn) => requestAnimationFrame(() => requestAnimationFrame(drawn)))')

	def on_every_screen(check):
		for width, height in ((320, 568), (390, 844), (768, 1024), (1366, 768)):
			screen(width, height)
			for everyone, words in ((0.4, TOGETHER), (0, NONE_TOGETHER)):
				app.state.spending.limits = DailyLimits(student=1, everyone=everyone)
				look_again(tab)
				for lang in ('ko', 'en'):
					language(tab, lang)
					wait_for(tab, f'{BAR}.innerText.trim() === {json.dumps(words[lang])}')
					assert tab.js('document.documentElement.scrollWidth <= innerWidth'), (width, lang)
					assert tab.js(check), (width, lang, everyone)
		app.state.spending.limits = DailyLimits(student=1, everyone=5)

	on_every_screen(f'{BAR}.getBoundingClientRect().bottom <= innerHeight')
	screen(390, 844)
	language(tab, 'ko')
	assert tab.js('document.querySelector(".examples li:last-child button").getBoundingClientRect().bottom <= innerHeight')

	# What the keyboard or the page scrolls into view stops above the box. It is highest while a search runs.
	above = 'parseFloat(getComputedStyle(document.documentElement).scrollPaddingBottom) >= document.querySelector("#dock").offsetHeight'
	app.state.may_answer.clear()
	submit(tab, 'A question')
	wait_for(tab, '!!document.querySelector(".dock > .wait:not([hidden])")')
	on_every_screen(above)
	app.state.may_answer.set()
	answers(tab, 1)
	on_every_screen(above)
