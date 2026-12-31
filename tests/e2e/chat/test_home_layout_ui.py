"""The first question, campus links and notices on a phone and on a laptop."""

import pytest

from app.features.notices import routes
from tests.support.chat_page import idle_driver, local_chat, tap, wait_for
from tests.support.notices import notice

pytestmark = pytest.mark.browser


def test_home_shows_the_question_before_examples_and_names_each_site(chrome, tmp_path):
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		try:
			for width, height in ((375, 667), (320, 568), (390, 844), (768, 1024), (1366, 768)):
				tab.send(
					'Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=width < 600
				)
				tab.js('window.previousPage = true')
				tab.goto(base, '!window.previousPage && !!document.querySelector("#ask-text")')
				tab.js('document.fonts.ready.then(() => true)')
				for lang, library in (('ko', '도서관'), ('en', 'Library')):
					tab.js(f'document.querySelector("[data-lang={lang}]").click()')
					wait_for(tab, f'document.documentElement.lang === "{lang}"')
					assert tab.js("""(() => {
						const ask = document.querySelector('#ask').getBoundingClientRect();
						return ask.top >= 0 && ask.bottom <= innerHeight &&
							ask.bottom <= document.querySelector('.examples').getBoundingClientRect().top;
					})()"""), (width, lang)
					names = tab.js("""[...document.querySelectorAll('.sites a')].filter(a => a.checkVisibility())
						.map(a => a.innerText.trim())""")
					assert len(names) == 8 and all(names) and library in names[4], (width, lang, names)
					assert tab.js('document.documentElement.scrollWidth <= innerWidth')
					if width == 390 and lang == 'ko':
						assert tab.js(
							"document.querySelector('.examples li:last-child button').getBoundingClientRect().bottom <= innerHeight"
						)
					if width < 600:
						assert tab.js("document.querySelector('#hint-toggle').offsetHeight >= 44")
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_short_notices_leave_more_room_for_other_notices(chrome, tmp_path, monkeypatch):
	items = [notice(1, 'Bus times'), notice(2, 'Winter scholarship application dates for exchange students')]
	monkeypatch.setattr(routes, 'view_notices', lambda: {'items': items, 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		tab.js('document.querySelector("[data-lang=en]").click()')
		wait_for(tab, 'document.querySelectorAll("#notice-list > li").length === 2')
		if not tab.js('document.querySelector("#notice-disclosure").open'):
			tap(tab, '#notice-disclosure summary')
		wait_for(tab, 'document.querySelector("#notice-list li").checkVisibility()')
		short, long = tab.js('[...document.querySelectorAll("#notice-list > li")].map(card => card.offsetHeight)')
		assert 0 < short < long
		try:
			tab.send('Emulation.setDeviceMetricsOverride', width=375, height=667, deviceScaleFactor=1, mobile=True)
			wait_for(tab, 'document.querySelector("#notice-disclosure").open === false')
			tap(tab, '#notice-disclosure summary')
			wait_for(tab, 'document.querySelector("#notice-list li").checkVisibility()')
			assert tab.js("""[...document.querySelectorAll('.notice-tab, .notice-filter')]
				.every(button => button.offsetHeight >= 44 && button.offsetWidth >= 44)""")
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')
