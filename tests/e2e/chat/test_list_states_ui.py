"""What stands in the place of a list: its shapes while it is on its way, another try after a failure, and then what it holds."""

import json
from contextlib import contextmanager

import pytest

from tests.support.calendar import TODAY, event, feed
from tests.support.chat_page import click, idle_driver, language, local_chat, wait_for
from tests.support.notices import notice

pytestmark = pytest.mark.browser

CHAT = {
	'conversation_id': 'c1',
	'message_id': 'm1',
	'title': 'Library hours?',
	'status': 'done',
	'pinned': False,
	'created_at': '2027-01-01T09:00:00+09:00',
	'updated_at': '2027-01-01T09:00:00+09:00',
}
PLAN = {
	'run_id': 'r1',
	'message_id': 'm1',
	'done': [],
	'application': {'title': 'Exchange', 'steps': [{'action': 'Apply', 'source': 0}]},
}
WATCH = {'id': 'w1', 'topic': 'Study abroad', 'until': '2027-03-02', 'status': 'ready', 'matches': []}
# The section of the menu, what it asks the server, the answer and words of it, and what an empty answer looks like.
LISTS = {
	'notices': ('notice', '/api/notices', {'items': [notice(1, 'Scholarship')], 'checking': False}, 'Scholarship'),
	'recent': ('recent', '/api/conversations', [CHAT], 'Library hours?'),
	'calendar': ('calendar', '/api/calendar', feed(event('Exams', TODAY, TODAY)), 'Exams'),
	'plans': ('tasks', '/api/plans', [PLAN], 'Exchange'),
	'watches': ('tasks', '/api/notices/watches', [WATCH], 'Study abroad'),
}


@contextmanager
def asked(tab, base, path, answer):
	"""The home screen in English, where `path` gets its answer only with `say('comes')` and none with `say('lost')`."""
	tab.send('Page.enable')
	script = tab.send(
		'Page.addScriptToEvaluateOnNewDocument',
		source=f"""(() => {{
			const real = window.fetch;
			window.waiting = [];
			window.say = (what) => waiting.splice(0).forEach((resolve) => resolve(what));
			window.fetch = async (url, options) => {{
				if (String(url).split('?')[0] !== {json.dumps(path)} || (options?.method ?? 'GET') !== 'GET') return real(url, options);
				if (await new Promise((resolve) => {{ waiting.push(resolve); }}) === 'lost') throw new TypeError('no network');
				return Response.json({json.dumps(answer)});
			}};
		}})()""",
	)['identifier']
	try:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		tab.js('window.old = true; localStorage.removeItem("playground.calendar"); true')
		tab.goto(base, '!window.old && !!document.querySelector("#ask-text")')
		language(tab, 'en')
		yield
	finally:
		tab.send('Page.removeScriptToEvaluateOnNewDocument', identifier=script)
		tab.goto('about:blank')


def inside(section, what, words=''):
	"""JavaScript for how many visible elements of the section fit."""
	return (
		f"[...document.querySelectorAll('#{section}-disclosure {what}')]"
		f'.filter((one) => one.checkVisibility() && one.textContent.includes({json.dumps(words)})).length'
	)


@pytest.mark.parametrize('kind', LISTS)
def test_a_list_that_did_not_come_can_be_asked_for_again_with_the_keyboard(chrome, tmp_path, kind):
	section, path, answer, words = LISTS[kind]
	shapes, again = inside(section, '.bone'), inside(section, 'button', 'Try again')
	content = f"document.querySelector('#{section}-disclosure').innerText.includes({json.dumps(words)})"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base, asked(tab, base, path, answer):
		tab.js(f"document.querySelector('#{section}-disclosure').open = true")
		wait_for(tab, 'waiting.length > 0')
		if kind != 'watches':  # its form is there at once
			wait_for(tab, f'{shapes} > 0')
		tab.js("say('lost'); true")
		wait_for(tab, f'{again} === 1 && {shapes} === 0')
		tab.js(
			f"[...document.querySelectorAll('#{section}-disclosure button')].find((one) => one.textContent === 'Try again').focus()"
		)
		tab.send('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', windowsVirtualKeyCode=13, text='\r')
		tab.send('Input.dispatchKeyEvent', type='keyUp', key='Enter', code='Enter', windowsVirtualKeyCode=13)
		wait_for(tab, f'waiting.length > 0 && {again} === 0')
		assert tab.js(f"document.activeElement === document.querySelector('#{section}-disclosure > summary')"), (
			'the button has gone'
		)
		assert kind == 'watches' or tab.js(f'{shapes} > 0')
		tab.js("say('comes'); true")
		wait_for(tab, f'{content} && {again} === 0 && {shapes} === 0')


def test_older_notices_stay_in_view_when_the_newest_do_not_come(chrome, tmp_path):
	section, path, answer, words = LISTS['notices']
	cards, again = inside(section, '#notice-list > li', words), inside(section, 'button', 'Try again')
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base, asked(tab, base, path, answer):
		tab.js("say('comes'); true")
		wait_for(tab, f'{cards} === 1')
		tab.js('loadNotices(); true')  # the page asks again every ten minutes
		wait_for(tab, 'waiting.length > 0')
		assert tab.js(f'{inside(section, ".bone")} === 0 && {cards} === 1')
		tab.js("say('lost'); true")
		wait_for(tab, f'{again} === 1')
		assert tab.js(f'{cards} === 1')


def test_a_month_that_did_not_come_is_not_called_empty(chrome, tmp_path):
	"""Nobody knows yet whether the month has any dates."""
	section, path, *_ = LISTS['calendar']
	nothing = inside(section, '.calendar-none')
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base, asked(tab, base, path, {'years': [], 'holidays': []}):
		wait_for(tab, 'waiting.length > 0')
		assert tab.js(f'{nothing} === 0')
		tab.js("say('lost'); true")
		wait_for(tab, f'{inside(section, "button", "Try again")} === 1')
		assert tab.js(f'{nothing} === 0')
		click(tab, '#closing-retry')  # the same calendar, asked for on the home screen
		wait_for(tab, 'waiting.length > 0')
		tab.js("say('comes'); true")
		wait_for(tab, f'{nothing} === 1 && {inside(section, "button", "Try again")} === 0')
