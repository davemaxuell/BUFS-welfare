"""The library's sign-in window against a practice library at the real host name. No real site can be reached.

Every request goes through a proxy on this computer that answers for the library over HTTPS and writes down what arrives.
So these tests show what left the browser, not what the guard meant to do.
"""

import asyncio
import json
import queue
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
import pytest_asyncio
from playwright.async_api import Error

from evaluation.fixtures.library import practice as fiction
from evaluation.fixtures.library.practice import PASSWORD, STUDENT, TOKEN, Practice
from my_library import demo, worker
from my_library import window as window_module
from my_library.site import ADDRESSES, SHELF
from my_library.window import COOKIE, FORM, HOME, SignIn

ARGS = ['--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1', '--disable-gpu']
API = '/pyxis-api'

# Every address in the tables of signed_in_actions.md that changes something, with the methods that the site gives it.
CHANGES = [
	*(
		f'{API}/1/api/{name}'
		for name in (
			# Loans
			'renew-charges/7',
			'renew-charges-all',
			# From a book's page
			'holds',
			'holds/7',
			'ccl-requests',
			'ccl-requests/7',
			'fcl-requests',
			'ibl-requests',
			'recalls',
			'reservation-requests',
			'absent-book-reports',
			'pdl-requests',
			'send-messages/item-locations',
			# Forms with their own pages
			'acq-requests',
			'dds-requests',
			'ill-requests',
			'keris/wdds-requests',
			'keris/will-requests',
			# Seats
			'seat-charges',
			'seat-charges/7',
			'seat-renewed-charges',
			'seat-discharges',
			'favorite-seats',
			# Study rooms and carrels
			'room-charges',
			'room-charges/7',
			'room-charges/7/checkin',
			'room-renewed-charges',
			'return-room-charges/7',
			'rooms/7/check-arrival',
			'locker-charges',
			# Courses, notices and settings
			'education-courses/7/registrations',
			'change-notice-status/7,8',
			'my-notices/7,8',
			'patron-reject-message-types',
			# Likes, reviews, collections and questions
			'biblio-likes',
			'reviews',
			'patron-collections',
			'bulletins',
			# The account
			'my-info',
			'change-password',
			'withdrawal',
			'update-active-patron-type/7',
		)
	),
	f'{API}/1/homepage-access-log',
	f'{API}/api/logout',
	f'{API}/api/validate',
	f'{API}/api/privacy-policy-agree?agreementNote=x',
	f'{API}/api/device-register',
	f'{API}/api/delete-push-token',
]
# The sign-in, in every way that is not exactly the sign-in.
NEARLY = [
	('POST', f'{API}/api/login?_method=delete'),
	('POST', f'{API}/api/login?'),
	('POST', f'{API}/api/login/'),
	('POST', f'{API}/api/login;a=b'),
	('POST', f'{API}/API/login'),
	('POST', f'/{API}/api/login'),
	('POST', f'{API}/api%2Flogin'),
	('PUT', f'{API}/api/login'),
	('DELETE', f'{API}/api/login'),
]
RISKY = [
	'/er-sso?vendor=somebody',
	'/ER-SSO?vendor=somebody',
	'//er-sso',
	'/%65r-sso',
	'/%2565r-sso',
	'/er-sso;a=b',
	'/assets/..%2fer-sso',
	'/assets/..%5Cer-sso',
	'/proxy-link?url=https://elsewhere.test/',
	f'{API}/proxy-redirect?returnUrl=https://elsewhere.test/&at={TOKEN}',
	f'{API}/1/proxy-redirect?returnUrl=https://elsewhere.test/&at={TOKEN}',
	f'/sso/{TOKEN}',
	f'/SSO/{TOKEN}',
	f'{API}/1/api/my-notices/7',
	f'{API}/1/api/my-notices/7/',
	f'{API}/1/api//my-notices//7',
	f'{API}/1/api/My-Notices/7',
	f'{API}/1/api/my-notices%2F7',
	f'{API}/1/api/holds/7?_method=delete',
	f'{API}/1/api/holds/7?a=b&%5Fmethod=delete',
	f'{API}/1/api/holds/7?_METHOD=DELETE',
]
SAFE = [
	'/assets/fonts/NotoSans-Regular.woff2',
	'/login?returnUrl=%2Fmylibrary%2Fcharge%2Fcharges',
	f'{API}/1/api/my-notices?offset=0&max=10',
	f'{API}/1/api/holds?offset=0&max=10&isExpired=false',
	f'{API}/1/patrons/7/secondary-authentication?sendMethod=SMS',
]


@pytest.fixture(scope='module')
def certificate(tmp_path_factory):
	return str(write_certificate(tmp_path_factory.mktemp('library') / 'practice.pem'))


def write_certificate(path: Path) -> Path:
	x509 = pytest.importorskip('cryptography.x509')
	from cryptography.hazmat.primitives import hashes, serialization
	from cryptography.hazmat.primitives.asymmetric import ec

	key = ec.generate_private_key(ec.SECP256R1())
	name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, fiction.HOST)])
	now = datetime.now(timezone.utc)
	made = (
		x509.CertificateBuilder(
			name, name, key.public_key(), x509.random_serial_number(), now - timedelta(days=1), now + timedelta(days=2)
		)
		.add_extension(x509.SubjectAlternativeName([x509.DNSName(fiction.HOST)]), critical=False)
		.sign(key, hashes.SHA256())
	)
	held = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
	path.write_bytes(held + made.public_bytes(serialization.Encoding.PEM))
	return path


@pytest.fixture
def library(certificate):
	practice = Practice(certificate, demo.answers())
	yield practice
	practice.close()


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
	def __init__(self, practice):
		super().__init__(display=Screen())
		self.practice = practice
		practice.watch = lambda: self.display.alive

	async def launch(self, driver):
		browser = await driver.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True, args=ARGS)
		return fiction.led(browser, self.practice)

	async def connect(self, state):
		self.state = state
		return await self.driver.request.new_context(storage_state=state, **fiction.through(self.practice))


@pytest_asyncio.fixture
async def window(library):
	window = Window(library)
	try:
		yield window
	finally:
		await window.close()


async def sign_in(page, password=PASSWORD, code=''):
	await page.fill('[name=id]', 'fictional-id')
	await page.fill('[name=pw]', password)
	if code:
		await page.fill('[name=code]', code)
	async with page.expect_response('**/api/login'):
		await page.get_by_role('button', name='로그인').click()


async def go_home(page):
	"""Signs in and waits until the page behind the sign-in is drawn."""
	async with page.expect_response('**/my-activity-count?activity='):
		await sign_in(page)


async def verified(window) -> bool:
	"""Asks again and again, as the card does."""
	for _ in range(40):
		if await window.verify() or window.failure:
			break
		await asyncio.sleep(0.05)
	return window.site is not None


@pytest.mark.asyncio
async def test_a_wrong_password_keeps_the_form_open(window, library):
	await window.open()
	assert window.page.url == FORM and window.display.alive
	await sign_in(window.page, 'wrong')
	await window.page.get_by_text('확인해 주세요.').wait_for()
	assert not await window.verify(refresh=True)
	assert window.display.alive and not window.failure and window.site is None
	await sign_in(window.page)
	assert await verified(window)


@pytest.mark.asyncio
async def test_a_second_check_stays_usable(window, library):
	library.second = True
	await window.open()
	await sign_in(window.page)
	await window.page.locator('[name=code]').wait_for()
	assert window.display.alive and not await window.verify()
	await sign_in(window.page, code=fiction.CODE)
	assert await verified(window)


@pytest.mark.asyncio
async def test_signing_in_closes_the_browser_and_leaves_only_reads_with_the_token(window, library):
	await window.open()
	browser = window.browser
	await sign_in(window.page)
	assert await verified(window)
	assert not browser.is_connected() and not window.display.running and window.page is None
	library.seen.clear()
	shelf = await window.site.shelf()
	assert [loan.title for loan in shelf.loans.rows] == ['등대지기의 한국어 수업', '항구 도시를 걷는 법', '바다를 건넌 낱말들']
	assert shelf.loans.whole and shelf.holds.whole and shelf.blocks.whole
	assert sorted(library.seen) == sorted(('GET', ADDRESSES[name]) for name in SHELF)
	library.seen.clear()
	rooms = await window.site.rooms(datetime.now(demo.KST).date())
	assert len(rooms.rows) == 5 and rooms.whole and rooms.mine.rows and rooms.missed.count == 1
	day = ADDRESSES['rooms'].format(day=rooms.day.isoformat())
	assert sorted(library.seen) == sorted(('GET', address) for address in (*(ADDRESSES[n] for n in ('days', 'mine', 'missed')), day))
	assert COOKIE not in str(window.state)


@pytest.mark.asyncio
async def test_the_picture_is_cut_before_the_page_behind_the_sign_in_is_drawn(window, library):
	await window.open()
	assert window.display.alive
	await go_home(window.page)
	# The practice page asks for these right after it has drawn the student's name, first on the form and then at home.
	drawn = [shown for _, address, shown in library.watched if address.endswith(('/greeted', '?activity='))]
	assert drawn == [False, False]
	assert [shown for _, address, shown in library.watched if address.endswith('/api/login')] == [True]


@pytest.mark.asyncio
async def test_the_picture_is_cut_by_the_cookie_alone_and_by_the_address_alone(window, library):
	await window.open()
	await window.context.add_cookies([{'name': COOKIE, 'value': '%7B%22accessToken%22%3A%22odd%22%7D', 'url': HOME}])
	assert not await window.verify() and not window.display.alive and not window.failure
	await window.context.clear_cookies()
	window.left_form = 0.0
	await window.display.show()
	await window.page.evaluate("history.pushState({}, '', '/find-userid')")
	await window.page.wait_for_url('**/find-userid')
	assert not window.display.alive and window.failure == 'unfinished'


@pytest.mark.asyncio
@pytest.mark.parametrize('wants', ['agreement', 'new password'])
async def test_a_step_that_only_the_library_can_take_ends_the_sign_in(window, library, wants):
	library.agreed, library.expired = wants != 'agreement', wants == 'new password'
	await window.open()
	await sign_in(window.page)
	assert not await verified(window)
	assert window.failure == 'unfinished' and not window.display.alive


@pytest.mark.asyncio
async def test_leaving_the_form_without_signing_in_is_not_a_sign_in(window):
	await window.open()
	await window.page.evaluate("go('/')")
	assert not await verified(window)
	assert window.failure == 'unconfirmed' and not window.display.alive


@pytest.mark.asyncio
async def test_a_token_that_the_library_does_not_take_is_reported_in_the_end(window, library, monkeypatch):
	library.honours = False
	await window.open()
	await go_home(window.page)
	assert not await window.verify() and not window.failure
	monkeypatch.setattr(window_module, 'HANDOVER_SECONDS', 0)
	assert not await window.verify()
	assert window.failure == 'unconfirmed'


@pytest.mark.asyncio
async def test_a_third_host_ends_the_session(window, library):
	await window.open()
	await window.page.evaluate("location.href = 'https://elsewhere.test/'")
	assert not await verified(window)
	assert window.failure == 'unconfirmed' and not window.display.alive
	assert not [address for _, address in library.seen if 'elsewhere' in address]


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


SEND = """requests => Promise.all(requests.map(([method, url]) =>
	fetch(url, {method, redirect: 'manual'}).then(() => null, () => method + ' ' + url)))"""


async def attempt(page, requests) -> list[bool]:
	"""Sends each request from the page and tells which ones the browser stopped."""
	return [bool(stopped) for stopped in await page.evaluate(SEND, [[method, HOME + address] for method, address in requests])]


def tries(address):
	mark = '&' if '?' in address else '?'
	hidden = [f'{address}{mark}_method={name}' for name in ('put', 'delete', 'PUT')]
	yield from ((method, address) for method in ('POST', 'PUT', 'DELETE', 'PATCH'))
	yield from ((method, url) for method in ('POST', 'GET') for url in hidden)


@pytest.mark.asyncio
@pytest.mark.parametrize('signed_in', [False, True], ids=['on the form', 'with the token'])
async def test_nothing_that_changes_something_reaches_the_library(window, library, signed_in):
	await window.open()
	if signed_in:
		await go_home(window.page)
	library.seen.clear()
	changes = [request for address in CHANGES for request in tries(address)]
	assert len(CHANGES) == 48
	assert all(await attempt(window.page, changes + NEARLY))
	assert library.seen == []
	# The same instrument sees a request that may pass.
	assert not any(await attempt(window.page, [('GET', f'{API}/1/api/holds?offset=0')]))
	assert library.seen == [('GET', f'{API}/1/api/holds?offset=0')]


@pytest.mark.asyncio
async def test_risky_reads_are_stopped_and_plain_reads_pass(window, library):
	await window.open()
	library.seen.clear()
	assert all(await attempt(window.page, [(method, address) for address in RISKY for method in ('GET', 'HEAD')]))
	assert library.seen == []
	assert not any(await attempt(window.page, [('GET', address) for address in SAFE]))
	assert sorted(library.seen) == sorted(('GET', address) for address in SAFE)


OTHER_WAYS = """async ([change, risky]) => {
	navigator.sendBeacon(change, 'x');
	const frame = Object.assign(document.createElement('iframe'), {name: 'inside'});
	document.body.append(frame);
	for (const [method, action] of [['post', change], ['get', risky]]) {
		const form = Object.assign(document.createElement('form'), {method, action, target: 'inside'});
		document.body.append(form);
		form.submit();
		await new Promise((done) => setTimeout(done, 200));
	}
	document.body.append(Object.assign(new Image(), {src: risky}));
	window.open(risky);
	fetch(change, {method: 'POST', keepalive: true}).catch(() => {});
	fetch(change, {method: 'POST', mode: 'no-cors'}).catch(() => {});
	const code = `fetch('${change}', {method: 'POST'}).catch(() => {}); fetch('${risky}').catch(() => {})`;
	new Worker(URL.createObjectURL(new Blob([code])));
	try { new WebSocket(change.replace('https', 'wss')) } catch {}
	try { new WebSocket('wss://elsewhere.test/') } catch {}
	fetch('https://elsewhere.test/', {mode: 'no-cors'}).catch(() => {});
	fetch('https://library.bufs.ac.kr.elsewhere.test/').catch(() => {});
	fetch('https://library.bufs.ac.kr:8443/').catch(() => {});
	fetch('http://library.bufs.ac.kr/').catch(() => {});
	await new Promise((done) => setTimeout(done, 1200));
}"""


@pytest.mark.asyncio
async def test_other_ways_to_send_are_stopped_too(window, library):
	await window.open()
	library.seen.clear()
	await window.page.evaluate(OTHER_WAYS, [f'{HOME}{API}/1/api/renew-charges/7', f'{HOME}/sso/{TOKEN}'])
	assert library.seen == []
	assert window.context.pages == [window.page]


@pytest.mark.asyncio
async def test_a_page_without_a_sign_in_form_does_not_open(window, library, monkeypatch):
	monkeypatch.setattr(fiction, 'PAGE', '<p>Too many requests</p>')
	monkeypatch.setattr(window_module, 'FORM_MS', 1000)
	with pytest.raises(Error):
		await window.open()
	assert not window.display.alive


@pytest.mark.asyncio
async def test_a_failed_read_never_says_the_token(window, library):
	await window.open()
	await sign_in(window.page)
	assert await verified(window)
	library.close()
	with pytest.raises(OSError) as failed:
		await window.get(ADDRESSES['loans'])
	assert TOKEN not in repr(failed.value) and failed.value.__cause__ is None


class Pipe:
	"""The worker's stdin and stdout."""

	def __init__(self):
		self.requests, self.replies, self.said = queue.Queue(), queue.Queue(), []

	def readline(self, _limit):
		try:
			return self.requests.get(timeout=30)
		except queue.Empty:
			return b''

	def write(self, data):
		self.said.append(data.decode())
		self.replies.put(data)

	def flush(self):
		pass

	def send(self, op):
		self.requests.put(json.dumps({'op': op, 'report': ''}).encode() + b'\n')

	async def ask(self, op):
		self.send(op)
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
async def test_the_worker_reads_nothing_before_verify(running, window, library):
	pipe, task = running
	assert await pipe.ask('open') == {'state': 'waiting'}
	pipe.send('shelf')
	await task
	assert pipe.replies.empty() and window.driver is None
	assert not [address for _, address in library.seen if '/1/api/' in address]


@pytest.mark.asyncio
async def test_no_reply_of_the_worker_says_who_the_student_is_or_holds_the_token(running, window, library, capfd):
	pipe, _ = running
	assert await pipe.ask('open') == {'state': 'waiting'}
	await sign_in(window.page)
	while (reply := await pipe.ask('recheck')) == {'state': 'waiting'}:  # noqa: ASYNC110
		await asyncio.sleep(0.05)
	assert reply == {'state': 'verified'}
	# The library's answer names the student and the book's barcode. Neither may leave.
	for row in library.answers[ADDRESSES['loans']]['data']['list']:
		row['patron'] = {'name': STUDENT, 'memberNo': fiction.NUMBER}
	reply = await pipe.ask('shelf')
	assert reply['state'] == 'shelf' and len(reply['shelf']['loans']['rows']) == 3
	library.answers.clear()
	library.honours = False
	assert await pipe.ask('shelf') == {'state': 'signed_out'}
	library.close()
	assert await pipe.ask('shelf') == {'state': 'unread'}
	said = ''.join(pipe.said) + ''.join(capfd.readouterr())
	assert not re.search('|'.join((STUDENT, fiction.NUMBER, TOKEN, PASSWORD, 'DEMO1', 'http')), said)


@pytest.mark.asyncio
async def test_the_worker_names_the_step_that_the_library_wants(running, window, library):
	library.agreed = False
	pipe, _ = running
	assert await pipe.ask('open') == {'state': 'waiting'}
	await sign_in(window.page)
	await window.page.wait_for_url('**/privacy-policy-agreement')
	assert await pipe.ask('verify') == {'state': 'unfinished'}
	assert STUDENT not in ''.join(pipe.said)
