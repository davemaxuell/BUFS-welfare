"""The reader of the portal in a window of the student's own Chrome, where no container can run or BUFS does not answer the server.

It is a program of its own beside the server, one for each visit, and takes the same commands as the reader in the container. Its
browser is the window that our extension lends. `app/extension/lend.js` decides what may happen there, and it lends the window only
once the student has signed in.
"""

import asyncio
import sys

from app.features.student_portal.container import worker
from app.features.student_portal.container.window import BrowserPortal, on_portal

# Runs before the scripts of a page. The reader needs the Korean words, so Chrome must not translate them. A page prints only while the
# student has it, and our extension leaves a note there for that long. The name of a file that the student picks is their own, and a
# page often shows it later.
OWN = """(() => {
  if (window.bufsPrints) return;
  window.bufsPrints = true;
  const { print } = window;
  window.print = () => {
    if (sessionStorage.getItem('bufsTheirs')) print.call(window);
  };
  addEventListener('DOMContentLoaded', () => {
    document.head?.append(Object.assign(document.createElement('meta'), { name: 'google', content: 'notranslate' }));
  });
  addEventListener('change', ({ target }) => {
    const names = [...target.files ?? []].map(file => file.name.replace(/\\.[^.]*$/, ''));
    if (names.length) window.bufsTyped?.(names);
  }, true);
})()"""
TRANSLATED = "() => document.documentElement.matches('.translated-ltr, .translated-rtl')"


class OwnWindow(BrowserPortal):
	"""The student sees this window all the time. While they have the page, everything in it works as in any other window."""

	def __init__(self, line: str):
		super().__init__()
		self.line = line
		# What we ask of our extension besides the protocol of the browser.
		self.visit = None

	async def launch(self):
		self.browser = await self.driver.chromium.connect_over_cdp(self.line)
		self.context = self.browser.contexts[0]
		self.visit = await self.browser.new_browser_cdp_session()
		self.visit.on('Lend.sent', self._left)

	async def prepare_context(self):
		async def portal_only(route):
			request = route.request
			looks = request.method in ('GET', 'HEAD') and on_portal(request.url)
			if self.presenting or looks or request in self.cleared:
				return await route.fallback()
			await route.abort()

		await self.context.route('**/*', portal_only)
		await self.context.add_init_script(OWN)

	async def open(self):
		from playwright.async_api import async_playwright

		self.driver = await async_playwright().start()
		await self.launch()
		self.context.set_default_timeout(5000)
		await self.prepare_context()
		# The window comes with the page on which the student has signed in.
		self.page = self.context.pages[0]
		self.page.on('framenavigated', self._navigated)
		self.page.on('popup', self._unasked)
		self.context.on('page', lambda page: page.on('framenavigated', self._other_navigation))
		if await self.page.evaluate(TRANSLATED):
			await self.page.reload(wait_until='domcontentloaded', timeout=20000)
		self.saw_login = self.returned = True

	def _watch_files(self, page):
		"""Their own Chrome picks a file and saves one. No file ever comes to this computer."""

	def _unasked(self, window):
		"""The portal's first page opens windows by itself, for example for news."""
		if not self.presenting:
			asyncio.ensure_future(window.close())

	def _left(self, words):
		"""The page has opened a window or saved a file. Its first request is on its way before anybody could see it."""
		if self.presenting:
			self.sent = True
			self.awaited.add(words['url'])

	async def _reveal(self):
		await self.report.bring_to_front()
		await self.visit.send('Lend.turn', {'theirs': True})

	async def _take_back(self):
		# From here on the page can send nothing any more, also while the last of it is still being looked after.
		await self.visit.send('Lend.turn', {'theirs': False})
		await super()._take_back()


if __name__ == '__main__':
	asyncio.run(worker.run(OwnWindow(sys.argv[1])))
