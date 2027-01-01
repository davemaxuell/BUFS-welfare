"""Skills at the chat box: how a student finds a name, and what a message with one does. The student and the model are made up."""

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
	press_escape,
	serve_app,
	submit,
	tap,
	wait_for,
)
from tests.support.notices import notice
from tests.support.profile import press

pytestmark = pytest.mark.browser

NAMES = {
	'ko': ['/요약', '/자격', '/준비', '/과제', '/도서관', '/마감'],
	'en': ['/summary', '/eligible', '/checklist', '/eclass', '/library', '/deadlines'],
}
LISTED = '[...document.querySelectorAll("#skill-menu:not([hidden]) .skill-name")].map((name) => name.textContent)'
ACTIVE = 'document.getElementById(document.querySelector("#ask-text").getAttribute("aria-activedescendant"))'
FOCUS = 'document.activeElement.id'
SEND = '#ask button[type=submit]'
NOTICE = notice(1, 'Fee waiver')


class Model:
	"""Finds no answer in the student's e-Class, and keeps what it was asked."""

	def __init__(self):
		self.questions = []

	async def structured(self, messages, schema, **options):
		data = json.loads(messages[-1]['content'])
		if schema.__name__ == 'Plan':
			self.questions.append(data['question'])
			return schema(request='Look', places=[{'number': 0, 'room': 'todo'}])
		if schema.__name__ == 'Reading':
			return schema(result='Missing', evidence=[], reply='', places=[], open=[])
		empty = {'Notes': {'notices': []}, 'PlannedDays': {'plans': []}, 'Faults': {'gists': [], 'dates': []}}
		return schema(**empty[schema.__name__])


@pytest.fixture
def page(chrome, tmp_path, monkeypatch):
	"""The home screen with one notice, every question that was sent, and the model of the private cards."""
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [NOTICE], 'checking': False})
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
		tab.goto('about:blank')


def write(tab, text):
	"""Types over what stands in the box."""
	tab.js('document.querySelector("#ask-text").focus(); document.querySelector("#ask-text").select()')
	tab.send('Input.insertText', text=text)


def listed(tab, *names):
	wait_for(tab, f'JSON.stringify({LISTED}) === JSON.stringify({json.dumps(names)})')


@pytest.mark.parametrize('lang', NAMES)
def test_a_slash_opens_the_list_and_more_letters_narrow_it(page, lang):
	tab, asked, _ = page
	language(tab, lang)
	write(tab, '/')
	listed(tab, *NAMES[lang])
	assert tab.js(FOCUS) == 'ask-text' and tab.js(f'{ACTIVE}.innerText').startswith(NAMES[lang][0])
	# On the way to 요약 the box holds 용. A name of the other language is found too.
	for typed, place in (('/요', 0), ('/용', 0), ('/SUMM', 0), ('/ㄷ', 4), ('/library', 4)):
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
		('/과제', [], '.eclass-board .eclass-row'),
		('/과제 이번 주에 뭐 있어?', ['이번 주에 뭐 있어?'], '.eclass-reply .answer-body'),
	],
)
def test_assignments_open_in_the_chat_and_only_words_behind_the_name_are_asked(page, message, questions, shown):
	tab, asked, model = page
	language(tab, 'ko')
	submit(tab, message)
	wait_for(tab, '!!document.querySelector("#portal-session #record-connect")')
	assert tab.js('document.querySelector("#my-title").textContent') == 'e-Class'
	assert not tab.js('document.querySelector("#skill-button").checkVisibility()'), 'a card asks for no skill'
	click(tab, '#record-connect')
	wait_for(tab, f'!!document.querySelector("#portal-session {shown}")')
	assert model.questions == questions and asked == [(message, 'eclass', 0)]
	write(tab, '/')
	listed(tab)


def test_the_library_opens_in_the_chat(page):
	tab, asked, _ = page
	language(tab, 'en')
	submit(tab, '/library')
	wait_for(tab, '!!document.querySelector("#portal-session #record-connect")')
	assert 'library' in tab.js('document.querySelector("#portal-session").innerText').lower()
	assert asked == [('/library', 'library', 0)]


@pytest.mark.parametrize('width', [320, 390])
@pytest.mark.parametrize('lang', NAMES)
def test_on_a_phone_the_list_and_the_three_buttons_have_their_room(page, lang, width):
	tab, _, _ = page
	tab.send('Emulation.setDeviceMetricsOverride', width=width, height=740, deviceScaleFactor=1, mobile=True)
	language(tab, lang)

	def places(*parts):
		# All at once, because the box can still move between two questions to the page.
		wait_for(
			tab, 'document.getAnimations().every((one) => one.playState !== "running" || !one.effect.target?.closest("#dock"))'
		)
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
		text, *buttons = places('#ask-text', '#skill-button', '#thorough-switch', SEND)
		for left, top, right, bottom in buttons:
			assert right - left >= 44 and bottom - top >= 44 and box[0] <= left and right <= box[2]
		skill, switch, send = buttons
		assert skill[2] <= switch[0] and switch[2] <= send[0] and skill[1] == switch[1]
		assert not chat or (text[2] <= skill[0] and text[2] - text[0] >= (box[2] - box[0]) * 0.4)
		assert tab.js('document.documentElement.scrollWidth') <= width
		click(tab, '#thorough-switch')
