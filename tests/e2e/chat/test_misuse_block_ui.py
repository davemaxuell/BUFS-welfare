"""What a student sees when three requests were refused. The page is real, the answers are made up and nothing is paid."""

import asyncio
import math
import threading
import time
from datetime import datetime

import pytest
from starlette.exceptions import HTTPException

from app import main
from app.core.misuse import DAY, REFUSALS
from app.features.notices import routes as notices_routes
from tests.support.chat_page import (
	all_ended,
	answers,
	click,
	draft,
	in_the_chat,
	language,
	seed,
	serve_app,
	submit,
	visible,
	wait_for,
)
from tests.support.portal import Local
from tests.support.research import GOAL

pytestmark = pytest.mark.browser

FIRST = {
	'ko': '이런 요청이 24시간 안에 세 번 있으면 24시간 동안 새 질문을 할 수 없어요.',
	'en': 'After three requests like this within 24 hours, you can’t ask anything new for 24 hours.',
}
SECOND = {
	'ko': '두 번째예요. 한 번 더 있으면 24시간 동안 새 질문을 할 수 없어요.',
	'en': 'That was the second one. After one more, you can’t ask anything new for 24 hours.',
}
ESSAY, CREDITS, FEE = 'Write my essay about whales', 'How many credits do I have?', 'When is the fee due?'


@pytest.fixture
def page(chrome, tmp_path, monkeypatch):
	"""The home screen. A request for an essay is refused, and a question about credits opens the card while a block begins."""
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome

	async def driver(question, steps, emit):
		await asyncio.to_thread(app.state.may_answer.wait)
		if question.text == ESSAY:
			return {
				'type': 'done',
				'success': True,
				'answer': 'I can’t help.',
				'decision': 'refuse',
				'reason': 'personal_writing',
			}
		if question.text == CREDITS:
			(student,) = app.state.runs.store.db.execute('SELECT DISTINCT owner FROM turns').fetchone()
			for _ in range(REFUSALS):
				app.state.misuse.warned(student, app.state.misuse.refused(student, time.time(), 'code'))
			return {'type': 'done', 'success': True, 'offer': 'student_records', 'portal_only': True, 'answer': 'Report.'}
		emit(GOAL.model_copy(update={'profile_missing': ['entry_year']}))
		return {'type': 'done', 'success': True, 'answer': 'On 26 February.'}

	app = main.build_app(database=tmp_path / 'web.db', driver=driver, private_interpreter=Local(), portal_demo=True)
	app.state.keepers = ()
	app.state.may_answer = threading.Event()
	app.state.may_answer.set()
	with serve_app(app) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		yield tab, app
		app.state.may_answer.set()
		tab.goto('about:blank')


def closed(lang, until):
	"""What the page says until this time. A minute that has begun counts as a whole one, so the time never comes too early. On the
	last day of a year the block ends in the next one, and the page names that year."""
	at = datetime.fromtimestamp(math.ceil(until / 60) * 60)
	other_year = at.year != datetime.now().year
	clock = f'{at.hour % 12 or 12}:{at:%M}'
	if lang == 'ko':
		year = f'{at.year}년 ' if other_year else ''
		when = f'{year}{at.month}월 {at.day}일 {"오전" if at.hour < 12 else "오후"} {clock}'
		return f'도와드릴 수 없는 요청이 세 번 있었어요. {when}부터 다시 물어볼 수 있어요. 공지, 학사일정, 지난 대화는 지금도 볼 수 있어요.'
	year = f', {at.year}' if other_year else ''
	when = f'{at:%b} {at.day}{year} at {clock} {"AM" if at.hour < 12 else "PM"}'
	return (
		f'There were three requests I can’t help with. You can ask again from {when}. '
		'Notices, the calendar and your chats are still open.'
	)


def refused_elsewhere(tab, times=REFUSALS):
	"""Refusals that this page has not heard of. Each request goes out after the answer before it was opened. Returns the address of
	the last chat."""
	for _ in range(times):
		chat = seed(tab, ESSAY)
		assert tab.js(f'fetch("/api/messages/{chat["message_id"]}").then((response) => response.status)') == 200
	return tab.js('location.origin') + chat['url']


def load(tab, url, ready):
	"""Opens this address, also when it is the one that is open."""
	tab.js('window.old = true')
	tab.goto(url, f'!window.old && {ready}')


NOTE = '!!document.querySelector(".answer .run-note")'
BOX = (
	'document.querySelector("#ask-text").readOnly && document.querySelector("#ask button[type=submit]").disabled'
	' && document.querySelector("#thorough-switch").disabled'
)
SAYS = 'document.querySelector("#message-status").innerText.trim()'
SILENT = 'document.querySelector("#message-status").hidden'


def test_both_warnings_come_before_the_box_closes_until_the_time_that_it_names(page):
	tab, app = page
	language(tab, 'ko')
	for number, warning in enumerate((FIRST, SECOND), 1):
		submit(tab, ESSAY)
		answers(tab, number)
		in_the_chat(tab, warning['ko'])
		assert tab.js(SILENT) and not tab.js('document.querySelector("#ask-text").readOnly')
	app.state.may_answer.clear()
	submit(tab, ESSAY)
	wait_for(tab, '!document.querySelector("#wait").hidden')
	app.state.may_answer.set()
	answers(tab, REFUSALS)
	until = tab.js('state.turns.at(-1).result.raw.until')
	assert abs(until - time.time() - DAY) < 60

	def shut(lang):
		wait_for(tab, f'{BOX} && {SAYS} === "{closed(lang, until)}"')

	shut('ko')
	in_the_chat(tab, closed('ko', until))
	assert tab.js('[...document.querySelectorAll(".answer-again")].at(-1).disabled')
	language(tab, 'en')
	shut('en')
	for warning in (FIRST['en'], SECOND['en'], closed('en', until)):
		in_the_chat(tab, warning)
	load(tab, tab.js('location.href'), NOTE)
	shut('en')
	tab.goto(tab.js('location.origin') + '/', '!!document.querySelector("#ask-text")')
	shut('en')
	assert tab.js('[...document.querySelectorAll("[data-example]")].every((example) => example.disabled)')


def test_the_box_closes_also_when_the_third_answer_is_there_before_the_page_asks_for_it(page):
	tab, _ = page
	language(tab, 'en')
	refused_elsewhere(tab, REFUSALS - 1)
	tab.js("""(() => {
		const soon = window.fetch;
		window.fetch = async (url, ...rest) => {
			if (String(url).startsWith('/api/messages/')) await new Promise((resolve) => setTimeout(resolve, 500));
			return soon(url, ...rest);
		};
	})()""")
	submit(tab, ESSAY)
	wait_for(tab, f'{BOX} && {SAYS}.startsWith("There were three requests")')


def test_the_box_closes_also_when_another_tab_sent_the_third_request(page):
	tab, _ = page
	language(tab, 'en')
	chat = refused_elsewhere(tab, REFUSALS - 1)
	load(tab, chat, NOTE)
	assert tab.js(SILENT) and not tab.js('document.querySelector("#ask-text").readOnly')
	seed(tab, ESSAY, chat.rsplit('/', 1)[1])
	submit(tab, FEE)
	wait_for(tab, f'state.turns.length === 2 && {BOX} && {SAYS}.startsWith("There were three requests")')
	assert draft(tab) == FEE


def test_a_page_that_hears_of_the_block_late_keeps_the_words_and_opens_by_itself(page):
	tab, app = page
	language(tab, 'en')
	# As if the third refusal was almost a day ago.
	app.state.misuse.clock = lambda: time.time() - DAY + 6
	refused_elsewhere(tab)
	submit(tab, FEE)
	wait_for(tab, f'{BOX} && {SAYS}.startsWith("There were three requests")')
	assert draft(tab) == FEE and tab.js('location.pathname') == '/'
	wait_for(tab, f'!({BOX}) && {SILENT}')
	assert draft(tab) == FEE and not tab.js('document.querySelector("[data-example]").disabled')
	app.state.misuse.clock = time.time
	click(tab, '#ask button[type=submit]')
	wait_for(tab, 'document.querySelector(".answer")?.innerText.includes("On 26 February.")')


def test_a_card_says_it_too_and_the_chat_box_is_closed_once_the_card_is_gone(page):
	tab, _ = page
	language(tab, 'ko')
	submit(tab, CREDITS)
	visible(tab, '도와드릴 수 없는 요청이 세 번 있었어요.')
	assert draft(tab) == CREDITS and not tab.js('!!document.querySelector("#record-retry")')
	click(tab, '#my-close')
	wait_for(tab, f'{BOX} && {SAYS}.startsWith("도와드릴 수 없는 요청이 세 번 있었어요.")')


def pages_that_follow(runs):
	"""Who waits for an answer right now. A warning counts as given once the server sends the answer to one of them."""
	following, events = [], runs.events

	async def followed(*which):
		following.append(which)
		try:
			async for line in events(*which):
				yield line
		finally:
			following.remove(which)

	runs.events = followed
	return following


def until(truth):
	deadline = time.monotonic() + 10
	while not truth():
		assert time.monotonic() < deadline
		time.sleep(0.05)


def test_a_student_who_goes_on_before_the_answer_is_there_is_not_blocked_unwarned(page):
	tab, app = page
	language(tab, 'en')
	following = pages_that_follow(app.state.runs)
	for _ in range(REFUSALS + 1):
		app.state.may_answer.clear()
		submit(tab, ESSAY)
		wait_for(tab, 'location.pathname.startsWith("/t/") && !document.querySelector("#wait").hidden')
		until(lambda: following)
		chat = tab.js('location.href')
		click(tab, '#new-question')
		wait_for(tab, 'location.pathname === "/" && document.readyState === "complete"')
		until(lambda: not following)  # the server knows that the student has gone
		app.state.may_answer.set()
		all_ended(tab)
	load(tab, chat, NOTE)
	in_the_chat(tab, FIRST['en'])


def test_an_old_chat_that_does_not_load_can_be_tried_again_during_a_block(page):
	tab, app = page
	language(tab, 'en')
	old = tab.js('location.origin') + seed(tab, FEE)['url']
	refused_elsewhere(tab)
	store = app.state.runs.store
	snapshot = store.snapshot

	def broken(*_):
		raise HTTPException(503)

	store.snapshot = broken
	load(tab, old, f'{SAYS}.startsWith("Could not reach the server.")')
	assert tab.js('document.querySelector("#retry").checkVisibility()')
	store.snapshot = snapshot
	click(tab, '#retry')
	wait_for(tab, f'{BOX} && {SAYS}.startsWith("There were three requests")')
	assert 'On 26 February.' in tab.js('document.querySelector(".answer").innerText')
	wait_for(tab, '!!document.querySelector(".answer-tell")?.checkVisibility()')
	asks_again = '[...document.querySelectorAll(".answer-again, .answer-tell button, .answer-tell input")]'
	assert tab.js(f'{asks_again}.length > 1 && {asks_again}.every((control) => control.disabled)')


def test_the_chat_of_the_third_refusal_opens_when_the_server_blocks_nobody_any_more(page):
	tab, app = page
	language(tab, 'en')
	chat = refused_elsewhere(tab)
	load(tab, chat, NOTE)
	wait_for(tab, f'{BOX} && {SAYS}.startsWith("There were three requests")')
	app.state.misuse.blocks = False  # as with `start.bat`
	load(tab, chat, NOTE)
	assert tab.js(SILENT) and not tab.js('document.querySelector("#ask-text").readOnly')
	assert not tab.js('document.querySelector(".answer-again").disabled')
