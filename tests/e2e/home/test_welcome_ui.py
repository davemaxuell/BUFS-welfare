"""The BUFS tour works on each visit and never operates the live controls behind its examples."""

from itertools import pairwise

import pytest

from app.core.spending import DailyLimits
from app.research.search import public_search
from tests.support.chat_page import draft, idle_driver, local_chat, press_escape, seed, tap, wait_for
from tests.support.chrome import another_tab
from tests.support.google import MadeUpGoogle

pytestmark = pytest.mark.browser
OPEN = "!!document.querySelector('#welcome:modal')"
DEMO = "document.querySelector('#welcome-demo').shadowRoot"
JUMP = "document.querySelector('#welcome-jump')"
SEEK = "document.querySelector('#welcome-seek')"
SLIDES = ['welcome', 'ask', 'skills', 'tasks', 'overview']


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


def reload_app(tab, base):
	tab.js('window.old = true')
	tab.goto(base, '!window.old')


def key(tab, name, code, text=''):
	tab.send('Input.dispatchKeyEvent', type='keyDown', key=name, code=name, windowsVirtualKeyCode=code, text=text)
	tab.send('Input.dispatchKeyEvent', type='keyUp', key=name, code=name, windowsVirtualKeyCode=code)


def seek(tab, position):
	tab.js(f"{SEEK}.value = {position}; {SEEK}.dispatchEvent(new Event('input'))")
	wait_for(tab, f"!!{DEMO}?.querySelector('.walkthrough')")
	return tab.js(f"{DEMO}.querySelector('.walkthrough').dataset.feature")


def find_example(tab, feature):
	for position in range(1 + int(tab.js(f'{SEEK}.max'))):
		if seek(tab, position) == feature:
			return
	pytest.fail(f'{feature} is missing from the demo')


def test_the_description_sits_above_centre_and_the_tour_buttons_share_the_row(visit):
	tab, base = visit
	tab.goto(base)
	background = "getComputedStyle(document.querySelector('.welcome-stage')).backgroundImage"
	gradient = tab.js(background)
	assert 'linear-gradient' in gradient
	assert tab.js("""(() => {
		const box = selector => document.querySelector(selector).getBoundingClientRect();
		const tour = box('#welcome');
		return box('.welcome-switch').top + box('.welcome-copy').bottom < tour.top + tour.bottom;
	})()""")
	key(tab, 'End', 35)
	assert tab.js(f'{JUMP}.value') == 'overview'
	for enlarged in (False, True):
		if enlarged:
			tap(tab, '#welcome-size')
		assert tab.js(background) == gradient
		back, forward = tab.js(
			"[...document.querySelectorAll('.welcome-actions .large')].map(b => [b.offsetWidth, b.offsetHeight])"
		)
		assert back == forward


def test_the_greeting_and_messages_arrive_in_order_without_holding_up_the_controls(visit):
	tab, base = visit
	tab.goto(base)
	press_escape(tab)
	wait_for(tab, "document.activeElement.id === 'ask-text'")
	# Replay and inspect the entrance on one browser turn so even a busy computer sees the start.
	stages = tab.js("""(() => {
		document.querySelector('#welcome-replay').click();
		const dialog = document.querySelector('#welcome');
		const title = document.querySelector('#welcome-title');
		const info = document.querySelector('#welcome-info');
		const bubbles = Array.from(document.querySelectorAll('#welcome-questions li'), row => row.firstElementChild);
		const next = document.querySelector('#welcome-next');
		const motions = dialog.getAnimations({subtree:true}).filter(a => a.animationName);
		const sample = time => {
			for (const a of motions) {
				a.pause();
				a.currentTime = time;
			}
			const opacity = element => Number(getComputedStyle(element).opacity);
			return [opacity(title), opacity(info), bubbles.map(opacity), next.offsetTop, next.disabled];
		};
		return [sample(120), sample(900), sample(4000), sample(500)];
	})()""")
	early, middle, end, _ = stages
	assert early[0] > early[1]
	assert middle[2][0] == 1 and middle[2][-1] == 0
	assert end[:3] == [1, 1, [1] * 6]
	assert all(row[3:] == [early[3], False] for row in stages)
	key(tab, 'ArrowRight', 39)
	assert tab.js(f'{JUMP}.value') == 'ask'
	wait_for(tab, f"!!{DEMO}?.querySelector('.composer-row')")
	key(tab, 'Home', 36)
	assert tab.js("document.querySelector('#welcome-questions').checkVisibility()")
	assert tab.js("""[...document.querySelectorAll('#welcome-questions li')].every(row =>
		!row.getAnimations({subtree:true}).length && getComputedStyle(row.firstElementChild).opacity === '1')""")
	press_escape(tab)
	wait_for(tab, "document.activeElement.id === 'settings-toggle'")


def test_the_opening_conversation_keeps_its_pace_while_a_change_of_slide_is_quick(visit):
	"""The shared times are for what answers a tap. A conversation that took them over would rush past."""
	tab, base = visit
	tab.goto(base)
	press_escape(tab)
	wait_for(tab, "document.activeElement.id === 'ask-text'")
	starts = tab.js("""(() => {
		document.querySelector('#welcome-replay').click();
		return [...document.querySelectorAll('.welcome-message')].map((one) => one.getAnimations()[0].effect.getComputedTiming().delay);
	})()""")
	assert [round(later - one) for one, later in pairwise(starts)] == [300] * 5
	slides = tab.js("""(() => {
		document.querySelector('#welcome-next').click();
		return [...document.querySelectorAll('.welcome-copy, #welcome-demo')].flatMap((one) => one.getAnimations())
			.map((one) => one.effect.getComputedTiming().duration);
	})()""")
	assert slides and max(slides) <= 200


def test_switching_examples_keeps_the_last_view_until_the_next_is_ready(visit):
	tab, base = visit
	tab.goto(base)
	key(tab, 'ArrowRight', 39)
	wait_for(tab, f"{DEMO}?.querySelector('.walkthrough[data-feature=ask]')?.getAnimations({{subtree:true}}).length > 0")
	assert tab.js("""(() => {
		const tree = document.querySelector('#welcome-demo').shadowRoot;
		const previous = tree.querySelector('.walkthrough');
		window.firstAnimations = previous.getAnimations({subtree:true});
		const next = document.querySelector('#welcome-next');
		next.click();
		return previous.isConnected;
	})()""")
	key(tab, 'ArrowRight', 39)
	key(tab, 'ArrowLeft', 37)
	wait_for(
		tab,
		f"{DEMO}.querySelectorAll('.walkthrough').length === 1 && !!{DEMO}.querySelector('.walkthrough[data-feature=skills]')",
	)
	assert tab.js("firstAnimations.length > 0 && firstAnimations.every(a => a.playState === 'idle')")
	tab.send('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
	wait_for(tab, f"{DEMO}.querySelectorAll('.demo-scene').length === 1")
	assert tab.js("!document.querySelector('#welcome').getAnimations({subtree:true}).length")
	assert tab.js(f"!{DEMO}.querySelector('.walkthrough').getAnimations({{subtree:true}}).length")
	press_escape(tab)
	wait_for(tab, f"!{DEMO}.querySelector('.walkthrough')")


def test_four_presses_open_one_combined_demo_that_can_be_scrubbed_or_finished_immediately(visit):
	tab, base = visit
	tab.goto(base)
	assert tab.js(f'[...{JUMP}.options].map(o => o.value)') == SLIDES
	for slide in SLIDES[:-1]:
		assert tab.js(f'{JUMP}.value') == slide
		assert tab.js(f'{SEEK}.hidden')
		tap(tab, '#welcome-next')
	assert tab.js(f'{JUMP}.value') == 'overview'
	assert tab.js(f'{SEEK}.checkVisibility()')
	assert tab.js("document.querySelectorAll('.welcome-dots span').length") == 5
	assert tab.js("document.querySelector('#welcome-step').textContent") == '5 / 5'
	first = tab.js(f'{SEEK}.ariaValueText')
	wait_for(tab, f'{SEEK}.valueAsNumber > 0')
	assert tab.js(f'{SEEK}.ariaValueText') != first
	assert tab.js(f'{JUMP}.value') == 'overview'
	assert seek(tab, 1) == 'eclass'
	assert tab.js(f"!!{DEMO}.querySelector('.eclass-list')")
	assert tab.js("document.querySelector('#welcome-demo').hasAttribute('data-paused')")
	tab.js(f'{SEEK}.focus()')
	key(tab, 'End', 35)
	wait_for(tab, f"!!{DEMO}.querySelector('#recent-list')")
	assert tab.js(f'{SEEK}.value === {SEEK}.max')
	key(tab, 'ArrowLeft', 37)
	assert tab.js(f'{SEEK}.valueAsNumber === Number({SEEK}.max) - 1')
	assert tab.js(f'{JUMP}.value') == 'overview'
	tap(tab, '#welcome-back')
	assert tab.js(f"{JUMP}.value === 'tasks' && {SEEK}.hidden")
	wait_for(tab, f"!!{DEMO}.querySelector('#task-dashboard')")
	tap(tab, '#welcome-next')
	assert tab.js(f'{SEEK}.valueAsNumber') == 0
	tap(tab, '#welcome-next')
	wait_for(tab, f"!{OPEN} && !{DEMO}.querySelector('.walkthrough')")
	assert draft(tab) == ''
	assert tab.js("fetch('/api/conversations').then(r => r.json())") == []


def test_the_invitation_returns_after_close_escape_or_done_even_if_the_old_tour_was_seen(visit):
	tab, base = visit
	tab.goto(base + 'privacy')
	tab.js("localStorage.setItem('playground.welcomeSeen', '1')")
	tab.goto(base)
	assert tab.js(OPEN)
	assert tab.js("document.querySelectorAll('#welcome-questions li').length >= 6")
	assert not tab.js("!!document.querySelector('#welcome .campus')")
	assert tab.js("document.activeElement.id === 'welcome-next' && document.querySelector('#welcome-back').disabled")
	tap(tab, '#welcome-close')
	wait_for(tab, "document.activeElement.id === 'ask-text'")
	reload_app(tab, base)
	assert tab.js(OPEN)
	press_escape(tab)
	wait_for(tab, "document.activeElement.id === 'ask-text'")
	reload_app(tab, base)
	assert tab.js(OPEN)
	key(tab, 'End', 35)
	assert tab.js(f'{JUMP}.selectedIndex === {JUMP}.length - 1')
	tap(tab, '#welcome-next')
	wait_for(tab, "document.activeElement.id === 'ask-text'")
	reload_app(tab, base)
	assert tab.js(OPEN)


def test_hide_for_today_is_shared_by_tabs_replayable_and_expires_at_midnight_in_korea(visit):
	tab, base = visit
	tab.send('Emulation.setTimezoneOverride', timezoneId='America/Los_Angeles')
	tab.send('Page.enable')
	clock = """{
			const RealDate = Date;
			window.Date = class extends RealDate {
				constructor(...args) {
					super(...(args.length ? args : [localStorage.getItem('clock') || '2027-01-02T14:59:59Z']));
				}
			};
		}"""
	override = tab.send('Page.addScriptToEvaluateOnNewDocument', source=clock)
	try:
		tab.goto(base)
		assert tab.js('new Date().toISOString()') == '2027-01-02T14:59:59.000Z'
		tap(tab, '#welcome-next')
		tap(tab, '#welcome-today')
		assert not tab.js(OPEN)
		assert tab.js("localStorage.getItem('playground.welcomeSeen')") == '2027-01-02'
		reload_app(tab, base)
		assert not tab.js(OPEN)
		tap(tab, '#settings-toggle')
		tap(tab, '#welcome-replay')
		assert tab.js(OPEN)
		press_escape(tab)
		wait_for(tab, "document.activeElement.id === 'settings-toggle'")
		with another_tab(tab, 'about:blank') as other:
			other.send('Page.enable')
			other.send('Page.addScriptToEvaluateOnNewDocument', source=clock)
			other.goto(base)
			assert not other.js(OPEN)
		tab.js("localStorage.setItem('clock', '2027-01-02T15:00:00Z')")
		reload_app(tab, base)
		assert tab.js('new Date().toISOString()') == '2027-01-02T15:00:00.000Z'
		assert tab.js(OPEN)
	finally:
		tab.send('Page.removeScriptToEvaluateOnNewDocument', identifier=override['identifier'])
		tab.send('Emulation.setTimezoneOverride', timezoneId='')


def test_jump_back_and_pause_do_not_send_the_example_or_change_the_real_composer(visit):
	tab, base = visit
	tab.goto(base)
	key(tab, 'Enter', 13, '\r')
	assert tab.js("document.querySelector('#welcome-demo').checkVisibility()")
	wait_for(tab, f"!!{DEMO}?.querySelector('.composer-row')")
	animations = f"{DEMO}.querySelector('.walkthrough').getAnimations({{subtree:true}})"
	wait_for(tab, f"{animations}.some(a => a.playState === 'running' && a.effect.getTiming().iterations === Infinity)")
	tap(tab, '#welcome-pause')
	assert tab.js(f"{animations}.every(a => a.playState === 'paused')")
	tap(tab, '#welcome-pause')
	assert tab.js(f"{animations}.some(a => a.playState === 'running')")
	tap(tab, '#welcome-back')
	assert tab.js("document.querySelector('#welcome-questions').checkVisibility()")
	tab.js(f"{JUMP}.value = 'skills'; {JUMP}.dispatchEvent(new Event('change'))")
	wait_for(tab, f"!!{DEMO}.querySelector('.application-plan')")
	assert tab.js(f"/교환학생|exchange/i.test({DEMO}.querySelector('.application-plan').innerText)")
	assert tab.js(f"{DEMO}.querySelectorAll('.skill-option').length >= 4")
	assert tab.js(f'{DEMO}.host.inert')
	assert not tab.js("!!document.querySelector('#turns .application-plan')")
	key(tab, 'ArrowLeft', 37)
	assert tab.js(f'{JUMP}.selectedIndex') == 1
	key(tab, 'ArrowRight', 39)
	assert tab.js(f'{JUMP}.value') == 'skills'
	key(tab, 'Tab', 9)
	assert tab.js("document.activeElement.id === 'welcome-close' && document.activeElement.matches(':focus-visible')")
	press_escape(tab)
	wait_for(tab, "document.activeElement.id === 'ask-text'")
	assert draft(tab) == ''
	assert tab.js("fetch('/api/conversations').then(r => r.json())") == []


def test_enlarging_a_phone_example_keeps_it_paused_and_the_controls_in_reach(visit):
	tab, base = visit
	tab.send('Emulation.setDeviceMetricsOverride', width=360, height=640, deviceScaleFactor=1, mobile=True)
	tab.goto(base)
	tap(tab, '#welcome-next')
	screen = f"{DEMO}?.querySelector('.walkthrough')"
	wait_for(tab, f'{screen}?.getAnimations({{subtree:true}}).length > 0')
	tap(tab, '#welcome-pause')
	height = f'{screen}.getBoundingClientRect().height'
	normal = tab.js(height)
	tap(tab, '#welcome-size')
	wait_for(tab, f'{height} > {normal + 40}')
	assert tab.js(f"{screen}.querySelectorAll('.demo-cursor').length") == 1
	assert tab.js(f"{screen}.getAnimations({{subtree:true}}).every(a => a.playState === 'paused')")
	tap(tab, '#welcome-next')
	wait_for(tab, f"!!{DEMO}.querySelector('.application-plan')")
	wait_for(tab, f'{screen}.getAnimations({{subtree:true}}).length > 0')
	assert tab.js(f"{screen}.getAnimations({{subtree:true}}).every(a => a.playState === 'paused')")
	assert tab.js(f"getComputedStyle({DEMO}.querySelector('.application-plan').closest('.demo-scene')).opacity") == '1'
	tap(tab, '#welcome-size')
	wait_for(tab, f'Math.abs({height} - {normal}) < 1')
	tap(tab, '#welcome-today')
	assert not tab.js(OPEN)


def test_the_sign_in_message_comes_first_then_the_tour_includes_available_features(fresh_chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(public_search, 'credentials', lambda: 'made-up-key')
	tab, _ = fresh_chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver, google=MadeUpGoogle().client()) as base:
		try:
			# The app removes the error fragment after restoring the page.
			tab.goto(base + '#sign-in-failed', final_url=base)
			assert tab.js("document.querySelector('#sign-in').open")
			assert not tab.js(OPEN)
			tap(tab, '#sign-in-close')
			wait_for(tab, OPEN)
			assert tab.js(f'[...{JUMP}.options].map(o => o.value)') == SLIDES
			key(tab, 'End', 35)
			for feature, selector in [('roadmap', '.road-stop'), ('account', '.google-button')]:
				find_example(tab, feature)
				wait_for(tab, f"!!{DEMO}?.querySelector('{selector}')")
				assert tab.js(f"{DEMO}.querySelectorAll('a[href], form').length") == 0
			assert tab.js('location.href') == base
			assert not tab.js("document.querySelector('#sign-in').open")
		finally:
			tab.goto('about:blank')


def test_the_daily_limit_example_uses_made_up_counts_and_leaves_the_real_bar_untouched(fresh_chrome, tmp_path):
	tab, _ = fresh_chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver, daily_limits=DailyLimits(student=1)) as base:
		try:
			tab.goto(base)
			bar = "document.querySelector('#daily-limit')"
			assert tab.js(f'{bar}.checkVisibility()')
			before = tab.js(f'{bar}.outerHTML')
			assert tab.js(f'[...{JUMP}.options].map(o => o.value)') == SLIDES
			key(tab, 'End', 35)
			find_example(tab, 'limit')
			wait_for(tab, f"!!{DEMO}?.querySelector('.daily-limit[data-left=little]')")
			assert tab.js(f"[...{DEMO}.querySelectorAll('.daily-limit')].map(row => row.dataset.left)") == ['enough', 'little']
			tap(tab, '#welcome-close')
			assert tab.js(f'{bar}.outerHTML') == before
			assert draft(tab) == ''
		finally:
			tab.goto('about:blank')


def test_the_tour_also_opens_over_a_restored_draft_or_conversation_without_replacing_it(visit):
	tab, base = visit
	tab.goto(base + 'privacy')
	tab.js("""sessionStorage.setItem('playground.signIn', JSON.stringify({draft:'Keep my question', attached:[]}))""")
	tab.goto(base)
	assert tab.js(OPEN)
	tap(tab, '#welcome-close')
	assert draft(tab) == 'Keep my question'
	message = seed(tab, 'An earlier question')
	url = f'{base}t/{message["message_id"]}'
	tab.goto(url, '!!document.querySelector(".answer")')
	assert tab.js(OPEN)
	tap(tab, '#welcome-today')
	reload_app(tab, url)
	wait_for(tab, '!!document.querySelector(".answer")')
	assert not tab.js(OPEN)
	assert tab.js("document.querySelector('.student').innerText") == 'An earlier question'


def test_the_tour_works_although_the_chat_before_is_still_loading(visit):
	tab, base = visit
	tab.goto(base)  # Get the browser cookie before seeding a conversation.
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


def test_the_tour_opens_on_a_chat_link_and_only_returns_after_a_full_reload(visit):
	"""A new chat, Back and a second new chat all stay in the same document."""
	tab, base = visit
	tab.goto(base)  # Get the browser cookie before seeding a conversation.
	message = seed(tab, 'An earlier question')
	tab.goto(f'{base}t/{message["message_id"]}', '!!document.querySelector(".answer")')
	wait_for(tab, OPEN)
	press_escape(tab)
	wait_for(tab, f'!{OPEN}')
	tab.js('window.same = true')
	tap(tab, '#new-question')
	wait_for(tab, "location.pathname === '/' && document.activeElement.id === 'ask-text'")
	assert tab.js('window.same') and not tab.js(OPEN)
	tab.js('history.back()')
	wait_for(tab, "location.pathname !== '/' && !!document.querySelector('.answer')")
	assert tab.js('window.same') and not tab.js(OPEN)
	tap(tab, '#new-question')
	wait_for(tab, "location.pathname === '/' && document.activeElement.id === 'ask-text'")
	assert tab.js('window.same') and not tab.js(OPEN)
	reload_app(tab, base)
	assert tab.js(OPEN)


@pytest.mark.parametrize(
	('lang', 'theme', 'width', 'height'),
	[
		('ko', 'light', 360, 640),
		('en', 'dark', 320, 568),
		('en', 'light', 640, 320),
		('en', 'light', 480, 320),
		('ko', 'dark', 560, 320),
	],
)
def test_a_short_screen_keeps_every_feature_readable_without_motion(visit, lang, theme, width, height):
	tab, base = visit
	tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=True)
	tab.send('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
	tab.goto(base + 'privacy')
	tab.js(f"localStorage.setItem('playground.lang','{lang}'); localStorage.setItem('playground.theme','{theme}')")
	tab.goto(base)
	assert tab.js(OPEN)
	tab.js('document.fonts.ready.then(() => true)')
	assert tab.js("""(() => {
		const first = document.querySelector('.welcome-message').getBoundingClientRect();
		const close = document.querySelector('#welcome-close').getBoundingClientRect();
		return first.top >= close.bottom || first.right <= close.left;
	})()""")
	assert ('오늘 그만 보기' if lang == 'ko' else 'Hide for today') in tab.js("document.querySelector('#welcome').innerText")
	slides = tab.js(f'[...{JUMP}.options].map(o => o.value)')
	assert slides == SLIDES
	top = tab.js("document.querySelector('#welcome-next').getBoundingClientRect().top")
	titles = set()
	for slide in slides:
		assert tab.js(f'{JUMP}.value') == slide
		titles.add(tab.js("document.querySelector('#welcome-title').innerText"))
		assert tab.js("document.querySelector('#welcome-next').getBoundingClientRect().top") == pytest.approx(top, abs=0.5)
		assert tab.js("""(() => {
			const tour = document.querySelector('#welcome');
			const next = tour.querySelector('#welcome-next').getBoundingClientRect();
			const back = tour.querySelector('#welcome-back').getBoundingClientRect();
			if (Math.abs(next.width - back.width) > 0.5 || next.height !== back.height) return false;
			const text = document.createRange();
			for (const id of ['welcome-back', 'welcome-next']) {
				text.selectNodeContents(document.getElementById(id));
				if (text.getClientRects().length !== 1) return false;
			}
			return tour.scrollWidth <= tour.clientWidth && tour.scrollHeight <= tour.clientHeight
				&& next.bottom <= innerHeight && !tour.getAnimations({subtree:true}).length;
		})()"""), slide
		if slide != 'welcome':
			assert not tab.js("/Example|Demo ·|사용 예시/.test(document.querySelector('.welcome-stage').innerText)")
		if slide == 'skills':
			assert ('/준비' if lang == 'ko' else '/checklist') in tab.js("document.querySelector('#welcome-info').innerText")
		if slide == 'overview':
			features = []
			expected = {
				'ask',
				'skills',
				'thorough',
				'notices',
				'watches',
				'tasks',
				'calendar',
				'profile',
				'portal',
				'timetable',
				'eclass',
				'library',
				'rooms',
				'recent',
			}
			if tab.js("document.documentElement.hasAttribute('data-roadmap')"):
				expected.add('roadmap')
			for position in range(1 + int(tab.js(f'{SEEK}.max'))):
				features.append(seek(tab, position))
				assert tab.js(f"{DEMO}.querySelectorAll('.demo-scene').length") == 1
				assert tab.js(f"{DEMO}.querySelector('.walkthrough').getAnimations({{subtree:true}}).length") == 0
				assert tab.js(f"{DEMO}.querySelectorAll('a[href], form').length") == 0
				label = tab.js(f'{SEEK}.ariaValueText')
				assert label and label not in tab.js("document.querySelector('.welcome-stage').innerText")
			assert tab.js("document.querySelector('#welcome-pause').hidden")
			assert set(features) == expected and len(features) == len(expected)
			seek(tab, features.index('thorough'))
			assert tab.js(f"{DEMO}.querySelector('#thorough-switch').ariaChecked") == 'true'
			assert tab.js(f"{DEMO}.querySelector('#thorough-hint').checkVisibility()")
			assert tab.js("document.querySelector('#thorough-switch').ariaChecked") == 'false'
		elif slide != 'welcome':
			wait_for(tab, f"!!{DEMO}?.querySelector('.walkthrough[data-feature={slide}]')")
			assert tab.js(f"{DEMO}.querySelectorAll('.demo-scene').length") == 1
			assert tab.js(f"{DEMO}.querySelector('.walkthrough').getAnimations({{subtree:true}}).length") == 0
			assert tab.js("document.querySelector('#welcome-pause').hidden")
		tap(tab, '#welcome-next')
	assert len(titles) == len(slides)
	assert not tab.js(OPEN)
	assert draft(tab) == ''
