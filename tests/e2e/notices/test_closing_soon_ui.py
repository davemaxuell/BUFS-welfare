"""The home screen's 곧 마감 strip in a real headless browser. Only the saved dates and the notices are scripted."""

import json
import time
from datetime import date, datetime, timedelta

import pytest

from app.features.academic_calendar import academic
from app.features.notices import _state
from app.features.notices import routes as notices_routes
from tests.support.calendar import written_day
from tests.support.chat_page import idle_driver, local_chat, open_home, submit, tap, wait_for
from tests.support.notices import freeze, notice

pytestmark = pytest.mark.browser

TODAY = datetime.now(_state.KST).date()
ROWS = (
	"[...document.querySelectorAll('.closing-row')].map((row) => [...row.children].map((part) => part.textContent).join(' | '))"
)


def ahead(days):
	return (TODAY + timedelta(days=days)).isoformat()


def name(days):
	return written_day(TODAY + timedelta(days=days))


def event(title, first, last, day_off=False):
	return {'title': {'ko': f'{title} (ko)', 'en': title}, 'first': ahead(first), 'last': ahead(last), 'day_off': day_off}


CARREL_DAY = date(2026, 12, 28)


def carrel(register_at='13:00'):
	"""The library's private study rooms: applications close at 10:00, and a winner registers two days later."""
	step = {
		'day': '2026-12-30',
		'closes_at': register_at,
		'what': {'ko': '이용료 입금, 신청서 제출', 'en': 'Pay the fee, hand in the form'},
	}
	return {**notice(5, 'Study room draw', deadline=CARREL_DAY.isoformat()), 'closes_at': '10:00', 'next_steps': [step]}


def script(monkeypatch, events=(), items=(), standby=()):
	"""What the server answers. It still rechecks the notices in `items` and `standby`."""
	years = [{'year': TODAY.year, 'source': 'https://www.bufs.ac.kr/', 'events': list(events)}]
	monkeypatch.setattr(academic, 'view', lambda: {'checked_at': None, 'years': years})
	monkeypatch.setattr(
		notices_routes, 'view_notices', lambda: {'items': list(items), 'standby': list(standby), 'checking': False}
	)


def test_the_strip_lists_what_closes_or_begins_soon_with_the_nearest_first(chrome, tmp_path, monkeypatch):
	saved = [
		notice(1, 'Closes today', deadline=ahead(0)),
		notice(2, 'Same day as the exams', deadline=ahead(1)),
		notice(3, 'Closed yesterday', deadline=ahead(-1)),
		notice(4, 'Far away', deadline=ahead(15)),
	]
	script(
		monkeypatch,
		[
			event('Exams', -2, 1),
			event('Registration', 5, 8),
			event('Commencement', 14, 14),
			event('Holiday', 2, 2, day_off=True),
			event('Too far', 15, 15),
			event('Long session', -1, 20),
			event('Over', -5, -1),
		],
		standby=saved,
	)
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, saved)
		wait_for(tab, "document.querySelector('#closing-more').textContent === 'Show 2 more'")
		assert len(tab.js(ROWS)) == 3
		tap(tab, '#closing-more')
		wait_for(tab, "document.querySelector('#closing-more').getAttribute('aria-expanded') === 'true'")
		assert tab.js(ROWS) == [
			f'Today | Closes today | Closes {name(0)}',
			f'Tomorrow | Same day as the exams | Closes {name(1)}',
			f'Tomorrow | Exams | Until {name(1)}',
			f'5 days | Registration | Starts {name(5)}',
			f'14 days | Commencement | {name(14)}',
		]
		assert tab.js("document.querySelector('.closing-row').href") == 'https://www.bufs.ac.kr/notice/1'
		tab.js("document.querySelector('[data-lang=ko]').click()")
		wait_for(tab, "document.querySelector('#closing-title').textContent === '곧 마감'")
		assert tab.js(ROWS)[0].startswith('오늘 | Closes today (ko) | ') and tab.js(ROWS)[0].endswith(' 마감')


def test_everything_due_within_three_days_is_in_sight(chrome, tmp_path, monkeypatch):
	saved = [notice(i, f'Scholarship {i}', deadline=ahead(days)) for i, days in enumerate((0, 1, 2, 3, 3, 4))]
	script(monkeypatch, standby=saved)
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, saved)
		wait_for(tab, "document.querySelectorAll('.closing-row').length === 5")
		assert tab.js("document.querySelector('#closing-more').textContent") == 'Show 1 more'


def test_a_deadline_that_moved_after_the_notice_left_the_panel_reaches_the_strip(chrome, tmp_path, monkeypatch):
	kept = notice(1, 'Scholarship', deadline=ahead(12))
	script(monkeypatch, standby=[{**kept, 'deadline': ahead(2)}])
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, [kept])
		wait_for(tab, f"{ROWS}[0] === '2 days | Scholarship | Closes {name(2)}'")
		assert tab.js("document.querySelectorAll('#notice-list > li').length") == 0, 'a standby notice is not on the panel'


def test_a_saved_notice_without_a_deadline_is_named_not_left_out_quietly(chrome, tmp_path, monkeypatch):
	script(monkeypatch)
	undated = [notice(2, 'No date found', posted=ahead(-3)), notice(3, 'Old news', posted=ahead(-60))]
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, [notice(1, 'Scholarship', deadline=ahead(4)), *undated])
		note = "document.querySelector('#closing-note').textContent"
		wait_for(
			tab, f"{note} === 'Check the notice for the exact time and any changes. No deadline was found for 1 saved notice.'"
		)


def test_days_are_counted_in_korea_wherever_the_student_is(chrome, tmp_path, monkeypatch):
	kept = notice(1, 'Scholarship', deadline=ahead(1))
	script(monkeypatch, items=[kept])
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		for zone in ('Pacific/Kiritimati', 'Pacific/Pago_Pago'):  # at any moment one of them has another date than Korea
			tab.send('Emulation.setTimezoneOverride', timezoneId=zone)
			try:
				open_home(tab, base, [kept])
				wait_for(tab, f"{ROWS}[0] === 'Tomorrow | Scholarship | Closes {name(1)}'")
				wait_for(tab, "document.querySelector('#notice-list .notice-change')?.textContent === 'Closes tomorrow'")
			finally:
				tab.send('Emulation.setTimezoneOverride', timezoneId='')


def test_a_calendar_date_turns_the_calendar_to_its_day(chrome, tmp_path, monkeypatch):
	script(monkeypatch, [event('Exams', 6, 9)])
	day = f'document.querySelector(\'[data-calendar-day="{ahead(6)}"]\')'
	in_view = f'(({{top, bottom}}) => top >= 56 && bottom <= innerHeight)({day}.getBoundingClientRect())'
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		tab.send('Emulation.setDeviceMetricsOverride', width=1280, height=460, deviceScaleFactor=1, mobile=False)
		open_home(tab, base)
		wait_for(tab, "document.querySelectorAll('.closing-row').length === 1")
		tab.js("document.querySelector('#calendar-disclosure').open = false")
		tap(tab, '#menu-toggle')
		wait_for(tab, "document.querySelector('#menu-toggle').getAttribute('aria-expanded') === 'false'")
		tap(tab, '.closing-row')
		wait_for(tab, f"{day}?.getAttribute('aria-pressed') === 'true'")
		assert tab.js("document.querySelector('#menu-toggle').getAttribute('aria-expanded')") == 'true'
		assert tab.js("document.querySelectorAll('#calendar-events li').length") == 1
		wait_for(tab, in_view)

		tab.send('Emulation.setDeviceMetricsOverride', width=360, height=640, deviceScaleFactor=1, mobile=False)
		try:
			open_home(tab, base)
			wait_for(tab, "document.querySelectorAll('.closing-row').length === 1")
			assert not tab.js("document.querySelector('#calendar-disclosure').open")
			tab.js('scrollTo(0, 200)')  # the menu is out of view
			tap(tab, '.closing-row')
			wait_for(tab, f'!!{day} && {in_view}')
			time.sleep(0.6)  # it must also come to rest in view
			assert tab.js(in_view) and tab.js(f'document.activeElement === {day}')
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_the_strip_is_only_there_at_home_and_only_with_something_to_say(chrome, tmp_path, monkeypatch):
	kept = notice(1, 'Scholarship', deadline=ahead(4))
	script(monkeypatch, items=[kept])
	seen = "document.querySelector('#closing-soon').checkVisibility()"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base)
		wait_for(tab, "document.querySelectorAll('#notice-list > li').length === 1")
		assert not tab.js(seen)
		tap(tab, '#notice-list .notice-save')
		wait_for(tab, seen)  # saving a notice is enough; no reload
		tap(tab, '#notice-list .notice-save')
		wait_for(tab, f'!{seen}')
		tap(tab, '#notice-list .notice-save')
		wait_for(tab, seen)
		submit(tab, 'Hello')
		wait_for(tab, f'!{seen}')


def test_a_period_that_begins_today_is_listed_with_its_end(chrome, tmp_path, monkeypatch):
	script(monkeypatch, [event('Registration', 0, 3), event('Winter session', 0, 21)])
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base)
		wait_for(tab, "document.querySelectorAll('.closing-row').length === 3")
		assert tab.js(ROWS) == [
			f'Today | Registration | Starts {name(0)}',
			f'Today | Winter session | Starts {name(0)}',
			f'3 days | Registration | Until {name(3)}',
		]


def test_what_could_not_be_checked_is_said(chrome, tmp_path, monkeypatch):
	script(monkeypatch)
	note = "document.querySelector('#closing-note').textContent"
	seen = "document.querySelector('#closing-soon').checkVisibility()"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, [notice(1, 'No longer rechecked', deadline=ahead(4))])
		wait_for(tab, f"{ROWS}[0] === '4 days | No longer rechecked | Closes {name(4)} · Check date'")

		open_home(tab, base, [notice(2, 'No date found', posted=ahead(-3))])
		wait_for(tab, f"{seen} && {note} === 'No deadline was found for 1 saved notice.'")

		monkeypatch.setattr(academic, 'view', lambda: 1 / 0)
		open_home(tab, base)
		wait_for(tab, f"{seen} && {note} === 'Couldn’t load the academic calendar.'")


def test_a_page_left_open_turns_the_day(chrome, tmp_path, monkeypatch):
	saved = [notice(1, 'Due today', deadline=ahead(0)), notice(2, 'Due tomorrow', deadline=ahead(1))]
	script(monkeypatch, standby=saved)
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, saved)
		wait_for(tab, "document.querySelectorAll('.closing-row').length === 2")
		tab.js("""(() => {
			const Real = Date;
			window.Date = class extends Real { constructor(...given) { given.length ? super(...given) : super(Real.now() + 86400000); } };
			document.dispatchEvent(new Event('visibilitychange'));
		})()""")
		assert tab.js(ROWS) == [f'Today | Due tomorrow | Closes {name(1)}']


def test_a_notice_saved_in_another_tab_is_shown_and_never_erased(chrome, tmp_path, monkeypatch):
	first, second = notice(1, 'First', deadline=ahead(5)), notice(2, 'Second', deadline=ahead(2))
	script(monkeypatch, standby=[first, second])
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, [first])
		wait_for(tab, "document.querySelectorAll('.closing-row').length === 1")
		both = json.dumps(json.dumps([{**item, 'saved_at': 1_700_000_000_000 + i} for i, item in enumerate((first, second))]))
		tab.js(f"localStorage.setItem('playground.saved', {both}); true")
		script(monkeypatch, standby=[{**first, 'deadline': ahead(6)}, second])  # the next poll changes the first one
		tab.js('loadNotices(); true')
		wait_for(tab, f"{ROWS}.join() === '2 days | Second | Closes {name(2)},6 days | First | Closes {name(6)}'")
		assert len(json.loads(tab.js("localStorage.getItem('playground.saved')"))) == 2

		tab.js("""(() => {
			const frame = document.body.appendChild(document.createElement('iframe')); // storage events come from other documents
			frame.contentWindow.localStorage.setItem('playground.saved', '[]');
		})()""")
		wait_for(tab, "document.querySelectorAll('.closing-row').length === 0")


@pytest.mark.parametrize(('width', 'height'), [(320, 568), (375, 667)])
def test_a_short_phone_shows_three_dates_and_send_before_scrolling(chrome, tmp_path, monkeypatch, width, height):
	script(monkeypatch, [event(title, 0, 0) for title in ('Winter term registration', 'Grade review', 'Exchange deadline')])
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		try:
			tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=True)
			open_home(tab, base)
			wait_for(tab, "document.querySelectorAll('.closing-row').length === 3")
			# During the language transition Chrome returns the document instead of the button under the pointer.
			wait_for(
				tab,
				"""(() => {
				const close = document.querySelector('#closing-dismiss').getBoundingClientRect();
				return document.elementFromPoint(close.right - 2, close.bottom - 42)?.closest('#closing-dismiss') != null;
			})()""",
			)
			assert tab.js("""(() => {
				const ask = document.querySelector('#ask').getBoundingClientRect();
				const dates = document.querySelector('#closing-list').getBoundingClientRect();
				return scrollY === 0 && dates.height > 0 && dates.bottom <= ask.top && ask.bottom <= innerHeight;
			})()""")
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_a_phone_keeps_the_question_box_in_reach_but_never_over_the_strip(chrome, tmp_path, monkeypatch):
	saved = [notice(i, f'A scholarship with quite a long name, number {i}', deadline=ahead(i % 4)) for i in range(9)]
	script(monkeypatch, standby=saved)
	covered = """(() => {
		const box = document.querySelector('#dock').getBoundingClientRect();
		return [...document.querySelectorAll('.closing-row')].filter((row) => row.getBoundingClientRect().bottom > box.top).length;
	})()"""
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		try:
			# 390 × 664 is what Safari leaves of an iPhone 14.
			for width, height, count in ((390, 844, 3), (390, 844, 9), (390, 664, 3), (360, 640, 3), (360, 640, 9)):
				tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
				open_home(tab, base, saved[:count])
				wait_for(tab, f"document.querySelectorAll('.closing-row').length === {count}")
				assert tab.js(covered) == 0, (height, count)
				assert tab.js('document.documentElement.scrollWidth <= innerWidth')
				if count == 3:
					assert tab.js(
						"scrollY === 0 && document.querySelector('#ask').getBoundingClientRect().bottom <= innerHeight"
					), height
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_the_tasks_of_a_student_hardly_move_the_home_screen_below_a_closed_menu(chrome, tmp_path, monkeypatch):
	saved = [notice(i, f'Scholarship {i}', deadline=ahead(i)) for i in range(1, 4)]
	script(monkeypatch, standby=saved)
	box = "document.querySelector('#ask').getBoundingClientRect().top"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		try:
			for width, height in ((360, 740), (768, 1024)):
				tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=False)
				open_home(tab, base, saved)
				wait_for(tab, "document.querySelectorAll('.closing-row').length === 3")
				assert tab.js("document.querySelector('#tasks-disclosure').checkVisibility()")
				moved = tab.js(f"{box} - (document.querySelector('#tasks-disclosure').hidden = true, {box})")
				assert 0 <= moved <= 10, (width, moved)
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_dismissing_hides_the_strip_through_reloads_until_tomorrow_in_korea(chrome, tmp_path, monkeypatch):
	kept = notice(1, 'Scholarship', deadline=ahead(4))
	script(monkeypatch, [event('Exams', -1, 1)], items=[kept])
	seen = "document.querySelector('#closing-soon').checkVisibility()"
	campus = "document.querySelector('.campus:not([hidden])').checkVisibility()"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		tab.send('Emulation.setDeviceMetricsOverride', width=1280, height=750, deviceScaleFactor=1, mobile=False)
		try:
			open_home(tab, base, [kept])
			wait_for(tab, f"{seen} && document.querySelectorAll('.closing-row').length === 2")
			assert tab.js(campus), 'the campus art stays visible alongside the strip'
			campus_top = tab.js("document.querySelector('.campus:not([hidden])').getBoundingClientRect().top")
			assert tab.js("document.querySelector('#closing-dismiss').getAttribute('aria-label')") == 'Dismiss closing soon'

			# Pointer tap dismisses without stealing focus into the composer.
			tap(tab, '#closing-dismiss')
			wait_for(tab, f'!{seen}')
			wait_for(
				tab,
				"document.getAnimations().every((a) => a.playState !== 'running' || a.effect?.getTiming().iterations === Infinity)",
			)
			assert tab.js(campus)
			assert tab.js("document.querySelector('.campus:not([hidden])').getBoundingClientRect().top") > campus_top
			assert tab.js('document.activeElement?.id') != 'ask-text'

			# A reload and a language switch keep the strip hidden.
			tab.js('window.old = true; true')
			tab.goto(base, '!window.old && !!document.querySelector("#ask-text")')
			wait_for(tab, "document.querySelectorAll('#notice-list > li').length === 1")
			assert not tab.js(seen)
			tab.js("document.querySelector('[data-lang=ko]').click()")
			wait_for(tab, "document.documentElement.lang === 'ko'")
			assert not tab.js(seen)

			# Unsaving one of the dismissed notices does not bring the strip back for what remains.
			tap(tab, '#notice-list .notice-save')
			wait_for(tab, "JSON.parse(localStorage.getItem('playground.saved') || '[]').length === 0")
			assert not tab.js(seen)

			# Turning the day in Korea brings the strip back.
			tab.js("""(() => {
				const Real = Date;
				window.Date = class extends Real { constructor(...given) { given.length ? super(...given) : super(Real.now() + 86400000); } };
				document.dispatchEvent(new Event('visibilitychange'));
			})()""")
			wait_for(tab, seen)
			assert tab.js("document.querySelector('#closing-dismiss').getAttribute('aria-label')") == '곧 마감 닫기'
			assert tab.js(ROWS) == [f'오늘 | Exams (ko) | {tab.js("dateWords.day('" + ahead(1) + "', 'ko')")}까지']
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_a_dismissed_strip_comes_back_for_a_new_or_moved_deadline(chrome, tmp_path, monkeypatch):
	first = notice(1, 'First', deadline=ahead(4))
	second = notice(2, 'Second', deadline=ahead(6))
	far = notice(3, 'Far away', deadline=ahead(20))
	undated = notice(4, 'No date found', posted=ahead(-2))
	script(
		monkeypatch,
		[event('Exams', 0, 2), event('Registration', 5, 8), event('Seminar', 9, 9)],
		items=[first, second, far, undated],
	)
	seen = "document.querySelector('#closing-soon').checkVisibility()"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, [first])
		wait_for(tab, f"{seen} && document.querySelector('#closing-more').textContent === 'Show 2 more'")
		tap(tab, '#closing-more')
		wait_for(tab, "document.querySelector('#closing-more').getAttribute('aria-expanded') === 'true'")

		tap(tab, '#closing-dismiss')
		wait_for(tab, f'!{seen}')

		# Saving a far-away notice adds nothing to the strip, so it stays hidden.
		tap(tab, '#notice-list > li:nth-child(3) .notice-save')
		wait_for(tab, "JSON.parse(localStorage.getItem('playground.saved')).length === 2")
		assert not tab.js(seen)

		# Saving a notice within two weeks brings the strip back, collapsed again.
		tap(tab, '#notice-list > li:nth-child(2) .notice-save')
		wait_for(tab, seen)
		assert tab.js("document.querySelector('#closing-more').getAttribute('aria-expanded')") == 'false'

		# Moving a dismissed notice's deadline also brings the strip back.
		tap(tab, '#closing-dismiss')
		wait_for(tab, f'!{seen}')
		script(
			monkeypatch,
			[event('Exams', 0, 2), event('Registration', 5, 8), event('Seminar', 9, 9)],
			items=[{**first, 'deadline': ahead(2)}, second, far, undated],
		)
		tab.js('loadNotices(); true')
		wait_for(tab, f"{seen} && {ROWS}.includes('2 days | First | Closes {name(2)}')")

		# Saving a recent notice without a deadline brings the strip back with its note.
		tap(tab, '#closing-dismiss')
		wait_for(tab, f'!{seen}')
		tab.js("document.querySelector('#notice-list > li:nth-child(4) .notice-save').scrollIntoView({ block: 'center' }); true")
		tap(tab, '#notice-list > li:nth-child(4) .notice-save')
		wait_for(
			tab,
			f"{seen} && document.querySelector('#closing-note').textContent.includes('No deadline was found for 1 saved notice.')",
		)


def test_keyboard_dismissal_moves_focus_and_syncs_across_tabs(chrome, tmp_path, monkeypatch):
	kept = notice(1, 'Scholarship', deadline=ahead(3))
	script(monkeypatch, items=[kept])
	seen = "document.querySelector('#closing-soon').checkVisibility()"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, [kept])
		wait_for(tab, seen)

		# Keyboard dismissal moves focus into the question box instead of dropping it on body.
		tab.js("""(() => {
			document.documentElement.removeAttribute('data-pointer');
			const btn = document.querySelector('#closing-dismiss');
			btn.focus();
			btn.click();
		})()""")
		wait_for(tab, f'!{seen}')
		assert tab.js('document.activeElement?.id') == 'ask-text'

		# Clearing dismissal in another tab brings the strip back here, and dismissing there hides it here.
		tab.js("""(() => {
			const frame = document.body.appendChild(document.createElement('iframe'));
			frame.contentWindow.localStorage.removeItem('playground.closingDismissed');
		})()""")
		wait_for(tab, seen)
		payload = json.dumps(json.dumps({'day': ahead(0), 'seen': [f'notice:{kept["key"]}:{ahead(3)}']}))
		tab.js(f"""(() => {{
			const frame = document.body.appendChild(document.createElement('iframe'));
			frame.contentWindow.localStorage.setItem('playground.closingDismissed', {payload});
		}})()""")
		wait_for(tab, f'!{seen}')


def test_an_hour_closes_a_notice_and_its_next_step_stays(chrome, tmp_path, monkeypatch):
	kept = carrel()
	script(monkeypatch, items=[kept])
	card = "document.querySelector('#notice-list > li')"
	foot = f"{card}.querySelector('.notice-change').textContent"
	lines = f"[...{card}.querySelectorAll('.notice-step')].map((line) => line.textContent)"
	step = 'If you applied: Pay the fee, hand in the form · Study room draw'
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, [kept])
		wait_for(tab, f'!!{card}')
		freeze(tab, CARREL_DAY, 9, 59)
		assert tab.js(ROWS) == [
			'Today | Study room draw | Closes Mon, Dec 28 at 10:00 AM',
			f'2 days | {step} | Closes Wed, Dec 30 at 1:00 PM',
		]
		assert tab.js(foot) == 'Closes today at 10:00 AM'
		assert tab.js(lines) == ['If you applied, by Wed, Dec 30 at 1:00 PM: Pay the fee, hand in the form']
		tab.js("document.querySelector('[data-lang=ko]').click()")
		wait_for(tab, f"{foot} === '오늘 오전 10:00 마감'")
		assert tab.js(ROWS)[0] == '오늘 | Study room draw (ko) | 12월 28일 (월) 오전 10:00 마감'
		assert tab.js(lines) == ['신청했다면 12월 30일 (수) 오후 1:00까지: 이용료 입금, 신청서 제출']
		tab.js("document.querySelector('[data-lang=en]').click()")
		wait_for(tab, f"{foot} === 'Closes today at 10:00 AM'")

		freeze(tab, CARREL_DAY - timedelta(days=1), 12)
		assert tab.js(foot) == 'Closes tomorrow at 10:00 AM'
		freeze(tab, CARREL_DAY - timedelta(days=5), 12)
		assert tab.js(foot) == '5 days left · 10:00 AM'
		freeze(tab, CARREL_DAY - timedelta(days=20), 12)
		assert tab.js(foot) == 'Closes Mon, Dec 28 at 10:00 AM'

		freeze(tab, CARREL_DAY, 10)  # the hour passes while the page is open
		assert tab.js(ROWS) == [f'2 days | {step} | Closes Wed, Dec 30 at 1:00 PM']
		assert tab.js(foot) == 'Closed' and len(tab.js(lines)) == 1
		freeze(tab, CARREL_DAY + timedelta(days=2), 13)
		assert tab.js(ROWS) == [] and tab.js(lines) == []


def test_a_dismissed_strip_comes_back_when_the_hour_of_a_next_step_moves(chrome, tmp_path, monkeypatch):
	kept = carrel()
	script(monkeypatch, items=[kept])
	seen = "document.querySelector('#closing-soon').checkVisibility()"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base, [kept])
		wait_for(tab, "!!document.querySelector('#notice-list > li')")
		freeze(tab, CARREL_DAY, 9)
		wait_for(tab, f"{seen} && document.querySelectorAll('.closing-row').length === 2")
		tap(tab, '#closing-dismiss')
		wait_for(tab, f'!{seen}')
		freeze(tab, CARREL_DAY, 10)  # a line that passed is nothing new
		assert not tab.js(seen)
		script(monkeypatch, items=[carrel(register_at='11:00')])
		tab.js('loadNotices(); true')
		wait_for(tab, f"{seen} && {ROWS}[0].endsWith('Closes Wed, Dec 30 at 11:00 AM')")
