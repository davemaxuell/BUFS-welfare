"""What a press shows, and how long the page moves after it, in headless Chrome."""

import base64
import io
import json

import pytest
from PIL import Image, ImageChops

from app.features.notices import routes as notices_routes
from tests.support.chat_page import answers, idle_driver, language, local_chat, open_home, submit, wait_for
from tests.support.notices import notice

pytestmark = pytest.mark.browser

NOTICES = [notice(number, f'Notice {number}') for number in range(1, 4)]
SETTLED = 'document.getAnimations().every((one) => one.playState !== "running" || one.effect.getTiming().iterations === Infinity)'
CONTROLS = 'button, a[href], summary, [role="option"], label:has(> :is([type="checkbox"], [type="radio"]))'
# The first line of every control, if it can be used and nothing hides a part of it.
IN_SIGHT = f"""[...document.querySelectorAll({json.dumps(CONTROLS)})].map((el) => {{
	const box = el.getClientRects()[0];
	if (!box || box.width < 8 || box.height < 8 || el.disabled || el.getAttribute('aria-disabled') === 'true') return null;
	const {{ left, top, right, bottom }} = box, x = (left + right) / 2, y = (top + bottom) / 2;
	const edges = [[left + 2, y], [right - 2, y], [x, top + 2], [x, bottom - 2]];
	if (!edges.every((at) => el.contains(document.elementFromPoint(...at)))) return null;
	return {{ box: [left, top, right, bottom], name: el.id || el.className || el.textContent.trim().slice(0, 40) }};
}})"""
OPENS, SHUTS = 200, 150  # ms


@pytest.fixture
def page(chrome, tmp_path, monkeypatch):
	tab, _ = chrome
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': NOTICES, 'checking': False})
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		try:
			yield tab, base
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')
			tab.send('Emulation.setTouchEmulationEnabled', enabled=False)


def open_page(tab, base, width, lang='en', theme='light'):
	phone = width < 768
	tab.send('Emulation.setDeviceMetricsOverride', width=width, height=844, deviceScaleFactor=1, mobile=phone)
	tab.send('Emulation.setTouchEmulationEnabled', enabled=phone)
	open_home(tab, base, NOTICES)
	language(tab, lang)
	if tab.js('document.documentElement.dataset.theme') != theme:
		tab.js("document.querySelector('#theme-switch').click()")
	wait_for(tab, "document.querySelectorAll('#notice-list > li').length === 3")
	wait_for(tab, SETTLED)


def press(tab, selector):
	tab.js(f'[...document.querySelectorAll({json.dumps(selector)})].find((one) => one.checkVisibility()).click()')
	wait_for(tab, SETTLED)
	# The page also scrolls back when a list closes, and that is none of its animations.
	tab.js("""(async () => {
		for (let still = 0, was = scrollY; still < 6; was = scrollY) {
			await new Promise(requestAnimationFrame);
			still = was === scrollY ? still + 1 : 0;
		}
	})()""")


def picture(tab):
	shot = tab.send('Page.captureScreenshot', format='png')['data']
	return Image.open(io.BytesIO(base64.b64decode(shot))).convert('RGB')


def mouse(tab, kind, at):
	button = {} if kind == 'mouseMoved' else {'button': 'left', 'clickCount': 1}
	tab.send('Input.dispatchMouseEvent', type=kind, x=at[0], y=at[1], **button)


def unanswered(tab):
	"""The names of the controls in sight on which a press changes less than half of the picture, and how many there are in all."""
	tab.js('document.activeElement.blur()')
	tab.send('DOM.enable')
	tab.send('CSS.enable')
	try:
		root = tab.send('DOM.getDocument', depth=0)['root']['nodeId']
		nodes = tab.send('DOM.querySelectorAll', nodeId=root, selector=CONTROLS)['nodeIds']
		controls = [(node, seen) for node, seen in zip(nodes, tab.js(IN_SIGHT), strict=True) if seen]
		rest = picture(tab)
		for node, _ in controls:
			tab.send('CSS.forcePseudoState', nodeId=node, forcedPseudoClasses=['active'])
		red, green, blue = ImageChops.difference(rest, picture(tab)).split()
	finally:
		tab.send('CSS.disable')
		tab.send('DOM.disable')
	change = ImageChops.lighter(ImageChops.lighter(red, green), blue)
	silent = []
	for _, seen in controls:
		levels = change.crop([round(edge) for edge in seen['box']]).histogram()
		if sum(levels[8:]) < sum(levels) / 2:
			silent.append(seen['name'])
	return silent, len(controls)


@pytest.mark.parametrize(('width', 'lang', 'theme'), [(390, 'ko', 'dark'), (1280, 'en', 'light')])
def test_everything_that_can_be_pressed_shows_it(page, width, lang, theme):
	tab, base = page
	open_page(tab, base, width, lang, theme)
	profile = '#profile-toggle, #menu-profile'
	views = {
		'home': (None, None),
		'the sites and notices': ('#mention-button', '#mention-button'),
		'the settings': ('#settings-toggle', '#settings-toggle'),
		'the profile': (profile, '#profile-close'),
		'the notices': ('#notice-disclosure:not([open]) > summary, #notice-list .notice-save', None),
		'the calendar': ('#calendar-disclosure:not([open]) > summary, #calendar-next', None),
	}
	for name, (way_in, way_out) in views.items():
		if way_in:
			press(tab, way_in)
		silent, count = unanswered(tab)
		assert not silent and count >= 5, (name, silent, count)
		if way_out:
			press(tab, way_out)
	submit(tab, 'When is the fee due?')
	answers(tab, 1)
	wait_for(tab, SETTLED)
	silent, count = unanswered(tab)
	assert not silent and count >= 5, ('a chat', silent, count)


@pytest.mark.parametrize(
	('control', 'part'),
	[
		('#skill-button', ''),
		('#settings-toggle', ''),
		('#notice-list .notice-link', '::after'),  # and the title of a notice opens it from anywhere on the card
		('#notice-disclosure > summary', ''),
	],
)
def test_a_press_is_there_at_once_on_the_box_one_sees_and_fades_when_it_is_over(page, control, part):
	tab, base = page
	open_page(tab, base, 1280)
	at = tab.js(f"""(() => {{
		window.fades = [];
		window.control = document.querySelector({json.dumps(control)});
		addEventListener('click', (event) => {{ event.preventDefault(); event.stopImmediatePropagation(); }}, {{ capture: true, once: true }});
		for (const kind of ['transitionrun', 'transitionend']) {{
			control.addEventListener(kind, (event) => event.propertyName === 'box-shadow' && fades.push(kind + event.pseudoElement));
		}}
		const {{ left, top, width, height }} = control.getBoundingClientRect();
		return [left + width / 2, top + height / 2];
	}})()""")
	veiled = f"""[null, {json.dumps(part or None)}].map((part) => getComputedStyle(control, part).boxShadow.includes('inset'))"""
	mouse(tab, 'mouseMoved', at)
	wait_for(tab, SETTLED)
	tab.js('fades = []')
	assert tab.js(veiled) == [False, False]
	mouse(tab, 'mousePressed', at)
	assert tab.js(veiled) == [not part, True]
	if 'summary' in control:  # its own shadow goes on hiding the cards that scroll past above it
		assert '0px -12px' in tab.js('getComputedStyle(control).boxShadow')
	tab.js('new Promise(requestAnimationFrame).then(() => new Promise(requestAnimationFrame))')
	assert tab.js('fades') == []
	mouse(tab, 'mouseReleased', at)
	wait_for(tab, "fades.some((one) => one.startsWith('transitionend'))")
	assert tab.js('fades') == [f'transitionrun{part}', f'transitionend{part}']
	assert tab.js(veiled) == [False, False]


@pytest.mark.parametrize(
	'setting', [{'name': 'prefers-reduced-motion', 'value': 'reduce'}, {'name': 'forced-colors', 'value': 'active'}]
)
def test_without_motion_or_with_the_colours_of_the_system_a_press_shows_all_the_same(page, setting):
	tab, base = page
	open_page(tab, base, 1280)
	left, top, width, height = tab.js("""(() => {
		const { left, top, width, height } = document.querySelector('#skill-button').getBoundingClientRect();
		return [left, top, width, height];
	})()""")
	box, at = [round(edge) for edge in (left, top, left + width, top + height)], (left + width / 2, top + height / 2)
	tab.send('Emulation.setEmulatedMedia', features=[setting])
	try:
		mouse(tab, 'mouseMoved', at)
		wait_for(tab, SETTLED)
		rest = picture(tab).crop(box)
		mouse(tab, 'mousePressed', at)
		assert tab.js("getComputedStyle(document.querySelector('#skill-button')).transform") == 'none'
		assert not tab.js('document.getAnimations().length')
		assert ImageChops.difference(rest, picture(tab).crop(box)).getbbox()
		mouse(tab, 'mouseReleased', at)
	finally:
		tab.send('Emulation.setEmulatedMedia', features=[])


@pytest.mark.parametrize('address', ['', 'privacy'])
def test_an_iphone_shows_a_press_too(page, address):
	"""Safari on an iPhone uses the style of a press only on a page that listens for touches. Chrome always does, so ask for the listener."""
	tab, base = page
	tab.goto(base + address)
	document = tab.send('Runtime.evaluate', expression='document')['result']['objectId']
	assert 'touchstart' in [one['type'] for one in tab.send('DOMDebugger.getEventListeners', objectId=document)['listeners']]


@pytest.mark.parametrize('width', [390, 1280])
def test_what_opens_is_there_in_a_fifth_of_a_second_and_shuts_even_sooner(page, width):
	tab, base = page
	open_page(tab, base, width)
	# The end of the last movement that a press starts. A movement of the phone's menu begins only after the layout.
	tab.js("""window.lasts = async (selector) => {
		const before = new Set(document.getAnimations());
		let end = 0;
		[...document.querySelectorAll(selector)].find((one) => one.checkVisibility()).click();
		for (let pictures = 0; pictures < 3; pictures++) {
			for (const one of document.getAnimations()) {
				const { endTime } = one.effect.getComputedTiming();
				if (!before.has(one) && Number.isFinite(endTime)) end = Math.max(end, endTime);
			}
			await new Promise(requestAnimationFrame);
		}
		return end;
	}; true""")
	ways = {
		'the skills': ('#skill-button', '#skill-button'),
		'the sites and notices': ('#mention-button', '#mention-button'),
		'the settings': ('#settings-toggle', '#settings-toggle'),
		'the profile': ('#profile-toggle, #menu-profile', '#profile-close'),
		'my tasks': ('#tasks-disclosure > summary', '#tasks-disclosure > summary'),
	}
	times = {}
	for name, way in ways.items():
		times[name] = []
		for selector in way:
			times[name].append(tab.js(f'lasts({json.dumps(selector)})'))
			wait_for(tab, SETTLED)
	if width >= 768:
		shut, opened = [(tab.js('lasts("#menu-toggle")'), wait_for(tab, SETTLED))[0] for _ in range(2)]
		times['the menu at the side'] = [opened, shut]
	assert all(0 < opened <= OPENS and 0 < shut <= SHUTS for opened, shut in times.values()), times
