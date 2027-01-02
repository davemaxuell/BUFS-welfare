"""Another chat, a new chat and the way back, in a real headless browser. The page opens them itself and is not loaded again."""

import asyncio
import json
import threading

import pytest

from app.features.notices import routes as notices_routes
from tests.support.chat_page import all_ended, answers, click, draft, local_chat, open_home, seed, submit, tap, visible, wait_for
from tests.support.notices import notice

pytestmark = pytest.mark.browser

QUESTIONS = (
	"[...document.querySelectorAll('.turn .student')].filter((one) => one.checkVisibility()).map((one) => one.textContent)"
)
MARKED = "[...document.querySelectorAll('#recent-list a[aria-current]')].map((link) => link.textContent.trim())"
GREETING = "document.querySelector('.hero').checkVisibility() && document.querySelector('.hero-title').textContent"
WAITING = "!!document.querySelector('#wait:not([hidden])')"
OPENING = "document.querySelector('#message-status').innerText.includes('Opening')"
LIBRARY, BUS = ['Library hours?', 'And on Sundays?'], ['When does the bus leave?']


@pytest.fixture
def page(chrome, tmp_path, monkeypatch):
	"""The home screen in English with two chats in the menu. A question with "slowly" in it waits for `release`."""
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [notice(1, 'Scholarship')], 'checking': False})
	release = threading.Event()

	async def driver(question, steps, emit):
		if 'slowly' in question.text:
			await asyncio.to_thread(release.wait, 15)
		if 'portal' in question.text:
			return {'type': 'done', 'success': True, 'offer': 'student_records', 'portal_only': True, 'answer': 'Portal lookup.'}
		return {'type': 'done', 'answer': f'About: {question.text}'}

	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', driver) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		first = seed(tab, LIBRARY[0])
		seed(tab, LIBRARY[1], first['message_id'])
		seed(tab, BUS[0])
		open_home(tab, base)
		tab.js("window.same = true; document.querySelector('#recent-disclosure').open = true")
		wait_for(tab, "document.querySelectorAll('#recent-list a').length === 2")
		try:
			yield tab, base, release
		finally:
			release.set()
			tab.send('Emulation.setTouchEmulationEnabled', enabled=False)
			tab.send('Emulation.clearDeviceMetricsOverride')


def link(title):
	return f"[...document.querySelectorAll('#recent-list a')].find((one) => one.textContent.trim() === {json.dumps(title)})"


def shows(tab, questions):
	wait_for(
		tab,
		f'JSON.stringify({QUESTIONS}) === {json.dumps(json.dumps(questions, separators=(",", ":")))} && !document.querySelector("#ask").hidden',
	)


def hold(tab, what):
	"""From now on no request for which `what` is true in JavaScript comes back before `letGo()`."""
	tab.js(f"""(() => {{
		const real = window.fetch, held = [];
		let holding = true;
		window.letGo = () => {{ holding = false; held.forEach((resolve) => resolve()); }};
		window.fetch = async (url, options) => {{
			const response = await real(url, options);
			if (holding && ({what})) await new Promise((resolve) => {{ held.push(resolve); }});
			return response;
		}};
		return true;
	}})()""")


CHATS = "url.startsWith('/api/messages/')"


def test_another_chat_opens_inside_the_page_and_nothing_comes_along(page):
	tab, *_ = page
	tab.js(f'{link(LIBRARY[0])}.click()')
	shows(tab, LIBRARY)
	assert tab.js(MARKED) == [LIBRARY[0]]
	tab.js("document.querySelector('.notice-ask').click()")
	tab.js("document.querySelector('#ask-text').value = 'half a thought'")
	tab.js("document.querySelector('#ask-text').dispatchEvent(new Event('input', { bubbles: true }))")

	assert tab.js(f'({link(BUS[0])}.click(), {MARKED})') == [BUS[0]], 'the row answers before the chat is there'
	shows(tab, BUS)
	assert draft(tab) == '' and tab.js("document.querySelectorAll('#ask-notices .ask-notice:not([data-leaving])').length") == 0
	assert tab.js('document.activeElement.id') == 'ask-text'
	assert tab.js('window.same'), 'the page is still the same one'
	asked = "performance.getEntriesByType('resource').filter(({ name }) => name.endsWith('/api/notices')).length"
	assert tab.js(asked) == 1, 'what the chats have in common is not fetched again'

	submit(tab, 'And at night?')
	answers(tab, 2)
	assert tab.js(QUESTIONS) == [*BUS, 'And at night?'], 'the next question belongs to the chat on the screen'


def test_back_and_forward_go_through_the_chats(page):
	tab, *_ = page
	for title, questions in ((LIBRARY[0], LIBRARY), (BUS[0], BUS)):
		tab.js(f'{link(title)}.click()')
		shows(tab, questions)
	tab.js('history.back()')
	shows(tab, LIBRARY)
	assert tab.js(MARKED) == [LIBRARY[0]]
	tab.js('history.back()')
	wait_for(tab, f"location.pathname === '/' && !!({GREETING})")
	assert tab.js(QUESTIONS) == [] and tab.js(MARKED) == []
	tab.js('history.go(2)')
	shows(tab, BUS)
	assert tab.js('window.same')


@pytest.mark.parametrize('way', ['#new-chat', 'a.brand'])
def test_a_new_chat_is_there_at_once_with_another_greeting(page, way):
	tab, *_ = page
	greeting = tab.js(GREETING)
	tab.js(f'{link(LIBRARY[0])}.click()')
	shows(tab, LIBRARY)
	now = f"(document.querySelector('{way}').click(), [location.pathname, {GREETING}, {QUESTIONS}.length, scrollY])"
	path, other, questions, scroll = tab.js(now)
	assert (path, questions, scroll) == ('/', 0, 0)
	assert other and other != greeting

	submit(tab, 'Where is the gym?')
	answers(tab, 1)
	assert tab.js(QUESTIONS) == ['Where is the gym?'] and tab.js('window.same')
	assert len(tab.js("fetch('/api/conversations').then((response) => response.json())")) == 3, 'it is a chat of its own'


def test_a_chat_that_comes_too_late_does_not_replace_the_one_chosen_after_it(page):
	tab, *_ = page
	late = tab.js(f"{link(LIBRARY[0])}.getAttribute('href').split('/').at(-1)")
	hold(tab, f"url === '/api/messages/{late}'")
	tab.js(f'{link(LIBRARY[0])}.click()')
	wait_for(tab, OPENING)
	tab.js(f'{link(BUS[0])}.click()')
	shows(tab, BUS)
	address = tab.js('location.pathname')
	tab.js('letGo()')
	tab.js('new Promise((resolve) => setTimeout(resolve, 150))')
	assert tab.js(QUESTIONS) == BUS and tab.js('location.pathname') == address and tab.js(MARKED) == BUS


def test_while_a_chat_is_on_its_way_the_one_before_takes_no_taps_and_no_words(page):
	tab, *_ = page
	tab.js(f'{link(LIBRARY[0])}.click()')
	shows(tab, LIBRARY)
	tap(tab, '#ask-text')
	tab.send('Input.insertText', text='half a thought')
	hold(tab, CHATS)
	under = "(([box]) => document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2)?.id)(document.querySelector('#ask-text').getClientRects())"
	assert tab.js(under) == 'ask-text'
	assert tab.js(f'({link(BUS[0])}.click(), {under})') != 'ask-text'
	tab.send('Input.insertText', text=' goes on')
	tab.js('letGo(); true')
	shows(tab, BUS)
	assert 'half a thought' not in draft(tab)
	tap(tab, '#ask-text')
	tab.send('Input.insertText', text='And at night?')
	assert draft(tab).endswith('And at night?')


def test_the_line_about_opening_waits_for_the_chat_that_was_chosen_last(page):
	"""Most chats are there sooner. Somebody who goes through them quickly would only see the line flash."""
	tab, *_ = page
	tab.js(f'{link(LIBRARY[0])}.click()')
	shows(tab, LIBRARY)
	hold(tab, CHATS)
	waited = tab.js(f"""(async () => {{
		history.back();
		await new Promise((resolve) => setTimeout(resolve, 250));
		{link(LIBRARY[0])}.click();
		await new Promise((resolve) => setTimeout(resolve, 250));
		const at = performance.now();
		{link(BUS[0])}.click();
		while (!{OPENING}) await new Promise((resolve) => setTimeout(resolve, 10));
		return performance.now() - at;
	}})()""")
	assert waited >= 390
	tab.js('letGo(); true')
	shows(tab, BUS)


def test_a_slow_chat_leaves_the_cursor_in_the_search_of_the_menu(page):
	tab, *_ = page
	hold(tab, CHATS)
	tab.js(f'{link(BUS[0])}.click()')
	wait_for(tab, OPENING)
	tap(tab, '#recent-search')
	tab.js('letGo(); true')
	shows(tab, BUS)
	assert tab.js('document.activeElement.id') == 'recent-search'


@pytest.mark.parametrize('which', ['one', 'all'])
def test_a_chat_that_is_deleted_slowly_leaves_the_next_one_alone(page, which):
	"""The server can take seconds while it still works on an answer. By then the student writes somewhere else."""
	tab, *_ = page
	tab.js(f'{link(LIBRARY[0])}.click()')
	shows(tab, LIBRARY)
	hold(tab, "options?.method === 'DELETE'")
	if which == 'one':
		tab.js(f"{link(LIBRARY[0])}.closest('li').querySelector('.recent-more').click()")
		button = '#recent-menu [data-recent-act=delete]'
	else:
		click(tab, '#settings-toggle')
		button = '#delete-all'
	for _ in range(2):
		click(tab, button)
	click(tab, '#new-question')
	wait_for(tab, f'!!({GREETING})')
	greeting = tab.js(GREETING)
	tab.js("document.querySelector('.notice-ask').click()")
	tap(tab, '#ask-text')
	tab.send('Input.insertText', text='Where is the gym?')
	tab.js('letGo(); true')
	wait_for(tab, f"document.querySelectorAll('#recent-list a').length === {1 if which == 'one' else 0}")
	tab.js('new Promise((resolve) => setTimeout(resolve, 150))')
	assert draft(tab) == 'Where is the gym?' and tab.js(GREETING) == greeting
	assert tab.js("document.querySelectorAll('#ask-notices .ask-notice:not([data-leaving])').length") == 1


def test_a_question_asked_while_all_chats_are_being_deleted_stays_in_the_list(page):
	tab, *_ = page
	hold(tab, "options?.method === 'DELETE'")
	click(tab, '#settings-toggle')
	for _ in range(2):
		click(tab, '#delete-all')
	submit(tab, 'Where is the gym?')
	answers(tab, 1)
	wait_for(tab, f'!!{link("Where is the gym?")}')
	tab.js('letGo(); true')
	wait_for(tab, "!document.querySelector('#recent-list [data-leaving]')")
	assert tab.js("[...document.querySelectorAll('#recent-list a')].map((one) => one.textContent.trim())") == [
		'Where is the gym?'
	]
	assert tab.js(QUESTIONS) == ['Where is the gym?']


def test_a_browser_that_the_server_does_not_know_any_more_starts_again_with_the_next_chat(page):
	tab, *_ = page
	tab.send('Network.clearBrowserCookies')
	submit(tab, 'Where is the gym?')
	wait_for(tab, "document.querySelector('#message-status').checkVisibility() && !state.sending")
	click(tab, 'a.brand')
	wait_for(tab, '!window.same && document.readyState === "complete" && document.querySelector("#ask").checkVisibility()')
	assert draft(tab) == 'Where is the gym?', 'the words are still there'
	click(tab, '#ask button[type=submit]')
	answers(tab, 1)


def test_a_chat_that_does_not_come_says_so_in_its_place_and_can_be_opened_again(page):
	tab, *_ = page
	tab.js("""(() => {
		const real = window.fetch;
		window.fetch = async (url, options) => {
			if (window.back || !String(url).startsWith('/api/messages/')) return real(url, options);
			await new Promise((resolve) => { window.lose = resolve; });
			throw new TypeError('no network');
		};
		return true;
	})()""")
	shapes = "[...document.querySelectorAll('#thread .bone')].filter((one) => one.checkVisibility()).length"
	message = "document.querySelector('#message-status')"
	tab.js(f'{link(LIBRARY[0])}.click()')
	wait_for(tab, f'{shapes} > 0')
	tab.js('lose(); true')
	wait_for(tab, f"{shapes} === 0 && {message}.innerText.includes('Connection lost')")
	above, width, height = tab.js(
		f'(({{top, width, height}}) => [top / innerHeight, width, height])({message}.getBoundingClientRect())'
	)
	assert 0.2 < above < 0.6 and width > height, 'it stands where the chat would be'
	click(tab, '#retry')
	wait_for(tab, f'{shapes} > 0')
	tab.js('window.back = true; lose(); true')
	wait_for(tab, f'{shapes} === 0')
	click(tab, '#retry')
	shows(tab, LIBRARY)
	assert tab.js(f'{message}.hidden && {shapes} === 0')


def test_a_chat_that_is_gone_leads_to_a_new_question(page):
	tab, base, _ = page
	tab.goto(f'{base}t/00000000-0000-4000-8000-000000000000', "document.querySelector('#leave-chat')?.checkVisibility()")
	assert 'isn’t available here' in tab.js("document.querySelector('#message-status').innerText")
	click(tab, '#leave-chat')
	wait_for(tab, f"location.pathname === '/' && !!({GREETING}) && document.querySelector('#message-status').hidden")


def test_an_answer_goes_on_while_the_student_reads_another_chat(page):
	tab, _, release = page
	submit(tab, 'Answer this slowly')
	wait_for(tab, f"{WAITING} && location.pathname.startsWith('/t/')")
	wait_for(tab, "document.querySelectorAll('#recent-list a').length === 3")
	tab.js(f'{link(BUS[0])}.click()')
	shows(tab, BUS)
	wait_for(tab, f'!{WAITING}')
	release.set()
	all_ended(tab)
	assert tab.js(QUESTIONS) == BUS and tab.js("document.querySelectorAll('.feed > .answer').length") == 1
	tab.js(f'{link("Answer this slowly")}.click()')
	shows(tab, ['Answer this slowly'])
	answers(tab, 1)
	assert 'About: Answer this slowly' in tab.js("document.querySelector('.answer').innerText")


def test_after_a_private_card_the_next_chat_loads_the_page(page):
	"""What the card has shown is in the memory of the page. Only a load is sure to remove it."""
	tab, *_ = page
	submit(tab, 'My grades in the portal')
	visible(tab, 'Student portal')
	wait_for(tab, "!!document.querySelector('#my-close')")
	click(tab, '#my-close')
	wait_for(tab, "!document.querySelector('#portal-session').checkVisibility()")
	tab.js(f'{link(BUS[0])}.click()')
	wait_for(tab, f'!window.same && !!document.querySelector("#ask-text") && {QUESTIONS}.length === 1')
	assert tab.js(QUESTIONS) == BUS


def test_a_touch_screen_shows_the_chat_without_the_keyboard(page):
	tab, *_ = page
	tab.send('Emulation.setDeviceMetricsOverride', width=390, height=844, deviceScaleFactor=2, mobile=True)
	tab.send('Emulation.setTouchEmulationEnabled', enabled=True)
	wait_for(tab, "matchMedia('(pointer: coarse)').matches && innerWidth === 390")
	tab.js("document.activeElement.blur(); document.querySelector('#recent-disclosure').open = true")
	wait_for(tab, f'{link(LIBRARY[0])}.checkVisibility()')
	tab.js(f'{link(LIBRARY[0])}.click()')
	shows(tab, LIBRARY)
	assert not tab.js("document.querySelector('#recent-disclosure').open"), 'the list makes room for the chat'
	assert tab.js('document.activeElement.textContent') == LIBRARY[1], 'a screen reader goes on at the newest question'
	click(tab, '#new-question')
	wait_for(tab, f'!!({GREETING})')
	assert tab.js('document.activeElement.textContent') == tab.js(GREETING)


def test_a_chat_opens_right_after_the_page_is_there(page):
	"""The first moments of a page are no swipe that has just ended."""
	tab, *_ = page
	tab.js(f'performance.now = () => 50; {link(BUS[0])}.click()')
	shows(tab, BUS)


def test_a_chat_can_still_be_opened_in_a_tab_of_its_own(page):
	tab, *_ = page
	left = tab.js(f"""(() => {{
		const clicks = [{{ ctrlKey: true }}, {{ metaKey: true }}, {{ shiftKey: true }}, {{ button: 1 }}];
		let untouched = 0;
		addEventListener('click', (event) => {{ untouched += !event.defaultPrevented; event.preventDefault(); }});
		for (const how of clicks) {link(BUS[0])}.dispatchEvent(new MouseEvent('click', {{ bubbles: true, cancelable: true, ...how }}));
		return untouched;
	}})()""")
	assert left == 4 and tab.js('location.pathname') == '/'
