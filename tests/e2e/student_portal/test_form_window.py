"""The window in which the student sends a filled-in form. The private API and the live page are stand-ins; test_web_handoff.py has the real ones."""

import json
from uuid import uuid4

import pytest

from tests.support.chat_page import serve_app, visit_chat

pytestmark = pytest.mark.browser

# What matters of the real viewer: a picture, and a field that takes the focus and every key.
VIEW = """<!doctype html><body style="margin: 0"><canvas width="758" height="608"></canvas><textarea id="typing"></textarea><script>
parent.loads = (parent.loads || 0) + 1; parent.typed = [];
const page = document.getElementById('typing');
page.addEventListener('keydown', event => { parent.typed.push(event.key); event.preventDefault(); event.stopPropagation(); });
if (parent.document.activeElement === frameElement) page.focus();
</script>"""
FORM = {
	'stage': 'submit',
	'connected': True,
	'mode': '',
	'live': True,
	'filling': True,
	'question': 'leave',
	'ask': 'Type your refund account, then press 신청.',
	'filled': [{'label': f'Place {i}', 'value': 'An answer'} for i in range(40)],
	'report': {'id': 'leave', 'path': '학적 → 온라인 휴·복학 신청', 'en': 'Leave or return application', 'automatic': True},
}


class Line:
	"""The line for files, and what the page said on it."""

	def __init__(self, socket):
		self.heard, self.send, self.close = [], socket.send, socket.close
		# Playwright marks the function it calls, which a method of a list does not allow.
		socket.on_message(lambda message: self.heard.append(message))


class Portal:
	def __init__(self):
		self.lines = []
		self.calls, self.failing, self.ended = [], False, False
		# Set to a list, it takes the next answers instead of the page.
		self.held = None
		self.unsent, self.left, self.last = False, 900, False

	def answer(self, route):
		data = json.loads(route.request.post_data)
		self.calls.append(data)
		if self.ended:
			return route.fulfill(status=401, json={'error': 'signed_out'})
		if data['op'] == 'start_records':
			return route.fulfill(json={'proof': 'p' * 20, 'step': str(uuid4()), 'expires_in': 900})
		if data['op'] != 'records':
			return route.fulfill(json={'progress': 'filling', 'status': 'ready', 'expires_in': self.left, 'last': self.last})
		if self.failing:
			return route.fulfill(status=500, json={})
		if self.held is not None and data['action'] == 'reply':
			return self.held.append(route)
		self.fulfil(route)

	def fulfil(self, route):
		result = {**FORM, 'step': str(uuid4())}
		if json.loads(route.request.post_data)['action'] == 'done':
			answered = {'stage': 'answered', 'answer': 'Your form arrived.', 'evidence': []}
			result |= {'unsent': True} if self.unsent else answered
		route.fulfill(json={'result': result, 'expires_in': 900})

	def did(self, name):
		return sum(name in (call['op'], call.get('action')) for call in self.calls)


def until(page, truth):
	# The page's own policy forbids the evaluation that Playwright's wait_for_function relies on.
	for _ in range(80):
		if page.evaluate(truth):
			return
		page.wait_for_timeout(100)
	raise AssertionError(truth)


@pytest.fixture
def form(web_records):
	sync_playwright = pytest.importorskip('playwright.sync_api').sync_playwright
	portal = Portal()
	with serve_app(web_records) as base, sync_playwright() as pw:
		browser = pw.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True)
		page = browser.new_page(viewport={'width': 1200, 'height': 800})
		page.set_default_timeout(8000)
		page.route('**/api/portal', portal.answer)
		page.route_web_socket('**/api/portal/files', lambda socket: portal.lines.append(Line(socket)))
		page.route('**/portal/sign-in', lambda route: route.fulfill(body=VIEW, content_type='text/html'))
		try:
			# The first page after a start can take a while.
			visit_chat(page, base, timeout=30000)
			page.locator('[data-lang=en]').evaluate('(el)=>el.click()')
			page.locator('#ask-text').fill('I want to take a leave')
			page.locator('#ask').evaluate('(el)=>el.requestSubmit()')
			until(page, 'window.loads === 1 && document.activeElement.matches(".form-window")')
			page.wait_for_timeout(100)
			yield page, portal
		finally:
			# The page says goodbye to the API when it closes, and a stand-in that is closing too would never answer.
			page.unroute_all(behavior='ignoreErrors')
			browser.close()


def shown(page, wanted):
	until(page, f'document.querySelector(".form-window").checkVisibility() === {str(wanted).lower()}')


def test_the_window_opens_by_itself_and_hides_without_losing_the_page(form):
	page, portal = form
	shown(page, True)
	# The chat behind it stays where it is.
	scrolling = 'getComputedStyle(document.documentElement).overflowY'
	assert page.evaluate(scrolling) == 'hidden'
	page.keyboard.press('F6')
	for key in ('a', 'Tab', 'Escape'):
		page.keyboard.press(key)
	assert page.evaluate('typed') == ['a', 'Tab', 'Escape']
	page.keyboard.press('F6')
	assert page.evaluate('document.activeElement.id') == 'record-change'
	page.keyboard.press('Escape')
	shown(page, False)
	assert page.evaluate(scrolling) != 'hidden'
	# The same key again in the chat does not end the session and with it the filled-in form.
	page.keyboard.press('Escape')
	assert page.evaluate('document.activeElement.id') == 'record-window'
	page.keyboard.press('Enter')
	shown(page, True)
	# Whoever opens it themselves has the page under their keys at once.
	page.keyboard.press('b')
	assert page.evaluate('typed.at(-1)') == 'b'
	page.locator('#record-change').click()
	shown(page, False)
	assert page.evaluate('document.activeElement.id') == 'ask-text'
	assert page.evaluate('loads') == 1 and not portal.did('disconnect')


def test_the_rest_of_a_message_never_lands_on_the_page(form):
	"""The window opens by itself while the student is still writing in the chat. An Enter on the page could send the form."""
	page, portal = form
	page.locator('#record-change').click()
	portal.held = []
	page.keyboard.type('Another reason, please')
	page.keyboard.press('Enter')
	until(page, '!document.getElementById("record-display")')
	page.keyboard.type('and my ')
	(waiting,), portal.held = portal.held, None
	portal.fulfil(waiting)
	until(page, 'window.loads === 2')
	shown(page, True)
	page.keyboard.type('account')
	page.keyboard.press('Enter')
	assert page.evaluate('typed') == [] and page.locator('#ask-text').input_value() == 'and my '
	shown(page, True)


def test_a_message_that_fails_leaves_the_page_as_it_is(form):
	page, portal = form
	page.locator('#record-change').click()
	portal.failing = True
	page.keyboard.type('Another reason, please')
	page.keyboard.press('Enter')
	page.locator('#record-retry').wait_for()
	page.locator('#record-window').click()
	shown(page, True)
	assert page.evaluate('loads') == 1
	page.locator('#record-hide').click()
	portal.failing = False
	page.locator('#record-retry').click()
	until(page, 'window.loads === 2')
	shown(page, True)
	assert page.locator('#record-display').count() == 1


def test_the_page_goes_away_as_soon_as_the_assistant_works_on_it(form):
	page, portal = form
	page.locator('#record-change').click()
	portal.held = []
	page.keyboard.type('Another reason, please')
	page.keyboard.press('Enter')
	until(page, '!document.getElementById("record-display")')
	(waiting,), portal.held = portal.held, None
	portal.fulfil(waiting)
	until(page, 'window.loads === 2')
	shown(page, True)


def test_the_students_file_goes_into_the_page_that_asked_for_it(form, tmp_path):
	page, portal = form
	line, proof = portal.lines[0], tmp_path / '진단서.pdf'
	proof.write_bytes(b'%PDF-abc')
	assert json.loads(line.heard[0])['step'] and not page.locator('.record-files').is_visible()
	# They press the file button of the page, and the page asks for a file.
	page.frame_locator('#record-display').locator('canvas').click()
	with page.expect_file_chooser() as chooser:
		line.send(json.dumps({'ask': 1, 'many': False, 'kinds': '.pdf'}))
	assert page.locator('.form-window .record-files').is_visible()
	chooser.value.set_files(proof)
	until(page, '!!document.querySelector(".record-files progress")')
	page.wait_for_timeout(200)
	assert json.loads(line.heard[1]) == {'give': 1, 'files': [{'name': '진단서.pdf', 'size': 8}]} and line.heard[2] == b'%PDF-abc'
	line.send(json.dumps({'given': 1, 'ok': True}))
	page.get_by_text('Added: 진단서.pdf').wait_for()
	# The button they pressed is gone. The keys go on to the page and not nowhere.
	line.send(json.dumps({'ask': 2, 'many': False, 'kinds': ''}))
	page.locator('#record-file-none').focus()
	page.keyboard.press('Enter')
	until(page, 'document.activeElement.id === "record-display"')


# No line gets through until `online` is called. A minute of waiting takes a second.
OFFLINE = """() => {
	const wait = setTimeout, Real = WebSocket;
	window.setTimeout = (run, ms, ...more) => wait(run, ms > 999 ? ms / 60 : ms, ...more);
	window.tried = 0;
	window.WebSocket = class extends EventTarget {
		constructor() { super(); window.tried++; wait(() => this.dispatchEvent(new Event('close'))); }
		close() {}
	};
	window.online = () => { window.WebSocket = Real; };
}"""


def test_the_line_for_files_comes_back_however_long_the_network_was_gone(form):
	page, portal = form
	page.evaluate(OFFLINE)
	portal.lines[0].close()
	until(page, 'tried > 25')
	page.evaluate('online()')
	for _ in range(50):
		if len(portal.lines) == 2:
			break
		page.wait_for_timeout(100)
	portal.lines[1].send(json.dumps({'ask': 1, 'many': False, 'kinds': ''}))
	page.locator('.form-window #record-file').wait_for()


def test_a_document_that_the_page_saves_can_be_taken_home(form):
	page, portal = form
	line = portal.lines[0]
	line.send(json.dumps({'paper': None}))
	line.send(json.dumps({'paper': 5, 'name': '확인서.pdf'}))
	line.send(b'%PDF-')
	with page.expect_download() as saved:
		page.locator('#record-paper-save').click()
	assert saved.value.suggested_filename == '확인서.pdf'


def test_only_the_button_says_that_the_form_was_sent(form):
	page, portal = form
	assert not portal.did('done')
	page.locator('#record-done').click()
	page.locator('#record-answer').wait_for()
	assert portal.did('done') == 1 and not page.locator('.form-window').count()


def test_a_reminder_is_in_sight_wherever_the_student_had_read_to(form):
	page, portal = form
	portal.unsent = True
	page.set_viewport_size({'width': 390, 'height': 844})
	page.locator('.form-window-side').evaluate('el => el.scrollTop = 600')
	page.locator('#record-done').click()
	page.locator('.form-window[open] .form-window-unsent').wait_for()
	page.wait_for_timeout(500)
	words, side = (page.locator(name).bounding_box() for name in ('.form-window-told', '.form-window-side'))
	assert side['y'] - 1 <= words['y'] and words['y'] + words['height'] <= side['y'] + side['height']


def test_the_end_of_the_connection_is_announced_in_the_window_and_in_the_chat(form):
	"""What the student typed on the page goes with the connection. Using the page moves its end, but not that of the full hour."""
	page, portal = form
	told = page.locator('.form-window-end')
	assert not told.is_visible()
	for portal.last, words in ((False, 'Nobody has used the page for a while'), (True, 'Please finish before that')):
		portal.left = 170
		page.evaluate('document.dispatchEvent(new Event("visibilitychange"))')
		page.get_by_text(words).first.wait_for()
		assert 'ends in about 3 min' in told.inner_text()
		page.frame_locator('#record-display').locator('#typing').press('a')
		assert told.is_visible() == portal.last
	page.locator('#record-hide').click()
	shown(page, False)
	assert 'ends in about 3 min' in page.locator('.form-card').inner_text()


def test_the_end_of_the_session_closes_the_window_and_says_what_became_of_the_form(form):
	page, portal = form
	portal.ended = True
	page.evaluate('document.dispatchEvent(new Event("visibilitychange"))')
	page.locator('#my-restart').wait_for()
	assert not page.locator('.form-window').count()
	assert 'check in the student portal that your form arrived' in page.locator('#portal-session').inner_text()


def test_the_page_and_the_buttons_are_in_view_at_every_size(form):
	page, _ = form
	for width, height in ((1440, 900), (1024, 700), (768, 1024), (390, 844), (360, 640), (390, 430), (844, 390)):
		page.set_viewport_size({'width': width, 'height': height})
		page.wait_for_timeout(300)
		for name in ('.form-window-page', '.form-window-told', '#record-done', '#record-change', '#record-hide'):
			box = page.locator(name).bounding_box()
			assert box['x'] >= -0.5 and box['y'] >= -0.5, (name, width, box)
			assert box['x'] + box['width'] <= width + 0.5 and box['y'] + box['height'] <= height + 0.5, (name, width)
		# The live page is drawn at the size of its place, so that place is as large as it can be and has no empty rim.
		live, view = (page.locator(name).bounding_box() for name in ('.form-window-page', '#record-display'))
		assert live == view and live['width'] * live['height'] > 0.45 * width * height, (live, width, height)
