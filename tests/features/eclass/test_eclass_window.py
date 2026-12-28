"""The sign-in window against a fictional e-Class at the real host names. No network and no real student."""

import asyncio
import json
import queue
import time
from types import SimpleNamespace
from urllib.parse import quote

import pytest
import pytest_asyncio
from playwright.async_api import Error

from app.core.browser.container import window as window_module
from app.features.eclass import demo
from app.features.eclass.bridge import LiveEclass
from app.features.eclass.container import window as container_window
from app.features.eclass.container import worker
from app.features.eclass.container.inside import Inside
from app.features.eclass.container.window import HOME, SignIn, following

pytestmark = pytest.mark.browser

ECLASS = 'https://eclass.bufs.ac.kr'
CANVAS = 'https://canvas.bufs.ac.kr'
FORM = f'{ECLASS}/xn-sso/login.php'
# Requests that miss the fiction must not be able to find any site. Headless Chrome stalls on the graphics card here.
ARGS = ['--host-resolver-rules=MAP * ~NOTFOUND', '--disable-gpu']
PASSWORD = 'fictional-password'
TOKEN = 'fictional-token'
STUDENT = '가상학생'
SIGN_IN_PAGE = """
<form method="post" action="{action}" onsubmit="if (!this.pw.value) {{ alert('Enter a password'); return false }}">
<input name="id"><input name="pw" type="password"><button>Sign in</button></form>
<button onclick="location.href='{general}'">General sign-in</button>
<script>localStorage.setItem('seen', 'yes')</script>
"""
ANSWERS = {
	'/api/v1/users/self/profile': {'id': 7, 'name': STUDENT},
	'/api/v1/courses': [{'id': 11, 'name': 'Fictional Writing', 'term': {'name': '2026-2', 'start_at': '2026-09-01T00:00:00Z'}}],
	'/api/v1/courses/11/assignments': [{'id': 21, 'name': 'Fictional essay', 'due_at': '2026-12-30T00:00:00Z'}],
	'/api/v1/courses/11/discussion_topics': [
		{
			'id': 31,
			'title': 'Room change',
			'message': f'<p>{STUDENT}, we meet in room 2.</p>',
			'created_at': '2026-12-01T00:00:00Z',
		}
	],
	'/api/v1/courses/11/tabs': [{'label': 'Home', 'html_url': '/courses/11'}],
	'/learningx/api/v1/courses/11/modules': [],
	'/learningx/api/v1/courses/11/lessons/attendances': [],
	'/learningx/api/v1/courses/11/lessons': [],
	'/learningx/api/v1/courses/11/resources_db': [],
}
# The list of classes with their pages shares its path with the plain list.
CLASSES = [
	{'id': 11, 'syllabus_body': '<p>A course that does not exist.</p>', 'teachers': [{'display_name': 'Fictional Teacher'}]}
]


def moved(address):
	"""A redirect by script. Playwright does not intercept what follows a fulfilled HTTP redirect."""
	return f'<script>location.replace("{address}")</script>'


def posted(address):
	return f'<form method="post" action="{address}"></form><script>document.forms[0].submit()</script>'


class Campus:
	"""What the two hosts answer, and every request that reached them."""

	def __init__(self):
		self.visited = []
		self.signed_in = self.on_canvas = self.expired = self.down = False
		self.issues_token = True
		self.hand_over = moved
		self.general = '/login?type=general'
		self.home = None
		self.replies = {}
		# The header that names the next page, by path.
		self.links = {}
		# What file addresses answer, by address: status, where it was moved to, and the bytes.
		self.files = {}
		# The address and headers of every file request.
		self.fetched = []

	async def serve(self, route):
		request = route.request
		address, method = request.url, request.method
		self.visited.append((method, address))
		headers = {}
		body = '<p>Nothing here</p>'
		if address == HOME:
			if self.home is not None:
				body = self.home
			elif not self.signed_in:
				body = moved(FORM)
			else:
				body = '<p>Dashboard</p>' if self.on_canvas else moved(f'{CANVAS}/learningx/login')
		elif address == FORM:
			body = SIGN_IN_PAGE.format(action='/xn-sso/gw-cb.php', general=self.general)
		elif address == f'{ECLASS}/login?type=general':
			body = SIGN_IN_PAGE.format(action='/login', general=self.general)
		elif method == 'POST' and address.startswith(ECLASS):
			if f'pw={PASSWORD}' not in (request.post_data or ''):
				body = SIGN_IN_PAGE.format(action=address, general=self.general)
			else:
				self.signed_in = True
				body = moved(f'{ECLASS}/') if address == f'{ECLASS}/login' else self.hand_over(f'{CANVAS}/learningx/login')
		elif address == f'{CANVAS}/learningx/login' and self.hand_over is posted and not self.on_canvas:
			self.on_canvas = True
			body = posted(f'{CANVAS}/login/canvas')
		elif address in (f'{CANVAS}/learningx/login', f'{CANVAS}/login/canvas'):
			self.on_canvas = True
			if self.issues_token:
				headers['set-cookie'] = f'xn_api_token={TOKEN}; Path=/; Secure'
			body = moved(HOME)
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', headers=headers, body=body)


class Requests:
	"""Stands in for the request context, which Playwright's routing cannot answer."""

	def __init__(self, campus, state):
		self.campus, self.disposed = campus, False
		self.token = next((c['value'] for c in state['cookies'] if c['name'] == 'xn_api_token'), '')

	async def get(self, url, *, headers, max_redirects, timeout):
		if self.disposed:
			raise Error('disposed')
		if url in self.campus.files:
			return self.file(url, headers, max_redirects)
		assert url.startswith(HOME)
		path = url.removeprefix(CANVAS)
		self.campus.visited.append(('READ', path))
		name = path.split('?')[0]
		if known := {path, name} & self.campus.replies.keys():
			status, body = self.campus.replies[max(known, key=len)]
		elif self.campus.down:
			status, body = 500, b''
		elif self.campus.expired or self.token != TOKEN or not self.campus.signed_in:
			status, body = 401, b''
		elif name.startswith('/learningx/') and headers.get('Authorization') != f'Bearer {TOKEN}':
			status, body = 401, b''
		elif name not in ANSWERS:
			status, body = 404, b''
		else:
			held = CLASSES if 'total_scores' in path else ANSWERS[name]
			status, body = 200, b'while(1);' + json.dumps(held, ensure_ascii=False).encode()
		link = self.campus.links.get(path, '')
		if status is None:
			raise Error(f'connection to {url} failed')
		if status == 302 and max_redirects:
			status, body = 200, SIGN_IN_PAGE.encode()

		async def read():
			return body

		async def free():
			pass

		return SimpleNamespace(status=status, headers={'link': link} if link else {}, body=read, dispose=free)

	def file(self, url, headers, max_redirects):
		assert not max_redirects, 'every step of a file is looked at'
		self.campus.fetched.append((url, headers))
		status, moved, body = self.campus.files[url]
		if status is None:
			raise Error(f'connection to {url} failed')

		async def read():
			return body

		async def free():
			pass

		return SimpleNamespace(status=status, headers={'location': moved} if moved else {}, body=read, dispose=free)

	async def dispose(self):
		self.disposed = True


class Screen:
	"""Stands in for Xvfb and x11vnc. alive is what the student can see."""

	def __init__(self):
		self.alive = self.running = False

	async def start(self):
		self.running = True

	async def show(self):
		self.alive = True

	def cut(self):
		self.alive = False

	async def close(self):
		self.alive = self.running = False


class Window(SignIn):
	def __init__(self, campus):
		super().__init__(display=Screen())
		self.campus = campus

	async def launch(self, driver):
		browser = await driver.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True, args=ARGS)
		create = browser.new_context

		async def fictional(**options):
			context = await create(**options)
			# The window's own guard is registered later, so it runs first and decides what gets here.
			await context.route('**/*', self.campus.serve)
			return context

		browser.new_context = fictional
		return browser

	async def connect(self, state):
		return Requests(self.campus, state)


@pytest.fixture
def campus():
	return Campus()


@pytest_asyncio.fixture
async def window(campus):
	window = Window(campus)
	try:
		yield window
	finally:
		await window.close()


async def sign_in(page, password=PASSWORD):
	await page.fill('[name=id]', 'fictional-id')
	await page.fill('[name=pw]', password)
	await page.get_by_role('button', name='Sign in', exact=True).click()


async def until(check):
	for _ in range(200):
		if check():
			return
		await asyncio.sleep(0.05)
	raise AssertionError('It never happened.')


@pytest.mark.asyncio
async def test_the_student_sees_the_sign_in_page_and_a_wrong_password_keeps_waiting(window, campus):
	await window.open()
	assert window.page.url == FORM and window.display.alive
	assert not await window.verify()
	async with window.page.expect_navigation():
		await sign_in(window.page, 'wrong')
	assert not await window.verify(refresh=True)
	assert window.display.alive and not window.failure and window.site is None
	assert not [request for request in campus.visited if request[0] == 'READ']


@pytest.mark.asyncio
async def test_the_empty_field_message_is_left_for_the_student_to_answer(window):
	await window.open()
	dialogs = []
	window.page.on('dialog', lambda dialog: dialogs.append(dialog))
	await window.page.evaluate("() => setTimeout(() => document.querySelector('form button').click(), 0)")
	await until(lambda: dialogs)
	await asyncio.sleep(0.5)
	# Accepting fails when something else has already answered.
	await dialogs[0].accept()


@pytest.mark.asyncio
async def test_signing_in_closes_the_browser_and_leaves_a_working_site(window, campus):
	await window.open()
	browser = window.browser
	await sign_in(window.page)
	await window.page.wait_for_url(HOME)
	assert not window.display.alive, 'nothing after sign-in may be displayed'
	assert await window.verify()
	assert not browser.is_connected() and not window.display.running and window.page is None
	snapshot = await window.site.overview()
	assert [course.name for course in snapshot.courses] == ['Fictional Writing']
	assert [task.title for task in snapshot.tasks] == ['Fictional essay']
	assert snapshot.notices[0].text == '[본인], we meet in room 2.'
	assert not snapshot.gaps
	assert await window.verify()


@pytest.mark.asyncio
async def test_the_general_sign_in_continues_to_canvas(window, campus):
	await window.open()
	await window.page.get_by_role('button', name='General sign-in').click()
	await window.page.wait_for_url(f'{ECLASS}/login?type=general')
	assert not await window.verify()
	await sign_in(window.page)
	await window.page.wait_for_url(HOME)
	assert ('GET', f'{ECLASS}/') in campus.visited
	assert await window.verify()


@pytest.mark.asyncio
async def test_a_handover_to_canvas_by_form_signs_in_too(window, campus):
	campus.hand_over = posted
	await window.open()
	await sign_in(window.page)
	await window.page.wait_for_url(HOME)
	assert [address for method, address in campus.visited if method == 'POST' and address.startswith(CANVAS)] == [
		f'{CANVAS}/learningx/login',
		f'{CANVAS}/login/canvas',
	]
	assert await window.verify()


@pytest.mark.asyncio
async def test_the_button_for_other_accounts_leaves_the_student_on_the_form(window, campus):
	campus.general = f'{CANVAS}/login/canvas'
	await window.open()
	await window.page.get_by_role('button', name='General sign-in').click()
	await asyncio.sleep(0.5)
	assert window.page.url == FORM and window.display.alive and not window.failure
	assert ('GET', f'{CANVAS}/login/canvas') not in campus.visited
	await sign_in(window.page)
	await window.page.wait_for_url(HOME)
	assert await window.verify()


@pytest.mark.asyncio
async def test_a_handover_that_leads_straight_to_canvas_signs_in_too(window, campus):
	campus.hand_over = lambda address: moved(f'{CANVAS}/login/canvas')
	await window.open()
	await sign_in(window.page)
	await window.page.wait_for_url(HOME)
	assert await window.verify()


@pytest.mark.asyncio
async def test_a_student_who_types_slowly_is_not_out_of_time(window, monkeypatch):
	await window.open()
	assert not await window.verify()
	later = time.monotonic() + 10 * window_module.HANDOVER_SECONDS
	monkeypatch.setattr(container_window, 'time', SimpleNamespace(monotonic=lambda: later))
	await sign_in(window.page)
	await window.page.wait_for_url(HOME)
	await window.context.clear_cookies()
	assert not await window.verify() and not window.failure


@pytest.mark.asyncio
async def test_a_handover_that_does_not_finish_is_reported(window, campus, monkeypatch):
	campus.issues_token = False
	await window.open()
	await sign_in(window.page)
	await window.page.wait_for_url(HOME)
	assert not await window.verify() and not window.failure
	monkeypatch.setattr(container_window, 'HANDOVER_SECONDS', 0)
	assert not await window.verify()
	assert window.failure == 'unconfirmed'


@pytest.mark.asyncio
async def test_canvas_without_a_working_session_keeps_the_browser_open(window, campus):
	campus.issues_token = False
	await window.open()
	await sign_in(window.page)
	await window.page.wait_for_url(HOME)
	assert not await window.verify()
	await window.context.add_cookies([{'name': 'xn_api_token', 'value': 'not-ready', 'url': HOME}])
	assert not await window.verify()
	assert window.browser.is_connected() and window.site is None and not window.failure
	await window.context.add_cookies([{'name': 'xn_api_token', 'value': TOKEN, 'url': HOME}])
	assert await window.verify()


@pytest.mark.asyncio
@pytest.mark.parametrize('stage', ['form', 'handover'])
async def test_a_third_host_ends_the_session(window, campus, stage):
	campus.hand_over = lambda address: moved('https://elsewhere.test/')
	await window.open()
	if stage == 'form':
		await window.page.evaluate("location.href = 'https://elsewhere.test/'")
	else:
		await sign_in(window.page)
	await until(lambda: window.failure)
	assert window.failure == 'unconfirmed' and not window.display.alive
	assert not await window.verify()
	assert not [address for _, address in campus.visited if 'elsewhere' in address]


@pytest.mark.asyncio
@pytest.mark.parametrize('lost', ['display', 'page'])
async def test_a_display_or_page_that_dies_during_sign_in_is_reported(window, lost):
	await window.open()
	if lost == 'display':
		window.display.alive = False
	else:
		await window.page.close()
	assert not await window.verify()
	assert window.failure == 'browser_error'


@pytest.mark.asyncio
async def test_a_post_to_canvas_never_leaves_the_browser(window, campus):
	send = """([url, method, mode]) => fetch(url, {method, mode}).then(() => 'sent', () => 'blocked')"""
	await window.open()
	assert await window.page.evaluate(send, [f'{CANVAS}/change', 'GET', 'no-cors']) == 'sent'
	assert await window.page.evaluate(send, [f'{CANVAS}/change', 'POST', 'no-cors']) == 'blocked'
	assert await window.page.evaluate(send, ['https://elsewhere.test/', 'GET', 'no-cors']) == 'blocked'
	await sign_in(window.page)
	await window.page.wait_for_url(HOME)
	assert await window.page.evaluate(send, [f'{CANVAS}/change', 'HEAD', 'same-origin']) == 'sent'
	for method in ('POST', 'PUT', 'PATCH', 'DELETE'):
		assert await window.page.evaluate(send, [f'{CANVAS}/change', method, 'same-origin']) == 'blocked'
	assert [method for method, address in campus.visited if address == f'{CANVAS}/change'] == ['GET', 'HEAD']
	assert not [address for _, address in campus.visited if 'elsewhere' in address]


@pytest.mark.asyncio
async def test_new_tabs_are_closed(window):
	await window.open()
	async with window.context.expect_page() as opened:
		await window.page.evaluate(f"window.open('{FORM}')")
	tab = await opened.value
	await until(tab.is_closed)
	assert window.context.pages == [window.page]


@pytest.mark.asyncio
async def test_a_start_that_does_not_reach_the_sign_in_page_fails(window, campus):
	campus.home = '<p>Something else</p>'
	with pytest.raises(Error):
		await window.open()
	assert not window.display.alive


@pytest.mark.asyncio
@pytest.mark.parametrize('stage', ['unopened', 'waiting', 'on canvas', 'verified'])
async def test_close_leaves_nothing_running_at_any_stage(window, stage):
	browser = requests = None
	if stage != 'unopened':
		await window.open()
		browser = window.browser
	if stage in ('on canvas', 'verified'):
		await sign_in(window.page)
		await window.page.wait_for_url(HOME)
	if stage == 'verified':
		assert await window.verify()
		requests = window.api
	await window.close()
	await window.close()
	assert window.site is None and window.driver is None and not window.display.running
	assert browser is None or not browser.is_connected()
	assert requests is None or requests.disposed


@pytest.mark.asyncio
async def test_reads_report_failures_and_never_follow_a_redirect(window, campus):
	await window.open()
	await sign_in(window.page)
	await window.page.wait_for_url(HOME)
	assert await window.verify()
	campus.replies = {'/a': (None, b''), '/b': (200, b'<p>not JSON</p>'), '/c': (302, b'')}
	with pytest.raises(OSError) as failed:
		await window.get('/a')
	assert CANVAS not in str(failed.value)
	assert await window.get('/b') == (200, None, '')
	assert await window.get('/c') == (302, None, '')


NAMED = 'bookmark:WyIyMDI2Il0='
NOTICES = '/api/v1/courses/11/discussion_topics?only_announcements=true&per_page=100&page={}'


@pytest.mark.parametrize(
	'link, name',
	[
		('', ''),
		(f'<{CANVAS}/api/v1/x?page=1>; rel="current",<{CANVAS}/api/v1/x?page=2&per_page=50>; rel="next"', '2'),
		(f'<{CANVAS}/api/v1/x?per_page=50&page={quote(NAMED)}>; rel="next",<{CANVAS}/api/v1/x?page=1>; rel="first"', NAMED),
		(f'<{CANVAS}/api/v1/x?page=4>; rel="current",<{CANVAS}/api/v1/x?page=4>; rel="last"', ''),
		('<https://elsewhere.invalid/steal?page=2>; rel="next"', '2'),
		(f'<{CANVAS}/api/v1/x>; rel="next"', ''),
	],
	ids=['no-header', 'a-number', 'a-name', 'the-last-page', 'an-outside-address', 'without-a-name'],
)
def test_only_the_name_of_the_next_page_is_taken_from_the_header(link, name):
	assert following(link) == name


@pytest.mark.asyncio
async def test_a_list_goes_on_to_every_page_that_eclass_names(window, campus):
	await window.open()
	await sign_in(window.page)
	await window.page.wait_for_url(HOME)
	assert await window.verify()
	first, second = (NOTICES.format(quote(page, safe='')) for page in ('1', NAMED))
	campus.links = {first: f'<{CANVAS}{second}>; rel="next"'}
	late = {'id': 32, 'title': 'On the second page', 'message': '<p>Bring a pen.</p>', 'created_at': '2026-12-02T00:00:00Z'}
	campus.replies = {second: (200, json.dumps([late]).encode())}
	snapshot = await window.site.overview()
	assert {notice.title for notice in snapshot.notices} == {'Room change', 'On the second page'} and not snapshot.gaps


class Pipe:
	"""The worker's stdin and stdout."""

	def __init__(self):
		self.requests, self.replies = queue.Queue(), queue.Queue()

	def readline(self, _limit):
		try:
			return self.requests.get(timeout=30)
		except queue.Empty:
			return b''

	def write(self, data):
		self.replies.put(data)

	def flush(self):
		pass

	def send(self, op, **values):
		self.requests.put(json.dumps({'op': op, 'report': '', **values}).encode() + b'\n')

	async def ask(self, op, **values):
		self.send(op, **values)
		return json.loads(await asyncio.to_thread(self.replies.get, timeout=30))


@pytest_asyncio.fixture
async def running(window, monkeypatch):
	pipe = Pipe()
	stream = SimpleNamespace(buffer=pipe)
	monkeypatch.setattr(worker, 'sys', SimpleNamespace(stdin=stream, stdout=stream))
	monkeypatch.setattr(worker, 'SignIn', lambda: window)
	task = asyncio.create_task(worker.run())
	try:
		yield pipe, task
	finally:
		pipe.requests.put(b'')
		await task


@pytest.mark.asyncio
@pytest.mark.parametrize('request_', [('overview', {}), ('details', {'course': 11})], ids=['overview', 'details'])
async def test_the_worker_reads_nothing_before_verify(running, window, campus, request_):
	pipe, task = running
	op, values = request_
	assert await pipe.ask('open') == {'state': 'waiting'}
	assert await pipe.ask('verify') == {'state': 'waiting'}
	pipe.send(op, **values)
	await task
	assert pipe.replies.empty() and window.driver is None
	assert not [request for request in campus.visited if request[0] == 'READ']


@pytest.mark.asyncio
async def test_the_worker_reads_after_sign_in_and_names_what_went_wrong(running, window, campus):
	pipe, _ = running
	assert await pipe.ask('open') == {'state': 'waiting'}
	await sign_in(window.page)
	await window.page.wait_for_url(HOME)
	assert await pipe.ask('recheck') == {'state': 'verified'}
	overview = await pipe.ask('overview')
	assert overview['state'] == 'overview' and overview['found']['tasks'][0]['title'] == 'Fictional essay'
	assert overview['found']['courses'][0]['about']['text'] == 'A course that does not exist.'
	details = await pipe.ask('details', course=11)
	assert details['state'] == 'details' and details['found']['menus'] == [{'label': 'Home', 'path': '/courses/11'}]
	campus.down = True
	assert await pipe.ask('overview') == {'state': 'unread'}
	campus.down, campus.expired = False, True
	assert await pipe.ask('overview') == {'state': 'signed_out'}


@pytest.mark.asyncio
async def test_the_worker_names_a_third_host(running, window):
	pipe, _ = running
	assert await pipe.ask('open') == {'state': 'waiting'}
	await window.page.evaluate("location.href = 'https://elsewhere.test/'")
	await until(lambda: window.failure)
	assert await pipe.ask('verify') == {'state': 'unconfirmed'}


@pytest.mark.asyncio
async def test_the_worker_never_passes_on_what_an_unexpected_failure_says(running, window, monkeypatch, capfd):
	async def broken(**_):
		raise RuntimeError(f'failed at {FORM}?ticket=secret')

	pipe, _ = running
	assert await pipe.ask('open') == {'state': 'waiting'}
	monkeypatch.setattr(window, 'verify', broken)
	assert await pipe.ask('verify') == {'state': 'browser_error'}
	assert 'secret' not in ''.join(capfd.readouterr())


LECTURE = '/files/5/download?download_frd=1&preview=1'
ELSEWHERE = 'https://files.example.invalid/held/5?signature=fictional'


async def signed_in(window):
	await window.open()
	await sign_in(window.page)
	await window.page.wait_for_url(HOME)
	assert await window.verify()
	return window


def at_canvas(path):
	return CANVAS + path


@pytest.mark.asyncio
async def test_a_file_is_fetched_without_the_token(window, campus):
	await signed_in(window)
	campus.files = {at_canvas(LECTURE): (200, '', b'%PDF fictional')}
	assert await window.fetch(LECTURE) == (200, b'%PDF fictional')
	assert campus.fetched == [(at_canvas(LECTURE), {})]


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'moved, followed',
	[
		('/courses/11/files/5/download?download_frd=1&preview=1', None),
		('/courses/11/files/5/download?download_frd=1', at_canvas('/courses/11/files/5/download?download_frd=1&preview=1')),
		('/files/5', at_canvas('/files/5?preview=1')),
		(ELSEWHERE, ELSEWHERE),
		(
			'https://files.example.invalid/courses/11/files/5/course%20files/a.pdf?sf_verifier=T',
			'https://files.example.invalid/courses/11/files/5/course%20files/a.pdf?sf_verifier=T&preview=1',
		),
		(
			'https://files.example.invalid/files/11~5/download?download_frd=1',
			'https://files.example.invalid/files/11~5/download?download_frd=1&preview=1',
		),
	],
	ids=[
		'same-host',
		'same-host-without-preview',
		'same-host-plain',
		'another-host',
		'the-file-host-of-canvas',
		'another-school',
	],
)
async def test_a_redirect_of_a_file_is_followed_and_takes_no_token_along(window, campus, moved, followed):
	await signed_in(window)
	followed = followed or at_canvas(moved)
	campus.files = {at_canvas(LECTURE): (302, moved, b''), followed: (200, '', b'data')}
	assert await window.fetch(LECTURE) == (200, b'data')
	assert campus.fetched == [(at_canvas(LECTURE), {}), (followed, {})]


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'moved',
	[
		'http://files.example.invalid/held/5',
		'https://commons.bufs.ac.kr/contents/5.pdf',
		'https://commons.bufs.ac.kr./contents/5.pdf',
		'/courses/11/quizzes/3',
		'/login/canvas',
		'/files/5/download/../../../courses/11/pages/x',
	],
	ids=['not-https', 'video-server', 'video-server-with-a-dot', 'a-quiz', 'sign-in', 'around'],
)
async def test_a_redirect_that_could_do_harm_is_not_followed(window, campus, moved):
	await signed_in(window)
	campus.files = {at_canvas(LECTURE): (302, moved, b'moved')}
	assert await window.fetch(LECTURE) == (302, b'')
	assert [url for url, _ in campus.fetched] == [at_canvas(LECTURE)]


@pytest.mark.asyncio
async def test_a_file_that_keeps_moving_is_given_up(window, campus):
	await signed_in(window)
	hops = [at_canvas(LECTURE)] + [f'https://files.example.invalid/{step}' for step in range(1, 9)]
	campus.files = {hop: (302, onward, b'') for hop, onward in zip(hops, hops[1:])}
	assert await window.fetch(LECTURE) == (302, b'')
	assert [url for url, _ in campus.fetched] == hops[:4]


@pytest.mark.asyncio
async def test_a_file_that_does_not_arrive_does_not_give_its_address_away(window, campus):
	await signed_in(window)
	campus.files = {at_canvas(LECTURE): (None, '', b'')}
	with pytest.raises(OSError) as failed:
		await window.fetch(LECTURE)
	assert CANVAS not in str(failed.value)


class Container(LiveEclass):
	"""The server's side of the channel, with the worker's reads in this process in place of the container."""

	def __init__(self, site):
		super().__init__()
		self.site, self.sent, self.lose = site, [], 0

	async def _run(self, op, key='', **params):
		line = json.dumps({'op': op, 'report': key, **params}).encode('ascii')
		self.sent.append(len(line))
		assert len(line) < worker.LINE_BYTES
		found = await worker.READS[op](self.site, json.loads(line))
		reply = json.loads(json.dumps({'state': op, 'found': found.model_dump(mode='json')}))
		if self.lose:
			reply['found']['lines'].pop()
		return self.checked(op, reply, key)


@pytest_asyncio.fixture
async def container():
	site = Inside(demo.get, demo.fetch)
	await site.signed_in()
	return Container(site)


@pytest.mark.asyncio
async def test_every_read_crosses_from_the_container_to_the_server_whole(container):
	site = container.site
	snapshot = await container.overview()
	assert snapshot.courses == (await site.overview()).courses
	assert await container.details(demo.SEA) == await site.details(demo.SEA)
	assert await container.inbox(1) == await site.inbox(1)
	assert await container.thread(7005) == await site.thread(7005)
	assert await container.replies(demo.SEA, 880) == await site.replies(demo.SEA, 880)
	assert await container.page(demo.SEA, demo.PACKING) == await site.page(demo.SEA, demo.PACKING)
	assert await container.file(demo.TEAM_PICTURE) == demo._files()[demo.TEAM_PICTURE][2]


@pytest.mark.asyncio
async def test_long_texts_are_hidden_in_pieces_that_the_container_can_take(container):
	lines = [f'{number} 한바다 ' + '가' * 390 for number in range(5000)] + ['']
	hidden = await container.hide(lines)
	assert len(container.sent) > 1
	assert [line.split()[:2] for line in hidden[:-1]] == [[str(number), '[본인]'] for number in range(5000)]
	assert len(hidden) == len(lines) and await container.hide([]) == []


@pytest.mark.asyncio
async def test_hidden_lines_that_do_not_match_the_ones_sent_are_not_used(container):
	container.lose = 1
	assert await container.hide(['하나', '둘']) is None


@pytest.mark.parametrize(
	'reply',
	[
		{'state': 'details', 'found': {'course': 101, 'menus': [{'label': '밖', 'path': 'https://elsewhere.invalid'}]}},
		{'state': 'details', 'found': {'course': 101}, 'cookie': 'x'},
		{'state': 'file', 'found': {'data': 'YQ==', 'url': 'https://elsewhere.invalid'}},
		{'state': 'inbox', 'found': {'posts': []}},
		'text',
	],
	ids=['an-outside-address', 'an-extra-key', 'an-extra-field', 'another-read', 'no-object'],
)
def test_the_server_takes_only_the_shape_that_was_asked_for(reply):
	op = 'file' if isinstance(reply, dict) and reply['state'] == 'file' else 'details'
	assert LiveEclass().checked(op, reply) == {'state': 'expired'}
