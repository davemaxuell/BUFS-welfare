"""The recent chats in the side menu, in a real browser against the real chat server: rename, pin, date groups, search, delete all and the swipe on a phone."""

import json
import time
import types

import pytest

from app.features.chat import conversations
from app.features.notices import routes as notices_routes
from tests.support.chat_page import MENU_OPEN, local_chat, paint, press_escape, seed, tap, wait_for
from tests.support.chrome import slow_motion

pytestmark = pytest.mark.browser

DAY = 24 * 60 * 60
ROWS = "[...document.querySelectorAll('#recent-list li')]"
TITLES = f"{ROWS}.map((li) => li.querySelector('.recent-text').textContent)"
HEADINGS = "[...document.querySelectorAll('#recent-list h3')].map((heading) => heading.textContent)"

SETTLED = "document.getAnimations().every((animation) => animation.playState !== 'running' || animation.effect.getComputedTiming().iterations === Infinity)"
QUIET = {'type': 'done', 'answer': 'Done.'}


@pytest.fixture
def quiet_notices(monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})


@pytest.fixture
def clock(monkeypatch):
	"""Shifts the store's clock back, so a chat made now is stored as made that many seconds ago."""
	shift = [0.0]
	monkeypatch.setattr(conversations, 'time', types.SimpleNamespace(time=lambda: time.time() - shift[0]))
	return shift


async def answer(question, steps, emit):
	return QUIET


def row(title):
	return f"{ROWS}.find((li) => li.querySelector('.recent-text').textContent === {json.dumps(title)})"


def chats(tab):
	return tab.js("fetch('/api/conversations').then((response) => response.json())")


def server_titles(tab):
	return [chat['title'] for chat in chats(tab)]


def start(tab, base, width=1280, height=800, mobile=False):
	tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=mobile)
	tab.goto(base, '!!document.querySelector("#ask-text")')
	tab.js("document.querySelector('[data-lang=en]').click()")


def open_recent(tab, count):
	"""Opens the section and waits for its rows and for everything on the page that slides in, so a tap lands where it was aimed."""
	tab.js("document.querySelector('#recent-disclosure').open = true")
	wait_for(tab, f'{ROWS}.length === {count}')
	wait_for(tab, SETTLED)


def reload(tab, base, count):
	tab.goto(base, '!!document.querySelector("#ask-text")')
	tab.js("document.querySelector('[data-lang=en]').click()")
	open_recent(tab, count)


def menu_of(tab, title):
	"""Opens the chat's menu with a real click on its ⋯ button."""
	chat_id = tab.js(f'{row(title)}.dataset.id')
	tab.js(f"{row(title)}.scrollIntoView({{block: 'nearest'}})")
	tap(tab, f'#recent-list li[data-id="{chat_id}"] .recent-more')
	wait_for(tab, MENU_OPEN)
	return chat_id


def press(tab, key, code=None, keycode=0):
	for kind in ('keyDown', 'keyUp'):
		tab.send('Input.dispatchKeyEvent', type=kind, key=key, code=code or key, windowsVirtualKeyCode=keycode)


def test_the_menu_opens_beside_its_row_and_a_keyboard_can_drive_it(chrome, tmp_path, quiet_notices):
	tab, _ = chrome
	with local_chat(tmp_path / 'menu.sqlite', answer) as base:
		try:
			start(tab, base)
			seed(tab, 'Laundry rooms')
			open_recent(tab, 1)
			chat_id = menu_of(tab, 'Laundry rooms')
			more = f'document.querySelector(\'#recent-list li[data-id="{chat_id}"] .recent-more\')'
			assert (
				tab.js(f"{more}.getAttribute('aria-haspopup')") == 'menu'
				and tab.js(f"{more}.getAttribute('aria-expanded')") == 'true'
			)
			assert tab.js("[...document.querySelectorAll('#recent-menu [role=menuitem]')].map((item) => item.innerText)") == [
				'Rename',
				'Pin',
				'Delete',
			]
			assert tab.js('document.activeElement.dataset.recentAct') == 'rename', 'the first item holds the focus'
			box = tab.js(
				f"(() => {{ const m = document.querySelector('#recent-menu').getBoundingClientRect(), b = {more}.getBoundingClientRect(); return [m.top - b.bottom, m.right - b.right]; }})()"
			)
			assert -1 < box[0] < 12 and abs(box[1]) < 2, f'the menu hangs under its button: {box}'

			press(tab, 'ArrowDown', 'ArrowDown', 40)
			assert tab.js('document.activeElement.dataset.recentAct') == 'pin'
			press(tab, 'ArrowUp', 'ArrowUp', 38)
			press(tab, 'ArrowUp', 'ArrowUp', 38)
			assert tab.js('document.activeElement.dataset.recentAct') == 'delete', 'the arrows wrap around'
			press_escape(tab)
			wait_for(tab, f'!{MENU_OPEN}')
			wait_for(tab, f"{more}.getAttribute('aria-expanded') === 'false'")
			assert tab.js(f'document.activeElement === {more}'), 'closing the menu hands the focus back to the button'

			tap(tab, f'#recent-list li[data-id="{chat_id}"] .recent-more')
			wait_for(tab, MENU_OPEN)
			tap(tab, f'#recent-list li[data-id="{chat_id}"] .recent-more')
			wait_for(tab, f'!{MENU_OPEN}')
			assert not tab.js(MENU_OPEN), 'a second tap on the button closes the menu and does not reopen it'
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_a_chat_is_renamed_in_place_and_an_empty_name_goes_back_to_its_question(chrome, tmp_path, quiet_notices):
	tab, _ = chrome
	with local_chat(tmp_path / 'rename.sqlite', answer) as base:
		try:
			start(tab, base)
			seed(tab, 'Laundry rooms')
			seed(tab, 'Shuttle times')
			open_recent(tab, 2)
			assert tab.js(TITLES) == ['Shuttle times', 'Laundry rooms']
			tab.js(
				f"window.kept = {row('Shuttle times')}; window.linkBox = window.kept.querySelector('a').getBoundingClientRect().toJSON(); true"
			)

			menu_of(tab, 'Shuttle times')
			tap(tab, '#recent-menu [data-recent-act=rename]')
			wait_for(tab, "!!window.kept.querySelector('.recent-rename')")
			assert not tab.js(MENU_OPEN)
			field = "window.kept.querySelector('.recent-rename')"
			assert tab.js(
				f'document.activeElement === {field} && {field}.selectionStart === 0 && {field}.selectionEnd === {field}.value.length'
			), 'the old name is selected'
			assert tab.js(f'{field}.value') == 'Shuttle times'
			same = tab.js(
				f'(() => {{ const a = window.linkBox, b = {field}.getBoundingClientRect(); return [b.left - a.left, b.top - a.top, b.width - a.width, b.height - a.height]; }})()'
			)
			assert all(abs(delta) < 2 for delta in same), f'the field has the size of the link it replaces: {same}'

			tab.send('Input.insertText', text='Bus timetable')
			press(tab, 'Enter', 'Enter', 13)
			wait_for(
				tab,
				"!window.kept.querySelector('.recent-rename') && window.kept.querySelector('.recent-text').textContent === 'Bus timetable'",
			)
			assert tab.js(f'{row("Bus timetable")} === window.kept'), 'the row is the same node'
			assert tab.js("!window.kept.querySelector('a').hidden")
			assert [(chat['title'], chat['renamed']) for chat in chats(tab)] == [
				('Bus timetable', True),
				('Laundry rooms', False),
			]

			reload(tab, base, 2)
			assert tab.js(TITLES) == ['Bus timetable', 'Laundry rooms'], 'a reload keeps the new name'

			menu_of(tab, 'Bus timetable')
			tap(tab, '#recent-menu [data-recent-act=rename]')
			wait_for(tab, "!!document.querySelector('.recent-rename')")
			tab.send('Input.insertText', text='Throwaway')
			press_escape(tab)
			wait_for(tab, "!document.querySelector('.recent-rename')")
			assert tab.js(TITLES) == ['Bus timetable', 'Laundry rooms'] and server_titles(tab) == [
				'Bus timetable',
				'Laundry rooms',
			], 'Escape keeps the old name'

			menu_of(tab, 'Bus timetable')
			tap(tab, '#recent-menu [data-recent-act=rename]')
			wait_for(tab, "!!document.querySelector('.recent-rename')")
			tab.js(
				"(() => { const f = document.querySelector('.recent-rename'); f.value = '  '; f.dispatchEvent(new Event('input', {bubbles: true})); })()"
			)
			press(tab, 'Enter', 'Enter', 13)
			wait_for(tab, f"{TITLES}.includes('Shuttle times')")
			assert [(chat['title'], chat['renamed']) for chat in chats(tab)] == [
				('Shuttle times', False),
				('Laundry rooms', False),
			], 'an empty name resets to the first question'

			menu_of(tab, 'Laundry rooms')
			tap(tab, '#recent-menu [data-recent-act=rename]')
			wait_for(tab, "!!document.querySelector('.recent-rename')")
			tab.send('Input.insertText', text='Saved on blur')
			tap(tab, '#recent-search')
			wait_for(tab, f"{TITLES}.includes('Saved on blur')")
			assert 'Saved on blur' in server_titles(tab), 'leaving the field saves it'
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_a_failed_rename_puts_the_old_name_back_and_says_so(chrome, tmp_path, quiet_notices):
	tab, _ = chrome
	with local_chat(tmp_path / 'rename-fails.sqlite', answer) as base:
		try:
			start(tab, base)
			seed(tab, 'Keep this name')
			open_recent(tab, 1)
			tab.js("""const real = window.fetch;
				window.fetch = (url, init) => init?.method === 'PATCH' ? Promise.resolve(new Response('{}', {status: 500})) : real(url, init);
				true""")
			menu_of(tab, 'Keep this name')
			tap(tab, '#recent-menu [data-recent-act=rename]')
			wait_for(tab, "!!document.querySelector('.recent-rename')")
			tab.send('Input.insertText', text='Nope')
			press(tab, 'Enter', 'Enter', 13)
			wait_for(tab, "document.querySelector('#recent-status').textContent === 'Couldn’t rename the chat. Try again.'")
			assert tab.js(TITLES) == ['Keep this name'] and server_titles(tab) == ['Keep this name']
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_pinning_moves_the_same_row_into_pinned_on_a_spring_and_unpinning_moves_it_back(chrome, tmp_path, quiet_notices):
	tab, _ = chrome
	with local_chat(tmp_path / 'pin.sqlite', answer) as base:
		try:
			start(tab, base)
			seed(tab, 'Older question')
			seed(tab, 'Newer question')
			open_recent(tab, 2)
			assert tab.js(HEADINGS) == ['Today'] and tab.js(TITLES) == ['Newer question', 'Older question']
			tab.js(f'window.kept = {row("Older question")}; window.other = {row("Newer question")}; true')
			tab.js("""window.tops = [];
				const sample = () => {
					window.tops.push(window.kept.getBoundingClientRect().top);
					if (window.tops.length < 120) requestAnimationFrame(sample);
				};
				window.sampling = sample;
				true""")

			menu_of(tab, 'Older question')
			assert tab.js("document.querySelector('#recent-pin-text').textContent") == 'Pin'
			tab.js('window.sampling()')
			with slow_motion(tab):
				tap(tab, '#recent-menu [data-recent-act=pin]')
				wait_for(tab, "window.kept.closest('section').dataset.group === 'pinned'")
				wait_for(tab, SETTLED)
			assert tab.js(f'{row("Older question")} === window.kept'), 'the same node moved, nothing was rebuilt'
			assert tab.js(HEADINGS) == ['Pinned', 'Today'] and tab.js(TITLES) == ['Older question', 'Newer question']
			assert tab.js("!!window.kept.querySelector('.recent-pin')"), 'a pinned row carries its pin'
			wait_for(tab, 'window.tops.length >= 120')
			tops = tab.js('window.tops')
			final = tab.js('window.kept.getBoundingClientRect().top')
			assert len({round(top) for top in tops}) >= 4, f'the row moved in steps, not at once: {tops}'
			assert abs(tops[-1] - final) < 1 and tops[0] > final, f'and arrived above where it started: {tops[0]} to {final}'
			assert tab.js('window.other.isConnected') and tab.js(f'{row("Newer question")} === window.other')
			assert [(chat['title'], chat['pinned']) for chat in chats(tab)] == [
				('Older question', True),
				('Newer question', False),
			]

			reload(tab, base, 2)
			assert tab.js(HEADINGS) == ['Pinned', 'Today'] and tab.js(TITLES) == ['Older question', 'Newer question'], (
				'a reload keeps the pin'
			)

			tab.js(f'window.kept = {row("Older question")}; true')
			menu_of(tab, 'Older question')
			assert tab.js("document.querySelector('#recent-pin-text').textContent") == 'Unpin'
			tap(tab, '#recent-menu [data-recent-act=pin]')
			wait_for(tab, "window.kept.closest('section').dataset.group === 'today'")
			assert tab.js(HEADINGS) == ['Today'] and tab.js(TITLES) == ['Newer question', 'Older question']
			assert not chats(tab)[1]['pinned'] and not tab.js("!!window.kept.querySelector('.recent-pin')")
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_a_failed_pin_moves_the_row_back_and_says_so(chrome, tmp_path, quiet_notices):
	tab, _ = chrome
	with local_chat(tmp_path / 'pin-fails.sqlite', answer) as base:
		try:
			start(tab, base)
			seed(tab, 'First')
			seed(tab, 'Second')
			open_recent(tab, 2)
			tab.js("""const real = window.fetch;
				window.fetch = (url, init) => init?.method === 'PATCH' ? Promise.resolve(new Response('{}', {status: 500})) : real(url, init);
				true""")
			menu_of(tab, 'First')
			tap(tab, '#recent-menu [data-recent-act=pin]')
			wait_for(tab, "document.querySelector('#recent-status').textContent === 'Couldn’t change the pin. Try again.'")
			wait_for(tab, f"{HEADINGS}.join() === 'Today'")
			assert tab.js(TITLES) == ['Second', 'First'] and not any(chat['pinned'] for chat in chats(tab))
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_chats_sit_under_headings_for_the_day_they_were_last_active(chrome, tmp_path, quiet_notices, clock):
	tab, _ = chrome
	with local_chat(tmp_path / 'groups.sqlite', answer) as base:
		try:
			start(tab, base)
			for title, days in [('Very old', 45), ('Last month', 20), ('Last week', 5), ('Yesterday chat', 1), ('Today chat', 0)]:
				clock[0] = days * DAY
				seed(tab, title)
			clock[0] = 0
			open_recent(tab, 5)
			assert tab.js(HEADINGS) == ['Today', 'Yesterday', 'Previous 7 days', 'Previous 30 days', 'Older']
			assert tab.js(
				"[...document.querySelectorAll('#recent-list section')].map((s) => s.dataset.group + ':' + [...s.querySelectorAll('.recent-text')].map((t) => t.textContent))"
			) == [
				'today:Today chat',
				'yesterday:Yesterday chat',
				'week:Last week',
				'month:Last month',
				'older:Very old',
			]

			menu_of(tab, 'Very old')
			tab.js('window.kept = ' + row('Very old') + '; true')
			tap(tab, '#recent-menu [data-recent-act=pin]')
			wait_for(tab, "window.kept.closest('section').dataset.group === 'pinned'")
			assert tab.js(HEADINGS) == ['Pinned', 'Today', 'Yesterday', 'Previous 7 days', 'Previous 30 days'], (
				'a group with no chats has no heading'
			)

			tab.js("document.querySelector('[data-lang=ko]').click()")
			wait_for(tab, f"{HEADINGS}.join() === '고정됨,오늘,어제,지난 7일,지난 30일'")
			assert tab.js("document.querySelector('#recent-search').placeholder") == '대화 검색'
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_a_search_narrows_the_list_in_place_by_title_or_any_question_and_clears_back(chrome, tmp_path, quiet_notices):
	tab, _ = chrome
	with local_chat(tmp_path / 'search.sqlite', answer) as base:
		try:
			start(tab, base)
			first = seed(tab, 'Dorm laundry hours')
			seed(tab, 'What about the library?', parent=first['message_id'])
			seed(tab, 'Shuttle bus fares')
			seed(tab, 'Scholarship deadline')
			open_recent(tab, 3)
			tab.js(f'window.kept = {row("Dorm laundry hours")}; window.cleared = []; true')
			assert tab.js("document.querySelector('#recent-search').placeholder") == 'Search chats'
			assert tab.js("document.querySelector('#recent-search-clear').hidden")

			tap(tab, '#recent-search')
			tab.send('Input.insertText', text='library')
			wait_for(tab, f"{HEADINGS}.join() === 'Results' && {ROWS}.length === 1")
			assert tab.js(TITLES) == ['Dorm laundry hours'], 'a later question finds its chat'
			assert tab.js("document.querySelector('#recent-list li') === window.kept"), 'the row that matches is the same node'
			assert not tab.js("document.querySelector('#recent-search-clear').hidden")
			press_escape(tab)
			wait_for(tab, f"document.querySelector('#recent-search').value === '' && {ROWS}.length === 3")
			assert tab.js(HEADINGS) == ['Today'] and tab.js("document.querySelector('#recent-search-clear').hidden")
			assert tab.js(f'{row("Dorm laundry hours")} === window.kept'), 'clearing brings the same row back'

			tap(tab, '#recent-search')
			tab.send('Input.insertText', text='SHUTTLE')
			wait_for(tab, f"{TITLES}.join() === 'Shuttle bus fares'")

			tab.js("document.querySelector('#recent-search').value = ''; true")
			tap(tab, '#recent-search')
			tab.send('Input.insertText', text='zzz')
			wait_for(
				tab,
				f"{ROWS}.length === 0 && document.querySelector('#recent-list').textContent === 'No matching chats. Try another word.'",
			)

			tab.js("document.querySelector('#recent-search').value = ''; true")
			tab.send('Input.insertText', text='bus')
			wait_for(tab, f"{TITLES}.join() === 'Shuttle bus fares'")
			tap(tab, '#recent-search-clear')
			wait_for(tab, f"{ROWS}.length === 3 && document.querySelector('#recent-search').value === ''")
			assert tab.js('document.activeElement.id') == 'recent-search'
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_delete_all_takes_two_taps_empties_the_list_and_sends_an_open_chat_home(chrome, tmp_path, quiet_notices):
	tab, _ = chrome
	with local_chat(tmp_path / 'wipe.sqlite', answer) as base:
		try:
			start(tab, base)
			seed(tab, 'One')
			receipt = seed(tab, 'Two')
			open_recent(tab, 2)
			tab.goto(base + receipt['url'][1:], "document.querySelectorAll('.feed > .answer').length === 1")
			open_recent(tab, 2)

			tap(tab, '#settings-toggle')
			wait_for(tab, "document.querySelector('#settings').matches(':popover-open')")
			assert tab.js("document.querySelector('#delete-all').innerText") == 'Delete all chats'
			tap(tab, '#delete-all')
			assert tab.js("document.querySelector('#delete-all').hasAttribute('data-armed')")
			wait_for(
				tab,
				f"getComputedStyle(document.querySelector('#delete-all')).backgroundColor === {paint('--bg-critical-pressed')}",
			)
			assert tab.js("document.querySelector('#delete-all').innerText") == 'Delete all chats?'
			assert len(chats(tab)) == 2, 'one tap deletes nothing'
			wait_for(tab, "!document.querySelector('#delete-all').hasAttribute('data-armed')")
			assert tab.js("document.querySelector('#delete-all').innerText") == 'Delete all chats', (
				'four seconds later it disarms'
			)

			tap(tab, '#delete-all')
			assert tab.js("document.querySelector('#delete-all').hasAttribute('data-armed')")
			tap(tab, '#recent-search')
			wait_for(tab, "!document.querySelector('#settings').matches(':popover-open')")
			assert not tab.js("document.querySelector('#delete-all').hasAttribute('data-armed')"), 'a tap elsewhere disarms'

			tap(tab, '#settings-toggle')
			wait_for(tab, "document.querySelector('#settings').matches(':popover-open')")
			wait_for(tab, SETTLED)
			tap(tab, '#delete-all')
			tap(tab, '#delete-all')
			wait_for(
				tab,
				"location.pathname === '/' && document.querySelector('#recent-list')?.textContent === 'No conversations yet. Your questions will appear here.'",
			)
			assert chats(tab) == []
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_delete_all_folds_every_row_away_in_place_when_no_chat_is_open(chrome, tmp_path, quiet_notices):
	tab, _ = chrome
	with local_chat(tmp_path / 'wipe-home.sqlite', answer) as base:
		try:
			start(tab, base)
			seed(tab, 'One')
			seed(tab, 'Two')
			open_recent(tab, 2)
			tap(tab, '#settings-toggle')
			wait_for(tab, "document.querySelector('#settings').matches(':popover-open')")
			tap(tab, '#delete-all')
			tap(tab, '#delete-all')
			wait_for(
				tab,
				f"{ROWS}.length === 0 && document.querySelector('#recent-list').textContent === 'No conversations yet. Your questions will appear here.'",
			)
			assert tab.js('location.pathname') == '/' and chats(tab) == []
			assert tab.js("document.querySelectorAll('#recent-list section').length") == 0, 'no heading is left over'
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_a_chat_deletes_from_its_menu_in_two_taps(chrome, tmp_path, quiet_notices):
	tab, _ = chrome
	with local_chat(tmp_path / 'delete.sqlite', answer) as base:
		try:
			start(tab, base)
			seed(tab, 'Stays')
			seed(tab, 'Goes')
			open_recent(tab, 2)
			tab.js(f'window.stays = {row("Stays")}; true')
			menu_of(tab, 'Goes')
			tap(tab, '#recent-menu [data-recent-act=delete]')
			assert tab.js(MENU_OPEN) and tab.js(
				"document.querySelector('#recent-menu [data-recent-act=delete]').hasAttribute('data-armed')"
			)
			wait_for(
				tab,
				f"getComputedStyle(document.querySelector('#recent-menu [data-recent-act=delete]')).backgroundColor === {paint('--bg-critical-pressed')}",
			)
			assert tab.js("document.querySelector('#recent-menu [data-recent-act=delete]').innerText") == 'Delete this chat?'
			assert server_titles(tab) == ['Goes', 'Stays'], 'one tap deletes nothing'
			tap(tab, '#recent-menu [data-recent-act=delete]')
			wait_for(tab, f"{TITLES}.join() === 'Stays'")
			assert tab.js("document.querySelector('#recent-list li') === window.stays") and server_titles(tab) == ['Stays']
			assert not tab.js(MENU_OPEN)
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def bring_up(tab, selector):
	"""Scrolls the element to the top of the page and waits until the page has stopped moving, so a finger lands where it was aimed."""
	tab.js(f"document.querySelector({json.dumps(selector)}).scrollIntoView({{block: 'start'}})")
	where = None
	deadline = time.monotonic() + 5
	while where != (where := tab.js('[scrollY, document.querySelector("#recent-list").getBoundingClientRect().top]')):
		assert time.monotonic() < deadline
		time.sleep(0.15)
	wait_for(tab, SETTLED)


def finger_tap(tab, x, y):
	"""A touch that lasts long enough to count as a tap. Headless Chrome sometimes drops the click of the first tap after
	another touch, so a tap that clicked nothing is made again; one that clicked is never repeated."""
	tab.js(
		"window.clicked = false; addEventListener('click', () => { window.clicked = true; }, {capture: true, once: true}); true"
	)
	for _ in range(3):
		touch(tab, 'touchStart', (x, y))
		time.sleep(0.08)
		touch(tab, 'touchEnd')
		for _ in range(8):
			time.sleep(0.05)
			if tab.js('window.clicked'):
				return


def touch(tab, kind, *points):
	tab.send('Input.dispatchTouchEvent', type=kind, touchPoints=[{'x': x, 'y': y} for x, y in points])


def drag(tab, start_x, y, delta, steps=10):
	"""A finger down, across by `delta` px in a few quick moves, and up."""
	touch(tab, 'touchStart', (start_x, y))
	for step in range(1, steps + 1):
		touch(tab, 'touchMove', (start_x + delta * step / steps, y))
	touch(tab, 'touchEnd')
	time.sleep(0.4)


def phone_row(tab, title):
	"""Where a finger lands on the chat's row, and how wide the row is."""
	return tab.js(f"""(() => {{
		const r = {row(title)}.querySelector('.recent-row').getBoundingClientRect();
		return {{x: r.left + r.width * 0.7, y: r.top + r.height / 2, width: r.width}};
	}})()""")


def shift_of(tab, title):
	return tab.js(f"parseFloat(getComputedStyle({row(title)}.querySelector('.recent-row')).translate) || 0")


def test_a_swipe_left_on_a_phone_uncovers_pin_and_delete_and_a_long_swipe_deletes(chrome, tmp_path, quiet_notices):
	tab, _ = chrome
	with local_chat(tmp_path / 'swipe.sqlite', answer) as base:
		try:
			tab.send('Emulation.setTouchEmulationEnabled', enabled=True, maxTouchPoints=1)
			start(tab, base, width=390, height=780, mobile=True)
			seed(tab, 'Alpha')
			seed(tab, 'Bravo')
			seed(tab, 'Charlie')
			open_recent(tab, 3)
			bring_up(tab, '#recent-list')
			assert tab.js("getComputedStyle(document.querySelector('#recent-list li .recent-more')).opacity") != '0', (
				'a finger has no hover, so the button stays'
			)
			assert tab.js("getComputedStyle(document.querySelector('.recent-row')).touchAction") == 'pan-y'

			grip = phone_row(tab, 'Bravo')
			tab.js(f'window.kept = {row("Bravo")}; true')
			drag(tab, grip['x'], grip['y'], -22)
			wait_for(tab, "(parseFloat(getComputedStyle(window.kept.querySelector('.recent-row')).translate) || 0) === 0")
			assert shift_of(tab, 'Bravo') == 0, 'a short swipe snaps back'

			touch(tab, 'touchStart', (grip['x'], grip['y']))
			for step in range(1, 9):
				touch(tab, 'touchMove', (grip['x'] - 2, grip['y'] + 12 * step))
			touch(tab, 'touchEnd')
			assert shift_of(tab, 'Bravo') == 0, 'a vertical drag is a scroll, not a swipe'

			bring_up(tab, '#recent-list')
			grip = phone_row(tab, 'Bravo')
			drag(tab, grip['x'], grip['y'], -90)
			actions = "window.kept.querySelector('.recent-actions')"
			wait_for(tab, f'!!{actions}')
			reach = tab.js(f'[...{actions}.children].reduce((sum, b) => sum + b.offsetWidth, 0)')
			assert reach >= 128
			wait_for(
				tab,
				f"Math.abs((parseFloat(getComputedStyle(window.kept.querySelector('.recent-row')).translate) || 0) + {reach}) < 1",
			)
			assert not tab.js(f'{actions}.inert')
			assert tab.js(f'[...{actions}.children].map((b) => b.innerText)') == ['Pin', 'Delete']
			assert tab.js(
				f'[...{actions}.children].every((b) => {{ const r = b.getBoundingClientRect(), p = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2); return b.contains(p); }})'
			), 'both buttons are on show'
			assert [chat['title'] for chat in chats(tab)] == ['Charlie', 'Bravo', 'Alpha'], 'opening deletes nothing'

			other = phone_row(tab, 'Alpha')
			touch(tab, 'touchStart', (other['x'], other['y']))
			touch(tab, 'touchEnd')
			wait_for(tab, "(parseFloat(getComputedStyle(window.kept.querySelector('.recent-row')).translate) || 0) === 0")
			assert tab.js(f'{actions}.inert'), 'a touch elsewhere closes the open row'

			drag(tab, grip['x'], grip['y'], -90)
			wait_for(
				tab,
				f"Math.abs((parseFloat(getComputedStyle(window.kept.querySelector('.recent-row')).translate) || 0) + {reach}) < 1",
			)
			pin = tab.js(
				f'(() => {{ const r = {actions}.children[0].getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()'
			)
			finger_tap(tab, *pin)
			wait_for(tab, "window.kept.closest('section').dataset.group === 'pinned'")
			assert [(chat['title'], chat['pinned']) for chat in chats(tab)] == [
				('Bravo', True),
				('Charlie', False),
				('Alpha', False),
			]
			wait_for(tab, "(parseFloat(getComputedStyle(window.kept.querySelector('.recent-row')).translate) || 0) === 0")

			grip = phone_row(tab, 'Charlie')
			tab.js(f'window.doomed = {row("Charlie")}; window.alpha = {row("Alpha")}; true')
			drag(tab, grip['x'], grip['y'], -grip['width'] * 0.8)
			wait_for(tab, f'{ROWS}.length === 2')
			assert tab.js(TITLES) == ['Bravo', 'Alpha'] and [chat['title'] for chat in chats(tab)] == ['Bravo', 'Alpha']
			assert tab.js("document.querySelector('#recent-list li:last-child') === window.alpha") or tab.js(
				f'{row("Alpha")} === window.alpha'
			), 'the neighbours are the same nodes'

			grip = phone_row(tab, 'Alpha')
			drag(tab, grip['x'], grip['y'], -90)
			wait_for(
				tab,
				f"Math.abs((parseFloat(getComputedStyle({row('Alpha')}.querySelector('.recent-row')).translate) || 0) + {reach}) < 1",
			)
			target = tab.js(
				f"(() => {{ const r = {row('Alpha')}.querySelector('.recent-act-delete').getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; }})()"
			)
			finger_tap(tab, *target)
			wait_for(tab, f'{ROWS}.length === 1')
			assert server_titles(tab) == ['Bravo'], 'Delete in the uncovered buttons deletes at once'
		finally:
			tab.send('Emulation.setTouchEmulationEnabled', enabled=False)
			tab.send('Emulation.clearDeviceMetricsOverride')
