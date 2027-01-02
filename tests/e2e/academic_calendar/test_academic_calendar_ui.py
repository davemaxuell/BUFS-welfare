"""The calendar in the menu, in a real headless browser. Only the saved dates and the notices are scripted."""

import asyncio
import calendar
import json
import time
from datetime import datetime, timedelta

import pytest
from starlette.testclient import TestClient

from app import main
from app.core.clock import KST
from app.features.academic_calendar import academic, holidays
from app.features.notices import routes as notices_routes
from tests.support.calendar import AFTER, FIRST, LAST, SOURCE, TODAY, event, feed, written_moment
from tests.support.chat_page import idle_driver, local_chat, open_home, tap, wait_for
from tests.support.notices import freeze, notice

pytestmark = pytest.mark.browser

ROWS = "[...document.querySelectorAll('#calendar-events li')].map((li) => li.textContent)"


def holiday(title, day, off=True):
	return {'day': day.isoformat(), 'title': {'ko': f'{title} (ko)', 'en': title}, 'off': off}


def day(value):
	return f'[data-calendar-day="{value.isoformat()}"]'


def month_name(value):
	return f'{calendar.month_name[value.month]} {value.year}'


def open_menu(tab, base):
	tab.goto(base, '!!document.querySelector("#ask-text")')
	tab.js("document.querySelector('[data-lang=en]').click()")
	wait_for(tab, "document.documentElement.lang === 'en'")


def test_a_month_shows_its_dates_and_a_day_narrows_the_list(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	shown = feed(
		event('Whole month', FIRST, LAST),
		event('<b>Holiday</b>', LAST, LAST, day_off=True, kind='holiday'),
		event('Next month', AFTER, AFTER + timedelta(days=2)),
	)
	monkeypatch.setattr(academic, 'view', lambda: shown)
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_menu(tab, base)
		wait_for(tab, "document.querySelectorAll('#calendar-events li').length === 2")
		assert tab.js(
			"document.querySelector('#calendar').checkVisibility() && document.querySelector('#calendar-status').hidden"
		)
		assert tab.js("document.querySelector('#calendar-month').textContent") == month_name(TODAY)
		assert tab.js("document.querySelectorAll('[data-calendar-day]').length") == LAST.day
		assert tab.js(f"document.querySelector('{day(TODAY)}').getAttribute('aria-current')") == 'date'
		rows = tab.js(ROWS)
		assert 'Whole month' in rows[0] and '<b>Holiday</b>' in rows[1], 'titles are text, never markup'
		assert tab.js("document.querySelector('#calendar-source').href") == SOURCE

		bars = '[...document.querySelectorAll(\'.calendar-bar[data-lane="0"]\')]'
		assert tab.js(f'{bars}.length') == LAST.day
		assert tab.js(f'{bars}.filter((bar) => bar.hasAttribute("data-first") || bar.hasAttribute("data-last")).length') == 2
		assert (
			tab.js(
				f"document.querySelector('{day(LAST)}').closest('td').querySelector('.calendar-bar[data-kind=holiday]').dataset.lane"
			)
			== '1'
		)

		tab.js(f"window.cell = document.querySelector('{day(FIRST)}'); render(); true")
		assert tab.js(f"window.cell === document.querySelector('{day(FIRST)}')"), 'an unrelated redraw rebuilt the month'

		tap(tab, day(FIRST))
		wait_for(tab, "document.querySelectorAll('#calendar-events li').length === 1")
		assert tab.js(f"document.querySelector('{day(FIRST)}').getAttribute('aria-pressed')") == 'true'
		tap(tab, day(FIRST))
		wait_for(tab, "document.querySelectorAll('#calendar-events li').length === 2")

		assert tab.js("document.querySelector('#calendar-previous').disabled && document.querySelector('#calendar-today').hidden")
		tap(tab, '#calendar-next')
		wait_for(tab, f"document.querySelector('#calendar-month').textContent === '{month_name(AFTER)}'")
		assert len(tab.js(ROWS)) == 1 and 'Next month' in tab.js(ROWS)[0]
		assert tab.js("document.querySelector('#calendar-next').disabled && document.activeElement.id === 'calendar-today'")
		tap(tab, '#calendar-today')
		wait_for(tab, f"document.querySelector('#calendar-month').textContent === '{month_name(TODAY)}'")
		assert tab.js("document.activeElement.id === 'calendar-next'")


def test_today_is_the_day_in_korea(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	monkeypatch.setattr(academic, 'view', lambda: feed(event('Whole month', FIRST, LAST)))
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		for zone in ('Pacific/Kiritimati', 'Pacific/Pago_Pago'):  # at any moment one of them has another date than Korea
			tab.send('Emulation.setTimezoneOverride', timezoneId=zone)
			try:
				open_menu(tab, base)
				wait_for(tab, "!!document.querySelector('[data-calendar-day][aria-current]')")
				assert (
					tab.js("document.querySelector('[data-calendar-day][aria-current]').dataset.calendarDay")
					== datetime.now(KST).date().isoformat()
				)
			finally:
				tab.send('Emulation.setTimezoneOverride', timezoneId='')


def test_a_day_keeps_its_name_when_the_computer_moves_to_another_time_zone(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	monkeypatch.setattr(academic, 'view', lambda: feed(event('Whole month', FIRST, LAST)))
	name = f"document.querySelector('{day(FIRST)}').getAttribute('aria-label')"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_menu(tab, base)
		wait_for(tab, f"{name}.includes('Whole month')")
		names = []
		try:
			for zone in ('Asia/Seoul', 'Pacific/Pago_Pago', 'Pacific/Kiritimati'):
				tab.send('Emulation.setTimezoneOverride', timezoneId=zone)
				for lang in ('ko', 'en'):  # each draws the calendar again
					tab.js(f"document.querySelector('[data-lang={lang}]').click()")
				names.append(tab.js(name))
		finally:
			tab.send('Emulation.setTimezoneOverride', timezoneId='')
		assert names == [f'{FIRST:%A}, {FIRST:%B} {FIRST.day}, Whole month'] * 3


def test_the_menu_scrolls_as_one_and_the_calendar_ends_it(chrome, tmp_path, monkeypatch):
	titles = [f'A notice with a title long enough for two lines of the menu, number {i}' for i in range(10)]
	notices = [
		{
			'key': f'fake:{i}',
			'url': 'https://www.bufs.ac.kr/x',
			'board': {'ko': '공지', 'en': 'Notices'},
			'title': {'ko': title, 'en': title},
			'posted': FIRST.isoformat(),
			'deadline': None,
			'edited': None,
		}
		for i, title in enumerate(titles)
	]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': notices, 'checking': False})
	monkeypatch.setattr(
		academic,
		'view',
		lambda: feed(*(event(f'Event {i}', FIRST, LAST) for i in range(4)), event('Later', AFTER, AFTER)),
	)
	panel = "document.querySelector('#notice-panel')"
	top = "document.querySelector('{}').getBoundingClientRect().top - " + f'{panel}.getBoundingClientRect().top'
	overflow = '(node) => node.scrollHeight - node.clientHeight'
	folds = ('recent', 'notice', 'calendar')
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		try:
			for height in (900, 600):
				tab.send('Emulation.setDeviceMetricsOverride', width=1280, height=height, deviceScaleFactor=1, mobile=False)
				open_menu(tab, base)
				wait_for(
					tab,
					"document.querySelectorAll('#notice-list > li').length === 10 && document.querySelectorAll('.calendar-bar').length > 20",
				)
				for name in folds:
					tab.js(f"document.querySelector('#{name}-disclosure').open = true")
				tab.js("document.querySelector('#recent-list').style.minHeight = '2000px'")  # a long history
				# The sections slide. Right after a load the browser can take a while to begin with it.
				tab.js(f'Promise.allSettled({panel}.getAnimations({{ subtree: true }}).map((slide) => slide.finished))')
				for name in ('notice', 'calendar'):
					assert tab.js(f"({overflow})(document.querySelector('#{name}-disclosure .notice-body'))") <= 0, (
						f'{name} is squeezed'
					)
				assert tab.js(f"document.querySelector('#recent-disclosure').offsetHeight <= {panel}.clientHeight * 0.4 + 1")

				tab.js(f"{panel}.scrollTop = document.querySelector('#notice-disclosure').offsetTop + 300")
				assert abs(tab.js(top.format('#notice-disclosure > summary')) - 12) <= 1, (
					'the heading stays while its section passes'
				)
				assert abs(tab.js(top.format('.notice-tabs')) - 56) <= 1
				tab.js(f'{panel}.scrollTop = 99999')
				assert tab.js("document.querySelector('#calendar-source').getBoundingClientRect().bottom <= innerHeight")

				# At the end of the menu a shorter list must not pull the days away from the pointer.
				at = tab.js("document.querySelector('#calendar-next').getBoundingClientRect().top")
				tab.js("document.querySelector('#calendar-next').click()")
				assert tab.js("document.querySelectorAll('#calendar-events li').length") == 1
				assert abs(tab.js("document.querySelector('#calendar-next').getBoundingClientRect().top") - at) <= 1

				for name in folds:
					tab.js(f"document.querySelector('#{name}-disclosure').open = false")
				last = top.format('#calendar-disclosure > summary')
				wait_for(tab, f'({overflow})({panel}) <= 0 && {last} < 250')
				order = [tab.js(top.format(f'#{name}-disclosure > summary')) for name in folds]
				assert order == sorted(order) and order[-1] < 250, order
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_the_chat_list_hands_the_wheel_to_the_menu_and_springs_when_there_is_nowhere_to_go(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	monkeypatch.setattr(academic, 'view', lambda: feed(*(event(f'Event {i}', FIRST, LAST) for i in range(12))))
	body, panel = "document.querySelector('#recent-disclosure .notice-body')", "document.querySelector('#notice-panel')"
	tab, _ = chrome

	def wheel(way):
		"""One wheel step over the chats. How far the list springs and how far the menu goes."""
		tab.js(
			f"window.most = 0; window.watch = setInterval(() => {{ most = Math.max(most, Math.abs(parseFloat({body}.style.translate.split(' ')[1]) || 0)); }}, 4)"
		)
		x, y = tab.js(f'(({{ left, top }}) => [left + 60, top + 60])({body}.getBoundingClientRect())')
		before = tab.js(f'{panel}.scrollTop')
		tab.send('Input.dispatchMouseEvent', type='mouseWheel', x=x, y=y, deltaX=0, deltaY=100 * way)
		time.sleep(0.6)
		return tab.js('clearInterval(watch), most'), tab.js(f'{panel}.scrollTop') - before

	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		try:
			tab.send('Emulation.setDeviceMetricsOverride', width=1280, height=720, deviceScaleFactor=1, mobile=False)
			open_menu(tab, base)
			wait_for(tab, "document.querySelectorAll('#calendar-events li').length === 12")
			tab.js(
				"document.querySelector('#recent-disclosure').open = true; document.querySelector('#recent-list').style.minHeight = '900px'; true"
			)
			time.sleep(0.5)
			sprung, moved = wheel(-1)
			assert sprung > 5 and moved == 0, 'both are at their top'
			tab.js(f'{body}.scrollTop = 9999')
			time.sleep(0.9)
			sprung, moved = wheel(1)
			assert sprung == 0 and moved > 20, 'the menu still has room below'
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_each_kind_has_its_colour_and_a_public_holiday_appears_once(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	kinds = ('class', 'exam', 'registration', 'break', 'ceremony')
	days = [FIRST + timedelta(days=i) for i in range(10)]
	own = [event(kind, day, day, kind=kind) for kind, day in zip(kinds, days)]
	own += [
		event('Holiday (university)', days[5], days[5], day_off=True, kind='holiday'),
		event('Closed', days[7], days[7], day_off=True, kind='holiday'),
		event('Semester begins, holiday', days[6], days[6], day_off=True, kind='class'),
		event('From an older server', days[9], days[9], kind=None),
	]
	monkeypatch.setattr(academic, 'view', lambda: feed(*own))
	national = [holiday('National', days[5]), holiday('Substitute', days[6]), holiday('Teachers', days[8], off=False)]
	monkeypatch.setattr(holidays, 'view', lambda: national)
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_menu(tab, base)
		wait_for(tab, "document.querySelectorAll('#calendar-events li').length === 11")
		names = tab.js("[...document.querySelectorAll('.calendar-what')].map((what) => what.textContent)")
		assert 'Holiday (university)' not in names and {'National', 'Closed', 'Substitute', 'Semester begins, holiday'} <= set(
			names
		)
		for theme in ('light', 'dark'):
			tab.js(f"document.documentElement.dataset.theme = '{theme}'")
			colour = '(node) => getComputedStyle(node).backgroundColor'
			key = tab.js(
				f"Object.fromEntries([...document.querySelectorAll('.calendar-bar')].map((bar) => [bar.dataset.kind, ({colour})(bar)]))"
			)
			assert len(key) == len(set(key.values())) == 8, 'seven kinds and one for a date without a kind'
			for selector in ('.calendar-bar', '#calendar-events li[data-kind]'):
				marks = tab.js(
					f"[...document.querySelectorAll('{selector}')].map((node) => [node.dataset.kind, ({colour})(node.querySelector('.calendar-dot') ?? node)])"
				)
				assert len(marks) == 11 and all(mark == key[kind] for kind, mark in marks)
		red = tab.js("[...document.querySelectorAll('td[data-off] button')].map((button) => button.dataset.calendarDay)")
		assert {day.isoformat() for day in days[5:8]} <= set(red)
		assert days[8].weekday() == 6 or days[8].isoformat() not in red, 'an observance is not a day off'


def test_the_disc_glides_between_days_and_keeps_the_page_still(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	monkeypatch.setattr(academic, 'view', lambda: feed(event('Whole month', FIRST, LAST)))
	middle = '(node) => { const box = node.getBoundingClientRect(); return [box.left + box.width / 2, box.top]; }'
	pick = f"({middle})(document.querySelector('#calendar-pick'))"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_menu(tab, base)
		wait_for(tab, "document.querySelectorAll('.calendar-bar').length > 20")
		at = {value: tab.js(f"({middle})(document.querySelector('{day(value)}'))") for value in (FIRST, LAST)}
		tab.js(f"document.querySelector('{day(FIRST)}').click(); true")
		first = tab.js(pick)
		assert all(abs(a - b) <= 1.5 for a, b in zip(first, at[FIRST])), 'the first choice appears in place'
		path = tab.js(
			f"""(async () => {{
				window.cell = document.querySelector('{day(FIRST)}');
				document.querySelector('{day(LAST)}').click();
				const path = [];
				for (const start = performance.now(); performance.now() - start < 700; await new Promise(requestAnimationFrame)) path.push({pick});
				return path;
			}})()""",
		)
		rows = [y for _, y in path]
		assert rows == sorted(rows) and len({round(y) for y in rows if at[FIRST][1] + 2 < y < at[LAST][1] - 2}) >= 3, rows
		assert all(abs(a - b) <= 1.5 for a, b in zip(path[-1], at[LAST]))
		assert tab.js(f"window.cell === document.querySelector('{day(FIRST)}')"), 'choosing a day rebuilt the month'
		tab.js(f"document.querySelector('{day(LAST)}').click(); true")
		assert not tab.js("document.querySelector('#calendar-pick').hasAttribute('data-on')")


def test_a_reload_draws_the_last_dates_before_the_server_answers(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	monkeypatch.setattr(academic, 'view', lambda: feed(event('Whole month', FIRST, LAST)))
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_menu(tab, base)
		wait_for(tab, "document.querySelectorAll('#calendar-events li').length === 1")
		silent = "const real = fetch; window.fetch = (url, options) => (String(url).includes('/api/calendar') ? new Promise(() => { window.held = true; }) : real(url, options));"
		height = "document.querySelector('#calendar-disclosure').offsetHeight"
		# A slow load draws the folded menu before the script opens it. Measuring it as it is parsed does the same.
		silent += "new MutationObserver(() => document.querySelector('#calendar-disclosure')?.offsetHeight).observe(document, {childList: true, subtree: true});"
		silent += f"document.addEventListener('DOMContentLoaded', () => {{ window.loaded = {height}; }});"
		tab.send('Page.enable')
		script = tab.send('Page.addScriptToEvaluateOnNewDocument', source=silent)['identifier']
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			assert tab.js('window.held === true'), 'the request was not held back'
			assert 'Whole month' in tab.js(ROWS)[0]
			wait_for(tab, f'{height} > 150')  # folded it is about 50 px
			assert tab.js('window.loaded > 150'), 'the calendar slid open during a load, which pushes the notices down'
			open_height = tab.js(height)
			after_click = tab.js(f"document.querySelector('#calendar-disclosure > summary').click(), {height}")
			assert after_click > open_height / 2, 'a tap should still slide it shut'
			wait_for(tab, f'{height} < {open_height} / 2')
			for damaged in ({'years': [{}]}, {'years': [{'events': [{}]}]}, {'years': [], 'holidays': [{'day': '2026-12-25'}]}):
				tab.js(f"window.old = true; localStorage.setItem('playground.calendar', {json.dumps(json.dumps(damaged))})")
				tab.goto(base, "!window.old && document.readyState === 'complete'")
				assert tab.js("document.querySelectorAll('[data-calendar-day]').length") == LAST.day, damaged
		finally:
			tab.send('Page.removeScriptToEvaluateOnNewDocument', identifier=script)


def test_the_month_is_there_without_academic_dates(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	monkeypatch.setattr(academic, 'view', lambda: {'checked_at': None, 'years': []})
	monkeypatch.setattr(
		holidays,
		'view',
		lambda: [holiday('Holiday', TODAY), holiday('Teachers', AFTER.replace(year=AFTER.year + 1), False)],
	)
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_menu(tab, base)
		wait_for(tab, f'{ROWS}.some((row) => row.includes("Holiday"))')
		assert tab.js(
			"document.querySelector('#calendar-status').hidden && document.querySelector('#calendar-status').textContent === ''"
		)
		tab.js("document.querySelector('[data-lang=ko]').click()")
		wait_for(tab, "document.documentElement.lang === 'ko'")
		assert tab.js(
			"document.querySelector('#calendar-status').hidden && document.querySelector('#calendar-status').textContent === ''"
		)
		tab.js("document.querySelector('[data-lang=en]').click()")
		wait_for(tab, "document.documentElement.lang === 'en'")
		assert tab.js("document.querySelectorAll('[data-calendar-day]').length") == LAST.day
		for _ in range((AFTER.year - TODAY.year) * 12 + AFTER.month - TODAY.month + 12):
			tab.js("document.querySelector('#calendar-next').click(); true")
		assert 'Teachers' in tab.js(ROWS)[0]
		note = "document.querySelector('#calendar-note').textContent"
		assert 'haven’t been announced yet' in tab.js(note)
		tab.js("document.querySelector('#calendar-today').click()")
		assert tab.js(note) == ''


def test_a_page_left_open_follows_the_month(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	monkeypatch.setattr(academic, 'view', lambda: feed(event('Whole month', FIRST, LAST), event('Later', AFTER, AFTER)))
	month = "document.querySelector('#calendar-month').textContent"
	clock = "window.Real ??= Date; window.Date = class extends Real {{ constructor(...given) {{ given.length ? super(...given) : super(Real.now() + {}); }} }}; document.dispatchEvent(new Event('visibilitychange'))"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_menu(tab, base)
		wait_for(tab, "document.querySelectorAll('#calendar-events li').length === 1")
		later = ((AFTER - TODAY).days) * 86_400_000
		tab.js(clock.format(later) + '; true')
		assert tab.js(month) == month_name(AFTER)
		tab.js(clock.format(0) + "; document.querySelector('#calendar-today').click(); true")
		tab.js(f"document.querySelector('{day(FIRST)}').click(); " + clock.format(later) + '; true')
		assert tab.js(month) == month_name(TODAY), 'a chosen day stays in view'


def closes(day):
	days = (day - TODAY).days
	return 'Closed' if days < 0 else ['Closes today', 'Closes tomorrow'][days] if days < 2 else f'Closes in {days} days'


def test_a_saved_notice_puts_its_deadline_on_its_day_even_when_the_day_is_full(chrome, tmp_path, monkeypatch):
	item = notice(1, 'National scholarship', deadline=LAST.isoformat())
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [item], 'checking': False})
	monkeypatch.setattr(academic, 'view', lambda: feed(*(event(f'Range {i}', FIRST, LAST) for i in range(4))))
	due = f"document.querySelector('{day(LAST)}').parentElement.querySelectorAll('.calendar-due').length"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base)
		wait_for(
			tab,
			"document.querySelectorAll('#calendar-events li').length === 4 && document.querySelectorAll('.notice-save').length === 1",
		)
		assert tab.js("document.querySelectorAll('.calendar-due').length") == 0
		tab.js("document.querySelector('.notice-save').click()")
		assert tab.js(due) == 1 and tab.js("document.querySelectorAll('.calendar-due').length") == 1
		assert tab.js(f"document.querySelector('{day(LAST)}').parentElement.querySelectorAll('.calendar-bar').length") == 3
		assert 'Deadline: National scholarship' in tab.js(f"document.querySelector('{day(LAST)}').getAttribute('aria-label')")

		tab.js(f"document.querySelector('{day(LAST)}').click()")
		first = "document.querySelector('#calendar-events li')"
		assert tab.js(f"{first}.querySelector('a').href") == item['url']
		assert tab.js(f'[...{first}.children].map((part) => part.textContent)')[2:] == ['National scholarship', closes(LAST)]
		assert len(tab.js(ROWS)) == 5
		tab.js("document.querySelector('[data-lang=ko]').click()")
		wait_for(tab, f"{first}.textContent.includes('마감')")

		tab.js("document.querySelector('.notice-save').click()")
		assert tab.js(due) == 0 and len(tab.js(ROWS)) == 4


def test_a_next_step_is_on_its_day_and_a_passed_hour_is_closed(chrome, tmp_path, monkeypatch):
	later = TODAY + timedelta(days=2)
	step = {'day': later.isoformat(), 'closes_at': '13:00', 'what': {'ko': '등록', 'en': 'Register'}}
	saved = [{**notice(1, 'Study room draw', deadline=TODAY.isoformat()), 'closes_at': '10:00', 'next_steps': [step]}]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	monkeypatch.setattr(academic, 'view', lambda: feed())
	mine = "[...document.querySelectorAll('#calendar-events li')].filter((li) => li.querySelector('a')).map((li) => [...li.children].slice(1).map((part) => part.textContent))"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, saved)
		wait_for(tab, 'state.followed !== null')
		freeze(tab, TODAY, 9)
		tab.js(f"AcademicCalendar.show('{TODAY.isoformat()}')")
		((when, what, tag),) = tab.js(mine)
		assert when == written_moment(TODAY, '10:00') and what.startswith('Study room draw') and tag == 'Closes today'
		freeze(tab, TODAY, 10)
		((_, _, tag),) = tab.js(mine)
		assert tag == 'Closed' and tab.js("document.querySelector('#calendar-events li').hasAttribute('data-past')")
		tab.js(f"AcademicCalendar.show('{later.isoformat()}')")
		((when, what, tag),) = tab.js(mine)
		assert (
			when == written_moment(later, '13:00', this_year=later.year)
			and what.startswith('If you applied: Register · Study room draw')
			and tag == 'Closes in 2 days'
		)
		assert tab.js(f"document.querySelector('{day(later)}').parentElement.querySelectorAll('.calendar-due').length") == 1


def test_the_calendar_reaches_every_saved_deadline_and_says_which_are_not_rechecked(chrome, tmp_path, monkeypatch):
	past, far = TODAY - timedelta(days=1), AFTER + timedelta(days=70)
	saved = [notice(1, 'Over', deadline=past.isoformat()), notice(2, 'Far away', deadline=far.isoformat())]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	monkeypatch.setattr(academic, 'view', lambda: feed(event('Whole month', FIRST, LAST)))
	last = "[...document.querySelectorAll('#calendar-events li')].find((li) => li.querySelector('a'))?.lastChild.textContent"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, saved)
		wait_for(tab, 'state.followed !== null && AcademicCalendar.events().length === 1')
		tab.js(f"AcademicCalendar.show('{past.isoformat()}')")
		assert tab.js(last) == 'Closed' and not tab.js("!!document.querySelector('#calendar-events small')")
		for _ in range(6):
			tab.js("document.querySelector('#calendar-next').click()")
		assert tab.js("document.querySelector('#calendar-month').textContent") == month_name(far)
		assert tab.js(last) == closes(far)
		assert tab.js("document.querySelector('#calendar-events small').textContent") == 'Check date'


def test_a_change_to_the_saved_notices_keeps_the_place_in_the_list(chrome, tmp_path, monkeypatch):
	saved = [notice(i, f'Notice {i}', deadline=LAST.isoformat()) for i in range(8)]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	monkeypatch.setattr(academic, 'view', lambda: feed(event('Whole month', FIRST, LAST)))
	links = "[...document.querySelectorAll('#calendar-events a')]"
	height = "document.querySelector('#calendar').offsetHeight"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, saved)
		wait_for(tab, f'state.followed !== null && {links}.length === 8')
		tall = tab.js(height)
		link = next(item for item in saved if item['url'] == tab.js(f'{links}[0].focus(), {links}[0].href'))
		tab.js("""window.said = 0; new MutationObserver((changes) => { said += changes.length; })
			.observe(document.querySelector('#calendar-month'), { childList: true, characterData: true, subtree: true })""")
		tab.js(f"state.saved = state.saved.filter(({{ key }}) => key === '{link['key']}'); render()")
		assert tab.js(f'{links}.length') == 1 and tab.js('document.activeElement.href') == link['url']
		assert tab.js(height) < tall - 100, 'the removed rows leave no gap'
		assert tab.js('said') == 0, 'the month is not announced again'


def test_a_folded_calendar_stays_folded(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	monkeypatch.setattr(academic, 'view', lambda: feed(event('Whole month', FIRST, LAST)))
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_menu(tab, base)
		wait_for(tab, "document.querySelectorAll('#calendar-events li').length === 1")
		assert tab.js("document.querySelector('#calendar-disclosure').open")
		tap(tab, '#calendar-disclosure > summary')
		wait_for(tab, "localStorage.getItem('playground.menu.calendar') === 'closed'")
		tab.js('window.old = true')
		tab.goto(base, "!window.old && document.readyState === 'complete'")
		assert not tab.js("document.querySelector('#calendar-disclosure').open")


def test_the_keepers_start_with_the_server_and_stop_with_it(tmp_path):
	log = []

	async def keep():
		log.append('started')
		try:
			await asyncio.Event().wait()
		finally:
			log.append('stopped')

	app = main.build_app(database=tmp_path / 'chat.sqlite', driver=idle_driver)
	assert academic.keep in app.state.keepers
	app.state.keepers = (keep, keep)
	with TestClient(app, base_url='http://127.0.0.1'):
		pass
	assert log == ['started', 'started', 'stopped', 'stopped']
