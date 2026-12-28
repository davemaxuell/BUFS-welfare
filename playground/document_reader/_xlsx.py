"""XLSX through openpyxl (MIT). kordoc reads XLSX too, but drops A1 coordinates, hidden flags and number formats, and
turns the first row into a header; a course list must be citable by cell and must show what is hidden."""

import io
import re
import warnings
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from openpyxl import load_workbook

from ._model import (
	MAX_COPIED_CHARS,
	MAX_IMAGE_BYTES,
	MAX_IMAGES,
	Aside,
	Block,
	DocumentError,
	Extract,
	Link,
	Loc,
	Table,
	Visual,
	column_letters,
)
from ._sniff import macro_note

MAX_CELLS = 200_000  # non-empty cells per workbook; the rest is named in a note
MAX_GRID = 1_000_000  # positions in one sheet's table
MIN_PICTURE_PX = 48
URL = re.compile(r'^(?:https?|mailto|tel|ftp):', re.I)
DECIMALS = re.compile(r'\.(0+)')


def read(raw: bytes) -> Extract:
	"""One level-1 heading block per sheet (titled 'name', plus '(hidden sheet)' for hidden and veryHidden), then one Table
	for the sheet's used range with empty edge rows and columns trimmed.

	- Loaded twice, never read-only (read-only mode loses merged ranges): `data_only=False` finds formula cells, and
	  `data_only=True` gives their cached values. A formula with no cached value shows as its formula text and a note says so.
	- Values as Excel shows them for the common formats: ISO dates, percent, '#,##0' with separators, whole floats without
	  '.0'. Other custom formats show the stored value.
	- Merged ranges are filled across their cells; hidden rows and columns are kept and marked.
	- Comments follow the table as 'C5 (author): ...'; hyperlinks become links at their cell; pictures become visuals.
	- Loc: Loc(sheet=name, cells='A18:O45'), the cells a section covers.
	"""
	try:
		with warnings.catch_warnings():
			warnings.simplefilter('ignore')
			book = load_workbook(io.BytesIO(raw), keep_vba=False, keep_links=False)
			cached = load_workbook(io.BytesIO(raw), data_only=True, keep_vba=False, keep_links=False)
	except Exception as e:
		raise DocumentError(
			'malformed', f'the workbook cannot be read ({type(e).__name__}); it may be damaged: download it again'
		) from None
	out = _Workbook()
	for ws in book.worksheets:
		out.sheet(ws, cached[ws.title])
	if book.chartsheets:
		out.notes.append(f'{len(book.chartsheets)} chart sheets are not read.')
	if macros := macro_note(raw, 'xlsx'):
		out.notes.append(macros)
	return Extract(
		'xlsx',
		tuple(out.blocks),
		tuple(out.tables),
		tuple(out.links),
		tuple(out.visuals),
		tuple(out.notes),
		None,
		tuple(out.names),
	)


class _Workbook:
	def __init__(self) -> None:
		self.blocks: list[Block] = []
		self.tables: list[Table] = []
		self.links: list[Link] = []
		self.visuals: list[Visual] = []
		self.notes: list[str] = []
		self.names: list[str] = []
		self.cells = 0
		self.picture_bytes = 0

	def sheet(self, ws, cached) -> None:
		name = ws.title
		hidden = ws.sheet_state != 'visible'
		self.names.append(f'{name} (hidden)' if hidden else name)
		self.blocks.append(Block('heading', f'{name} (hidden sheet)' if hidden else name, Loc(sheet=name), level=1))
		if hidden:
			self.notes.append(Aside(f'Sheet {name} is hidden in the workbook. Its content is shown and marked.'))
		populated = {
			(r, c): cell for (r, c), cell in ws._cells.items() if cell.value not in (None, '')
		}  # openpyxl keeps no public index
		if self.cells >= MAX_CELLS:
			self.blocks.append(Block('text', '(not read: the workbook passed the cell limit)', Loc(sheet=name)))
			self.notes.append(f'Sheet {name} was not read: the workbook has more than {MAX_CELLS:,} cells.')
			return
		order = sorted(populated)
		stopped = None
		if self.cells + len(order) > MAX_CELLS:
			order = order[: MAX_CELLS - self.cells]
			stopped = order[-1][0] if order else 0
		self.cells += len(order)
		keep = {k: populated[k] for k in order}
		if not keep:
			self.blocks.append(Block('text', '(no cells with content)', Loc(sheet=name)))
		else:
			self._table(ws, cached, keep, stopped)
		self._comments(ws)
		self._pictures(ws)
		if charts := len(getattr(ws, '_charts', ())):
			self.notes.append(f'Sheet {name} has {charts} charts. Chart data is not read.')

	def _table(self, ws, cached, keep: dict, stopped: int | None) -> None:
		name = ws.title
		r0, r1 = min(r for r, _ in keep), max(r for r, _ in keep)
		c0, c1 = min(c for _, c in keep), max(c for _, c in keep)
		merged = [m for m in ws.merged_cells.ranges if (m.min_row, m.min_col) in keep]
		for m in merged:
			r1, c1 = max(r1, m.max_row), max(c1, m.max_col)
		if (r1 - r0 + 1) * (c1 - c0 + 1) > MAX_GRID:
			r1 = r0 + MAX_GRID // (c1 - c0 + 1) - 1
			self.notes.append(f'Sheet {name} was read to row {r1}: its table is larger than {MAX_GRID:,} positions.')
		if stopped is not None:
			self.notes.append(f'Sheet {name} was read to row {stopped}: the workbook passed {MAX_CELLS:,} cells.')
		grid = [[''] * (c1 - c0 + 1) for _ in range(r1 - r0 + 1)]
		uncached = 0
		for (r, c), cell in keep.items():
			if r > r1:
				continue
			text, missing = self._show(cell, cached[cell.coordinate])
			uncached += missing
			if url := self._link(cell, name):
				text = f'[{text}]({url})'
			grid[r - r0][c - c0] = text
		merges, copied = [], 0
		for m in merged:
			top, left = m.min_row - r0, m.min_col - c0
			rs, cs = min(m.max_row, r1) - m.min_row + 1, min(m.max_col, c1) - m.min_col + 1
			if rs <= 0 or cs <= 0 or (rs == 1 and cs == 1):
				continue
			merges.append((top, left, rs, cs))
			for rr in range(top, top + rs):
				for cc in range(left, left + cs):
					if (rr, cc) != (top, left) and copied < MAX_COPIED_CHARS:
						grid[rr][cc] = grid[top][left]
						copied += len(grid[top][left])
		rows = {r for r, d in ws.row_dimensions.items() if d.hidden and r0 <= r <= r1}
		cols = {
			c for d in ws.column_dimensions.values() if d.hidden for c in range(d.min or 0, (d.max or 0) + 1) if c0 <= c <= c1
		}
		if rows or cols:
			self.notes.append(
				Aside(
					f'Sheet {name} has {len(rows)} hidden rows and {len(cols)} hidden columns. They are shown and marked (hidden).'
				)
			)
		if uncached:
			self.notes.append(
				f'Sheet {name} has {uncached} formulas with no stored result (the file was saved without calculating): '
				'the formula is shown instead of a value.'
			)
		n = len(self.tables)
		table = Table(
			n, tuple(tuple(row) for row in grid), tuple(merges), Loc(sheet=name), r0, c0, frozenset(rows), frozenset(cols)
		)
		self.tables.append(table)
		self.blocks.append(Block('table', '', Loc(sheet=name), table=n))

	def _show(self, cell, cached_cell) -> tuple[str, int]:
		"""The cell as Excel shows it, and 1 when it is a formula with no stored result."""
		value = cell.value
		if cell.data_type == 'f':
			shown = cached_cell.value
			if shown is None:
				return str(value if isinstance(value, str) else getattr(value, 'text', '=?')), 1
			return _format(shown, cell.number_format), 0
		return _format(value, cell.number_format), 0

	def _link(self, cell, sheet: str) -> str | None:
		link = cell.hyperlink
		url = (link.target or '') if link else ''
		if not URL.match(url):
			return None
		self.links.append(
			Link(str(cell.value) if cell.value not in (None, '') else url, url, Loc(sheet=sheet, cells=cell.coordinate))
		)
		return url

	def _comments(self, ws) -> None:
		lines = []
		for (_, _), cell in sorted(ws._cells.items()):
			if cell.comment and cell.comment.text.strip():
				who = f' ({cell.comment.author})' if cell.comment.author else ''
				lines.append(f'{cell.coordinate}{who}: {cell.comment.text.strip()}')
		if lines:
			self.blocks.append(Block('text', 'Comments:\n' + '\n'.join(lines), Loc(sheet=ws.title)))

	def _pictures(self, ws) -> None:
		tiny = 0
		for image in getattr(ws, '_images', ()):
			anchor = getattr(image.anchor, '_from', None)
			where = f'{column_letters(anchor.col + 1)}{anchor.row + 1}' if anchor is not None else None
			if image.width < MIN_PICTURE_PX and image.height < MIN_PICTURE_PX:
				tiny += 1
				continue
			data = image._data()
			if len(self.visuals) >= MAX_IMAGES or self.picture_bytes + len(data) > MAX_IMAGE_BYTES:
				self.notes.append(f'Pictures past {MAX_IMAGES} or {MAX_IMAGE_BYTES // 2**20} MB were not kept.')
				return
			self.picture_bytes += len(data)
			n = len(self.visuals)
			loc = Loc(sheet=ws.title, cells=where)
			mime = 'image/jpeg' if str(image.format).lower() in ('jpeg', 'jpg') else f'image/{str(image.format).lower() or "png"}'
			self.visuals.append(Visual(n, 'embedded_image', loc, '', '', mime, lambda d=data: d, block=len(self.blocks)))
			self.blocks.append(Block('text', f'[visual {n}: picture at {where or "unknown cell"}]', loc))
		if tiny:
			self.notes.append(
				Aside(f'Sheet {ws.title} has {tiny} small pictures (under {MIN_PICTURE_PX} px), not listed as visuals.')
			)


def _format(value: object, number_format: str) -> str:
	"""A cell value as Excel shows it for the common formats; anything else is the stored value."""
	if value is None:
		return ''
	if isinstance(value, bool):
		return 'TRUE' if value else 'FALSE'
	if isinstance(value, datetime):
		return (
			value.date().isoformat()
			if value.time() == time()
			else value.isoformat(sep=' ', timespec='seconds' if value.second else 'minutes')
		)
	if isinstance(value, date):
		return value.isoformat()
	if isinstance(value, time):
		return value.isoformat(timespec='seconds' if value.second else 'minutes')
	if isinstance(value, timedelta):
		return str(value)
	if isinstance(value, int | float | Decimal):
		return _number(float(value) if isinstance(value, Decimal) else value, number_format)
	return str(value)


def _number(value: float, number_format: str) -> str:
	main = number_format.split(';')[0]
	decimals = len(match.group(1)) if (match := DECIMALS.search(main)) else 0
	if '%' in main:
		return f'{value * 100:.{decimals}f}%'
	if '#,##0' in main:
		return f'{value:,.{decimals}f}'
	if re.fullmatch(r'0(\.0+)?', main):
		return f'{value:.{decimals}f}'
	if isinstance(value, float):
		return str(int(value)) if value == value and abs(value) < 1e15 and value == int(value) else format(value, '.15g')
	return str(value)
