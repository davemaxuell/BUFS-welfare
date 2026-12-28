"Reliable handoff between the student display and the read-only portal reader."

import asyncio
import contextlib
import os
import sys
from pathlib import Path

from . import screen
from .hatch import Hatch
from .window import DESKTOP_VIEWPORT, PRINT_SERVICE, BrowserPortal, on_portal, trusted_origin

LOGIN = 'login.bufs.ac.kr'
# What the student sees while they sign in.
SIGN_IN = (758, 608)
# The browser's own bar above a page, and above a window that a page opened. It lies beyond the edge of the screen.
TOOLBAR, POPUP_BAR = 87, 35
# A window that a page opened leaves this much of the form in sight. A press there closes it.
UNCOVERED, POPUP_WIDTH = 56, 760
# Chromium makes no window smaller, and its message boxes are almost as wide.
NARROWEST = 500
# Nothing is read here. The page only moves.
IN_SIGHT = '() => { const el = document.activeElement; if (el !== document.body) el?.scrollIntoViewIfNeeded(); }'
# Lies over the page while a window that it opened is in front. Without it, the press that brings the page back would
# also press whatever is under it, such as the button that sends a form.
BACK = '이전 화면으로 돌아가기 · Back to the page'
COVER = """words => new Promise(done => {
  if (document.querySelector('#bufs-cover')) return;
  const cover = document.createElement('div');
  cover.id = 'bufs-cover';
  cover.textContent = words;
  cover.style.cssText = 'position:fixed;inset:0;z-index:2147483647;display:flex;align-items:flex-end;justify-content:center;'
    + 'padding:0 0 12px;box-sizing:border-box;background:#203629b3;color:#fff;font:15px sans-serif;cursor:pointer';
  cover.onclick = event => { event.stopPropagation(); cover.remove(); done(); };
  document.documentElement.append(cover);
})"""
UNCOVER = "document.querySelectorAll('#bufs-cover').forEach(cover => cover.click())"


def picture(width, height):
	"""The size of the picture for the room the student has, and how often the page is zoomed in.

	A phone gets a page of about its own width. It is drawn a quarter larger, so that a message box still fits.
	"""
	if width >= NARROWEST:
		return width, height, 0
	wide = max(NARROWEST, round(width * 1.25))
	return wide, min(round(height * wide / width), screen.LARGEST[1]), 2


# The pointer is the one for text only over places that take text, not over plain words. A phone opens its keyboard by it.
POINTER = """() => {
	const style = new CSSStyleSheet();
	style.replaceSync(':root { cursor: default } [contenteditable] { cursor: text }');
	document.adoptedStyleSheets = [...document.adoptedStyleSheets, style];
}"""


def student_dialog(_dialog):
	"""Leave Chromium's native prompt on the private display for the student.

	Playwright dismisses alerts and declines confirmations when no listener
	is present. The student answers them directly in the headed browser.
	Never read the message, return a response, or send it to the chat.
	"""


async def start(*args):
	return await asyncio.create_subprocess_exec(
		*args, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL
	)


async def stop(process):
	if process is not None and process.returncode is None:
		with contextlib.suppress(ProcessLookupError):
			process.kill()
		await process.wait()


class UniversityPortal(BrowserPortal):
	"""One disposable Linux container, profile and virtual display per student."""

	def __init__(self):
		super().__init__()
		self.display = self.viewer = None
		self.zoomed = 0
		# The room that the picture was last made for, and the work of making it fit a new one.
		self.fitted = self.fitting = None
		self.handoff_ended = False
		self.hatch = Hatch(self)

	async def launch(self):
		os.umask(0o077)
		Path('/tmp/profile').mkdir(mode=0o700, exist_ok=True)
		self.display = await start(
			'Xvfb', ':71', '-screen', '0', '{}x{}x24'.format(*screen.LARGEST), '-nolisten', 'tcp', '-noreset'
		)
		async with asyncio.timeout(5):
			while not Path('/tmp/.X11-unix/X71').exists():
				if self.display.returncode is not None:
					raise RuntimeError('Display unavailable')
				await asyncio.sleep(0.05)
		self.browser = await self.driver.chromium.launch(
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
		self.context = await self.browser.new_context(
			# A download is dropped at once unless the student has the page. See BrowserPortal._downloaded.
			accept_downloads=True,
			service_workers='block',
			locale='ko-KR',
			no_viewport=True,
		)
		await self.hatch.open()

	async def prepare_context(self):
		# Restrict the handoff to the university, even if a link opens a new tab.
		async def university_only(route):
			request = route.request
			if request in self.cleared:
				return await route.fallback()
			if self.presenting and (on_portal(request.url) or request.url == PRINT_SERVICE):
				return await route.fallback()
			if not (on_portal(request.url) or trusted_origin(request.url, LOGIN)):
				return await route.abort()
			if self.handoff_ended and (not on_portal(request.url) or request.method not in ('GET', 'HEAD')):
				return await route.abort()
			return await route.fallback()

		await self.context.route('**/*', university_only)
		await self.context.route_web_socket('**/*', lambda ws: ws.close())
		self.context.on('page', self._new_tab)

	def _new_tab(self, page):
		if self.page is not None and not self.handoff_ended:
			asyncio.create_task(page.close())

	def _navigated(self, frame):
		super()._navigated(frame)
		if frame == self.page.main_frame and self.viewer and not trusted_origin(frame.url, LOGIN):
			# Cut off the display immediately, before inspecting any student records.
			self.page.remove_listener('dialog', student_dialog)
			if self.viewer.returncode is None:
				with contextlib.suppress(ProcessLookupError):
					self.viewer.kill()

	async def open(self):
		await super().open()
		if self.ended or not self.saw_login or not trusted_origin(self.page.url, LOGIN):
			raise RuntimeError('University sign-in unavailable')
		await self._frame(self.page, *SIGN_IN)
		# Keep this listener across retry pages and sign-in challenges.
		self.page.on('dialog', student_dialog)
		await self._show_display(lambda: trusted_origin(self.page.url, LOGIN))

	async def _show_display(self, wanted):
		# Its port is not published. Only the authenticated, tab-bound connection through docker exec can attach.
		# A new line per student's turn, so ending it ends everything that could still type or show.
		self.viewer = await start(sys.executable, '-m', 'app.features.student_portal.container.hands')
		async with asyncio.timeout(6):
			while True:
				if self.viewer.returncode is not None or not wanted():
					raise RuntimeError('Display unavailable')
				# Wait for LISTEN without connecting a second viewer.
				if any(
					line.split()[1:2] == ['0100007F:170C'] and line.split()[3] == '0A'
					for line in Path('/proc/net/tcp').read_text().splitlines()[1:]
				):
					return
				await asyncio.sleep(0.05)

	async def _bounds(self, page, *bounds):
		"""Move the window of a page. This never touches the page itself, so it also works while a message box is open."""
		session = await self.context.new_cdp_session(page)
		try:
			window = (await session.send('Browser.getWindowForTarget'))['windowId']
			if bounds:
				wanted = dict(zip(('left', 'top', 'width', 'height'), bounds, strict=True))
				await session.send('Browser.setWindowBounds', {'windowId': window, 'bounds': wanted})
			return window
		finally:
			await session.detach()

	async def _frame(self, page, width, height):
		"""Fill the whole screen with one page. The bar of the browser ends up above the upper edge."""
		await self._bounds(page, 0, -TOOLBAR, width, height + TOOLBAR)
		screen.resize(width, height)

	async def _zoom(self, steps):
		if steps != self.zoomed:
			await self.report.bring_to_front()
			screen.zoom(steps)
			self.zoomed = steps

	async def _arrange(self):
		width, height, steps = picture(*self.room)
		await self._frame(self.report, width, height)
		await self.report.set_viewport_size({'width': width, 'height': height})
		await self._zoom(steps)
		for window in self.popups:
			if not window.is_closed():
				await self._place(window)
				await window.bring_to_front()

	async def _place(self, window):
		width, height, _ = picture(*self.room)
		if await self._bounds(window) == await self._bounds(self.report):
			# It opened as a page of the same window, which already has the right size.
			return False
		wide = min(width, POPUP_WIDTH)
		await self._bounds(window, (width - wide) // 2, -POPUP_BAR, wide, height - UNCOVERED + POPUP_BAR)
		return True

	async def _attend(self, window):
		window.on('close', lambda _: asyncio.ensure_future(self._return()))
		if await self._place(window) and not window.is_closed():
			# One cover for all windows. A window can open another one, and a press on the cover leads back to the page.
			await self.report.evaluate(COVER, BACK)
			for opened in self.popups:
				await opened.close()

	async def _return(self):
		"""Go on where the closed window was opened. Nothing else gives that page the keyboard, and without it no calendar
		opens there."""
		with contextlib.suppress(Exception):
			if not self.presenting:
				return
			if left := [window for window in self.popups if not window.is_closed()]:
				return await left[-1].bring_to_front()
			await self.report.evaluate(UNCOVER)
			await self.report.bring_to_front()

	async def fit(self, width, height):
		self.room = (width, height)
		if not self.presenting:
			return
		if self.fitting is None or self.fitting.done():
			self.fitting = asyncio.create_task(self._catch_up())
		await asyncio.wait([self.fitting], timeout=2)

	async def _catch_up(self):
		"""Bring the picture to the latest size. Without it the student still has the picture as it was, so nothing here may
		end their session."""
		with contextlib.suppress(Exception):
			while self.presenting and self.fitted != self.room:
				if self.making and not self.making.done():
					# A document that is just being made keeps the size it was begun in.
					await asyncio.wait([self.making])
				for page in (self.report, *self.popups):
					if not page.is_closed():
						# A page answers this only while no message box is open. A window that changes under an open
						# box can move the buttons of that box out of the picture, so the size waits for the student.
						await page.evaluate('0')
				room, lower = self.room, self.room[1] < self.fitted[1]
				await self._arrange()
				self.fitted = room
				# The keyboard of a phone takes the lower part, often with the place in it that was just tapped.
				for frame in self.report.frames if lower else ():
					with contextlib.suppress(Exception):
						await frame.evaluate(IN_SIGHT)

	async def _reveal(self):
		from playwright.async_api import Error

		self.fitted = self.room
		await self._arrange()
		await self.report.bring_to_front()
		await self.report.add_init_script(f'({POINTER})()')
		for frame in self.report.frames:
			with contextlib.suppress(Error):
				await frame.evaluate(POINTER)
		await self._show_display(lambda: self.presenting)

	async def _conceal(self):
		await stop(self.viewer)
		if self.fitting:
			self.fitting.cancel()
			await asyncio.wait([self.fitting])
		if self.report and not self.report.is_closed():
			with contextlib.suppress(Exception):
				await self.report.evaluate(UNCOVER)
			await self._zoom(0)
			await self.report.set_viewport_size(DESKTOP_VIEWPORT)

	async def verify(self, *, refresh=False):
		if self.ended or self.page.is_closed():
			self.failure = self.failure or 'unconfirmed'
			return False
		if trusted_origin(self.page.url, LOGIN):
			if self.viewer is None or self.viewer.returncode is not None:
				self.failure = 'browser_error'
			return False
		await stop(self.viewer)
		if not await super().verify(refresh=refresh):
			return False
		if not self.handoff_ended:
			self.handoff_ended = True
			await self.page.set_viewport_size(DESKTOP_VIEWPORT)
		return True

	async def close(self):
		await stop(self.viewer)
		try:
			await super().close()
		finally:
			await stop(self.display)
