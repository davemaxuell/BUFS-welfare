"""Where notices come from: the boards, the one list of them, and the polite HTTP they share.

A Board is the only thing the rest of the package knows about a source: its id, its label in two languages, and a reader
that knows the site's markup or JSON. Readers return domain types (Post, Page or GONE) and raise Unreadable for anything
else; no regex, URL shape or httpx type leaves this module.

Adding a board on a known site is one line in BOARDS. Adding a site is one reader class here (for example a JSON reader
for dorm.bufs.ac.kr, see the survey in docs/features/notices.md) and its lines in BOARDS.
"""

from __future__ import annotations

import asyncio
import html
import logging
import re
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal, NamedTuple, Protocol

import httpx
from pydantic import BaseModel, ConfigDict, Field

from ._state import GONE, BoardId, NoticeKey, Page, Post

logger = logging.getLogger('notices')

SITE = 'https://www.bufs.ac.kr'
LIBRARY_SITE = 'https://library.bufs.ac.kr'
USER_AGENT = 'Mozilla/5.0 (compatible; bufs-notice-check/1.0)'
GAP = 0.5  # seconds between two requests to one host
MAX_IMAGES = 3
MAX_IMAGE_BYTES = 4_000_000
IMAGE_TYPES = ('image/png', 'image/jpeg', 'image/webp')
MAX_TEXT = 3000


class Unreadable(Exception):
	"""A list or a page could not be read: an HTTP error, a timeout, or markup the reader does not recognise."""


class Label(NamedTuple):
	ko: str
	en: str


class Listed(NamedTuple):
	"""One row of a list page, in the site's own terms."""

	native_id: str
	title: str
	posted: date
	pinned: bool


class Web:
	"""The one HTTP client. Spaces requests to a host GAP apart (concurrent callers queue), and turns every transport or
	status error into Unreadable."""

	def __init__(self, http: httpx.AsyncClient) -> None:
		self._http = http
		self._turns: dict[str, asyncio.Lock] = {}
		self._last: dict[str, float] = {}

	async def get(self, url: str, **params: Any) -> httpx.Response:
		return await self._send('GET', url, params=params or None)

	async def post(self, url: str, data: dict[str, str]) -> httpx.Response:
		"""For JSON sites that list with a form POST (dorm.bufs.ac.kr)."""
		return await self._send('POST', url, data=data)

	async def images(self, page: Page) -> list[Any]:
		"""page.images as pydantic_ai BinaryContent: png, jpeg or webp up to MAX_IMAGE_BYTES. One that fails is skipped
		with a warning; it never fails the post."""
		from pydantic_ai import BinaryContent

		images = []
		for url in page.images:
			try:
				response = await self.get(url)
			except Unreadable as e:
				logger.warning('could not fetch an image: %s', e)
				continue
			kind = response.headers.get('content-type', '').split(';')[0]
			if kind in IMAGE_TYPES and len(response.content) <= MAX_IMAGE_BYTES:
				images.append(BinaryContent(data=response.content, media_type=kind, vendor_metadata={'detail': 'high'}))
		return images

	async def _send(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
		host = httpx.URL(url).host
		async with self._turns.setdefault(host, asyncio.Lock()):
			await asyncio.sleep(max(0.0, self._last.get(host, 0.0) + GAP - time.monotonic()))
			try:
				response = await self._http.request(method, url, **kwargs)
				response.raise_for_status()
			except httpx.HTTPError as e:
				raise Unreadable(f'{url}: {e or type(e).__name__}') from e
			finally:
				self._last[host] = time.monotonic()
		return response


@asynccontextmanager
async def web() -> AsyncIterator[Web]:
	async with httpx.AsyncClient(headers={'User-Agent': USER_AGENT}, timeout=20, follow_redirects=True) as http:
		yield Web(http)


class Reader(Protocol):
	"""What a site must answer. One instance per board."""

	async def listing(self, web: Web, page: int, today: date) -> list[Listed]:
		"""List page `page` (1 is the newest), pinned rows included. A page past the end is an empty list."""
		...

	async def open(self, web: Web, native_id: str) -> Page | Literal['gone']:
		"""The post's own page, or GONE when the site says it was removed. Raises Unreadable otherwise."""
		...

	def url(self, native_id: str) -> str:
		"""Where a student reads the post."""
		...

	def well_formed(self, native_id: str) -> bool:
		"""Whether `native_id` looks like one of this site's post ids. Text from a client reaches url() and open() only after
		this says yes, so it can never add to the address."""
		...


@dataclass(frozen=True)
class Board:
	id: BoardId
	label: Label
	reader: Reader

	def post(self, row: Listed) -> Post:
		"""The only way to make a Post, so a key always names its board."""
		return Post(
			key=NoticeKey(f'{self.id}:{row.native_id}'),
			board=self.id,
			native_id=row.native_id,
			title=row.title,
			posted=row.posted,
			pinned=row.pinned,
		)

	async def listing(self, web: Web, page: int, today: date) -> list[Post]:
		return [self.post(row) for row in await self.reader.listing(web, page, today)]

	async def open(self, web: Web, post: Post) -> Page | Literal['gone']:
		return await self.reader.open(web, post.native_id)

	def url(self, post: Post) -> str:
		return self.reader.url(post.native_id)


# ───────────────────────────────────────────── gnuboard, as on www.bufs.ac.kr

ROW = re.compile(r'<tr class="([^"]*)">(.*?)</tr>', re.S)
LINK = re.compile(r'wr_id=(\d+)(?:&amp;[^"]*)?" class="view-link"[^>]*>(.*?)</a>', re.S)  # a list page past 1 adds &amp;page=N
WHEN = re.compile(r'<span class="date">([^<]*)</span>')
FULL_DATE = re.compile(r'(\d{4})\.\s*(\d{1,2})\.\s*(\d{1,2})')
GNU_ID = re.compile(r'[1-9][0-9]{0,9}')  # \d would also take digits of other scripts
GONE_TEXT = '글이 존재하지 않습니다'
TITLE = re.compile(r'<div id="bo_v_title">(.*?)</div>', re.S)
FILES = re.compile(r'<section class="fileDownload">(.*?)</section>', re.S)
FILE_NAME = re.compile(r'<a [^>]*>(.*?)</a>', re.S)
BODY_START = '<div id="bo_v_con">'
BODY_ENDS = ('<div id="view-btn-set"', '<section id="bo_v_info"', '</article>')
IMAGE = re.compile(r'<img[^>]+src="([^"]+)"')


def text_of(markup: str) -> str:
	return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', markup))).strip()


def parse_board(page: str, today: date) -> list[Listed]:
	posts = []
	for row_class, row in ROW.findall(page):
		link, when = LINK.search(row), WHEN.search(row)
		if not link or not when:
			continue
		full = FULL_DATE.search(when.group(1))
		# A post from today shows a time or "n시간 전" instead of a date.
		posted = date(*map(int, full.groups())) if full else today
		posts.append(
			Listed(native_id=link.group(1), title=text_of(link.group(2)), posted=posted, pinned='bo_notice' in row_class)
		)
	return posts


def images_in(markup: str, site: str) -> list[str]:
	"""The pictures in `markup`, made absolute and kept only on `site`, at most MAX_IMAGES."""
	images = [html.unescape(src) for src in IMAGE.findall(markup)]
	images = [src if src.startswith('http') else site + src for src in images]
	return [src for src in images if src.startswith(site + '/')][:MAX_IMAGES]


def parse_post(page: str, site: str) -> Page | Literal['gone']:
	"""GONE when the post has been removed. Raises ValueError on a page that is neither, so a kept notice is not lost to a
	broken page."""
	if GONE_TEXT in page:
		return GONE
	start, title = page.find(BODY_START), TITLE.search(page)
	if start < 0 or not title:
		raise ValueError('not a post page')
	body = page[start + len(BODY_START) :]
	ends = [i for i in (body.find(end) for end in BODY_ENDS) if i >= 0]
	body = body[: min(ends)] if ends else body
	files = FILES.search(page)
	return Page(
		title=text_of(title.group(1)),
		text=text_of(body)[:MAX_TEXT],
		files=[text_of(name) for name in FILE_NAME.findall(files.group(1))] if files else [],
		images=images_in(body, site),
	)


@dataclass(frozen=True)
class Gnuboard:
	"""A gnuboard 5 board: list at /bbs/board.php?bo_table=X&page=N, post at ...&wr_id=N."""

	site: str
	table: str

	async def listing(self, web: Web, page: int, today: date) -> list[Listed]:
		"""A row without a full date is from today, as now."""
		response = await web.get(f'{self.site}/bbs/board.php', bo_table=self.table, page=page)
		return parse_board(response.text, today)

	async def open(self, web: Web, native_id: str) -> Page | Literal['gone']:
		"""Images are made absolute and kept only on `site`, at most MAX_IMAGES; text is cut at MAX_TEXT."""
		url = self.url(native_id)
		response = await web.get(url)
		try:
			return parse_post(response.text, self.site)
		except ValueError as e:
			raise Unreadable(f'{url}: {e}') from e

	def url(self, native_id: str) -> str:
		return f'{self.site}/bbs/board.php?bo_table={self.table}&wr_id={native_id}'

	def well_formed(self, native_id: str) -> bool:
		return GNU_ID.fullmatch(native_id) is not None


# ───────────────────────────────────────────── Pyxis, as on library.bufs.ac.kr

PYXIS_ROWS = 20
PYXIS_GONE = ('error.idNotFound', 'warning.bulletin.privateBulletin')


class _Wire(BaseModel):
	# A post's JSON names writers and commenters, and a validation error would otherwise quote it into the log.
	model_config = ConfigDict(hide_input_in_errors=True)


class _Answer(_Wire):
	"""Every Pyxis answer is HTTP 200; `success` and `code` tell them apart."""

	success: bool
	code: str = ''
	data: Any = None


class _Row(_Wire):
	id: int
	title: str
	dateCreated: datetime
	isPrivate: bool


class _Rows(_Wire):
	rows: list[_Row] = Field(alias='list')


class _File(_Wire):
	logicalName: str


class _Bulletin(_Wire):
	title: str
	content: str | None
	attachments: list[_File]
	patron: Any  # no default: an answer that does not say who wrote the post is not one to read


@dataclass(frozen=True)
class Pyxis:
	"""A bulletin board of a Pyxis library system: JSON at /pyxis-api/1, the post a student reads at /{path}/{id}."""

	site: str
	board: int
	path: str

	async def listing(self, web: Web, page: int, today: date) -> list[Listed]:
		"""Private rows are left out. Page 1 also asks which posts are pinned; that answer only marks rows of the list."""
		url = f'{self.site}/pyxis-api/1/bulletin-boards/{self.board}/bulletins'
		rows = await self._rows(web, url, offset=(page - 1) * PYXIS_ROWS, max=PYXIS_ROWS)
		pinned: set[int] = set()
		if page == 1 and rows:
			pinned = {row.id for row in await self._rows(web, url, onlyNoticableBulletin='true', max=PYXIS_ROWS)}
		return [
			Listed(str(row.id), ' '.join(row.title.split()), row.dateCreated.date(), row.id in pinned)
			for row in rows
			if not row.isPrivate
		]

	async def open(self, web: Web, native_id: str) -> Page | Literal['gone']:
		"""The address also opens the other boards, students' questions included. A post a student wrote is GONE, so it can
		never enter the app through a made-up key."""
		url = f'{self.site}/pyxis-api/1/bulletins/{native_id}'
		response = await web.get(url)
		try:
			answer = _Answer.model_validate_json(response.content)
			if not answer.success:
				if answer.code in PYXIS_GONE:
					return GONE
				raise ValueError(answer.code or 'refused')
			post = _Bulletin.model_validate(answer.data)
		except ValueError as e:
			raise Unreadable(f'{url}: {e}') from e
		if post.patron is not None:
			return GONE
		content = post.content or ''
		return Page(
			title=' '.join(post.title.split()),
			text=text_of(content)[:MAX_TEXT],
			files=[file.logicalName for file in post.attachments],
			images=images_in(content, self.site),
		)

	def url(self, native_id: str) -> str:
		return f'{self.site}/{self.path}/{native_id}'

	def well_formed(self, native_id: str) -> bool:
		return GNU_ID.fullmatch(native_id) is not None

	async def _rows(self, web: Web, url: str, **params: Any) -> list[_Row]:
		response = await web.get(url, **params)
		try:
			answer = _Answer.model_validate_json(response.content)
			if not answer.success:
				raise ValueError(answer.code or 'refused')
			if answer.data is None and answer.code == 'success.noRecord':
				return []
			return _Rows.model_validate(answer.data).rows
		except ValueError as e:
			raise Unreadable(f'{url}: {e}') from e


def _gnuboard(table: str, ko: str, en: str) -> Board:
	return Board(BoardId(f'www.{table}'), Label(ko, en), Gnuboard(SITE, table))


# Staff and faculty hiring (notice_rec) and tenders (notice_bid) are left out: they are not for students.
BOARDS: tuple[Board, ...] = (
	_gnuboard('notice_uni', '일반공지', 'General'),
	_gnuboard('notice_aca', '학사공지', 'Academic'),
	_gnuboard('notice_sch', '장학공지', 'Scholarships'),
	_gnuboard('notice_eve', '행사·특강', 'Events & talks'),
	_gnuboard('notice_emp', '취업·현장실습', 'Jobs & internships'),
	_gnuboard('notice_stu', '학생회 행사', 'Student council'),
	_gnuboard('notice_disabled', '장애대학생지원', 'Disability support'),
	Board(BoardId('library.notice'), Label('도서관', 'Library'), Pyxis(LIBRARY_SITE, 23, 'library-guide/bulletins/notice')),
)
BY_ID: dict[BoardId, Board] = {board.id: board for board in BOARDS}
assert len(BY_ID) == len(BOARDS) and not any(':' in board.id for board in BOARDS), 'board ids must be unique and colon-free'
