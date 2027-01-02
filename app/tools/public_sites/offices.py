"""The offices of BUFS with their tasks, rooms and telephone numbers, read from the university's own guide (기관안내).

The guide has a page for each part of the university. Behind most offices stands a table of who answers for what. Only the task
and its number are taken from it. The names of staff are never a field. `keep` reads the guide once a day, so no question waits
for it, and BUFS does not learn from these requests what a student asked. It saves the guide too, so a restart loses nothing.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

import lxml.etree
import lxml.html
from lxml.html import HtmlElement
from pydantic import ValidationError

from app.core.clock import seoul_now
from app.core.saved_files import read_file, replace_file

from .sources import Library, SourceError

log = logging.getLogger(__name__)

HOST = 'www.bufs.ac.kr'
BOARD = 'tmp_info_webzine'
GUIDE = f'https://{HOST}/bbs/board.php?bo_table={BOARD}'
STAFF = f'https://{HOST}/skin/board/info-webzine/ajax.view.skin.php'  # the site's own address of the table of one office

LOOK_EVERY = timedelta(minutes=30)  # so a guide that could not be read is tried again soon
AT_ONCE = 2  # so a reader of a question always finds a free place at the site
ABOUT_CHARS = 160  # what an office is for stands in its first sentence
TASK_CHARS = 200

PHONE = re.compile(r'(?<!\d)\(?(0\d{1,2})\)?[\s.-]*(\d{3,4})[\s.-]*(\d{4})(?!\d)')

Get = Callable[[str], Awaitable[bytes]]  # one public GET; its own errors pass through


class Unreadable(Exception):
	"""The site answered with something that is not the guide. Never read as a university without offices."""


@dataclass(frozen=True)
class Contact:
	"""One number to call: an office as a whole, or one task of it."""

	part: str  # the part of the university that the office belongs to
	office: str
	about: str
	task: str  # '' for the office as a whole
	place: str
	phone: str
	url: str  # the office in the guide, where a student can check all of this


@dataclass(frozen=True)
class Guide:
	day: date
	contacts: tuple[Contact, ...]

	def get(self, number: int) -> Contact | None:
		return self.contacts[number - 1] if 1 <= number <= len(self.contacts) else None

	def listing(self) -> str:
		"""Every contact under its office, with the number by which an agent names it. It has no telephone number."""
		lines: list[str] = []
		office = part = None
		for number, contact in enumerate(self.contacts, 1):
			if contact.part != part:
				part = contact.part
				lines.append(f'\n# {part}')
			if (contact.part, contact.office) != office:
				office = (contact.part, contact.office)
				lines.append(f'{contact.office}: {contact.about}' if contact.about else contact.office)
			lines.append(f'{number}. {contact.task or "the office as a whole"}')
		return '\n'.join(lines).strip()


@dataclass(frozen=True)
class _Office:
	name: str
	about: str
	place: str
	phone: str
	url: str
	staff: str  # the address of its table, '' if it has none


# ───────────────────────────────────────────── the guide of today

_guide: Guide | None = None


def current() -> Guide | None:
	"""The guide as it was last read. None until that has happened once."""
	return _guide


async def keep(file: Path) -> None:
	"""Begins with the guide from before the restart and reads it once on each day. If that fails, the older one stays."""
	global _guide
	library = Library()
	_guide = await asyncio.to_thread(_before, file)
	while True:
		if not _guide or _guide.day != seoul_now().date():
			try:
				_guide = await read(library.markup)
				await asyncio.to_thread(replace_file, file, _guide)
			except (SourceError, Unreadable) as error:
				log.warning('The guide to the offices was not read (%s)', error)
			except Exception as error:  # a page of another form or a full disk must not end this for good
				log.warning('The guide to the offices was not read or saved (%s)', type(error).__name__)
		await asyncio.sleep(LOOK_EVERY.total_seconds())


def _before(file: Path) -> Guide | None:
	"""A file that cannot be read counts as none, because the site still has the guide."""
	try:
		return read_file(file, Guide)
	except (ValidationError, OSError) as error:
		log.warning('The saved guide to the offices cannot be read (%s)', type(error).__name__)
		return None


async def read(get: Get) -> Guide:
	"""The whole guide. Raises Unreadable, or what `get` raises for a page of it. A table that does not open costs only its tasks."""
	slots = asyncio.Semaphore(AT_ONCE)

	async def fetch(url: str) -> bytes:
		async with slots:
			return await get(url)

	closed = 0

	async def tasks(office: _Office) -> list[tuple[str, str]]:
		nonlocal closed
		try:
			return _tasks(_page(await fetch(office.staff))) if office.staff else []
		except (SourceError, Unreadable):
			closed += 1
			return []

	names = _parts(_page(await fetch(GUIDE)))
	if not names:
		raise Unreadable('the guide names no part of the university')
	addresses = [f'{GUIDE}&{urlencode({"sca": name})}' for name in names]
	pages = await asyncio.gather(*map(fetch, addresses))
	offices = [
		(name, office) for name, url, page in zip(names, addresses, pages, strict=True) for office in _offices(_page(page), url)
	]
	contacts: list[Contact] = []
	for (part, office), rows in zip(offices, await asyncio.gather(*(tasks(office) for _, office in offices)), strict=True):
		numbers = [('', office.phone)] if office.phone else []
		for task, phone in [*numbers, *rows]:
			contacts.append(Contact(part, office.name, office.about, task, office.place, phone, office.url))
	if not contacts:
		raise Unreadable('the guide has no telephone number')
	if closed:
		log.warning('The tasks of %d offices are missing from the guide', closed)
	return Guide(seoul_now().date(), tuple(dict.fromkeys(contacts)))


# ───────────────────────────────────────────── its pages


def _page(data: bytes) -> HtmlElement:
	try:
		page = lxml.html.document_fromstring(data, parser=lxml.html.HTMLParser(encoding='utf-8'))
	except (lxml.etree.LxmlError, ValueError):
		raise Unreadable('a page of the guide is no HTML') from None
	# The text of two lines or paragraphs must not run together.
	for end in page.iter('br', 'p', 'div', 'li'):
		end.tail = f' {end.tail or ""}'
	return page


def _words(node: HtmlElement | None) -> str:
	return '' if node is None else ' '.join(node.text_content().split())


def _with_class(node: HtmlElement, name: str) -> list[HtmlElement]:
	return node.xpath('.//*[contains(concat(" ", normalize-space(@class), " "), $name)]', name=f' {name} ')


def _phone(text: str) -> str:
	"""The first number in the text, as a student dials it. An office can have several."""
	found = PHONE.search(text)
	return '-'.join(found.groups()) if found else ''


def _clip(text: str, limit: int) -> str:
	return text if len(text) <= limit else f'{text[:limit].rstrip()}…'


def _parts(page: HtmlElement) -> list[str]:
	names: dict[str, None] = {}
	for link in page.iter('a'):
		query = parse_qs(urlsplit(link.get('href') or '').query)
		if query.get('bo_table') == [BOARD] and (name := query.get('sca', [''])[0].strip()):
			names[name] = None
	return list(names)


def _offices(page: HtmlElement, url: str) -> list[_Office]:
	found = []
	for entry in page.xpath('//div[@data-subject and starts-with(@id, "wr_")]'):
		name = _words(next(iter(_with_class(entry, 'textSubject')), None))
		if not name:
			continue
		place, phone = [], ''
		for line in entry.iter('li'):
			text = _words(line)
			if 'name' in (line.get('class') or '').split() or text.startswith('Fax') or '@' in text:
				continue
			if number := _phone(text):
				phone = phone or number
			elif text and not text.startswith('Tel'):
				place.append(text)
		about = _words(next(iter(_with_class(entry, 'textContent')), None))
		found.append(
			_Office(name, _clip(about, ABOUT_CHARS), ', '.join(place), phone, f'{url}#{entry.get("id")}', _staff_address(entry))
		)
	return found


def _staff_address(entry: HtmlElement) -> str:
	for link in entry.iter('a'):
		url = urljoin(GUIDE, link.get('href') or '')
		if url.partition('?')[0] == STAFF:
			return url
	return ''


def _tasks(page: HtmlElement) -> list[tuple[str, str]]:
	"""(task, number) of every row that has both. The other columns, a name among them, are not read."""
	found = []
	for table in page.iter('table'):
		rows = [[_words(cell) for cell in row.iter('td', 'th')] for row in table.iter('tr')]
		if not rows or '교내번호' not in rows[0] or '업무내용' not in rows[0]:
			continue
		number, task = rows[0].index('교내번호'), rows[0].index('업무내용')
		for row in rows[1:]:
			if len(row) != len(rows[0]):
				continue
			does = re.sub(r'(?:^|\s)-\s+', ', ', row[task]).strip(' ,-')
			if does and (phone := _phone(row[number])):
				found.append((_clip(does, TASK_CHARS), phone))
	return found
