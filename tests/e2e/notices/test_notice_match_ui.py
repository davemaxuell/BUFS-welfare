"""The "for you" label on the notice cards, in a real headless browser. The model is a stand-in."""

import pytest

from app import main
from app.features.notices import Matcher
from app.features.notices import routes as notices_routes
from app.features.notices._match import Chosen
from tests.support.chat_page import serve_app, tap, wait_for
from tests.support.notices import keep, pick
from tests.support.profile import chip, find, load, open_profile

pytestmark = pytest.mark.browser

LABELLED = "[...document.querySelectorAll('#notice-list > li')].filter((c) => c.querySelector('.notice-mine').checkVisibility()).map((c) => c.dataset.noticeCard).join()"
CARDS = "[...document.querySelectorAll('#notice-list > li')].map((c) => [c.dataset.noticeCard, c.offsetHeight]).join()"


def close_profile(tab):
	tab.js(f'{find("#profile")}.close()')


def test_the_label_follows_the_profile_and_moves_nothing(chrome, tmp_path, monkeypatch):
	items = [
		{
			'key': f'fake.a:{n}',
			'url': f'https://www.bufs.ac.kr/{n}',
			'board': {'ko': '학사', 'en': 'Academic'},
			'title': {'ko': f'공지 {n}', 'en': f'Notice {n}'},
			'posted': '2026-12-20',
			'deadline': None,
		}
		for n in (1, 2, 3)
	]
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': items, 'checking': False})
	keep(tmp_path, pick(1, '전체 재학생'), pick(2, '3학년'), pick(3, '4학년'))
	asked = []

	async def by_year(facts, picks, today):
		asked.append(facts)
		keys = {'3': ['fake.a:2'], '4': ['fake.a:3']}.get(facts.get('year_of_study'), [])
		return Chosen(keys=keys, suits=['fake.a:1'] if 'interests' in facts else [])

	async def driver(question, steps, emit):
		return {'type': 'done', 'answer': 'Done.'}

	app = main.build_app(database=tmp_path / 'chat.sqlite', driver=driver, scope_check=False)
	app.state.keepers = ()
	app.state.matcher = Matcher(tmp_path, by_year)
	tab, _ = chrome
	with serve_app(app) as base:
		load(tab, base)
		tab.js("document.querySelector('#notice-disclosure').open = true")
		wait_for(tab, f'({CARDS}).includes("fake.a:3")')
		plain = tab.js(CARDS)
		assert tab.js(LABELLED) == ''

		open_profile(tab)
		tap(tab, chip('year_of_study', '3'))
		wait_for(tab, f"{find('#profile-status')}.textContent === 'Saved'")
		assert asked == [], 'it asked before the window closed'
		close_profile(tab)
		wait_for(tab, f'({LABELLED}) === "fake.a:2"')
		assert tab.js(CARDS) == plain
		assert tab.js(find('.notice-mine:not([hidden])') + '.textContent') == 'For you'

		open_profile(tab)
		tap(tab, chip('year_of_study', '4'))
		wait_for(tab, f'({LABELLED}) === ""')
		close_profile(tab)
		wait_for(tab, f'({LABELLED}) === "fake.a:3"')

		load(tab, base)
		wait_for(tab, f'({LABELLED}) === "fake.a:3"')
		assert asked == [{'year_of_study': '3'}, {'year_of_study': '4'}]

		open_profile(tab)
		tab.js(f'{find(chip("interests", "study_abroad"))}.click()')
		wait_for(tab, f"{find('#profile-status')}.textContent === 'Saved'")
		close_profile(tab)
		wait_for(tab, f'({LABELLED}) === "fake.a:1,fake.a:3"')
		words = "[...document.querySelectorAll('.notice-mine:not([hidden])')].map((n) => n.textContent).join()"
		assert tab.js(words) == 'Your interests,For you' and tab.js(CARDS) == plain
