"""HWP, HWPX, DOCX and PDF text through kordoc, one Node process per document (node/bridge.mjs).

A process per call costs about 2 s of Node start-up but needs no lifecycle: a crash, hang or memory blow-up ends with
that process, concurrent calls share nothing, and the REPL worker can restart freely.
"""

import base64
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
from collections import Counter
from pathlib import Path
from urllib.parse import unquote

from ._model import (
	MAX_COPIED_CHARS,
	MAX_IMAGE_BYTES,
	MAX_IMAGES,
	Aside,
	Block,
	DocumentError,
	ErrorKind,
	Extract,
	Format,
	Link,
	Loc,
	Table,
	Visual,
)

NODE_DIR = Path(__file__).parent / 'node'
INSTALL = f'run `npm ci --omit=optional --ignore-scripts` in {NODE_DIR}'  # package-lock.json pins kordoc 4.25.106
TIMEOUT_S = 120
NODE_HEAP_MB = 1024
MAX_OUTPUT = 64 * 1024 * 1024
RUNNING = threading.BoundedSemaphore(3)  # documents read at once, each in a process of up to NODE_HEAP_MB
MIN_PICTURE_PX = 48  # pictures under this on both sides (bullets, rules, logos' pieces) are counted, not listed
READABLE_IMAGES = ('image/png', 'image/jpeg', 'image/webp', 'image/gif', 'image/bmp')
FILE_TYPES: dict[str, set[str]] = {'hwp': {'hwp', 'hwp3'}, 'hwpx': {'hwpx'}, 'docx': {'docx'}, 'pdf': {'pdf'}}
ERRORS: dict[str, ErrorKind] = {  # kordoc failure code -> our kind; an unknown code is 'malformed'
	'ENCRYPTED': 'encrypted',
	'DRM_PROTECTED': 'encrypted',
	'UNSUPPORTED_FORMAT': 'unsupported',
	'PARSE_ERROR': 'malformed',
	'CORRUPTED': 'malformed',
	'ZIP_BOMB': 'limit',
	'DECOMPRESSION_BOMB': 'limit',
	'OUTPUT_TOO_LARGE': 'limit',
	'MISSING_DEPENDENCY': 'engine',
}
WARNINGS = {  # kordoc warning code -> note. NEEDS_OCR and the OCR codes are left out: _pdf alone decides which pages need vision
	'SKIPPED_IMAGE': 'a picture could not be read and was skipped',
	'SKIPPED_OLE': 'an embedded object (OLE) was skipped',
	'TRUNCATED_TABLE': 'a table was cut short',
	'UNSUPPORTED_ELEMENT': 'an element of a kind that is not read was skipped',
	'BROKEN_ZIP_RECOVERY': 'the file container was damaged and only partly recovered',
	'LENIENT_CFB_RECOVERY': 'the file container was damaged and only partly recovered',
	'MALFORMED_XML': 'some XML in the file is malformed and was skipped',
	'PARTIAL_PARSE': 'only part of the file could be parsed',
	'HIDDEN_TEXT_FILTERED': 'hidden text was left out',
	'PAGE_BOUNDARY_APPROXIMATE': 'page boundaries are approximate',
}
IGNORED_WARNINGS = {'NEEDS_OCR', 'OCR_FALLBACK', 'OCR_FAILED', 'OCR_APPLIED', 'OCR_LOW_CONF', 'COM_EMPTY', 'DRM_COM_FALLBACK'}
IMAGE = re.compile(r'!\[[^\]]*\]\(([^)\s]+)\)')
LINK = re.compile(r'\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\(([^)\s]+)\)')
SCHEME = re.compile(r'^(?:https?|mailto|tel|ftp):', re.I)


def child_env() -> dict[str, str]:
	"""What the Node process inherits: nothing but what it needs to start. API keys and tokens never reach it."""
	env = {k: os.environ[k] for k in ('PATH', 'SYSTEMROOT', 'TEMP', 'TMP') if k in os.environ}
	return env | {'KORDOC_OFFLINE': '1', 'KORDOC_NO_HANCOM': '1'}


def read(raw: bytes, fmt: Format, pages: tuple[int, int] | None = None, images: bool = True) -> Extract:
	"""Run the bridge and translate its JSON into an Extract. The kordoc wire format never leaves this module."""
	node = shutil.which('node')
	if node is None:
		raise DocumentError(
			'engine',
			f'Node.js 20 or later is needed to read {fmt.upper()} files and was not found on PATH: install it, then {INSTALL}',
		)
	if not (NODE_DIR / 'node_modules' / 'kordoc').is_dir():
		raise DocumentError('engine', f'the kordoc package is not installed: {INSTALL}')
	options: dict[str, object] = {'images': images, 'memos': True, 'maxImages': MAX_IMAGES, 'maxImageBytes': MAX_IMAGE_BYTES}
	options['maxOutput'] = MAX_OUTPUT
	if pages:
		options['pages'] = f'{pages[0]}-{pages[1]}'
	with RUNNING, tempfile.TemporaryDirectory() as tmp:
		try:
			done = subprocess.run(
				[node, f'--max-old-space-size={NODE_HEAP_MB}', str(NODE_DIR / 'bridge.mjs'), json.dumps(options)],
				input=raw,
				capture_output=True,
				timeout=TIMEOUT_S,
				cwd=tmp,
				env=child_env(),
				creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
			)
		except subprocess.TimeoutExpired:
			raise DocumentError(
				'limit', f'reading took more than {TIMEOUT_S} s and was stopped; the file is too complex'
			) from None
		except OSError as e:
			raise DocumentError('engine', f'Node.js could not be started ({e})') from None
	if done.returncode != 0:
		tail = done.stderr.decode('utf-8', 'replace').strip().splitlines()[-1:] or ['no message']
		if 'out of memory' in done.stderr.decode('utf-8', 'replace'):
			raise DocumentError('limit', f'reading needed more than {NODE_HEAP_MB} MB of memory and was stopped')
		raise DocumentError('engine', f'the reader process failed: {tail[0][:200]}; {INSTALL}')
	try:
		result = json.loads(done.stdout)
	except ValueError:
		raise DocumentError('engine', f'the reader process returned no JSON; {INSTALL}') from None
	return translate(result, fmt)


def translate(result: dict, fmt: Format) -> Extract:
	"""kordoc's JSON as an Extract, or a DocumentError when it reports a failure. Pure: no Node, no files.

	- Heading, paragraph and list blocks become Blocks. A list keeps its own label ('1.', '가)'), and the items kordoc nests
	  under it in `children` ('가.' under '1.') follow it in order. `footnoteText` is
	  appended as '[footnote: ...]' and memos follow the block at their `blockIndex` as '[memo: author: ...]'.
	- A table becomes a Table. kordoc's grid has a cell per position with '' under spans: a spanning cell's text is copied
	  into the cells it covers (at most MAX_COPIED_CHARS) and the spans are kept in `merges`.
	- '![image](image_001.png)' anywhere, table cells included, becomes '[visual n]' and a Visual. Pictures under
	  MIN_PICTURE_PX on both sides, and pictures past MAX_IMAGES or MAX_IMAGE_BYTES, are counted in a note.
	- '[text](url)' becomes a Link. kordoc's autolinker can swallow what follows a bare URL, so a URL is repaired first.
	- A page is kept only when the file stores it: always for PDF, for HWP and HWPX when `metadata.pageMode` is 'layout'.
	- Warnings become notes. For PDF, image blocks are dropped: the page is the visual unit, decided in _pdf.
	"""
	if not result.get('success'):
		raise _failure(result, fmt)
	found = str(result.get('fileType', ''))
	if found not in FILE_TYPES.get(fmt, {fmt}):
		raise DocumentError(
			'malformed', f'the bytes look like {fmt.upper()} but the reader found {found.upper()}: the file is damaged'
		)
	return _Translator(result, fmt).run()


def _failure(result: dict, fmt: Format) -> DocumentError:
	code = str(result.get('code', ''))
	kind = ERRORS.get(code, 'malformed')
	error = str(result.get('error', ''))[:200]
	if kind == 'encrypted':
		return DocumentError(
			'encrypted', f'this {fmt.upper()} is password- or DRM-protected and cannot be opened; use another source for it'
		)
	if kind == 'limit':
		return DocumentError('limit', f'the file exceeds a safety limit ({code.lower().replace("_", " ")}); it is not read')
	if kind == 'unsupported':
		return DocumentError('unsupported', f'the {fmt.upper()} reader does not support this file ({error})')
	if kind == 'engine':
		return DocumentError('engine', f'{error}; {INSTALL}')
	return DocumentError('malformed', f'the file is damaged or not valid {fmt.upper()} ({code or "no code"}: {error})')


def repair_url(url: str) -> str:
	"""kordoc autolinks a bare URL up to the next space, so '(http://x.kr)에' arrives as 'http://x.kr%29에'. Cut at an encoded
	closing parenthesis with no opening one before it. Non-ASCII characters are kept: a URL may hold a Korean path."""
	at = url.find('%29')
	return url[:at] if at >= 0 and url.find('%28', 0, at) < 0 else url


class _Translator:
	def __init__(self, result: dict, fmt: Format) -> None:
		self.result = result
		self.fmt = fmt
		meta = result.get('metadata') or {}
		self.paged = fmt == 'pdf' or (fmt in ('hwp', 'hwpx') and meta.get('pageMode') == 'layout')
		self.page = 0
		self.blocks: list[Block] = []
		self.tables: list[Table] = []
		self.links: list[Link] = []
		self.visuals: list[Visual] = []
		self.notes: list[str] = []
		self.by_name: dict[str, int] = {}  # image file name -> visual number
		self.pictures = {str(i.get('filename')): i for i in result.get('images') or []}
		self.tiny = self.dropped = 0
		self.image_bytes = 0

	def run(self) -> Extract:
		memos: dict[int, list[dict]] = {}
		for memo in self.result.get('memos') or []:
			memos.setdefault(int(memo.get('blockIndex', -1)), []).append(memo)
		for i, b in enumerate(self.result.get('blocks') or []):
			page = self._page(b)
			self._block(b, page)
			for memo in memos.get(i, []):
				who = f'{memo["author"]}: ' if memo.get('author') else ''
				self._text(f'[memo: {who}{memo.get("text", "")}]', page)
		self._notes()
		meta = self.result.get('metadata') or {}
		count = (self.result.get('pageCount') or meta.get('pageCount')) if self.paged else None
		return Extract(
			self.fmt, tuple(self.blocks), tuple(self.tables), tuple(self.links), tuple(self.visuals), tuple(self.notes), count
		)

	def _page(self, b: dict) -> int | None:
		if not self.paged:
			return None
		self.page = b.get('pageNumber') or self.page
		return self.page or None

	def _block(self, b: dict, page: int | None) -> None:
		kind, text = b.get('type'), b.get('text') or ''
		if kind == 'table' and b.get('table'):
			self._table(b['table'], page)
		elif kind == 'image':
			if self.fmt != 'pdf':
				self._text(f'![image]({text})', page)
		elif kind == 'heading':
			text = self._markup(text, page, len(self.blocks))
			if text.strip():
				self.blocks.append(Block('heading', text, Loc(page=page), level=int(b.get('level') or 2)))
		elif text.strip():
			if b.get('footnoteText'):
				text += f' [footnote: {b["footnoteText"]}]'
			self._text(text, page)
		for child in b.get('children') or []:
			self._block(child, self._page(child))

	def _text(self, text: str, page: int | None) -> None:
		text = self._markup(text, page, len(self.blocks))
		if text.strip():
			self.blocks.append(Block('text', text, Loc(page=page)))

	def _table(self, tb: dict, page: int | None) -> None:
		grid = tb.get('cells') or []
		if not grid:
			return
		index = len(self.blocks)
		width = max(len(row) for row in grid)
		cells = [[self._markup(c.get('text') or '', page, index) for c in row] + [''] * (width - len(row)) for row in grid]
		merges, copied = [], 0
		for r, row in enumerate(grid):
			for c, cell in enumerate(row):
				rs, cs = int(cell.get('rowSpan') or 1), int(cell.get('colSpan') or 1)
				if rs <= 1 and cs <= 1:
					continue
				rs, cs = min(rs, len(grid) - r), min(cs, width - c)
				merges.append((r, c, rs, cs))
				for rr in range(r, r + rs):
					for cc in range(c, c + cs):
						if (rr, cc) != (r, c) and not cells[rr][cc] and copied < MAX_COPIED_CHARS:
							cells[rr][cc] = cells[r][c]
							copied += len(cells[r][c])
		n = len(self.tables)
		self.tables.append(Table(n, tuple(tuple(row) for row in cells), tuple(merges), Loc(page=page)))
		self.blocks.append(Block('table', '', Loc(page=page), table=n))

	def _markup(self, text: str, page: int | None, block: int) -> str:
		"""Pictures become [visual n]; link targets are repaired and listed."""
		text = IMAGE.sub(lambda m: self._picture(m.group(1), page, block), text)
		return LINK.sub(lambda m: self._link(m, page, block), text)

	def _picture(self, filename: str, page: int | None, block: int) -> str:
		if filename in self.by_name:
			return f'[visual {self.by_name[filename]}]'
		info = self.pictures.get(filename)
		if info is None:
			return ''
		size = len(info.get('data') or '') * 3 // 4
		if len(self.visuals) >= MAX_IMAGES or self.image_bytes + size > MAX_IMAGE_BYTES:
			self.dropped += 1
			return ''
		data = base64.b64decode(info.get('data') or '')
		mime = str(info.get('mimeType') or 'image/png')
		if mime not in READABLE_IMAGES:
			self.dropped += 1
			return ''
		width, height = _pixels(data)
		if 0 < width < MIN_PICTURE_PX and 0 < height < MIN_PICTURE_PX:
			self.tiny += 1
			return ''
		self.image_bytes += len(data)
		n = len(self.visuals)
		self.by_name[filename] = n
		self.visuals.append(Visual(n, 'embedded_image', Loc(page=page), '', '', mime, lambda d=data: d, block=block))
		return f'[visual {n}]'

	def _link(self, m: re.Match, page: int | None, block: int) -> str:
		text, url = m.group(1), m.group(2)
		if not SCHEME.match(url):
			return m.group(0)
		fixed, tail = repair_url(url), ''
		if text == url:
			text, tail = fixed, unquote(url[len(fixed) :])
		self.links.append(Link(text.strip() or fixed, fixed, Loc(page=page), block))
		return f'[{text}]({fixed}){tail}'

	def _notes(self) -> None:
		counts: Counter[tuple[type[str], str]] = Counter()
		for w in self.result.get('warnings') or []:
			code = str(w.get('code', ''))
			if code in IGNORED_WARNINGS or (code == 'SKIPPED_IMAGE' and self.fmt == 'pdf'):
				continue  # a PDF's pictures go to vision as whole pages, so kordoc's per-picture notes only repeat
			if code == 'PAGE_BOUNDARY_APPROXIMATE' and not self.paged:
				continue
			text = WARNINGS.get(code) or f'kordoc {code}: {str(w.get("message", ""))[:160]}'
			kind = Aside if code == 'PAGE_BOUNDARY_APPROXIMATE' else str
			counts[kind, text + (f' (p.{w["page"]})' if w.get('page') and self.paged else '')] += 1
		self.notes += [kind(f'{text} (x{n})' if n > 1 else text) for (kind, text), n in counts.items()]
		if self.fmt in ('hwp', 'hwpx') and not self.paged:
			self.notes.append(Aside('This file does not store page numbers, so locations name the heading instead of a page.'))
		if self.tiny:
			self.notes.append(
				Aside(f'{self.tiny} small pictures (under {MIN_PICTURE_PX} px: bullets, rules, icons) are not listed as visuals.')
			)
		if self.dropped:
			self.notes.append(
				f'{self.dropped} pictures were not kept: over {MAX_IMAGES} pictures or {MAX_IMAGE_BYTES // 2**20} MB, or a format vision cannot read.'
			)


def _pixels(data: bytes) -> tuple[int, int]:
	"""Width and height from the image header; (0, 0) when Pillow cannot tell."""
	try:
		from PIL import Image

		with Image.open(io.BytesIO(data)) as im:
			return im.size
	except Exception:
		return (0, 0)
