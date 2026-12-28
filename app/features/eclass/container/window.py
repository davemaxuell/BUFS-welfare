"""The student's own sign-in to e-Class in a disposable container. The browser is gone before anything is read."""

import asyncio
import contextlib
import json
import os
import re
import time
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit, urlunsplit

from playwright.async_api import Error, async_playwright

from .inside import Inside
from .site import Answer

# The host alone tells whether the student is still signing in.
SIGN_IN = 'eclass.bufs.ac.kr'
CANVAS = 'canvas.bufs.ac.kr'
HOME = f'https://{CANVAS}/'
FORM = f'https://{SIGN_IN}/xn-sso/login.php'
CANVAS_FORM = '/login/canvas'
# e-Class may hand a signed-in student over to Canvas by form. These addresses only sign in.
HANDOVER = re.compile(rf'/learningx/login(?:/\w+)?|{CANVAS_FORM}')
# The handover takes a few seconds, and the student sees nothing meanwhile. After this long it will not finish.
HANDOVER_SECONDS = 30
READ_MS = 15000
FILE_MS = 30000
# e-Class hands a file on to the place that holds it.
REDIRECTS = 3
# The one kind of page on Canvas that a file may be handed on to.
CANVAS_FILE = re.compile(r'/(?:(?:courses|groups|users)/[0-9]+/)?files/[0-9]+(?:/download)?')
HOSTED_FILE = re.compile(r'/(?:(?:courses|groups|users)/[0-9~]+/)?files/[0-9~]+(?:/.*)?')

# The part of a Link header that leads to the next page of a list.
NEXT = re.compile(r'<([^<>]*)>\s*;\s*rel="?next\b')

# No published port. Only docker exec can attach. Never enable the clipboard.
VIEWER = (
	'x11vnc',
	'-norc',
	'-display',
	':71',
	'-localhost',
	'-listen',
	'127.0.0.1',
	'-no6',
	'-rfbport',
	'5900',
	'-nopw',
	'-forever',
	'-noshared',
	'-noclipboard',
	'-nosetclipboard',
	'-noprimary',
	'-nosetprimary',
	# noVNC already sends the character the student typed. Lock state stays local, so X11 does not invert case.
	'-skip_lockkeys',
	'-noxdamage',
	'-quiet',
	'-clip',
	'758x608+0+88',
	'-buttonmap',
	'23-11',
	'-remap',
	','.join(
		f'{key}-VoidSymbol'
		for key in (
			'Control_L',
			'Control_R',
			'Alt_L',
			'Alt_R',
			'Super_L',
			'Super_R',
			'Meta_L',
			'Meta_R',
			'F12',
			'F10',
			'Menu',
		)
	),
)


def host(url: str) -> str:
	parts = urlsplit(url)
	return parts.netloc if parts.scheme == 'https' else ''


def onward(url: str, location: str) -> str:
	"""Where a redirect of a file leads. Empty when it must not be followed."""
	parts = urlsplit(urljoin(url, location))
	name = (parts.hostname or '').rstrip('.')
	# Reading a document on the video server while signed in can count as attendance.
	if parts.scheme != 'https' or name in ('', 'commons.bufs.ac.kr'):
		return ''
	if name == CANVAS and not CANVAS_FILE.fullmatch(parts.path):
		return ''
	# Canvas can have a host of its own for files, and drops the option on the way there. Without it, the file counts as viewed.
	if HOSTED_FILE.fullmatch(parts.path) and 'preview=1' not in parts.query.split('&'):
		parts = parts._replace(query='&'.join(filter(None, [parts.query, 'preview=1'])))
	return urlunsplit(parts)


def following(link: str) -> str:
	"""How e-Class calls the next page of a list. Only that name is taken from the header, never the address it stands in."""
	found = NEXT.search(link)
	return parse_qs(urlsplit(found[1]).query).get('page', [''])[0] if found else ''


async def start(*args):
	return await asyncio.create_subprocess_exec(
		*args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
	)


async def stop(process):
	if process and process.returncode is None:
		with contextlib.suppress(ProcessLookupError):
			process.kill()
		await process.wait()


async def ready(process, check, seconds: float):
	async with asyncio.timeout(seconds):
		while not check():
			if process.returncode is not None:
				raise RuntimeError('Display unavailable')
			await asyncio.sleep(0.05)


def listening() -> bool:
	"""Whether the viewer waits on 127.0.0.1:5900. Read from the kernel, because connecting would count as a viewer."""
	rows = (line.split() for line in Path('/proc/net/tcp').read_text().splitlines()[1:])
	return any(row[1] == '0100007F:170C' and row[3] == '0A' for row in rows)


class Display:
	"""The private X screen of the container and its one viewer."""

	def __init__(self):
		self.screen = self.viewer = None

	@property
	def alive(self) -> bool:
		return self.viewer is not None and self.viewer.returncode is None

	async def start(self):
		os.umask(0o077)
		Path('/tmp/profile').mkdir(mode=0o700, exist_ok=True)
		self.screen = await start('Xvfb', ':71', '-screen', '0', '760x700x24', '-nolisten', 'tcp', '-noreset')
		await ready(self.screen, Path('/tmp/.X11-unix/X71').exists, 5)

	async def show(self):
		self.viewer = await start(*VIEWER)
		await ready(self.viewer, listening, 6)

	def cut(self):
		"""Stop showing the screen at once. It cannot wait, so close() collects the process."""
		if self.alive:
			with contextlib.suppress(ProcessLookupError):
				self.viewer.kill()

	async def close(self):
		await stop(self.viewer)
		await stop(self.screen)


class SignIn:
	"""One student. The browser lasts until the sign-in is confirmed, then only GET requests with its cookies remain."""

	def __init__(self, display=None):
		self.display = display or Display()
		self.driver = self.browser = self.context = self.page = self.api = self.site = self.going = None
		self.token = self.failure = ''
		self.left_form = 0.0

	async def launch(self, driver):
		return await driver.chromium.launch(
			executable_path='/usr/bin/chromium',
			headless=False,  # Visible only inside this disposable display.
			chromium_sandbox=True,
			args=[
				'--kiosk',
				'--window-position=0,0',
				'--window-size=760,700',
				'--disable-extensions',
				'--disable-sync',
				'--disable-save-password-bubble',
				'--disable-session-crashed-bubble',
				'--disable-gpu',
			],
			timeout=25000,
		)

	async def connect(self, state):
		"""The requests that outlive the browser."""
		return await self.driver.request.new_context(storage_state=state)

	async def open(self):
		self.driver = await async_playwright().start()
		await self.display.start()
		self.browser = await self.launch(self.driver)
		self.context = await self.browser.new_context(
			accept_downloads=False, service_workers='block', locale='ko-KR', no_viewport=True
		)
		await self.context.route('**/*', self._guard)
		await self.context.route_web_socket('**/*', lambda ws: ws.close())
		self.page = await self.context.new_page()
		self.context.on('page', lambda tab: tab.close())
		self.page.on('framenavigated', self._navigated)
		self.page.on('dialog', self._dialog)
		await self.page.goto(HOME, wait_until='commit', timeout=20000)
		# Signed out, e-Class sends the visitor to its sign-in page. A password must not be typed anywhere else.
		await self.page.wait_for_url(lambda url: host(url) == SIGN_IN, wait_until='domcontentloaded', timeout=10000)
		# The way here can lead over a Canvas page, and that is not the handover yet.
		self.left_form = 0.0
		await self.display.show()

	async def _guard(self, route):
		request = route.request
		where, path = host(request.url), urlsplit(request.url).path
		reads = request.method in ('GET', 'HEAD')
		if where == CANVAS and path == CANVAS_FORM and reads and self.page.url.split('?')[0] == FORM:
			# The general sign-in button leads to Canvas's own form, for accounts that are not students'. This keeps the page.
			# Asking the page itself is no option here, because its answer would wait for this very request.
			await route.abort('aborted')
		elif where == SIGN_IN or (where == CANVAS and (reads or HANDOVER.fullmatch(path))):
			await route.fallback()
		else:
			await route.abort()

	def _navigated(self, frame):
		if frame.parent_frame:
			return
		if host(frame.url) != SIGN_IN:
			# Nothing after the sign-in form is ever displayed.
			self.display.cut()
			self.left_form = self.left_form or time.monotonic()
			if host(frame.url) != CANVAS:
				self.failure = 'unconfirmed'
		elif urlsplit(frame.url).path == '/':
			# The general sign-in ends on e-Class itself. HOME leads on to canvas, or back to the form.
			self.going = asyncio.create_task(self._go_home(frame.page))

	async def _go_home(self, page):
		with contextlib.suppress(Error):
			await page.goto(HOME, wait_until='commit')

	async def _dialog(self, dialog):
		"""On the sign-in page the dialog stays open for the student to answer. Its message is never read."""
		if host(self.page.url) != SIGN_IN:
			await dialog.dismiss()

	async def verify(self, *, refresh=False) -> bool:
		"""True once the student is signed in and the browser is gone. A retry needs nothing extra, so refresh is unused."""
		if self.site:
			return True
		if self.failure or not self.page:
			return False
		if host(self.page.url) == SIGN_IN:
			if not self.display.alive or self.page.is_closed():
				self.failure = 'browser_error'
			return False
		self.display.cut()
		if await self._signed_in():
			await self._close_browser()
			return True
		if self.left_form and time.monotonic() - self.left_form > HANDOVER_SECONDS:
			self.failure = 'unconfirmed'
		return False

	async def _signed_in(self) -> bool:
		"""Whether e-Class answers with these cookies. A redirect can still be under way, so a no is not yet a failure."""
		tokens = [cookie['value'] for cookie in await self.context.cookies(HOME) if cookie['name'] == 'xn_api_token']
		if not tokens:
			return False
		self.token = tokens[0]
		self.api = await self.connect(await self.context.storage_state())
		site = Inside(self.get, self.fetch)
		with contextlib.suppress(OSError):
			if await site.signed_in():
				self.site = site
				return True
		await self.api.dispose()
		return False

	async def get(self, path: str) -> Answer:
		"""One read as the student. A redirect is never followed, so a lost session cannot lead to the sign-in page."""
		# The LearningX addresses take the token as a header. The cookie alone is not enough.
		headers = {'Authorization': f'Bearer {self.token}'} if path.startswith('/learningx/') else {}
		try:
			response = await self.api.get(HOME + path.lstrip('/'), headers=headers, max_redirects=0, timeout=READ_MS)
			body = await response.body()
			await response.dispose()
		except Error:
			# The driver's message holds the address, so it does not travel further.
			raise OSError('e-Class did not answer.') from None
		try:
			# Canvas starts its JSON with a guard against script inclusion.
			held = json.loads(body.removeprefix(b'while(1);'))
		except ValueError:
			return Answer(response.status, None)
		return Answer(response.status, held, following(response.headers.get('link', '')))

	async def fetch(self, path: str) -> tuple[int, bytes]:
		"""The bytes of one file as the student. Each redirect is looked at before it is followed.

		No token goes along, and the driver sends a cookie only to the host it belongs to.
		"""
		url, status = HOME + path.lstrip('/'), 0
		try:
			for _ in range(REDIRECTS + 1):
				response = await self.api.get(url, headers={}, max_redirects=0, timeout=FILE_MS)
				status = response.status
				moved = response.headers.get('location', '') if status in (301, 302, 303, 307, 308) else ''
				body = b'' if moved else await response.body()
				await response.dispose()
				if not moved:
					return status, body
				url = onward(url, moved)
				if not url:
					break
		except (Error, ValueError):
			# The driver's message holds the address, so it does not travel further.
			raise OSError('e-Class did not give the file.') from None
		return status, b''

	async def _close_browser(self):
		for part in (self.page, self.context, self.browser):
			if part:
				with contextlib.suppress(Error):
					await part.close()
		self.page = self.context = self.browser = None
		await self.display.close()

	async def close(self):
		self.site = None
		if self.api:
			with contextlib.suppress(Error):
				await self.api.dispose()
			self.api = None
		await self._close_browser()
		if self.driver:
			await self.driver.stop()
			self.driver = None
