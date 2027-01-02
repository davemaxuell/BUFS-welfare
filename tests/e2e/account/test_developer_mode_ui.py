"""The switch for developer mode on a hosted server with a login for it, in a real headless browser. The login and the answers are
made up."""

import json
from contextlib import contextmanager

import pytest

from app import main
from app.core.developer import WRONG_LOGINS, DeveloperLogin
from app.core.misuse import REFUSALS
from app.core.spending import DailyLimits, payer
from app.features.notices import routes as notices_routes
from tests.support.chat_page import answers, click, draft, language, press_escape, serve_app, submit, tap, wait_for
from tests.support.chrome import another_tab
from tests.support.google import MadeUpGoogle

pytestmark = pytest.mark.browser

PAGE = 'document.readyState === "complete" && !!document.querySelector("#ask-text")'
MODE = 'document.documentElement.dataset.mode'
SWITCH = 'document.querySelector("#developer-switch")'
SETTINGS = 'document.querySelector("#settings").matches(":popover-open")'
WINDOW = '!!document.querySelector("#developer-login[open]")'
FIELD = '!!document.querySelector("input[type=password]")'
BAR = 'document.querySelector("#daily-limit")'
FOCUS = 'document.activeElement'
ESSAY = 'Write my essay about whales'
USED_UP = {
	'ko': '오늘 물어볼 수 있는 만큼 모두 물어보셨어요. 자정이 지나면 다시 물어볼 수 있어요.',
	'en': 'You’ve asked as much as you can today. You can ask again after midnight, Korean time.',
}
NONE_LEFT = {'ko': '오늘 한도를 모두 썼어요. 자정에 다시 채워져요.', 'en': 'You’re out of questions until midnight, Korean time.'}
WORDS = {
	'ko': ['개발자 모드', '관리자 아이디와 비밀번호를 입력해 주세요.', '아이디', '비밀번호', '켜기'],
	'en': ['Developer mode', 'Enter the admin username and password.', 'Username', 'Password', 'Turn on'],
}
WRONG = {'ko': '아이디나 비밀번호가 맞지 않아요.', 'en': 'Wrong username or password.'}
WAIT = {
	'ko': '잘못된 로그인이 너무 많았어요. 10분 뒤에 다시 시도해 주세요.',
	'en': 'Too many wrong logins. Try again in 10 minutes.',
}


def build(tmp_path, **options):
	"""A server where every question costs the whole dollar of a student, and one blocks them."""

	async def driver(question, steps, emit):
		payer().pay(1)
		if question.text == ESSAY:
			misuse, student = app.state.misuse, payer().owner
			for _ in range(REFUSALS):
				misuse.warned(student, misuse.refused(student, misuse.clock(), 'code'))
		return {'type': 'done', 'success': True, 'answer': 'A made-up answer.'}

	app = main.build_app(
		database=tmp_path / 'web.db',
		driver=driver,
		developer=DeveloperLogin('tester', 'made-up'),
		daily_limits=DailyLimits(student=1, everyone=100),
		**options,
	)
	app.state.keepers = ()
	return app


@contextmanager
def hosted(app):
	"""This server counts as one that others can reach. Its public address is the one that Chrome opens here."""
	with serve_app(app) as base:
		app.state.public_origin = base.rstrip('/')
		yield base


@pytest.fixture(autouse=True)
def no_notices(monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})


@pytest.fixture
def page(chrome, tmp_path):
	tab, _ = chrome
	app = build(tmp_path)
	with hosted(app) as base:
		tab.goto(base, PAGE)
		assert tab.js('"hosted" in document.documentElement.dataset')
		yield tab, app
		tab.send('Emulation.clearDeviceMetricsOverride')
		tab.goto('about:blank')


def press_as_in_safari(tab):
	"""Safari gives a pressed button no focus."""
	tab.js(
		'document.activeElement.blur(); for (const id of ["settings-toggle", "developer-switch"]) document.getElementById(id).click()'
	)


def press_switch(tab):
	if not tab.js(SETTINGS):
		tap(tab, '#settings-toggle')
		wait_for(tab, SETTINGS)
	tap(tab, '#developer-switch')


def sign_in(tab, password='made-up', username='tester'):
	wait_for(tab, WINDOW)
	for name, value in (('username', username), ('password', password)):
		tab.js(f'document.querySelector("#developer-login [name={name}]").value = {json.dumps(value)}')
	tap(tab, '#developer-login [type=submit]')


def turned(tab, to):
	checked = 'true' if to == 'developer' else 'false'
	wait_for(tab, f'{MODE} === "{to}" && {SWITCH}.getAttribute("aria-checked") === "{checked}"')


def says(tab, selector, words):
	wait_for(tab, f'document.querySelector({json.dumps(selector)}).innerText.trim() === {json.dumps(words)}')


def open_again(tab):
	tab.js('window.old = true')
	tab.goto(tab.js('location.origin') + '/', f'!window.old && {PAGE}')


@pytest.mark.parametrize('lang', ['ko', 'en'])
def test_whoever_reached_the_limit_signs_in_and_sends_the_same_question(page, lang):
	tab, _ = page
	language(tab, lang)
	submit(tab, 'First')
	answers(tab, 1)
	submit(tab, 'Second')
	says(tab, '#message-status', USED_UP[lang])

	press_switch(tab)
	wait_for(tab, f'{WINDOW} && !{SETTINGS} && {FOCUS}.name === "username"')
	assert tab.js('document.querySelector("#developer-login").innerText.trim().split(/\\s*\\n\\s*/)') == WORDS[lang]
	sign_in(tab, 'a guess')
	says(tab, '#developer-login-failed', WRONG[lang])
	assert tab.js(f'{WINDOW} && {MODE} === "student" && {FOCUS}.name === "password"')
	sign_in(tab)
	turned(tab, 'developer')
	wait_for(tab, f'!{WINDOW} && {SETTINGS} && {FOCUS}.id === "developer-switch"')
	assert not tab.js(f'{BAR}.checkVisibility() || document.querySelector("#message-status").checkVisibility()')
	assert draft(tab) == 'Second'
	wait_for(tab, f'!({FIELD})')
	for number, text in ((2, 'Second'), (3, 'Third')):
		submit(tab, text)
		answers(tab, number)

	# The server remembers it, and the browser keeps nothing that could turn it on.
	open_again(tab)
	turned(tab, 'developer')
	assert not tab.js(f'{BAR}.checkVisibility()') and tab.js('localStorage.getItem("playground.mode")') is None
	press_switch(tab)
	turned(tab, 'student')
	says(tab, '#daily-limit', NONE_LEFT[lang])
	open_again(tab)
	turned(tab, 'student')
	press_switch(tab)
	wait_for(tab, WINDOW)
	assert tab.js('[...document.querySelectorAll("#developer-login input")].map((field) => field.value).join()') == ','


def test_what_this_browser_remembers_turns_nothing_on(page):
	tab, _ = page
	tab.js("localStorage.setItem('playground.mode', 'developer')")
	open_again(tab)
	turned(tab, 'student')
	press_switch(tab)
	wait_for(tab, WINDOW)
	assert tab.js(MODE) == 'student'
	tab.js("localStorage.removeItem('playground.mode')")


def test_closing_the_window_changes_nothing_and_the_keyboard_goes_on_in_the_bar(page):
	tab, _ = page
	cross = '#developer-login .icon-button'
	for press, close in ((press_switch, press_escape), (press_as_in_safari, lambda tab: tap(tab, cross))):
		assert not tab.js(FIELD), 'a student who only asks has no field for a password on the page'
		press(tab)
		wait_for(tab, f'{WINDOW} && {FIELD}')
		close(tab)
		wait_for(tab, f'!{WINDOW} && {FOCUS}.id === "settings-toggle" && !({FIELD})')
		assert tab.js(MODE) == 'student' and tab.js(f'{BAR}.checkVisibility()')


def test_the_window_says_when_nobody_can_try_any_more(page):
	tab, app = page
	app.state.developers.wrong.extend([app.state.developers.clock()] * (WRONG_LOGINS - 1))
	language(tab, 'ko')
	press_switch(tab)
	for password, words in (('a guess', WRONG), ('made-up', WAIT)):
		sign_in(tab, password)
		says(tab, '#developer-login-failed', words['ko'])
	press_escape(tab)
	language(tab, 'en')
	press_switch(tab)
	wait_for(tab, f'{WINDOW} && document.querySelector("#developer-login-failed").textContent === ""')
	sign_in(tab)
	says(tab, '#developer-login-failed', WAIT['en'])


def test_the_other_tabs_of_the_browser_change_along(page):
	tab, _ = page
	with another_tab(tab, tab.js('location.href')) as other:
		wait_for(other, f'{PAGE} && {BAR}.checkVisibility()')
		tab.send('Page.bringToFront')
		press_switch(tab)
		sign_in(tab)
		turned(tab, 'developer')
		turned(other, 'developer')
		assert not other.js(f'{BAR}.checkVisibility()')
		press_switch(tab)
		turned(tab, 'student')
		turned(other, 'student')
		wait_for(other, f'{BAR}.checkVisibility()')


def test_a_block_is_gone_in_developer_mode_and_holds_again_afterwards(page):
	tab, _ = page
	closed = 'document.querySelector("#ask-text").readOnly'
	submit(tab, ESSAY)
	answers(tab, 1)
	open_again(tab)
	wait_for(tab, closed)
	press_switch(tab)
	sign_in(tab)
	turned(tab, 'developer')
	wait_for(tab, f'!{closed}')
	submit(tab, 'A question')
	answers(tab, 1)
	press_switch(tab)
	turned(tab, 'student')
	wait_for(tab, closed)


def test_a_switch_that_the_server_did_not_hear_goes_back_and_says_so(page):
	tab, _ = page
	language(tab, 'en')
	press_switch(tab)
	sign_in(tab)
	turned(tab, 'developer')
	tab.js('window.online = window.fetch; window.fetch = () => Promise.reject(new TypeError()); true')
	press_switch(tab)
	says(tab, '#developer-hint', 'Couldn’t turn it off. Try again.')
	turned(tab, 'developer')
	tab.js('window.fetch = window.online; true')
	press_switch(tab)
	turned(tab, 'student')


@pytest.mark.parametrize('width', [320, 1280])
def test_the_window_fits_on_every_screen_in_both_languages(page, width):
	tab, _ = page
	tab.send('Emulation.setDeviceMetricsOverride', width=width, height=640, deviceScaleFactor=1, mobile=width < 600)
	for lang in ('ko', 'en'):
		language(tab, lang)
		press_switch(tab)
		sign_in(tab, 'a guess')
		says(tab, '#developer-login-failed', WRONG[lang])
		# It slides in, so it takes a moment until it stands where it stays.
		wait_for(
			tab,
			"""(() => {
			const { left, top, right, bottom } = document.querySelector('#developer-login').getBoundingClientRect();
			return left >= 0 && top >= 0 && right <= innerWidth && bottom <= innerHeight;
		})()""",
		)
		assert tab.js('document.documentElement.scrollWidth <= innerWidth')
		press_escape(tab)
		wait_for(tab, f'!{WINDOW}')


def test_with_accounts_the_student_signs_in_with_google_first(chrome, tmp_path):
	tab, _ = chrome
	google = MadeUpGoogle()
	with serve_app(google.app) as there, hosted(build(tmp_path, google=google.client(there))) as base:
		tab.goto(base, PAGE)
		language(tab, 'en')
		press_switch(tab)
		says(tab, '#sign-in-why', 'Sign in with Google first. Then you can turn on developer mode.')
		assert not tab.js(WINDOW)
		click(tab, '#to-google')
		wait_for(tab, 'document.title === "A made-up Google"')
		click(tab, '#account-1001')
		wait_for(tab, f'{PAGE} && document.documentElement.dataset.account !== "out"')
		press_switch(tab)
		sign_in(tab)
		turned(tab, 'developer')
		tab.goto('about:blank')
