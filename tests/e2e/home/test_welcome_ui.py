"""The welcome tour demonstrates a question without asking one or obscuring a returning student's work."""

import pytest

from tests.support.chat_page import draft, idle_driver, local_chat, press_escape, seed, tap, wait_for

pytestmark = pytest.mark.browser
OPEN = "!!document.querySelector('#welcome:modal')"


@pytest.fixture
def visit(fresh_chrome, tmp_path):
	tab, _ = fresh_chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		try:
			yield tab, base
		finally:
			tab.goto('about:blank')
			tab.send('Emulation.clearDeviceMetricsOverride')
			tab.send('Emulation.setEmulatedMedia', features=[])


def test_the_two_steps_replay_without_sending_a_question_and_dismissal_survives_reload(visit):
	tab, base = visit
	tab.goto(base)
	assert tab.js(OPEN)
	assert tab.js("document.activeElement.id === 'welcome-next' && document.querySelector('#welcome-back').disabled")
	tap(tab, '#welcome-next')
	assert tab.js("document.querySelector('#welcome-demo').checkVisibility()")
	assert tab.js("/교환학생|exchange/i.test(document.querySelector('#welcome-demo').innerText)")
	animations = "document.querySelector('#welcome-demo').getAnimations({subtree:true})"
	assert tab.js(f"{animations}.some(a => a.playState === 'running' && a.effect.getTiming().iterations === Infinity)")
	tap(tab, '#welcome-pause')
	assert tab.js(f"{animations}.every(a => a.playState === 'paused')")
	tap(tab, '#welcome-pause')
	assert tab.js(f"{animations}.some(a => a.playState === 'running')")
	tap(tab, '#welcome-back')
	assert tab.js("document.querySelector('#welcome-questions').checkVisibility()")
	tap(tab, '#welcome-next')
	tap(tab, '#welcome-next')
	wait_for(tab, "document.activeElement.id === 'ask-text'")
	assert not tab.js(OPEN)
	assert tab.js("fetch('/api/conversations').then(r => r.json())") == []
	tab.js('window.old = true')
	tab.goto(base, '!window.old')
	assert not tab.js(OPEN)
	tap(tab, '#settings-toggle')
	tap(tab, '#welcome-replay')
	assert tab.js(OPEN)
	press_escape(tab)
	wait_for(tab, "document.activeElement.id === 'settings-toggle'")


def test_the_keyboard_stays_in_the_tour_and_escape_returns_to_the_question(visit):
	tab, base = visit
	tab.goto(base)
	tab.send('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', windowsVirtualKeyCode=13, text='\r')
	tab.send('Input.dispatchKeyEvent', type='keyUp', key='Enter', code='Enter', windowsVirtualKeyCode=13)
	assert tab.js("document.querySelector('#welcome-demo').checkVisibility()")
	for kind in ('keyDown', 'keyUp'):
		tab.send('Input.dispatchKeyEvent', type=kind, key='Tab', code='Tab', windowsVirtualKeyCode=9)
	assert tab.js("document.activeElement.id === 'welcome-close' && document.activeElement.matches(':focus-visible')")
	press_escape(tab)
	wait_for(tab, "document.activeElement.id === 'ask-text'")
	assert draft(tab) == ''


def test_a_draft_after_sign_in_and_a_conversation_link_take_priority_over_the_tour(visit):
	tab, base = visit
	tab.goto(base + 'privacy')
	tab.js("""sessionStorage.setItem('playground.signIn', JSON.stringify({draft:'Keep my question', attached:[]}))""")
	tab.goto(base)
	assert draft(tab) == 'Keep my question'
	assert not tab.js(OPEN)
	message = seed(tab, 'An earlier question')
	tab.goto(f'{base}t/{message["message_id"]}', '!!document.querySelector(".answer")')
	assert not tab.js(OPEN)
	tab.goto(base)
	assert tab.js(OPEN)
	tap(tab, '#welcome-close')
	wait_for(tab, "document.activeElement.id === 'ask-text'")


def test_the_tour_works_although_the_chat_before_is_still_loading(visit):
	tab, base = visit
	tab.goto(base)  # brings the cookie. Nobody closes the tour, so the next home screen still counts as the first.
	message = seed(tab, 'An earlier question')
	tab.send('Page.enable')
	script = tab.send(
		'Page.addScriptToEvaluateOnNewDocument',
		source="""const real = window.fetch;
			window.fetch = (url, options) => String(url).startsWith('/api/messages/') ? new Promise(() => {}) : real(url, options);""",
	)
	try:
		tab.goto(f'{base}t/{message["message_id"]}', '!!document.querySelector("#ask-text")')
		tab.js("document.querySelector('a.brand').click()")
		wait_for(tab, OPEN)
		tap(tab, '#welcome-next')
		assert tab.js("document.querySelector('#welcome-demo').checkVisibility()")
		tap(tab, '#welcome-close')
		assert not tab.js(OPEN)
	finally:
		tab.send('Page.removeScriptToEvaluateOnNewDocument', identifier=script['identifier'])


def test_the_first_new_chat_after_a_conversation_link_opens_the_tour(visit):
	"""The page goes to the home screen without a load, so the tour cannot wait for one."""
	tab, base = visit
	tab.goto(base)  # brings the cookie. Nobody closes the tour, so the next home screen still counts as the first.
	message = seed(tab, 'An earlier question')
	tab.goto(f'{base}t/{message["message_id"]}', '!!document.querySelector(".answer")')
	assert not tab.js(OPEN)
	tab.js('window.same = true')
	tap(tab, '#new-question')
	wait_for(tab, OPEN)
	assert tab.js('window.same && location.pathname') == '/'
	press_escape(tab)
	wait_for(tab, f"!{OPEN} && document.activeElement.id === 'ask-text'")
	tab.js('history.back()')
	wait_for(tab, "location.pathname !== '/' && !!document.querySelector('.answer')")
	tap(tab, '#new-question')
	wait_for(tab, "location.pathname === '/' && document.activeElement.id === 'ask-text'")
	assert not tab.js(OPEN), 'once is enough'


@pytest.mark.parametrize(
	('lang', 'theme', 'width', 'height'), [('ko', 'light', 360, 640), ('en', 'dark', 320, 568), ('en', 'light', 640, 320)]
)
def test_a_short_screen_keeps_both_steps_readable_without_motion(visit, lang, theme, width, height):
	tab, base = visit
	tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=True)
	tab.send('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
	tab.goto(base + 'privacy')
	tab.js(f"localStorage.setItem('playground.lang','{lang}'); localStorage.setItem('playground.theme','{theme}')")
	tab.goto(base)
	assert tab.js(OPEN)
	tab.js('document.fonts.ready.then(() => true)')
	top = tab.js("document.querySelector('#welcome-next').getBoundingClientRect().top")
	for title in ('AI', '/준비' if lang == 'ko' else '/checklist'):
		assert title in tab.js("document.querySelector('#welcome').innerText")
		assert tab.js("document.querySelector('#welcome-next').getBoundingClientRect().top") == top
		assert tab.js("""(() => {
			const tour = document.querySelector('#welcome');
			const next = tour.querySelector('#welcome-next').getBoundingClientRect();
			return tour.scrollWidth <= tour.clientWidth && tour.scrollHeight <= tour.clientHeight
				&& next.bottom <= innerHeight && !tour.getAnimations({subtree:true}).length;
		})()""")
		tap(tab, '#welcome-next')
	assert not tab.js(OPEN)
