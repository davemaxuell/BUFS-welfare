"""Attached notices at their limits, in a real headless browser: the cap, a notice the site removed, a site that does not
answer, and a failed send followed by a reload. Only the notice feed, the notice lookup and the research driver are scripted."""

import json
import time

import pytest

from app import main
from app.features.chat import routes as chat_routes
from app.features.notices import routes as notices_routes
from tests.support.chat_page import local_chat, submit, tap, wait_for  # noqa: F401  (chrome is a fixture)
from tests.support.notices import notice, open_panel

pytestmark = pytest.mark.browser

STATUS = "(document.querySelector('#message-status').hidden ? '' : document.querySelector('#message-status span').textContent)"
CARDS = "[...document.querySelectorAll('#ask-notices .ask-notice:not([data-leaving])')].map((card) => card.dataset.cardKey)"


def ask_button(position):
	return f'#notice-list > li:nth-child({position}) .notice-ask'


def press(tab, selector):
	tab.js(f'document.querySelector({json.dumps(selector)}).scrollIntoView({{block: "center"}}); true')
	tap(tab, selector)


def row_still(tab):
	"""Waits for the attachment row to finish sliding to its newest card, which it starts once that card has grown in."""
	wait_for(
		tab,
		"document.getAnimations().every((a) => !a.effect?.target?.closest?.('#ask-notices'))",
	)
	time.sleep(0.6)


def remove(tab, key):
	"""Taps a card's remove button with the card brought in by its start: the row snaps to card starts, so any other
	position is pulled away."""
	card = f'#ask-notices .ask-notice[data-card-key="{key}"]'
	row_still(tab)
	tab.js(f'document.querySelector({json.dumps(card)}).scrollIntoView({{block: "center", inline: "start"}}); true')
	tap(tab, f'{card} .ask-notice-remove')


def found(listed):
	async def background(key):
		item = next((item for item in listed if item['key'] == key), None)
		return item and {
			'key': key,
			'title': item['title']['ko'],
			'title_en': item['title']['en'],
			'url': item['url'],
			'board': item['board']['ko'],
			'board_en': item['board']['en'],
			'posted': item['posted'],
			'deadline': item['deadline'],
			'text': 'Body.',
			'files': [],
		}

	return background


def recording(received):
	async def driver(question, steps, emit):
		received.append(question)
		return {'type': 'done', 'answer': 'Done.'}

	return driver


def test_a_sixth_notice_is_refused_with_the_reason_until_one_comes_off(chrome, tmp_path, monkeypatch):
	listed = [notice(n, f'Notice {n}') for n in range(1, 7)]
	keys = [item['key'] for item in listed]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': listed, 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', recording([])) as base:
		open_panel(tab, base, 6)
		for position in range(1, 6):
			press(tab, ask_button(position))
			wait_for(tab, f'{CARDS}.length === {position}')
		assert tab.js(f"document.querySelector('{ask_button(6)}').getAttribute('aria-disabled')") == 'true'
		assert tab.js(f"document.querySelector('{ask_button(1)}').getAttribute('aria-disabled')") == 'false', (
			'an attached one can still come off'
		)
		assert tab.js(STATUS) == ''

		press(tab, ask_button(6))
		wait_for(tab, f'{STATUS} !== ""')
		assert tab.js(STATUS) == 'You can attach up to 5 notices at a time. Remove one to add another.'
		assert tab.js(CARDS) == keys[:5]

		remove(tab, keys[1])
		wait_for(tab, f'{CARDS}.length === 4')
		assert tab.js(STATUS) == '', 'the reason goes once there is room'
		assert tab.js(f"document.querySelector('{ask_button(6)}').getAttribute('aria-disabled')") == 'false'
		press(tab, ask_button(6))
		wait_for(tab, f'{CARDS}.length === 5')
		assert tab.js(CARDS) == [keys[0], *keys[2:6]]


def test_a_notice_the_site_removed_is_marked_and_the_rest_send_once_it_comes_off(chrome, tmp_path, monkeypatch):
	kept, removed = (
		notice(7, 'Scholarship applications'),
		notice(9, 'Dormitory applications'),
	)
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [kept, removed], 'checking': False})
	monkeypatch.setattr(main, 'notice_background', found([kept]))
	received = []
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', recording(received)) as base:
		open_panel(tab, base, 2)
		press(tab, ask_button(1))
		press(tab, ask_button(2))
		wait_for(tab, f'{CARDS}.length === 2')
		submit(tab, 'Can I apply for both?')
		wait_for(tab, f'{STATUS}.startsWith("The marked notice")')
		assert tab.js(STATUS) == 'The marked notice was removed from the BUFS site. Remove it and send again.'
		marked = "[...document.querySelectorAll('#ask-notices .ask-notice')].map((card) => [card.dataset.cardKey, card.hasAttribute('data-gone'), card.querySelector('.ask-notice-board').textContent])"
		assert tab.js(marked) == [
			[kept['key'], False, 'Academic'],
			[removed['key'], True, 'Removed from the site'],
		]
		assert tab.js("document.querySelector('#ask-text').value") == 'Can I apply for both?', 'the question is still there'
		assert received == []

		remove(tab, removed['key'])
		wait_for(tab, f'{CARDS}.length === 1')
		assert tab.js(STATUS) == ''
		submit(tab, 'Can I apply for both?')
		wait_for(tab, "document.querySelectorAll('.feed > .answer').length === 1")
		assert [item['key'] for item in received[0].notices] == [kept['key']]


def test_every_removed_notice_is_marked_at_once_and_brought_into_sight(chrome, tmp_path, monkeypatch):
	listed = [notice(n, f'Notice {n}') for n in range(1, 6)]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': listed, 'checking': False})
	monkeypatch.setattr(main, 'notice_background', found(listed[:3]))
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', recording([])) as base:
		tab.send(
			'Emulation.setDeviceMetricsOverride',
			width=390,
			height=844,
			deviceScaleFactor=1,
			mobile=True,
		)
		try:
			open_panel(tab, base, 5)
			if not tab.js("document.querySelector('#notice-disclosure').open"):
				tap(tab, '#notice-disclosure > summary')
			wait_for(tab, "document.querySelector('#notice-disclosure').open")
			for position in range(1, 6):
				press(tab, ask_button(position))
			wait_for(tab, f'{CARDS}.length === 5')
			row_still(tab)
			tab.js("document.querySelector('#ask-notices').scrollTo({left: 0}); true")
			submit(tab, 'Which of these still apply?')
			wait_for(tab, f'{STATUS}.startsWith("The 2 marked")')
			assert tab.js(STATUS) == 'The 2 marked notices were removed from the BUFS site. Remove them and send again.'
			assert tab.js("[...document.querySelectorAll('#ask-notices [data-gone]')].map((card) => card.dataset.cardKey)") == [
				listed[3]['key'],
				listed[4]['key'],
			]
			in_sight = """(() => {
				const row = document.querySelector('#ask-notices').getBoundingClientRect();
				const card = document.querySelector('#ask-notices [data-gone]').getBoundingClientRect();
				return card.left >= row.left - 1 && card.right <= row.right + 1;
			})()"""
			wait_for(tab, in_sight)

			remove(tab, listed[3]['key'])
			wait_for(tab, f'{STATUS}.startsWith("The marked notice")')
			remove(tab, listed[4]['key'])
			wait_for(tab, f'{STATUS} === ""')
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_a_site_that_does_not_answer_says_to_try_again_and_keeps_the_cards(chrome, tmp_path, monkeypatch):
	first, second = (
		notice(7, 'Scholarship applications'),
		notice(9, 'Dormitory applications'),
	)
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [first, second], 'checking': False})

	async def down(key):
		raise chat_routes.NoticeUnreachable(key)

	monkeypatch.setattr(main, 'notice_background', down)
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', recording([])) as base:
		open_panel(tab, base, 2)
		press(tab, ask_button(1))
		press(tab, ask_button(2))
		wait_for(tab, f'{CARDS}.length === 2')
		submit(tab, 'When do they close?')
		wait_for(tab, f'{STATUS}.startsWith("The BUFS site")')
		assert (
			tab.js(STATUS)
			== 'The BUFS site didn’t answer, so the attached notice couldn’t be read. Please send it again in a moment.'
		)
		assert tab.js(CARDS) == [first['key'], second['key']]
		assert tab.js("document.querySelectorAll('#ask-notices [data-gone]').length") == 0


def test_the_cards_come_back_with_the_question_after_a_failed_send_and_a_reload(chrome, tmp_path, monkeypatch):
	first, second = (
		notice(7, 'Scholarship applications'),
		notice(9, 'Dormitory applications'),
	)
	listed = [first, second]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': listed, 'checking': False})
	monkeypatch.setattr(main, 'notice_background', found(listed))
	received = []
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', recording(received)) as base:
		open_panel(tab, base, 2)
		press(tab, ask_button(2))
		press(tab, ask_button(1))
		wait_for(tab, f'{CARDS}.length === 2')
		tab.js("""(() => {
			const real = window.fetch;
			window.fetch = (url, init) => init?.method === 'POST' && String(url).endsWith('/api/messages') ? Promise.reject(new TypeError('offline')) : real(url, init);
		})()""")
		submit(tab, 'Which closes first?')
		wait_for(tab, f'{STATUS}.startsWith("Delivery")')

		tab.goto(base)
		wait_for(tab, f'{CARDS}.length === 2')
		assert tab.js(CARDS) == [second['key'], first['key']], 'in the order they were attached'
		assert tab.js("document.querySelector('#ask-text').value") == 'Which closes first?'
		titles = "[...document.querySelectorAll('#ask-notices .ask-notice-title')].map((title) => title.textContent)"
		assert tab.js(titles) == ['Dormitory applications', 'Scholarship applications']

		tab.js("document.querySelector('#ask').requestSubmit()")
		wait_for(tab, "document.querySelectorAll('.feed > .answer').length === 1")
		assert [item['key'] for item in received[0].notices] == [
			second['key'],
			first['key'],
		]
		assert tab.js(CARDS) == [], 'sent, so the cards are gone'
