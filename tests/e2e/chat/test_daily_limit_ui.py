"""What a student sees when the amount for the day is used up. The page is real, the answers are made up and nothing is paid."""

import asyncio
from queue import SimpleQueue

import pytest

from app import main
from app.core.spending import DailyLimits
from app.features.notices import routes as notices_routes
from tests.support.chat_page import click, serve_app, submit, visible, wait_for
from tests.support.chrome import another_tab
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


def language(tab, name):
	click(tab, f'[data-lang={name}]')
	wait_for(tab, f'document.documentElement.lang === "{name}"')


def in_the_chat(tab, text):
	wait_for(tab, f'[...document.querySelectorAll(".answer .run-note")].some((note) => note.innerText === "{text}")')


def draft(tab):
	return tab.js('document.querySelector("#ask-text").value')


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
