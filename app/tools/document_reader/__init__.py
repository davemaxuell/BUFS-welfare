"""Reads attachments (PDF, HWP, HWPX, DOCX, XLSX, PPTX, and ZIPs of them) into cited, structured text for the browser agent.

The agent imports this in its Python cells. Pictures and image-only pages are handed to vision_reader, never read here.
"""

import hashlib
import os
from collections.abc import Callable
from dataclasses import replace
from urllib.parse import unquote, urlsplit

from reader_events import in_worker, worker_event

from . import _kordoc, _pdf, _pptx, _sniff, _xlsx
from ._model import Archive, Aside, Document, DocumentError, Extract, Format, Link, Listing, Loc, Member, Section, Table, Visual
from ._pptx import HIDDEN as HIDDEN_SLIDE
from ._pptx import NOTHING_ELSE
from ._pptx import UNTITLED as UNTITLED_SLIDE

MAX_BYTES = 50 * 1024 * 1024
IMAGE_MIMES = (
	(b'\x89PNG', 'image/png'),
	(b'\xff\xd8\xff', 'image/jpeg'),
	(b'RIFF', 'image/webp'),
	(b'GIF8', 'image/gif'),
	(b'BM', 'image/bmp'),
)
MAX_PAGES = 300  # PDF pages read per call; the rest are named in a note and read with pages=(first, last)

AGENT_GUIDE = """\
Reading attachments: `import document_reader as dr`. It reads PDF, HWP, HWPX, DOCX, XLSX, PPTX and ZIPs of them.
- `d = dr.fetch_document(http_get, link.url, link.text, referer=p.url, check_id=n)` reads a file linked on page p. \
For bytes already downloaded use `dr.read_document(data, link.url, link.text, check_id=n)`. A ZIP lists files with \
`print(d)` and opens one with `d.open(i)`.
- `print(d)` shows the outline with a place per section (page or sheet; a PPTX page is a slide), counts, notes and up to 3,000 characters. \
Then `print(d.read(i, j))` for sections and `print(d.find('word'))` to locate lines (spaces are ignored). Read a page \
by reading the sections the outline lists for it. An XLSX sheet is a section; `print(d.tables[i])` shows a table \
with row numbers and column letters, so a value has an address such as C18, and `d.tables[i].read(41, 80)` shows more \
rows. Never print `d.text`.
- Cite with `d.sections[i].location` or `d.tables[i].location`, and the attachment URL as the source. An HWP \
without stored page numbers and a DOCX are cited by heading.
- `[visual n]` marks content only an image can show: a scanned or screenshot page, or a picture. `print(d.visuals)` \
lists them with the reason. To read one: `path = d.visuals[n].save()`, then call read_image with that path, \
`d.visuals[n].source_url` and `d.visuals[n].label`.
- Notes state what was not read: hidden sheets, pages past the limit, skipped pictures, macros (never run).
- Failures raise `dr.DocumentError`: `.kind` is unsupported, encrypted, malformed, limit or engine, and `.detail` \
says what to do next.
"""


def _from_notice(url: str, referer: str) -> bytes | None:
	"""One anonymous visit to the notice and its same-origin file. No Chrome session or redirects."""
	import httpx
	from browser_use.domains import DomainRules

	rules = DomainRules.from_json(os.environ.get('BU_DOMAINS'))
	if rules.blocked(referer) or rules.blocked(url):
		return None
	try:
		with httpx.Client(follow_redirects=False, timeout=8, headers={'User-Agent': 'Mozilla/5.0'}) as client:
			with client.stream('GET', referer) as page:
				if not page.is_success or not client.cookies:
					return None
			with client.stream('GET', url, headers={'Referer': referer}) as response:
				if not response.is_success:
					return None
				raw = bytearray()
				for chunk in response.iter_bytes(chunk_size=64 * 1024):
					if len(raw) + len(chunk) > MAX_BYTES:
						raise DocumentError('limit', 'the attachment exceeds the download limit')
					raw.extend(chunk)
				return bytes(raw)
	except httpx.HTTPError:
		return None


def fetch_document(
	http_get: Callable[..., bytes | str],
	url: str,
	name: str | None = None,
	*,
	check_id: int | None = None,
	referer: str | None = None,
	pages: tuple[int, int] | None = None,
) -> Document | Archive:
	"""Fetch through the worker. Only send a public notice referrer to the same origin."""
	from w3lib.url import safe_url_string

	from web_tools.page import PageError, check_public

	try:
		url = safe_url_string(url.strip())
		check_public(url)
		headers = {}
		if referer and urlsplit(referer)[:2] == urlsplit(url)[:2]:
			check_public(referer)
			headers['Referer'] = safe_url_string(referer.split('#', 1)[0])
		data = http_get(url, headers=headers)
	except (OSError, ValueError, PageError) as exc:
		reason = exc.kind if isinstance(exc, PageError) else type(exc).__name__
		worker_event('document', check_id, url, name or '', 'failed', reason)
		raise
	# A stateless GET can receive a 200 HTML error when the site expects a visit to the notice first.
	if in_worker() and 'Referer' in headers and _sniff.is_html(data):
		worker_event('document', check_id, url, name or '', 'failed', 'HTML instead of file')
		try:
			retry = _from_notice(url, headers['Referer'])
		except DocumentError as exc:
			worker_event('document', check_id, url, name or '', 'failed', exc.kind)
			raise
		if retry is None:
			raise DocumentError('unsupported', _sniff.HTML_PAGE)
		data = retry
	return read_document(data, url, name, pages=pages, check_id=check_id)


def read_document(
	data: bytes | str,
	url: str,
	name: str | None = None,
	*,
	pages: tuple[int, int] | None = None,
	check_id: int | None = None,
) -> Document | Archive:
	"""Read one attachment. `data` may be the str http_get returns for a UTF-8 body: str.encode() restores the bytes.

	`name` is the file name shown on the notice page (download URLs rarely carry one); it defaults to the URL's last path
	segment. `pages` (PDF only, 1-based, inclusive) reads that range, which is how a PDF over MAX_PAGES is read further.

	The format comes from the bytes, never from the name or URL. Raises DocumentError. A ZIP returns an Archive.
	"""
	try:
		doc = _parse(data, url, name, pages, check_id)
	except (DocumentError, ValueError) as exc:
		reason = exc.kind if isinstance(exc, DocumentError) else 'invalid_input'
		worker_event('document', check_id, url, name or '', 'failed', reason)
		raise
	if isinstance(doc, Archive):
		detail = f'ZIP · {len(doc.members)} members'
		outcome = 'read' if doc.members else 'empty'
		limitation = 'archive_listing' if doc.members else None
	else:
		detail = f'{doc.format} · {len(doc.sections)} sections · {len(doc.tables)} tables · {len(doc.visuals)} visuals'
		if pages and doc.format == 'pdf':
			detail += f' · requested pages {pages[0]}–{pages[1]}'
		outcome = 'partial' if doc.visuals else 'read' if doc.sections or doc.tables else 'empty'
		limitation = 'visual_only' if doc.visual_only else None
	worker_event('document', check_id, url, doc.name, outcome, detail, limitation=limitation)
	return doc


def _parse(
	data: bytes | str, url: str, name: str | None, pages: tuple[int, int] | None, check_id: int | None
) -> Document | Archive:
	raw = data.encode('utf-8') if isinstance(data, str) else bytes(data)
	if len(raw) > MAX_BYTES:
		raise DocumentError('limit', f'the file is {len(raw) // 2**20} MB; the limit is {MAX_BYTES // 2**20} MB')
	name = (name or '').strip() or unquote(urlsplit(url).path.rsplit('/', 1)[-1]) or 'document'
	kind = _sniff.detect(raw)
	if kind == 'zip':
		return _archive(raw, name, url, check_id)
	extract = _extract(raw, kind, pages)
	return Document.build(extract, name, url, hashlib.sha256(raw).hexdigest())


def _extract(raw: bytes, kind: Format, pages: tuple[int, int] | None) -> Extract:
	if kind == 'pdf':
		return _pdf_extract(raw, pages)
	if kind == 'image':
		mime = next(m for magic, m in IMAGE_MIMES if raw.startswith(magic))
		note = ("the image is over vision_reader's 20 MB limit",) if len(raw) > 20_000_000 else ()
		return Extract('image', (), visuals=(Visual(0, 'image_file', Loc(), '', '', mime, lambda: raw),), notes=note)
	if kind == 'xlsx':
		extract = _xlsx.read(raw)
	elif kind == 'pptx':
		extract = _pptx.read(raw)
	else:
		extract = _kordoc.read(raw, kind)
	if kind in ('docx', 'pptx') and (macros := _sniff.macro_note(raw, kind)):
		extract = replace(extract, notes=(*extract.notes, macros))
	if pages:
		extract = replace(extract, notes=(*extract.notes, 'pages= applies to PDF only and was ignored.'))
	return extract


def _pdf_extract(raw: bytes, pages: tuple[int, int] | None) -> Extract:
	with _pdf.PDFIUM:
		pdf = _pdf.open_pdf(raw)
		try:
			total = len(pdf)
			first, last = pages or (1, total)
			if not 1 <= first <= last:
				raise ValueError(f'pages=(first, last) must satisfy 1 <= first <= last, got {pages}')
			if first > total:
				raise ValueError(f'the PDF has {total} pages; pages={pages} is past the end')
			last = min(last, total, first + MAX_PAGES - 1)
			facts = _pdf.facts(pdf, first, last)
		except BaseException:
			pdf.close()
			raise
	try:
		# The long part runs in a process of its own, so other PDFs can be read meanwhile.
		if any(f.chars for f in facts.values()):
			extract = _kordoc.read(raw, 'pdf', (first, last) if (first, last) != (1, total) else None, images=False)
		else:
			extract = Extract('pdf', ())
		with _pdf.PDFIUM:
			extract = _pdf.add_pages(extract, raw, pdf, first, last, facts)
	finally:
		with _pdf.PDFIUM:
			pdf.close()
	if (first, last) != (1, total):
		more = f' Read others with pages=(a, b), at most {MAX_PAGES} at a time.'
		extract = replace(extract, notes=(f'Pages {first} to {last} of {total} were read.{more}', *extract.notes))
	return extract


def _archive(raw: bytes, name: str, url: str, check_id: int | None) -> Archive:
	members, notes = _sniff.list_members(raw)

	def open_member(i: int) -> Document:
		member = members[i]
		member_name = f'{name}/{member.name}'
		try:
			if member.format is None:
				raise DocumentError('unsupported', f'{member.name}: {member.note}')
			data = _sniff.member_bytes(raw, i, MAX_BYTES)
		except DocumentError as exc:
			worker_event('document', check_id, url, member_name, 'failed', exc.kind)
			raise
		doc = read_document(data, url, member_name, check_id=check_id)
		if isinstance(doc, Archive):
			raise DocumentError('unsupported', f'{member.name}: a ZIP inside a ZIP is not opened (one level only)')
		return doc

	return Archive(name, url, Listing(members), notes, open_member)


__all__ = [
	'AGENT_GUIDE',
	'Archive',
	'Aside',
	'Document',
	'DocumentError',
	'HIDDEN_SLIDE',
	'Link',
	'Member',
	'NOTHING_ELSE',
	'Section',
	'Table',
	'UNTITLED_SLIDE',
	'Visual',
	'fetch_document',
	'read_document',
]
