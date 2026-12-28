"""The student's own sign-in to the library in a disposable container. The browser is gone before anything is read.

The library signs a student in and changes their loans on one host. So this guard lets one single change through, the
sign-in itself, where e-Class's could trust the whole sign-in host.
"""

import contextlib
import json
import re
import time
from urllib.parse import unquote, urlsplit

from playwright.async_api import Error, async_playwright

from eclass.window import HANDOVER_SECONDS, READ_MS, host
from eclass.window import SignIn as Window

from .site import Site

LIBRARY = 'library.bufs.ac.kr'
HOME = f'https://{LIBRARY}'
FORM = f'{HOME}/login'
SIGN_IN = f'{HOME}/pyxis-api/api/login'
# The page keeps the access token here, together with the student's name and number.
COOKIE = 'PUFS_PYXIS3'
FORM_MS = 15000
# Reads that hand the token to somebody else, or sign the browser in with whatever token stands in the address.
HANDS_OVER = frozenset(('er-sso', 'proxy-link', 'proxy-redirect', 'sso'))


def harmless(url: str) -> bool:
	"""Whether a read may go out. An address is taken in its loosest reading, because a server may read it that way too."""
	parts = urlsplit(url)
	address = f'{parts.path}?{parts.query}'
	while (plain := unquote(address)) != address:
		address = plain
	address = address.casefold()
	steps = [step.split(';')[0] for step in re.split(r'[/\\]+', address.partition('?')[0]) if step not in ('', '.')]
	return (
		host(url) == LIBRARY
		# The browser has already followed these. One that is left was hidden from it.
		and '..' not in steps
		and HANDS_OVER.isdisjoint(steps)
		# The list of personal notices is a read. Opening one of them marks it as read.
		and 'my-notices' not in steps[:-1]
		# The site's way to send a change or a deletion under another name.
		and '_method' not in address
	)


class SignIn(Window):
	"""One student. The browser lasts until the sign-in is confirmed, then only GET requests with its token remain."""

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
		await self.page.goto(FORM, wait_until='commit', timeout=20000)
		# The page draws its form by script. Nothing is shown before the password field is there.
		await self.page.wait_for_selector('input[type=password]', timeout=FORM_MS)
		if self.left_form:
			raise RuntimeError('The library did not show its sign-in page.')
		await self.display.show()

	async def _guard(self, route):
		"""Decides every request of the page. A redirect that the library itself answers with is not asked about again."""
		request = route.request
		if request.method == 'POST' and request.url == SIGN_IN:
			await self._submit(route)
		elif request.method in ('GET', 'HEAD') and harmless(request.url):
			await route.fallback()
		else:
			await route.abort()

	async def _submit(self, route):
		"""Send the sign-in and look at the answer first. The picture is gone before the page learns the student's name."""
		with contextlib.suppress(Error):
			try:
				answer = await route.fetch(max_redirects=0, timeout=READ_MS)
				body = await answer.body()
			except Error:
				await route.abort()
				return
			# A wrong password and the question for a second check have codes of their own, and the student goes on.
			if b'"success.loggedIn"' in body:
				self._leave()
			await route.fulfill(response=answer)

	def _leave(self):
		self.display.cut()
		self.left_form = self.left_form or time.monotonic()

	def _navigated(self, frame):
		"""Also called when the page changes its own address without loading anything."""
		if frame.parent_frame:
			return
		path = urlsplit(frame.url).path
		if host(frame.url) == LIBRARY and path == '/login':
			return
		self._leave()
		if host(frame.url) != LIBRARY:
			self.failure = 'unconfirmed'
		elif path != '/':
			# A finished sign-in leads to the home page. Anywhere else, such as the privacy agreement, the library wants
			# something that only the student can do on its own site.
			self.failure = 'unfinished'

	async def _dialog(self, dialog):
		"""On the sign-in page the dialog stays open for the student to answer. Its message is never read."""
		if self.left_form:
			await dialog.dismiss()

	async def verify(self, *, refresh=False) -> bool:
		"""True once the student is signed in and the browser is gone. A retry needs nothing extra, so refresh is unused."""
		if self.site:
			return True
		if self.failure or not self.page:
			return False
		if not self.left_form and (not self.display.alive or self.page.is_closed()):
			self.failure = 'browser_error'
			return False
		# In this order. The page writes the cookie before it goes home, so at home a missing token is missing for good.
		home = self.page.url.partition('?')[0] == f'{HOME}/'
		token = await self._token()
		if token:
			self._leave()
		if self.failure or not self.left_form:
			return False
		if home and token and await self._signed_in(token):
			await self._close_browser()
			return True
		if (home and not token) or time.monotonic() - self.left_form > HANDOVER_SECONDS:
			self.failure = 'unconfirmed'
		return False

	async def _token(self) -> str:
		"""The access token alone. The rest of the cookie is personal and is dropped right here."""
		for cookie in await self.context.cookies(HOME):
			if cookie['name'] == COOKIE:
				with contextlib.suppress(ValueError, KeyError, TypeError):
					return re.fullmatch(r'[\x21-\x7e]{1,4096}', json.loads(unquote(cookie['value']))['accessToken'])[0]
		return ''

	async def _signed_in(self, token: str) -> bool:
		"""Whether the library answers with this token. It can need a moment, so a no is not yet a failure."""
		self.token = token
		state = await self.context.storage_state()
		self.api = await self.connect(
			{'cookies': [cookie for cookie in state['cookies'] if cookie['name'] != COOKIE], 'origins': []}
		)
		site = Site(self.get)
		if await site.signed_in():
			self.site = site
			return True
		await self.api.dispose()
		return False

	async def get(self, path: str) -> tuple[int, object]:
		"""One read as the student. A redirect is never followed, so the token cannot be carried anywhere else."""
		try:
			response = await self.api.get(HOME + path, headers={'Pyxis-Auth-Token': self.token}, max_redirects=0, timeout=READ_MS)
			body = await response.body()
			await response.dispose()
		except Error:
			# The driver's message holds the token, so it does not travel further.
			raise OSError('The library did not answer.') from None
		try:
			return response.status, json.loads(body)
		except ValueError:
			return response.status, None
