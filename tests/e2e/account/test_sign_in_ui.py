"""A student signs in with a made-up Google, in a real headless browser."""

import json
import time

import pytest

from app import main
from app.features.account.accounts import SIGNED_IN_SECONDS
from app.features.notices import routes as notices_routes
from tests.support.chat_page import click, idle_driver, press_escape, serve_app, submit, tap, wait_for
from tests.support.chrome import another_tab
from tests.support.google import MadeUpGoogle
from tests.support.notices import notice

pytestmark = pytest.mark.browser

PAGE = 'document.readyState === "complete" && !!document.querySelector("#ask-text")'
WINDOW = 'document.querySelector("#sign-in")?.open === true'
# Chrome can have no document element yet while returning from the sign-in page.
SIGNED_IN = f'{PAGE} && !["out", undefined].includes(document.documentElement.dataset.account)'
SIGNED_OUT = f'{PAGE} && document.documentElement.dataset.account === "out"'


@pytest.fixture
def google():
	return MadeUpGoogle()


@pytest.fixture
def app(tmp_path, monkeypatch, google):
	"""A server with accounts, beside the made-up Google that it sends its students to."""
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [notice(1, 'One')], 'checking': False})

	async def look_up_notice(key):
		return {'key': key, 'url': 'https://www.bufs.ac.kr/1', 'title': 'One', 'board': 'Academic'}

	with serve_app(google.app) as there:
		asked = []

		async def driver(question, steps, emit):
			asked.append(question)
			return await idle_driver(question, steps, emit)

		app = main.build_app(database=tmp_path / 'web.db', driver=driver, scope_check=False, google=google.client(there))
		app.state.asked = asked
		app.state.keepers = ()
		app.state.notice_background = look_up_notice
		yield app


@pytest.fixture
def site(app):
	with serve_app(app) as base:
		yield base


@pytest.fixture
def tab(chrome, site):
	tab, _ = chrome
	tab.goto(site, PAGE)
	tab.js("document.querySelector('[data-lang=en]').click()")
	yield tab
	tab.goto('about:blank')


def says(tab, selector, text):
	wait_for(tab, f'document.querySelector({json.dumps(selector)})?.innerText.includes({json.dumps(text)})')


def at_google(tab, choice='account-1001'):
	"""The student presses the button of the open window and chooses on Google's page."""
	click(tab, '#to-google')
	wait_for(tab, 'document.title === "A made-up Google"')
	click(tab, f'#{choice}')


def draft(tab):
	return tab.js('document.querySelector("#ask-text").value')


def chats(tab):
	return tab.js("fetch('/api/conversations').then((r) => r.json()).then((list) => list.map((chat) => chat.title))")


def test_a_question_waits_for_the_sign_in_and_then_goes_out_by_itself_once(tab, site):
	wait_for(tab, '!!document.querySelector("[data-notice-key]")')
	click(tab, '[data-notice-key]')
	submit(tab, 'When does the term start?')
	wait_for(tab, WINDOW)
	says(tab, '#sign-in', 'Your question is sent as soon as you are back')
	assert tab.js('document.querySelector("#sign-in-why").checkVisibility()')
	assert tab.js('document.querySelector("#sign-in").getAttribute("aria-describedby")') == 'sign-in-why'
	assert draft(tab) == 'When does the term start?'
	at_google(tab)
	says(tab, '#app', 'Done.')
	assert tab.js('location.pathname').startswith('/t/')
	assert chats(tab) == ['When does the term start?']
	assert 'One' in tab.js('document.querySelector(".turn").innerText'), 'the notice did not come along'
	tab.goto(site, SIGNED_IN)
	assert draft(tab) == '' and chats(tab) == ['When does the term start?']


def test_a_student_who_turns_back_finds_the_question_and_nothing_was_sent(tab):
	submit(tab, 'kept')
	wait_for(tab, WINDOW)
	at_google(tab, 'cancel')
	wait_for(tab, f'{SIGNED_OUT} && document.querySelector("#ask-text").value === "kept"')
	assert not tab.js(WINDOW)
	assert tab.js('document.querySelector("#message-status").hidden')


def test_what_was_only_written_comes_back_and_is_not_sent(tab):
	tab.js("const box = document.querySelector('#ask-text'); box.value = 'half a'; box.dispatchEvent(new Event('input'))")
	says(tab, '#menu-profile', 'Sign in')
	click(tab, '#menu-profile')
	wait_for(tab, WINDOW)
	assert not tab.js('document.querySelector("#sign-in-why").checkVisibility()')
	assert not tab.js('document.querySelector("#sign-in").hasAttribute("aria-describedby")')
	at_google(tab)
	wait_for(tab, f'{SIGNED_IN} && document.querySelector("#ask-text").value === "half a"')
	says(tab, '#menu-profile', 'Profile')
	assert chats(tab) == []


def test_after_a_failure_the_window_says_so_and_the_question_goes_out_the_next_time(tab, google):
	google.changes = {'aud': 'another-app'}
	submit(tab, 'patient')
	wait_for(tab, WINDOW)
	at_google(tab)
	wait_for(tab, f'{SIGNED_OUT} && {WINDOW}')
	says(tab, '#sign-in', 'Google sign-in didn’t work')
	assert tab.js('location.href.includes("#")') is False and draft(tab) == 'patient'
	google.changes = {}
	at_google(tab)
	says(tab, '#app', 'Done.')
	assert chats(tab) == ['patient']


def test_the_deadlines_of_a_student_ask_for_the_sign_in(tab, app):
	submit(tab, '/deadlines')
	wait_for(tab, WINDOW)
	assert draft(tab) == '' and not app.state.asked


def test_closing_the_window_leaves_the_page_as_it_was(tab):
	submit(tab, 'not now')
	wait_for(tab, WINDOW)
	press_escape(tab)
	wait_for(tab, f'!({WINDOW})')
	assert draft(tab) == 'not now' and not tab.js('document.querySelector("#ask button[type=submit]").disabled')
	submit(tab, 'not now')
	wait_for(tab, WINDOW)
	click(tab, '#sign-in-close')
	wait_for(tab, f'!({WINDOW})')


def test_the_link_of_a_chat_asks_for_the_sign_in_and_opens_the_chat_afterwards(tab, site):
	click(tab, '#menu-profile')
	at_google(tab)
	wait_for(tab, SIGNED_IN)
	submit(tab, 'on another device')
	says(tab, '#app', 'Done.')
	link = tab.js('location.href')
	click(tab, '#sign-out')
	wait_for(tab, f'location.pathname === "/" && {SIGNED_OUT}')
	tab.goto(link, SIGNED_OUT)
	wait_for(tab, WINDOW)
	says(tab, '#sign-in', 'Sign in to see this conversation')
	at_google(tab)
	says(tab, '#app', 'Done.')
	assert tab.js('location.href') == link


def test_signing_out_empties_every_open_tab_and_keeps_the_saved_notices(tab, site):
	click(tab, '#menu-profile')
	at_google(tab)
	wait_for(tab, SIGNED_IN)
	submit(tab, 'only mine')
	says(tab, '#app', 'Done.')
	tab.js("localStorage.setItem('playground.saved', '[]'); sessionStorage.setItem('playground.noticeTab', 'saved')")
	with another_tab(tab, tab.js('location.href')) as other:
		says(other, '#app', 'only mine')
		click(other, '#sign-out')
		wait_for(other, f'location.pathname === "/" && {SIGNED_OUT}')
		tab.send('Page.bringToFront')
		wait_for(tab, f'location.pathname === "/" && {SIGNED_OUT} && !document.body.innerText.includes("only mine")')
	assert tab.js("localStorage.getItem('playground.saved')") == '[]'
	assert tab.js("sessionStorage.getItem('playground.noticeTab')") is None
	tab.js("document.querySelector('#recent-disclosure').open = true")
	says(tab, '#recent-list', 'Sign in to see your chats here')
	assert tab.js('document.querySelector("#delete-all").hidden')


@pytest.mark.parametrize('noticed', [False, True])
def test_a_forgotten_tab_neither_shows_the_last_student_to_the_next_one_nor_writes_into_their_profile(tab, site, app, noticed):
	"""The tab can have noticed that its sign-in is over, because the server refused a question."""
	click(tab, '#menu-profile')
	at_google(tab)
	wait_for(tab, SIGNED_IN)
	submit(tab, 'of the first student')
	says(tab, '#app', 'Done.')
	tab.js("state.profile.draft.note = 'of the first student'")
	app.state.accounts.clock = lambda: time.time() + SIGNED_IN_SECONDS + 60
	if noticed:
		submit(tab, 'one more of the first student')
		wait_for(tab, f'{WINDOW} && {SIGNED_OUT}')
	with another_tab(tab, site) as other:
		wait_for(other, SIGNED_OUT)
		click(other, '#menu-profile')
		at_google(other, 'account-1002')
		wait_for(other, SIGNED_IN)
		tab.send('Page.bringToFront')
		wait_for(tab, f'location.pathname === "/" && {SIGNED_IN} && !document.body.innerText.includes("of the first student")')
		assert tab.js("fetch('/api/profile').then((r) => r.json()).then((profile) => profile.note)") is None
		assert chats(tab) == []


def test_a_tab_whose_sign_in_has_ended_goes_on_when_the_same_student_signs_in_again_elsewhere(tab, site, app):
	click(tab, '#menu-profile')
	at_google(tab)
	wait_for(tab, SIGNED_IN)
	submit(tab, 'first question')
	says(tab, '#app', 'Done.')
	app.state.accounts.clock = lambda: time.time() + SIGNED_IN_SECONDS + 60
	submit(tab, 'second question')
	wait_for(tab, f'{WINDOW} && {SIGNED_OUT}')
	with another_tab(tab, site) as other:
		wait_for(other, SIGNED_OUT)
		click(other, '#menu-profile')
		at_google(other)
		wait_for(other, SIGNED_IN)
		tab.send('Page.bringToFront')
		wait_for(tab, f'{SIGNED_IN} && document.querySelector("#ask-text").value === "second question"')
		says(tab, '#app', 'first question')


def test_a_chat_opened_after_the_sign_in_has_ended_takes_the_chats_of_the_student_out_of_the_menu(tab, app):
	click(tab, '#menu-profile')
	at_google(tab)
	wait_for(tab, SIGNED_IN)
	submit(tab, 'something about me')
	says(tab, '#app', 'Done.')
	tab.js("document.querySelector('#recent-disclosure').open = true")
	wait_for(tab, '!!document.querySelector("#recent-list a")')
	click(tab, '#new-question')
	wait_for(tab, 'location.pathname === "/"')
	app.state.accounts.clock = lambda: time.time() + SIGNED_IN_SECONDS + 60
	click(tab, '#recent-list a')
	wait_for(tab, f'{WINDOW} && {SIGNED_OUT} && !document.querySelector("#recent-list a")')
	says(tab, '#sign-in', 'Sign in to see this conversation')
	assert 'something about me' not in tab.js('document.documentElement.innerText')


@pytest.mark.parametrize('task', ['plan', 'watch'])
def test_saving_a_task_after_the_sign_in_has_ended_asks_for_a_new_one(tab, monkeypatch, task):
	async def with_plan(question, steps, emit):
		source = {'url': 'https://www.example.org/apply', 'title': 'Office', 'kind': 'page', 'excerpt': 'Send the form.'}
		plan = {'title': 'Exchange', 'steps': [{'action': 'Send the form', 'source': 0}]}
		done = {'type': 'done', 'status': 'completed', 'completion': 'complete', 'success': True, 'answer': 'Done.'}
		return {**done, 'sources': [source], 'application': plan}

	monkeypatch.setitem(globals(), 'idle_driver', with_plan)
	submit(tab, 'How do I apply?')
	wait_for(tab, WINDOW)
	at_google(tab)
	wait_for(tab, '!!document.querySelector(".plan-track")')
	tab.send('Network.clearBrowserCookies')
	if task == 'plan':
		click(tab, '.plan-track')
	else:
		tab.js(
			"document.querySelector('#watch-topic').value = 'Study abroad'; document.querySelector('#watch-form').requestSubmit(); true"
		)
	wait_for(tab, WINDOW)
	assert tab.js(SIGNED_OUT) and tab.js("document.querySelector('#tasks-disclosure').hidden")


def test_nobody_sees_the_last_student_behind_the_question_whether_to_leave_a_form(tab, site):
	"""The browser asks before it throws a half-filled form of the student portal away. The next student can answer "Cancel"."""
	click(tab, '#menu-profile')
	at_google(tab)
	wait_for(tab, SIGNED_IN)
	submit(tab, 'of the last student')
	says(tab, '#app', 'Done.')
	tab.js("window.asks = (event) => event.preventDefault(); addEventListener('beforeunload', window.asks)")
	tab.send('Page.enable')
	tap(tab, '#ask-text')  # a page may ask only after somebody has used it
	with another_tab(tab, site) as other:
		click(other, '#sign-out')
		wait_for(other, SIGNED_OUT)
		tab.send('Page.bringToFront')
		answer_cancel(tab)
	tab.js("removeEventListener('beforeunload', window.asks)")
	assert tab.js("document.querySelector('.turn').textContent.includes('of the last student')"), (
		'the tab should still be the old one'
	)
	assert not tab.js("document.querySelector('.turn').checkVisibility()")


def answer_cancel(tab):
	deadline = time.monotonic() + 10
	while True:
		try:
			return tab.send('Page.handleJavaScriptDialog', accept=False)
		except RuntimeError:
			assert time.monotonic() < deadline, 'the browser asked nothing'
			time.sleep(0.05)


def test_a_second_tab_notices_the_sign_in_and_keeps_its_words(tab, site):
	tab.js("const box = document.querySelector('#ask-text'); box.value = 'half a'; box.dispatchEvent(new Event('input'))")
	with another_tab(tab, site) as other:
		wait_for(other, SIGNED_OUT)
		click(other, '#menu-profile')
		at_google(other)
		wait_for(other, SIGNED_IN)
		tab.send('Page.bringToFront')
		wait_for(tab, f'{SIGNED_IN} && document.querySelector("#ask-text").value === "half a"')
		assert chats(tab) == []
	tab.js(
		"void (window.heard = new Promise((done) => { new BroadcastChannel('forget').onmessage = () => setTimeout(done, 200, true); }))"
	)
	with another_tab(tab, site):
		# Chrome gives a hidden tab almost no time while the computer is busy. It can need half a minute for an answer.
		tab.send('Page.bringToFront')
		assert tab.js('window.heard'), 'one more tab of the same student starts nothing again'


def test_the_privacy_page_never_says_that_it_deleted_something_after_the_sign_in_has_ended(tab, site, app):
	click(tab, '#menu-profile')
	at_google(tab)
	wait_for(tab, SIGNED_IN)
	tab.goto(f'{site}privacy#en-delete', '!!document.querySelector("#en .forget button")')
	app.state.accounts.clock = lambda: time.time() + SIGNED_IN_SECONDS + 60
	tab.js("""
		new MutationObserver(() => {
			if (!document.querySelector('#en [data-when=done]').hidden) sessionStorage.setItem('seen', 'done');
		}).observe(document.querySelector('#en .forget'), { subtree: true, attributes: true })
	""")
	click(tab, '#en .forget button')
	click(tab, '#en .forget button')
	wait_for(tab, '!!document.querySelector("#en .google-button")')
	assert tab.js("sessionStorage.getItem('seen')") is None


def test_whoever_wants_to_delete_everything_signs_in_first(tab, site):
	click(tab, '#menu-profile')
	at_google(tab)
	wait_for(tab, SIGNED_IN)
	submit(tab, 'to forget')
	says(tab, '#app', 'Done.')
	click(tab, '#sign-out')
	wait_for(tab, SIGNED_OUT)
	tab.goto(f'{site}privacy#en-delete', '!!document.querySelector("#en .google-button")')
	assert not tab.js('!!document.querySelector(".forget")')
	click(tab, '#en .google-button')
	wait_for(tab, 'document.title === "A made-up Google"')
	click(tab, '#account-1001')
	wait_for(
		tab,
		'location.hash === "#en-delete" && document.readyState === "complete" && !!document.querySelector("#en .forget button")',
	)
	click(tab, '#en .forget button')
	click(tab, '#en .forget button')
	says(tab, '#en .forget', 'All of that is deleted now')
	tab.goto(site, SIGNED_OUT)
	click(tab, '#menu-profile')
	at_google(tab)
	wait_for(tab, SIGNED_IN)
	assert chats(tab) == []


ANDROID = (
	'Mozilla/5.0 (Linux; Android 15; SM-S928N{}) AppleWebKit/537.36 (KHTML, like Gecko){} Chrome/143.0.0.0 Mobile Safari/537.36{}'
)
IPHONE = 'Mozilla/5.0 (iPhone; CPU iPhone OS 19_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko){} Mobile/15E148{}'


@pytest.mark.parametrize(
	('browser', 'inside'),
	[
		(ANDROID.format('', '', ''), False),
		(ANDROID.format('; wv', ' Version/4.0', ';KAKAOTALK 2611120'), True),
		(IPHONE.format(' Version/19.1', ' Safari/604.1'), False),
		(IPHONE.format('', ' KAKAOTALK 26.1.1'), True),
	],
	ids=['Chrome on Android', 'KakaoTalk on Android', 'Safari on an iPhone', 'KakaoTalk on an iPhone'],
)
def test_inside_another_app_the_window_names_the_way_out(tab, site, browser, inside):
	usual = tab.js('navigator.userAgent')
	tab.send('Emulation.setUserAgentOverride', userAgent=browser)
	try:
		tab.goto('about:blank')
		tab.goto(site, PAGE)
		click(tab, '#menu-profile')
		wait_for(tab, WINDOW)
		assert tab.js('document.querySelector("#sign-in-inside-app").checkVisibility()') is inside
	finally:
		tab.send('Emulation.setUserAgentOverride', userAgent=usual)


def test_the_phone_menu_uses_the_whole_row_without_private_tasks(tab):
	try:
		tab.send('Emulation.setDeviceMetricsOverride', width=320, height=640, deviceScaleFactor=1, mobile=True)
		wait_for(tab, SIGNED_OUT)
		wait_for(tab, "!document.querySelector('#notice-disclosure').open && document.querySelector('#tasks-disclosure').hidden")
		tap(tab, '#notice-disclosure summary')
		wait_for(tab, "document.querySelector('#notice-list li')?.checkVisibility()")
		assert tab.js("""(() => {
			const panel = document.querySelector('#notice-panel');
			const row = [...panel.querySelectorAll('details:not([hidden]) > summary')].map(node => node.getBoundingClientRect());
			const body = panel.querySelector('#notice-disclosure .notice-body').getBoundingClientRect();
			return row.length === 3 && row.every(box => box.top === row[0].top && box.width >= panel.clientWidth / 3 - 1)
				&& Math.abs(body.left - row[0].left) < 1 && Math.abs(body.right - row[2].right) < 1
				&& document.documentElement.scrollWidth <= innerWidth;
		})()""")
	finally:
		tab.send('Emulation.clearDeviceMetricsOverride')
