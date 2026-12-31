"""A topic watch is opt-in, reaches standby notices and can be stopped from the menu."""

import json

import pytest

from app.features.notices import routes as notices_routes
from app.features.notices.watches import Watches
from tests.support.chat_page import click, idle_driver, local_chat, open_home, wait_for
from tests.support.notices import notice

pytestmark = pytest.mark.browser

EXCHANGE = notice(1, 'Exchange')
MATCH = {EXCHANGE['key']: {'version': 'v1', 'match': True, 'unread': True}}
LIST = "document.querySelector('#watch-list')"


@pytest.fixture
def lineup(monkeypatch):
	"""The notices standing by. Every topic matches the first one at once."""
	standby = [EXCHANGE]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'standby': standby, 'checking': False})
	add = Watches.add

	def matched(self, owner, topic):
		add(self, owner, topic)
		with self.db:
			self.db.execute("UPDATE notice_watches SET status = 'ready', reviewed = ?", (json.dumps(MATCH),))

	monkeypatch.setattr(Watches, 'add', matched)
	return standby


@pytest.fixture
def tasks(chrome, tmp_path, lineup):
	"""My tasks is open and one topic is watched."""
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base)
		click(tab, '#tasks-disclosure > summary')
		# A section that has just opened takes no focus for a moment.
		wait_for(tab, "(document.querySelector('#watch-topic').focus(), document.activeElement.id === 'watch-topic')")
		tab.js("document.querySelector('#watch-topic').value = 'Study abroad'; true")
		press_enter(tab)
		wait_for(tab, "document.querySelectorAll('.watch-row').length === 1")
		yield tab, base
		tab.goto('about:blank')


def press_enter(tab):
	tab.send('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', windowsVirtualKeyCode=13, text='\r')
	tab.send('Input.dispatchKeyEvent', type='keyUp', key='Enter', code='Enter', windowsVirtualKeyCode=13)


def focused(tab, selector):
	return tab.js(f'document.activeElement === document.querySelector({json.dumps(selector)})')


def go_to(tab, selector):
	tab.js(f'document.querySelector({json.dumps(selector)}).focus()')
	assert focused(tab, selector)


def test_a_student_can_watch_a_topic_and_read_a_match_in_the_other_language(chrome, tmp_path, lineup):
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base)
		click(tab, '#tasks-disclosure summary')
		assert tab.js("document.querySelector('#watch-count').hidden")
		tab.js("document.querySelector('#watch-topic').value = 'Study overseas <img>'; true")
		click(tab, '#watch-start')
		wait_for(tab, "document.querySelector('#watch-count').textContent === 'New 1'")
		assert tab.js("!document.querySelector('.watch-row img')")
		assert tab.js("document.querySelector('.watch-row a').href") == EXCHANGE['url']
		click(tab, '.watch-save')
		wait_for(tab, "!!document.querySelector('#saved-list .notice-save[aria-pressed=true]')")
		click(tab, '[data-lang=ko]')
		wait_for(tab, "document.querySelector('.watch-row a').textContent.includes('Exchange (ko)')")
		click(tab, '.watch-read')
		wait_for(tab, "document.querySelector('#watch-count').hidden")
		tab.goto(base)
		wait_for(tab, "!!document.querySelector('.watch-row') && !document.querySelector('.watch-read')")
		click(tab, '.watch-stop')
		wait_for(tab, "!document.querySelector('.watch-row')")
		assert tab.js("document.querySelector('#saved-list .notice-link').textContent.includes('Exchange')")


def test_the_keyboard_stays_where_it_was_through_every_change_of_the_list(tasks, lineup):
	tab, _ = tasks
	assert focused(tab, '#watch-topic') and tab.js("document.querySelector('#watch-topic').value") == ''
	go_to(tab, '.watch-hit a')
	lineup[0] = {**EXCHANGE, 'title': {'ko': '교환학생 (수정)', 'en': 'Exchange, corrected'}}
	tab.js('loadNotices(); true')
	wait_for(tab, f"{LIST}.innerText.includes('Exchange, corrected')")
	assert focused(tab, '.watch-hit a')
	go_to(tab, '.watch-read')
	press_enter(tab)
	wait_for(tab, "!document.querySelector('.watch-read')")
	assert focused(tab, '.watch-row'), 'a second press of Enter must not reach another button'
	go_to(tab, '.watch-stop')
	press_enter(tab)
	wait_for(tab, "!document.querySelector('.watch-row')")
	assert focused(tab, '#watch-topic')


def test_the_same_notices_do_not_draw_the_list_again(tasks):
	tab, _ = tasks
	tab.js(
		"window.row = document.querySelector('.watch-row'); window.asked = performance.getEntriesByType('resource').length; true"
	)
	tab.js('loadNotices(); true')
	wait_for(tab, "performance.getEntriesByType('resource').slice(window.asked).some((e) => e.name.endsWith('/watches'))")
	assert tab.js("window.row === document.querySelector('.watch-row')")


def test_a_match_is_not_denied_while_the_notices_are_missing(tasks, monkeypatch):
	tab, base = tasks

	def broken():
		raise OSError

	with monkeypatch.context() as patch:
		patch.setattr(notices_routes, 'view_notices', broken)
		tab.goto(base, 'state?.notices?.status === "error"')
		tab.js("document.querySelector('#tasks-disclosure').open = true")  # a wide page has opened it by itself
		wait_for(tab, f"{LIST}.innerText.includes('There is a match, but the notices have not loaded yet.')")
		assert 'No matching' not in tab.js(f'{LIST}.innerText')
	tab.js('loadNotices(); true')
	wait_for(tab, f"{LIST}.innerText.includes('Exchange')")
	assert (
		'not loaded' not in tab.js(f'{LIST}.innerText')
		and tab.js("document.querySelector('#watch-count').textContent") == 'New 1'
	)


def test_a_watch_that_was_stopped_on_another_device_leaves_the_list(tasks):
	tab, _ = tasks
	gone = """fetch('/api/notices/watches').then((r) => r.json()).then(([watch]) => fetch('/api/notices/watches/' + watch.id, {
		method: 'DELETE', headers: {'content-type': 'application/json'},
	})).then((r) => r.ok)"""
	assert tab.js(gone)
	click(tab, '.watch-stop')
	wait_for(tab, "!document.querySelector('.watch-row')")
	assert tab.js("document.querySelector('#watch-feedback').textContent") == ''


def test_a_phone_shows_the_unread_count_beside_the_tasks_icon_in_both_languages(tasks):
	tab, _ = tasks
	try:
		tab.send('Emulation.setDeviceMetricsOverride', width=320, height=640, deviceScaleFactor=1, mobile=True)
		for lang, label in [('en', 'New 1'), ('ko', '새 소식 1')]:
			click(tab, f'[data-lang={lang}]')
			wait_for(tab, f"document.querySelector('#watch-count').textContent === '{label}'")
			assert tab.js("""(() => {
				const count = document.querySelector('#watch-count');
				const badge = count.getBoundingClientRect();
				const row = count.closest('summary');
				const text = row.querySelector('.menu-caption').getBoundingClientRect();
				return count.checkVisibility() && badge.height > 0 && badge.right <= row.getBoundingClientRect().right
					&& badge.bottom <= text.top && badge.width < row.clientWidth / 2;
			})()""")
	finally:
		tab.send('Emulation.clearDeviceMetricsOverride')
