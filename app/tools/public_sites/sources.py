"""A public address in, everything on it out: a page with all its tabs, its pictures and its attachments.

A long source comes back as several shares, one per reader. Whatever code could not include is named in `unseen`.
"""

import asyncio
import html
import ipaddress
import math
import re
import socket
import ssl
import time
from collections.abc import Awaitable, Callable, Coroutine, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import TYPE_CHECKING, Any, Literal
from urllib.parse import urldefrag, urljoin, urlsplit
from weakref import WeakKeyDictionary

import httpx
from w3lib.url import safe_url_string

import document_reader
import web_tools
from app.tools.vision_reader import tiles
from document_reader import Archive, Aside, Document, DocumentError, Visual
from web_tools.page import check_public

from . import dorm, library, scholarships, syllabus

if TYPE_CHECKING:
	from .downloads import Downloads

SHARE_CHARS = 20_000  # text one reader sees
SHARE_TILES = 12  # picture tiles one reader sees, 1,154 input tokens each
MAX_SHARES = 3  # readers one long source may use

OPEN_SECONDS = 25.0
REQUEST_SECONDS = 12.0
FILE_SECONDS = 150.0  # reading one long file whole, such as 254 pages of tables
HOST_REQUESTS = 4
KEEP_ALIVE = 30.0  # an unused connection stays open this long, for the next round of a question
MAX_REDIRECTS = 5
MAX_PAGE_BYTES = 5_000_000
MAX_FILE_BYTES = 20_000_000
MAX_FILES = 10
MAX_MEMBERS = 5
MAX_LINKS = 80
LISTED = 15  # entries of a list for one reader, who weighs them all in one request. More if MAX_SHARES readers must do.
LINK_LABEL = 100
NAT64 = ipaddress.ip_network('64:ff9b::/96')  # a gateway turns these into any IPv4 address, private ones too
LONG_FILE = ' (not opened: it is long, open it by its address)'
# Addresses for the student, not for us, as (host, first part of the path; '' is the whole host). The library's sign-in,
# account and paid-database addresses belong in the student's own browser. The repository's robots.txt forbids programs, and
# the Student Aid Foundation wants to be asked first. scholarships.py answers one of its searches from a file instead.
STUDENT_ONLY = frozenset(
	{('library.bufs.ac.kr', first) for first in ('mylibrary', 'er-sso', 'proxy-link', 'sso', 'login')}
	| {('pufs.dcollection.net', ''), (scholarships.HOST, '')}
)

# Chrome would also show what library.py leaves out, a shared login among it.
NOT_FOR_BROWSER = sorted({host for host, _ in STUDENT_ONLY})

Tile = tuple[bytes, str]  # encoded picture, media type
ErrorKind = Literal['blocked', 'http', 'network', 'timeout', 'unreadable']


@dataclass(frozen=True)
class Part:
	"""One citable piece of a source: the page's text with all its tabs, one attachment's text, or one picture."""

	kind: Literal['page', 'document', 'image']
	label: str
	url: str
	detail: str
	text: str = ''  # exactly what the reader is shown, unmodified, since quotes are matched against it
	tiles: tuple[Tile, ...] = ()
	image: bytes = b''  # the whole original picture, for a display copy; b'' when only some of its tiles were kept
	partial: bool = False


@dataclass(frozen=True)
class SourceLink:
	label: str
	url: str
	file: bool = False


@dataclass(frozen=True)
class Source:
	"""What one reader sees."""

	url: str
	title: str
	parts: tuple[Part, ...]
	links: tuple[SourceLink, ...] = ()  # only on the first share
	unseen: tuple[str, ...] = ()
	share: tuple[int, int] = (1, 1)
	is_list: bool = False  # after a first part about all of them come many entries of one kind, from which a reader chooses


class SourceError(Exception):
	def __init__(self, kind: ErrorKind, detail: str) -> None:
		super().__init__(f'{kind}: {detail}')
		self.kind: ErrorKind = kind
		self.detail = detail


@dataclass(frozen=True)
class _File:
	url: str
	data: bytes
	name: str


@dataclass(frozen=True)
class _Html:
	"""What was taken from a page's HTML before anything it points at is fetched."""

	url: str
	title: str
	pieces: list[str]  # the text in sections: the page's own, then each tab it left closed
	images: list[str]  # by [image i] number
	files: list[SourceLink]
	links: list[SourceLink]
	unseen: list[str]
	forwards_to: str
	detail: str

	@property
	def images_to_read(self) -> list[str]:
		return self.images[: MAX_SHARES * SHARE_TILES]

	@property
	def files_to_read(self) -> list[SourceLink]:
		return self.files[:MAX_FILES]


@dataclass
class _Found:
	"""What one source holds, before it is cut into shares."""

	url: str
	title: str
	pieces: list[str] = field(default_factory=list)
	text_part: tuple[Literal['page', 'document'], str, str] = ('page', '', '')  # kind, label, detail
	partial: bool = False
	documents: list[Part] = field(default_factory=list)
	pictures: list[Part] = field(default_factory=list)
	entries: list[Part] = field(default_factory=list)  # separate things on one page, each citable only by itself
	links: list[SourceLink] = field(default_factory=list)
	unseen: list[str] = field(default_factory=list)


_LIMITS: WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, asyncio.Semaphore]] = WeakKeyDictionary()


class _Loader:
	"""Downloads for one source. Its client is new, so the cookies of a notice reach only its own pictures and files."""

	def __init__(
		self, client: httpx.AsyncClient, downloads: 'Downloads | None' = None, *, anew: bool = False, private: bool = False
	) -> None:
		self._client = client
		self._from = None if anew else downloads
		self._to = None if private else downloads
		self._new: dict[tuple[str, str], tuple[str, bytes]] = {}

	def kept(self, url: str, referer: str = '') -> tuple[str, bytes] | None:
		"""The final address and body, if another question has just read it."""
		return self._from.get(url, referer) if self._from else None

	async def load(self, url: str, cap: int, referer: str = '') -> tuple[str, bytes]:
		final, data = await _get(self._client, url, cap, referer)
		if self._to:
			self._new[final, referer] = url, data
		return final, data

	def keep(self, final: str, referer: str = '') -> None:
		"""For other questions, now that it could be read. Anything else is tried again each time, because it may be broken only now."""
		if loaded := self._new.pop((final, referer), None):
			self._to.put(loaded[0], referer, final, loaded[1])


class Library:
	"""One per run. It keeps the files it downloaded: some sites serve them only to a visitor of their notice.

	With `downloads` it also uses what other questions have just read, and leaves there what it reads itself. With `anew` it loads
	everything from the sites.
	"""

	def __init__(
		self,
		downloads: 'Downloads | None' = None,
		*,
		anew: bool = False,
		transport: httpx.AsyncBaseTransport | None = None,
	) -> None:
		self._downloads = downloads
		self._anew = anew
		self._transport = transport
		self._files: dict[str, _File] = {}

	def _client(self) -> httpx.AsyncClient:
		return _client(self._downloads.connections() if self._downloads else PublicTransport(self._transport))

	async def open(self, url: str, label: str = '', *, private: bool = False) -> tuple[Source, ...]:
		"""At least one share, or SourceError. `label` names a file whose URL carries no name. A `private` address came from the
		student, so nothing of it is left for other questions.

		A library address that library.py reads, a course plan that syllabus.py reads, a dormitory page that dorm.py reads
		and the search that scholarships.py answers come from the site's data, any other from the address itself.
		"""
		deadline = asyncio.get_running_loop().time() + OPEN_SECONDS
		try:
			url = safe_url_string(url.strip())
		except ValueError:
			raise SourceError('blocked', 'not a URL that can be opened') from None
		async with self._client() as client:
			loader = _Loader(client, self._downloads, anew=self._anew, private=private)
			try:
				async with asyncio.timeout_at(deadline):
					if library.reads(url):
						return _shares(await self._library(client, url, deadline))
					if syllabus.reads(url):
						return _shares(await self._syllabus(client, url))
					if dorm.reads(url):
						return _shares(await self._dorm(client, url, deadline))
					if scholarships.reads(url):
						return await self._scholarships(client, url)
					main = await self._main(loader, url, label)
					direct = await asyncio.to_thread(_read_direct, main, label) if isinstance(main, _File) else None
			except TimeoutError:
				raise SourceError('timeout', 'the source was not read in time') from None
			if isinstance(main, _Html):
				found = await self._page(loader, main, deadline)
			else:
				loader.keep(main.url)
				found, documents = direct
				await self._visuals(found, documents, deadline)
		return _shares(found)

	async def read_file(self, url: str, label: str) -> list[Document]:
		"""Every document in one file, whole, or SourceError. It must be open to anyone: no cookie is ever sent."""
		async with self._client() as client:
			main = await self._main(_Loader(client), safe_url_string(url), label)
		if isinstance(main, _Html):
			raise SourceError('unreadable', 'a page came instead of the file')
		try:
			documents, _ = await _whole(main, label)
		except TimeoutError:
			raise SourceError('timeout', 'the file was not read in time') from None
		except Exception as e:  # each parser raises its own types when a file is damaged
			kind = getattr(e, 'kind', type(e).__name__)
			raise SourceError('unreadable', f'the file could not be read: {kind}') from None
		if not documents:
			raise SourceError('unreadable', 'the archive holds no document')
		return documents

	async def markup(self, url: str) -> bytes:
		"""One public page as it came, for a module of this package that knows its form, or SourceError."""
		async with self._client() as client:
			return (await _get(client, safe_url_string(url), MAX_PAGE_BYTES))[1]

	async def _main(self, loader: _Loader, url: str, label: str) -> _Html | _File:
		if cached := self._files.get(url):
			return _File(cached.url, cached.data, label or cached.name)

		async def kept(address: str) -> tuple[str, bytes] | None:
			return loader.kept(address)

		async def load(address: str) -> tuple[str, bytes]:
			return await loader.load(address, MAX_FILE_BYTES)

		main = await self._read(kept, loader, url, label)
		if main is None or isinstance(main, _Html) and not _all_kept(loader, main):
			main = await self._read(load, loader, url, label)
		return main

	async def _read(
		self, get: Callable[[str], Awaitable[tuple[str, bytes] | None]], loader: _Loader, url: str, label: str
	) -> _Html | _File | None:
		"""The page or file, after the one page that only leads to it. None if `get` does not have it all."""
		for followed in (False, True):
			if (got := await get(url)) is None:
				return None
			final, data = got
			try:
				page = await asyncio.to_thread(_read_html, data, final)
			except web_tools.PageError as e:
				if e.kind != 'not_html':
					raise SourceError('unreadable', 'the page has no HTML document') from None
				self._files[url] = file = _File(final, data, label)
				return file
			if len(data) > MAX_PAGE_BYTES:
				raise SourceError('unreadable', 'the page is over the size limit')
			if page.pieces or page.images or page.forwards_to:
				loader.keep(final)
			if followed or not page.forwards_to:
				return page
			url = page.forwards_to
		raise AssertionError('unreachable')

	async def _library(self, client: httpx.AsyncClient, url: str, deadline: float) -> _Found:
		async def get(address: str) -> bytes:
			return (await _get(client, address, MAX_PAGE_BYTES))[1]

		try:
			page = await library.read(get, url)
		except library.Unreadable as e:
			raise SourceError('unreadable', str(e) or 'the library did not answer with the page') from None
		if page.html:
			markup = f'<html><head><meta charset="utf-8"><title>{html.escape(page.title)}</title></head><body>{page.html}</body></html>'
			try:
				read = await asyncio.to_thread(_read_html, markup.encode(), page.url)
			except web_tools.PageError:
				raise SourceError('unreadable', 'the page has no HTML document') from None
			found = await self._page(_Loader(client), read, deadline)
			found.title = page.title
			found.text_part = ('page', page.title or page.url, read.detail)
		else:
			found = _Found(page.url, page.title)
		_add_entries(found, page.entries, 'library entry')
		return found

	async def _syllabus(self, client: httpx.AsyncClient, url: str) -> _Found:
		async def get(address: str) -> bytes:
			return (await _get(client, address, MAX_PAGE_BYTES))[1]

		try:
			plan = await syllabus.read(get, url)
		except syllabus.Unreadable as e:
			raise SourceError('unreadable', str(e)) from None
		# A piece per line, so no share ends in the middle of one.
		found = _Found(plan.url, plan.title, pieces=list(plan.lines))
		found.text_part = ('page', plan.title, f'course plan · {len(plan.lines)} lines')
		return found

	async def _dorm(self, client: httpx.AsyncClient, url: str, deadline: float) -> _Found:
		async def post(address: str, form: dict[str, str]) -> bytes:
			return (await _get(client, address, MAX_PAGE_BYTES, form=form))[1]

		try:
			page = await dorm.read(post, url)
		except dorm.Unreadable as e:
			raise SourceError('unreadable', str(e)) from None
		if page.markup:
			read = await asyncio.to_thread(_read_html, page.markup.encode(), page.url)
			# The attachments are named by the data, so they are not left to what the markup links.
			files = [SourceLink(_clip(name, 200), address, True) for name, address in page.files]
			read = replace(read, images=[*read.images, *page.pictures], files=[*read.files, *files])
			found = await self._page(_Loader(client), read, deadline)
		elif page.with_page:
			main = await self._main(_Loader(client), page.url, '')
			if not isinstance(main, _Html):
				raise SourceError('unreadable', 'a file came instead of the page')
			found = await self._page(_Loader(client), main, deadline)
		else:
			found = _Found(page.url, page.title)
		found.title = page.title
		found.unseen += page.unseen
		# A day of the menu has nothing behind it, and the address of next week shows no menu to the page reader.
		_add_entries(found, page.entries, 'dormitory entry', follow=not page.with_page)
		return found

	async def _scholarships(self, client: httpx.AsyncClient, url: str) -> tuple[Source, ...]:
		async def get(address: str) -> bytes:
			return (await _get(client, address, MAX_FILE_BYTES))[1]

		try:
			page = await scholarships.read(get, url)
		except scholarships.Unreadable as e:
			raise SourceError('unreadable', str(e)) from None
		if page.listed:
			return _listed(page)
		found = _Found(page.url, page.title, unseen=list(page.unseen))
		found.links = [SourceLink(_clip(f'홈페이지 {address}', LINK_LABEL), address) for address in page.homepages]
		_add_entries(found, page.entries, 'scholarship')
		return _shares(found)

	async def _page(self, loader: _Loader, page: _Html, deadline: float) -> _Found:
		found = _Found(page.url, page.title, pieces=page.pieces, links=page.links, unseen=page.unseen)
		found.text_part = ('page', page.title or page.url, page.detail)
		images = page.images_to_read
		if len(page.images) > len(images):
			found.unseen.append(f'images {len(images)} to {len(page.images) - 1} were not read')
		files, extra = page.files_to_read, page.files[MAX_FILES:]
		found.unseen += [f"attachment '{link.label}' was not opened: too many attachments" for link in extra]
		results = await _within(
			deadline,
			*(_picture(loader, url, i, page.url) for i, url in enumerate(images)),
			*(self._attachment(loader, link, page.url) for link in files),
		)
		for i, result in enumerate(results[: len(images)]):
			if isinstance(result, Part):
				found.pictures.append(result)
				if result.partial:
					found.unseen.append(f'the lower end of image {i} was not read: it is too tall')
			elif result != '':
				found.unseen.append(f'image {i} {result or "was not loaded in time"}')
		room = SHARE_CHARS - len(next(iter(_chunks(found.pieces)), ('', 0, 0))[0])
		included: list[Document] = []
		unopened = list(extra)
		for link, result in zip(files, results[len(images) :], strict=True):
			if result is None or isinstance(result, str):
				found.unseen.append(f"attachment '{link.label}' {result or 'was not loaded in time'}")
				unopened.append(link)
				continue
			documents, unread = result
			found.unseen += unread
			long = False
			for document in documents:
				text = document.text
				if len(text) > room:
					long = True
					found.unseen.append(f"'{_clip(document.name, 120)}' was not read because it is long")
					continue
				room -= len(text)
				included.append(document)
				found.links += _document_links(document)
				found.unseen += [f'{_clip(document.name, 120)}: {note}' for note in document.notes]
				if text:
					found.documents.append(_document_part(document, text))
			if long:
				unopened.append(SourceLink(_clip(link.label, LINK_LABEL - len(LONG_FILE)) + LONG_FILE, link.url, True))
		found.links[:0] = unopened
		await self._visuals(found, included, deadline)
		return found

	async def _attachment(self, loader: _Loader, link: SourceLink, referer: str) -> tuple[list[Document], list[str]] | str:
		"""The documents in one linked file (several for a ZIP) and what was left out of it, or why it failed."""
		if not link.url.startswith(('http://', 'https://')):
			return 'opens only in a browser'
		try:
			file = self._files.get(link.url)
			if file is None:
				got = loader.kept(link.url, referer) or await loader.load(link.url, MAX_FILE_BYTES, referer)
				self._files[link.url] = file = _File(*got, link.label)
			read = await asyncio.to_thread(_parse, file, link.label)
			loader.keep(file.url, referer)
			return read
		except SourceError as e:
			return f'could not be downloaded: {e.kind}, {e.detail}'
		except Exception as e:  # one bad file must not lose the page and the other files
			return f'could not be read: {getattr(e, "kind", type(e).__name__)}'

	async def _visuals(self, found: _Found, documents: Sequence[Document], deadline: float) -> None:
		"""The scanned pages and pictures of the documents, as far as the tile budget and the time go."""
		budget = MAX_SHARES * SHARE_TILES - sum(len(p.tiles) for p in found.pictures)
		done: list[list[Part | str]] = [[] for _ in documents]

		async def read(document: Document, into: list[Part | str]) -> bool:
			used = 0
			for n, visual in enumerate(document.visuals):
				if used >= budget:
					into.append(f'{len(document.visuals) - n} more pictures of {_clip(document.name, 120)} were not read')
					break
				part = await asyncio.to_thread(_visual, document, visual)
				into.append(part)
				used += len(part.tiles) if isinstance(part, Part) else 0
			return True

		finished = await _within(deadline, *(read(d, into) for d, into in zip(documents, done, strict=True)))
		for document, results, complete in zip(documents, done, finished, strict=True):
			for result in results:
				if isinstance(result, Part):
					found.pictures.append(result)
					if result.partial:
						found.unseen.append(f'the lower end of {result.label} was not read: it is too tall')
				elif result:
					found.unseen.append(result)
			if not complete:
				found.unseen.append(f'some pictures of {_clip(document.name, 120)} were not read in time')


async def public_bytes(url: str, cap: int = MAX_FILE_BYTES) -> bytes:
	"""The body at a public address, fetched with every check a page gets. No cookie is ever sent. Raises SourceError."""
	try:
		url = safe_url_string(url.strip())
	except ValueError:
		raise SourceError('blocked', 'not a URL that can be opened') from None
	async with _client(PublicTransport()) as client:
		return (await _get(client, url, cap))[1]


async def read_data(data: bytes, url: str, label: str) -> tuple[list[Document], list[str]]:
	"""Every document in a file the caller already has, and notes that name what was not read. Raises DocumentError."""
	try:
		documents, notes = await _whole(_File(url, data, label), label)
	except DocumentError:
		raise
	except TimeoutError:
		raise DocumentError('limit', 'the file was not read in time') from None
	except Exception as e:  # each parser raises its own types when a file is damaged
		raise DocumentError('malformed', f'the file could not be read: {type(e).__name__}') from e
	left_out = [f'{_clip(d.name, 120)}: {note}' for d in documents for note in d.notes if not isinstance(note, Aside)]
	return documents, notes + left_out


def picture_tiles(data: bytes) -> tuple[tuple[Tile, ...], bool]:
	"""A picture cut into the tiles a model sees, none for a blank one, and whether it goes on below them. Raises VisionError."""
	return _pictured(data)[1:]


async def public_addresses(url: str) -> list[str]:
	"""web_tools' public address check, plus DNS: every address the host resolves to must be global. IPv4 first."""
	try:
		check_public(url)
		parts = urlsplit(url)
		port = parts.port
	except (web_tools.PageError, ValueError):
		raise SourceError('blocked', 'this is not a public address') from None
	try:
		infos = await asyncio.get_running_loop().getaddrinfo(parts.hostname, port, type=socket.SOCK_STREAM)
	except (OSError, UnicodeError):
		raise SourceError('network', 'the host name does not resolve') from None
	addresses = {ipaddress.ip_address(info[4][0]) for info in infos}
	for address in addresses:
		if address in NAT64 or not (getattr(address, 'ipv4_mapped', None) or address).is_global:
			raise SourceError('blocked', 'this is not a public address')
	return [str(address) for address in sorted(addresses, key=lambda a: a.version)]


class _Pool:
	"""The connections to one host name. A pool for several would reuse one whose certificate was checked for another name."""

	def __init__(self, transport: httpx.AsyncBaseTransport) -> None:
		self.transport = transport
		self.used: float | None = None  # when its latest request began

	async def send(self, request: httpx.Request) -> httpx.Response:
		self.used = time.monotonic()
		return await self.transport.handle_async_request(request)


class PublicTransport(httpx.AsyncBaseTransport):
	"""Checks each request's host and connects to the checked address, so the name cannot resolve differently in between."""

	def __init__(self, inner: httpx.AsyncBaseTransport | None = None) -> None:
		self._inner = inner
		self._pools: dict[str, _Pool] = {}
		self._replaced: list[_Pool] = []  # somebody may still read from them

	@cached_property
	def _tls(self) -> ssl.SSLContext:
		return httpx.create_ssl_context()

	async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
		await self._close_unused()
		host = request.url.host
		failure: httpx.TransportError | None = None
		for address in await public_addresses(str(request.url)):
			pinned = httpx.Request(
				request.method,
				request.url.copy_with(host=address),
				headers=request.headers,  # with the Host the client asked for
				stream=request.stream,
				extensions={**request.extensions, 'sni_hostname': host},
			)
			try:
				return await self._send(host, pinned)
			except (httpx.ConnectError, httpx.ConnectTimeout) as error:
				failure = error
		raise failure or httpx.ConnectError('no address')

	async def _send(self, host: str, request: httpx.Request) -> httpx.Response:
		pool = self._pool(host)
		again = pool.used is not None and request.method == 'GET'
		try:
			return await pool.send(request)
		except (httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError):
			if not again:
				raise
		# A site can close a connection in the very moment in which we use it again. Then a new one brings the page.
		return await self._pool(host, other_than=pool).send(request)

	def _pool(self, host: str, other_than: _Pool | None = None) -> _Pool:
		pool = self._pools.get(host)
		if pool is None or pool is other_than:
			self._replaced += [pool] if pool else []
			limits = httpx.Limits(max_keepalive_connections=HOST_REQUESTS, keepalive_expiry=KEEP_ALIVE)
			pool = self._pools[host] = _Pool(self._inner or httpx.AsyncHTTPTransport(verify=self._tls, limits=limits))
		return pool

	async def _close_unused(self) -> None:
		"""A server that runs for weeks meets many hosts. After this time no request can still be reading, and nothing is reused."""
		since = time.monotonic() - REQUEST_SECONDS - KEEP_ALIVE
		unused = [pool for pool in [*self._pools.values(), *self._replaced] if pool.used is not None and pool.used < since]
		self._pools = {host: pool for host, pool in self._pools.items() if pool not in unused}
		self._replaced = [pool for pool in self._replaced if pool not in unused]
		for pool in unused:
			await pool.transport.aclose()

	async def aclose(self) -> None:
		pools = [*self._pools.values(), *self._replaced]
		self._pools, self._replaced = {}, []
		for pool in pools:
			await pool.transport.aclose()


def _client(connections: httpx.AsyncBaseTransport) -> httpx.AsyncClient:
	return httpx.AsyncClient(transport=connections, timeout=REQUEST_SECONDS, headers={'User-Agent': 'Mozilla/5.0'})


async def _get(
	client: httpx.AsyncClient, url: str, cap: int, referer: str = '', form: dict[str, str] | None = None
) -> tuple[str, bytes]:
	"""The final address and body. Redirects are followed by hand, so each hop is a new request with its own check.

	A `form` is posted, which only the addresses that dorm.py names may receive.
	"""
	# A POST can change something on a site, so it goes only where it is known to read.
	if form is not None and url not in dorm.READ_BY_POST:
		raise SourceError('blocked', 'nothing is posted to this address')
	method = 'GET' if form is None else 'POST'
	for _ in range(MAX_REDIRECTS + 1):
		if _for_the_student(url):
			raise SourceError('blocked', 'this address is for the student to open, not for the app')
		host = urlsplit(url).netloc.lower()
		limit = _LIMITS.setdefault(asyncio.get_running_loop(), {}).setdefault(host, asyncio.Semaphore(HOST_REQUESTS))
		headers = {'Referer': urldefrag(referer)[0]} if referer and urlsplit(referer).netloc.lower() == host else {}
		try:
			async with (
				limit,
				asyncio.timeout(REQUEST_SECONDS),
				client.stream(method, url, data=form, headers=headers) as response,
			):
				if response.has_redirect_location:
					if form is not None:
						raise SourceError('blocked', 'a posted request is not sent on to another address')
					url = safe_url_string(urljoin(url, response.headers['location']))
					continue
				if not response.is_success:
					raise SourceError('http', f'HTTP {response.status_code}')
				body = bytearray()
				async for chunk in response.aiter_bytes():
					body += chunk
					if len(body) > cap:
						raise SourceError('unreadable', f'over the {cap // 1_000_000} MB limit')
				return url, bytes(body)
		except (TimeoutError, httpx.TimeoutException):
			raise SourceError('timeout', 'the server did not answer in time') from None
		except (httpx.HTTPError, httpx.InvalidURL, ValueError) as e:
			raise SourceError('network', type(e).__name__) from None
	raise SourceError('network', 'too many redirects')


def _add_entries(found: _Found, entries: Sequence[library.Entry], detail: str, follow: bool = True) -> None:
	for entry in entries:
		cut = len(entry.text) > SHARE_CHARS
		text = _clip(entry.text, SHARE_CHARS)
		found.entries.append(Part('page', _clip(entry.label, 200), entry.url, detail, text=text, partial=cut))
		# So a reader of a list can follow one of its things, such as a notice.
		if follow and entry.url != found.url and not _for_the_student(entry.url):
			found.links.append(SourceLink(_clip(entry.label, LINK_LABEL), entry.url))


def _all_kept(loader: _Loader, page: _Html) -> bool:
	"""Whether nothing on this page has to be downloaded. If something does, the page is loaded too, because some sites give a file
	only to a visitor of its notice."""
	behind = [*page.images_to_read, *(link.url for link in page.files_to_read)]
	return all(
		loader.kept(url, page.url) for url in behind if url.startswith(('http://', 'https://')) and not _for_the_student(url)
	)


def for_browser(url: str) -> bool:
	"""Whether the browser agent may open this address."""
	try:
		return httpx.URL(url).host.rstrip('.') not in NOT_FOR_BROWSER
	except httpx.InvalidURL:
		return False  # Chrome could not open it either


def _for_the_student(url: str) -> bool:
	try:
		target = httpx.URL(url)  # resolves dot segments and percent codes as the request would
	except httpx.InvalidURL:
		return False  # it cannot be requested either
	host = target.host.rstrip('.')
	first = next(filter(None, target.path.lower().split('/')), '')
	return (host, '') in STUDENT_ONLY or (host, first) in STUDENT_ONLY


async def _within(deadline: float, *jobs: Coroutine[Any, Any, Any]) -> list[Any]:
	"""Each job's result, or None for one still running at the deadline. No job outlives this call."""
	tasks = [asyncio.ensure_future(job) for job in jobs]
	try:
		if tasks:
			await asyncio.wait(tasks, timeout=max(0, deadline - asyncio.get_running_loop().time()))
		return [task.result() if task.done() else None for task in tasks]
	finally:
		for task in tasks:
			task.cancel()
		await asyncio.gather(*tasks, return_exceptions=True)


def _read_html(data: bytes, url: str) -> _Html:
	page = web_tools.parse_page(data, url)
	forwards_to = '' if page.text or page.images else page.forwards_to
	if not forwards_to.startswith(('http://', 'https://')) or forwards_to == url:
		forwards_to = ''
	pieces = [section.text for section in page.sections]
	images = [image.url for image in page.images]
	unseen = []
	for i, panel in enumerate(page.panels):
		if panel.active is not False or panel.area in ('nav', 'footer'):
			continue
		try:
			tab = page.panel(i)
		except web_tools.PageError:
			unseen.append(f"tab '{panel.label}' loads only in a browser")
			continue
		offset = len(images)
		texts = [re.sub(r'\[image (\d+)', lambda m: f'[image {int(m[1]) + offset}', s.text) for s in tab.sections]
		images += [image.url for image in tab.images]
		if texts:
			pieces += [f'## [tab] {panel.label}\n\n{texts[0]}', *texts[1:]]
	if page.login_form:
		unseen.append('this page has a login form: content behind it was not read')
	if page.doc.find('.//frameset') is not None:
		unseen.append('this is a frameset page: its content is in the frames listed in its links')
	elif not pieces and not images and not forwards_to:
		unseen.append('no main text was found on this page')
	here = urldefrag(page.url)[0]
	files = [
		SourceLink(_clip(link.text or page.title or link.url, 200), link.url, True)
		for link in page.links
		if link.file and link.area in ('main', 'page') and urldefrag(link.url)[0] != here
	]
	frames = [
		SourceLink(_clip(f'frame: {frame.title}', LINK_LABEL), frame.url)
		for frame in page.frames
		if urlsplit(frame.url).netloc == urlsplit(url).netloc
	]
	attached = {link.url for link in files}
	seen = {here}
	links = []
	for link in [*frames, *(x for area in ('main', 'page', 'nav') for x in page.links if x.area == area)]:
		target = urldefrag(link.url)[0]
		if link.url in attached or target in seen:
			continue
		seen.add(target)
		links.append(link if isinstance(link, SourceLink) else SourceLink(_clip(link.text, LINK_LABEL), link.url, link.file))
	detail = f'http · {len(pieces)} sections · {len(images)} images · {len(files)} file links · {len(page.panels)} panels'
	return _Html(page.url, page.title, pieces, images, files, links, unseen, forwards_to, detail)


def _parse(file: _File, label: str) -> tuple[list[Document], list[str]]:
	result = document_reader.read_document(file.data, file.url, label or None)
	if not isinstance(result, Archive):
		return [result], []
	documents = []
	unread = [f'{_clip(result.name, 120)}: {note}' for note in result.notes]
	for i, member in enumerate(result.members):
		name = _clip(f'{result.name}/{member.name}', 160)
		if i >= MAX_MEMBERS:
			unread.append(f"'{name}' was not opened: only {MAX_MEMBERS} files of a ZIP are")
			continue
		try:
			documents.append(result.open(i))
		except (DocumentError, ValueError) as e:
			unread.append(f"'{name}' could not be read: {getattr(e, 'kind', 'invalid file')}")
	return documents, unread


async def _whole(file: _File, label: str) -> tuple[list[Document], list[str]]:
	async with asyncio.timeout(FILE_SECONDS):
		return await asyncio.to_thread(_parse, file, label)


def _read_direct(file: _File, label: str) -> tuple[_Found, list[Document]]:
	"""A file opened by its own address: all of its text, split over the shares."""
	try:
		documents, unread = _parse(file, label or file.name)
	except (DocumentError, ValueError) as e:
		raise SourceError('unreadable', f'the file could not be read: {getattr(e, "kind", "invalid file")}') from None
	title = _clip(label or file.name or (documents[0].name if documents else file.url), 200)
	found = _Found(file.url, title, unseen=unread)
	for document in documents:
		pieces = [section.text for section in document.sections]
		if pieces and len(documents) > 1:
			pieces[0] = f'## [file] {document.name}\n\n{pieces[0]}'
		found.pieces += pieces
		found.links += _document_links(document)
		found.unseen += [f'{_clip(document.name, 120)}: {note}' for note in document.notes]
		found.partial = found.partial or bool(document.notes)
	form = documents[0].format if len(documents) == 1 else 'zip'
	found.text_part = ('document', title, f'{form} · {len(found.pieces)} sections')
	return found, documents


def _document_part(document: Document, text: str) -> Part:
	detail = f'{document.format} · {len(document.sections)} sections'
	return Part('document', _clip(document.name, 200), document.url, detail, text=text, partial=bool(document.notes))


def _document_links(document: Document) -> list[SourceLink]:
	return [SourceLink(_clip(link.text, LINK_LABEL), link.url) for link in document.links]


async def _picture(loader: _Loader, url: str, i: int, referer: str) -> Part | str:
	"""The picture as a part, '' when it is one solid colour, or why it failed."""
	try:
		final, data = loader.kept(url, referer) or await loader.load(url, tiles.MAX_BYTES, referer)
		part = await asyncio.to_thread(_image_part, data, f'image {i}', final)
		loader.keep(final, referer)
		return part
	except SourceError as e:
		return f'could not be downloaded: {e.kind}, {e.detail}'
	except tiles.VisionError:
		return 'could not be read: not a readable picture'


def _visual(document: Document, visual: Visual) -> Part | str:
	try:
		return _image_part(visual.image_bytes(), _clip(visual.label, 200), visual.source_url)
	except Exception as e:  # pdfium, zip and Pillow each raise their own types; one bad picture must not lose the rest
		return f'{_clip(visual.label, 200)} could not be read: {type(e).__name__}'


def _pictured(data: bytes) -> tuple[tuple[int, int], tuple[Tile, ...], bool]:
	"""The size of a picture, its tiles that are not blank, and whether it was too tall to cover."""
	image = tiles.decode(data)
	plan = tiles.plan(image, None)
	boxes = [box for box in plan.tiles if not tiles.blank(image, box)]
	return image.size, tuple(tiles.cut(image, boxes)), plan.unread is not None


def _image_part(data: bytes, label: str, url: str) -> Part | str:
	(width, height), tiles, partial = _pictured(data)
	if not tiles:
		return ''
	detail = f'{width}x{height} px · {len(tiles)} tiles'
	return Part('image', label, url, detail, tiles=tiles, image=b'' if partial else data, partial=partial)


def _chunks(pieces: Sequence[str]) -> list[tuple[str, int, int]]:
	"""Sections packed into texts of at most SHARE_CHARS: (text, first section, last section), counted from 1."""
	chunks: list[tuple[str, int, int]] = []
	for n, piece in enumerate(pieces, 1):
		for start in range(0, len(piece), SHARE_CHARS):
			part = piece[start : start + SHARE_CHARS]
			if chunks and len(chunks[-1][0]) + 2 + len(part) <= SHARE_CHARS:
				text, first, _ = chunks[-1]
				chunks[-1] = (f'{text}\n\n{part}', first, n)
			else:
				chunks.append((part, n, n))
	return chunks


def _shares(found: _Found) -> tuple[Source, ...]:
	chunks = _chunks(found.pieces)
	kind, label, detail = found.text_part
	unseen = list(found.unseen)
	partial = found.partial
	if len(chunks) > MAX_SHARES:
		unseen.append(f'sections {chunks[MAX_SHARES][1]} to {len(found.pieces)} of {_clip(label, 120)} were not read')
		chunks, partial = chunks[:MAX_SHARES], True
	bins: list[list[Part]] = [[]]
	dropped = []
	for picture in found.pictures:
		if sum(len(p.tiles) for p in bins[-1]) + len(picture.tiles) > SHARE_TILES:
			if len(bins) == MAX_SHARES:
				dropped.append(picture.label)
				continue
			bins.append([])
		bins[-1].append(picture)
	if dropped:
		unseen.append(f'over the picture budget, not read: {", ".join(dropped)}')
	unique: dict[str, SourceLink] = {}
	for link in found.links:
		if link.url.startswith(('http://', 'https://')):
			unique.setdefault(link.url, link)
	links = tuple(unique.values())
	if len(links) > MAX_LINKS:
		unseen.append(f'{len(links) - MAX_LINKS} more links are not listed')
	texts: list[list[Part]] = [
		[Part(kind, _clip(label, 200), found.url, _clip(detail, 240), text=text, partial=partial)] for text, _, _ in chunks
	]
	left_out = []
	for entry in found.entries:
		if texts and sum(len(p.text) + 2 for p in texts[-1]) + len(entry.text) <= SHARE_CHARS:
			texts[-1].append(entry)
		elif len(texts) < MAX_SHARES:
			texts.append([entry])
		else:
			left_out.append(entry.label)
	if left_out:
		unseen.append(_clip(f'over the text budget, not read: {", ".join(left_out)}', 1000))
	total = max(len(texts), len(bins))
	shares = []
	for i in range(total):
		parts = list(texts[i]) if i < len(texts) else []
		if i == 0:
			parts += found.documents
		parts += bins[i] if i < len(bins) else []
		listed = links[:MAX_LINKS] if i == 0 else ()
		shares.append(Source(found.url, _clip(found.title, 200), tuple(parts), listed, tuple(unseen), (i + 1, total)))
	return tuple(shares)


def _listed(page: scholarships.ScholarshipPage) -> tuple[Source, ...]:
	"""A long list, shared evenly, so that none of its readers runs out of time. Each one can follow the links of its own entries.

	Every entry is a part with its own address. So a quote cannot mix two of them, and a student finds the one that is meant.
	"""
	readers = min(MAX_SHARES, math.ceil(len(page.listed) / LISTED))
	each = math.ceil(len(page.listed) / readers)
	shares: list[list[Part]] = []
	room = 0
	for entry in page.listed:
		size = len(entry.title) + len(entry.text)
		if size > room or len(shares[-1]) == each:
			if len(shares) == MAX_SHARES:
				break
			shares.append([])
			room = SHARE_CHARS - len(page.head)
		shares[-1].append(Part('page', entry.title, entry.url, 'entry of a list', text=entry.text))
		room -= size
	unseen = page.unseen
	if left_out := len(page.listed) - sum(map(len, shares)):
		unseen += (f'the last {left_out} entries of the list: it is too long',)
	names = {entry.url: entry.organisation for entry in page.listed}
	return tuple(
		Source(
			page.url,
			page.title,
			(Part('page', page.title, page.url, f'list · {len(share)} entries', text=page.head), *share),
			tuple(SourceLink(_clip(names[url], LINK_LABEL), url) for url in dict.fromkeys(part.url for part in share)),
			unseen,
			(n, len(shares)),
			is_list=True,
		)
		for n, share in enumerate(shares, 1)
	)


def _clip(text: str, n: int) -> str:
	return text if len(text) <= n else text[: n - 1] + '…'
