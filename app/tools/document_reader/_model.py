"""The one result model every format reads into, and its text rendering. Nothing here knows kordoc, pdfium or openpyxl."""

import hashlib
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Literal, cast

Format = Literal['pdf', 'hwp', 'hwpx', 'docx', 'xlsx', 'pptx', 'image']
ErrorKind = Literal['unsupported', 'encrypted', 'malformed', 'limit', 'engine']


class Aside(str):
	"""A note that only describes the file: what it names is shown another way, or is decoration. Any other note is a gap."""

	__slots__ = ()


# Why a visual needs read_image. The first three are PDF pages; a page's text, if any, is still extracted.
Reason = Literal['no_text', 'unreadable_text', 'pictures', 'embedded_image', 'image_file']

SECTION_CHARS = 2_500  # a section is cut here; a table is cut by whole rows, a single longer row stays whole
PRINT_CHARS = 3_000  # text budget of str(Document), as web_tools
TABLE_PRINT_ROWS = 40
OUTLINE_LINES = 40
FIND_LINES = 30
NOTE_LINES = 12
LISTING_LINES = 40
LOCATION_MAX = 160  # research.memory.Note.location
LABEL_MAX = 80  # vision_reader.ImageSource.label
MAX_IMAGES = 50  # embedded pictures kept per document
MAX_IMAGE_BYTES = 40 * 1024 * 1024  # ... and in total
MAX_COPIED_CHARS = 100_000  # merged-cell text copied into one table, as web_tools

REASON_WORDS: dict[str, str] = {
	'no_text': 'no text layer',
	'unreadable_text': 'unreadable text',
	'pictures': 'large pictures',
	'embedded_image': 'picture',
	'image_file': 'image file',
}
PAGE_REASONS = ('no_text', 'unreadable_text', 'pictures')
SPACES = re.compile(r'\s+')
MARKER = re.compile(r'\[visual \d+[^\]]*\]')  # our place-holder for a visual, never a title


class DocumentError(Exception):
	"""Every failure. `detail` says what happened and what the agent can do next; it never holds document text."""

	def __init__(self, kind: ErrorKind, detail: str) -> None:
		super().__init__(f'{kind}: {detail}')
		self.kind = kind
		self.detail = detail


def clip(text: str, n: int) -> str:
	return text if len(text) <= n else text[: max(n - 1, 0)] + '…'


def shorten_name(name: str, n: int) -> str:
	"""A file name cut in the middle to at most n characters, keeping its extension."""
	if len(name) <= n:
		return name
	stem, dot, ext = name.rpartition('.')
	ext = f'.{ext}' if dot and 0 < len(ext) <= 8 else ''
	base = name[: len(name) - len(ext)]
	room = n - len(ext) - 1
	if room < 2:
		return clip(name, n)
	head = room - room // 3
	tail = room - head
	return f'{base[:head]}…{base[len(base) - tail :] if tail else ""}{ext}'


def column_letters(col: int) -> str:
	"""1 -> A, 27 -> AA."""
	letters = ''
	while col > 0:
		col, rem = divmod(col - 1, 26)
		letters = chr(65 + rem) + letters
	return letters


def fence(text: str) -> str:
	"""Text from a file is data, not instructions: mark it as such, and make sure it cannot close the mark."""
	return '<document-content>\n' + text.replace('<', '‹').replace('>', '›') + '\n</document-content>'


def ranges(numbers: Iterable[int]) -> str:
	"""[2, 3, 4, 7] -> '2-4, 7'."""
	runs: list[list[int]] = []
	for n in sorted(set(numbers)):
		if runs and n == runs[-1][1] + 1:
			runs[-1][1] = n
		else:
			runs.append([n, n])
	return ', '.join(str(a) if a == b else f'{a}-{b}' for a, b in runs)


@dataclass(frozen=True)
class Loc:
	"""Where something sits in the source file. str() is the citation string, at most LOCATION_MAX characters.

	Examples: '모집요강.pdf, p.4, 2. 신청자격 > 가. 대상'   '교과목.xlsx, sheet 본교(전공,교양), A1:O44'   '안내.docx, 신청 자격'.
	The page is a page the file stores; a DOCX has none, and an HWP has one only when Hancom's layout cache gave it.
	"""

	doc: str = ''
	page: int | None = None
	sheet: str | None = None
	cells: str | None = None  # A1 range, XLSX only
	heading: tuple[str, ...] = ()

	def short(self) -> str:
		"""The place inside the file: 'p.4' or 'sheet S, A18:O45'; empty when the file has neither."""
		if self.sheet is not None:
			return f'sheet {clip(self.sheet, 40)}' + (f', {self.cells}' if self.cells else '')
		return f'p.{self.page}' if self.page else ''

	def __str__(self) -> str:
		fixed = self.short()
		name = shorten_name(self.doc, 60 if fixed or self.heading else LOCATION_MAX)
		out = ', '.join(part for part in (name, fixed) if part)
		if self.sheet is not None or not self.heading:
			return clip(out, LOCATION_MAX)
		room = LOCATION_MAX - len(out) - 2
		path = list(self.heading)
		while len(path) > 1 and len(' > '.join(path)) > room:
			path.pop(0)
		heading = clip(' > '.join(path), room)
		return f'{out}, {heading}' if room >= 8 else out


class Listing(tuple):
	"""A tuple that prints one numbered line per item, fenced, at most LISTING_LINES of them."""

	def __getitem__(self, key):  # type: ignore[override]
		item = super().__getitem__(key)
		return Listing(item) if isinstance(key, slice) else item

	def lines(self) -> list[str]:
		shown = tuple.__getitem__(self, slice(LISTING_LINES))
		lines = [f'[{i}] {item!r}' if not isinstance(item, str) else item for i, item in enumerate(shown)]
		if len(self) > LISTING_LINES:
			lines.append(f'... {len(self) - LISTING_LINES} more: slice before printing')
		return lines

	def __str__(self) -> str:
		return fence('\n'.join(self.lines()) or '(none)')

	__repr__ = __str__


def _escape(text: str) -> str:
	return text.replace('|', '\\|').replace('\r', '').replace('\n', ' / ')


@dataclass(frozen=True)
class Table:
	"""A table as a full grid: a merged cell's text is repeated in every cell it covers.

	`merges` keeps the original spans as (row, col, rows, cols), 0-based in `cells`. Printed views repeat the text down a
	merge but not across it, which would only cost tokens. For XLSX, `first_row` and `first_col` are the sheet coordinates
	of cells[0][0]: printing adds sheet row numbers and column letters so any value has an A1 address, and hidden rows and
	columns are printed with '(hidden)', never dropped. Other tables are numbered from 1.
	"""

	n: int
	cells: tuple[tuple[str, ...], ...]
	merges: tuple[tuple[int, int, int, int], ...]
	loc: Loc
	first_row: int | None = None
	first_col: int | None = None
	hidden_rows: frozenset[int] = frozenset()  # sheet row numbers
	hidden_cols: frozenset[int] = frozenset()  # sheet column numbers

	@property
	def location(self) -> str:
		return str(self.loc)

	def number(self, i: int) -> int:
		"""The row number printed for row i: the sheet row for XLSX, else counted from 1."""
		return (self.first_row if self.first_row is not None else 1) + i

	def _label(self, i: int) -> str:
		return f'{self.number(i)}' + (' (hidden)' if self.number(i) in self.hidden_rows else '')

	def blank(self) -> set[tuple[int, int]]:
		"""Positions covered by a merge to the right of its first column."""
		return {(r, c) for mr, mc, rs, cs in self.merges for r in range(mr, mr + rs) for c in range(mc + 1, mc + cs)}

	def cell_range(self, first: int, last: int) -> str | None:
		"""A1 range of rows first..last (0-based, inclusive) across all columns, for XLSX tables."""
		if self.first_row is None or self.first_col is None or not self.cells:
			return None
		left, right = column_letters(self.first_col), column_letters(self.first_col + len(self.cells[0]) - 1)
		return f'{left}{self.first_row + first}:{right}{self.first_row + last}'

	def header_lines(self, first: int) -> list[str]:
		"""What a part of the table starting at row `first` needs above its rows: column letters, or the first row again."""
		width = len(self.cells[0]) if self.cells else 0
		if self.first_row is not None and self.first_col is not None:
			letters = [
				column_letters(self.first_col + j) + (' (hidden)' if self.first_col + j in self.hidden_cols else '')
				for j in range(width)
			]
			return ['| row | ' + ' | '.join(letters) + ' |', '|---|' + '---|' * width]
		return [] if first == 0 else [self.row_line(0, set()), '|---|' + '---|' * width]

	def row_line(self, i: int, blank: set[tuple[int, int]]) -> str:
		cells = (_escape(text) if (i, j) not in blank else '' for j, text in enumerate(self.cells[i]))
		return f'| {self._label(i)} | ' + ' | '.join(cells) + ' |'

	def row_lines(self, first: int, last: int) -> list[str]:
		"""Rows first..last (0-based, last exclusive) as markdown lines, with the lines a part of the table needs above them."""
		blank = self.blank()
		lines = self.header_lines(first)
		if first == 0 and self.first_row is None and self.cells:
			lines = [self.row_line(0, blank), '|---|' + '---|' * len(self.cells[0])]
			first = 1
		return lines + [self.row_line(i, blank) for i in range(first, last)]

	def read(self, first: int, last: int | None = None) -> str:
		"""Rows first..last as printed (sheet row numbers for XLSX, else counted from 1). Up to TABLE_PRINT_ROWS rows by default."""
		base = self.first_row if self.first_row is not None else 1
		i0 = max(first - base, 0)
		i1 = min((last if last is not None else first + TABLE_PRINT_ROWS - 1) - base + 1, len(self.cells))
		if i0 >= len(self.cells):
			return fence(f'{self.location}: no row {first}; the table has rows {base} to {base + len(self.cells) - 1}')
		return fence('\n'.join([self.location, *self.row_lines(i0, max(i1, i0 + 1))]))

	def __str__(self) -> str:
		shown = min(len(self.cells), TABLE_PRINT_ROWS)
		lines = [f'Table {self.n}: {len(self.cells)} rows x {len(self.cells[0]) if self.cells else 0} columns · {self.location}']
		lines += self.row_lines(0, shown)
		if len(self.cells) > shown:
			base = self.first_row if self.first_row is not None else 1
			lines.append(
				f'... {len(self.cells) - shown} more rows: d.tables[{self.n}].read({base + shown}, {base + 2 * shown - 1})'
			)
		return fence('\n'.join(lines))

	def __repr__(self) -> str:
		width = len(self.cells[0]) if self.cells else 0
		return f'table {self.n}: {len(self.cells)} rows x {width} columns · {self.location}'


@dataclass(frozen=True)
class Link:
	text: str
	url: str
	loc: Loc
	block: int | None = field(default=None, repr=False, compare=False)  # internal: the block it came from

	@property
	def location(self) -> str:
		return str(self.loc)

	def __repr__(self) -> str:
		return f'{clip(self.text, 80)} → {self.url}  ({self.loc.short() or "document"})'


@dataclass(frozen=True)
class Visual:
	"""Something only read_image can read. The text marks its place as '[visual n]'.

	`_load` is called lazily: a PDF page is rendered with pypdfium2 only when asked for. Bytes are PNG or JPEG, a rendered
	page at most 2,400 px on the long side, inside vision_reader's 20 MB and 60 MP limits.
	"""

	n: int
	reason: Reason
	loc: Loc
	label: str  # at most LABEL_MAX: 'p.4 of 모집요강.pdf', 'image 2 (p.1) of 신청서.hwp', 'image 1 (sheet 본교, D4) of 목록.xlsx'
	source_url: str
	mime: str
	_load: Callable[[], bytes] = field(repr=False, compare=False)
	_stem: str = field(default='', repr=False, compare=False)  # file name without extension, from the document's SHA-256
	block: int | None = field(default=None, repr=False, compare=False)  # internal: the block that holds its marker

	@property
	def location(self) -> str:
		return str(self.loc)

	def image_bytes(self) -> bytes:
		"""For server code: VisionReader.read(v.image_bytes(), ImageSource(url=v.source_url, label=v.label))."""
		return self._load()

	def save(self, folder: str = 'downloads/visuals') -> str:
		"""Write the image under `folder` (relative to the cwd, which is the run workspace) and return its path.

		The name derives from the document's SHA-256 and this visual's position, so saving twice writes the same file.
		"""
		from reader_events import in_worker, worker_event

		data = self._load()
		path = Path(folder) / f'{self._stem}.{"jpg" if self.mime == "image/jpeg" else self.mime.split("/")[-1]}'
		if not (path.is_file() and path.stat().st_size == len(data)):
			path.parent.mkdir(parents=True, exist_ok=True)
			path.write_bytes(data)
		if in_worker():
			# Pair this export with a later vision read without logging a path or any image bytes.
			worker_event('visual', None, self.source_url, '', 'read', hashlib.sha256(data).hexdigest())
		return path.as_posix()

	def __repr__(self) -> str:
		return f'{REASON_WORDS[self.reason]} · {self.loc.short() or "document"} · label {self.label!r}'


def visual_lines(visuals: Iterable[Visual]) -> list[str]:
	"""One line per visual, or one per reason when there are many (a 110-page manual has dozens of screenshot pages)."""
	visuals = list(visuals)
	if len(visuals) <= 12:
		return [f'  {v.n}  {v!r}' for v in visuals]
	lines = []
	for reason in REASON_WORDS:
		group = [v for v in visuals if v.reason == reason]
		if not group:
			continue
		pages = ranges(v.loc.page for v in group if v.loc.page)
		where = f'p.{pages}' if pages else 'see d.visuals'
		lines.append(f'  {len(group)} x {REASON_WORDS[reason]}: {where} (visuals {ranges(v.n for v in group)})')
	return lines


@dataclass(frozen=True)
class Block:
	"""Internal unit the format readers emit in reading order. Not exported."""

	kind: Literal['heading', 'text', 'table']
	text: str  # markdown with links kept and pictures as '[visual n]'; '' for a table
	loc: Loc  # a reader sets page, sheet and cells; the model adds the document name and the heading path
	level: int = 0
	table: int | None = None


@dataclass(frozen=True)
class Extract:
	"""What a format reader returns. Document.build derives sections, the outline and every printed view from it."""

	format: Format
	blocks: tuple[Block, ...]
	tables: tuple[Table, ...] = ()
	links: tuple[Link, ...] = ()
	visuals: tuple[Visual, ...] = ()
	notes: tuple[str, ...] = ()  # limitations in English: hidden sheets, macros not run, pages not read, ...
	page_count: int | None = None  # None for DOCX, XLSX, and HWP files that do not store pages
	sheets: tuple[str, ...] = ()


@dataclass(frozen=True)
class Section:
	n: int
	title: str
	path: tuple[str, ...]  # heading path, outermost first
	text: str
	loc: Loc

	@property
	def location(self) -> str:
		return str(self.loc)

	def __repr__(self) -> str:
		where = self.loc.short()
		return f'{clip(" › ".join(self.path) or self.title, 90)} ({len(self.text):,} chars{", " + where if where else ""})'


@dataclass(frozen=True)
class Document:
	"""A read document. Every string meant for printing is wrapped in <document-content>, with '<' and '>' from the
	file written as '‹' and '›', the convention vision_reader uses for untrusted text.
	"""

	name: str
	url: str
	format: Format
	page_count: int | None
	sheets: tuple[str, ...]
	sections: Listing
	tables: Listing
	links: Listing
	visuals: Listing
	notes: tuple[str, ...]
	visual_only: bool = False

	@property
	def text(self) -> str:
		"""All sections in order. For code, not for printing."""
		return '\n\n'.join(s.text for s in self.sections)

	def read(self, *sections: int) -> str:
		"""Whole sections, each headed by its number, title and place in the file."""
		if not sections:
			raise ValueError('name the sections to read: d.read(2) or d.read(2, 3)')
		return fence('\n\n'.join(_section_text(cast(Section, self.sections[i])) for i in sections))

	def find(self, words: str) -> Listing:
		"""Lines containing `words`, at most FIND_LINES, as 'section i (p.N): line'. Spaces are ignored on both sides,
		because HWP text often spaces out labels ('기 간'). A locator only: it never drops or ranks anything."""
		key = SPACES.sub('', words).casefold()
		hits: list[str] = []
		total = 0
		for section in self.sections:
			for line in section.text.splitlines():
				squashed, origin = _squash(line)
				at = squashed.find(key) if key else -1
				if at < 0:
					continue
				total += 1
				if len(hits) < FIND_LINES:
					start = max(0, origin[at] - 80)
					end = origin[min(at + len(key), len(origin)) - 1] + 120
					where = section.loc.short()
					hits.append(f'section {section.n}{f" ({where})" if where else ""}: {"…" if start else ""}{line[start:end]}')
		if total > FIND_LINES:
			hits.append(f'... {total - FIND_LINES} more lines: use a longer phrase')
		return Listing(hits)

	def __str__(self) -> str:
		count = f'{self.page_count} pages' if self.page_count else f'{len(self.sheets)} sheets' if self.sheets else ''
		lines = [' · '.join(part for part in (clip(self.name, 100), self.format.upper(), count) if part), f'url: {self.url}']
		if self.sections:
			lines.append('Outline (print(d.read(i))):')
			for s in self.sections[:OUTLINE_LINES]:
				title = clip(' › '.join(s.path) or s.title, 90) if s.loc.sheet is None else ''
				lines.append('  '.join(part for part in (f'  {s.n}', s.loc.short(), title) if part))
			if len(self.sections) > OUTLINE_LINES:
				lines.append(f'  ... {len(self.sections) - OUTLINE_LINES} more sections: d.sections[{OUTLINE_LINES}:]')
		lines.append(
			f'Tables {len(self.tables)} (d.tables[i]) · Links {len(self.links)} (d.links) · Visuals {len(self.visuals)}'
			+ (' (d.visuals[i].save() then read_image)' if self.visuals else '')
		)
		lines += visual_lines(self.visuals)
		lines += [f'Note: {note}' for note in self.notes[:NOTE_LINES]]
		if len(self.notes) > NOTE_LINES:
			lines.append(f'Note: ... {len(self.notes) - NOTE_LINES} more in d.notes')
		budget, shown = PRINT_CHARS, 0
		body: list[str] = []
		for s in self.sections:
			piece = _section_text(s)
			if len(piece) > budget and shown:
				break
			body.append(piece if len(piece) <= budget else piece[:budget] + f'\n[... cut: print(d.read({s.n}))]')
			budget -= len(piece) + 2
			shown += 1
			if budget <= 0:
				break
		if body:
			lines += ['---', '\n\n'.join(body)]
			if shown < len(self.sections):
				lines.append(f'[... {len(self.sections) - shown} more sections: print(d.read({shown}))]')
		return fence('\n'.join(lines))

	def __repr__(self) -> str:
		return f'<Document {clip(self.name, 60)!r} {self.format} {len(self.sections)} sections>'

	@classmethod
	def build(cls, extract: Extract, name: str, url: str, digest: str) -> 'Document':
		"""Cut blocks into sections, fill heading paths and document names, and finish the visuals.

		A new section starts at every heading, at every page change, and when the text passes SECTION_CHARS, so a section
		has exactly one location. A heading with nothing under it yet joins the next block's section.
		"""
		locs = _locate(extract.blocks, name)
		sections = _sections(extract, locs)
		at = {b.table: i for i, b in enumerate(extract.blocks) if b.kind == 'table'}
		tables = tuple(
			replace(
				t, loc=replace(locs[at[t.n]] if t.n in at else replace(t.loc, doc=name), cells=t.cell_range(0, len(t.cells) - 1))
			)
			for t in extract.tables
		)
		links = tuple(replace(link, loc=_own_loc(link.loc, link.block, locs, name)) for link in extract.links)
		ordinal = 0
		visuals = []
		for v in extract.visuals:
			ordinal += v.reason == 'embedded_image'
			loc = _own_loc(v.loc, v.block, locs, name)
			stem = f'{digest[:10]}-p{v.loc.page}' if v.reason in PAGE_REASONS else f'{digest[:10]}-v{v.n}'
			label = _label(v.reason, loc, ordinal, name)
			visuals.append(replace(v, loc=loc, label=label, source_url=url, _stem=stem))
		# _pdf.add_pages inserts one outline block per visual even on a scan with no text layer.
		markers = len(extract.visuals) if extract.format == 'pdf' else 0
		visual_only = bool(visuals) and not tables and len(extract.blocks) == markers
		return cls(
			name, url, extract.format, extract.page_count, extract.sheets,
			Listing(sections), Listing(tables), Listing(links), Listing(visuals), extract.notes, visual_only,
		)  # fmt: skip


def _own_loc(loc: Loc, block: int | None, locs: list[Loc], name: str) -> Loc:
	"""The block's place with the heading path, but the item's own page, sheet and cell when it has them."""
	if block is None or block >= len(locs):
		return replace(loc, doc=name)
	return replace(locs[block], page=loc.page or locs[block].page, sheet=loc.sheet or locs[block].sheet, cells=loc.cells)


def _label(reason: str, loc: Loc, ordinal: int, name: str) -> str:
	if reason in PAGE_REASONS:
		prefix = f'p.{loc.page}'
	elif reason == 'embedded_image':
		where = f'p.{loc.page}' if loc.page else f'sheet {clip(loc.sheet or "", 20)}, {loc.cells}' if loc.sheet else ''
		prefix = f'image {ordinal}' + (f' ({where})' if where else '')
	else:
		return shorten_name(name, LABEL_MAX)
	return f'{prefix} of {shorten_name(name, LABEL_MAX - len(prefix) - 4)}'


def _locate(blocks: tuple[Block, ...], name: str) -> list[Loc]:
	"""Each block's place with its heading path. A heading is at the level kordoc or openpyxl gave it."""
	stack: list[tuple[int, str]] = []
	locs = []
	for b in blocks:
		if b.kind == 'heading':
			while stack and stack[-1][0] >= (b.level or 1):
				stack.pop()
			stack.append((b.level or 1, clip(SPACES.sub(' ', b.text).strip(), 100)))
		locs.append(replace(b.loc, doc=name, heading=tuple(text for _, text in stack)))
	return locs


@dataclass
class _Open:
	"""The section being filled."""

	loc: Loc
	origin: int
	pieces: list[str] = field(default_factory=list)
	chars: int = 0
	body: bool = False  # more than headings


class _Builder:
	"""Fills sections in reading order. `origin` numbers the heading-and-page runs, so parts of one run can be told apart."""

	def __init__(self) -> None:
		self.done: list[tuple[Section, int]] = []
		self.cur: _Open | None = None
		self.origin = 0
		self.continues = False

	def flush(self, continues: bool = False) -> None:
		cur = self.cur
		if cur and cur.pieces:
			text = '\n\n'.join(cur.pieces).strip()
			path = cur.loc.heading
			title = (
				path[-1]
				if path
				else clip(SPACES.sub(' ', MARKER.sub('', text).strip().lstrip('#| -').split('\n', 1)[0]).strip(), 60)
			)
			self.done.append((Section(len(self.done), title, path, text, cur.loc), cur.origin))
		self.cur = None
		self.continues = continues

	def put(self, text: str, loc: Loc, body: bool) -> None:
		cur = self.cur
		if cur and cur.body and body:
			if loc.page is not None and cur.loc.page is not None and loc.page != cur.loc.page:
				self.flush()
			elif cur.chars + len(text) > SECTION_CHARS:
				self.flush(continues=True)
		if self.cur is None:
			self.origin += not self.continues
			self.continues = False
			self.cur = _Open(loc, self.origin)
		elif body and not self.cur.body:
			self.cur.loc = loc
		self.cur.pieces.append(text)
		self.cur.chars += len(text) + 2
		self.cur.body = self.cur.body or body

	def heading(self, text: str, loc: Loc) -> None:
		if self.cur and self.cur.body:
			self.flush()
		self.put(text, loc, False)
		assert self.cur
		self.cur.loc = loc

	def table(self, t: Table, loc: Loc) -> None:
		"""Rows go into the open section while they fit. The rest start new sections that repeat the table's header."""
		i, rows, blank = 0, len(t.cells), t.blank()
		while i < rows:
			used = self.cur.chars if self.cur and self.cur.body else 0
			head = sum(len(line) + 1 for line in t.header_lines(i)) + 24
			size = head + len(t.row_line(i, blank)) + 1
			if used and used + size > SECTION_CHARS:
				self.flush(continues=True)
				continue
			j = i + 1
			while j < rows and used + size + len(t.row_line(j, blank)) + 1 <= SECTION_CHARS:
				size += len(t.row_line(j, blank)) + 1
				j += 1
			part = f', rows {t.number(i)}-{t.number(j - 1)}' if (i, j) != (0, rows) else ''
			text = '\n'.join([f'[table {t.n}{part}]', *t.row_lines(i, j)])
			cells = t.cell_range(i, j - 1)
			self.put(text, replace(loc, cells=cells) if cells else loc, True)
			if j < rows:
				self.flush(continues=True)
			i = j

	def sections(self) -> list[Section]:
		self.flush()
		sizes: dict[int, int] = {}
		for _, origin in self.done:
			sizes[origin] = sizes.get(origin, 0) + 1
		seen: dict[int, int] = {}
		out = []
		for section, origin in self.done:
			seen[origin] = seen.get(origin, 0) + 1
			title = f'{section.title} ({seen[origin]}/{sizes[origin]})'.lstrip() if sizes[origin] > 1 else section.title
			out.append(replace(section, title=title))
		return out


def _sections(extract: Extract, locs: list[Loc]) -> list[Section]:
	builder = _Builder()
	for block, loc in zip(extract.blocks, locs, strict=True):
		if block.kind == 'heading':
			builder.heading('#' * min(max(block.level, 1), 6) + ' ' + SPACES.sub(' ', block.text).strip(), loc)
		elif block.kind == 'text':
			for part in _cut(block.text, SECTION_CHARS):
				builder.put(part, loc, True)
		else:
			builder.table(extract.tables[block.table or 0], loc)
	return builder.sections()


def _cut(text: str, limit: int) -> list[str]:
	"""Pack paragraphs into parts of at most `limit` characters; a longer paragraph is cut between lines, then words."""
	pieces: list[tuple[str, str]] = []  # (piece, separator that follows it)
	for paragraph in re.split(r'\n\s*\n', text):
		if len(paragraph) <= limit:
			pieces.append((paragraph, '\n\n'))
			continue
		for line in paragraph.split('\n'):
			while len(line) > limit:
				cut = line.rfind(' ', 0, limit)
				cut = cut if cut > limit // 2 else limit
				pieces.append((line[:cut].rstrip(), ' '))
				line = line[cut:].lstrip()
			pieces.append((line, '\n'))
		pieces[-1] = (pieces[-1][0], '\n\n')
	parts: list[str] = []
	current, gap = '', ''
	for piece, separator in pieces:
		if current and len(current) + len(gap) + len(piece) > limit:
			parts.append(current)
			current = piece
		else:
			current = current + gap + piece if current else piece
		gap = separator
	if current:
		parts.append(current)
	return parts


def _section_text(s: Section) -> str:
	where = s.loc.short()
	head = ' '.join(part for part in (f'## {s.n}', s.title) if part)
	return f'{head}{" · " + where if where else ""}\n{s.text}'


def _squash(line: str) -> tuple[str, list[int]]:
	"""The line without spaces, lower-cased, and where each remaining character was."""
	chars, origin = [], []
	for i, ch in enumerate(line):
		if not ch.isspace():
			for folded in ch.casefold():
				chars.append(folded)
				origin.append(i)
	return ''.join(chars), origin


@dataclass(frozen=True)
class Member:
	n: int
	name: str  # decoded: UTF-8 when the ZIP flag says so, else cp949 as BUFS archives use
	size: int
	format: Format | None  # from the file name; open() checks the bytes. None: not readable here, the reason is in `note`
	note: str = ''

	def __repr__(self) -> str:
		return f'{clip(self.name, 100)} ({self.size:,} bytes, {self.format or "not readable"}){": " + self.note if self.note else ""}'


@dataclass(frozen=True)
class Archive:
	"""A ZIP attachment, one level deep. Members are read only when opened."""

	name: str
	url: str
	members: Listing
	notes: tuple[str, ...]
	_open: Callable[[int], Document] = field(repr=False, compare=False)

	def open(self, i: int) -> Document:
		"""Read member i as a Document named '<zip>/<member>'. Raises DocumentError for an unreadable member."""
		return self._open(i)

	def __str__(self) -> str:
		lines = [f'{clip(self.name, 100)} · ZIP · {len(self.members)} files', f'url: {self.url}', 'Files (a.open(i) reads one):']
		lines += self.members.lines()
		lines += [f'Note: {note}' for note in self.notes]
		return fence('\n'.join(lines))

	def __repr__(self) -> str:
		return f'<Archive {clip(self.name, 60)!r} {len(self.members)} files>'
