"""What a student sees when three requests were refused. The page is real, the answers are made up and nothing is paid."""

import math
import time
from datetime import datetime

import pytest

from app import main
from app.core.misuse import DAY, REFUSALS
from app.features.notices import routes as notices_routes
from tests.support.chat_page import answers, click, draft, in_the_chat, language, seed, serve_app, submit, visible, wait_for
from tests.support.portal import Local

pytestmark = pytest.mark.browser

FIRST = {
	'ko': '이런 요청이 24시간 안에 세 번 있으면 24시간 동안 새 질문을 할 수 없어요.',
	'en': 'After three requests like this within 24 hours, you can’t ask anything new for 24 hours.',
}
SECOND = {
	'ko': '두 번째예요. 한 번 더 있으면 24시간 동안 새 질문을 할 수 없어요. '
	'학교생활에 필요한 질문이라면 어떤 점에서 필요한지 함께 적어 주세요.',
	'en': 'That was the second one. After one more, you can’t ask anything new for 24 hours. '
	'If you need this for your life at BUFS, tell me how and I can help.',
}
ESSAY, CREDITS, FEE = 'Write my essay about whales', 'How many credits do I have?', 'When is the fee due?'


@pytest.fixture
def page(chrome, tmp_path, monkeypatch):
	"""The home screen. A request for an essay is refused, and a question about credits opens the card while a block begins."""
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome

	async def driver(question, steps, emit):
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
				app.state.misuse.refused(student, time.time(), 'code')
			return {'type': 'done', 'success': True, 'offer': 'student_records', 'portal_only': True, 'answer': 'Report.'}
		return {'type': 'done', 'success': True, 'answer': 'On 26 February.'}

	app = main.build_app(database=tmp_path / 'web.db', driver=driver, private_interpreter=Local(), portal_demo=True)
	app.state.keepers = ()
	with serve_app(app) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		yield tab, app
		tab.goto('about:blank')


def closed(lang, until):
	"""What the page says until this time. A minute that has begun counts as a whole one, so the time never comes too early."""
	at = datetime.fromtimestamp(math.ceil(until / 60) * 60)
	clock = f'{at.hour % 12 or 12}:{at:%M}'
	if lang == 'ko':
		when = f'{at.month}월 {at.day}일 {"오전" if at.hour < 12 else "오후"} {clock}'
		return f'도와드릴 수 없는 요청이 세 번 있었어요. {when}부터 다시 물어볼 수 있어요. 공지, 학사일정, 지난 대화는 지금도 볼 수 있어요.'
	when = f'{at:%b} {at.day} at {clock} {"AM" if at.hour < 12 else "PM"}'
	return (
		f'There were three requests I can’t help with. You can ask again from {when}. '
		'Notices, the calendar and your chats are still open.'
	)


BOX = 'document.querySelector("#ask-text").readOnly && document.querySelector("#ask button[type=submit]").disabled'
SAYS = 'document.querySelector("#message-status").innerText.trim()'
SILENT = 'document.querySelector("#message-status").hidden'


def test_both_warnings_come_before_the_box_closes_until_the_time_that_it_names(page):
	tab, _ = page
	language(tab, 'ko')
	for number, warning in enumerate((FIRST, SECOND), 1):
		submit(tab, ESSAY)
		answers(tab, number)
		in_the_chat(tab, warning['ko'])
		assert tab.js(SILENT) and not tab.js('document.querySelector("#ask-text").readOnly')
	submit(tab, ESSAY)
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
	tab.goto(tab.js('location.href'), '!!document.querySelector(".answer .run-note")')
	shut('en')
	tab.goto(tab.js('location.origin') + '/', '!!document.querySelector("#ask-text")')
	shut('en')
	assert tab.js('[...document.querySelectorAll("[data-example]")].every((example) => example.disabled)')


def test_a_page_that_hears_of_the_block_late_keeps_the_words_and_opens_by_itself(page):
	tab, app = page
	language(tab, 'en')
	# As if the third refusal was almost a day ago.
	app.state.misuse.clock = lambda: time.time() - DAY + 6
	for _ in range(REFUSALS):
		seed(tab, ESSAY)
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
