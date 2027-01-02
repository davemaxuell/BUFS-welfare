"""The switch for a thorough search at the chat box. The page is real, the answers are made up and nothing is paid."""

import pytest

from app import main
from app.features.notices import routes as notices_routes
from tests.support.chat_page import answers, click, language, serve_app, submit, wait_for
from tests.support.portal import Local

pytestmark = pytest.mark.browser

WORDS = {
	'ko': ('꼼꼼하게 찾기', '더 오래 걸리고, 질문 한도도 더 많이 써요.'),
	'en': ('Thorough search', 'Slower, uses more of your daily limit.'),
}
AGAIN = '.answer-again'
CREDITS = 'How many credits do I have?'
SWITCH = 'document.querySelector("#thorough-switch")'
HINT = 'document.querySelector("#thorough-hint")'
ON = f'{SWITCH}.getAttribute("aria-checked") === "true"'


@pytest.fixture
def page(chrome, tmp_path, monkeypatch):
	"""The home screen, and what the search was asked. A question about credits opens the card of the student portal."""
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	tab, _ = chrome
	asked = []

	async def driver(question, steps, emit):
		asked.append((question.text, question.thorough, question.retry))
		card = {'offer': 'student_records', 'portal_only': True} if question.text == CREDITS else {}
		return {'type': 'done', 'success': True, 'answer': 'A made-up answer.', **card}

	app = main.build_app(database=tmp_path / 'web.db', driver=driver, private_interpreter=Local(), portal_demo=True)
	app.state.keepers = ()
	with serve_app(app) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		yield tab, asked
		tab.send('Emulation.clearDeviceMetricsOverride')
		tab.goto('about:blank')


@pytest.mark.parametrize('lang', WORDS)
def test_the_choice_goes_with_every_question_until_the_student_changes_it(page, lang):
	tab, asked = page
	name, hint = WORDS[lang]
	language(tab, lang)
	assert tab.js(f'{SWITCH}.innerText.trim()') == name
	assert not tab.js(ON) and not tab.js(f'{HINT}.checkVisibility()')
	submit(tab, 'When is the fee due?')
	answers(tab, 1)

	# The height of the layout. A box that still slides into place measures a ten-thousandth of a pixel less.
	height = 'getComputedStyle(document.querySelector("#ask")).height'
	height_before = tab.js(height)
	click(tab, '#thorough-switch')
	wait_for(tab, f'{ON} && {HINT}.checkVisibility()')
	assert tab.js(f'{HINT}.innerText.trim()') == hint
	assert tab.js(height) == height_before
	wait_for(tab, f'!{HINT}.checkVisibility()')
	assert tab.js(ON)
	submit(tab, 'And for transfers?')
	answers(tab, 2)

	tab.js('window.old = true')
	tab.goto(tab.js('location.href'), '!window.old && !!document.querySelector(".feed > .answer")')
	assert tab.js(ON) and not tab.js(f'{HINT}.checkVisibility()')
	click(tab, AGAIN)
	answers(tab, 3)

	click(tab, '#thorough-switch')
	wait_for(tab, f'!({ON})')
	assert not tab.js(f'{HINT}.checkVisibility()')
	submit(tab, 'And the rooms?')
	answers(tab, 4)
	assert asked == [
		('When is the fee due?', False, False),
		('And for transfers?', True, False),
		('And for transfers?', True, True),
		('And the rooms?', False, False),
	]


def test_switching_off_hides_the_popup_immediately_and_never_opens_it(page):
	tab, _ = page
	language(tab, 'en')
	click(tab, '#thorough-switch')
	wait_for(tab, f'{ON} && {HINT}.checkVisibility()')
	click(tab, '#thorough-switch')
	wait_for(tab, f'!({ON}) && !{HINT}.checkVisibility()')


def test_changing_the_choice_makes_no_second_question_of_one_whose_receipt_was_lost(page):
	tab, asked = page
	language(tab, 'en')
	tab.js("""(() => {
		const real = window.fetch;
		window.fetch = async (url, options) => {
			const response = await real(url, options);
			if (options?.method !== 'POST') return response;
			window.fetch = real;
			throw new TypeError('the receipt never arrived');
		};
	})()""")
	submit(tab, 'When is the fee due?')
	wait_for(tab, 'document.querySelector("#message-status").innerText.includes("wasn’t confirmed")')
	click(tab, '#thorough-switch')
	click(tab, '#ask button[type=submit]')
	answers(tab, 1)
	assert asked == [('When is the fee due?', False, False)]


def test_a_card_that_reads_private_records_has_no_such_switch(page):
	tab, _ = page
	language(tab, 'en')
	click(tab, '#thorough-switch')
	submit(tab, CREDITS)
	wait_for(tab, 'document.querySelector("#ask").hasAttribute("data-private")')
	assert not tab.js(f'{SWITCH}.checkVisibility()') and not tab.js(f'{HINT}.checkVisibility()')


@pytest.mark.parametrize('lang', WORDS)
def test_on_a_narrow_phone_the_text_keeps_its_room_and_both_buttons_can_be_tapped(page, lang):
	tab, _ = page
	tab.send('Emulation.setDeviceMetricsOverride', width=360, height=740, deviceScaleFactor=1, mobile=True)
	tab.send('Emulation.setTouchEmulationEnabled', enabled=True)
	language(tab, lang)
	click(tab, '#thorough-switch')
	wait_for(tab, f'{ON} && {HINT}.checkVisibility()')
	home_box, home_hint = tab.js("""['#ask', '#thorough-hint'].map((one) => {
		const r = document.querySelector(one).getBoundingClientRect();
		return [r.left, r.top, r.right, r.bottom];
	})""")
	assert home_box[3] <= home_hint[1] and home_hint[3] <= 740 and home_box[0] <= home_hint[0] and home_hint[2] <= home_box[2]
	click(tab, '#thorough-switch')
	wait_for(tab, f'!({ON}) && !{HINT}.checkVisibility()')
	submit(tab, 'When is the fee due?')
	answers(tab, 1)
	click(tab, '#thorough-switch')
	wait_for(tab, f'{ON} && {HINT}.checkVisibility()')
	parts = ['#ask', '#ask-text', '#thorough-switch', '#ask button[type=submit]', '#thorough-hint']
	wait_for(tab, 'document.querySelector("#dock").getAnimations({ subtree: true }).length === 0')
	# All at once, because the box can still move between two questions to the page.
	box, text, switch, send, hint = tab.js(f"""{parts}.map((one) => {{
		const r = document.querySelector(one).getBoundingClientRect();
		return [r.left, r.top, r.right, r.bottom];
	}})""")
	for left, top, right, bottom in (switch, send):
		assert right - left >= 44 and bottom - top >= 44 and box[0] <= left and right <= box[2]
	assert text[2] <= switch[0] and switch[2] <= send[0]
	assert 0 <= hint[1] and hint[3] <= box[1] and box[0] <= hint[0] and hint[2] <= box[2]
	assert text[2] - text[0] >= (box[2] - box[0]) / 2 and tab.js('document.documentElement.scrollWidth') <= 360
	assert ' '.join(tab.js(f'{HINT}.innerText').split()) == ' '.join(WORDS[lang])
	wait_for(tab, f'!{HINT}.checkVisibility()')
