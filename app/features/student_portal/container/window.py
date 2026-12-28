"""Browser owned by one web session. It shows pages and uses their controls. No model here."""

import asyncio
import contextlib
import io
import re
import shutil
import time
from collections import Counter
from dataclasses import dataclass
from datetime import date
from itertools import groupby
from pathlib import Path
from urllib.parse import urldefrag, urlsplit
from uuid import uuid4

from .boundary import valid_action
from .catalog import HOME, REPORTS, Access, page_at
from .handbook import BOOK, CREDIT_MATRIX
from .hatch import MAX_BYTES, MAX_PAPER
from .view import (
	BACK,
	ELSEWHERE,
	FIND,
	MORE,
	UNCHANGED,
	UNREAD_PRINT,
	WHOLE,
	as_form,
	compose,
	concealed,
	destination,
	entered,
	file_at,
	mask_lines,
	names_in,
	places,
	restricted,
	without_accounts,
)

# Closing the context clears the private session first. Chrome can take longer
# to exit on Windows, especially while releasing its temporary profile.
CLOSE_STEPS = (('context', 'close', 8), ('browser', 'close', 30), ('driver', 'stop', 20))
WORKER_EXIT_SECONDS = sum(seconds for _, _, seconds in CLOSE_STEPS) + 10


async def confirm_marker(probe):
	"""Only repeat the observation. Never replay sign-in, a menu choice or a model call."""
	for attempt in range(9):
		if attempt:
			await asyncio.sleep(0.2)
		state = await probe()
		if state != 'uncertain':
			return state
	return 'unconfirmed'


def trusted_origin(url: str, host: str) -> bool:
	try:
		parts = urlsplit(url)
		return parts.scheme == 'https' and parts.netloc == host
	except ValueError:
		return False


def on_portal(url: str) -> bool:
	return trusted_origin(url, 'm.bufs.ac.kr')


# These checks describe the authentication surface, not the student's wording or intent.
# Never read form values, identity labels, storage, page HTML or cookies.
DOM = Path(__file__).with_name('dom')


def _script(name: str) -> str:
	return (DOM / f'{name}.js').read_text(encoding='utf-8').strip()


def _reader(name: str) -> str:
	# Bind helpers in a single document. No injected globals or init
	# scripts that could persist into a sign-in page.
	return f'({_script(name)})(({_script("controls")})())'


AUTH_CONTROL = _reader('auth_control')
SESSION = f'({_script("session")})(({_script("controls")})(),{AUTH_CONTROL})'
MENU = _reader('menu')
DESTINATION = _script('destination')
TABLES = _reader('tables')
LOOK = _reader('look')
TYPED = _script('typed')
FILL = _reader('fill')
PRINTED = _reader('printed')
PAPER = _reader('paper')
PRINT = _script('print')
SIGNED_OUT = f'({_script("controls")})().signedOut()'
OWN = f'({_script("controls")})().own()'
DESKTOP_VIEWPORT = {'width': 1460, 'height': 990}
NAVIGATOR = f'({_script("navigation")})(({_script("controls")})(),{MENU},({DESTINATION}))'

# The university's print server. It lays out a document that a lookup already produced.
PRINT_SERVICE = 'https://rdserver.bufs.ac.kr:8443/ReportingServer/service'
MAX_SHEETS = 14
# The room for a form until the student's own window has said how much it has.
ROOM = (1200, 800)
PRINT_SECONDS = 40
# Printing itself has no limit in the browser, and the student is waiting.
PAPER_SECONDS = 45
# The longest page that a PDF can have, in the pixels of a screen.
MAX_LENGTH = 19000
SAME = '포털이 응답했지만 화면 내용은 그대로예요.'
LOADING = '아직 불러오는 중인 내용이 있어요.'
SHORTENED = '입력한 글이 그대로 들어가지 않았어요.'
SENDS = '이 칸을 채우면 페이지가 바로 전송돼서 원래대로 두었어요.'
NOT_TAKEN = '페이지가 이 내용을 받지 않아서 칸을 원래대로 두었어요.'
HELD = '이 버튼은 양식을 전송할 수 있어서 막았어요.'
UNSENT = '학생이 이 화면을 쓰는 동안 전송된 것이 없어요. 지금 화면에 적힌 내용은 아직 저장되거나 제출되지 않았어요.'
READER = {ELSEWHERE, UNCHANGED, UNREAD_PRINT, SAME, LOADING, SHORTENED, SENDS, NOT_TAKEN, HELD, UNSENT}
# What a page is made of. Without a query none of it can carry an answer.
LOOKS = ('image', 'font', 'stylesheet', 'media', 'script')
# A page can send itself a little after something was filled in. That long nothing may be sent by anyone.
CALM_SECONDS = 4

# Many pages save once more while they are closed, and closing one takes the gate away before that. So a page that the app
# closes does not hear of it. Its document is opened anew, which takes every listener away, also in a window or a frame that
# a page wrote itself. Where a document cannot be opened, the guard stops them, because it was there before them.
# A shared worker belongs to no page, so the gate would not see what it sends.
QUIET = '() => { window.bufsLeaving = true; document.open(); }'
GUARD = """for (const name of ['visibilitychange', 'pagehide', 'beforeunload', 'unload'])
  addEventListener(name, event => { if (window.bufsLeaving) event.stopImmediatePropagation(); }, true);
delete window.SharedWorker;"""

# Remembers how one place of a form was set, to put it back without telling the page.
UNDO = """el => {
  const all = el.type === 'radio' && el.name
    ? [...el.ownerDocument.querySelectorAll('input[type=radio]')].filter(r => r.name === el.name && r.form === el.form) : [el];
  const was = all.map(e => [e, e.checked, e.value ?? e.innerHTML, e.selectedIndex, e.selected]);
  // What a page lays over itself while it sends would stay there for good, because nothing was sent. A message that the student
  // can answer or close is something else, and the page may need the same one again.
  const covers = () => [...document.querySelectorAll('body *')].filter(e => {
    const at = e.getBoundingClientRect();
    return at.width >= innerWidth && at.height >= innerHeight && ['fixed', 'absolute'].includes(getComputedStyle(e).position) &&
      !e.querySelector('input,select,textarea,button,a,[role=button],[onclick]') && e.checkVisibility({ checkVisibilityCSS: true });
  });
  const before = covers();
  return () => {
    for (const e of covers()) if (!before.includes(e)) e.style.setProperty('display', 'none', 'important');
    for (const [e, checked, value, index, selected] of was) {
      if (e.matches('option')) e.selected = selected;
      else if (e.isContentEditable) e.innerHTML = value;
      else if (e.matches('select')) e.selectedIndex = index;
      else if (e.matches('[type=radio],[type=checkbox]')) e.checked = checked;
      else e.value = value;
    }
  };
}"""

# What stands in a place, whether it is a field or a rich text editor.
STANDS = 'el => el.value ?? el.innerText.normalize("NFC").replace(/\\s+/g, " ").trim()'
# A calendar, a clock and a slider take a value as a whole. Keys would move them.
KEYED = 'el => !el.matches("[type=date],[type=month],[type=time],[type=datetime-local],[type=range]")'
LEFT = """() => {
  const el = document.activeElement;
  el?.blur();
  return !!el?.matches('input,select,textarea,[contenteditable]');
}"""
# The longest one answer may take. Turning a calendar gives up by itself well before that.
ANSWER_SECONDS = 15


@dataclass(frozen=True, slots=True, repr=False)
class Wish:
	"""One request of the page for a file, made while the student has it."""

	number: int
	chooser: object
	message: dict


def _bound(papers: list[bytes]) -> bytes:
	"""One PDF out of the sheets of a document."""
	if len(papers) == 1:
		return papers[0]
	from pypdf import PdfWriter

	book, held = PdfWriter(), io.BytesIO()
	for paper in papers:
		book.append(io.BytesIO(paper))
	book.write(held)
	return held.getvalue()


async def _nobody(message, data=b''):
	"""Without a line to the student's page nothing is told and no file leaves."""


def _repeated(request) -> tuple[str, str]:
	"""An address as the page repeats it. Only its numbers may differ, such as the time."""
	return request.method, re.sub(r'\d+', '0', request.url)


def _inside(frame) -> list:
	"""Every frame in this one, the outer ones first."""
	return [each for child in frame.child_frames for each in (child, *_inside(child))]


class BrowserPortal:
	"""Launch only after consent. The application never attaches to a personal browser profile."""

	def __init__(self):
		self.driver = self.browser = self.context = self.page = self.report = self.marker = None
		self.names = set()
		# What the student typed on a page themselves, such as a bank account. It is hidden for the rest of the session.
		self.own = set()
		self.readable = ''
		self.watched = None
		self.guarded = False
		# Counts pages opened and replies received. It never starts over, so each number means one event.
		self.turn = 0
		self.frame = None
		self.failure = ''
		self.current_report = None
		# Whether the report is opened as a form, and whether that form is only searched for a question of the student.
		self.filling = self.searching = False
		self.saw_login = self.returned = self.ended = False
		# True while the student uses the open form themselves. What they opened meanwhile is closed afterwards.
		self.presenting = False
		self.room = ROOM
		self.boxes, self.popups = [], []
		# The line for the student's own files, the file that the page asks for, and the ones that were given.
		self.tell = _nobody
		self.wish, self.wishes = None, 0
		self.given = []
		self.giving = asyncio.Lock()
		# The paper that is being made, and whether a command of the agent is running.
		self.making = None
		self.acting = self.watching = False
		# What the portal said while the student had the page, when the page has moved on since then.
		self.heard = []
		self._clear_route()

	def _clear_route(self):
		self.trail = []
		self.snapshot = self.cursor = None
		self._forget_page()

	def _forget_page(self):
		self.report_url = None
		self.page_key = ''
		# True on a page the catalog does not list. Nobody reviewed it, so it is only read.
		self.inner = False
		self.behind = []
		self.part = 0
		self.words = ''
		# Lines of the document in the print viewer, and the digest of the viewer they came from.
		self.printed = []
		self.mark = None
		self.notices = []
		self.allow_post = False
		# Whether the page tried to send something that was not allowed.
		self.refused = False
		# What was filled in on this page, by place, and every text that was typed there.
		self.made = {}
		self.typed = set()
		self.made_at = float('-inf')
		# Whether nothing with values in it may leave the browser since the agent's last step, whether a press already
		# opened a form from this list, and whether the student led the page here.
		self.holding = self.turning = self.opened = self.adopted = False
		# Whether it is opened for the student alone, so that it may load whatever it wants to.
		self.theirs = False
		# Whether anything at all left it while the student had it.
		self.sent = False
		# How often the page asked for each address by itself before anything was pressed.
		self.rhythm = Counter()
		# Whether the page tried to send itself some time after something was filled in.
		self.restless = False
		self.cleared = set()
		self.pending = set()
		# The addresses that windows of the student's were opening with.
		self.awaited = set()
		# What the last press asked of the portal, and whether the portal has replied.
		self.asked = None
		self.replied = False
		self.sought = ''
		# The page as it was before that press, and whether its reply is still on the way.
		self.before = None
		self.late = False
		# The reply that each line first came with, and whether something was pressed since the last reply.
		self.entry = self.turn
		self.born = {}
		self.pressed = False

	def _navigated(self, frame):
		# Track only the top-level origin. Never inspect the login document.
		if frame != self.page.main_frame:
			return
		login = trusted_origin(frame.url, 'login.bufs.ac.kr')
		portal = on_portal(frame.url)
		if not (login or portal) or self.marker is not None:
			self.ended = True
			self.failure = 'signed_out' if login else 'unconfirmed'
		self.saw_login |= login
		self.returned = self.saw_login and portal and not self.ended

	def _other_navigation(self, frame):
		# Another login in this temporary profile cannot inherit an active grant.
		if self.marker is not None and frame.parent_frame is None and trusted_origin(frame.url, 'login.bufs.ac.kr'):
			self.ended = True
			self.failure = 'signed_out'

	async def prepare_context(self):
		# Subclasses install their isolated transport before any navigation.
		# The base reader can only run with an explicitly supplied transport.
		raise RuntimeError('Portal transport is unavailable.')

	async def launch(self):
		from playwright.async_api import Error

		for channel in (None, 'chrome', 'msedge'):
			try:
				self.browser = await self.driver.chromium.launch(
					channel=channel,
					headless=True,
					chromium_sandbox=True,
					args=['--disable-sync', '--disable-save-password-bubble', '--disable-extensions'],
					timeout=22000,
				)
				break
			except Error:
				continue
		if self.browser is None:
			raise RuntimeError('Headless Chromium is unavailable.')
		self.context = await self.browser.new_context(
			accept_downloads=False,
			service_workers='block',
			locale='ko-KR',
			viewport={'width': 1280, 'height': 900},
		)

	async def open(self):
		from playwright.async_api import TimeoutError as BrowserTimeout
		from playwright.async_api import async_playwright

		self.driver = await async_playwright().start()
		await self.launch()
		self.context.set_default_timeout(3000)
		await self.prepare_context()
		self.page = await self.context.new_page()
		self.page.on('framenavigated', self._navigated)
		self.context.on('page', lambda page: page.on('framenavigated', self._other_navigation))
		await self.page.goto(HOME, wait_until='domcontentloaded', timeout=20000)
		# Use the portal's own SSO entry point. Never build a login URL, inspect
		# the resulting form or submit a student's password through the worker.
		if on_portal(self.page.url):
			sign_in = self.page.get_by_role('button', name='통합로그인', exact=True)
			try:
				await sign_in.wait_for(state='visible', timeout=8000)
			except BrowserTimeout:
				pass
			else:
				if on_portal(self.page.url):
					await sign_in.click(timeout=12000)
					# SSO can begin after the click handler returns. Wait for the
					# origin change without ever repeating a sign-in action.
					with contextlib.suppress(BrowserTimeout):
						await self.page.wait_for_url(lambda url: not on_portal(url), wait_until='commit', timeout=5000)
		if not (on_portal(self.page.url) or trusted_origin(self.page.url, 'login.bufs.ac.kr')):
			raise RuntimeError('Unexpected sign-in destination.')

	async def verify(self, *, refresh=False) -> bool:
		if self.ended or not self.page or self.page.is_closed() or not on_portal(self.page.url):
			return False
		if not self.returned:
			if not refresh or not self.saw_login:
				return False
			# An explicit retry can recover a missed return event, never a
			# missing portal marker. Do not reload or script the sign-in site.
			self.returned = True
		if self.marker is not None:
			return await self.valid()
		# The top-level document can change between the origin check and a
		# frame operation. Treat navigation during SSO as still pending.
		from playwright.async_api import Error

		with contextlib.suppress(Error):
			if await self.page.locator('input[type=password]:visible').count():
				return False
			async for frame in self._frames(self.page):
				handle = await frame.evaluate_handle(f'() => {SESSION}')
				if await handle.evaluate('probe => typeof probe === "function"'):
					self.marker, self.frame = handle, frame
					return await self.valid()
				await handle.dispose()
		return False

	@staticmethod
	async def _frames(page):
		"""Ignore other origins and hidden or nested foreign documents, even on the portal."""
		if page.is_closed() or not on_portal(page.url):
			return
		for frame in page.frames:
			if not on_portal(frame.url):
				continue
			parent = frame.parent_frame
			if parent:
				if parent != page.main_frame:
					continue
				element = await frame.frame_element()
				try:
					if not await element.is_visible():
						continue
				finally:
					await element.dispose()
			yield frame

	async def probe(self) -> str:
		if not self.presenting:
			return await self._probe()
		try:
			async with asyncio.timeout(3):
				return await self._probe()
		except TimeoutError:
			# A message box can hold up every page until the student answers it. Nothing is read meanwhile.
			return 'verified'

	async def _probe(self) -> str:
		if self.failure:
			return self.failure
		if self.ended or not self.returned or self.marker is None or self.page.is_closed() or not on_portal(self.page.url):
			return 'unconfirmed'
		try:
			if await self.page.locator('input[type=password]:visible').count():
				return 'signed_out'
			if self.frame.is_detached() or not on_portal(self.frame.url):
				return 'unconfirmed'
			state = await self.marker.evaluate('probe => probe()')
			if self.ended or self.page.is_closed() or not self.returned:
				return 'unconfirmed'
			if state in ('verified', 'uncertain', 'unconfirmed', 'signed_out'):
				return state
		except Exception:
			return self.failure or 'browser_error'
		return 'unconfirmed'

	async def valid(self) -> bool:
		state = await confirm_marker(self.probe)
		if state != 'verified' and self.marker is not None:
			self.failure = state
			self.ended = True
		return state == 'verified'

	async def _target(self, key: str) -> str | None:
		report = REPORTS[key]
		if not report.readable:
			return None
		query = {'group': report.group, 'title': report.title}
		async for frame in self._frames(self.page):
			group = await frame.evaluate_handle(MENU + '.hoverTarget', query)
			if group.as_element() is not None:
				with contextlib.suppress(Exception):
					await group.as_element().hover(timeout=1200)
					# The portal can animate or lazily populate a submenu.
					shown = await frame.wait_for_function(MENU + '.report', arg=query, timeout=1200)
					await shown.dispose()
			await group.dispose()
			link = await frame.evaluate_handle(MENU + '.report', query)
			try:
				if link.as_element() is not None:
					# Leave script-backed report menus visible for the student to operate.
					if await link.as_element().is_visible():
						with contextlib.suppress(Exception):
							await link.as_element().hover(timeout=1200)
					href = await link.as_element().evaluate(DESTINATION)
					if href and on_portal(href):
						return href
			finally:
				await link.dispose()
		return None

	def _may_post(self, request, page) -> bool:
		"""One press may post back to its own page once. The print service then draws the result."""
		if page != self.report or request.redirected_from:
			return False
		if request.url == PRINT_SERVICE:
			# What the student may see, they may see as a printed document too.
			theirs = self.presenting or self.theirs
			return theirs or self._window() or not restricted(REPORTS[self.page_key], self.inner, self.filling)
		if (
			not self.allow_post
			or request.url != urldefrag(page.url).url
			or not on_portal(page.url)
			or request.frame != page.main_frame
		):
			return False
		self.allow_post = False
		return True

	async def _navigate(self, href: str, *, automated=False):
		from playwright.async_api import TimeoutError as BrowserTimeout

		# The student display has ended. Use the full portal layout for report controls.
		page = self.report = await self.context.new_page()
		await page.add_init_script(GUARD)
		if automated:
			await page.set_viewport_size(DESKTOP_VIEWPORT)
			self._watch(page)

		async def restrict(route):
			request = route.request
			if (self.presenting or self.theirs) and page == self.report and on_portal(request.url):
				self.cleared.add(request)
				return await route.fallback()
			if automated and request.method == 'POST' and self._may_post(request, page):
				self.cleared.add(request)
				return await route.fallback()
			read = request.method in ('GET', 'HEAD')
			# What the page repeats by itself, such as a sign of life, says nothing about the last step.
			telling = self.rhythm[_repeated(request)] < 2
			# A tab may load what it shows.
			loading = self.turning and read and request.resource_type != 'document'
			if self.holding and not loading and request.resource_type != 'font' and (not read or urlsplit(request.url).query):
				# A form can be sent with its answers in the address too, even in that of a picture or a script. Those are often
				# only the looks of the page, so they do not count as a try. The letters and icons of the page carry nothing.
				sending = not read or request.resource_type in ('document', 'xhr', 'fetch', 'eventsource')
				self.refused |= telling and sending
				return await route.abort('aborted')
			whole = automated and request.is_navigation_request() and request.frame == page.main_frame
			if whole and not (read and request.url == href):
				# Stay here, as if nothing was pressed. The caller decides whether that address may be opened.
				if read and page == self.report:
					self.sought = request.url
				self.refused |= not read
				await route.abort('aborted')
			elif not read and on_portal(request.url):
				self.refused |= telling
				await route.abort()
			elif not read or not on_portal(request.url) or request.redirected_from:
				await route.abort()
			elif (
				automated
				and request.resource_type == 'document'
				and page_at(urlsplit(request.url).path)
				and destination(request.url, href) is None
			):
				# Another page keeps its own access setting when it is drawn inside this one.
				await route.abort()
			else:
				await route.fallback()

		if automated and not self.guarded:
			self.guarded = True
			await self.context.route('**/*', self._other_window)
		await page.route('**/*', restrict)
		try:
			try:
				response = await page.goto(href, wait_until='domcontentloaded', timeout=12000)
			except BrowserTimeout:
				await self._close_report()
				return 408
			if not on_portal(page.url) or urldefrag(page.url).url != href:
				out = on_portal(page.url) and await page.evaluate(SIGNED_OUT)
				await self._close_report()
				return 401 if out else 0
			if response is None or response.status >= 400:
				await self._close_report()
				return response.status if response else 0
			if automated:
				return response.status
			# Wait for asynchronously rendered data without interacting with filters.
			with contextlib.suppress(Exception):
				await page.locator('table td:visible, [role=cell]:visible, [role=gridcell]:visible').first.wait_for(timeout=2500)
		finally:
			# Only the isolated transport remains active between observations.
			if not automated and not page.is_closed():
				await page.unroute('**/*', restrict)

	async def _other_window(self, route):
		"""A window that opens while the agent acts is only noted. It loads nothing, because it can carry a form too."""
		request = route.request
		try:
			page = request.frame.page
		except Exception:
			# It is only just opening.
			page = None
		if self.presenting and page not in (self.page, self.report):
			# A form can answer in a new window, which is announced only once the answer arrives. The form has left by then.
			self.sent = True
			if page is None:
				self.awaited.add(request.url)
		if self.report is None or self.presenting or page in (self.page, self.report):
			return await route.fallback()
		if request.is_navigation_request() and request.method == 'GET':
			self.sought = self.sought or request.url
		else:
			self.refused |= request.is_navigation_request()
		await route.abort()

	def _watch(self, page):
		"""Notice what a person would: a message box, a print window, a page still loading."""

		async def answer(dialog):
			self.notices.append(dialog.message)
			if self.presenting:
				# It stays on the screen, and the student answers it.
				self.boxes.append(dialog)
				return
			# A message is only read. A question may confirm a change, so the answer is always no.
			await (dialog.accept() if dialog.type == 'alert' else dialog.dismiss())

		def started(request):
			# A page also loads its looks again, for example when it gets the size of the student's window.
			looks = request.method == 'GET' and request.resource_type in LOOKS and not urlsplit(request.url).query
			self.sent |= self.presenting and not looks
			if request.resource_type in ('document', 'xhr', 'fetch'):
				self.pending.add(request)
				if self.asked is not None:
					self.asked.add(request)
				elif request.resource_type != 'document':
					self.rhythm[_repeated(request)] += 1

		def replied(response):
			self.replied |= response.ok and self.asked is not None and response.request in self.asked

		def popup(window):
			if self.presenting:
				self.sent = True
				window.on('dialog', answer)
				window.on('popup', popup)
				self._watch_files(window)
				self.popups.append(window)
				asyncio.ensure_future(self._watch_popup(window))
				return
			if window.url not in self.awaited:
				self.sought = self.sought or window.url
			asyncio.ensure_future(window.close())

		def ended(request):
			self.pending.discard(request)

		page.on('dialog', answer)
		page.on('popup', popup)
		self._watch_files(page)
		# A page that was loaded again holds nothing that was filled in before.
		page.on('domcontentloaded', lambda _: self.made.clear())
		page.on('request', started)
		page.on('response', replied)
		page.on('requestfinished', ended)
		page.on('requestfailed', ended)

	def _watch_files(self, page):
		"""No file window opens here and no download is kept. Both count only while the student has the page."""
		page.on('filechooser', self._wished)
		page.on('download', self._downloaded)

	def _wished(self, chooser):
		if self.presenting:
			asyncio.ensure_future(self._wish(chooser))

	async def _wish(self, chooser):
		kinds = ''
		with contextlib.suppress(Exception):
			kinds = await chooser.element.evaluate('el => el.accept || ""')
		if self.presenting:
			self.wishes += 1
			message = {'ask': self.wishes, 'many': chooser.is_multiple(), 'kinds': kinds if len(kinds) <= 300 else ''}
			self.wish = Wish(self.wishes, chooser, message)
			await self.tell(message)

	async def repeat_wish(self):
		"""The student's page was opened again and has not heard what the portal asked for."""
		if self.wish:
			await self.tell(self.wish.message)

	def wants(self, number: int) -> bool:
		return self.presenting and self.wish is not None and self.wish.number == number

	async def attach(self, number: int, folder: Path, paths: list[Path]) -> bool:
		"""Put the student's files where the page asked for them. The page may send them at once, as in any browser."""
		async with self.giving:
			if not self.wants(number):
				return False
			chooser, self.wish = self.wish.chooser, None
			held = sum(path.stat().st_size for each in self.given for path in each.rglob('*') if path.is_file())
			if not paths or held + sum(path.stat().st_size for path in paths) > 2 * MAX_BYTES:
				return False
			# A page often shows the name of a file later on, and that name is the student's own. What the page had already
			# shown, such as what the document is called there, stays readable.
			self._keep_own([path.stem for path in paths if path.stem.casefold() not in self.readable])
			# It stays until the page is closed, because the browser reads it only when the form is sent.
			self.given.append(folder)
			try:
				await chooser.set_files(paths, timeout=10000)
			except Exception:
				self.given.remove(folder)
				return False
			return True

	async def _downloaded(self, download):
		"""The page saves a document. Only the student may cause that, and only they get it."""
		name, data = download.suggested_filename, b''
		# The page asked for it without a request that anyone else could notice.
		self.sent |= self.presenting
		with contextlib.suppress(Exception):
			if not self.presenting:
				return await download.cancel()
			await self.tell({'paper': None})
			async with asyncio.timeout(60):
				path = Path(await download.path())
			if path.stat().st_size <= MAX_PAPER:
				data = path.read_bytes()
		with contextlib.suppress(Exception):
			await download.delete()
		await self._hand_paper(data, name)

	async def _hand_paper(self, data: bytes, name: str = ''):
		if len(data) > MAX_PAPER:
			data = b''
		await self.tell({'paper': len(data), 'name': name or REPORTS[self.page_key].title + '.pdf'}, data)

	def _printing(self, source):
		"""The page wants to print. The student pressed that themselves, or the page did it on its own."""
		page = source['page']
		if self.presenting and page in (self.report, *self.popups):
			self._start_paper(self._own_print(page, source['frame']))

	async def _own_print(self, page, frame):
		from playwright.async_api import Error

		try:
			if frame != page.main_frame:
				if page == self.report and await self.has_paper():
					return await self._every_sheet()
				return await self._print(page, await frame.frame_element())
			return await page.pdf(format='A4', print_background=True)
		except Error:
			return b''
		finally:
			if page != self.report:
				with contextlib.suppress(Exception):
					await page.close()

	def want_paper(self):
		"""The student asks for the document on the open page. Nothing is made while a command of the agent runs."""
		self._start_paper(self._every_sheet() if not self.acting else None)

	def _start_paper(self, making):
		if self.making and not self.making.done():
			if making:
				making.close()
			return
		self.making = asyncio.ensure_future(self._deliver(making))

	async def _deliver(self, making):
		data = b''
		try:
			await self.tell({'paper': None})
			if making:
				async with asyncio.timeout(PAPER_SECONDS):
					data = await making
		except Exception:
			# It can hold a page of the student, so nothing about it is told.
			pass
		finally:
			await self._hand_paper(data)

	async def stop_paper(self):
		"""The next command goes first. It may close the very page that is being printed."""
		if self.making and not self.making.done():
			self.making.cancel()
			await asyncio.wait([self.making])

	def _print_args(self, **extra):
		return {'path': urlsplit(self.report_url).path, 'fields': None, 'whole': self._window(), **extra}

	async def has_paper(self) -> bool:
		"""Whether the open page shows a printed document. That is seen by its viewer, not by its words."""
		if not self.report or not self.report_url or self._moved() or self._guide():
			return False
		with contextlib.suppress(Exception):
			return bool(await self.report.evaluate(PRINTED, self._print_args()))
		return False

	async def _every_sheet(self) -> bytes:
		"""The whole document as a PDF, or nothing."""
		if not await self.has_paper():
			return b''
		papers = []

		async def print_sheet(_):
			frame = await self.report.evaluate_handle(PRINTED, self._print_args(where=True))
			papers.append(await self._print(self.report, frame.as_element()))

		whole = await self._each_sheet(self._print_args(), print_sheet)
		return _bound(papers) if whole and all(papers) else b''

	@staticmethod
	async def _print(page, frame) -> bytes:
		"""One sheet, or one frame of a page, on a paper of its own size."""
		size = await page.evaluate(PAPER, {'frame': frame, 'undo': False})
		try:
			if not size or not 0 < size['height'] <= MAX_LENGTH or not 0 < size['width'] <= MAX_LENGTH:
				return b''
			return await page.pdf(
				width=f'{size["width"]}px', height=f'{size["height"]}px', print_background=True, page_ranges='1'
			)
		finally:
			with contextlib.suppress(Exception):
				await page.evaluate(PAPER, {'frame': frame, 'undo': True})

	def _window(self) -> bool:
		"""Whether the open address is a printed document that belongs to its page."""
		return urlsplit(self.report_url).path.lower() in map(str.lower, REPORTS[self.page_key].windows)

	def _view_args(self, **extra):
		report = REPORTS[self.page_key]
		args = {
			'path': urlsplit(self.report_url).path,
			'panels': list(report.tabs),
			'columns': list(report.columns),
			'whole': self._window(),
			'form': as_form(report, self.filling),
			'open': not restricted(report, self.inner, self.filling),
			'typed': sorted(self.typed),
		}
		return {**args, **extra}

	def _moved(self) -> bool:
		"""The portal itself led the page to another address, or closed it. A mark within the same page does not count."""
		return self.report.is_closed() or urldefrag(self.report.url).url != self.report_url

	async def _look(self):
		"""None when the page is no longer the one that was opened, or while it is being replaced."""
		from playwright.async_api import Error

		if not self.report or self._moved():
			return None
		with contextlib.suppress(Error):
			raw = await self.report.evaluate(LOOK, self._view_args())
			if raw and self._guide():
				# A guide only previews a file that it also links to. That one is read whole, as a file.
				raw['printed'] = []
			return raw
		return None

	def _guide(self) -> bool:
		"""Whether the open page is one that anyone may read."""
		return REPORTS[self.page_key].public and not self.inner

	async def _settle(self, before=None, *, seconds, idle):
		"""Wait until the page stops changing. Give up early when a press started nothing."""
		start = quiet = time.monotonic()
		last = None
		while time.monotonic() - start < seconds:
			await asyncio.sleep(0.15)
			now = await self._look()
			if before and (self.sought or (now is None and self._moved())):
				return now
			steady = now is not None and now == last and not now['moving'] and not self.pending
			if steady and (now != before if before else now['lines'] or now['controls']):
				return now
			if not steady:
				quiet = time.monotonic()
			elif time.monotonic() - quiet > idle:
				return now
			last = now
		return last

	async def _show(self, raw=None):
		"""Publish the page as it stands, with a fresh one-use cursor."""
		raw = raw or await self._settle(self.before if self.late else None, seconds=12, idle=1.5)
		if raw is None and self.report and self._moved() and await self.valid():
			await self._close_report()
			return {'state': 'temporary'}
		if raw is None or not await self.valid():
			self.failure = self.failure or 'restricted'
			return {'state': 'expired'}
		running = bool(self.asked and self.asked & self.pending)
		if running and not self.late:
			# What is on screen may still belong to the previous lookup.
			self.late = True
			return {'state': 'temporary'}
		self.late = False
		notices, self.heard, self.notices = [*self.heard, *self.notices], [], []
		if self.pending:
			notices.append(LOADING)
		if not raw['printed']:
			self.printed, self.mark = [], None
		elif self.replied or raw['printed'] != self.mark:
			# Two documents can end with the same sheet, so every reply means reading again.
			self.printed = await self._read_print()
			# Turning the sheets changed the viewer, so remember how it was left.
			raw = await self._look() or raw
			self.mark = raw['printed']
			if not self.printed:
				notices.append(UNREAD_PRINT)
		# In a document, what the student typed can go on over several lines.
		printed = concealed('\n'.join(self.printed), self.own).split('\n') if self.printed else []
		lines = [*raw['lines'], *printed]
		if not REPORTS[self.page_key].public:
			# Remembered for the whole session. Another page may show the name without its caption.
			# A name in a printed document of its own can be a professor's.
			self.names |= set(raw['identity']) | (set() if self._window() else names_in(lines))
		if self.replied and not running:
			self.turn += 1
			self.replied = self.pressed = False
			# A line that this reply took away is new if it ever returns.
			self.born = {line: self.born[line] for line in lines if line in self.born}
		# A line keeps the reply it first came with. One that a press only revealed came with none that is known.
		source = -1 if self.pressed else self.turn
		self.born = {**dict.fromkeys(lines, source), **self.born}
		shown = self._without_own({**raw, 'lines': lines, 'identity': [*raw['identity'], *self.names]})
		view, items = compose(
			shown,
			self.page_key,
			self.report_url,
			part=self.part,
			sought=self.words,
			nested=bool(self.behind),
			inner=self.inner,
			entry=self.entry,
			turn=self.turn,
			born=[self.born[line] for line in lines],
			notices=[text if text in READER else concealed(text, self.own) for text in notices],
			filling=self.filling,
		)
		self.cursor, self.snapshot = uuid4().hex, (raw, view, items)
		return {'state': 'page', 'cursor': self.cursor, **view}

	def _without_own(self, raw):
		"""The page without what the student typed there themselves. Whatever the agent filled in stays."""
		if not self.own:
			return raw
		controls = []
		for item in raw['controls']:
			item = {**item, **{name: concealed(item[name], self.own) for name in ('label', 'row') if item.get(name)}}
			if self.filling and item.get('value') in self.own:
				del item['value']
			if 'options' in item:
				item['options'] = [concealed(option, self.own) for option in item['options']]
			controls.append(item)
		return {**raw, 'lines': [concealed(line, self.own) for line in raw['lines']], 'controls': controls}

	def _heard_typing(self, source, values):
		# Outside the student's turn it is the agent who fills in a place.
		if self.presenting:
			self._keep_own(values)

	def _keep_own(self, values):
		if isinstance(values, list):
			typed = [value for value in values if isinstance(value, str) and value not in self.typed]
			# A name or a number can be split over places that stand side by side.
			joined = []
			for (short, _), run in groupby(typed, lambda value: (len(value) < 5, value.isdigit())):
				run = list(run) if short else []
				joined += [''.join(run[i:j]) for i in range(len(run)) for j in range(i + 2, min(i + 4, len(run)) + 1)]
				# A date in three places keeps its marks. Without them nobody can tell the 24th of January from the 4th of December.
				joined += ['-'.join(run[i : i + 3]) for i in range(len(run) - 2) if re.fullmatch(r'(?:19|20)\d\d', run[i])]
			self.own |= {value for value in [*typed, *joined] if not self._shown_before(value)}

	def _shown_before(self, value):
		"""A word that the page already showed the agent is no secret, such as the name of a button."""
		words = r'\s+'.join(map(re.escape, value.casefold().split()))
		return re.search(rf'(?<![^\W_]){words}(?![^\W_])', self.readable) is not None

	async def _watch_typing(self):
		"""Learn what the student types while they have the form, on this document and on the ones that follow."""
		if not self.watching:
			self.watching = True
			# For the whole context, because a window can be gone before anyone could prepare it. Playwright 1.64 also stops
			# answering for good when a window closes while it gets a binding or a script of its own.
			await self.context.expose_binding('bufsTyped', self._heard_typing)
			await self.context.expose_binding('bufsPrint', self._printing)
			await self.context.add_init_script(PRINT)
		if self.watched is not self.report:
			await self.report.add_init_script(f'({TYPED})()')
			self.watched = self.report
		for frame in self.report.frames:
			await frame.evaluate(TYPED)
			await frame.evaluate(PRINT)

	async def _watch_popup(self, page):
		"""A search window that the form opened. It can be gone again before it is watched."""

		async def watch(frame):
			with contextlib.suppress(Exception):
				await frame.evaluate(TYPED)

		page.on('framenavigated', watch)
		for frame in page.frames:
			await watch(frame)
		with contextlib.suppress(Exception):
			await self._attend(page)

	async def _last_typed(self):
		"""What still stands in the places, although nothing was pressed since."""
		for page in (self.report, *self.popups):
			for frame in page.frames if page and not page.is_closed() else ():
				with contextlib.suppress(Exception):
					async with asyncio.timeout(2):
						self._keep_own(await frame.evaluate(f'() => ({TYPED})(true) || []'))

	async def _open(self, url, key, behind=(), inner=False, *, within=False):
		"""Open one address that the portal itself offered. A dead link within a page is not the end of the session."""
		from playwright.async_api import Error

		await self._close_report()
		if not await self.valid():
			return {'state': 'expired'}
		url = urldefrag(url).url
		self.report_url, self.page_key, self.behind, self.inner = url, key, list(behind), inner
		try:
			status = await self._navigate(url, automated=True)
		except Error:
			await self._close_report()
			status = 0
		if status in (404, 410) and not within and await self.valid():
			self.report_url = None
			return self._offer({'kind': 'branches', 'options': []})
		if not 200 <= status < 400:
			if status != 401 and await self.valid():
				return {'state': 'temporary'}
			self.failure = self.failure or 'signed_out'
			return {'state': 'expired'}
		self.turn += 1
		self.entry = self.turn
		return await self._show()

	def _leads(self, href):
		"""What a place this page leads to would be opened as, or None when its access settings keep it closed."""
		here = REPORTS[self.page_key]
		limited = restricted(here, self.inner, self.filling)
		key = destination(href, self.report_url, limited, () if self.inner else here.windows)
		if key is None:
			return None
		beside = urlsplit(href).path.lower() != urlsplit(self.report_url).path.lower()
		# The address of a page the student led to can hold what they sent.
		here_too = [] if self.adopted else [(self.report_url, self.page_key, self.inner)]
		behind = [*self.behind, *here_too]
		return href, key or self.page_key, behind, not key and (self.inner or beside)

	def _file(self, href):
		"""Where a file lies that a public page links to. The page stays open, and the file is read elsewhere."""
		address = file_at(href) if self._guide() else None
		return {'state': 'file', 'address': address} if address else None

	async def _follow(self, href):
		if file := self._file(href):
			return file
		place = self._leads(href)
		return await self._open(*place, within=True) if place else None

	async def _adopt(self, href):
		"""Read the page the student reached as it stands. Loading it again could send their form twice."""
		if not (place := self._leads(href)):
			return None
		pending, sent = self.pending, self.sent
		self._forget_page()
		self.pending, self.sent, self.adopted = pending, sent, True
		self.report_url, self.page_key, self.behind, self.inner = urldefrag(place[0]).url, *place[1:]
		self.turn += 1
		self.entry = self.turn
		return await self._show()

	async def _use(self, raw, item, option, text, lookup):
		"""Use exactly one control that was shown. Never repeat a press."""
		from playwright.async_api import Error

		kind = item['kind']
		if kind == MORE:
			self.part += 1
			return await self._show(raw)
		if kind in (FIND, WHOLE):
			self.words, self.part = text or '', 0
			return await self._show(raw)
		if kind == BACK:
			*behind, (url, key, inner) = self.behind
			return await self._open(url, key, behind, inner, within=True)
		form = as_form(REPORTS[self.page_key], self.filling)
		if kind == 'file':
			return self._file(item['href']) or {'state': 'changed'}
		if kind == 'link':
			target = urlsplit(item['href'])
			here = target.path.lower() == urlsplit(self.report_url).path.lower()
			if form and (raw['places'] or self.searching) and not lookup and here and target.query:
				# An address of the form itself with values in it can be the same as sending it.
				self.notices.append(HELD)
				return await self._show(raw)
			return await self._follow(item['href']) or {'state': 'expired'}
		# Only a button may ever send a page the student may want to fill in. Choosing and typing never do.
		entering = form and kind in ('choice', 'field')
		# While the page has a place to fill in, shown or not, a button sends nothing but a lookup. A rating or a comment
		# holds back even that, because the form may be a saved draft. Where a list opens its form by sending, only
		# what has been opened that way counts, or a visible place that is more than a filter. A form that is only
		# searched never sends anything else.
		answering = any(other.get('answer') and not other['locked'] for other in raw['controls'])
		opens = REPORTS[self.page_key].opens_by_sending
		further = self.opened or self.behind
		unsent = (raw['answers'] or (further and raw['places'])) if opens else raw['places']
		# A frame inside the form is watched less closely than the page itself, so a button in it never sends anything.
		alone = answering or item.get('framed', False)
		held = form and kind == 'button' and (alone or ((unsent or self.searching) and not lookup))
		if held and not self._fresh():
			# A button that guards against a second press can be used up by the first. This page cannot be loaded afresh
			# without losing something, so the button is left for the student.
			self.notices.append(HELD)
			return await self._show(raw)
		try:
			handle = await self.report.evaluate_handle(LOOK, self._view_args(pick=item['index'], option=option))
			element = handle.as_element()
			if element is None or not await self.valid():
				return {'state': 'changed'}
			self.turning = kind == 'tab'
			self.holding = held or entering or (form and self.turning)
			self.allow_post = not (self.turning or self.holding)
			if held or entering:
				self.made_at = time.monotonic()
			self.restless |= self._sending()
			self.asked, self.replied, self.sought, self.refused = set(), False, '', False
			self.before, self.pressed = raw, True
			undo, stands, was = None, True, ('', '')
			if entering:
				undo = await element.evaluate_handle(UNDO)
				was = await element.evaluate(STANDS), await element.evaluate(f'el => ({FILL}).drawing(el)')
			try:
				if entering:
					try:
						async with asyncio.timeout(ANSWER_SECONDS):
							stands = await self._answer(element, item, option, text)
					except TimeoutError:
						# The page may still be busy with it, so it is not handed over like this.
						stands, self.restless = False, True
				elif kind == 'choice':
					await self._choose(element, option)
				elif kind == 'field':
					try:
						await element.fill(text, timeout=5000)
					except Error as error:
						# A date it cannot read is left out, and the place stays as it was.
						if 'Malformed value' not in str(error):
							raise
				elif item.get('framed'):
					# In a frame a click cannot be aimed from here, so the button is pressed directly.
					await element.evaluate('el => el.click()')
				else:
					# Waiting for the reply is the reader's own job. A click that waited could run out of time.
					await element.click(timeout=8000, no_wait_after=True)
				after = await self._settle(raw, seconds=15 if kind == 'button' else 6, idle=1.2)
				if entering:
					after = await self._entered(raw, item, option, text, element, undo, stands, was) or after
				elif self.holding and (self.refused or urlsplit(self.sought).query):
					self.sought = ''
					self.notices.append(HELD)
				elif kind == 'button' and not lookup and self.replied:
					self.opened = True
				self.refused = False
			finally:
				self.allow_post = False
				await handle.dispose()
		except Error:
			return {'state': 'temporary'} if await self.valid() else {'state': 'expired'}
		if held and HELD in self.notices:
			self.heard += self.notices
			return await self._open(self.report_url, self.page_key, self.behind, self.inner, within=True)
		moved = self._moved()
		if self.report.is_closed():
			await self._close_report()
			return {'state': 'temporary'} if await self.valid() else {'state': 'expired'}
		if moved or self.sought:
			# A detail or list button can lead to another address, exactly like a link.
			href, self.sought = self.report.url if moved else self.sought, ''
			opened = await self._follow(href)
			if opened:
				return opened
			if moved:
				await self._close_report()
				return {'state': 'temporary'} if await self.valid() else {'state': 'expired'}
			self.notices.append(ELSEWHERE)
		if after != raw and not entering:
			self.words, self.part = '', 0
		elif kind in ('tab', 'button') and not self.notices:
			self.notices.append(SAME if self.replied else UNCHANGED)
		return await self._show(after)

	def _fresh(self) -> bool:
		"""Whether loading the page again loses nothing and sends nothing again."""
		return not self.made and not self.given and not self.adopted and self.turn == self.entry

	def _sending(self) -> bool:
		"""Whether the page has tried to send what was filled in since the last step."""
		return bool(self.made and (self.refused or self.sought))

	async def _entered(self, raw, item, option, text, element, undo, stands, was):
		"""Remember what one place holds now, or put it back when it was not taken or the page tried to send itself."""
		before, drawing = was
		value = item['options'][option] if option is not None else await element.evaluate(STANDS)
		# What stood there before is not the student's answer, and nobody told the assistant. The page may still have taken
		# the answer and written it in its own way again, such as an amount with commas.
		stands = stands and not (text is not None and value == before and re.sub(r'\W', '', value) != re.sub(r'\W', '', text))
		sends = self.refused or self.sought
		if sends or not stands:
			self.sought = ''
			await undo.evaluate('undo => undo()')
			if not await element.evaluate(f'(el, was) => ({FILL}).redraw(el, was)', drawing):
				# The page still draws an answer that is no longer there, so nobody gets to see it like this.
				self.restless = True
			self.sought = ''
			self.notices.append(SENDS if sends else NOT_TAKEN)
			return await self._look()
		if text is not None and value:
			self.typed.add(value)
		if text is not None and value != text:
			self.notices.append(SHORTENED)
		self.made[places(raw)[item['index']]] = value
		self.made_at = time.monotonic()
		return await self._look()

	@staticmethod
	async def _choose(element, option):
		"""Set a filter of a lookup page."""
		if await element.evaluate('el => el.tagName') == 'SELECT':
			return await element.select_option(index=option, timeout=5000)
		# A styled button can lie invisible under its label, so it is pressed directly.
		await element.evaluate('el => { if (!el.checked) el.click(); }')

	@staticmethod
	async def _answer(element, item, option, text) -> bool:
		"""Put one answer in as a person would. Returns whether the place took it."""
		from playwright.async_api import Error

		if option is not None:
			# A long list is shown in several controls.
			return await element.evaluate(f'(el, option) => ({FILL}).set(el, option)', option + item.get('from', 0))
		if item.get('day'):
			try:
				day = date.fromisoformat(text)
			except ValueError:
				return False
			return await element.evaluate(f'(el, day) => ({FILL}).date(el, day)', [day.year, day.month, day.day])
		before = await element.evaluate_handle(f'(el, text) => ({FILL}).offers(el, text)', text)
		try:
			await element.fill(text, timeout=5000)
		except Error as error:
			# A date or a number it cannot read is left out, and the place stays as it was.
			if 'Malformed value' in str(error) or 'Cannot type text' in str(error):
				return False
			raise
		if await element.evaluate(KEYED):
			# Many pages check or rewrite a text when a key goes up and when the place is left. Both happen now, while
			# nothing can be sent, and not at the next answer or in the student's hands.
			await element.press('End', timeout=5000)
			await element.evaluate(f'(el, [text, before]) => ({FILL}).suggested(el, text, before)', [text, before])
		await element.evaluate('el => el.blur()')
		return True

	async def present(self, key):
		"""Let the student use the open form themselves. Nothing is read until they give it back."""
		if self.presenting or key != self.current_report or not self.report or self._moved() or not await self.valid():
			return {'state': 'expired'}
		if self.searching or not as_form(REPORTS[self.page_key], self.filling):
			return {'state': 'expired'}
		if await self._unfocus():
			self.made_at = time.monotonic()
		await asyncio.sleep(max(0, self.made_at + CALM_SECONDS - time.monotonic()))
		if self.holding and self.refused and self._fresh():
			# The last press tried to send a little later, so its button may be used up.
			if (await self._open(self.report_url, self.page_key, self.behind, self.inner, within=True))['state'] != 'page':
				return {'state': 'changed'}
			await self._unfocus()
		if self.restless or self._sending():
			# It would have sent itself without the student, so it is not handed over like this.
			return {'state': 'changed'}
		if self._moved() or (raw := await self._look()) is None:
			return {'state': 'expired'}
		if not await self._hand_over():
			return {'state': 'changed'}
		filled = entered(raw, self.made, (*raw['identity'], *self.names))
		return {'state': 'shown', 'filled': [{**item, 'label': concealed(item['label'], self.own)} for item in filled]}

	async def _hand_over(self) -> bool:
		"""The open page is the student's from here on. False when they cannot have it."""
		from playwright.async_api import Error

		if isinstance(self.snapshot, tuple):
			view = self.snapshot[1]
			words = [*view['lines'], *(item['label'] for item in view['controls'])]
			self.readable = '\n'.join(words).casefold()
		try:
			await self._watch_typing()
		except Error:
			# Without this, what the student types could be read later, so they do not get the page.
			return False
		self.snapshot = self.cursor = None
		self.asked, self.replied, self.sought, self.notices = set(), False, '', []
		self.presenting = self.pressed = True
		self.holding = self.refused = False
		await self._reveal()
		return True

	async def _unfocus(self) -> bool:
		"""Leave the place that was used last, so that nothing the student still writes in the chat goes into it. A page can check or
		send something when a place is left, so this happens while the gate still stands. Returns whether there was one."""
		left = False
		for frame in self.report.frames:
			with contextlib.suppress(Exception):
				left |= await frame.evaluate(LEFT)
		return left

	async def fit(self, width, height):
		"""Give the form the room that the student's window has. The page stays loaded, and nothing on it is read."""
		self.room = (width, height)
		if self.presenting:
			await self._arrange()

	async def _arrange(self):
		"""Subclasses with a display make the picture as large as the room."""

	async def _attend(self, window):
		"""Subclasses with a display put a window that the form opened inside the picture, with a way back to the form."""

	async def _reveal(self):
		"""Subclasses put the page on a display the student can reach."""

	async def _conceal(self):
		"""Subclasses take it off again."""

	async def _take_back(self):
		"""End the student's turn. A question they left open is declined, as if they had walked away."""
		self.presenting = False
		async with self.giving:
			# A file on its way in has either arrived by now or never will.
			self.wish = None
		await self.stop_paper()
		await self.tell(None)
		boxes, self.boxes = self.boxes, []
		for box in boxes:
			with contextlib.suppress(Exception):
				await box.dismiss()
		await self._last_typed()
		popups, self.popups = self.popups, []
		for window in popups:
			await self._leave(window.frames)
			with contextlib.suppress(Exception):
				await window.close()
		await self._conceal()

	async def _without_other_pages(self):
		"""Another page keeps its own access setting. While the student had this one, it can have been drawn inside it."""
		for frame in () if self.report.is_closed() else self.report.frames[1:]:
			if page_at(urlsplit(frame.url).path) and destination(frame.url, self.report.url) is None:
				await self._leave([frame, *_inside(frame)])
				with contextlib.suppress(Exception):
					await (await frame.frame_element()).evaluate('el => el.remove()')

	async def _reclaim(self):
		self.words, self.part, self.sought = '', 0, ''
		self.before, self.late = None, False
		await self._without_other_pages()
		if not self._moved():
			if not self.sent:
				self.notices.append(UNSENT)
			return await self._show()
		self.heard, self.notices = self.notices, []
		href = None if self.report.is_closed() else self.report.url
		opened = await self._adopt(href) if href else None
		if opened:
			return opened
		await self._close_report()
		return {'state': 'temporary'} if await self.valid() else {'state': 'expired'}

	async def _sheet(self, args, turned, until):
		"""One sheet once it has stopped changing. While it is drawn, words and buttons keep arriving."""
		last, calm, empty = None, 0, 0
		until = min(until, time.monotonic() + 8)
		while time.monotonic() < until:
			found = await self.report.evaluate(PRINTED, args)
			calm = calm + 1 if found and found == last and not self.pending else 0
			if calm > 3 and found['lines'] != turned:
				return found
			# A frame that stays without words is not a printed document.
			empty = 0 if found or self.pending else empty + 1
			if empty > 20:
				return None
			last = found
			await asyncio.sleep(0.15)
		return None

	async def _read_print(self):
		"""Every sheet of a printed document, or nothing. A partial document is never evidence."""
		from playwright.async_api import Error

		entry = BOOK.get(self.page_key)
		sheets = []

		async def keep(sheet):
			sheets.append(sheet['lines'])

		with contextlib.suppress(Error):
			if await self._each_sheet(self._print_args(fields=CREDIT_MATRIX if entry and entry.matrix else None), keep):
				return ['# ' + REPORTS[self.page_key].title, *(line for lines in sheets for line in lines)]
		return []

	async def _each_sheet(self, args, use) -> bool:
		"""Go through a printed document from its first sheet. False when its end was not reached."""
		until = time.monotonic() + PRINT_SECONDS
		sheet = await self._sheet(args, None, until)
		while sheet and sheet['earlier']:
			await self.report.evaluate(PRINTED, {**args, 'turn': -1})
			sheet = await self._sheet(args, sheet['lines'], until)
		for _ in range(MAX_SHEETS):
			if not sheet:
				return False
			await use(sheet)
			if not sheet['more']:
				return True
			await self.report.evaluate(PRINTED, {**args, 'turn': 1})
			sheet = await self._sheet(args, sheet['lines'], until)
		return False

	async def _menu(self, expand=False):
		source = REPORTS[self.current_report]
		frame = self.frame
		if not frame or not on_portal(frame.url):
			return {'kind': 'expired'}
		if not self.trail and (url := await frame.evaluate(f'a => {NAVIGATOR}.listed(a)', source.address)):
			return {'kind': 'link', 'options': [{'label': source.title, 'url': url}]}
		query = {'title': source.title, 'group': source.group, 'path': self.trail}
		return await frame.evaluate(f'q => {NAVIGATOR}.inspect(q, {str(expand).lower()})', query)

	async def _publish(self, expand=False):
		data = await self._menu(expand)
		for _ in range(4):
			if data['kind'] == 'expired':
				self.failure = 'unconfirmed'
				return {'state': 'expired'}
			if data['options']:
				break
			await asyncio.sleep(0.18)
			data = await self._menu()
		if data['kind'] not in ('branches', 'link') or not await self.valid():
			return {'state': 'expired'}
		return self._offer(data)

	def _offer(self, data):
		self.cursor, self.snapshot = uuid4().hex, data
		return {'state': data['kind'], 'cursor': self.cursor, 'options': [item['label'] for item in data['options']]}

	async def show(self, key):
		"""Open a page for the student alone. Nothing of it is told, and it is closed when they are done."""
		if self.presenting or not await self.valid():
			return {'state': 'expired'}
		# After an answer they want to see just what it came from. A form always starts empty, without what a search set in it.
		here = key == self.current_report and self.report and not self._moved() and REPORTS[key].access is Access.OPEN
		if not here:
			self._clear_route()
			await self._close_report()
			self.current_report, self.filling, self.searching, self.readable = key, False, False, ''
			if not (url := await self._listed()):
				return {'state': 'manual'} if await self.valid() else {'state': 'expired'}
			self.report_url, self.page_key, self.theirs = urldefrag(url).url, key, True
			if not await self._loaded():
				await self._close_report()
				self.current_report = None
				return {'state': 'manual'} if await self.valid() else {'state': 'expired'}
		# No command of the agent has a page to work on from here on, until it opens one itself.
		# Saying something again adds it to the notices, so this needs a list of its own.
		self.current_report, said = None, tuple(self.notices)
		await self._unfocus()
		if not await self._hand_over():
			return await self.hide()
		for message in said:
			# The page said this while it was loading, before anyone could see it.
			with contextlib.suppress(Exception):
				await self.report.evaluate('message => { setTimeout(() => alert(message)); }', message)
		return {'state': 'shown'}

	async def _listed(self) -> str | None:
		"""The address of the current report as the menu gives it."""
		for _ in range(5):
			found = await self._menu()
			if found['kind'] == 'link':
				return found['options'][0]['url']
			await asyncio.sleep(0.18)
		return None

	async def _loaded(self) -> bool:
		from playwright.async_api import Error

		with contextlib.suppress(Error):
			if not 200 <= await self._navigate(self.report_url, automated=True) < 400:
				return False
			with contextlib.suppress(Error):
				await self.report.wait_for_load_state(timeout=6000)
			return not self._moved()
		return False

	async def hide(self):
		"""The student is done with a page of their own."""
		if self.presenting:
			await self._take_back()
		self._clear_route()
		await self._close_report()
		self.current_report = None
		return {'state': 'manual'}

	async def _leave(self, frames):
		"""Closing a page is the end of it, and of a frame when it is taken out. It must not send anything on its way out."""
		with contextlib.suppress(TimeoutError):
			async with asyncio.timeout(2):
				# The inner ones first, because an outer one takes them along. None waits for another that does not answer.
				await asyncio.gather(*(frame.evaluate(QUIET) for frame in reversed(frames)), return_exceptions=True)

	async def _close_report(self):
		if self.report and not self.report.is_closed():
			await self._leave(self.report.frames)
			await self.report.close()
		self.report = None
		given, self.given = self.given, []
		for folder in given:
			shutil.rmtree(folder, ignore_errors=True)
		self._forget_page()

	async def navigate(self, op, key, cursor=None, choice=None, option=None, text=None, filling=False, lookup=False):
		if not valid_action(op, key, cursor, choice, option, text, filling, lookup) or not await self.valid():
			return {'state': 'expired'}
		given_back = self.presenting
		if given_back:
			await self._take_back()
			if not await self.valid():
				return {'state': 'expired'}
		if op == 'survey':
			self._clear_route()
			await self._close_report()
			if key != self.current_report:
				self.heard = []
			self.current_report, self.filling, self.searching = key, filling, lookup
			return await self._publish()
		if key != self.current_report or filling != self.filling:
			return {'state': 'expired'}
		if op == 'look':
			# A page that failed to open leaves nothing to look at. The caller starts over.
			return await self._show() if self.report_url else {'state': 'temporary'}
		if op == 'reclaim':
			return await self._reclaim() if given_back and self.report else {'state': 'expired'}

		prior, token = self.snapshot, self.cursor
		self.snapshot = self.cursor = None
		if cursor != token or not prior or (op == 'use') != isinstance(prior, tuple):
			return {'state': 'expired'}
		if op == 'use':
			raw, view, items = prior
			if choice > len(items) or not view['controls'][choice - 1]['usable']:
				return {'state': 'expired'}
			item = items[choice - 1]
			if (item['kind'] == 'choice') != (option is not None) or (item['kind'] in ('field', FIND)) != (text is not None):
				return {'state': 'expired'}
			if option is not None and option >= len(item['options']):
				return {'state': 'expired'}
			if await self._look() != raw:
				return {'state': 'changed'}
			return await self._use(raw, item, option, text, lookup)
		if op == 'back':
			if not self.trail:
				return {'state': 'expired'}
			await self._close_report()
			self.trail.pop()
			return await self._publish()
		if choice > len(prior['options']):
			return {'state': 'expired'}
		live = await self._menu()
		if live['kind'] == 'expired' or not await self.valid():
			return {'state': 'expired'}
		if live['kind'] != prior['kind'] or live['options'] != prior['options']:
			return {'state': 'changed'}
		option = live['options'][choice - 1]
		if live['kind'] == 'branches':
			if len(self.trail) >= 15:
				return {'state': 'expired'}
			self.trail.append(option['label'])
			return await self._publish(expand=True)
		if not on_portal(option['url']) or option['label'] != REPORTS[key].title:
			return {'state': 'expired'}
		return await self._open(option['url'], key)

	async def assist(self, key):
		if self.current_report != key or not await self.valid():
			return {'state': 'expired'}
		self._clear_route()
		return {'state': 'manual'}

	async def read(self, key: str, navigate: bool = False) -> dict:
		self._clear_route()
		if key not in REPORTS or not await self.valid():
			return {'state': 'expired'}
		target = None
		if navigate:
			if self.report and not self.report.is_closed():
				await self.report.close()
			self.current_report, self.filling, self.searching = key, False, False
			self.report = None
			target = await self._target(key)
			if target and await self.valid():
				with contextlib.suppress(Exception):
					await self._navigate(target)
		if key != self.current_report or not await self.valid():
			return {'state': 'expired'}
		# Automatic use is confined to the exact link followed for this consent.
		# Other tabs are inspected only on a student's manual scan.
		# This reader takes whole rows, so a page with approved columns is left to the student.
		if REPORTS[key].columns or (navigate and (not self.report or self.report.url != target)):
			return {'state': 'manual'}
		pages = [self.report] if navigate else reversed(self.context.pages)
		for page in pages:
			async for frame in self._frames(page):
				with contextlib.suppress(Exception):
					data = await frame.evaluate(TABLES, REPORTS[key].title)
					if data and data['lines'] and await self.valid():
						own = (*self.names, *await frame.evaluate(OWN))
						rows = [without_accounts(concealed(line, self.own), REPORTS[key]) for line in data['lines']]
						reply = {
							'state': 'review',
							'rows': [row[:240] for row in mask_lines(rows, REPORTS[key].public, own)],
						}
						if navigate and page.url == target and data['single']:
							reply['targeted'] = True
						return reply
		return {'state': 'manual'}

	async def close(self):
		self._clear_route()
		self.ended = True
		self.returned = False
		for page in (self.report, *self.popups):
			if page:
				await self._leave(page.frames)
		for name, method, seconds in CLOSE_STEPS:
			if obj := getattr(self, name):
				with contextlib.suppress(Exception):
					async with asyncio.timeout(seconds):
						await getattr(obj, method)()
		self.page = self.frame = self.report = self.marker = self.browser = self.context = self.driver = None
