"""The filter on the notices panel, in a real headless browser. Only the notice feed and the label's model are scripted."""

from datetime import date, datetime, timedelta

import pytest

from app import main
from app.core.clock import KST
from app.features.notices import Matcher
from app.features.notices import routes as notices_routes
from app.features.notices._match import Chosen
from tests.support.chat_page import idle_driver, local_chat, press_escape, serve_app, tap, wait_for
from tests.support.notices import freeze, keep, pick
from tests.support.profile import chip, find, load, settle

pytestmark = pytest.mark.browser

SHOWN = "[...document.querySelectorAll('#notice-disclosure .notice-list > li')].filter((c) => c.checkVisibility({ visibilityProperty: true })).map((c) => c.dataset.noticeCard.split(':')[1]).join()"
MENU = "[...document.querySelectorAll('#notice-filter-menu button')].map((b) => [b.dataset.filter, b.querySelector('.filter-count').textContent, b.getAttribute('aria-checked')].join(' ')).join()"
PILL = "document.querySelector('#notice-filter-on').checkVisibility() ? document.querySelector('#notice-filter-on').textContent.trim() : ''"
NONE = "document.querySelector('#notice-none').checkVisibility() ? document.querySelector('#notice-none p').textContent : ''"
ACADEMIC, AID = {'ko': '학사', 'en': 'Academic'}, {'ko': '장학', 'en': 'Scholarship'}


def notice(number, board, deadline=None):
	return {
		'key': f'fake.a:{number}', 'url': f'https://www.bufs.ac.kr/{number}', 'board': board,
		'title': {'ko': f'공지 {number}', 'en': f'Notice {number}'}, 'posted': '2026-12-01', 'deadline': deadline,
	}  # fmt: skip


def serve(tmp_path, monkeypatch, fits=()):
	soon = (date.today() + timedelta(days=2)).isoformat()
	items = [notice(1, ACADEMIC), notice(2, AID, soon), notice(3, AID)]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': items, 'checking': False})
	keep(tmp_path, *(pick(n, '재학생') for n in (1, 2, 3)))

	async def match(facts, picks, today):
		return Chosen(keys=[], suits=list(fits))

	async def driver(question, steps, emit):
		return {'type': 'done', 'answer': 'Done.'}

	app = main.build_app(database=tmp_path / 'chat.sqlite', driver=driver, scope_check=False)
	app.state.keepers = ()
	app.state.matcher = Matcher(tmp_path, match)
	return serve_app(app)


def show(tab, base, height=1000):
	tab.send('Emulation.setDeviceMetricsOverride', width=1280, height=height, deviceScaleFactor=1, mobile=False)
	load(tab, base)
	tab.js("document.querySelector('#notice-disclosure').open = true")
	wait_for(tab, f'({SHOWN}) === "1,2,3"')


def choose(tab, name):
	tap(tab, '#notice-filter')
	wait_for(tab, "document.querySelector('#notice-filter-menu').matches(':popover-open')")
	settle(tab)
	tap(tab, f'#notice-filter-menu [data-filter="{name}"]')
	wait_for(tab, "!document.querySelector('#notice-filter-menu').matches(':popover-open')")


def test_a_filter_narrows_the_list_in_place_and_the_pill_turns_it_off(chrome, tmp_path, monkeypatch):
	tab, _ = chrome
	with serve(tmp_path, monkeypatch) as base:
		show(tab, base)
		tab.js("window.cards = [...document.querySelectorAll('#notice-list > li')]; true")
		assert tab.js(PILL) == ''
		tap(tab, '#notice-filter')
		wait_for(tab, "document.activeElement.dataset.filter === 'all'")
		assert tab.js(MENU) == 'all 3 true,mine 0 false,soon 1 false,board:학사 1 false,board:장학 2 false'
		press_escape(tab)

		choose(tab, 'board:장학')
		assert tab.js(SHOWN) == '2,3'
		assert tab.js(PILL) == 'Scholarship · 2'
		choose(tab, 'soon')
		assert tab.js(SHOWN) == '2'
		assert tab.js(PILL) == 'Closing soon · 1'
		assert tab.js("window.cards.every((c, i) => c === document.querySelectorAll('#notice-list > li')[i])"), (
			'the cards were redrawn'
		)

		tab.js("document.querySelector('[data-lang=ko]').click()")
		wait_for(tab, f"({PILL}) === '곧 마감 1개'")
		tap(tab, '#notice-filter-on')
		wait_for(tab, f'({SHOWN}) === "1,2,3"')
		assert tab.js(PILL) == '' and tab.js("document.activeElement.id === 'notice-filter'")


def test_the_filter_also_covers_the_saved_list_and_lasts_through_a_reload(chrome, tmp_path, monkeypatch):
	tab, _ = chrome
	with serve(tmp_path, monkeypatch) as base:
		show(tab, base)
		tap(tab, '#notice-list > li:nth-child(1) .notice-save')
		choose(tab, 'board:장학')
		tap(tab, '[data-notice-tab="saved"]')
		wait_for(tab, f'({NONE}) === "No notices match this filter."')
		assert tab.js(SHOWN) == ''

		tab.goto(base, '!!document.querySelector("#ask-text")')
		wait_for(tab, f'({NONE}) !== ""')
		tap(tab, '#notice-none-act')
		wait_for(tab, f'({SHOWN}) === "1"')
		assert tab.js(NONE) == ''


def test_for_you_asks_for_a_profile_first_and_then_shows_what_fits(chrome, tmp_path, monkeypatch):
	tab, _ = chrome
	with serve(tmp_path, monkeypatch, fits=['fake.a:3']) as base:
		show(tab, base)
		choose(tab, 'mine')
		assert tab.js(SHOWN) == ''
		assert tab.js(NONE) == 'Fill in your profile to see the notices that suit you.'
		tap(tab, '#notice-none-act')
		wait_for(tab, f'{find("#profile")}.open')
		tap(tab, chip('year_of_study', '3'))
		wait_for(tab, f"{find('#profile-status')}.textContent === 'Saved'")
		tab.js(f'{find("#profile")}.close()')
		wait_for(tab, f'({SHOWN}) === "3"')
		assert tab.js(NONE) == '' and tab.js(PILL) == 'Suits you · 1'


def test_a_short_window_keeps_the_empty_message_and_its_button_in_sight(chrome, tmp_path, monkeypatch):
	tab, _ = chrome
	with serve(tmp_path, monkeypatch) as base:
		show(tab, base, height=680)
		choose(tab, 'mine')
		assert (
			tab.js(PILL) == ''
			and tab.js("document.querySelector('#notice-filter').getAttribute('aria-label')") == 'Filter notices: Suits you'
		)
		tap(tab, '#notice-none-act')
		wait_for(tab, f'{find("#profile")}.open')
		tab.js(f'{find("#profile")}.close()')
		choose(tab, 'all')
		wait_for(tab, f'({SHOWN}) === "1,2,3"')


def test_a_hidden_notice_keeps_its_new_dot(chrome, tmp_path, monkeypatch):
	tab, _ = chrome
	with serve(tmp_path, monkeypatch) as base:
		show(tab, base)
		choose(tab, 'soon')
		tab.js("localStorage.setItem('playground.seen', JSON.stringify({'fake.a:9': 1})); true")
		tab.goto('about:blank')
		load(tab, base)
		wait_for(tab, f'({SHOWN}) === "2"')
		tap(tab, '#notice-filter-on')
		wait_for(tab, f'({SHOWN}) === "1,2,3"')
		assert (
			tab.js("[...document.querySelectorAll('#notice-list > li[data-unseen]')].map((c) => c.dataset.noticeCard).join()")
			== 'fake.a:1,fake.a:3'
		)


def test_a_notice_whose_hour_has_passed_today_is_no_longer_closing_soon(chrome, tmp_path, monkeypatch):
	today = datetime.now(KST).date()
	items = [{**notice(1, AID, today.isoformat()), 'closes_at': '10:00'}, notice(2, AID, today.isoformat())]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': items, 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		load(tab, base)
		wait_for(tab, "document.querySelectorAll('#notice-list > li').length === 2")
		freeze(tab, today, 9)
		tap(tab, '#notice-filter')
		tap(tab, '#notice-filter-menu button[data-filter="soon"]')
		wait_for(tab, f"{SHOWN} === '1,2'")
		freeze(tab, today, 10)
		wait_for(tab, f"{SHOWN} === '2'")


def test_closing_soon_keeps_a_closed_notice_while_applicants_have_a_date_ahead(chrome, tmp_path, monkeypatch):
	tab, _ = chrome
	with serve(tmp_path, monkeypatch) as base:
		step = {'day': '2026-12-30', 'closes_at': '13:00', 'what': {'ko': '등록', 'en': 'Register'}}
		drawn = {**notice(1, ACADEMIC, '2026-12-28'), 'closes_at': '10:00', 'next_steps': [step]}
		closed = {**notice(2, AID, '2026-12-28'), 'closes_at': '10:00', 'next_steps': []}
		monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [drawn, closed, notice(3, AID)], 'checking': False})
		show(tab, base)
		freeze(tab, date(2026, 12, 28), 9)
		choose(tab, 'soon')
		wait_for(tab, f'({SHOWN}) === "1,2"')
		freeze(tab, date(2026, 12, 28), 10)
		wait_for(tab, f'({SHOWN}) === "1"')
		freeze(tab, date(2026, 12, 30), 13)
		wait_for(tab, f'({SHOWN}) === ""')
