"""The side menu as a whole, in a real headless browser: its sections, its scrolling and what stays in reach."""

import base64
import io
import time

import pytest
from PIL import Image

from app.features.academic_calendar import academic
from app.features.notices import routes as notices_routes
from tests.support.calendar import AFTER, FIRST, LAST, event, feed
from tests.support.chat_page import MENU_OPEN, idle_driver, local_chat, seed, tap, wait_for

pytestmark = pytest.mark.browser

PANEL = "document.querySelector('#notice-panel')"
SETTLED = f"{PANEL}.getAnimations({{ subtree: true }}).every((animation) => animation.playState !== 'running')"


@pytest.fixture
def menu(chrome, tmp_path, monkeypatch):
	"""Opens the page with ten notices, a calendar and one saved chat. Gives a function that sets which sections are open."""
	notices = [
		{
			'key': f'fake:{i}',
			'url': 'https://www.bufs.ac.kr/x',
			'board': {'ko': '공지', 'en': 'Notices'},
			'title': {'ko': f'{i}번 공지', 'en': f'A notice with a title long enough for two lines of the menu, number {i}'},
			'posted': FIRST.isoformat(),
			'deadline': None,
			'edited': None,
		}
		for i in range(10)
	]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': notices, 'checking': False})
	monkeypatch.setattr(
		academic,
		'view',
		lambda: feed(*(event(f'Event {i}', FIRST, LAST) for i in range(4)), event('Later', AFTER, AFTER)),
	)
	tab, _ = chrome

	def lay(*names, width=1280, height=720, chats=0):
		tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
		tab.goto(base, '!!document.querySelector("#ask-text")')
		tab.js("document.querySelector('[data-lang=en]').click()")
		wait_for(
			tab,
			"document.querySelectorAll('#notice-list > li').length === 10 && document.querySelectorAll('#calendar-events li').length === 4",
		)
		tab.js(f"document.querySelector('#recent-list').style.minHeight = '{chats}px'; true")
		for name in ('recent', 'notice', 'calendar'):
			tab.js(f"document.querySelector('#{name}-disclosure').open = {str(name in names).lower()}")
		wait_for(tab, SETTLED)
		return tab

	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		seed(tab, 'A saved chat')
		try:
			yield lay
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')
			tab.send('Emulation.setEmulatedMedia', features=[])


def top(tab, selector):
	return tab.js(f"document.querySelector('{selector}').getBoundingClientRect().top")


@pytest.mark.parametrize('chats', [200, 3000])
def test_folding_a_section_beside_open_chats_moves_its_heading_one_way(menu, chats):
	tab = menu('recent', 'notice', height=900, chats=chats)
	heading = '#notice-disclosure > summary'
	for _ in range(2):  # folds, then opens again
		tab.js(f"""window.tops = []; (function look() {{
			tops.push(document.querySelector('{heading}').getBoundingClientRect().top);
			if (tops.length < 400) requestAnimationFrame(look);
		}})()""")
		tap(tab, heading)
		wait_for(tab, SETTLED)
		tops = tab.js('(() => { const kept = tops.slice(); tops.length = 400; return kept; })()')
		low, high = sorted((tops[0], tops[-1]))
		assert low - 4 <= min(tops) and max(tops) <= high + 4, (
			f'it leaps from {tops[0]} by way of {min(tops)} and {max(tops)} to {tops[-1]}'
		)
		assert tab.js(f'{PANEL}.scrollHeight - {PANEL}.clientHeight') <= 0 or tab.js(
			"document.querySelector('#notice-disclosure').open"
		)


@pytest.mark.parametrize(('start', 'shift'), [('#menu-profile', 8), ('#recent-disclosure > summary', 0)])
def test_moving_by_keyboard_never_hides_the_focus_behind_a_heading_or_the_profile(menu, start, shift):
	tab = menu('recent', 'notice', 'calendar', height=600)
	tab.js(f"{PANEL}.scrollTop = {99999 if shift else 0}; document.querySelector('{start}').focus()")
	covered = """(() => {
		const at = document.activeElement;
		if (!document.querySelector('#notice-panel').contains(at)) return null;
		const { left, top, width, height } = at.getBoundingClientRect();
		const seen = document.elementFromPoint(left + width / 2, top + height / 2);
		return [at.contains(seen) || Boolean(seen?.contains(at)), at.id || at.className || at.tagName];
	})()"""
	stops = []
	for _ in range(120):
		for kind in ('keyDown', 'keyUp'):
			tab.send('Input.dispatchKeyEvent', type=kind, key='Tab', code='Tab', windowsVirtualKeyCode=9, modifiers=shift)
		stop = tab.js(covered)
		if stop is None:
			break
		stops.append(stop)
	assert len(stops) > 30
	assert [name for seen, name in stops if not seen] == []
	assert shift or stops[-1][1] == 'menu-profile', 'it is the last stop of the menu'


def test_a_section_folded_from_its_stuck_heading_keeps_the_heading_in_place(menu):
	tab = menu('notice', 'calendar', width=1000, height=600)
	tab.js(f"{PANEL}.scrollTop = document.querySelector('#notice-disclosure').offsetTop + 700")
	heading = '#notice-disclosure > summary'
	before = top(tab, heading)
	tap(tab, heading)
	wait_for(tab, SETTLED)
	assert not tab.js("document.querySelector('#notice-disclosure').open")
	assert abs(top(tab, heading) - before) <= 12


def test_the_chats_scrollbar_is_whole(menu):
	tab = menu('recent', 'notice', chats=3000)
	right = "document.querySelector('{}').getBoundingClientRect().right"
	assert tab.js(right.format('#recent-disclosure .notice-body')) <= tab.js(right.format('#recent-disclosure')), (
		'the section cuts what is past its edge'
	)
	assert tab.js(right.format('#recent-disclosure > summary')) == tab.js(right.format('#notice-disclosure > summary'))


def test_the_new_chat_row_is_not_covered(menu):
	tab = menu('recent', 'notice', chats=3000)
	tab.js("Object.assign(document.querySelector('#new-chat'), { hidden: false }).style.background = 'red'")
	x, y = tab.js("(({ left, bottom }) => [left + 60, bottom - 3])(document.querySelector('#new-chat').getBoundingClientRect())")
	shot = tab.send('Page.captureScreenshot', format='png', clip={'x': x, 'y': y, 'width': 4, 'height': 2, 'scale': 1})
	assert Image.open(io.BytesIO(base64.b64decode(shot['data']))).convert('RGB').getpixel((1, 0)) == (255, 0, 0)
	tab.js("document.querySelector('#notice-disclosure').open = false")
	wait_for(tab, SETTLED)
	assert tab.js(f'{PANEL}.scrollHeight - {PANEL}.clientHeight') <= 0, 'alone, the chats leave room for the other headings'


def test_in_forced_colours_nothing_shows_above_a_stuck_heading(menu):
	tab = menu('notice', 'calendar')
	tab.send('Emulation.setEmulatedMedia', features=[{'name': 'forced-colors', 'value': 'active'}])
	tab.js(f"{PANEL}.scrollTop = document.querySelector('#notice-disclosure').offsetTop + 300")
	assert abs(top(tab, '#notice-disclosure > summary') - top(tab, '#notice-panel')) <= 1


PROFILE = "(({ left, bottom }) => [left, innerHeight - bottom])(document.querySelector('#menu-profile').getBoundingClientRect())"


@pytest.mark.parametrize('names', [(), ('notice', 'calendar'), ('recent', 'notice', 'calendar'), ('recent',)])
def test_the_profile_stays_in_the_bottom_left_corner_of_the_menu(menu, names):
	tab = menu(*names, chats=3000)
	for end in (0, 99999):
		tab.js(f'{PANEL}.scrollTop = {end}')
		left, below = tab.js(PROFILE)
		assert 0 <= left <= 16 and 0 <= below <= 16
	left = "document.querySelector('{}').getBoundingClientRect().left"
	assert tab.js(left.format('.menu-face')) == tab.js(left.format('#calendar-disclosure .notice-symbol')), (
		'it lines up with the headings'
	)
	at = tab.js(f'{PANEL}.scrollTop')
	tap(tab, '#menu-profile')
	wait_for(tab, "document.querySelector('#profile').open")
	tab.js("document.querySelector('#profile').close()")
	assert tab.js('document.activeElement.id') == 'menu-profile' and tab.js(f'{PANEL}.scrollTop') == at


def test_the_profile_folds_away_with_the_menu_and_moves_to_the_bar_on_a_phone(menu):
	shown = "['#menu-profile', '#profile-toggle'].filter((id) => document.querySelector(id).checkVisibility({ visibilityProperty: true }))"
	tab = menu('notice')
	assert tab.js(shown) == ['#menu-profile']
	tap(tab, '#menu-toggle')
	wait_for(tab, f'{shown}.length === 0')
	tap(tab, '#menu-toggle')
	wait_for(tab, f'{shown}.length === 1')
	assert menu('notice', width=390, height=844).js(shown) == ['#profile-toggle']


def test_on_a_phone_a_shorter_list_leaves_no_gap(menu):
	tab = menu('calendar', width=390, height=844)
	gap = "document.querySelector('#calendar').getBoundingClientRect().bottom - document.querySelector('#calendar-source').getBoundingClientRect().bottom"
	before = tab.js(gap)
	tab.js("document.querySelector('#calendar-next').click()")
	wait_for(tab, "document.querySelectorAll('#calendar-events li').length === 1")
	assert abs(tab.js(gap) - before) <= 1


def test_a_chats_menu_closes_when_the_side_menu_scrolls(menu):
	tab = menu('recent', 'notice', 'calendar', height=600)
	tap(tab, '.recent-more')
	wait_for(tab, MENU_OPEN)
	time.sleep(0.3)
	assert tab.js(MENU_OPEN), 'opening it does not close it'
	x, y = tab.js(
		"(({ left, top }) => [left + 60, top + 20])(document.querySelector('#notice-disclosure').getBoundingClientRect())"
	)
	tab.send('Input.dispatchMouseEvent', type='mouseWheel', x=x, y=y, deltaX=0, deltaY=200)
	wait_for(tab, f'!({MENU_OPEN})')


def test_phone_menu_keeps_the_shortcuts_together_and_opens_one_full_width_section(menu):
	tab = menu(width=360, height=740)
	for name in ('recent', 'tasks', 'notice', 'calendar'):
		selector = f'#{name}-disclosure'
		tap(tab, selector + ' > summary')
		wait_for(tab, SETTLED)
		assert tab.js("[...document.querySelectorAll('#notice-panel > details[open]')].map(node => node.id)") == [selector[1:]]
		assert tab.js("""(() => {
			const panel = document.querySelector('#notice-panel');
			const body = panel.querySelector('details[open] .notice-body').getBoundingClientRect();
			const headings = [...panel.querySelectorAll('details > summary')].map(node => node.getBoundingClientRect());
			return headings.every(box => box.top === headings[0].top && box.width >= 44 && box.height >= 44
				&& box.bottom <= body.top) && body.width >= panel.clientWidth - 2 && body.left >= 0
				&& body.right <= innerWidth && document.documentElement.scrollWidth <= innerWidth;
		})()"""), name
	assert tab.js("""[...document.querySelectorAll('#calendar-events li')].every(event => {
		const when = event.querySelector('.calendar-when').getBoundingClientRect();
		const title = event.querySelector('.calendar-what').getBoundingClientRect();
		return title.top >= when.bottom && title.width >= when.width;
	})""")
	tap(tab, '#calendar-disclosure > summary')
	# A closing ::details-content can still occupy space after its open attribute is gone.
	wait_for(tab, "document.querySelector('#notice-panel').offsetHeight < 90")
	assert tab.js("document.querySelector('#notice-panel > details[open]') === null")
