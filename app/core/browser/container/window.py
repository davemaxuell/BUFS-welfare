"""The private screen of a sign-in container and the one browser on it."""

import asyncio
import contextlib
import os
from abc import ABC, abstractmethod
from pathlib import Path
from urllib.parse import urlsplit

from playwright.async_api import Error, async_playwright

# The handover takes a few seconds, and the student sees nothing meanwhile. After this long it will not finish.
HANDOVER_SECONDS = 30
READ_MS = 15000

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


class SignInWindow(ABC):
	"""The student's browser until the sign-in is confirmed. A card decides which requests may leave it and when it is over."""

	def __init__(self, display=None):
		self.display = display or Display()
		self.driver = self.browser = self.context = self.page = self.api = self.site = None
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

	@abstractmethod
	async def _guard(self, route):
		"""Lets one request of the page go on, or stops it."""

	@abstractmethod
	def _navigated(self, frame):
		"""The page or a frame in it shows another address."""

	@abstractmethod
	async def _dialog(self, dialog):
		"""The page asks something in a box of its own."""

	async def prepare(self):
		"""Start the display and the browser with one empty page. The open() of each card goes on from there."""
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
