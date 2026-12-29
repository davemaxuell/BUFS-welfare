"""The page that asks for the invitation code, and the privacy page with its delete button. In a real headless browser."""

import json

import pytest

from app import main
from app.features.notices import routes as notices_routes
from tests.support.chat_page import click, idle_driver, serve_app, submit, wait_for
from tests.support.chrome import another_tab
from tests.support.notices import notice

pytestmark = pytest.mark.browser

CODE = 'Spring-2027'
CHAT = '!!document.querySelector("#ask-text")'


@pytest.fixture
def app(tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	app = main.build_app(database=tmp_path / 'web.db', driver=idle_driver, scope_check=False)
	app.state.keepers = ()
	return app


@pytest.fixture
def tab(chrome):
	tab, _ = chrome
	yield tab
	tab.goto('about:blank')


def shows(tab, text, selector='body'):
	wait_for(tab, f'document.querySelector({json.dumps(selector)})?.innerText.includes({json.dumps(text)})')


def give(tab, code):
	tab.js(f'document.querySelector("#code").value = {json.dumps(code)}; document.querySelector("#door").requestSubmit()')


def back_in(tab, condition):
	"""The student goes back to this tab. Chrome gives a page that nobody sees little time, up to half a minute on a busy computer."""
	tab.send('Page.bringToFront')
	wait_for(tab, condition)


def chats(tab):
	return tab.js("fetch('/api/conversations').then((r) => r.json()).then((list) => list.length)")


def test_the_right_code_opens_the_page_that_the_student_wanted(app, tab):
	app.state.invitation_code = CODE
	with serve_app(app) as base:
		tab.goto(f'{base}?from=a-friend', '!!document.querySelector("#door")')
		give(tab, 'not the code')
		shows(tab, '코드가 맞지 않아요', '#door-note')
		shows(tab, 'That code isn’t right', '#door-note')
		give(tab, ' spring-2027')
		wait_for(tab, CHAT)
		assert tab.js('location.search') == '?from=a-friend' and chats(tab) == 0


def test_a_browser_without_cookies_is_told_what_to_do(app, tab):
	app.state.invitation_code = CODE
	with serve_app(app) as base:
		tab.goto(base, '!!document.querySelector("#door")')
		tab.send('Network.clearBrowserCookies')
		give(tab, CODE)
		shows(tab, '쿠키를 켠 뒤', '#door-note')


def test_two_presses_delete_everything_here_on_the_server_and_in_the_open_chat(app, tab):
	with serve_app(app) as base:
		tab.goto(base, CHAT)
		click(tab, '[data-lang=ko]')
		submit(tab, 'a question to forget')
		shows(tab, 'Done.', '#app')
		tab.js("localStorage.setItem('playground.saved', '[]'); localStorage.setItem('of-another-program', 'stays')")
		link = tab.js('document.querySelector("#settings .to-privacy").href')
		assert link == f'{base}privacy#ko'
		with another_tab(tab, link) as privacy:
			click(privacy, '#ko .forget button')
			shows(privacy, '정말 모두 지울까요?', '#ko .forget button')
			assert chats(privacy) == 1
			click(privacy, '#ko .forget button')
			shows(privacy, '이제 저장된 것이 없어요', '#ko .forget')
			assert privacy.js("localStorage.getItem('playground.saved')") is None
			assert privacy.js("localStorage.getItem('of-another-program')") == 'stays'
			assert privacy.js('document.querySelector("#ko .forget button").disabled')
			back_in(tab, f'location.pathname === "/" && {CHAT} && !document.body.innerText.includes("a question to forget")')
			assert chats(tab) == 0


def test_an_open_chat_does_not_save_the_seen_notices_again_as_it_leaves(app, tab, monkeypatch):
	shown = [notice(1, 'One')]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': shown, 'checking': False})
	with serve_app(app) as base:
		tab.goto(base, CHAT)
		wait_for(tab, 'looked')
		# The page that comes afterwards has nothing to show, so whatever is saved then comes from this one.
		shown.clear()
		tab.js('window.before = true')
		with another_tab(tab, f'{base}privacy#ko') as privacy:
			click(privacy, '#ko .forget button')
			click(privacy, '#ko .forget button')
			wait_for(privacy, '!document.querySelector("#ko .forget [data-when=done]").hidden')
			back_in(tab, f'!window.before && {CHAT}')
			assert tab.js("localStorage.getItem('playground.seen')") is None


def test_an_open_chat_removes_what_it_saved_after_everything_was_deleted(app, tab):
	"""A tab behind another one can be slow. It then notices late that nobody looks at it any more, and saves what was seen."""
	with serve_app(app) as base:
		tab.goto(base, CHAT)
		tab.js("window.before = true; localStorage.setItem('playground.saved', '[]')")
		with another_tab(tab, f'{base}privacy#ko') as privacy:
			privacy.js("new BroadcastChannel('forget').postMessage('everything')")
			back_in(tab, f'!window.before && {CHAT}')
			assert tab.js("localStorage.getItem('playground.saved')") is None


def test_one_press_deletes_nothing_and_the_button_forgets_it(app, tab):
	with serve_app(app) as base:
		tab.goto(base, CHAT)
		submit(tab, 'a question to keep')
		shows(tab, 'Done.', '#app')
		tab.goto(f'{base}privacy#en', '!!document.querySelector(".forget")')
		click(tab, '#en .forget button')
		shows(tab, 'Really delete everything?', '#en .forget button')
		shows(tab, 'Delete everything saved', '#en .forget button')
		assert chats(tab) == 1


def test_a_failure_is_told_and_leaves_this_browser_as_it_was(app, tab):
	async def broken(*args):
		raise RuntimeError

	with serve_app(app) as base:
		tab.goto(base, CHAT)
		tab.js("localStorage.setItem('playground.saved', '[]')")
		app.state.forget = broken
		tab.goto(f'{base}privacy#en', '!!document.querySelector(".forget")')
		click(tab, '#en .forget button')
		click(tab, '#en .forget button')
		shows(tab, 'Couldn’t delete it', '#en .forget')
		shows(tab, 'Delete everything saved', '#en .forget button')
		assert tab.js("localStorage.getItem('playground.saved')") == '[]'


def test_the_address_chooses_the_language_also_for_a_place_inside_the_text(app, tab):
	seen = '[...document.querySelectorAll("article")].filter((a) => a.checkVisibility()).map((a) => a.id).join()'
	with serve_app(app) as base:
		for end, language in [('', 'ko'), ('#ko', 'ko'), ('#ko-delete', 'ko'), ('#en', 'en'), ('#en-delete', 'en')]:
			tab.goto('about:blank')
			tab.goto(f'{base}privacy{end}', '!!document.querySelector(".forget")')
			assert tab.js(seen) == language, end
			if end in ('#ko', '#en'):
				assert tab.js('scrollY') == 0, 'the page starts at its top'
