"""The roadmap in an answer: a road by semester that a student can read, mark and follow. The plan and the sources are made up."""

import asyncio
import json
from datetime import date
from queue import SimpleQueue

import pytest

from app import main
from app.core.clock import seoul_now
from app.core.spending import DailyLimits
from app.features.notices import routes as notices_routes
from app.research.evidence.roadmap_check import as_text, calendar, next_steps
from app.research.search import public_search
from tests.support.calendar import written_day
from tests.support.chat_page import answers, click, draft, language, open_home, serve_app, submit, tap, wait_for
from tests.support.research import GOAL

pytestmark = pytest.mark.browser

ASKED = '@roadmap Marketer in Japan'
SOURCES = [
	{'url': 'https://www.example.org/jobs', 'title': 'Openings', 'location': '', 'kind': 'page', 'excerpt': 'N2 or above'},
	{
		'url': 'javascript:alert(1)',
		'title': '<b>Course list</b>',
		'location': '',
		'kind': 'page',
		'excerpt': 'Marketing, 3 credits',
	},
]
TITLES = '[...document.querySelectorAll(".road-step .road-title")].map((title) => title.textContent)'
MARKS = '[...document.querySelectorAll(".road-marked")].map((mark) => mark.textContent).join("|")'
LISTED = '[...document.querySelectorAll("#skill-menu:not([hidden]) .skill-name")].map((name) => name.textContent)'
STATUS = 'document.querySelector("#message-status span").textContent'
PLACES = """(() => {
	const box = (node) => { const r = node.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.top), Math.round(r.right)]; };
	const all = (selector) => [...document.querySelectorAll(selector)];
	return {
		stops: all('.road-stop').map(box), steps: all('.road-step').map(box), lanes: all('.road-lane').map((row) => [row.dataset.lane, box(row)[1]]),
		names: all('.road-names > span').filter((name) => name.checkVisibility()).map((name) => [name.dataset.lane, name.textContent, box(name)[1]]),
		kinds: all('.road-kind').map((kind) => kind.getBoundingClientRect().width > 1 ? kind.textContent : ''),
		page: document.documentElement.scrollWidth - innerWidth,
	};
})()"""


ABROAD = date(2099, 4, 10)


def item(lane, title, needs=(1,), sources=(0,), **day):
	return {'lane': lane, 'title': title, 'why': f'Why {title}.', 'needs': list(needs), **day, 'sources': list(sources)}


def made_up():
	"""It begins today, whenever the test runs. Every kind of step is there, and one of them has no source."""
	places = [period._asdict() for period in calendar(seoul_now().date())[:5]]
	items = [
		[item('programmes', 'Career camp', usual='01-20'), item('skills', 'Study for N2', sources=())],
		[item('courses', 'Marketing', needs=(1, 2), sources=(1, 0)), item('programmes', 'Apply abroad', due=ABROAD.isoformat())],
		[item('experience', 'Internship')],
		[item('applying', 'Send applications')],
		[],
	]
	needs = [('JLPT N2', True), ('A portfolio', False)]
	return {
		'goal': 'Marketer in Japan',
		'summary': 'Your Japanese is a strong start.',
		'have': ['Third year', 'JLPT N3'],
		'fit': 'too_short',
		'reason': 'Hiring begins soon.',
		'other_ways': ['Start in Korea.'],
		'assumed': ['You graduate on time.'],
		'needs': [{'name': name, 'detail': f'About {name}.', 'required': must, 'sources': [0]} for name, must in needs],
		'periods': [row | {'items': steps} for row, steps in zip(places, items, strict=True)][:-1]
		+ [places[-1] | {'graduation': True, 'items': []}],
		'more': [{'title': 'Exchange', 'what': 'A semester abroad.', 'needs': [1], 'sources': [0]}],
	}


@pytest.fixture
def page(chrome, tmp_path, monkeypatch):
	"""The home screen of an app that can search the web. Who asks for a roadmap always gets the same one."""
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'standby': [], 'checking': False})
	monkeypatch.setattr(public_search, 'credentials', lambda: 'made-up-key')
	tab, _ = chrome
	asked, waits = [], SimpleQueue()

	async def driver(question, steps, emit):
		asked.append(question.text)
		if 'slowly' in question.text:
			emit(GOAL)
			emit('Roadmap: what BUFS offers for it')
			await asyncio.to_thread(waits.get)
		if not question.wants_roadmap:
			return {'type': 'done', 'status': 'completed', 'answer': 'An ordinary answer.'}
		roadmap = made_up()
		if 'twice' in question.text:
			roadmap['periods'][2]['items'].append(item('skills', 'Study for N2', sources=()))
		return {
			'type': 'done',
			'status': 'completed',
			'completion': 'complete',
			'success': True,
			'answer': as_text(roadmap, SOURCES, question.language),
			'sources': SOURCES,
			'roadmap': roadmap,
			'application': next_steps(roadmap, calendar(seoul_now().date())),
		}

	app = main.build_app(database=tmp_path / 'web.db', driver=driver, scope_check=False)
	app.state.keepers = ()
	with serve_app(app) as base:
		open_home(tab, base)
		yield tab, app, asked, waits
		waits.put(None)
		tab.send('Emulation.setEmulatedMedia', media='')
		tab.send('Emulation.setTouchEmulationEnabled', enabled=False)
		tab.send('Emulation.clearDeviceMetricsOverride')
		tab.goto('about:blank')


def sized(tab, width, height=900):
	tab.send('Emulation.setDeviceMetricsOverride', width=width, height=height, deviceScaleFactor=1, mobile=width < 600)


def step(tab, title):
	"""The selector of a step that is open now."""
	place = tab.js(f'{TITLES}.indexOf({json.dumps(title)})')
	assert place >= 0, title
	tab.js(
		f'document.querySelectorAll(".road-step").forEach((step, i) => {{ step.id = "step-" + i; if (i === {place}) step.open = true; }})'
	)
	wait_for(tab, f'document.querySelector("#step-{place} .road-more").checkVisibility()')
	return f'#step-{place}'


def boxed(tab, text):
	wait_for(tab, f'document.querySelector("#ask-text").value === {json.dumps(text)}')


def rewrite(tab, text):
	"""What the student types takes the place of everything in the chat box."""
	tab.js('document.querySelector("#ask-text").focus(); document.querySelector("#ask-text").select()')
	tab.send('Input.insertText', text=text)


@pytest.mark.parametrize('lang', ['ko', 'en'])
def test_the_road_runs_from_left_to_right_on_a_wide_screen(page, lang):
	tab, *_ = page
	sized(tab, 1440)
	language(tab, lang)
	submit(tab, ASKED)
	answers(tab, 1)
	seen = tab.js(PLACES)
	lefts, tops = [stop[0] for stop in seen['stops']], {stop[1] for stop in seen['stops']}
	assert lefts == sorted(set(lefts)) and len(tops) == 1, 'the periods do not stand side by side'
	# Steps of one kind stand in one row, next to its name. The name is not written on every step again.
	rows = {lane: {top for name, top in seen['lanes'] if name == lane} for lane, _ in seen['lanes']}
	assert all(len(tops) == 1 for tops in rows.values()) and [next(iter(rows[lane])) for lane, *_ in seen['names']] == [
		top for *_, top in seen['names']
	]
	first = {'ko': ['수업', '학교 프로그램'], 'en': ['Courses', 'BUFS programmes']}
	assert [name for _, name, _ in seen['names']][:2] == first[lang] and not any(seen['kinds'])
	# It takes the room beside the chat, and the chat box hides what scrolls behind it there too.
	card, column, dock = (
		tab.js(
			f'(() => {{ const r = document.querySelector("{one}").getBoundingClientRect(); return [r.left, r.right, r.bottom]; }})()'
		)
		for one in ('.feed > .answer', 'main', '.dock')
	)
	assert card[0] < column[0] - 20 and card[1] > column[1] + 20 and card[1] <= 1440 and seen['page'] <= 0
	for x in (card[0] + 2, card[1] - 2):
		assert tab.js(f'!!document.elementFromPoint({x}, {dock[2] - 10})?.closest(".dock")'), x


@pytest.mark.parametrize(('lang', 'width'), [('ko', 390), ('en', 320)])
def test_on_a_phone_the_road_runs_from_top_to_bottom(page, lang, width):
	tab, *_ = page
	sized(tab, width, 740)
	language(tab, lang)
	submit(tab, ASKED)
	answers(tab, 1)
	seen = tab.js(PLACES)
	tops = [stop[1] for stop in seen['stops']]
	assert tops == sorted(set(tops)) and len({stop[0] for stop in seen['stops']}) == 1
	assert all(0 <= left < right <= width for left, _, right in seen['steps']) and seen['page'] <= 0
	# The rows have no names here, so every step says its kind itself.
	assert not seen['names'] and all(seen['kinds']) and len(seen['kinds']) == 6


def test_a_finger_can_hit_every_step_and_every_mark(page):
	tab, *_ = page
	tab.send('Emulation.setTouchEmulationEnabled', enabled=True)
	submit(tab, ASKED)
	answers(tab, 1)
	course = step(tab, 'Marketing')
	for width in (390, 820):
		sized(tab, width)
		heights = f'[...document.querySelectorAll(".road-step > summary, {course} button")].map((one) => one.getBoundingClientRect().height)'
		assert min(tab.js(heights)) >= 44, width


def test_it_begins_now_and_ends_with_the_graduation(page):
	tab, *_ = page
	submit(tab, ASKED)
	answers(tab, 1)
	tags = '[...document.querySelectorAll(".road-stop")].map((stop) => stop.querySelector(".road-tag")?.textContent ?? "")'
	assert tab.js(tags) == ['Now', '', '', '', 'Graduation']
	assert tab.js('[...document.querySelectorAll("[data-now]")].length') == 1
	text = tab.js('document.querySelector(".roadmap").innerText')
	for words in (
		'Time is too short. Hiring begins soon.',
		'Start in Korea.',
		'Third year',
		'You graduate on time.',
		'A semester abroad.',
	):
		assert words in text, words
	day = written_day(ABROAD).replace(' ', '\u00a0')
	assert 'usually due around Jan\u00a020' in text and f'by {day}' in text
	# What the goal demands comes before what only helps.
	assert (
		text.index('What this goal asks for')
		< text.index('JLPT N2\n')
		< text.index('What helps as well')
		< text.index('A portfolio\n')
	)


def test_a_step_says_why_it_is_there_and_where_it_comes_from(page):
	tab, *_ = page
	submit(tab, ASKED)
	answers(tab, 1)
	course = step(tab, 'Marketing')
	assert tab.js(f'document.querySelector("{course} .road-more").innerText').startswith(
		'Why Marketing.\n\nCovers: JLPT N2, A portfolio\n\nSource: <b>Course list</b>, Openings'
	)
	links = f'[...document.querySelectorAll("{course} a")].map((a) => [a.href, a.rel])'
	assert tab.js(links) == [['https://www.example.org/jobs', 'noopener noreferrer']], 'an address that no browser should open'
	assert not tab.js('!!document.querySelector(".roadmap b")')
	advice = step(tab, 'Study for N2')
	assert 'Suggestion' in tab.js(f'document.querySelector("{advice} summary").innerText')
	assert 'without a source' in tab.js(f'document.querySelector("{advice}").innerText') and not tab.js(
		f'!!document.querySelector("{advice} a")'
	)
	assert 'Suggestion' not in tab.js(f'document.querySelector("{course} summary").innerText')


def test_marks_stand_in_the_chat_box_in_front_of_what_the_student_wrote(page):
	tab, _, asked, _ = page
	submit(tab, ASKED)
	answers(tab, 1)
	tab.js('document.querySelector("#ask-text").focus()')
	tab.send('Input.insertText', text='I like Osaka.')
	camp, abroad = step(tab, 'Career camp'), step(tab, 'Apply abroad')
	tab.js(f'document.querySelector("{camp} [data-mark=done]").focus()')
	click(tab, f'{camp} [data-mark=done]')
	boxed(tab, '@roadmap Already done: Career camp. I like Osaka.')
	assert tab.js(f'document.activeElement === document.querySelector("{camp} [data-mark=done]")'), 'the focus jumped'
	click(tab, f'{abroad} [data-mark=no]')
	boxed(tab, '@roadmap Not for me: Apply abroad. Already done: Career camp. I like Osaka.')
	assert tab.js(MARKS) == 'Already done|||Not for me||'
	# A second tap takes the mark back, and another kind takes its place.
	click(tab, f'{abroad} [data-mark=no]')
	click(tab, f'{camp} [data-mark=no]')
	boxed(tab, '@roadmap Not for me: Career camp. I like Osaka.')
	assert tab.js(f'[...document.querySelectorAll("{camp} [data-mark]")].map((one) => one.ariaPressed)') == ['false', 'true']
	click(tab, f'{camp} [data-mark=no]')
	boxed(tab, '@roadmap I like Osaka.')
	assert asked == [ASKED], 'a mark asked something by itself'


def test_what_the_student_changes_in_the_chat_box_counts_and_is_never_written_twice(page):
	tab, *_ = page
	submit(tab, ASKED)
	answers(tab, 1)
	camp, abroad = step(tab, 'Career camp'), step(tab, 'Apply abroad')
	click(tab, f'{camp} [data-mark=done]')
	boxed(tab, '@roadmap Already done: Career camp. ')
	rewrite(tab, '@roadmap Already done: Career camp last year, but not for long. ')
	wait_for(tab, f'{MARKS} === "|||||"')
	click(tab, f'{abroad} [data-mark=no]')
	boxed(tab, '@roadmap Not for me: Apply abroad. Already done: Career camp last year, but not for long. ')
	assert tab.js(MARKS) == '|||Not for me||'
	# Who deletes the sentence has no mark any more. The last mark that is taken back leaves an empty box.
	rewrite(tab, 'Something else')
	wait_for(tab, f'{MARKS} === "|||||"')
	assert tab.js('document.querySelector(".road-told").textContent') == ''
	rewrite(tab, '')
	for text in ('@roadmap Not for me: Apply abroad. ', ''):
		click(tab, f'{abroad} [data-mark=no]')
		boxed(tab, text)


def test_a_mark_says_which_of_two_steps_with_one_title_it_means(page):
	tab, *_ = page
	submit(tab, f'{ASKED} twice')
	answers(tab, 1)
	click(tab, f'{step(tab, "Study for N2")} [data-mark=done]')
	first = calendar(seoul_now().date())[0]
	boxed(tab, f'@roadmap Already done: Study for N2 ({first.part.title()} {first.year}). ')
	assert tab.js(MARKS) == '|Already done|||||'


def test_only_the_newest_roadmap_can_be_marked_and_the_marks_are_sent_by_the_student(page):
	tab, _, asked, _ = page
	submit(tab, ASKED)
	answers(tab, 1)
	click(tab, f'{step(tab, "Career camp")} [data-mark=done]')
	boxed(tab, '@roadmap Already done: Career camp. ')
	language(tab, 'ko')
	# The page is drawn again in the other language. The mark is still there.
	wait_for(tab, f'{MARKS}.startsWith("이미 했어요|")')
	click(tab, f'{step(tab, "Internship")} [data-mark=no]')
	boxed(tab, '@로드맵 안 맞아요: Internship. Already done: Career camp. ')
	tap(tab, '#ask button[type=submit]')
	answers(tab, 2)
	assert asked[1] == '@로드맵 안 맞아요: Internship. Already done: Career camp.'
	assert tab.js(MARKS).strip('|') == '', 'the marks went out with the message'
	tab.js('document.querySelectorAll(".road-step").forEach((one) => { one.open = true; })')
	wait_for(tab, '[...document.querySelectorAll(".road-more")].every((one) => one.checkVisibility())')
	shown = '[...document.querySelectorAll(".roadmap")].map((one) => one.querySelector(".road-marks").checkVisibility())'
	assert tab.js(shown) == [False, True]


def test_a_roadmap_can_still_be_marked_after_other_questions_but_not_while_one_runs(page):
	tab, _, asked, waits = page
	shown = 'document.querySelector(".road-marks").checkVisibility()'
	submit(tab, ASKED)
	answers(tab, 1)
	submit(tab, 'Where can I learn for N2?')
	answers(tab, 2)
	click(tab, f'{step(tab, "Career camp")} [data-mark=done]')
	boxed(tab, '@roadmap Already done: Career camp. ')
	submit(tab, 'And this one, slowly?')
	wait_for(tab, f'!{shown}')
	waits.put(None)
	answers(tab, 3)
	wait_for(tab, shown)
	assert asked[1:] == ['Where can I learn for N2?', 'And this one, slowly?']


def test_a_roadmap_cannot_be_marked_where_no_message_can_change_it(page):
	"""The server has started again without the key for the web search. The roadmap of before is still there to read."""
	tab, app, *_ = page
	submit(tab, ASKED)
	answers(tab, 1)
	app.state.offers = ()
	tab.js('window.old = true')
	tab.goto(tab.js('location.href'), '!window.old && !!document.querySelector(".road-step")')
	camp = step(tab, 'Career camp')
	assert not tab.js(f'document.querySelector("{camp} .road-marks").checkVisibility()')


def test_the_first_steps_can_be_kept_in_my_tasks(page):
	tab, *_ = page
	submit(tab, ASKED)
	answers(tab, 1)
	steps = '[...document.querySelectorAll(".plan-step")].map((row) => [row.querySelector("label").innerText, row.querySelector(".plan-source")?.innerText ?? ""])'
	assert tab.js(steps) == [
		['Career camp', 'Source 1'],
		['Study for N2', ''],
		['Marketing', 'Source 2'],
		[f'Apply abroad\n{written_day(ABROAD)}', 'Source 1'],
	]
	assert tab.js('document.querySelector(".plan-head").innerText').startswith('Roadmap\nFirst steps')
	click(tab, '.plan-track')
	wait_for(tab, '!document.querySelector(".plan-step input").disabled')
	click(tab, '.plan-step:nth-of-type(2) input, .plan-step input')
	wait_for(tab, 'document.querySelector(".plan-progress").textContent === "1 of 4 done"')
	tab.goto(tab.js('location.href'))
	wait_for(tab, 'document.querySelector(".plan-link")?.textContent.includes("Marketer in Japan1 of 4 done")')
	wait_for(tab, 'document.querySelector(".plan-step input")?.checked')
	assert tab.js('document.querySelectorAll(".road-step").length') == 6, 'the roadmap is gone after a reload'


def test_the_keyboard_opens_a_step_and_the_road_follows_the_focus(page):
	tab, *_ = page
	sized(tab, 800)
	submit(tab, ASKED)
	answers(tab, 1)
	tab.js('document.querySelector(".road-step > summary").focus()')
	for _ in range(5):
		for kind in ('keyDown', 'keyUp'):
			tab.send('Input.dispatchKeyEvent', type=kind, key='Tab', code='Tab', windowsVirtualKeyCode=9)
	assert tab.js('document.activeElement.innerText').startswith('Send applications')
	tab.send('Input.dispatchKeyEvent', type='keyDown', key='Enter', code='Enter', windowsVirtualKeyCode=13, text='\r')
	wait_for(tab, 'document.activeElement.parentElement.open')
	inside = """(() => {
		const step = document.activeElement.parentElement.getBoundingClientRect(), board = document.querySelector('.road-board').getBoundingClientRect();
		return step.left >= board.left && step.right <= board.right + 1;
	})()"""
	wait_for(tab, inside)
	assert tab.js('getComputedStyle(document.activeElement).outlineStyle') == 'solid'


def test_on_paper_the_whole_road_is_there(page):
	tab, *_ = page
	submit(tab, ASKED)
	answers(tab, 1)
	tab.send('Emulation.setEmulatedMedia', media='print')
	seen = tab.js(PLACES)
	tops = [stop[1] for stop in seen['stops']]
	assert tops == sorted(set(tops)) and all(seen['kinds']), 'paper cannot be scrolled sideways'


def test_the_wait_says_which_part_is_under_way(page):
	tab, _, _, waits = page
	submit(tab, f'{ASKED} slowly')
	wait_for(tab, 'document.querySelector(".wait-card")?.innerText.includes("Looking for courses and programmes that help")')
	assert 'A roadmap takes a few minutes.' in tab.js('document.querySelector(".wait-card").innerText')
	waits.put(None)
	answers(tab, 1)


def test_the_at_sign_offers_a_roadmap_only_if_the_web_can_be_searched(page, tmp_path, monkeypatch):
	tab, _, asked, _ = page
	tap(tab, '#ask-text')
	tab.send('Input.insertText', text='@')
	wait_for(tab, f'{LISTED}[0] === "@roadmap"')
	tab.send('Input.insertText', text='로드')
	wait_for(tab, f'JSON.stringify({LISTED}) === \'["@roadmap"]\'')
	for kind in ('keyDown', 'keyUp'):
		tab.send('Input.dispatchKeyEvent', type=kind, key='Enter', code='Enter', windowsVirtualKeyCode=13)
	boxed(tab, '@roadmap ')
	assert not asked
	monkeypatch.setattr(public_search, 'credentials', lambda: None)
	app = main.build_app(database=tmp_path / 'other.db', driver=None, scope_check=False)
	app.state.keepers = ()
	with serve_app(app) as base:
		open_home(tab, base)
		tap(tab, '#ask-text')
		tab.send('Input.insertText', text='@')
		wait_for(tab, f'{LISTED}.length > 0')
		assert '@roadmap' not in tab.js(LISTED)


@pytest.mark.parametrize(
	('limits', 'words'),
	[
		(DailyLimits(large_each=0), {'en': 'all the new roadmaps you can today', 'ko': '새 로드맵은 다 만들었어요'}),
		(DailyLimits(large_usd=0), {'en': 'roadmaps for all students together', 'ko': '로드맵 한도를 모두 썼어요'}),
	],
	ids=['student', 'everyone'],
)
def test_a_roadmap_over_the_limit_of_the_day_says_so_and_the_words_stay(page, limits, words):
	tab, app, asked, _ = page
	app.state.spending.limits = limits
	submit(tab, ASKED)
	wait_for(tab, f'{STATUS}.includes({json.dumps(words["en"])})')
	language(tab, 'ko')
	wait_for(tab, f'{STATUS}.includes({json.dumps(words["ko"])})')
	assert draft(tab) == ASKED and not asked
	# Any other question is still possible, so the note goes when the student writes on.
	rewrite(tab, 'When is the fee due?')
	wait_for(tab, f'{STATUS} === ""')
	tap(tab, '#ask button[type=submit]')
	answers(tab, 1)
	assert asked == ['When is the fee due?']
