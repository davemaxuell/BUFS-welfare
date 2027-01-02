"""What a student sees while a question is still on its way to the server, in a real headless browser with a scripted answer."""

import asyncio

import pytest

from app.features.notices import routes as notices_routes
from tests.support.chat_page import all_ended, answers, idle_driver, local_chat, open_home, submit, tap, wait_for
from tests.support.notices import notice

pytestmark = pytest.mark.browser

# A question waits in the page until the test lets it go, or it gets lost as on a phone without a network.
HOLD = """(() => {
	const real = window.fetch;
	window.sent = [];
	window.fetch = async (url, options) => {
		if (options?.method !== 'POST' || url !== '/api/messages') return real(url, options);
		sent.push(JSON.parse(options.body));
		if (await new Promise((resolve) => { window.letGo = resolve; }) === 'lost') throw new TypeError('no network');
		return real(url, options);
	};
	return true;
})()"""
# The server works, but no chat comes back from it until `back` is set.
LOSE_CHATS = """(() => {
	const real = window.fetch;
	window.fetch = async (url, options) => {
		if (!window.back && url.startsWith('/api/messages/')) throw new TypeError('no network');
		return real(url, options);
	};
	return true;
})()"""
QUESTIONS = (
	"[...document.querySelectorAll('.turn .student')].filter((one) => one.checkVisibility()).map((one) => one.textContent)"
)
WAITING = "!!document.querySelector('#wait:not([hidden])')"
# The question flies to its place and covers the button Stop for the first 0.1 seconds. That is too quick for a finger, but not for a test.
LANDED = f"""{WAITING} && document.getAnimations().every((one) =>
	one.playState !== 'running' || one.effect.getComputedTiming().iterations === Infinity)"""
ATTACHED = "document.querySelectorAll('#ask-notices .ask-notice:not([data-leaving])').length"
BOX = "document.querySelector('#ask-text')"
NOT_CONFIRMED = "document.querySelector('#message-status').innerText.includes('wasn’t confirmed')"


@pytest.fixture
def page(chrome, tmp_path, monkeypatch):
	"""The home screen in English with one notice. A question with "slowly" in it is answered only after the last of the tests."""
	item = notice(1, 'Scholarship applications')
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [item], 'checking': False})

	async def driver(question, steps, emit):
		if 'slowly' in question.text:
			await asyncio.Event().wait()
		return {'type': 'done', 'answer': f'About: {question.text}'}

	async def background(key):
		return {
			'key': key, 'title': 'Notice', 'title_en': 'Notice', 'url': item['url'], 'board': 'Academic', 'board_en': 'Academic',
			'posted': '2026-12-10', 'deadline': None, 'text': 'Apply by Friday.', 'files': [],
		}  # fmt: skip

	tab, _ = chrome
	monkeypatch.setattr('app.main.notice_background', background)
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		open_home(tab, base)
		wait_for(tab, "document.querySelectorAll('.notice-ask').length === 1")
		try:
			yield tab, base
		finally:
			tab.send('Emulation.setEmulatedMedia', features=[])


def ask_with_the_notice(tab, text):
	tab.js("document.querySelector('.notice-ask').click()")
	submit(tab, text)
	wait_for(tab, f"{QUESTIONS}.at(-1) === '{text}' && {WAITING}")


@pytest.mark.parametrize('motion', ['no-preference', 'reduce'])
def test_a_question_stands_in_the_chat_before_the_server_has_it(page, motion):
	tab, _ = page
	tab.send('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': motion}])
	tab.js(HOLD)
	ask_with_the_notice(tab, 'When is the deadline?')
	assert tab.js(f'[location.pathname, {BOX}.value, {BOX}.readOnly, {ATTACHED}]') == ['/', '', True, 0]
	assert tab.js("document.querySelector('.turn .turn-notice').textContent") == 'Academic · Scholarship applications'
	assert not tab.js("document.querySelector('.hero').checkVisibility()")

	tab.js("window.bubble = document.querySelector('.turn .student'); letGo('on'); true")
	answers(tab, 1)
	assert tab.js(QUESTIONS) == ['When is the deadline?']
	assert tab.js('window.bubble.isConnected'), 'the answer of the server does not draw the question again'
	assert tab.js("location.pathname.startsWith('/t/')") and tab.js('sent.length') == 1


def test_a_question_does_not_wait_for_an_animation_that_never_ends(page):
	"""In a tab that nobody sees the browser draws nothing. The answer must still come."""
	tab, _ = page
	tab.send('Animation.enable')
	tab.send('Animation.setPlaybackRate', playbackRate=0)
	try:
		submit(tab, 'When is the deadline?')
		answers(tab, 1)
		assert tab.js(QUESTIONS) == ['When is the deadline?'] and tab.js("location.pathname.startsWith('/t/')")
	finally:
		tab.send('Animation.setPlaybackRate', playbackRate=1)
		tab.send('Animation.disable')


@pytest.mark.parametrize('in_a_chat', [False, True])
def test_a_question_that_got_lost_leaves_the_chat_and_its_words_are_back(page, in_a_chat):
	tab, _ = page
	before = []
	if in_a_chat:
		submit(tab, 'Library hours?')
		answers(tab, 1)
		before = ['Library hours?']
		tab.js("window.card = document.querySelector('.answer'); true")
	tab.js(HOLD)
	ask_with_the_notice(tab, 'When is the deadline?')
	tab.js("letGo('lost')")
	wait_for(tab, NOT_CONFIRMED)
	assert tab.js(QUESTIONS) == before and not tab.js(WAITING)
	assert tab.js(f'[{BOX}.value, {BOX}.readOnly, {ATTACHED}]') == ['When is the deadline?', False, 1]
	assert tab.js("document.querySelector('.hero').checkVisibility()") is not in_a_chat
	if in_a_chat:
		assert tab.js('window.card.isConnected'), 'the answers before it stay as they are'

	tab.js("document.querySelector('#ask').requestSubmit()")
	wait_for(tab, 'sent.length === 2')
	tab.js("letGo('on')")
	answers(tab, len(before) + 1)
	assert tab.js(QUESTIONS) == [*before, 'When is the deadline?']
	assert tab.js('sent[0].message_id === sent[1].message_id'), 'it is still the same question'


def test_a_first_question_that_comes_back_at_once_leaves_the_box_in_its_place(page):
	"""The box glides to the foot of the chat with the first question. A glide that takes a minute is still under way when it comes back."""
	tab, _ = page
	tab.js(HOLD)
	tab.js("""(() => {
		const box = document.querySelector('#ask'), animate = box.animate.bind(box);
		box.animate = (frames, timing) => animate(frames, { ...timing, duration: 60_000 });
		return true;
	})()""")
	offset = "getComputedStyle(document.querySelector('#ask')).transform"
	submit(tab, 'When is the deadline?')
	wait_for(tab, f"{WAITING} && {offset} !== 'none'")
	tab.js("letGo('lost')")
	wait_for(tab, NOT_CONFIRMED)
	assert tab.js(offset) == 'none', 'a tap would miss a button that still moves'


def test_a_refused_notice_comes_back_marked_and_in_sight(chrome, tmp_path, monkeypatch):
	"""The server opens the page of each notice first. By then the cards have left the box."""
	listed = [notice(number, f'Notice {number}') for number in range(1, 6)]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': listed, 'checking': False})

	async def gone(key):
		return None

	monkeypatch.setattr('app.main.notice_background', gone)
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		tab.send('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=True)
		try:
			open_home(tab, base)
			wait_for(tab, "document.querySelectorAll('.notice-ask').length === 5")
			tab.js("document.querySelectorAll('.notice-ask').forEach((ask) => ask.click())")
			wait_for(tab, f'{ATTACHED} === 5')
			tab.js(HOLD)
			submit(tab, 'Which of these still apply?')
			wait_for(tab, f"{WAITING} && !document.querySelector('.ask-notice')")
			tab.js("letGo('on')")
			wait_for(tab, f'{ATTACHED} === 5')
			still = "document.getAnimations().every((one) => !one.effect?.target?.closest?.('#ask-notices'))"
			wait_for(tab, still)
			tab.js('new Promise((resolve) => setTimeout(resolve, 600))')  # the row has come to rest
			first, seen = tab.js("""(() => {
				const row = document.querySelector('#ask-notices').getBoundingClientRect();
				const cards = [...document.querySelectorAll('.ask-notice[data-gone]')].map((card) => card.getBoundingClientRect());
				return [cards.length, cards[0].left >= row.left - 1 && cards[0].right <= row.right + 1];
			})()""")
			assert (first, seen) == (5, True), 'the first one to take off is in sight'
			assert tab.js(QUESTIONS) == [] and tab.js(f'{BOX}.value') == 'Which of these still apply?'
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_a_load_while_a_question_is_on_its_way_keeps_its_words(page):
	tab, _ = page
	tab.js(HOLD)
	ask_with_the_notice(tab, 'When is the deadline?')
	tab.js('window.old = true')
	tab.send('Page.reload')
	wait_for(tab, f'!window.old && !!document.querySelector("#message-status") && {NOT_CONFIRMED}')
	assert tab.js(f'[{BOX}.value, {ATTACHED}]') == ['When is the deadline?', 1]
	assert tab.js(QUESTIONS) == []


def test_a_question_whose_chat_does_not_come_stays_and_can_be_fetched_again(page):
	"""The server has the question. Only its answer about the chat got lost."""
	tab, _ = page
	tab.js(LOSE_CHATS)
	submit(tab, 'When is the deadline?')
	wait_for(tab, "document.querySelector('#message-status').innerText.includes('Connection lost')")
	assert tab.js(QUESTIONS) == ['When is the deadline?'] and tab.js("location.pathname.startsWith('/t/')")
	assert tab.js("document.querySelector('#ask').hidden || document.querySelector('#ask button[type=submit]').disabled")
	tab.js("window.back = true; document.querySelector('#retry').click()")
	answers(tab, 1)
	assert tab.js(QUESTIONS) == ['When is the deadline?'] and tab.js("document.querySelector('#message-status').hidden")
	assert len(tab.js("fetch('/api/conversations').then((response) => response.json())")) == 1


def test_an_early_stop_arrives_although_the_chat_does_not_come(page):
	tab, _ = page
	tab.js(LOSE_CHATS)
	tab.js(HOLD)
	submit(tab, 'Answer this slowly')
	wait_for(tab, WAITING)
	wait_for(tab, LANDED)
	tap(tab, '#stop')
	tab.js("letGo('on')")
	wait_for(tab, "document.querySelector('#message-status').innerText.includes('Connection lost')")
	all_ended(tab)  # nobody else ends this question


def test_an_early_stop_that_fails_says_so(page):
	tab, _ = page
	tab.js(HOLD)
	tab.js("""(() => {
		const real = window.fetch;
		window.fetch = async (url, options) => {
			if (url.endsWith('/stop')) throw new TypeError('no network');
			return real(url, options);
		};
		return true;
	})()""")
	submit(tab, 'Answer this slowly')
	wait_for(tab, WAITING)
	wait_for(tab, LANDED)
	tap(tab, '#stop')
	tab.js("letGo('on')")
	wait_for(tab, "location.pathname.startsWith('/t/') && !state.sending")
	assert tab.js("document.querySelector('#message-status').innerText") == tab.js('words().stopFailed')
	assert not tab.js("document.querySelector('#stop').disabled"), 'it can be pressed again'


def test_stop_works_from_the_first_moment(page):
	tab, _ = page
	tab.js(HOLD)
	submit(tab, 'Answer this slowly')
	wait_for(tab, WAITING)
	wait_for(tab, LANDED)
	tap(tab, '#stop')
	assert tab.js("document.querySelector('#stop').disabled")
	tab.js("letGo('on')")
	wait_for(tab, f"!!document.querySelector('.answer .run-note') && !{WAITING}")
	submit(tab, 'And this one slowly')
	wait_for(tab, f'sent.length === 2 && {WAITING}')
	assert not tab.js("document.querySelector('#stop').disabled"), 'the next question can be stopped again'
	tab.js("letGo('on')")
