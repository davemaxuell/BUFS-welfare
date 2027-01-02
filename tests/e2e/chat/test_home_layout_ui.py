"""The first question, campus links and notices on a phone and on a laptop."""

import asyncio
import threading

import pytest

from app.features.notices import routes
from tests.support.chat_page import answers, idle_driver, local_chat, submit, tap, wait_for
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


def test_a_narrow_chat_keeps_one_new_question_action_and_shows_the_whole_wait_message(chrome, tmp_path):
	release = threading.Event()

	async def driver(question, steps, emit):
		await asyncio.to_thread(release.wait, 20)
		return {'type': 'done', 'answer': 'Open the calendar.'}

	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		try:
			tab.send('Emulation.setDeviceMetricsOverride', width=320, height=568, deviceScaleFactor=1, mobile=True)
			tab.goto(base, '!!document.querySelector("#ask-text")')
			tab.js('document.querySelector("[data-lang=en]").click()')
			wait_for(tab, "document.documentElement.lang === 'en'")
			submit(tab, 'Where are the dates?')
			wait_for(tab, "document.querySelector('#work-label').innerText.includes('Reading')")
			assert tab.js("""(() => {
				const line = document.querySelector('#work-label');
				const stop = document.querySelector('#stop').getBoundingClientRect();
				return line.scrollWidth <= line.clientWidth && stop.right <= innerWidth && stop.bottom <= innerHeight;
			})()""")
			release.set()
			answers(tab, 1)
			assert tab.js("document.querySelector('#new-question').innerText.trim()") == 'New question'
			assert not tab.js("document.querySelector('#new-chat').checkVisibility()")
			assert tab.js('document.documentElement.scrollWidth <= innerWidth')
		finally:
			release.set()
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_on_a_phone_the_waiting_card_keeps_its_height_when_it_says_what_is_read(chrome, tmp_path):
	"""Two lines fit beside the button. A card that grows covers what the student reads meanwhile, and its copy must not jump as it fades."""
	release = threading.Event()

	async def driver(question, steps, emit):
		await asyncio.to_thread(release.wait, 20)
		return {'type': 'done', 'answer': 'In April.'}

	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		try:
			tab.send('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=1, mobile=True)
			tab.goto(base, '!!document.querySelector("#ask-text")')
			tab.js('document.querySelector("[data-lang=en]").click()')
			submit(tab, 'When is the festival?')
			wait_for(tab, "document.querySelector('#stop').checkVisibility()")
			heights = tab.js("""(() => {
				const [card, step, detail] = ['.wait-card', '#work-label', '#work-detail'].map((part) => document.querySelector(part));
				const high = ([line, more]) => {
					step.textContent = line;
					detail.textContent = more;
					detail.hidden = !more;
					return card.offsetHeight;
				};
				const seen = [['Understanding your question…', ''], ['Found 2 of the 3 things to check', 'Reading a page I found']].map(high);
				fadeOutWait(document.querySelector('#wait'));
				return [...seen, document.querySelector('.wait-ghost .wait-card').offsetHeight];
			})()""")
			assert len(set(heights)) == 1, heights
		finally:
			release.set()
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_settings_fit_a_short_window_and_keep_language_first(chrome, tmp_path):
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		try:
			tab.send('Emulation.setDeviceMetricsOverride', width=640, height=320, deviceScaleFactor=1, mobile=True)
			tab.goto(base, '!!document.querySelector("#ask-text")')
			tap(tab, '#settings-toggle')
			wait_for(tab, "document.querySelector('#settings').matches(':popover-open')")
			assert tab.js("""(() => {
				const menu = document.querySelector('#settings');
				const first = menu.querySelector('button');
				menu.scrollTop = menu.scrollHeight;
				return first.hasAttribute('data-lang') && menu.getBoundingClientRect().bottom <= innerHeight
					&& menu.querySelector('#delete-all').getBoundingClientRect().bottom <= innerHeight;
			})()""")
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')


def test_home_intro_rotates_across_thirty_wordings_and_fits_mobile_screens(chrome, tmp_path):
	tab, _ = chrome
	original_ko = '오늘도 부산외대에서의 하루를 응원해요. 캠퍼스 생활, 무엇이든 물어보세요!'
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			tab.js(
				"localStorage.removeItem('playground.intro'); localStorage.removeItem('playground.theme'); document.querySelector('[data-lang=ko]').click()"
			)
			wait_for(tab, "document.documentElement.lang === 'ko'")
			ko_intros, en_intros = tab.js('[WORDS.ko.intros, WORDS.en.intros]')
			assert len(ko_intros) == 30 and len(en_intros) == 30
			assert len(set(ko_intros)) == 30 and len(set(en_intros)) == 30
			assert original_ko in ko_intros

			seen = []
			for _ in range(6):
				tab.js('window.previousPage = true')
				tab.goto(base, '!window.previousPage && !!document.querySelector(".hero .intro")?.textContent')
				wait_for(tab, "document.documentElement.lang === 'ko'")
				shown_ko = tab.js("document.querySelector('.hero .intro').textContent")
				assert shown_ko in ko_intros
				index = ko_intros.index(shown_ko)
				assert tab.js("localStorage.getItem('playground.intro')") == str(index)
				if seen:
					assert index != seen[-1]
				seen.append(index)

			# Switching languages keeps the same chosen intro line.
			chosen = seen[-1]
			tab.js("document.querySelector('[data-lang=en]').click()")
			wait_for(tab, "document.documentElement.lang === 'en'")
			assert tab.js("document.querySelector('.hero .intro').textContent") == en_intros[chosen]
			tab.js("document.querySelector('[data-lang=ko]').click()")
			wait_for(tab, "document.documentElement.lang === 'ko'")
			assert tab.js("document.querySelector('.hero .intro').textContent") == ko_intros[chosen]

			# Every one of the 30 intros fits narrow mobile viewports in both languages and themes.
			light_colour = tab.js("getComputedStyle(document.querySelector('.hero .intro')).color")
			tab.js("document.querySelector('#theme-switch').click()")
			wait_for(tab, "document.documentElement.dataset.theme === 'dark'")
			dark_colour = tab.js("getComputedStyle(document.querySelector('.hero .intro')).color")
			assert dark_colour != light_colour
			tab.js("document.querySelector('#theme-switch').click()")
			wait_for(tab, "document.documentElement.dataset.theme === 'light'")

			for width, height in ((320, 568), (390, 844)):
				tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=True)
				tab.js('window.previousPage = true')
				tab.goto(base, '!window.previousPage && !!document.querySelector("#ask-text")')
				tab.js('document.fonts.ready.then(() => true)')
				for lang, expected in (('ko', ko_intros), ('en', en_intros)):
					tab.js(f'document.querySelector("[data-lang={lang}]").click()')
					wait_for(tab, f'document.documentElement.lang === "{lang}"')
					for i, line in enumerate(expected):
						tab.js(f'state.intro = {i}; render(); true')
						assert tab.js("document.querySelector('.hero .intro').textContent") == line
						assert tab.js('document.documentElement.scrollWidth <= innerWidth'), (width, lang, i)
						assert tab.js("""(() => {
							const ask = document.querySelector('#ask').getBoundingClientRect();
							return ask.top >= 0 && ask.bottom <= innerHeight &&
								ask.bottom <= document.querySelector('.examples').getBoundingClientRect().top;
						})()"""), (width, lang, i)
						if width == 390 and lang == 'ko':
							assert tab.js(
								"document.querySelector('.examples li:last-child button').getBoundingClientRect().bottom <= innerHeight"
							), (width, lang, i)
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')
