"""The university library's public pages (library.bufs.ac.kr), read from the JSON behind them.

The site is a script that shows nothing to the page reader. READERS pairs the address of each public page with the function
that reads what a student would see there. Nothing here signs in, and nothing reads another student's words.
"""

from __future__ import annotations

import asyncio
import html
import re
from collections.abc import Awaitable, Callable, Coroutine
from contextlib import suppress
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import partial
from typing import Any, Generic, TypeVar
from urllib.parse import parse_qs, quote, urljoin, urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

SITE = 'https://library.bufs.ac.kr'
SOURCE = '중앙도서관'  # its name among the search sources

Get = Callable[[str], Awaitable[bytes]]  # one public GET; its own errors pass through


class Unreadable(Exception):
	"""The library answered with something that is not the page. Never raised for a search that found nothing."""


@dataclass(frozen=True)
class Entry:
	"""One thing on a page, such as one book. A quote never crosses entries, so facts of two books cannot be joined."""

	label: str
	text: str
	url: str  # where a student opens it


@dataclass(frozen=True)
class LibraryPage:
	url: str
	title: str
	entries: tuple[Entry, ...] = ()
	html: str = ''  # markup of a guide or a notice; its pictures, tabs and files still need the page reader


API = f'{SITE}/pyxis-api/1'
KST = timezone(timedelta(hours=9))
AT_ONCE = 4
LISTED = 20  # printed books on a results page
EBOOKS = 5
LOOKED_UP = 10  # listed books whose room and due date are asked for, one request each. The site answers 429 to an address that asks too much.
COPIES = 4  # per book on a results page
KEPT = timedelta(minutes=5)  # a page read this recently is shown again, with the time it was read
KEPT_PAGES = 200
SECRET = re.compile(r'password|passwd|pw|비밀번호|패스워드|암호', re.I)
CLOSED = '설명은 옮기지 않습니다. 도서관 페이지에서 확인하세요.'


def clock() -> datetime:
	return datetime.now(KST)


def checked() -> str:
	return f'확인 {clock().astimezone(KST):%Y-%m-%d %H:%M} (한국 시간)'


def today() -> date:
	return clock().astimezone(KST).date()


def plain(markup: str) -> str:
	return ' '.join(html.unescape(re.sub(r'<[^>]+>', ' ', markup)).split())


def unless_secret(markup: str | None) -> str | None:
	"""None for text that mentions a password: one service description gives away a shared login."""
	if markup is None:
		return None
	unbroken = html.unescape(re.sub(r'<[^>]+>', '', markup))
	return None if any(SECRET.search(text) for text in (markup, unbroken, plain(markup))) else markup


# ───────────────────────────────────────────── what the JSON holds; names of people are never fields


class _Wire(BaseModel):
	model_config = ConfigDict(hide_input_in_errors=True)


T = TypeVar('T')


class _Answer(_Wire, Generic[T]):
	success: bool
	code: str = ''
	data: T | None = None


class _List(_Wire, Generic[T]):
	rows: list[T] = Field(alias='list')


class _Volume(_Wire):
	volume: str | None = None
	cState: str | None = None
	cStateCode: str | None = None


class _Biblio(_Wire):
	id: int
	titleStatement: str
	author: str | None = None
	publisher: str | None = None
	publishYear: str | None = None
	dateReceived: str | None = None
	branchVolumes: list[_Volume] | None = None


class _Found(_List[_Biblio]):
	isFuzzy: bool
	totalCount: int


class _Head(_Wire):
	titleStatement: str | None = None
	author: str | None = None
	publication: str | None = None


class _State(_Wire):
	code: str
	name: str


class _Location(_Wire):
	name: str
	isPreserved: bool
	isAssignedLecture: bool


class _Copy(_Wire):
	location: _Location
	callNo: str | None = None
	circulationState: _State | None  # no default: a missing state must not read as an e-book's empty one
	dueDate: datetime | None = None
	holdCount: int | None = None


class _Service(_Wire):
	name: str
	isTrial: bool
	description: str | None = None

	_drop = field_validator('description')(unless_secret)


class _Row(_Wire):
	id: int
	title: str
	dateCreated: datetime
	isPrivate: bool


class _File(_Wire):
	logicalName: str


class _Post(_Wire):
	title: str
	content: str | None
	dateCreated: datetime
	isPrivate: bool
	attachments: list[_File]
	by_student: bool = Field(alias='patron')  # only whether there is one; who it is never gets in

	_who = field_validator('by_student', mode='before')(lambda patron: patron is not None)
	_drop = field_validator('content')(unless_secret)


class _Major(_Wire):
	id: int
	name: str
	summary: str | None = None


class _Majors(_Wire):
	c8n: list[_Major]


class _Loaned(_Wire):
	id: int
	titleStatement: str
	author: str | None = None
	publisher: str | None = None
	publishYear: str | None = None
	chargeCnt: int


class _Seats(_Wire):
	total: int
	occupied: int
	available: int
	unavailable: int


class _Room(_Wire):
	name: str
	seats: _Seats


async def ask(get: Get, path: str, shape: type[T]) -> T | None:
	"""The data of one answer; None when the library says it has no record. It says that to a wrong parameter too, so
	`path` holds only parameters that have been tried on the site."""
	raw = await get(f'{API}/{path}')
	try:
		answer = _Answer[shape].model_validate_json(raw)
	except ValueError:
		answer = None
	del raw
	# Raised outside the handler, so the refused text is not chained to the error.
	if answer is None:
		raise Unreadable(f'{path}: not the expected answer')
	if answer.success and answer.data is None and answer.code == 'success.noRecord':
		return None
	if not answer.success or answer.data is None:
		raise Unreadable(f'{path}: {answer.code or "refused"}')
	return answer.data


async def few(jobs: list[Coroutine[Any, Any, T]]) -> list[T]:
	gate = asyncio.Semaphore(AT_ONCE)

	async def one(job: Coroutine[Any, Any, T]) -> T:
		async with gate:
			return await job

	return await asyncio.gather(*map(one, jobs))


# ───────────────────────────────────────────── books


def book_url(biblio: int) -> str:
	return f'{SITE}/search/biblio-details/{biblio}'


def heading(*parts: str | None) -> str:
	return ' / '.join(' '.join(part.split()) for part in parts if part and part.strip())


def book(biblio: int, title: str, *lines: str) -> Entry:
	return Entry(title, '\n'.join([*lines, checked()]), book_url(biblio))


def state_words(code: str | None, name: str | None, due: datetime | None = None) -> str:
	"""What a loan state means for the student. `name` is the site's own word for it."""
	if due and due.date() < today():
		return f'{name} · 반납 예정일 {due:%Y-%m-%d}이 지남(연체), 언제 반납될지 알 수 없음'
	if code == 'FCL_ON_SHELF':
		return '희망도서선반 · 신청한 사람을 위해 보관 중, 데스크에 문의'
	if code == 'HOLD_ON_SHELF':
		return '예약선반 · 예약한 사람을 기다리는 중'
	words = name or '대출 상태 표시 없음'
	return f'{words} · 반납 예정일 {due:%Y-%m-%d}' if due else words


def borrowable(copy: _Copy) -> bool:
	state = copy.circulationState
	return state is not None and state.code == 'READY' and not copy.location.isAssignedLecture


def copy_line(copy: _Copy) -> str:
	state, place = copy.circulationState, copy.location
	if place.isAssignedLecture:
		words = '지정도서 · 실내에서만 열람(대출불가)'
	elif state is None:
		words = '온라인 이용가능' if 'e-book' in place.name.lower() else state_words(None, None)
	elif place.isPreserved and state.code == 'NOT_AVAILABLE':
		words = '대출불가 · 보존서고(폐가) 자료, 2층 데스크(글로컬자료실)에 문의'
	else:
		words = state_words(state.code, state.name, copy.dueDate)
	held = f'예약 {copy.holdCount}건' if state and copy.holdCount is not None else ''
	return '- ' + ' · '.join(filter(None, [words, place.name, f'청구기호 {copy.callNo}' if copy.callNo else '', held]))


def volume_lines(row: _Biblio) -> list[str]:
	"""The state and call number a search result already carries, without the room."""
	return [
		'- ' + state_words(v.cStateCode, v.cState) + (f' · 청구기호 {v.volume}' if v.volume else '')
		for v in row.branchVolumes or []
	]


async def copies_of(get: Get, biblio: int) -> list[_Copy]:
	branches = await ask(get, f'biblios/{biblio}/items', dict[str, list[_Copy]])
	return sorted((c for copies in (branches or {}).values() for c in copies), key=lambda c: not borrowable(c))


async def shelf_of(get: Get, row: _Biblio, look_up: bool) -> tuple[bool, list[str]]:
	"""Whether one listed book can be borrowed now, and a line per copy. Without a look-up, or when it fails, the search
	result still gives the state and the call number."""
	copies = None
	if look_up:
		with suppress(Exception):  # whatever `get` raises: one book must not cost the student the others
			copies = await copies_of(get, row.id)
	if copies is None:
		ready = any(v.cStateCode == 'READY' for v in row.branchVolumes or [])
		return ready, [*volume_lines(row), '- 층과 자료실은 여기서 확인하지 않았습니다. 책 페이지에 나옵니다.']
	lines = [copy_line(c) for c in copies[:COPIES]] or ['- 소장 정보 없음']
	if len(copies) > COPIES:
		lines.append(f'- 그 밖에 {len(copies) - COPIES}부')
	return any(map(borrowable, copies)), lines


def words_of(query: str) -> str:
	"""The words of a results address, without the match and join letters. A bar would be read as one of those."""
	values = [v for key, found in parse_qs(query).items() if key.upper() == 'ALL' for v in found]
	return ' '.join(re.sub(r'^[klm]\|[aon]\|', '', values[0]).replace('|', ' ').split()) if values else ''


def results_url(query: str) -> str:
	"""The catalogue's results page for these words, in any language."""
	words = ' '.join(query.replace('|', ' ').split())
	return f'{SITE}/search/collections?ALL={quote(f"k|a|{words}", safe="")}'


def request_url(title: str) -> str:
	"""The library's own form for a book it should buy, with the title filled in. The student signs in and sends it."""
	return f'{SITE}/mylibrary/acq/write?title={quote(" ".join(title.split()), safe="")}&author=&isbn='


async def results(get: Get, match: re.Match[str], words: str) -> LibraryPage:
	url = results_url(words)
	term = quote(f'k|a|{words}', safe='')
	printed, online = await few(
		[
			ask(get, f'collections/{collection}/search?ALL={term}&facet=false&max={most}&offset=0', _Found)
			for collection, most in ((2, LISTED), (7, EBOOKS))
		]
	)
	rows = printed.rows if printed else []
	shelves = await few([shelf_of(get, row, i < LOOKED_UP) for i, row in enumerate(rows)])
	ready = sum(can for can, _ in shelves)
	if not printed:
		if online and not online.isFuzzy:
			summary = f'도서관 목록에 "{words}"의 인쇄본 도서는 없습니다. 전자책은 있습니다.'
		else:
			summary = f'도서관 목록에 "{words}"에 해당하는 도서가 없습니다.'
	else:
		if printed.isFuzzy:
			summary = f'"{words}"와 정확히 일치하는 자료는 없습니다. 아래는 가장 비슷한 책입니다.'
		else:
			summary = f'"{words}" 검색 결과 인쇄본 {printed.totalCount}건.'
		summary += f' 아래 {len(rows)}권 중 지금 대출할 수 있는 책은 {ready}권입니다.'
		if not printed.isFuzzy and printed.totalCount > len(rows):
			summary += f' 처음 {len(rows)}건만 보여 줍니다.'
	entries = [Entry('검색 요약', f'{summary}\n{checked()}', url)]
	for row, (_, lines) in zip(rows, shelves):
		head = heading(row.titleStatement, row.author, row.publisher, row.publishYear)
		entries.append(book(row.id, row.titleStatement, head, *lines))
	for row in online.rows if online else []:
		kind = '비슷한 전자책(정확히 일치하지 않음)' if online.isFuzzy else '전자책'
		state = next((v.cState for v in row.branchVolumes or [] if v.cState), '온라인 이용가능')
		head = heading(row.titleStatement, row.author, row.publisher, row.publishYear)
		entries.append(book(row.id, row.titleStatement, head, f'{kind} · {state}'))
	entries.append(
		Entry(
			'희망도서 신청',
			f'도서관에 없는 책은 희망도서로 신청할 수 있습니다. 양식에 제목 "{words}"이(가) 미리 채워져 있습니다. '
			'로그인한 뒤 「신청」을 누르세요.',
			request_url(words),
		)
	)
	return LibraryPage(url, f'도서관 자료 검색: {words}', tuple(entries))


async def one_book(get: Get, match: re.Match[str], words: str) -> LibraryPage:
	biblio = int(match['id'])
	labels, copies = await asyncio.gather(ask(get, f'biblios/{biblio}', _List[_Head]), copies_of(get, biblio))
	head = next((row for row in labels.rows if row.titleStatement), None) if labels else None
	if head is None or head.titleStatement is None:
		raise Unreadable(f'biblios/{biblio}: no title')
	lines = [copy_line(c) for c in copies] or ['- 소장 정보 없음']
	entry = book(biblio, head.titleStatement, heading(head.titleStatement, head.author, head.publication), *lines)
	return LibraryPage(entry.url, head.titleStatement, (entry,))


def listing(url: str, title: str, entries: list[Entry]) -> LibraryPage:
	return LibraryPage(url, title, tuple(entries) or (Entry(title, f'조회된 결과가 없습니다.\n{checked()}', url),))


async def new_books(get: Get, match: re.Match[str], words: str) -> LibraryPage:
	url, title = f'{SITE}/search/new-arrival-collections', '최근 30일에 들어온 인쇄본'
	span = quote(f'[{today() - timedelta(days=30)} TO {today()}]', safe='')
	found = await ask(
		get,
		f'collections/2/search?DATE_RECEIVED={span}&sort=date_received&order=desc&facet=false&max={LISTED}&offset=0',
		_Found,
	)
	entries = []
	for row in found.rows if found else []:
		head = heading(row.titleStatement, row.author, row.publisher, row.publishYear)
		received = f'입수일 {row.dateReceived}' if row.dateReceived else ''
		entries.append(book(row.id, row.titleStatement, head, *filter(None, [received]), *volume_lines(row)))
	if found and found.totalCount > len(entries):
		note = f'최근 30일에 들어온 인쇄본 {found.totalCount}건 중 최신 {len(entries)}건입니다.'
		entries.insert(0, Entry(title, f'{note}\n{checked()}', url))
	return listing(url, title, entries)


async def popular_books(get: Get, match: re.Match[str], words: str) -> LibraryPage:
	url, title = f'{SITE}/search/popular-charged-books', '대출이 많은 도서'
	now = today()
	months = now.year * 12 + now.month - 1
	first, last = (f'{m // 12}{m % 12 + 1:02d}' for m in (months - 2, months))
	found = await ask(
		get,
		f'biblio-type-popular-charged-books?max={LISTED}&biblioType=1&fromDateReceived={first}&toDateReceived={last}',
		_List[_Loaned],
	)
	entries = [
		book(
			row.id,
			row.titleStatement,
			heading(row.titleStatement, row.author, row.publisher, row.publishYear),
			f'{rank}위 · 대출 {row.chargeCnt}회 (도서관 집계, {first}~{last})',
		)
		for rank, row in enumerate(found.rows if found else [], 1)
	]
	return listing(url, title, entries)


async def reserves(get: Get, match: re.Match[str], words: str) -> LibraryPage:
	url, title = f'{SITE}/research/collections/class-top', '전공별 지정도서'
	top = await ask(get, 'special-collections/10', _Majors)
	majors = top.c8n if top else []
	found = await few([ask(get, f'collections/1/search?sc={m.id}&facet=false&max=50&offset=0', _Found) for m in majors])
	entries = []
	for major, books in zip(majors, found):
		lines = [
			'- ' + heading(row.titleStatement, row.author, row.publisher, row.publishYear)
			for row in (books.rows if books else [])
		]
		note = '목록에는 과목명과 교수명이 없습니다. 지정도서는 실내에서만 열람합니다.'
		head = heading(f'{major.name} 지정도서', major.summary)
		entries.append(Entry(major.name, '\n'.join([head, *(lines or ['- 도서 없음']), note]), url))
	return listing(url, title, entries)


# ───────────────────────────────────────────── online services, seats

SERVICES = {
	'webdb': (1, '학술DB'),
	'ebook': (2, '전자책/오디오북'),
	'ejournal': (3, '전자저널/전자잡지'),
	'elearning': (6, '동영상강좌'),
}


async def services(get: Get, match: re.Match[str], words: str) -> LibraryPage:
	url = f'{SITE}/search/{match["kind"]}'
	number, title = SERVICES[match['kind']]
	found = await ask(get, f'er-sources?erSourceTypeId={number}', _List[_Service])
	entries = []
	for service in found.rows if found else []:
		label = plain(service.name)  # a name can carry markup for the site's "new" badge
		name = label + (' (트라이얼)' if service.isTrial else '')
		about = CLOSED if service.description is None else plain(service.description)
		entries.append(Entry(label, '\n'.join(filter(None, [name, about, checked()])), url))
	return listing(url, title, entries)


async def seats(get: Get, match: re.Match[str], words: str) -> LibraryPage:
	url, title = f'{SITE}/library-services/seat', '열람실 빈 좌석'
	found = await ask(get, 'seat-rooms?smufMethodCode=PC&branchId=1', _List[_Room])
	entries = [
		Entry(
			room.name,
			f'{room.name}: 도서관 자체 집계로 빈 좌석 {room.seats.available}석 (전체 {room.seats.total}석, '
			f'사용 중 {room.seats.occupied}석, 사용 불가 {room.seats.unavailable}석)\n{checked()}',
			url,
		)
		for room in (found.rows if found else [])
	]
	return listing(url, title, entries)


# ───────────────────────────────────────────── guides, FAQ, notices

# Page address: its title, then the static pages it shows, one per tab.
GUIDES: dict[str, tuple[str, dict[str, str]]] = {
	'library-guide/circulation': ('대출반납', {'ABOUT-CIRCULATION': ''}),
	'library-guide/floor': ('층별안내', {'ABOUT-FLOOR': ''}),
	'library-guide/time': ('이용시간', {'GUIDE-HOO': ''}),
	'library-guide/map': ('찾아오시는 길', {'MAP': ''}),
	'library-guide/regulation': ('규정', {'ABOUT-REGULATION': ''}),
	'library-services/seat/guide': (
		'좌석 이용안내',
		{'SEAT-RESERVATION-GUIDE': '열람실 좌석', 'LOUNGE': '도서관휴게실', 'INTERNETZONE': 'PC존'},
	),
	'library-services/room/guide': (
		'시설예약 이용안내',
		{
			'FACILITY-GUIDE': '이용안내',
			'GROUPSTUDY': '스터디룸',
			'GEUMSAEM': '금샘소극장',
			'SEMINAR': '세미나실',
			'CARREL': '캐럴',
			'L-LOUNGE': 'LIBRARY LOUNGE',
			'LOUNGE': '도서관휴게실',
			'INTERNETZONE': 'PC존',
		},
	),
	'library-services/pdl-guide': ('자료배달서비스', {'PDL': ''}),
	'library-services/mobile-guide': ('모바일서비스', {'MOBILE-GUIDE': ''}),
	'library-services/access-guide': ('교외접속', {'ACCESS-GUIDE': ''}),
	'research/dds': ('원문복사', {'dds': ''}),
	'research/ill': ('상호대차', {'ILL': ''}),
	'research/thesis': ('학위논문제출', {'THESIS': ''}),
	'research/copykiller': ('연구윤리/표절예방', {'COPYKILLER': ''}),
	'research/reference': ('참고문헌관리', {'REFERENCE': ''}),
	'research/collections/job': ('취업정보강좌', {'JOB-LECTURE': ''}),
	'mylibrary/acq/guide': ('희망도서 안내', {'REQUEST-BOOK': ''}),
}
LINKED = re.compile(r"""(\s(?:href|src)\s*=\s*)(["'])(.*?)\2""", re.I | re.S)


def absolute(markup: str) -> str:
	"""Addresses resolved against the site. Links that sign a student in elsewhere are removed."""

	def resolve(found: re.Match[str]) -> str:
		target = html.unescape(found[3]).strip()
		if target.startswith('#'):
			return found[0]
		url = urljoin(f'{SITE}/', target)
		parts = urlsplit(url)
		if parts.netloc == urlsplit(SITE).netloc and parts.path.startswith(('/er-sso', '/proxy-link', '/sso')):
			return ''
		return f'{found[1]}"{html.escape(url)}"'

	return LINKED.sub(resolve, markup)


async def guide(get: Get, match: re.Match[str], words: str) -> LibraryPage:
	path = match['page']
	title, tabs = GUIDES[path]
	found = await few([ask(get, f'static-pages/{code}', str) for code in tabs])
	parts = [(f'<h2>{name}</h2>' if name else '') + markup for name, markup in zip(tabs.values(), found) if markup]
	if not parts:
		raise Unreadable(f'{path}: no text')
	return LibraryPage(f'{SITE}/{path}', title, html=absolute('\n'.join(parts)))


async def faq(get: Get, match: re.Match[str], words: str) -> LibraryPage:
	url, title = f'{SITE}/library-guide/bulletins/faq', '자주 묻는 질문'
	rows = await ask(get, 'bulletin-boards/5/bulletins?offset=0&max=50', _List[_Row])
	posts = await few([ask(get, f'bulletins/{row.id}', _Post) for row in (rows.rows if rows else []) if not row.isPrivate])
	entries = []
	for post in posts:
		if post is None or post.by_student or post.isPrivate:
			continue
		question = ' '.join(post.title.split())
		answer = CLOSED if post.content is None else f'A. {plain(post.content)}'
		entries.append(Entry(question, f'Q. {question}\n{answer}', url))
	return listing(url, title, entries)


def notice_url(number: int) -> str:
	return f'{SITE}/library-guide/bulletins/notice/{number}'


async def notices(get: Get, match: re.Match[str], words: str) -> LibraryPage:
	url, title = f'{SITE}/library-guide/bulletins/notice', '도서관 공지사항'
	rows = await ask(get, 'bulletin-boards/23/bulletins?offset=0&max=40', _List[_Row])
	entries = []
	for row in rows.rows if rows else []:
		if not row.isPrivate:
			name = ' '.join(row.title.split())
			entries.append(Entry(name, f'{row.dateCreated:%Y-%m-%d} {name}', notice_url(row.id)))
	return listing(url, title, entries)


async def notice(get: Get, match: re.Match[str], words: str) -> LibraryPage:
	"""The address opens every board, students' questions and the FAQ included, so both rules are applied here too."""
	number = int(match['id'])
	post = await ask(get, f'bulletins/{number}', _Post)
	if post is None or post.by_student or post.isPrivate:
		raise Unreadable(f'bulletins/{number}: not a notice')
	url, title = notice_url(number), ' '.join(post.title.split())
	files = ', '.join(file.logicalName for file in post.attachments)
	lines = [title, f'게시일 {post.dateCreated:%Y-%m-%d}', f'첨부파일: {files}' if files else '']
	if post.content is None:
		lines.append(CLOSED)
	return LibraryPage(url, title, (Entry(title, '\n'.join(filter(None, lines)), url),), absolute(post.content or ''))


# ───────────────────────────────────────────── the table

Reader = Callable[[Get, 're.Match[str]', str], Awaitable[LibraryPage]]
NUMBER = r'(?P<id>[1-9][0-9]{0,9})'
READERS: dict[str, Reader] = {
	r'/search/collections': results,
	rf'/search/biblio-details/{NUMBER}': one_book,
	rf'/search/(?P<kind>{"|".join(SERVICES)})': services,
	rf'/(?P<page>{"|".join(GUIDES)})(?:(?<=/dds)/guide|(?<=/ill)/guide)?': guide,
	r'/library-guide/bulletins/faq': faq,
	r'/library-guide/bulletins/notice': notices,
	rf'/library-guide/bulletins/notice/{NUMBER}': notice,
	r'/research/collections/class-top': reserves,
	r'/search/new-arrival-collections': new_books,
	r'/search/popular-charged-books': popular_books,
	r'/library-services/seat': seats,
}


def route(url: str) -> Callable[[Get], Awaitable[LibraryPage]] | None:
	try:
		parts = urlsplit(url)
	except ValueError:
		return None
	# The whole authority must be the host, so a user name or a port is refused.
	if parts.scheme != 'https' or parts.netloc.lower() != urlsplit(SITE).netloc:
		return None
	words = words_of(parts.query)
	for shape, reader in READERS.items():
		match = re.fullmatch(shape, parts.path.removesuffix('/'))
		if match:
			if reader is results and not words:
				return None
			return partial(reader, match=match, words=words)
	return None


def reads(url: str) -> bool:
	return route(url) is not None


_kept: dict[str, tuple[datetime, LibraryPage]] = {}


async def read(get: Get, url: str) -> LibraryPage:
	"""The page at an address that `reads` accepts. Raises Unreadable."""
	reader = route(url)
	if reader is None:
		raise Unreadable(f'{url}: not a library page that is read this way')
	now = clock()
	for old in [key for key, (at, _) in _kept.items() if now - at > KEPT]:
		del _kept[old]
	if url not in _kept:
		page = await reader(get)
		while len(_kept) >= KEPT_PAGES:
			del _kept[next(iter(_kept))]
		_kept[url] = (now, page)
	return _kept[url][1]
