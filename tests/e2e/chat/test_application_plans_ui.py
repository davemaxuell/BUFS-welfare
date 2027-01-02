"""Students can inspect the public source, track steps and return to the same answer."""

from datetime import date

import pytest

from app.features import notices
from app.features.chat.conversations import Conversations
from app.features.notices import routes as notices_routes
from tests.support.calendar import written_day, written_moment
from tests.support.chat_page import answers, click, local_chat, open_home, submit, wait_for

pytestmark = pytest.mark.browser


@pytest.fixture(autouse=True)
def full_size(chrome):
	"""A test that makes the window narrow leaves it wide again. On a phone an open section covers the chat."""
	yield
	chrome[0].send('Emulation.clearDeviceMetricsOverride')


async def answer(task, max_steps, emit):
	return {
		'type': 'done',
		'status': 'completed',
		'completion': 'complete',
		'success': True,
		'answer': 'Fill out and submit the form.',
		'sources': [
			{'url': 'https://www.example.org/apply', 'title': 'Office', 'kind': 'page', 'excerpt': 'Use <form> here.'},
			{'url': 'https://www.example.org/poster', 'title': 'Poster', 'kind': 'visual', 'excerpt': ''},
		],
		'application': {
			'title': 'Exchange',
			'steps': [
				{'action': 'Fill out the form', 'source': 0, 'due': '2027-02-12', 'time': '16:00'},
				{'action': 'Submit it', 'source': 0, 'due': '2027-02-13'},
			],
		},
	}


def test_each_step_opens_its_evidence_and_only_tracked_steps_can_be_checked(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', answer) as base:
		open_home(tab, base)
		submit(tab, 'I want to apply.')
		answers(tab, 1)
		assert tab.js("document.querySelector('.plan-step input').disabled")
		click(tab, '.plan-source')
		wait_for(tab, "document.activeElement.matches('.answer-sources li')")
		assert tab.js("document.querySelector('.answer-sources blockquote').textContent") == 'Use <form> here.'
		assert tab.js("!document.querySelector('.answer-sources form')")
		assert tab.js("document.querySelector('.answer-sources a').href") == 'https://www.example.org/apply'
		assert 'image' in tab.js("document.querySelector('.answer-sources p').textContent")
		click(tab, '.plan-track')
		due = written_moment(date(2027, 2, 12), '16:00')
		wait_for(tab, f"document.querySelector('.plan-link')?.textContent.includes('{due}')")
		click(tab, '.plan-step input')
		due = written_day(date(2027, 2, 13))
		wait_for(tab, f"document.querySelector('.plan-link').textContent.includes('{due}')")
		path = tab.js("document.querySelector('.plan-link').href")
		assert path == tab.js('location.href')
		tab.goto(base)
		wait_for(tab, "document.querySelector('.plan-link')?.textContent.includes('1 of 2 done')")
		click(tab, '#tasks-disclosure > summary')
		click(tab, '.plan-link')
		wait_for(tab, "document.querySelector('.plan-step input')?.checked")
		tab.send('Emulation.setDeviceMetricsOverride', width=360, height=740, deviceScaleFactor=1, mobile=True)
		click(tab, '[data-lang=ko]')
		wait_for(tab, "document.querySelector('.plan-progress').textContent.includes('1개 완료')")
		assert '근거' in tab.js("document.querySelector('.answer-sources summary').textContent")
		assert tab.js("document.querySelector('.application-plan').getBoundingClientRect().right <= innerWidth")
		click(tab, '.plan-track')
		wait_for(tab, "!document.querySelector('.plan-link') && document.querySelector('.plan-step input').disabled")


def test_changes_require_review_and_never_clear_the_students_ticks(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	item = {'key': 'test:7', 'url': 'https://www.example.org/apply', 'deadline': '2027-02-12', 'closes_at': '16:00'}
	monkeypatch.setattr(notices, 'view', lambda: {'items': [item]})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', answer) as base:
		open_home(tab, base)
		submit(tab, 'I want to apply.')
		answers(tab, 1)
		click(tab, '.plan-track')
		wait_for(tab, "!document.querySelector('.plan-step input').disabled")
		click(tab, '.plan-step input')
		wait_for(tab, "document.querySelector('.plan-progress').textContent === '1 of 2 done'")
		item.update(deadline='2027-02-14')
		click(tab, '#tasks-disclosure > summary')
		moved = written_day(date(2027, 2, 14))
		wait_for(tab, f"document.querySelector('.plan-review').innerText.includes('{moved}')")
		assert tab.js("document.querySelector('.plan-step time').dateTime") == '2027-02-12'
		assert tab.js("document.querySelector('.plan-review a').href") == item['url']
		item.update(deadline='2027-02-15')
		click(tab, '.plan-accept')
		moved = written_day(date(2027, 2, 15))
		wait_for(tab, f"document.querySelector('.plan-review').innerText.includes('{moved}')")
		assert tab.js("document.querySelector('.plan-step time').dateTime") == '2027-02-12'
		click(tab, '.plan-accept')
		wait_for(tab, "document.querySelector('.plan-step time').dateTime === '2027-02-15'")
		tab.goto(tab.js('location.href'))
		wait_for(tab, "document.querySelector('.plan-step time')?.dateTime === '2027-02-15'")
		assert tab.js("document.querySelector('.plan-step input').checked && !document.querySelector('.plan-accept')")
		click(tab, '.plan-track')
		wait_for(tab, "document.querySelector('.plan-step time').dateTime === '2027-02-12'")


def test_the_keyboard_stays_on_the_control_that_was_used(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', answer) as base:
		open_home(tab, base)
		submit(tab, 'I want to apply.')
		answers(tab, 1)
		for control, done in (
			('.plan-track', "document.querySelector('.plan-track').textContent === 'Stop tracking'"),
			('.plan-step input', "document.querySelector('.plan-progress').textContent === '1 of 2 done'"),
		):
			tab.js(f"document.querySelector('{control}').focus(); document.querySelector('{control}').click(); true")
			wait_for(tab, f"{done} && document.querySelector('{control}').getAttribute('aria-disabled') === 'false'")
			assert tab.js(f"document.activeElement === document.querySelector('{control}')"), control


def test_progress_that_could_not_be_loaded_is_not_shown_as_lost(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	note = "document.querySelector('.application-plan [role=status]').textContent"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', answer) as base:
		open_home(tab, base)
		submit(tab, 'I want to apply.')
		answers(tab, 1)
		click(tab, '.plan-track')
		wait_for(tab, "!document.querySelector('.plan-step input').disabled")
		click(tab, '.plan-step input')
		wait_for(tab, "document.querySelector('.plan-progress').textContent === '1 of 2 done'")

		def broken(self, owner):
			raise OSError

		with monkeypatch.context() as patch:
			patch.setattr(Conversations, 'plans', broken)
			tab.goto(tab.js('location.href'))
			wait_for(tab, f"document.querySelector('.application-plan') && {note} === 'Couldn’t load your progress.'")
		click(tab, '.plan-track')
		wait_for(tab, f"document.querySelector('.plan-progress').textContent === '1 of 2 done' && {note} === ''")
