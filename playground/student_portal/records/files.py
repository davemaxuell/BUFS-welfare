"""A file that a public portal page links to, read as one more page of the portal.

It is downloaded without the student's sign-in. So nothing is read here that is not open to everyone.
"""

import asyncio
import re
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from itertools import groupby
from unicodedata import normalize
from urllib.parse import quote
from uuid import uuid4

from document_reader import MAX_PAGES, Document, Table
from sources import Library, SourceError

from .view import (
	BACK,
	FIND,
	FIND_IN_FILE,
	GO_BACK,
	GOTO,
	LINE_CHARS,
	MORE,
	NEAREST_PAGE,
	NO_SUCH_PAGE,
	NOT_FOUND,
	PART_CHARS,
	PART_LINES,
	PORTAL,
	READ_ON,
	SEE_ALL,
	WHOLE,
	matching,
	split,
)

KEPT_FILES = 24
KEPT_SECONDS = 6 * 3600
NAME_CHARS = 120
# How many lines with the names of its columns a row can bring along, beside the heading of its page.
NAMING = 6
ROOM = PART_LINES - NAMING - 1
# How a section names one of its tables, and which rows of it follow.
TABLE = re.compile(r'\[table (\d+)(?:, rows (\d+)-(\d+))?\]')
PICTURE = re.compile(r'!?\[visual \d+[^\]]*\](?:\([^)]*\))?')
HIDDEN_ROW = '(숨겨진 행) '
HIDDEN_COLUMN = ' (숨겨진 열)'
IN_PICTURE = '[그림이라 글자를 읽을 수 없어요]'


@dataclass(frozen=True, slots=True)
class Line:
	text: str
	page: int | None
	# The lines that tell where this one stands: the heading of its page and the first row of its table.
	above: tuple[int, ...] = ()


@dataclass(frozen=True, slots=True)
class Text:
	lines: tuple[Line, ...]
	# How many pages were read, or None when the file has no pages of its own.
	pages: int | None
	# How many pages the file really has.
	total: int | None
	# What the reader could not read or had to leave out, in its own words.
	limits: tuple[str, ...] = ()


def plain(text: str) -> str:
	return ' '.join(''.join(c if c.isprintable() else ' ' for c in text).split())


def row(table: Table, i: int) -> list[str]:
	"""One row with its blank cells, so that no figure moves under another heading. A text across the table is no row."""
	cells = table.cells[i]
	mark = HIDDEN_ROW if table.number(i) in table.hidden_rows else ''
	filled = {j for j, cell in enumerate(cells) if cell.strip()}
	spans = [(left, columns) for top, left, rows, columns in table.merges if top <= i < top + rows and columns > 1]
	for left, columns in [(0, 1)] if len(cells) == 1 else spans:
		if filled and filled <= set(range(left, left + columns)):
			texts = [text for text in map(plain, cells[left].splitlines()) if text]
			# One line beside a blank cell can be a figure that belongs to some columns only.
			if len(texts) > 1 or columns == len(cells):
				return [mark + text for text in texts]
	cells = [plain(cell) for cell in cells]
	while cells and not cells[-1]:
		cells.pop()
	if not cells:
		return []
	hidden = {number - (table.first_col or 0) for number in table.hidden_cols}
	return [mark + ' | '.join((cell or '(빈칸)') + HIDDEN_COLUMN * (j in hidden) for j, cell in enumerate(cells))]


def running_on(document: Document) -> set[int]:
	"""The tables that certainly go on after their first page, because no page after it has a text of its own."""
	found = set()
	for section, following in zip(document.sections, [*document.sections[1:], None]):
		page, after = section.loc.page, following.loc.page if following else (document.page_count or 0) + 1
		if page and after and after > page + 1:
			rest = [line for line in section.text.split('\n') if line.strip() and not line.startswith('|')]
			if rest and (last := TABLE.fullmatch(rest[-1].strip())):
				found.add(int(last[1]))
	return found


def heading_rows(table: Table) -> range:
	"""The first row that names several columns, with the rows that its cells reach down to."""
	for i, cells in enumerate(table.cells[:3]):
		if len({cell for cell in cells if cell.strip()}) > 1:
			reach = max((rows for top, _, rows, _ in table.merges if top == i), default=1)
			# A caption beside a whole group of rows reaches far, but it is no heading of columns.
			return range(i, i + (reach if reach <= 3 and i + reach < len(table.cells) else 1))
	return range(0)


def read_lines(document: Document) -> Text:
	"""The text of a file in reading order. Every page starts with a heading that names it."""
	name = plain(normalize('NFC', document.name))[:NAME_CHARS]
	lines: list[Line] = []
	place = heading = None
	begun = False
	long = running_on(document)

	def add(texts, *above):
		first = len(lines)
		for piece in (piece for text in texts for piece in split(text)):
			lines.append(Line(piece, page, (heading, *above) if heading is not None else above))
		return tuple(range(first, len(lines)))

	for section in document.sections:
		page = section.loc.page
		here = f'{page}쪽' if page else f'시트 {plain(section.loc.sheet)}'[:60] if section.loc.sheet else ''
		if heading is None or here != place:
			place, heading, begun = here, None, False
			(heading,) = add([f'# {name} · {here}' if here else f'# {name}'])
		skipping = False
		texts = section.text.split('\n')
		for text, following in zip(texts, [*texts[1:], '']):
			found = TABLE.fullmatch(text.strip())
			# The same words without a table below them are a text of the file.
			if found and following.startswith('|') and int(found[1]) < len(document.tables):
				table = document.tables[int(found[1])]
				if table.n in long and not begun:
					begun = True
					if heading == len(lines) - 1:
						lines.pop()
					heading = None
					(heading,) = add([f'# {name} · {here}부터'])
				first = int(found[2]) - table.number(0) if found[2] else 0
				last = int(found[3]) - table.number(0) if found[3] else len(table.cells) - 1
				heads = heading_rows(table)
				# A table that goes on names its columns again.
				above = [n for i in heads if i < first for n in add(row(table, i))]
				for i in range(first, last + 1):
					added = add(row(table, i), *(() if i in heads else above[:NAMING]))
					if i in heads:
						above += added
				skipping = True
				continue
			if skipping and text.startswith('|'):
				continue
			skipping = False
			text = plain(PICTURE.sub(IN_PICTURE, re.sub(r'^\s*#{1,6}\s+', '', text)))
			if text:
				add([text])
	total = document.page_count
	limits = tuple(note for note in map(plain, document.notes) if note)
	return Text(tuple(lines), min(total, MAX_PAGES) if total else None, total, limits)


class Shelf:
	"""Files that were read lately. They are the same for everyone, and a long one takes a while to read."""

	def __init__(self, library=Library):
		self.library = library
		self.kept: OrderedDict[str, tuple[float, asyncio.Task[Text]]] = OrderedDict()

	async def read(self, address: str) -> Text:
		"""The text of one file on the portal, or SourceError when it cannot be opened without a sign-in or read.

		Whoever asks for the same file shares one reading. It goes on when they stop waiting, so the next question finds it.
		"""
		since, reading = self.kept.get(address, (0, None))
		if not reading or time.monotonic() - since > KEPT_SECONDS or (reading.done() and reading.exception()):
			reading = asyncio.create_task(self._load(address))
			# Nobody may be left to hear about a failure.
			reading.add_done_callback(lambda task: task.cancelled() or task.exception())
			self.kept[address] = time.monotonic(), reading
		self.kept.move_to_end(address)
		while len(self.kept) > KEPT_FILES:
			self.kept.popitem(last=False)
		return await asyncio.shield(reading)

	async def _load(self, address: str) -> Text:
		documents = await self.library().read_file(PORTAL + quote(address), address.rsplit('/', 1)[-1])
		text = await asyncio.to_thread(read_lines, documents[0])
		if all(line.text.startswith('# ') or line.text == IN_PICTURE for line in text.lines):
			raise SourceError('unreadable', 'the file has no text')
		return text


SHELF = Shelf()


@dataclass(repr=False)
class OpenFile:
	"""One file laid over the page that links to it. The page itself stays open below and is not touched."""

	text: Text
	# The page it was opened from, as the explorer knows it.
	page: str
	entry: int
	turn: int
	part: int = 0
	words: str = ''
	notices: list[str] = field(default_factory=list)

	def parts(self) -> list[list[int]]:
		"""The lines of each part, by number. A page starts a new part when it does not fit whole."""
		lines = self.text.lines
		wanted = range(len(lines))
		if self.words:
			hits = matching([line.text for line in lines], self.words)
			wanted = sorted({*hits, *(n for hit in hits for n in lines[hit].above)})
		found, now, size = [], [], 0
		for _, group in groupby(wanted, key=lambda n: lines[n].page):
			group = list(group)
			length = sum(len(lines[n].text) for n in group)
			if now and (len(now) + len(group) > ROOM or size + length > PART_CHARS):
				found.append(now)
				now, size = [], 0
			for n in group:
				if now and (len(now) >= ROOM or size + len(lines[n].text) > PART_CHARS):
					found.append(now)
					now = list(lines[n].above)
					size = sum(len(lines[i].text) for i in now)
				now.append(n)
				size += len(lines[n].text)
		return [*found, now]

	def use(self, kind: str, text: str | None) -> None:
		"""Move within the file."""
		if kind == MORE:
			self.part += 1
		elif kind == WHOLE:
			self.words, self.part = '', 0
		elif kind == FIND:
			before = self.words
			self.words, self.part = text or '', 0
			if not any(self.parts()):
				self.words = before
				self.notices.append(NOT_FOUND)
		elif kind == GOTO:
			number = int(text) if re.fullmatch(r'\d{1,4}', text or '') else 0
			if not 1 <= number <= (self.text.pages or 0):
				self.notices.append(NO_SUCH_PAGE)
				return
			self.words = ''
			# A table that began earlier is kept whole on its first page.
			nearest = max((line.page for line in self.text.lines if line.page and line.page <= number), default=None)
			shown = nearest or min(line.page for line in self.text.lines if line.page)
			self.part = next(i for i, part in enumerate(self.parts()) if any(self.text.lines[n].page == shown for n in part))
			if shown != number:
				self.notices.append(NEAREST_PAGE)

	def view(self) -> dict:
		"""The part that is open now, in the same form as any page of the portal."""
		parts = self.parts()
		self.part = min(self.part, len(parts) - 1)
		lines = [self.text.lines[n].text for n in parts[self.part]]
		pages, total = self.text.pages, self.text.total
		offered = {
			MORE: self.part + 1 < len(parts) and READ_ON,
			FIND: (self.words or len(parts) > 1) and FIND_IN_FILE,
			WHOLE: self.words and SEE_ALL,
			GOTO: pages and pages > 1 and f'파일의 쪽 번호로 이동 (1-{pages})',
			BACK: GO_BACK,
		}
		notices, self.notices = self.notices, []
		if pages and total and total > pages and self.part == 0:
			notices.append(f'이 파일은 {total}쪽 중 {pages}쪽까지만 읽었어요.')
		if self.text.limits and self.part == 0:
			notices.append(f'파일을 읽은 프로그램의 메모: {" ".join(self.text.limits)}'[:LINE_CHARS])
		return {
			'state': 'page',
			'cursor': uuid4().hex,
			'page': self.page,
			'inner': False,
			'entry': self.entry,
			'turn': self.turn,
			'lines': [line[:LINE_CHARS] for line in lines],
			'born': [-1] * len(lines),
			'controls': [{'kind': kind, 'label': label, 'usable': True} for kind, label in offered.items() if label],
			'part': [self.part + 1, len(parts)],
			'sought': self.words,
			'notices': notices,
		}
