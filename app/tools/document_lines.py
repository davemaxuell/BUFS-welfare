"""A document as plain lines of text, with its tables and what could not be read."""

import re
from dataclasses import dataclass
from unicodedata import normalize

from app.core.personal_data import split
from document_reader import MAX_PAGES, Document, Table

NAME_CHARS = 120
# How many lines with the names of its columns a row can bring along, beside the heading of its page.
NAMING = 6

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
