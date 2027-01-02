"""Students choose current deadlines, see what changed and can go back to the plan or notice."""

import time
from datetime import date

import pytest

from app.features import notices
from app.features.notices import routes as notices_routes
from app.features.notices.watches import Watches
from tests.support.chat_page import answers, click, idle_driver, language, local_chat, open_home, press_escape, submit, wait_for
from tests.support.notices import freeze, notice

pytestmark = pytest.mark.browser
TODAY = date(2027, 1, 2)


@pytest.fixture
def panel(monkeypatch):
	items = []

	def current():
		return {'items': [], 'standby': items, 'checking': False}

	monkeypatch.setattr(notices_routes, 'view_notices', current)
	monkeypatch.setattr(notices, 'view', current)
	return items


def open_dashboard(tab):
	freeze(tab, TODAY, 9)
	if not tab.js("document.querySelector('#tasks-disclosure').open"):
		click(tab, '#tasks-disclosure > summary')
	wait_for(tab, "document.querySelector('#open-dashboard').checkVisibility()")
	click(tab, '#open-dashboard')
	wait_for(tab, "document.querySelector('#task-dashboard').open")


def tracked(tab, base, *, saved=()):
	"""Asks how to apply and tracks the plan of the answer."""
	open_home(tab, base, list(saved))
	submit(tab, 'How can I apply?')
	answers(tab, 1)
	click(tab, '.plan-track')
	wait_for(tab, "!!document.querySelector('.plan-link')")


def plan_for(item):
	"""An answer whose one step has the deadline of this notice."""
	step = {'action': 'Apply', 'source': 0, 'due': item['deadline']}

	async def driver(question, max_steps, emit):
		return {
			'type': 'done',
			'answer': 'Apply.',
			'sources': [{'url': item['url'], 'title': 'Office', 'excerpt': 'Apply in time.'}],
			'application': {'title': 'Exchange', 'steps': [step]},
		}

	return driver


def exported(tab, folder):
	"""Downloads the chosen deadlines and returns the lines of the file."""
	tab.send('Browser.setDownloadBehavior', behavior='allow', downloadPath=str(folder))
	click(tab, '#download-deadlines')
	download = folder / 'bufs-deadlines.ics'
	until = time.monotonic() + 10
	while not download.is_file():
		assert time.monotonic() < until, tab.js("document.querySelector('#download-result').innerText")
		time.sleep(0.05)
	return download.read_bytes().decode().split('\r\n')


def test_saved_changes_and_only_new_visible_matches_open_from_the_dashboard(chrome, tmp_path, panel, monkeypatch):
	original = notice(1, 'Exchange', deadline='2027-01-10')
	panel.extend([original | {'deadline': '2027-01-12'}, notice(2, 'Internship'), notice(3, 'Old match')])
	watch = {
		'id': 'watch',
		'topic': 'Work abroad',
		'until': '2027-01-31',
		'status': 'ready',
		'matches': [{'key': f'www.notice_uni:{n}', 'version': str(n), 'unread': n != 3} for n in (2, 3, 4)],
	}
	monkeypatch.setattr(Watches, 'list_for', lambda self, owner: [watch])
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, [original])
		wait_for(tab, "document.querySelector('#saved-tab').hasAttribute('data-changed')")
		open_dashboard(tab)
		wait_for(tab, "document.querySelector('.dashboard-matches a')?.innerText.includes('Internship')")
		assert tab.js("document.querySelectorAll('.dashboard-matches a').length") == 1
		assert tab.js("document.querySelector('.dashboard-matches a').href") == panel[1]['url']
		assert tab.js("document.querySelector('.dashboard-date time').dateTime") == '2027-01-12'
		click(tab, '.dashboard-changes button')
		wait_for(tab, "document.querySelector('.notice-history').open && !document.querySelector('#task-dashboard').open")
		wait_for(tab, "!document.querySelector('#saved-tab').hasAttribute('data-changed')")
		open_dashboard(tab)
		assert not tab.js("!!document.querySelector('.dashboard-changes')")
		press_escape(tab)
		wait_for(tab, "!document.querySelector('#task-dashboard').open")
		language(tab, 'ko')
		tab.send('Emulation.setDeviceMetricsOverride', width=360, height=740, deviceScaleFactor=1, mobile=True)
		open_dashboard(tab)
		assert tab.js("document.querySelector('#dashboard-title').textContent") == '내 할 일'
		assert tab.js("document.querySelector('#task-dashboard').getBoundingClientRect().right <= innerWidth")
		assert tab.js(
			"document.querySelector('#dashboard-body').scrollWidth <= document.querySelector('#dashboard-body').clientWidth"
		)


def test_the_calendar_file_contains_only_chosen_upcoming_deadlines_in_korean_time(chrome, tmp_path, panel):
	title = '외국어 수강 신청' * 10 + ', part; two\\end\r\nATTENDEE:injected'
	panel.extend(
		[
			notice(1, title, deadline='2027-01-04'),
			notice(2, 'Registration', deadline='2027-01-03') | {'closes_at': '07:30'},
			notice(3, 'Past', deadline='2027-01-02') | {'closes_at': '08:59'},
			notice(4, 'Unselected', deadline='2027-01-05'),
		]
	)
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, [*panel, notice(5, 'No longer checked', deadline='2027-01-06')])
		open_dashboard(tab)
		wait_for(tab, "document.querySelectorAll('.dashboard-date').length === 3")
		assert tab.js("document.querySelector('#download-deadlines').disabled")
		tab.send('Browser.setDownloadBehavior', behavior='allow', downloadPath=str(tmp_path))
		click(tab, '.dashboard-date:nth-of-type(1) input')
		click(tab, '.dashboard-date:nth-of-type(2) input')
		click(tab, '#download-deadlines')
		download = tmp_path / 'bufs-deadlines.ics'
		until = time.monotonic() + 10
		while not download.is_file():
			assert time.monotonic() < until, tab.js("document.querySelector('#download-result').innerText")
			time.sleep(0.05)
		file = download.read_bytes().decode()
		assert file.endswith('END:VCALENDAR\r\n') and file.count('BEGIN:VEVENT') == 2
		assert all(len(line.encode()) <= 75 for line in file.split('\r\n'))
		events = file.replace('\r\n ', '')
		assert 'DTSTART:20270102T223000Z' in events and 'DTSTART;VALUE=DATE:20270104' in events
		assert len({line for line in events.splitlines() if line.startswith('UID:')}) == 2
		assert r'\, part\; two\\end\nATTENDEE:injected' in events and '\nATTENDEE:' not in events
		assert '외국어 수강 신청' * 10 in events
		assert not any(value in events for value in ['Unselected', 'Past', 'No longer checked', 'https://'])
		freeze(tab, date(2027, 1, 3), 8)
		wait_for(tab, "document.querySelectorAll('.dashboard-date input:checked').length === 1")


def test_a_tracked_step_shares_one_date_with_a_saved_notice_and_a_proposal_waits_for_review(chrome, tmp_path, panel):
	item = notice(1, 'Exchange', deadline='2027-01-10')
	panel.append(item)

	async def driver(question, max_steps, emit):
		return {
			'type': 'done',
			'answer': 'Apply.',
			'sources': [{'url': item['url'], 'title': 'Office', 'excerpt': 'Apply by January 10.'}],
			'application': {'title': 'Exchange', 'steps': [{'action': 'Apply', 'source': 0, 'due': '2027-01-10'}]},
		}

	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		open_home(tab, base, [item])
		submit(tab, 'How can I apply?')
		answers(tab, 1)
		click(tab, '.plan-track')
		wait_for(tab, "!!document.querySelector('.plan-link')")
		open_dashboard(tab)
		assert tab.js("document.querySelectorAll('.dashboard-date').length") == 1
		assert tab.js("document.querySelector('.dashboard-plans a').href === location.href")
		click(tab, '.dashboard-date input')
		item['deadline'] = '2027-01-15'
		tab.js('loadNotices(); true')
		wait_for(tab, "!!document.querySelector('.dashboard-changes a')")
		assert 'Sun, Jan 10 → Fri, Jan 15' in tab.js("document.querySelector('.dashboard-changes a').innerText")
		assert tab.js("document.querySelector('#download-deadlines').disabled")
		assert tab.js("document.querySelectorAll('.dashboard-date').length") == 1
		assert tab.js("document.querySelector('.dashboard-date time').dateTime") == '2027-01-15'
		click(tab, '#close-dashboard')
		click(tab, '.plan-accept')
		wait_for(tab, "!document.querySelector('.plan-accept')")
		click(tab, '.plan-step input')
		wait_for(tab, "document.querySelector('.plan-progress').textContent.includes('1 of 1')")
		open_dashboard(tab)
		assert not tab.js("!!document.querySelector('.dashboard-plans')")


def test_a_date_whose_notice_left_the_list_stays_with_a_warning_until_the_step_is_done(chrome, tmp_path, panel):
	item = notice(1, 'Exchange', deadline='2027-01-10')
	panel.append(item)
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', plan_for(item)) as base:
		tracked(tab, base)
		panel.clear()
		open_dashboard(tab)
		wait_for(tab, "document.querySelector('.dashboard-date small')?.textContent === 'Check the deadline'")
		assert tab.js("document.querySelector('.dashboard-date time').dateTime") == '2027-01-10'
		assert tab.js("document.querySelectorAll('.dashboard-changes a').length") == 1
		assert 'Due Sun, Jan 10' in tab.js("document.querySelector('.plan-link').textContent")
		assert tab.js("!!document.querySelector('.plan-alert')")
		click(tab, '.dashboard-date input')
		assert 'DTSTART;VALUE=DATE:20270110' in exported(tab, tmp_path)
		click(tab, '#close-dashboard')
		click(tab, '.plan-step input')
		wait_for(tab, "document.querySelector('.plan-progress').textContent.includes('1 of 1')")
		assert not tab.js("!!document.querySelector('.plan-alert')")
		open_dashboard(tab)
		assert not tab.js("!!document.querySelector('.dashboard-changes') || !!document.querySelector('.dashboard-date')")


@pytest.mark.parametrize('saved', [False, True])
def test_a_new_file_replaces_the_event_of_a_deadline_that_moved(chrome, tmp_path, panel, saved):
	item = notice(1, 'Exchange', deadline='2027-01-10')
	panel.append(item)
	tab, _ = chrome

	def event(folder):
		folder.mkdir()
		click(tab, '.dashboard-date input')
		lines = exported(tab, folder)
		return {name: [line for line in lines if line.startswith(name)] for name in ('UID', 'SEQUENCE', 'DTSTART')}

	with local_chat(tmp_path / 'chat.sqlite', plan_for(item)) as base:
		tracked(tab, base, saved=[item] if saved else [])
		open_dashboard(tab)
		before = event(tmp_path / 'before')
		item['deadline'] = '2027-01-05'
		click(tab, '#close-dashboard')
		click(tab, '#tasks-disclosure > summary')
		click(tab, '#tasks-disclosure > summary')
		wait_for(tab, "!!document.querySelector('.plan-accept')")
		click(tab, '.plan-accept')
		wait_for(tab, "!document.querySelector('.plan-accept')")
		tab.js('loadNotices(); true')
		freeze(tab, date(2027, 1, 3), 9)
		click(tab, '#open-dashboard')
		wait_for(tab, "document.querySelector('.dashboard-date time')?.dateTime === '2027-01-05'")
		after = event(tmp_path / 'after')
		assert before['DTSTART'] == ['DTSTART;VALUE=DATE:20270110'] and after['DTSTART'] == ['DTSTART;VALUE=DATE:20270105']
		assert before['UID'] == after['UID'] and len(after['UID']) == 1
		assert int(before['SEQUENCE'][0].split(':')[1]) < int(after['SEQUENCE'][0].split(':')[1])


def test_what_did_not_come_can_be_asked_for_again_in_the_dashboard(chrome, tmp_path, panel):
	note = "!!document.querySelector('#task-dashboard .callout')?.checkVisibility()"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base)
		tab.js("""(() => {
			const real = window.fetch;
			window.broken = true;
			window.fetch = (url, options) => (broken && url === '/api/plans' ? Promise.reject(new TypeError('no network')) : real(url, options));
			ApplicationPlans.load();
			return true;
		})()""")
		open_dashboard(tab)
		wait_for(tab, note)
		click(tab, '#task-dashboard .callout button')
		wait_for(tab, note)
		tab.js('window.broken = false; true')
		click(tab, '#task-dashboard .callout button')
		wait_for(tab, f'!({note})')
		assert tab.js('document.activeElement.id') == 'close-dashboard', 'the button has gone'
