"""Typing into the live picture: what the viewer sends for an input method, a paste and a finger, and what Chromium makes of it."""

import asyncio
import io
import json
import shutil
import socket
import struct
import subprocess
import threading
import unicodedata

import pytest
import uvicorn
from PIL import Image
from starlette.applications import Starlette
from starlette.responses import FileResponse, HTMLResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles

from app import config
from app.features.student_portal.bridge import LivePortalBridge

pytestmark = pytest.mark.browser

APP = config.ROOT / 'app'
BACKSPACE, TAB, ENTER, SHIFT, CONTROL, LEFT = 0xFF08, 0xFF09, 0xFF0D, 0xFFE1, 0xFFE3, 0xFF51
OTHERS = {TAB: '\t', ENTER: '\n', LEFT: '<'}
# The display makes the left button of every one, so a long press may come as any.
LEFT_BUTTON, LONG_PRESS, WHEEL_UP, WHEEL_DOWN = 1, 4, 8, 16
PARENT = """<!doctype html><meta name="viewport" content="width=device-width"><body style="margin:0"><script>
addEventListener('message', event => { if (event.data === 'bufs-display-ready') event.source.postMessage(
  {type: 'attach', step: '1', form: FORM, proof: 'p', language: 'ko'}, location.origin) })</script>
<iframe id="view" src="/portal/sign-in" style="border:0;width:100%;height:600px"></iframe><button id="other">Other</button>"""
# The same viewer in the real window.
WINDOW = """<!doctype html><html lang="ko" data-theme="light">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content">
<link rel="stylesheet" href="/static/styles/tokens.css">
<link rel="stylesheet" href="/static/styles/app.css"><link rel="stylesheet" href="/static/styles/student-page.css">
<link rel="stylesheet" href="/static/components/sign_in/portal.css"><link rel="stylesheet" href="/static/features/student_portal/student-records.css">
<link rel="stylesheet" href="/static/features/student_portal/form-window.css">
<body><section id="portal-session"></section><script src="/static/features/student_portal/form-window.js"></script><script>
addEventListener('message', event => { if (event.data === 'bufs-display-ready') event.source.postMessage(
  {type: 'attach', step: '1', form: true, proof: 'p', language: 'ko'}, location.origin) });
const h = (tag, props, ...kids) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...kids.filter(kid => kid != null));
  return node;
};
const words = '저는 양식만 채웠고 제출하지 않았어요. 신청이나 저장 버튼은 화면에서 직접 눌러 주세요.', run = () => {};
const view = window.formWindow({ h, t: (en, ko) => ko }, { title: '온라인 휴·복학 신청', told: words, ask: words,
  files: () => h('div', { leave: run }), done: { label: '결과 확인하기', run }, back: { label: '채팅으로 돌아가기', run },
  row: { open: '양식 창 열기', words } });
document.querySelector('#portal-session').append(view.card, view.root);
view.show();
</script>"""


class Display:
	"""Stands in for the private display. It keeps every key and every press in the order they came."""

	def __init__(self):
		self.held, self.greeted, self.events = b'', 0, []

	async def serve(self, line):
		self.line, self.loop = line, asyncio.get_running_loop()
		await line.accept()
		first = await line.receive_json()
		self.room = first.pop('room', None)
		assert first == {'proof': 'p', 'step': '1'}
		await line.send_bytes(b'RFB 003.008\n')
		while (message := await line.receive())['type'] == 'websocket.receive':
			if message.get('text'):
				# The window of the student has another size now.
				self.room = json.loads(message['text'])['room']
				continue
			self.held += message['bytes']
			while await self.step():
				pass

	async def step(self):
		greeting = [
			(12, b'\1\1'),
			(1, b'\0\0\0\0'),
			(1, struct.pack('>HHBBBBHHHBBBxxxI', 758, 608, 32, 24, 0, 1, 255, 255, 255, 0, 8, 16, 0)),
		]
		if self.greeted < 3:
			size, reply = greeting[self.greeted]
		else:
			sizes = {0: 20, 3: 10, 4: 8, 5: 6}
			kind = self.held[:1]
			if not kind or len(self.held) < 8 and kind[0] != 5:
				return False
			size = 4 + 4 * int.from_bytes(self.held[2:4]) if kind[0] == 2 else sizes.get(kind[0])
			assert size, f'message {kind[0]} has no business here'
			reply = None
		if len(self.held) < size:
			return False
		taken, self.held = self.held[:size], self.held[size:]
		if reply:
			self.greeted += 1
			await self.line.send_bytes(reply)
		elif taken[0] == 4:
			self.events.append(('key', int.from_bytes(taken[4:8]), bool(taken[1])))
		elif taken[0] == 5:
			self.events.append(('point', taken[1]))
		return True

	def pointer(self, text):
		"""The browser changes its pointer: a bar over places for text, an arrow elsewhere."""
		drawn = [[(10 <= x < 13 and 2 <= y < 22) if text else (x < y < 16) for x in range(24)] for y in range(24)]
		pixels = b''.join(b'\0\0\0\xff' for _ in range(24 * 24))
		mask = b''.join(int(''.join('01'[dot] for dot in row), 2).to_bytes(3) for row in drawn)
		spot = (11, 12) if text else (0, 0)
		update = struct.pack('>BxHHHHHi', 0, 1, *spot, 24, 24, -239) + pixels + mask
		asyncio.run_coroutine_threadsafe(self.line.send_bytes(update), self.loop).result(5)

	@property
	def keys(self):
		return [event[1:] for event in self.events if event[0] == 'key']

	@property
	def text(self):
		"""What a field would hold after these keys."""
		held = ''
		for symbol in (symbol for symbol, down in self.keys if down):
			if symbol == BACKSPACE:
				held = held[:-1]
			elif symbol not in (SHIFT, CONTROL):
				held += OTHERS.get(symbol) or chr(symbol & 0xFFFFFF)
		return held

	@property
	def buttons(self):
		"""Every change of the buttons, in order."""
		masks = [event[1] for event in self.events if event[0] == 'point']
		return [mask for mask, before in zip(masks, [0, *masks]) if mask != before and mask]


@pytest.fixture(scope='module')
def chrome():
	sync_playwright = pytest.importorskip('playwright.sync_api').sync_playwright
	with sync_playwright() as pw:
		browser = pw.chromium.launch(channel='chrome', headless=True)
		yield browser
		browser.close()


@pytest.fixture(scope='module')
def site():
	"""The real page and script of the viewer. `shown` says which display it gets."""
	shown = {}
	app = Starlette(
		routes=[
			Route('/', lambda request: HTMLResponse(PARENT.replace('FORM', shown['form']))),
			Route('/window', lambda request: HTMLResponse(WINDOW)),
			Route('/portal/sign-in', lambda request: FileResponse(APP / 'core/browser/display/index.html')),
			Mount('/static', StaticFiles(directory=config.FRONTEND)),
			WebSocketRoute('/api/portal/display', lambda line: shown['display'].serve(line)),
		]
	)
	with socket.create_server(('127.0.0.1', 0)) as door:
		server = uvicorn.Server(uvicorn.Config(app, log_level='error', log_config=None, timeout_graceful_shutdown=1))
		thread = threading.Thread(target=server.run, kwargs={'sockets': [door]}, daemon=True)
		thread.start()
		yield f'http://127.0.0.1:{door.getsockname()[1]}/', shown
		server.should_exit = True
		thread.join(10)


@pytest.fixture
def viewer(chrome, site):
	base, shown = site
	opened = []

	def open_it(form=True, phone=False):
		size = {'width': 390, 'height': 700} if phone else {'width': 900, 'height': 700}
		context = chrome.new_context(
			viewport=size, has_touch=phone, is_mobile=phone, permissions=['clipboard-read', 'clipboard-write']
		)
		opened.append(context)
		page, display = context.new_page(), Display()
		page.set_default_timeout(30000)
		shown.update(form='true' if form else 'false', display=display)
		page.goto(base)
		page.frame_locator('#view').locator('#status').wait_for(state='hidden')
		page.wait_for_timeout(100)
		page.display, page.view = display, page.frame(url='**/portal/sign-in')
		page.cdp = context.new_cdp_session(page)
		return page, display

	yield open_it
	for context in opened:
		context.close()


def composing(page, text):
	page.cdp.send('Input.imeSetComposition', {'text': text, 'selectionStart': len(text), 'selectionEnd': len(text)})


def commit(page, text):
	page.cdp.send('Input.insertText', {'text': text})


def compose(page, text):
	"""What an input method does: each syllable is built letter by letter, then finished."""
	for syllable in text:
		letters = unicodedata.normalize('NFD', syllable)
		for count in range(1, len(letters) + 1):
			composing(page, unicodedata.normalize('NFC', letters[:count]))
		commit(page, syllable)


def bubble(page):
	return page.view.evaluate("(el => el.hidden ? null : el.textContent)(document.querySelector('#open-text'))")


def focus(page):
	return page.view.evaluate('document.activeElement.id')


def rest(page):
	"""Wait until nothing more arrives."""
	calm, last = 0, -1
	while calm < 3:
		page.wait_for_timeout(60)
		calm, last = calm + 1 if len(page.display.events) == last else 0, len(page.display.events)


def tap(page, y, wanted):
	page.touchscreen.tap(200, y)
	page.wait_for_timeout(1000)
	assert focus(page) == wanted


def test_the_words_can_be_read_while_the_picture_is_on_its_way(chrome, site):
	class Slow(Display):
		async def step(self):
			return False

	base, shown = site
	shown.update(form='false', display=Slow())
	page = chrome.new_page(viewport={'width': 390, 'height': 700})
	try:
		page.goto(base)
		view = page.frame(url='**/portal/sign-in')
		# The viewer lays out a dark ground as soon as its line is open.
		view.wait_for_function("document.querySelector('#display').childElementCount")
		assert view.inner_text('#status') == '로그인 화면에 연결하고 있어요…'
		shades = Image.open(io.BytesIO(page.locator('#view').screenshot())).convert('L').getextrema()
		assert shades[0] < 120 and shades[1] > 240, 'dark words on a light ground'
		assert view.evaluate('document.elementFromPoint(5, 5).id') == 'status'
	finally:
		page.close()


def test_a_syllable_shows_while_it_is_open_and_goes_when_it_is_finished(viewer):
	page, display = viewer()
	page.mouse.click(300, 200)
	for part in 'ㅎ', '호', '홍':
		composing(page, part)
		assert bubble(page) == part and display.text == ''
	commit(page, '홍')
	assert bubble(page) is None
	compose(page, '길동')
	page.keyboard.type(' Hong 010-1234 (a@b)!')
	rest(page)
	assert display.text == '홍길동 Hong 010-1234 (a@b)!'
	assert BACKSPACE not in [symbol for symbol, _ in display.keys]


@pytest.mark.parametrize('after', ['click', 'Tab', 'ArrowLeft', 'Enter', 'leave'])
def test_an_open_syllable_lands_before_whatever_comes_next(viewer, after):
	page, display = viewer()
	page.mouse.click(300, 200)
	composing(page, '동')
	display.events.clear()
	if after == 'click':
		page.mouse.click(300, 400)
	elif after == 'leave':
		page.locator('#other').click()
	else:
		page.keyboard.press(after)
	rest(page)
	seen = [event for event in display.events if event != ('point', 0)]
	assert seen[0] == ('key', 0x01000000 + ord('동'), True) and bubble(page) is None
	assert display.text == '동' + {'Tab': '\t', 'Enter': '\n', 'ArrowLeft': '<'}.get(after, '')
	compose(page, '가') if after != 'leave' else None
	rest(page)
	assert display.text.count('동') == 1


def test_keys_that_edit_and_select(viewer):
	page, display = viewer()
	page.mouse.click(300, 200)
	page.keyboard.type('ab')
	page.keyboard.press('Backspace')
	page.keyboard.press('Shift+ArrowLeft')
	page.keyboard.press('Control+a')
	page.keyboard.press('Control+b')
	rest(page)
	down = [symbol for symbol, pressed in display.keys if pressed]
	assert down == [ord('a'), ord('b'), BACKSPACE, SHIFT, LEFT, CONTROL, ord('a')]
	# Nothing stays held.
	assert sorted(symbol for symbol, pressed in display.keys if not pressed) == sorted(down)


def test_pasted_text_goes_in_one_way_and_never_presses_enter(viewer):
	page, display = viewer()
	page.mouse.click(300, 200)
	page.evaluate("navigator.clipboard.writeText('부산광역시 금정구\\r\\n금샘로 485번길\\t65\\n')")
	page.keyboard.press('Control+v')
	rest(page)
	assert display.text == '부산광역시 금정구 금샘로 485번길 65'
	page.keyboard.press('Control+c')
	assert page.evaluate('navigator.clipboard.readText()').startswith('부산광역시')


def test_a_phone_that_rebuilds_a_syllable_without_a_composition(viewer):
	page, display = viewer(phone=True)
	display.pointer(text=True)
	tap(page, 200, 'typing')

	def replace(text):
		page.view.evaluate(
			'text => { const f = document.activeElement; f.setSelectionRange(f.value.length - 1, f.value.length);'
			" document.execCommand('insertText', false, text) }",
			text,
		)

	commit(page, 'ㅎ')
	replace('호')
	replace('홍')
	assert bubble(page) == '홍' and display.text == ''
	commit(page, 'ㄱ')
	assert bubble(page) == 'ㄱ' and display.text == '홍'
	replace('기')
	page.touchscreen.tap(200, 300)
	rest(page)
	assert display.text == '홍기' and BACKSPACE not in [symbol for symbol, _ in display.keys]
	assert [event[0] for event in display.events if event[-1]][-1] == 'point'


def test_a_finger_opens_the_keyboard_scrolls_clicks_and_drags(viewer):
	page, display = viewer(phone=True)
	assert focus(page) == ''

	def finger(*places, still=0):
		for place in places:
			first = place == places[0]
			page.cdp.send(
				'Input.dispatchTouchEvent',
				{'type': 'touchStart' if first else 'touchMove', 'touchPoints': [{'x': 200, 'y': place}]},
			)
			page.wait_for_timeout(still if first else 16)
		page.cdp.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})
		page.wait_for_timeout(1000)

	display.pointer(text=True)
	finger(200)
	assert focus(page) == 'typing' and display.buttons == [LEFT_BUTTON]
	display.pointer(text=False)
	finger(300)
	assert focus(page) == '' and display.buttons == [LEFT_BUTTON] * 2
	display.events.clear()
	finger(*range(400, 200, -10))
	assert display.buttons and set(display.buttons) == {WHEEL_DOWN}
	display.events.clear()
	finger(*range(200, 400, 10))
	assert set(display.buttons) == {WHEEL_UP}
	display.events.clear()
	finger(*range(200, 260, 10), still=700)
	assert display.buttons == [LONG_PRESS]
	# The keyboard covers the lower half. The place that was tapped stays above it.
	display.pointer(text=True)
	finger(430)
	assert focus(page) == 'typing'
	page.evaluate("document.body.style.height = '1500px'")
	page.set_viewport_size({'width': 390, 'height': 350})
	page.wait_for_timeout(900)
	top = page.evaluate('document.querySelector("#view").getBoundingClientRect().top')
	assert 0 <= top + page.view.evaluate('document.activeElement.getBoundingClientRect().bottom') <= 350


@pytest.mark.parametrize('width,height,keyboard', [(390, 780, 330), (360, 640, 275)])
def test_the_page_can_be_seen_in_the_window_of_a_phone_while_its_keyboard_is_open(chrome, site, width, height, keyboard):
	base, shown = site
	shown.update(form='true', display=(display := Display()))
	context = chrome.new_context(viewport={'width': width, 'height': height}, has_touch=True, is_mobile=True)
	try:
		page = context.new_page()
		page.goto(base + 'window')
		page.frame_locator('#record-display').locator('#status').wait_for(state='hidden')
		page.wait_for_timeout(600)
		view, before = page.frame(url='**/portal/sign-in'), display.room
		display.pointer(text=True)
		box = page.locator('.form-window-page').bounding_box()
		page.touchscreen.tap(width / 2, box['y'] + box['height'] * 0.7)
		page.wait_for_timeout(1000)
		assert view.evaluate('document.activeElement.id') == 'typing'
		page.set_viewport_size({'width': width, 'height': height - keyboard})
		page.wait_for_timeout(1500)
		top, bottom, room = view.evaluate(
			"() => { const at = document.querySelector('#display canvas').getBoundingClientRect(); return [at.top, at.bottom, innerHeight]; }"
		)
		assert display.room[1] < before[1] and -1 <= top and bottom <= room + 1, (top, bottom, room, display.room)
		# The words make room for the page, unless they say something that cannot wait.
		assert not page.locator('.form-window-side').is_visible()
		page.evaluate("document.querySelector('.form-window-end').hidden = false")
		assert page.locator('.form-window-side').is_visible()
	finally:
		context.close()


def test_a_key_that_was_already_down_is_not_meant_for_the_page(viewer):
	"""A long Enter on the button that opens the window could send the form."""
	page, display = viewer()

	def enter(kind='keyDown', **more):
		key = {'key': 'Enter', 'code': 'Enter', 'windowsVirtualKeyCode': 13}
		page.cdp.send('Input.dispatchKeyEvent', {'type': kind, **key, **({'text': '\r'} if kind == 'keyDown' else {}), **more})

	page.locator('#other').focus()
	enter()
	page.view.evaluate("document.querySelector('#typing').focus()")
	enter(autoRepeat=True)
	rest(page)
	assert not display.keys
	enter('keyUp')
	enter()
	enter(autoRepeat=True)
	enter('keyUp')
	rest(page)
	assert display.text == '\n\n'


def test_the_sign_in_page_keeps_plain_keys(viewer):
	page, display = viewer(form=False)
	# No field at all, so no input method opens and no password manager has anything to fill in.
	assert page.view.evaluate("document.activeElement.tagName === 'CANVAS'")
	assert not page.view.locator('input:visible, textarea:focus').count()
	page.mouse.click(300, 200)
	page.keyboard.type('Demo7!WEST')
	page.keyboard.press('Enter')
	rest(page)
	assert display.text == 'Demo7!WEST\n'
	held = page.view.evaluate("[...document.querySelectorAll('input, textarea')].map(el => el.value).join('')")
	assert not held.strip('\u200b')


def test_a_password_on_a_phone_is_masked_and_never_kept(viewer):
	page, display = viewer(form=False, phone=True)
	display.pointer(text=True)
	tap(page, 200, 'secret')
	assert page.view.evaluate('document.activeElement.type') == 'password'
	for letter in 'aB3!':
		commit(page, letter)
		assert page.view.evaluate("document.activeElement.value.replaceAll('\\u200b', '')") == '' and bubble(page) is None
	page.keyboard.press('Backspace')
	# What a password manager writes there is not the student's typing.
	page.view.evaluate(
		"(f => { f.value = 'saved'; f.dispatchEvent(new Event('input', {bubbles: true})) })(document.activeElement)"
	)
	page.keyboard.press('Enter')
	rest(page)
	assert display.text == 'aB3\n'
	assert page.view.evaluate('document.activeElement.value').strip('\u200b') == ''


# Runs in the container in place of the worker: the real display, a page with places, and a viewer that speaks the protocol.
INSIDE = r'''
import asyncio, json, random, socket, struct
from playwright.async_api import Error, async_playwright
from app.features.student_portal.container.live import UniversityPortal

random.seed(1)
SYLLABLES = [chr(code) for code in range(0xAC00, 0xD7A4)]
PAGE = """<textarea id=a style="position:fixed;left:0;top:0;width:700px;height:200px"></textarea>
<input id=b style="position:fixed;left:0;top:230px;width:700px"><input id=c type=password style="position:fixed;left:0;top:300px;width:700px">"""
OTHERS = {'\n': 0xFF0D, '\b': 0xFF08, '\t': 0xFF09}

def keys(text):
	symbols = [OTHERS.get(ch) or (ord(ch) if ord(ch) < 256 else 0x01000000 + ord(ch)) for ch in text]
	return b''.join(struct.pack('>BBHI', 4, down, 0, symbol) for symbol in symbols for down in (1, 0))

def click(x, y, button=1):
	return b''.join(struct.pack('>BBHH', 5, held, x, y) for held in (0, button, 0))

async def main():
	portal = UniversityPortal()
	portal.driver = await async_playwright().start()
	await portal.launch()
	portal.report = page = await portal.context.new_page()
	await page.set_content(PAGE)
	portal.presenting = True
	await portal._reveal()
	line = socket.create_connection(('127.0.0.1', 5900))
	take = lambda size: line.recv(size, socket.MSG_WAITALL)
	take(12); line.sendall(b'RFB 003.008\n'); take(take(1)[0]); line.sendall(b'\1'); take(4); line.sendall(b'\1')
	size = struct.unpack('>HH', take(4)); take(16); take(struct.unpack('>I', take(4))[0])

	async def field(sent, wanted):
		"""What the three places hold once they hold the wanted text, or at last."""
		got, calm = None, 0
		try:
			await page.evaluate("for (const el of [a, b, c]) el.value = ''")
			line.sendall(sent)
			while got != wanted and calm < 12:
				await asyncio.sleep(0.1)
				last, got = got, await page.evaluate('[a.value, b.value, c.value]')
				calm = calm + 1 if got == last else 0
		except Error:
			return 'The page is gone.'
		return got == wanted

	async def right(tries):
		"""How many went well before the first that did not."""
		for count, (sent, wanted) in enumerate(tries):
			if await field(sent, wanted) is not True:
				return count
		return len(tries)

	long = [''.join(random.sample(SYLLABLES, 200)) for _ in range(20)]
	told = {
		'mixed': await field(click(300, 100) + keys('홍길동 Hong, 010-1234 ㄱㅏ €± 漢 😀\b!\n끝'), ['홍길동 Hong, 010-1234 ㄱㅏ €± 漢 !\n끝', '', '']),
		'long': await right([(click(300, 100) + keys(text), [text, '', '']) for text in long]),
		'places': await right([
			(click(300, 100) + keys(one[:30]) + click(300, 240) + keys(one[30:60]) + click(300, 310) + keys('Pw1!x'), [one[:30], one[30:60], 'Pw1!x'])
			for one in long
		]),
		'tab': await field(click(300, 100) + keys('가\t나\tPw'), ['가', '나', 'Pw']),
	}
	# Control edits text and opens nothing. Alt and the keys of the browser itself do not get through: an arrow only moves.
	held = lambda symbol, *keys: struct.pack('>BBHI', 4, 1, 0, symbol) + b''.join(keys) + struct.pack('>BBHI', 4, 0, 0, symbol)
	told['control'] = await field(click(300, 240) + keys('가나') + held(0xFFE3, keys('a')) + keys('다') + held(0xFFE3, keys('tnwl')), ['', '다', ''])
	told['menu'] = await field(click(300, 240, 4) + keys('가') + held(0xFFE9, struct.pack('>BBHI', 4, 1, 0, 0xFF51)) + struct.pack('>BBHI', 4, 1, 0, 0xFFC2) + keys('나'), ['', '나가', ''])
	told['pages'] = len(portal.context.pages)
	print(json.dumps(told))
	await portal.close()

asyncio.run(main())
'''


@pytest.mark.docker
def test_chromium_gets_every_syllable_on_the_private_display():
	if (
		not shutil.which('docker')
		or subprocess.run(['docker', 'image', 'inspect', LivePortalBridge.image], capture_output=True, timeout=20).returncode
	):
		pytest.skip('Build the isolated display image to run this offline check.')
	bridge = LivePortalBridge()
	*arguments, image = bridge.container_args()
	mount = ['--network=none']
	for part in ('features/student_portal/container', 'core/sessions/failures.py', 'core/personal_data.py'):
		mount += ['-v', f'{APP / part}:/srv/app/{part}:ro']
	try:
		run = subprocess.run(
			[*arguments, *mount, image, 'timeout', '75', 'python', '-c', INSIDE],
			capture_output=True,
			stdin=subprocess.DEVNULL,
			timeout=90,
		)
	finally:
		subprocess.run(['docker', 'rm', '-f', bridge.name], capture_output=True, timeout=30)
	assert run.returncode == 0, run.stderr.decode()[-1500:]
	told = json.loads(run.stdout.decode().strip().splitlines()[-1])
	assert told == {
		'mixed': True, 'long': 20, 'places': 20, 'tab': True, 'control': True, 'menu': True, 'pages': 1,
	}  # fmt: skip
