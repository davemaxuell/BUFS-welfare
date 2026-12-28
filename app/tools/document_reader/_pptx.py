"""PPTX with the standard library alone. A slide is a page: its number is its place in the presentation's own list, which
the file names inside the ZIP need not follow."""

import hashlib
import io
import posixpath
import re
import zipfile
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from itertools import groupby
from urllib.parse import unquote
from xml.etree import ElementTree as ET

from ._kordoc import MIN_PICTURE_PX, READABLE_IMAGES, _pixels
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
	ranges,
)
from ._xlsx import _number

MAX_SLIDES = 300
MAX_XML = 20 * 1024 * 1024  # one part; a parsed tree takes many times its size
MAX_XML_TOTAL = 100 * 1024 * 1024  # ... and all parts that are parsed, counted each time
MAX_GRID = 100_000  # positions in one table or chart
SAME_ROW = 228_600  # a quarter inch in EMU: shapes whose tops are this close are read left to right
URL = re.compile(r'^(?:https?|mailto|tel|ftp):', re.I)
NOTES_HEAD = '[발표자 메모]'

# What stands for the title and the text of a slide without them.
UNTITLED = '슬라이드 {}'
NOTHING_ELSE = '(no other content)'
# What stands behind the title of a slide that the presentation leaves out.
HIDDEN = ' (hidden slide)'
NOT_SHOWN = 'Pictures in a format that cannot be shown (such as EMF or WMF) or missing from the file are not read'
NO_VALUES = 'A chart stores no values in the file and is not read'
OBJECT = 'An embedded object, drawing or ink is not read'
MEDIA = 'Video and sound are not played or read'
COMMENTS = 'Review comments are not read'


@dataclass
class _Grid:
	cells: list[list[str]]
	merges: list[tuple[int, int, int, int]] = field(default_factory=list)


@dataclass(frozen=True)
class _Picture:
	part: str


Item = str | _Grid | _Picture


@dataclass
class _Slide:
	number: int
	hidden: bool
	title: str = ''
	items: list[Item] = field(default_factory=list)
	links: list[tuple[str, str]] = field(default_factory=list)


class _NoDoctype(ET.TreeBuilder):
	"""Office writes no document type, and one is how entity bombs arrive."""

	def doctype(self, name: str, pubid: str, system: str) -> None:
		raise DocumentError('malformed', 'the presentation declares XML entities or a document type, so it is not read')


def read(raw: bytes) -> Extract:
	"""One level-1 heading per slide (its title, else '슬라이드 N'), then its shapes: the title aside, from top to bottom and
	left to right, also inside groups, and last the speaker's notes under '[발표자 메모]'.

	- Tables and chart values become Tables. SmartArt becomes its text.
	- Pictures become visuals. Small ones, and one that repeats on most slides, are counted in a note.
	- A hidden slide is read and marked '(hidden slide)', as a hidden sheet is.
	"""
	try:
		with zipfile.ZipFile(io.BytesIO(raw)) as zf:
			return _Deck(zf).extract()
	except DocumentError:
		raise
	except Exception as e:  # a damaged file can fail anywhere in zipfile, expat or the walk over its XML
		raise DocumentError(
			'malformed', f'the presentation cannot be read ({type(e).__name__}); it may be damaged: download it again'
		) from None


class _Deck:
	def __init__(self, zf: zipfile.ZipFile) -> None:
		self.zf = zf
		self.parts = set(zf.namelist())
		self.parsed = 0
		self.missed: defaultdict[str, set[int]] = defaultdict(set)
		self.notes: list[str] = []
		self.placed: dict[str, dict[tuple[str, str], tuple[int, int]]] = {}

	def xml(self, part: str) -> ET.Element:
		"""The root of a part, without namespaces on tags and with one branch kept of each AlternateContent."""
		size = self.zf.getinfo(part).file_size
		self.parsed += size
		if size > MAX_XML or self.parsed > MAX_XML_TOTAL:
			raise DocumentError('limit', 'the presentation holds more XML than is safe to read; it is not read')
		parser = ET.XMLParser(target=_NoDoctype())
		parser.feed(self.zf.read(part))
		root = parser.close()
		elements = list(root.iter())
		for element in elements:
			element.tag = element.tag.rpartition('}')[2]
		for element in reversed(elements):
			if any(child.tag == 'AlternateContent' for child in element):
				element[:] = [kept for child in element for kept in _branch(child)]
		return root

	def rels(self, part: str) -> dict[str, tuple[str, str]]:
		"""Relationship id -> (kind, target). The target is a part of the ZIP, or a URL as written."""
		folder, name = posixpath.split(part)
		path = posixpath.join(folder, '_rels', f'{name}.rels')
		if path not in self.parts:
			return {}
		found = {}
		for rel in self.xml(path):
			target = rel.get('Target', '')
			if rel.get('TargetMode') != 'External':
				target = unquote(target)
				target = target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join(folder, target))
			found[rel.get('Id', '')] = rel.get('Type', '').rsplit('/', 1)[-1], target
		return found

	def related(self, rels: dict[str, tuple[str, str]], kind: str) -> str | None:
		return next((target for found, target in rels.values() if found == kind and target in self.parts), None)

	def extract(self) -> Extract:
		main = 'ppt/presentation.xml'
		rels = self.rels(main)
		listed = [rels[_rel(entry, 'id') or ''][1] for entry in self.xml(main).iterfind('sldIdLst/sldId')]
		listed = list(dict.fromkeys(listed))
		slides = [self.slide(part, n) for n, part in enumerate(listed[:MAX_SLIDES], 1)]
		if not listed:
			self.notes.append('The presentation has no slides.')
		if len(listed) > MAX_SLIDES:
			self.notes.append(f'The first {MAX_SLIDES} of {len(listed)} slides were read.')
		if hidden := [s.number for s in slides if s.hidden]:
			self.notes.append(Aside(f'Hidden in the presentation: slide {ranges(hidden)}. The content is shown and marked.'))
		return self.emit(slides, len(listed))

	def slide(self, part: str, number: int) -> _Slide:
		root = self.xml(part)
		rels = self.rels(part)
		slide = _Slide(number, hidden=root.get('show') in ('0', 'false'))
		if (background := root.find('cSld/bg/bgPr/blipFill/blip')) is not None:
			self.picture(background, rels, slide)
		tree = root.find('cSld/spTree')
		if tree is not None:
			self.shapes(tree, rels, self.places(rels), slide)
		if (notes := self.related(rels, 'notesSlide')) and (text := self.speaker_notes(notes, slide)):
			slide.items.append(f'{NOTES_HEAD}\n{text}')
		if any(kind == 'comments' for kind, _ in rels.values()):
			self.missed[COMMENTS].add(number)
		return slide

	def places(self, rels: dict[str, tuple[str, str]]) -> dict[tuple[str, str], tuple[int, int]]:
		"""Where the layout and its master put each placeholder. A slide's placeholder usually stores no position."""
		layout = self.related(rels, 'slideLayout')
		return self.placeholders(layout, 'slideMaster') if layout else {}

	def placeholders(self, part: str, below: str = '') -> dict[tuple[str, str], tuple[int, int]]:
		"""The places of one part, on top of those of the part below it.

		Most slides share a few layouts, and all layouts one master, which can be large. So each part is read once.
		"""
		if part not in self.placed:
			base = self.related(self.rels(part), below) if below else None
			found = dict(self.placeholders(base)) if base else {}
			for shape in self.xml(part).iterfind('cSld/spTree/sp'):
				ph = shape.find('nvSpPr/nvPr/ph')
				if ph is None:
					continue
				at = _offset(shape) or found.get(('type', _kind(ph)))
				if at:
					found['type', _kind(ph)] = at
					if idx := ph.get('idx'):
						found['idx', idx] = at
			self.placed[part] = found
		return self.placed[part]

	def shapes(self, tree: ET.Element, rels, places, slide: _Slide) -> None:
		placed = []
		for shape in tree:
			if shape.tag not in ('sp', 'pic', 'graphicFrame', 'grpSp', 'cxnSp', 'contentPart'):
				continue
			at = _offset(shape)
			if at is None and (ph := shape.find('*/nvPr/ph')) is not None:
				at = places.get(('idx', ph.get('idx', ''))) or places.get(('type', _kind(ph)))
			placed.append((at, shape))
		for shape in _reading_order(placed):
			if shape.tag == 'grpSp':
				self.shapes(shape, rels, places, slide)
			elif shape.tag == 'graphicFrame':
				self.frame(shape, rels, slide)
			elif shape.tag == 'contentPart':
				self.missed[OBJECT].add(slide.number)
			else:
				self.shape(shape, rels, slide)

	def shape(self, shape: ET.Element, rels, slide: _Slide) -> None:
		ph = shape.find('*/nvPr/ph')
		kind = _kind(ph) if ph is not None else None
		if kind == 'sldNum':
			return
		if (click := shape.find('*/cNvPr/hlinkClick')) is not None:
			name = shape.find('*/cNvPr').get('name', '')
			if url := _url(click, rels):
				slide.links.append((name or url, url))
		if shape.find('*/nvPr/videoFile') is not None or shape.find('*/nvPr/audioFile') is not None:
			self.missed[MEDIA].add(slide.number)
		for path in ('blipFill/blip', 'spPr/blipFill/blip'):
			if (blip := shape.find(path)) is not None:
				self.picture(blip, rels, slide)
		if (body := shape.find('txBody')) is None:
			return
		if kind == 'title' and not slide.title:
			slide.title = ' '.join(''.join(t.text or '' for t in p.iter('t')) for p in body.iterfind('p')).strip()
		elif lines := _lines(body, rels, slide.links, bulleted=kind == 'body'):
			slide.items.append('\n'.join(lines))

	def frame(self, frame: ET.Element, rels, slide: _Slide) -> None:
		data = frame.find('graphic/graphicData')
		if data is None:
			return
		if (table := data.find('tbl')) is not None:
			if grid := self.table(table, rels, slide):
				slide.items.append(grid)
		elif (chart := data.find('chart')) is not None:
			target = rels.get(_rel(chart, 'id') or '', ('', ''))[1]
			self.chart(target, slide)
		elif (diagram := data.find('relIds')) is not None:
			target = rels.get(_rel(diagram, 'dm') or '', ('', ''))[1]
			if target in self.parts and (lines := _diagram(self.xml(target))):
				slide.items.append('\n'.join(lines))
			else:
				self.missed[OBJECT].add(slide.number)
		elif blips := data.findall('.//pic/blipFill/blip'):
			for blip in blips:
				self.picture(blip, rels, slide)
		else:
			self.missed[OBJECT].add(slide.number)

	def table(self, table: ET.Element, rels, slide: _Slide) -> _Grid | None:
		rows = [row.findall('tc') for row in table.findall('tr')]
		width = max((len(row) for row in rows), default=0)
		if not width:
			return None
		if len(rows) * width > MAX_GRID:
			self.notes.append(f'Slide {slide.number} has a table over {MAX_GRID:,} positions: its first rows were read.')
			width = min(width, MAX_GRID)
			rows = rows[: MAX_GRID // width]
		grid = _Grid([[''] * width for _ in rows])
		for r, row in enumerate(rows):
			for c, cell in enumerate(row[:width]):
				if (body := cell.find('txBody')) is not None and not (_flag(cell, 'hMerge') or _flag(cell, 'vMerge')):
					grid.cells[r][c] = '\n'.join(_lines(body, rels, slide.links, bulleted=False))
		copied = 0
		for r, row in enumerate(rows):
			for c, cell in enumerate(row[:width]):
				down = min(int(cell.get('rowSpan', 1)), len(rows) - r)
				across = min(int(cell.get('gridSpan', 1)), width - c)
				if _flag(cell, 'hMerge') or _flag(cell, 'vMerge') or (down <= 1 and across <= 1):
					continue
				grid.merges.append((r, c, down, across))
				for rr in range(r, r + down):
					for cc in range(c, c + across):
						if (rr, cc) != (r, c) and not grid.cells[rr][cc] and copied < MAX_COPIED_CHARS:
							grid.cells[rr][cc] = grid.cells[r][c]
							copied += len(grid.cells[r][c])
		return grid

	def chart(self, part: str, slide: _Slide) -> None:
		if part not in self.parts:
			self.missed[NO_VALUES].add(slide.number)
			return
		root = self.xml(part)
		heading = root.find('chart/title')
		title = ''
		if heading is not None:
			title = ''.join(t.text or '' for t in heading.iter('t')) or ' '.join(v.text or '' for v in heading.iter('v'))
		slide.items.append(f'[차트] {title}'.rstrip())
		series = []
		for ser in root.iter('ser'):
			name = ' '.join(v.text or '' for v in ser.findall('tx//v'))
			values = _points(ser, 'val', 'yVal')
			if values:
				series.append((name, _points(ser, 'cat', 'xVal'), values))
		if not series:
			self.missed[NO_VALUES].add(slide.number)
			return
		# Series that share their categories make one table; a scatter chart's series each have their own.
		shared = all(categories == series[0][1] for _, categories, _ in series)
		for group in [series] if shared else [[one] for one in series]:
			categories = group[0][1]
			numbers = sorted(set(categories).union(*(values for _, _, values in group)))
			if len(numbers) * (len(group) + 1) > MAX_GRID:
				self.notes.append(f'Slide {slide.number} has a chart over {MAX_GRID:,} values: it was not read.')
				return
			header = ['', *(name for name, _, _ in group)]
			rows = [[categories.get(i, str(i + 1)), *(values.get(i, '') for _, _, values in group)] for i in numbers]
			slide.items.append(_Grid([header, *rows]))

	def picture(self, blip: ET.Element, rels, slide: _Slide) -> None:
		target = rels.get(_rel(blip, 'embed') or '', ('', ''))[1]
		if target in self.parts:
			slide.items.append(_Picture(target))
		else:
			self.missed[NOT_SHOWN].add(slide.number)

	def speaker_notes(self, part: str, slide: _Slide) -> str:
		rels = self.rels(part)
		lines = []
		for shape in self.xml(part).iter('sp'):
			ph = shape.find('nvSpPr/nvPr/ph')
			if ph is not None and _kind(ph) in ('sldNum', 'sldImg', 'hdr', 'ftr', 'dt'):
				continue
			if (body := shape.find('txBody')) is not None:
				lines += _lines(body, rels, slide.links, bulleted=False)
		return '\n'.join(lines)

	def emit(self, slides: list[_Slide], count: int) -> Extract:
		blocks: list[Block] = []
		tables: list[Table] = []
		links: list[Link] = []
		visuals: list[Visual] = []
		pictures = {item.part for slide in slides for item in slide.items if isinstance(item, _Picture)}
		digests = {part: hashlib.sha256(self.zf.read(part)).hexdigest() for part in pictures}
		shown_on = Counter(
			digest for s in slides for digest in {digests[i.part] for i in s.items if isinstance(i, _Picture)}
		)  # one per slide
		repeated = {digest for digest, n in shown_on.items() if n >= 3 and n * 2 > len(slides)}
		numbers: dict[str, int | None] = {}  # digest -> visual number, None when it is not listed
		tiny = dropped = kept_bytes = 0
		for slide in slides:
			loc = Loc(page=slide.number)
			first = len(blocks)
			title = slide.title or UNTITLED.format(slide.number)
			blocks.append(Block('heading', title + (HIDDEN if slide.hidden else ''), loc, level=1))
			links += [Link(text, url, loc, first) for text, url in slide.links]
			for item in slide.items:
				if isinstance(item, str):
					blocks.append(Block('text', item, loc))
				elif isinstance(item, _Grid):
					n = len(tables)
					tables.append(Table(n, tuple(map(tuple, item.cells)), tuple(item.merges), loc))
					blocks.append(Block('table', '', loc, table=n))
				elif (digest := digests[item.part]) not in repeated:
					if digest not in numbers:
						data = self.zf.read(item.part)
						ext = item.part.rsplit('.', 1)[-1].lower()
						mime = f'image/{"jpeg" if ext == "jpg" else ext}'
						width, height = _pixels(data)
						numbers[digest] = None
						if mime not in READABLE_IMAGES:
							self.missed[NOT_SHOWN].add(slide.number)
						elif 0 < width < MIN_PICTURE_PX and 0 < height < MIN_PICTURE_PX:
							tiny += 1
						elif len(visuals) >= MAX_IMAGES or kept_bytes + len(data) > MAX_IMAGE_BYTES:
							dropped += 1
						else:
							kept_bytes += len(data)
							numbers[digest] = n = len(visuals)
							visuals.append(Visual(n, 'embedded_image', loc, '', '', mime, lambda d=data: d, block=len(blocks)))
					if (n := numbers[digest]) is not None:
						blocks.append(Block('text', f'[visual {n}]', loc))
			# Without a line of its own a slide would share the next slide's section.
			if len(blocks) == first + 1:
				blocks.append(Block('text', NOTHING_ELSE, loc))
		notes = [*self.notes, *(f'{what} (slide {ranges(where)}).' for what, where in self.missed.items())]
		if repeated:
			notes.append(
				Aside(f'{len(repeated)} pictures that repeat on most slides, such as a logo, are not listed as visuals.')
			)
		if tiny:
			notes.append(
				Aside(f'{tiny} small pictures (under {MIN_PICTURE_PX} px: bullets, rules, icons) are not listed as visuals.')
			)
		if dropped:
			notes.append(f'{dropped} pictures were not kept: over {MAX_IMAGES} pictures or {MAX_IMAGE_BYTES // 2**20} MB.')
		return Extract('pptx', tuple(blocks), tuple(tables), tuple(links), tuple(visuals), tuple(notes), count)


def _branch(element: ET.Element) -> list[ET.Element]:
	"""An AlternateContent as the newer form when it says something, else its fallback (often a picture of the object)."""
	if element.tag != 'AlternateContent':
		return [element]
	choice, fallback = element.find('Choice'), element.find('Fallback')
	if choice is not None and (fallback is None or any(e.tag in ('t', 'blip', 'chart') for e in choice.iter())):
		return list(choice)
	return list(fallback) if fallback is not None else []


def _rel(element: ET.Element, name: str) -> str | None:
	return next((value for key, value in element.attrib.items() if key.endswith(f'relationships}}{name}')), None)


def _flag(element: ET.Element, name: str) -> bool:
	return element.get(name) in ('1', 'true')


def _kind(ph: ET.Element) -> str:
	kind = ph.get('type', 'obj')
	return {'ctrTitle': 'title', 'obj': 'body'}.get(kind, kind)


def _offset(shape: ET.Element) -> tuple[int, int] | None:
	"""(top, left), when the shape stores its own."""
	for path in ('spPr/xfrm/off', 'xfrm/off', 'grpSpPr/xfrm/off'):
		if (off := shape.find(path)) is not None:
			return int(off.get('y', 0)), int(off.get('x', 0))
	return None


def _reading_order(placed: list[tuple[tuple[int, int] | None, ET.Element]]) -> list[ET.Element]:
	"""The title, then rows from the top, each from the left. A shape with no known place keeps the file's order, last."""
	titles = [s for _, s in placed if (ph := s.find('*/nvPr/ph')) is not None and _kind(ph) == 'title']
	rows: list[list[tuple[int, ET.Element]]] = []
	top = None
	for (y, x), shape in sorted(((at, s) for at, s in placed if at and s not in titles), key=lambda p: p[0]):
		if top is None or y - top > SAME_ROW:
			rows.append([])
			top = y
		rows[-1].append((x, shape))
	ordered = [shape for row in rows for _, shape in sorted(row, key=lambda p: p[0])]
	return titles + ordered + [s for at, s in placed if not at and s not in titles]


def _url(click: ET.Element, rels) -> str | None:
	url = rels.get(_rel(click, 'id') or '', ('', ''))[1]
	return url if URL.match(url) else None


def _paragraph(p: ET.Element, rels, links: list[tuple[str, str]]) -> str:
	runs: list[tuple[str | None, str]] = []  # (link, text)
	for child in p:
		if child.tag in ('pPr', 'endParaRPr'):
			continue
		if child.tag == 'br':
			runs.append((None, '\n'))
			continue
		click = child.find('rPr/hlinkClick')
		# Every 't' below: an equation keeps its characters deeper than a run does.
		runs.append((_url(click, rels) if click is not None else None, ''.join(t.text or '' for t in child.iter('t'))))
	out = []
	for url, group in groupby(runs, key=lambda run: run[0]):
		text = ''.join(t for _, t in group)
		if url and text.strip():
			links.append((text.strip(), url))
			text = f'[{text}]({url})'
		out.append(text)
	return ''.join(out).replace('\v', '\n').strip()


def _lines(body: ET.Element, rels, links: list[tuple[str, str]], bulleted: bool) -> list[str]:
	"""A text body as lines, with '- ' or a number before a list item and two spaces per level."""
	lines = []
	counts: dict[int, int] = {}
	for p in body.iterfind('p'):
		text = _paragraph(p, rels, links)
		if not text:
			continue
		props = p.find('pPr')
		level = int(props.get('lvl', 0)) if props is not None else 0
		tags = {child.tag: child for child in props} if props is not None else {}
		counts = {depth: n for depth, n in counts.items() if depth <= level}
		mark = ''
		if (auto := tags.get('buAutoNum')) is not None:
			counts[level] = counts[level] + 1 if level in counts else int(auto.get('startAt', 1))
			mark = f'{counts[level]}. '
		else:
			counts.pop(level, None)
			if 'buChar' in tags or 'buBlip' in tags or (bulleted and 'buNone' not in tags):
				mark = '- '
		lines.append('  ' * min(level, 8) + mark + text)
	return lines


def _points(ser: ET.Element, *names: str) -> dict[int, str]:
	"""A series' cached values by position, numbers as their format shows them. Categories on several levels are joined."""
	source = next((found for name in names if (found := ser.find(name)) is not None), None)
	if source is None:
		return {}
	number_format = source.findtext('.//formatCode')
	out: dict[int, str] = {}
	for point in source.iter('pt'):
		at, value = int(point.get('idx', 0)), point.findtext('v') or ''
		if number_format is not None:
			try:
				value = _number(float(value), number_format)
			except ValueError:
				pass
		out[at] = f'{value} {out[at]}' if at in out else value
	return out


def _diagram(root: ET.Element) -> list[str]:
	"""SmartArt's text in the order of its tree, which the order of the points in the file need not be."""
	points = {p.get('modelId', ''): p for p in root.iterfind('ptLst/pt')}
	children: defaultdict[str, list[tuple[int, str]]] = defaultdict(list)
	for link in root.iterfind('cxnLst/cxn'):
		if link.get('type', 'parOf') == 'parOf':
			children[link.get('srcId', '')].append((int(link.get('srcOrd', 0)), link.get('destId', '')))
	lines: list[str] = []
	seen: set[str] = set()

	def walk(key: str, depth: int) -> None:
		if key in seen or key not in points:
			return
		seen.add(key)
		point = points[key]
		if point.get('type', 'node') in ('node', 'asst') and (body := point.find('t')) is not None:
			text = ' '.join(''.join(t.text or '' for t in p.iter('t')) for p in body.iterfind('p')).strip()
			if text:
				lines.append('  ' * max(min(depth - 1, 8), 0) + f'- {text}')
		for _, child in sorted(children[key]):
			walk(child, depth + 1)

	for key, point in points.items():
		if point.get('type') == 'doc':
			walk(key, 0)
	for key in points:
		walk(key, 1)
	return lines
