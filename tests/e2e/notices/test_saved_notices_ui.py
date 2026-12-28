"""The notices panel's saved notices and new-notice dots, in a real headless browser. Only the notice feed and the research driver are scripted."""

import json
from datetime import date, timedelta

import server
from test_answer_integration import chrome, local_chat, submit, tap, wait_for  # noqa: F401  (chrome is a fixture)

SAVED_EMPTY = 'No saved notices yet. Tap a notice’s bookmark to save it.'


def notice(number, title, board='Academic', posted='2026-12-10', deadline=None):
	return {
		'key': f'www.notice_uni:{number}', 'url': f'https://www.bufs.ac.kr/notice/{number}', 'board': {'ko': board, 'en': board},
		'title': {'ko': f'{title} (ko)', 'en': title}, 'posted': posted, 'deadline': deadline,
	}


def find(selector):
	return f'document.querySelector({json.dumps(selector)})'


def stored(tab, name):
	return json.loads(tab.js(f'localStorage.getItem("playground.{name}") || "null"'))


def open_panel(tab, base, cards):
	"""Loads the page in English and waits until the top list is drawn and its cards have finished arriving."""
	tab.goto(base, '!!document.querySelector("#ask-text")')
	tab.js("document.querySelector('[data-lang=en]').click()")
	wait_for(tab, f"document.querySelectorAll('#notice-list > li').length === {cards}")
	wait_for(tab, "document.documentElement.lang === 'en' && document.querySelector('#notice-list .notice-ask-label').textContent === 'Ask about this'")
	wait_for(tab, "document.getAnimations().every((a) => a.animationName !== 'arrive')")


def bookmark(position, tab_name='notice'):
	return f'#{tab_name}-list > li:nth-child({position}) .notice-save'


async def idle_driver(question, steps, emit):
	return {'type': 'done', 'answer': 'Done.'}


def test_bookmarking_updates_in_place_and_switching_lists_never_replays_the_cards_arrival(chrome, tmp_path, monkeypatch):
	listed = [notice(7, 'Scholarship applications'), notice(9, 'Dormitory applications'), notice(11, 'Library hours')]
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': listed, 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_panel(tab, base, 3)
		tab.js("window.cards = [...document.querySelectorAll('#notice-list > li')]; window.first = " + find(bookmark(1)) + '; true')
		assert tab.js(find(bookmark(1)) + '.getAttribute("aria-pressed")') == 'false'
		assert tab.js(find(bookmark(1)) + '.getAttribute("aria-label")') == 'Save'
		assert tab.js(find('#saved-tab') + '.textContent') == 'Saved'

		tap(tab, bookmark(1))
		wait_for(tab, f'{find(bookmark(1))}.getAttribute("aria-pressed") === "true"')
		wait_for(tab, "document.getAnimations().some((a) => a.animationName === 'save-pop')")
		assert tab.js(f'window.first === {find(bookmark(1))} && window.cards.every((li, i) => li === document.querySelectorAll("#notice-list > li")[i])'), 'the card was redrawn'
		assert tab.js(find(bookmark(1)) + '.getAttribute("aria-label")') == 'Unsave'
		assert tab.js(find(bookmark(1) + ' use') + '.getAttribute("href")') == '#i-bookmark-fill'
		assert tab.js(find('#saved-tab') + '.textContent') == 'Saved (1)'
		(snapshot,) = stored(tab, 'saved')
		assert set(snapshot) == {'key', 'url', 'title', 'board', 'posted', 'deadline', 'saved_at'}
		assert snapshot['key'] == listed[0]['key'] and snapshot['title'] == listed[0]['title']

		tap(tab, '[data-notice-tab="saved"]')
		wait_for(tab, "document.getAnimations().some((a) => a.transitionProperty === 'translate')")
		assert tab.js(find('#notice-disclosure') + '.dataset.tab') == 'saved'
		assert tab.js(find('[data-notice-tab="saved"]') + '.getAttribute("aria-pressed")') == 'true'
		assert tab.js("document.querySelectorAll('#saved-list > li').length") == 1
		assert tab.js(find('#saved-list > li h3') + '.textContent.trim()') == 'Scholarship applications'
		assert tab.js(find('#saved-list .notice-ask-label') + '.textContent') == 'Ask about this'
		assert tab.js(find('#saved-list > li') + '.getBoundingClientRect().height') > 40
		assert tab.js(find('#notice-list') + '.getBoundingClientRect().height') == 0, 'the top list should have folded away'

		replayed = tab.js(f"""(() => {{
			{find('[data-notice-tab="top"]')}.click();
			return document.getAnimations().filter((a) => a.animationName === 'arrive' && a.effect.target.closest('#notice-list')).length;
		}})()""")
		assert replayed == 0, 'switching back replayed the cards arriving'
		assert tab.js('window.cards.every((li, i) => li === document.querySelectorAll("#notice-list > li")[i])'), 'the top cards were redrawn'
		assert tab.js(find('#notice-list') + '.getBoundingClientRect().height') > 100

		tap(tab, bookmark(2))
		wait_for(tab, f'{find(bookmark(2))}.getAttribute("aria-pressed") === "true"')
		assert tab.js(find('#saved-tab') + '.textContent') == 'Saved (2)'
		tap(tab, '[data-notice-tab="saved"]')
		wait_for(tab, "document.querySelectorAll('#saved-list > li').length === 2")
		assert tab.js("[...document.querySelectorAll('#saved-list > li h3')].map((h) => h.textContent.trim())") == ['Dormitory applications', 'Scholarship applications'], 'newest saved comes first'

		tab.js(f"window.older = {find('#saved-list > li:nth-child(2)')}; window.olderTop = window.older.getBoundingClientRect().top; true")
		tap(tab, bookmark(1, 'saved'))
		wait_for(tab, "!!document.querySelector('#saved-list > li[data-leaving]')")
		assert tab.js("document.querySelector('#saved-list > li[data-leaving]').getAnimations().some((a) => a.transitionProperty === 'height')"), 'the card should fold, not vanish'
		wait_for(tab, "document.querySelectorAll('#saved-list > li').length === 1")
		assert tab.js('window.older === document.querySelector("#saved-list > li")'), 'the neighbour should stay the same card'
		assert tab.js('window.older.getBoundingClientRect().top < window.olderTop - 20'), 'the card below should have slid up'
		assert tab.js(find('#saved-tab') + '.textContent') == 'Saved (1)'
		assert tab.js(find(bookmark(2)) + '.getAttribute("aria-pressed")') == 'false', 'the top card should be updated in place'
		assert tab.js(f'window.cards[1] === {find("#notice-list > li:nth-child(2)")}')
		assert tab.js("document.querySelector('#saved-status').hidden")

		tap(tab, bookmark(1, 'saved'))
		wait_for(tab, "document.querySelectorAll('#saved-list > li').length === 0")
		wait_for(tab, "!document.querySelector('#saved-status').hidden")
		assert tab.js(find('#saved-status') + '.textContent') == SAVED_EMPTY
		assert tab.js(find('#saved-tab') + '.textContent') == 'Saved'
		assert stored(tab, 'saved') == []


def test_a_saved_notice_outlives_the_lineup_keeps_the_tab_and_still_rides_with_a_question(chrome, tmp_path, monkeypatch):
	later = (date.today() + timedelta(days=30)).isoformat()
	kept = notice(7, 'Scholarship applications', deadline=later)
	other = notice(9, 'Dormitory applications')
	listed = [kept, other]
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': listed, 'checking': False})

	async def background(key):
		return key == kept['key'] and {
			'key': key, 'title': kept['title']['ko'], 'title_en': kept['title']['en'], 'url': kept['url'], 'board': kept['board']['ko'],
			'board_en': kept['board']['en'], 'posted': kept['posted'], 'deadline': kept['deadline'], 'text': 'Scholarship details.', 'files': [],
		} or None

	monkeypatch.setattr(server, 'notice_background', background)
	received = []

	async def driver(question, steps, emit):
		received.append(question)
		return {'type': 'done', 'answer': 'Done.'}

	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		open_panel(tab, base, 2)
		tap(tab, bookmark(1))
		wait_for(tab, f'{find(bookmark(1))}.getAttribute("aria-pressed") === "true"')

		kept['title']['en'] = 'Scholarship applications, extended'
		kept['deadline'] = (date.today() + timedelta(days=45)).isoformat()
		tab.goto(base)
		wait_for(tab, "document.querySelectorAll('#notice-list > li').length === 2")
		tap(tab, '[data-notice-tab="saved"]')
		wait_for(tab, "document.querySelectorAll('#saved-list > li').length === 1")
		assert tab.js(find('#saved-list > li h3') + '.textContent.trim()') == 'Scholarship applications, extended', "the saved card should follow today's wording"
		assert stored(tab, 'saved')[0]['title']['en'] == 'Scholarship applications, extended'

		listed.remove(kept)
		tab.goto(base)
		wait_for(tab, "document.querySelectorAll('#notice-list > li').length === 1")
		assert tab.js(find('#notice-disclosure') + '.dataset.tab') == 'saved', 'the chosen tab lasts the session'
		wait_for(tab, "document.querySelectorAll('#saved-list > li').length === 1")
		assert tab.js(find('#saved-list > li h3') + '.textContent.trim()') == 'Scholarship applications, extended'
		assert tab.js("[...document.querySelectorAll('#notice-list > li')].every((li) => li.dataset.noticeCard !== " + json.dumps(kept['key']) + ')')

		tap(tab, '#saved-list .notice-ask')
		wait_for(tab, f'document.querySelector("#ask-notices .ask-notice")?.dataset.cardKey === {json.dumps(kept["key"])}')
		assert tab.js(find('#saved-list .notice-ask') + '.getAttribute("aria-pressed")') == 'true'
		submit(tab, 'Am I eligible?')
		wait_for(tab, "document.querySelectorAll('.feed > .answer').length === 1")
		assert [n['key'] for n in received[0].notices] == [kept['key']]
		assert received[0].notices[0]['text'] == 'Scholarship details.'

		tab.js("""(() => {
			const saved = JSON.parse(localStorage.getItem('playground.saved'));
			saved[0].deadline = '2020-01-02';
			localStorage.setItem('playground.saved', JSON.stringify(saved));
		})()""")
		tab.goto(base)
		wait_for(tab, "document.querySelectorAll('#saved-list > li').length === 1")
		assert tab.js(find('#saved-list .notice-change') + '.textContent.trim()') == 'Closed'
		closed, quiet = tab.js(f"[getComputedStyle({find('#saved-list .notice-change')}).color, getComputedStyle({find('#saved-list .notice-meta')}).color]")
		assert closed == quiet, 'a closed notice is in the secondary ink'


def test_cards_not_seen_on_the_last_visit_carry_a_dot_that_stays_for_this_visit(chrome, tmp_path, monkeypatch):
	first, second, third = notice(7, 'Scholarship applications'), notice(9, 'Dormitory applications'), notice(11, 'Library hours')
	listed = [first, second]
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': listed, 'checking': False})
	unseen = "[...document.querySelectorAll('#notice-list > li[data-unseen]')].map((li) => li.dataset.noticeCard)"
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_panel(tab, base, 2)
		assert tab.js(unseen) == [], 'a first visit has nothing new'
		assert stored(tab, 'seen') is None

		listed.append(third)
		tab.goto(base)
		wait_for(tab, "document.querySelectorAll('#notice-list > li').length === 3")
		assert set(stored(tab, 'seen')) == {first['key'], second['key']}, 'leaving the page marks its notices seen'
		assert tab.js(unseen) == [third['key']]
		dot = find('#notice-list > li[data-unseen] .notice-new')
		assert tab.js(f'getComputedStyle({dot}).display') == 'block'
		assert tab.js(f'{dot}.getAttribute("aria-label")') == 'New'
		assert tab.js(f'{dot}.nextElementSibling.className') == 'notice-category'
		assert tab.js("getComputedStyle(document.querySelector('#notice-list > li:not([data-unseen]) .notice-new')).display") == 'none'

		wait_for(tab, f'JSON.parse(localStorage.getItem("playground.seen") || "{{}}")[{json.dumps(third["key"])}] !== undefined')
		assert tab.js(unseen) == [third['key']], 'the dot stays on the visit it first appears in'

		tab.goto(base)
		wait_for(tab, "document.querySelectorAll('#notice-list > li').length === 3")
		assert tab.js(unseen) == []


def test_with_reduced_motion_an_unsaved_card_is_dropped_at_once(chrome, tmp_path, monkeypatch):
	listed = [notice(7, 'Scholarship applications'), notice(9, 'Dormitory applications')]
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': listed, 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		tab.send('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
		try:
			open_panel(tab, base, 2)
			tap(tab, bookmark(1))
			wait_for(tab, f'{find(bookmark(1))}.getAttribute("aria-pressed") === "true"')
			tap(tab, '[data-notice-tab="saved"]')
			wait_for(tab, "document.querySelectorAll('#saved-list > li').length === 1")
			tap(tab, bookmark(1, 'saved'))
			wait_for(tab, "document.querySelectorAll('#saved-list > li').length === 0")
			assert not tab.js("document.getAnimations().some((a) => a.transitionProperty === 'height')")
			wait_for(tab, "!document.querySelector('#saved-status').hidden")
		finally:
			tab.send('Emulation.setEmulatedMedia', features=[])


def test_a_saved_notice_loses_only_the_broken_part_of_a_new_field_and_follows_the_live_one(chrome, tmp_path, monkeypatch):
	later = (date.today() + timedelta(days=30)).isoformat()
	what = {'ko': '등록', 'en': 'Register'}
	old = notice(1, 'Saved before there were hours', deadline=later)
	steps = [{'day': 'soon', 'what': what}, {'day': later, 'closes_at': '99:00', 'what': what}, {'day': later, 'what': 'Register'}]
	broken = {**notice(2, 'Broken hour', deadline=later), 'closes_at': 'noon', 'next_steps': steps}
	not_a_list = {**notice(3, 'Broken steps', deadline=later), 'closes_at': '10:00', 'next_steps': 'Register'}
	kept = [{**item, 'saved_at': 3 - i} for i, item in enumerate((old, broken, not_a_list))]
	monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		tab.js(f"localStorage.setItem('playground.saved', {json.dumps(json.dumps(kept))}); true")
		tab.goto(base)
		wait_for(tab, "document.querySelectorAll('#saved-list > li').length === 3")
		first, second, third = tab.js('state.saved')
		assert first == kept[0], 'an entry without the new fields is as it was'
		assert 'closes_at' not in second and second['next_steps'] == [{'day': later, 'closes_at': None, 'what': what}]
		assert third['closes_at'] == '10:00' and 'next_steps' not in third

		live = {**old, 'closes_at': '17:00', 'next_steps': [{'day': later, 'closes_at': '13:00', 'what': what}]}
		monkeypatch.setattr(server, 'view_notices', lambda: {'items': [], 'standby': [live], 'checking': False})
		tab.goto(base)
		wait_for(tab, "JSON.parse(localStorage.getItem('playground.saved'))[0].closes_at === '17:00'")
		assert stored(tab, 'saved')[0]['next_steps'] == live['next_steps']
