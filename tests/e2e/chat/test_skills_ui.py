"""The list behind "/" and "@" at the chat box: how a student finds a skill, a site or a notice, and what the message then does.
The student and the model are made up."""

import json

import pytest

from app import main
from app.features.notices import routes as notices_routes
from app.research import run as research_run
from app.research.skills import card_of
from tests.support.chat_page import (
	answers,
	click,
	draft,
	language,
	open_home,
	press_escape,
	serve_app,
	submit,
	tap,
	wait_for,
)
from tests.support.notices import notice
from tests.support.portal import Local
from tests.support.profile import press

pytestmark = pytest.mark.browser

NAMES = {
	'ko': ['/요약', '/자격', '/준비', '/마감', '@'],
	'en': ['/summary', '/eligible', '/checklist', '/deadlines', '@'],
}
SITES = {
	'ko': ['@학생포털', '@e-Class', '@도서관', '@스터디룸'],
	'en': ['@portal', '@e-Class', '@library', '@study-rooms'],
}
LISTED = '[...document.querySelectorAll("#skill-menu:not([hidden]) .skill-name")].map((name) => name.textContent)'
ACTIVE = 'document.getElementById(document.querySelector("#ask-text").getAttribute("aria-activedescendant"))'
FOCUS = 'document.activeElement.id'
SEND = '#ask button[type=submit]'
NOTICE, JOBS = notice(1, 'Fee waiver'), notice(2, 'Campus jobs', board='Jobs')
TITLES = {lang: [one['title'][lang] for one in (NOTICE, JOBS)] for lang in NAMES}
ATTACHED = '[...document.querySelectorAll("#ask-notices .ask-notice:not([data-leaving]) .ask-notice-title")].map((one) => one.textContent)'
CURSOR = 'document.querySelector("#ask-text").selectionEnd'
PANEL = 'document.querySelector("#skill-menu").parentElement'
SHOWN = 'document.querySelector("#skill-menu").checkVisibility({ visibilityProperty: true })'
SETTLED = 'document.getAnimations().every((one) => one.playState !== "running" || one.effect.getTiming().iterations === Infinity)'


class Model(Local):
	"""Finds no answer in the student's e-Class or portal, and keeps what the cards asked it."""

	def __init__(self):
		super().__init__()
		self.questions = []

	async def structured(self, messages, schema, **options):
		data = json.loads(messages[-1]['content'])
		if schema.__name__ in ('Access', 'Purpose', 'Selection'):
			if schema.__name__ == 'Access':
				self.questions.append(data['request'])
			return await super().structured(messages, schema, **options)
		if schema.__name__ == 'Plan':
			self.questions.append(data['question'])
			return schema(request='Look', places=[{'number': 0, 'room': 'todo'}])
		if schema.__name__ == 'Reading':
			return schema(result='Missing', evidence=[], reply='', places=[], open=[])
		empty = {'Notes': {'notices': []}, 'PlannedDays': {'plans': []}, 'Faults': {'gists': [], 'dates': []}}
		return schema(**empty[schema.__name__])


@pytest.fixture
def page(chrome, tmp_path, monkeypatch):
	"""The home screen with two notices, every question that was sent, and the model of the private cards."""
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [NOTICE, JOBS], 'checking': False})
	tab, _ = chrome
	asked, model = [], Model()

	async def driver(question, steps, emit):
		asked.append((question.text, question.skill and question.skill.names[1], len(question.notices)))
		if card_of(question.text):
			return await research_run.drive(question, steps, emit)
		if 'which' in question.text:
			choices = {'clarification': {'choices': ['Exchange', 'Dormitory']}}
			return {'type': 'done', 'completion': 'clarify', 'success': False, 'answer': 'Which one?', **choices}
		return {'type': 'done', 'success': True, 'answer': 'A made-up answer.'}

	async def background(key):
		return {'key': key, 'url': NOTICE['url'], 'title': 'Fee waiver', 'board': 'Academic'}

	app = main.build_app(database=tmp_path / 'web.db', driver=driver, private_interpreter=model, portal_demo=True)
	app.state.keepers = ()
	app.state.notice_background = background
	with serve_app(app) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		yield tab, asked, model
		tab.send('Emulation.clearDeviceMetricsOverride')
		tab.send('Emulation.setEmulatedMedia', features=[])
		tab.goto('about:blank')


def write(tab, text):
	"""Types over what stands in the box."""
	tab.js('document.querySelector("#ask-text").focus(); document.querySelector("#ask-text").select()')
	tab.send('Input.insertText', text=text)


def put_cursor(tab, place):
	tab.js(f'document.querySelector("#ask-text").setSelectionRange({place}, {place})')


def listed(tab, *names):
	wait_for(tab, f'JSON.stringify({LISTED}) === JSON.stringify({json.dumps(names)})')


def attached(tab, *titles):
	wait_for(tab, f'JSON.stringify({ATTACHED}) === JSON.stringify({json.dumps(titles)})')


def computer(tab):
	tab.send('Emulation.setDeviceMetricsOverride', width=1280, height=800, deviceScaleFactor=1, mobile=False)


def look(tab):
	"""How high the panel of the list is, whether one can see through it, which names are in sight and where, and where the box is."""
	return tab.js(f"""(() => {{
		const panel = {PANEL}, edge = panel.getBoundingClientRect(), names = {{}};
		for (const row of document.querySelectorAll('.skill-option')) {{
			const {{ top, bottom }} = row.getBoundingClientRect();
			if (row.checkVisibility({{ visibilityProperty: true }}) && top >= edge.top && bottom <= edge.bottom) names[row.id] = top;
		}}
		const box = document.querySelector('#ask').getBoundingClientRect().top;
		return {{ height: Math.round(edge.height), solid: getComputedStyle(panel).opacity === '1', names, box }};
	}})()""")


def hold(tab, moment, press=None):
	"""Presses a button and holds the panel at that millisecond of its way. A busy computer changes nothing about it."""
	tab.js(f"""(() => {{
		document.querySelector({json.dumps(press)})?.click();
		for (const one of {PANEL}.getAnimations({{ subtree: true }})) {{ one.pause(); one.currentTime = {moment}; }}
	}})()""")
	return look(tab)


def let_go(tab):
	tab.js(f'for (const one of {PANEL}.getAnimations({{ subtree: true }})) one.finish()')
	return look(tab)


@pytest.mark.parametrize('lang', NAMES)
def test_a_slash_opens_the_list_and_more_letters_narrow_it(page, lang):
	tab, asked, _ = page
	language(tab, lang)
	write(tab, '/')
	listed(tab, *NAMES[lang])
	assert tab.js(FOCUS) == 'ask-text' and tab.js(f'{ACTIVE}.innerText').startswith(NAMES[lang][0])
	# On the way to 요약 the box holds 용. A name of the other language is found too.
	for typed, place in (('/요', 0), ('/용', 0), ('/SUMM', 0), ('/ㅁ', 3), ('/deadlines', 3)):
		write(tab, typed)
		listed(tab, NAMES[lang][place])
	for typed in ('/없는이름', '/요약 장학금', 'and/or'):
		write(tab, '/')
		listed(tab, *NAMES[lang])
		write(tab, typed)
		listed(tab)
		assert draft(tab) == typed
	assert not asked


def test_a_picked_name_is_sent_with_the_words_behind_it_and_holds_for_that_question(page):
	tab, asked, _ = page
	language(tab, 'en')
	write(tab, '/')
	listed(tab, *NAMES['en'])
	press(tab, 'ArrowUp', 38)
	press(tab, 'ArrowDown', 40)
	press(tab, 'ArrowDown', 40)
	press(tab, 'Enter', 13)
	listed(tab)
	assert draft(tab) == '/eligible ' and tab.js(FOCUS) == 'ask-text' and not asked
	tab.send('Input.insertText', text='the exchange')
	press(tab, 'Enter', 13)
	answers(tab, 1)
	assert tab.js('document.querySelector(".turn .student").innerText') == '/eligible the exchange'
	click(tab, '.answer-again')
	answers(tab, 2)
	submit(tab, 'And the fee?')
	answers(tab, 3)
	assert asked == [('/eligible the exchange', 'eligible', 0)] * 2 + [('And the fee?', None, 0)]


def test_a_reply_to_a_question_of_ours_goes_on_with_the_skill(page):
	tab, asked, _ = page
	language(tab, 'en')
	write(tab, '/checklist which one')
	press(tab, 'Enter', 13)
	answers(tab, 1)
	click(tab, '.clarify-choices button')
	assert draft(tab) == 'Exchange'
	click(tab, SEND)
	answers(tab, 2)
	assert asked == [('/checklist which one', 'checklist', 0), ('Exchange', 'checklist', 0)]


def test_a_whole_name_is_sent_as_it_is_and_is_about_the_attached_notice(page):
	tab, asked, _ = page
	language(tab, 'en')
	write(tab, '/sum')
	listed(tab, '/summary')
	# One press on something else does what it always does, and the list is gone.
	tap(tab, '[data-notice-key]')
	wait_for(tab, 'document.querySelectorAll("#ask-notices .ask-notice").length === 1')
	listed(tab)
	write(tab, '/summary')
	listed(tab, '/summary')
	press(tab, 'Enter', 13)
	answers(tab, 1)
	assert asked == [('/summary', 'summary', 1)]


def test_the_button_puts_a_name_in_front_of_what_is_written_and_loses_nothing(page):
	tab, asked, _ = page
	language(tab, 'en')
	write(tab, 'Fee waiver')
	tap(tab, '#skill-button')
	listed(tab, *NAMES['en'])
	assert tab.js('document.querySelector("#skill-button").getAttribute("aria-expanded")') == 'true'
	tap(tab, '#skill-button')
	listed(tab)
	assert draft(tab) == 'Fee waiver'
	for name in ('summary', 'eligible'):
		tap(tab, '#skill-button')
		tap(tab, f'#skill-{name}')
		listed(tab)
		assert draft(tab) == f'/{name} Fee waiver' and tab.js(FOCUS) == 'ask-text'
	# The name that stands there goes only when another one is picked.
	tap(tab, '#skill-button')
	tap(tab, '#skill-button')
	assert draft(tab) == '/eligible Fee waiver'
	write(tab, '/summary')
	press_escape(tab)
	tap(tab, '#skill-button')
	listed(tab, *NAMES['en'])
	tap(tab, '#skill-button')
	assert draft(tab) == '/summary'
	for asks_a_site in ('@e-Class what is due?', '/library is it open?'):
		write(tab, asks_a_site)
		tap(tab, '#skill-button')
		listed(tab, *NAMES['en'])
		tap(tab, '#skill-button')
		assert draft(tab) == asks_a_site
	write(tab, '/path is what?')
	tap(tab, '#skill-button')
	tap(tab, '#skill-summary')
	assert draft(tab) == '/summary /path is what?' and not asked


def test_escape_closes_the_list_until_the_student_writes_on(page):
	tab, _, _ = page
	language(tab, 'en')
	write(tab, '/su')
	listed(tab, '/summary')
	press_escape(tab)
	listed(tab)
	assert draft(tab) == '/su'
	tab.send('Input.insertText', text='m')
	listed(tab, '/summary')
	write(tab, '/')
	listed(tab, *NAMES['en'])
	press_escape(tab)
	listed(tab)
	assert draft(tab) == '', 'the slash was there only to open the list'


def test_a_name_that_comes_back_because_it_could_not_be_sent_does_not_open_the_list(page):
	tab, asked, _ = page
	language(tab, 'en')
	tab.js(
		"(() => { const real = fetch; window.fetch = (url, options) => options?.method === 'POST' ? Promise.reject(new TypeError()) : real(url, options); })()"
	)
	write(tab, '/summary')
	listed(tab, '/summary')
	press(tab, 'Enter', 13)
	wait_for(tab, 'document.querySelector("#message-status").innerText.includes("wasn’t confirmed")')
	assert draft(tab) == '/summary' and tab.js(LISTED) == [] and not asked


def test_picking_while_a_korean_syllable_is_put_together_ends_the_syllable_first(page):
	tab, asked, _ = page
	language(tab, 'ko')
	# A keyboard that is not told keeps the syllable and puts it behind the name with the next letter.
	tab.js("""(() => {
		window.ended = [];
		const box = document.querySelector('#ask-text');
		box.addEventListener('compositionend', () => ended.push(box.value));
	})()""")
	write(tab, '/')
	tab.send('Input.imeSetComposition', text='요', selectionStart=1, selectionEnd=1)
	listed(tab, '/요약')
	press(tab, 'Enter', 229)  # it only ends the syllable
	listed(tab, '/요약')
	tap(tab, '#skill-summary')
	assert draft(tab) == '/요약 ' and tab.js('ended') == ['/요'] and not asked


@pytest.mark.parametrize('typed', [True, False])
def test_the_deadlines_open_my_tasks_and_ask_nothing(page, typed):
	tab, asked, _ = page
	language(tab, 'ko')
	write(tab, '/마감' if typed else '장학금')
	if typed:
		press(tab, 'Enter', 13)
	else:
		tap(tab, '#skill-button')
		tap(tab, '#skill-deadlines')
	wait_for(tab, 'document.querySelector("#task-dashboard").open')
	assert draft(tab) == ('' if typed else '장학금') and not asked
	press_escape(tab)
	wait_for(tab, f'!document.querySelector("#task-dashboard").open && {FOCUS} === "ask-text"')


@pytest.mark.parametrize(
	('message', 'questions', 'shown'),
	[
		('@e-Class', [], '.eclass-board .eclass-row'),
		('@e-Class 이번 주에 뭐 있어?', ['이번 주에 뭐 있어?'], '.eclass-reply .answer-body'),
		# A saved chat can still ask with the name from before "@".
		('/과제 이번 주에 뭐 있어?', ['이번 주에 뭐 있어?'], '.eclass-reply .answer-body'),
	],
)
def test_assignments_open_in_the_chat_and_only_words_behind_the_name_are_asked(page, message, questions, shown):
	tab, asked, model = page
	language(tab, 'ko')
	submit(tab, message)
	wait_for(tab, '!!document.querySelector("#portal-session #record-connect")')
	assert tab.js('document.querySelector("#my-title").textContent') == 'e-Class'
	shown_buttons = '[...document.querySelectorAll(".skill-button")].filter((one) => one.checkVisibility()).length'
	assert tab.js(shown_buttons) == 0, 'a card has no use for a skill or a site'
	click(tab, '#record-connect')
	wait_for(tab, f'!!document.querySelector("#portal-session {shown}")')
	assert model.questions == questions and asked == [(message, None, 0)]
	for sign in '/@':
		write(tab, sign)
		listed(tab)


@pytest.mark.parametrize(('message', 'first'), [('@library', 'loans'), ('@study-rooms', 'rooms'), ('/library', 'loans')])
def test_the_library_opens_in_the_chat_with_the_part_that_was_named(page, message, first):
	tab, asked, _ = page
	language(tab, 'en')
	submit(tab, message)
	wait_for(tab, '!!document.querySelector("#portal-session #record-connect")')
	assert 'library' in tab.js('document.querySelector("#portal-session").innerText').lower()
	assert asked == [(message, None, 0)]
	click(tab, '#record-connect')
	wait_for(tab, f'document.querySelector("#portal-session [data-tab={first}]")?.getAttribute("aria-pressed") === "true"')


def test_the_student_portal_opens_in_the_chat_and_is_asked_the_words_behind_its_name(page):
	tab, asked, model = page
	language(tab, 'en')
	submit(tab, '@portal How many credits are left?')
	wait_for(tab, '!!document.querySelector("#portal-session #record-connect")')
	assert model.questions == ['How many credits are left?'] and asked == [('@portal How many credits are left?', None, 0)]


def test_without_a_question_the_student_portal_asks_for_one_and_keeps_it_from_the_chat(page):
	tab, asked, model = page
	language(tab, 'ko')
	submit(tab, '@학생포털')
	wait_for(tab, '!!document.querySelector("#portal-session [data-stage=question]")')
	assert not model.questions
	write(tab, '남은 학점은?')
	wait_for(tab, f'!document.querySelector("{SEND}").disabled')
	press(tab, 'Enter', 13)
	wait_for(tab, '!!document.querySelector("#portal-session #record-connect")')
	assert model.questions == ['남은 학점은?'] and asked == [('@학생포털', None, 0)]


def test_a_site_that_cannot_be_asked_leaves_the_question_to_the_chat(page):
	tab, asked, _ = page
	language(tab, 'en')
	submit(tab, '@library is it open today?')
	answers(tab, 1)
	assert asked == [('@library is it open today?', None, 0)]
	assert not tab.js('document.querySelector("#portal-session").checkVisibility()')


@pytest.mark.parametrize('lang', NAMES)
def test_an_at_sign_offers_the_sites_and_the_notices(page, lang):
	tab, asked, _ = page
	language(tab, lang)
	write(tab, '@')
	listed(tab, *SITES[lang], *TITLES[lang])
	menu = 'document.getElementById(document.querySelector("#skill-menu").getAttribute("aria-labelledby"))'
	assert tab.js(f'{menu}.getAttribute("aria-label")') == {'ko': '사이트나 공지 고르기', 'en': 'Choose a site or a notice'}[lang]
	# On the way to 학생포털 the box holds 핛. A notice is found by its title in either language and by its board.
	for typed, found in (
		('@학', SITES[lang][:1]),
		('@핛', SITES[lang][:1]),
		('@eclass', SITES[lang][1:2]),
		('@LIBR', SITES[lang][2:3]),
		('@waiver(ko)', TITLES[lang][:1]),
		('@campus', TITLES[lang][1:]),
		('Is it @academic', TITLES[lang][:1]),
	):
		write(tab, typed)
		listed(tab, *found)
	for typed in ('@없는이름', '@fee waiver', 'kim@fee', 'a@b.kr'):
		write(tab, '@')
		listed(tab, *SITES[lang], *TITLES[lang])
		write(tab, typed)
		listed(tab)
		assert draft(tab) == typed
	assert not asked


def test_a_picked_notice_is_attached_and_its_letters_leave_the_message(page):
	tab, asked, _ = page
	language(tab, 'en')
	write(tab, 'Is for me?')
	put_cursor(tab, 3)
	tab.send('Input.insertText', text='@fee')
	listed(tab, 'Fee waiver')
	press(tab, 'Enter', 13)
	attached(tab, 'Fee waiver')
	assert (draft(tab), tab.js(CURSOR), tab.js(FOCUS)) == ('Is for me?', 3, 'ask-text') and tab.js(LISTED) == []
	# It is the same as a press on the notice in the panel, and the list does not offer it again.
	wait_for(tab, f'document.querySelector(\'[data-notice-key="{NOTICE["key"]}"]\').getAttribute("aria-pressed") === "true"')
	write(tab, 'Is it for me? @')
	listed(tab, *SITES['en'], 'Campus jobs')
	press_escape(tab)
	press(tab, 'Enter', 13)
	answers(tab, 1)
	assert asked == [('Is it for me?', None, 1)]


def test_the_list_follows_the_cursor(page):
	tab, _, _ = page
	language(tab, 'en')
	write(tab, 'Is @fee for me?')
	listed(tab)
	put_cursor(tab, 7)
	listed(tab, 'Fee waiver')
	press(tab, 'ArrowRight', 39)
	listed(tab)
	press(tab, 'ArrowLeft', 37)
	listed(tab, 'Fee waiver')
	tap(tab, '.skill-notice')
	attached(tab, 'Fee waiver')
	assert draft(tab) == 'Is for me?' and tab.js(CURSOR) == 3


def test_a_skill_is_about_the_notice_that_was_picked_behind_it(page):
	tab, asked, _ = page
	language(tab, 'en')
	write(tab, '/sum')
	listed(tab, '/summary')
	press(tab, 'Enter', 13)
	tab.send('Input.insertText', text='@jobs')
	listed(tab, 'Campus jobs')
	press(tab, 'Enter', 13)
	attached(tab, 'Campus jobs')
	assert draft(tab) == '/summary '
	press(tab, 'Enter', 13)
	answers(tab, 1)
	assert asked == [('/summary', 'summary', 1)]


def test_a_picked_site_goes_in_front_and_takes_the_place_of_another_name(page):
	tab, asked, _ = page
	language(tab, 'en')
	write(tab, '/summary what is due? @e-c')
	listed(tab, '@e-Class')
	press(tab, 'Enter', 13)
	assert draft(tab) == '@e-Class what is due? ' and tab.js(CURSOR) == len(draft(tab))
	tab.send('Input.insertText', text='@port')
	listed(tab, '@portal')
	tap(tab, '#skill-portal')
	assert draft(tab) == '@portal what is due? ' and not asked


def test_a_whole_name_of_a_site_opens_it_at_once(page):
	tab, asked, _ = page
	language(tab, 'en')
	write(tab, '@e-class')
	listed(tab, '@e-Class')
	press(tab, 'Enter', 13)
	wait_for(tab, '!!document.querySelector("#portal-session #record-connect")')
	assert asked == [('@e-class', None, 0)]


def test_the_at_button_goes_behind_what_is_written_and_each_button_takes_its_own_sign_away(page):
	tab, asked, _ = page
	language(tab, 'en')
	everything = [*SITES['en'], *TITLES['en']]
	expanded = '[...document.querySelectorAll(".skill-button")].map((one) => one.getAttribute("aria-expanded"))'
	write(tab, 'Is it for me?')
	tap(tab, '#mention-button')
	listed(tab, *everything)
	assert (draft(tab), tab.js(FOCUS), tab.js(expanded)) == ('Is it for me? @', 'ask-text', ['false', 'true'])
	tap(tab, '#skill-button')
	listed(tab, *NAMES['en'])
	assert draft(tab) == '/ Is it for me?' and tab.js(expanded) == ['true', 'false']
	tap(tab, '#mention-button')
	listed(tab, *everything)
	tap(tab, '#mention-button')
	listed(tab)
	assert draft(tab) == 'Is it for me? ' and tab.js(expanded) == ['false', 'false']
	# The last row behind "/" leads to the same list.
	tap(tab, '#skill-button')
	press(tab, 'ArrowUp', 38)
	press(tab, 'Enter', 13)
	listed(tab, *everything)
	assert draft(tab) == 'Is it for me? @' and not asked
	# A sign without a name is no part of the question.
	click(tab, SEND)
	answers(tab, 1)
	assert asked == [('Is it for me?', None, 0)]


def test_a_button_shows_everything_again_after_a_name_that_found_nothing(page):
	tab, _, _ = page
	language(tab, 'ko')
	write(tab, '/없는이름')
	tap(tab, '#skill-button')
	listed(tab, *NAMES['ko'])
	tap(tab, '#skill-summary')
	assert draft(tab) == '/요약 '
	write(tab, '이거 @없는이름')
	tap(tab, '#mention-button')
	listed(tab, *SITES['ko'], *TITLES['ko'])
	assert draft(tab) == '이거 @'
	# The other button leaves it alone.
	write(tab, '이거 @없는이름')
	tap(tab, '#skill-button')
	listed(tab, *NAMES['ko'])
	tap(tab, '#skill-eligible')
	assert draft(tab) == '/자격 이거 @없는이름'


def test_saved_notices_are_offered_too_and_a_question_carries_five(page):
	tab, asked, _ = page
	saved = [notice(number, f'Kept {number}') for number in range(11, 15)]
	open_home(tab, tab.js('location.origin') + '/', [NOTICE, *saved])
	# The newest saved one comes first. One that the panel shows as well is there once.
	kept = [one['title']['en'] for one in reversed(saved)]
	write(tab, '@')
	listed(tab, *SITES['en'], *kept, 'Fee waiver', 'Campus jobs')
	for title in (*kept, 'Fee waiver', 'Campus jobs'):
		write(tab, '@' + title.replace(' ', ''))
		listed(tab, title)
		press(tab, 'Enter', 13)
		listed(tab)
		assert draft(tab) == ''
	attached(tab, *kept, 'Fee waiver')
	assert 'up to 5 notices' in tab.js('document.querySelector("#message-status").innerText') and not asked


def test_a_long_list_begins_at_its_top_whenever_it_changes(page):
	tab, _, _ = page
	open_home(tab, tab.js('location.origin') + '/', [notice(number, f'Kept {number}') for number in range(11, 41)])
	top = """(() => {
		const menu = document.querySelector('#skill-menu');
		const inside = (row) => row.getBoundingClientRect().top >= menu.getBoundingClientRect().top && row.getBoundingClientRect().bottom <= menu.getBoundingClientRect().bottom;
		return [menu.children.length, inside(menu.firstElementChild), inside(menu.lastElementChild)];
	})()"""
	write(tab, '@')
	wait_for(tab, f'JSON.stringify({top}) === "[36,true,false]"')
	press(tab, 'ArrowUp', 38)
	wait_for(tab, f'JSON.stringify({top}) === "[36,false,true]"')
	tab.send('Input.insertText', text='kept')
	wait_for(tab, f'JSON.stringify({top}) === "[30,true,false]" && {ACTIVE}.innerText.startsWith("Kept 40")')


def test_picking_a_site_while_a_korean_syllable_is_put_together_ends_the_syllable_first(page):
	tab, asked, _ = page
	language(tab, 'ko')
	tab.js("document.querySelector('#ask-text').addEventListener('compositionend', (e) => { window.ended = e.target.value; })")
	write(tab, '남은 학점 @')
	tab.send('Input.imeSetComposition', text='학', selectionStart=1, selectionEnd=1)
	listed(tab, '@학생포털')
	tap(tab, '#skill-portal')
	assert draft(tab) == '@학생포털 남은 학점 ' and tab.js('ended') == '남은 학점 @학' and not asked


@pytest.mark.parametrize('width', [320, 360, 390])
@pytest.mark.parametrize('lang', NAMES)
def test_on_a_phone_the_list_and_the_buttons_have_their_room(page, lang, width):
	tab, _, _ = page
	tab.send('Emulation.setDeviceMetricsOverride', width=width, height=740, deviceScaleFactor=1, mobile=True)
	language(tab, lang)
	# The page closes the sections of a computer's menu once it is narrow. Until then one of them covers the chat.
	wait_for(tab, '!document.querySelector(".notice-panel > details[open]")')

	def places(*parts):
		# All at once, because the box can still move between two questions to the page.
		wait_for(
			tab, 'document.getAnimations().every((one) => one.playState !== "running" || !one.effect.target?.closest("#dock"))'
		)
		# The page also scrolls a list into sight, and that is none of its animations.
		tab.js("""(async () => {
			for (let still = 0, was = scrollY; still < 6; was = scrollY) {
				await new Promise(requestAnimationFrame);
				still = was === scrollY ? still + 1 : 0;
			}
		})()""")
		return tab.js(f"""{list(parts)}.map((one) => {{
			const r = document.querySelector(one).getBoundingClientRect();
			return [r.left, r.top, r.right, r.bottom];
		}})""")

	for chat in (False, True):
		if chat:
			submit(tab, 'When is the fee due?')
			answers(tab, 1)
		click(tab, '#thorough-switch')
		wait_for(tab, 'document.querySelector("#thorough-hint").checkVisibility()')
		click(tab, '#skill-button')
		listed(tab, *NAMES[lang])
		# The list stands in the place of the note, also while the note is still due.
		wait_for(
			tab,
			"""(() => {
				const note = document.querySelector('#thorough-hint'), { hidden } = note;
				note.hidden = false;
				const shown = note.checkVisibility();
				note.hidden = hidden;
				return !shown;
			})()""",
		)
		box, menu, first, last = places('#ask', '#skill-menu', '.skill-option', '.skill-option:last-child')
		assert menu[0] >= 0 and menu[2] <= width and menu[1] >= 0 and menu[3] < 741
		assert menu[3] <= box[1] or menu[1] >= box[3], 'the list covers the box'
		assert first[3] - first[1] >= 44 and last[3] <= menu[3], 'a name is out of sight'
		tap(tab, '#skill-eligible')
		# A chat and the narrowest phones have no room for the button of "@". There the last row behind "/" leads to its list.
		fits = not chat and width >= 360
		assert tab.js('document.querySelector("#mention-button").checkVisibility()') == fits
		shown = ['#skill-button', *(['#mention-button'] if fits else []), '#thorough-switch', SEND]
		text, *buttons = places('#ask-text', *shown)
		for left, top, right, bottom in buttons:
			assert right - left >= 44 and bottom - top >= 44 and box[0] + 12 <= left + chat * 12 and right <= box[2]
		for before, behind in zip(buttons, buttons[1:], strict=False):
			assert before[2] <= behind[0]
		skill, switch = buttons[0], buttons[-2]
		assert skill[1] == switch[1]
		assert not chat or (text[2] <= skill[0] and text[2] - text[0] >= (box[2] - box[0]) * 0.4)
		assert tab.js('document.documentElement.scrollWidth') <= width
		if fits:
			click(tab, '#mention-button')
		else:
			click(tab, '#skill-button')
			tap(tab, '.skill-option:last-child')
		listed(tab, *SITES[lang], *TITLES[lang])
		box, menu, last = places('#ask', '#skill-menu', '.skill-option:last-child')
		assert 0 <= menu[0] and menu[2] <= width and 0 <= menu[1] and menu[3] < 741
		assert (menu[3] <= box[1] or menu[1] >= box[3]) and last[2] <= menu[2]
		press_escape(tab)
		listed(tab)
		click(tab, '#thorough-switch')


@pytest.mark.parametrize('chat', [False, True])
@pytest.mark.parametrize('button', ['#skill-button', '#mention-button'])
def test_the_list_folds_out_of_the_box_and_back_while_every_name_keeps_its_place(page, button, chat):
	tab, _, _ = page
	computer(tab)
	if chat:
		submit(tab, 'When is the fee due?')
		answers(tab, 1)
	wait_for(tab, SETTLED)  # a box that is still on its way into the chat would take the panel along
	opening = [hold(tab, 0, button), hold(tab, 60), hold(tab, 120)]
	full = let_go(tab)
	shutting = [hold(tab, 0, button), hold(tab, 45), hold(tab, 90)]
	shut = let_go(tab)
	heights = [one['height'] for one in (*opening, full)]
	assert heights[0] == 0 and heights == sorted(set(heights)), heights
	heights = [one['height'] for one in (*shutting, shut)]
	assert heights[0] == full['height'] and heights[-1] == 0 and heights == sorted(set(heights), reverse=True), heights
	# Halfway some of the names are in sight, and nothing behind the panel shines through them.
	for halfway in (opening[1], shutting[1]):
		assert 0 < len(halfway['names']) < len(full['names']) and halfway['solid']
	assert not shut['names'] and not tab.js(SHOWN)
	for one in (*opening, *shutting, shut):
		assert one['box'] == full['box']
		assert all(abs(top - full['names'][name]) < 1 for name, top in one['names'].items()), 'a name moved'


def test_one_list_glides_into_the_other(page):
	tab, _, _ = page
	computer(tab)
	language(tab, 'en')
	hold(tab, 0, '#skill-button')
	skills = let_go(tab)
	way = [hold(tab, moment, '#mention-button' if not moment else None)['height'] for moment in (0, 50, 100)]
	everything = let_go(tab)
	assert len(everything['names']) == len(SITES['en']) + len(TITLES['en']) == len(skills['names']) + 1
	assert way[0] == skills['height'] and [*way, everything['height']] == sorted({*way, everything['height']}), way


def test_the_list_turns_around_wherever_it_is(page):
	tab, _, _ = page
	computer(tab)
	hold(tab, 0, '#skill-button')
	halfway = hold(tab, 80)['height']
	back = [hold(tab, 0, '#skill-button')['height'], hold(tab, 60)['height'], let_go(tab)['height']]
	assert abs(back[0] - halfway) <= 1 and halfway > back[1] > back[2] == 0, back
	# Two presses so close together that nothing has opened yet show nothing at all.
	tab.js('for (const press of [1, 2]) document.querySelector("#skill-button").click()')
	assert hold(tab, 50)['names'] == {} and look(tab)['height'] == 0


def test_a_list_that_still_folds_shut_at_home_does_not_come_along_into_the_chat(page):
	tab, asked, _ = page
	language(tab, 'en')
	write(tab, '/summary')
	listed(tab, '/summary')
	let_go(tab)
	stop = f'{PANEL}.getAnimations({{ subtree: true }}).forEach((one) => one.pause())'
	tab.js(f'document.querySelector("#ask").addEventListener("submit", () => {{ {stop}; window.left = {PANEL}.offsetHeight; }})')
	press(tab, 'Enter', 13)
	answers(tab, 1)
	assert tab.js('window.left') > 0 and asked == [('/summary', 'summary', 0)]
	assert look(tab)['height'] == 0 and not tab.js(SHOWN)


def test_the_note_of_the_switch_does_not_come_back_behind_a_list_that_folds_shut(page):
	tab, _, _ = page
	due = '!document.querySelector("#thorough-hint").hidden'
	click(tab, '#thorough-switch')
	assert tab.js(due)
	hold(tab, 0, '#skill-button')
	assert not tab.js(due)
	let_go(tab)
	hold(tab, 0, '#skill-button')
	assert not tab.js(due)


def test_a_long_list_leaves_everything_else_where_it_is_on_a_computer(page):
	tab, _, _ = page
	computer(tab)
	open_home(tab, tab.js('location.origin') + '/', [notice(number, f'Kept {number}') for number in range(11, 41)])
	wait_for(tab, SETTLED)  # Measure the list alone, after the chat box has slid into place.
	places = """(() => {
		const button = document.querySelector('#mention-button').getBoundingClientRect();
		return [button.left, button.top, scrollX, scrollY, document.documentElement.scrollHeight];
	})()"""
	before = tab.js(places)
	tap(tab, '#mention-button')
	wait_for(tab, f'{LISTED}.length === 36')
	let_go(tab)
	wait_for(tab, SETTLED)  # the button itself springs back from the press
	assert tab.js(places) == before
	assert tab.js('document.querySelector("#skill-menu").getBoundingClientRect().bottom < innerHeight')
	# The button is still under the pointer, so a second press shuts the list and picks nothing.
	tap(tab, '#mention-button')
	listed(tab)
	assert draft(tab) == ''


def test_without_motion_the_list_is_simply_there_and_gone(page):
	tab, _, _ = page
	language(tab, 'en')
	tab.send('Emulation.setEmulatedMedia', features=[{'name': 'prefers-reduced-motion', 'value': 'reduce'}])
	moving = f'{PANEL}.getAnimations({{ subtree: true }}).length'
	click(tab, '#skill-button')
	assert tab.js(moving) == 0 and len(look(tab)['names']) == len(NAMES['en'])
	click(tab, '#mention-button')
	assert tab.js(moving) == 0 and len(look(tab)['names']) == len(SITES['en']) + len(TITLES['en'])
	click(tab, '#mention-button')
	assert tab.js(moving) == 0 and look(tab) | {'box': 0} == {'height': 0, 'solid': False, 'names': {}, 'box': 0}
