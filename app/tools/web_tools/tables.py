"""HTML tables as rows of text, with merged cells (rowspan, colspan) copied into every row and column they cover.

The span expansion follows html-table-takeout 1.1.2 (https://github.com/lawcal/html-table-takeout), rewritten for lxml
elements: spans stay inside their row group, rowspan="0" runs to the end of the group, and spans are clamped. Copies
stop once a table's copied text reaches MAX_COPIED_CHARS, so a few hostile spans cannot grow a small page into megabytes.

html-table-takeout is under the MIT License:

	Copyright (c) 2025 Calvin Law

	Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
	documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
	rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
	persons to whom the Software is furnished to do so, subject to the following conditions:

	The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
	Software.

	THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
	WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
	COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
	OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
"""

from collections.abc import Iterator
from copy import deepcopy
from dataclasses import dataclass

from lxml.html import HtmlElement

from .links import Area, area_of, clean, hidden, href_of, label_of

MAX_COLSPAN = 50
MAX_ROWSPAN = 65534
MAX_COPIED_CHARS = 100_000
PRINT_ROWS = 40
GROUPS = ('thead', 'tbody', 'tfoot')
# What a data cell does not hold: a page laid out with a table puts its headings, menus and forms in the cells.
LAYOUT_CONTENT = './/*[self::h1 or self::h2 or self::h3 or self::h4 or self::h5 or self::h6 or self::nav or self::form or self::iframe or self::article or self::section]'


@dataclass(frozen=True)
class Table:
	"""One data table. Linked cells read as [text](url); header is empty when the table has no header row."""

	caption: str
	header: tuple[str, ...]
	rows: tuple[tuple[str, ...], ...]
	area: Area = 'page'

	def records(self) -> list[dict[str, str]]:
		"""Rows as {header: cell} dictionaries; a repeated header gets ' (2)', and no header gives column numbers."""
		names = self.header or tuple(str(i) for i in range(max(map(len, self.rows), default=0)))
		keys = [name if name not in names[:i] else f'{name} ({names[:i].count(name) + 1})' for i, name in enumerate(names)]
		return [dict(zip(keys, row)) for row in self.rows]

	def __str__(self) -> str:
		lines = [f'Table: {self.caption}'] if self.caption else []
		if self.header:
			lines += [row_markdown(self.header), '|' + '---|' * len(self.header)]
		lines += [row_markdown(r) for r in self.rows[:PRINT_ROWS]]
		if len(self.rows) > PRINT_ROWS:
			lines.append(f'... {len(self.rows) - PRINT_ROWS} more rows in .rows')
		return '\n'.join(lines)

	def __repr__(self) -> str:
		width = max([len(self.header), *map(len, self.rows)])
		head = ' | '.join(self.header) if self.header else 'no header'
		where = '' if self.area == 'page' else f' [{self.area}]'
		return f'{self.caption or "table"} ({len(self.rows)} rows x {width} columns){where}: {head}'[:200]


def row_markdown(cells: tuple[str, ...]) -> str:
	return '| ' + ' | '.join(c.replace('|', '\\|') for c in cells) + ' |'


def is_layout(table: HtmlElement) -> bool:
	"""A table that lays out the page instead of holding data: it wraps other tables, says so, or holds page parts."""
	if table.find('.//table') is not None or table.get('role') in ('presentation', 'none'):
		return True
	if table.find('caption') is not None or table.find('.//th') is not None:
		return False
	return bool(table.xpath(LAYOUT_CONTENT))


def leaf_tables(doc: HtmlElement) -> Iterator[HtmlElement]:
	"""The data tables: shown, holding no other table, and not laying out the page."""
	for table in doc.iter('table'):
		if not hidden(table) and not is_layout(table):
			yield table


def unwrap_layout(doc: HtmlElement) -> None:
	"""Turn layout tables into plain blocks, so their headings and lists read as such instead of as one table row."""
	for table in [t for t in doc.iter('table') if is_layout(t)]:
		table.tag = 'div'
		for part in table:
			rows = [part] if part.tag == 'tr' else [tr for tr in part if tr.tag == 'tr'] if part.tag in GROUPS else []
			if part.tag == 'caption':
				part.tag = 'p'
			for el in [*([part] if part.tag in GROUPS else []), *rows, *(c for tr in rows for c in tr if c.tag in ('td', 'th'))]:
				el.tag = 'div'


def find_tables(doc: HtmlElement, base: str, charset: str = 'utf-8') -> list[Table]:
	tables = []
	for table in leaf_tables(doc):
		grid = _grid(table)
		lead = next((i for i, (_, header_like) in enumerate(grid) if not header_like), len(grid))
		# Header cells read as plain text: their links only re-sort the table.
		texts = [
			[clean(cell.text_content()) if i < lead else _cell_text(cell, base, charset) for cell in cells]
			for i, (cells, _) in enumerate(grid)
		]
		width = max(map(len, texts), default=0)
		if width < 2 or len(texts) < 2:
			continue
		rows = tuple(tuple(r) for r in texts[lead:] if any(r))
		if rows:
			caption = table.find('caption')
			tables.append(
				Table(
					caption=clean(caption.text_content()) if caption is not None else '',
					header=_join_header(texts[:lead], width),
					rows=rows,
					area=area_of(table),
				)
			)
	return tables


def _join_header(rows: list[list[str]], width: int) -> tuple[str, ...]:
	"""Stacked header rows become one row: 'Period / Start' for each column, repeats (from colspans) shown once."""
	columns = []
	for i in range(width):
		parts: list[str] = []
		for row in rows:
			if i < len(row) and row[i] and row[i] not in parts:
				parts.append(row[i])
		columns.append(' / '.join(parts))
	return tuple(columns) if rows else ()


def flatten_spans(table: HtmlElement) -> None:
	"""Rewrite a table in place so every row holds its own copy of each cell that spans rows or columns. A table whose
	copies would pass MAX_COPIED_CHARS keeps its spans."""
	caption = table.find('caption')
	if caption is not None:
		note = table.makeelement('p', {})
		note.text = clean(caption.text_content())
		table.addprevious(note)
		table.remove(caption)
	budget = [MAX_COPIED_CHARS]
	groups = [(rows, _expand(rows, budget)) for rows in _row_groups(table)]
	if budget[0] < 0:
		return
	for rows, grid in groups:
		for tr, cells in zip(rows, grid):
			for old in [c for c in tr if c.tag in ('td', 'th')]:
				tr.remove(old)
			for cell in cells:
				copy = deepcopy(cell)
				copy.attrib.pop('rowspan', None)
				copy.attrib.pop('colspan', None)
				copy.tail = None
				tr.append(copy)


def _grid(table: HtmlElement) -> list[tuple[list[HtmlElement], bool]]:
	"""Each row's cells after span expansion, with whether the row is a header row (in <thead> or all <th>)."""
	out = []
	budget = [MAX_COPIED_CHARS]
	for rows in _row_groups(table):
		for tr, cells in zip(rows, _expand(rows, budget)):
			in_head = tr.getparent() is not None and tr.getparent().tag == 'thead'
			out.append((cells, bool(cells) and (in_head or all(c.tag == 'th' for c in cells))))
	return out


def _row_groups(table: HtmlElement) -> list[list[HtmlElement]]:
	"""Rows grouped by <thead>, <tbody> and <tfoot>; rows directly under <table> form groups of their own."""
	groups: list[list[HtmlElement]] = []
	loose: list[HtmlElement] = []
	for child in table:
		if child.tag == 'tr':
			loose.append(child)
			continue
		if loose:
			groups.append(loose)
			loose = []
		if child.tag in GROUPS:
			groups.append([tr for tr in child if tr.tag == 'tr'])
	if loose:
		groups.append(loose)
	return [[tr for tr in rows if not hidden(tr)] for rows in groups]


def _expand(rows: list[HtmlElement], budget: list[int]) -> list[list[HtmlElement]]:
	"""The cell element at every grid position of one row group. A copy past the table's budget[0] characters is an
	empty cell, so the grid keeps its shape."""
	out = []
	carry: dict[int, tuple[HtmlElement, int]] = {}  # column -> (cell, rows it still covers)
	sizes: dict[HtmlElement, int] = {}
	for tr in rows:
		row: list[HtmlElement] = []
		below: dict[int, tuple[HtmlElement, int]] = {}

		def place(cell: HtmlElement, rows_left: int, column: int, copy: bool) -> None:
			if copy:
				size = sizes.setdefault(cell, len(cell.text_content()))
				budget[0] -= size
				if budget[0] < 0 and size:
					cell = cell.makeelement(cell.tag, {})
			row.append(cell)
			if rows_left > 1:
				below[column] = (cell, rows_left - 1)

		for cell in (c for c in tr if c.tag in ('td', 'th')):
			while len(row) in carry:
				place(*carry.pop(len(row)), len(row), True)
			rowspan = _span(cell.get('rowspan'), MAX_ROWSPAN) or MAX_ROWSPAN
			for i in range(max(1, _span(cell.get('colspan'), MAX_COLSPAN))):
				place(cell, rowspan, len(row), i > 0)
		for column in sorted(carry):
			place(*carry[column], len(row), True)
		carry = below
		out.append(row)
	return out


def _span(value: str | None, limit: int) -> int:
	digits = ''.join(c for c in (value or '1').split('.')[0] if c.isdigit())
	return min(int(digits or 1), limit)


def _cell_text(cell: HtmlElement, base: str, charset: str) -> str:
	parts: list[str] = [cell.text or '']
	for child in cell:
		parts.append(_inline(child, base, charset))
		parts.append(child.tail or '')
	return clean(''.join(parts))


def _inline(el: HtmlElement, base: str, charset: str) -> str:
	if not isinstance(el.tag, str) or el.tag in ('script', 'style', 'template'):
		return ''
	if el.tag in ('a', 'area'):
		text, url = label_of(el), href_of(el, base, charset)
		return f' [{text}]({url}) ' if url and text else f' {text} '
	if el.tag == 'br':
		return ' '
	if el.tag == 'img':
		return f' {clean(el.get("alt"))} '
	parts = [el.text or '']
	for child in el:
		parts.append(_inline(child, base, charset))
		parts.append(child.tail or '')
	return ''.join(parts)
