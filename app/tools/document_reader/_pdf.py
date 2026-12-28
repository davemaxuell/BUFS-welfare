"""PDF facts kordoc does not give: which pages need vision, link annotations, and page images. Uses pypdfium2 (Apache/BSD).

The page is PDF's visual unit. A screenshot manual page or a scan goes to vision whole, so the picture is read with the
captions and arrows around it; cutting out embedded image objects would lose that and multiply calls.
"""

import ctypes
import io
import threading
from dataclasses import dataclass, replace

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c

from ._model import REASON_WORDS, Aside, Block, DocumentError, Extract, Link, Loc, Reason, Visual, ranges

PDFIUM = threading.Lock()  # pdfium is not thread-safe: hold this around every call but render, which takes it itself
TEXT_FLOOR = 30  # characters; below this a page has no usable text layer
PICTURE_COVER = 0.15  # share of the page area covered by image objects
GARBLED_SHARE = 0.3  # share of characters that are U+FFFD, private-use or control: a broken font mapping
RENDER_LONG_SIDE = 2_400  # px; about 200 dpi on A4, inside vision_reader's limits
MAX_RENDER_BYTES = 15 * 1024 * 1024  # vision_reader refuses over 20 MB
SMALL_PICTURE_PAGES = 20  # pages named in the note about small pictures


@dataclass(frozen=True)
class PageFacts:
	chars: int  # non-space characters in the text layer
	garbled: float  # share of them that are U+FFFD, private-use or control characters
	image_cover: float  # share of the page covered by image objects: the clipped sum of their boxes, at most 1.0
	pictures: int  # image objects
	drawn: bool  # any image or path object: a page without any is blank


def open_pdf(raw: bytes) -> pdfium.PdfDocument:
	"""PDFium's password error is `encrypted`, any other load error `malformed`. A PDF that only restricts editing opens.
	No form environment is initialised, so PDF JavaScript never runs."""
	try:
		pdf = pdfium.PdfDocument(raw)
	except pdfium.PdfiumError as e:
		if getattr(e, 'err_code', None) == pdfium_c.FPDF_ERR_PASSWORD:
			raise DocumentError('encrypted', 'this PDF needs a password to open; use another source for it') from None
		raise DocumentError(
			'malformed', f'the PDF cannot be opened ({e}); it may be damaged or cut short: download it again'
		) from None
	if len(pdf) == 0:
		pdf.close()
		raise DocumentError('malformed', 'the PDF has no pages')
	return pdf


def facts(pdf: pdfium.PdfDocument, first: int, last: int) -> dict[int, PageFacts]:
	"""Per page (1-based, first..last): text characters, garbled share and picture cover. About 0.4 s for 110 pages."""
	out: dict[int, PageFacts] = {}
	for number in range(first, last + 1):
		page = pdf[number - 1]
		try:
			width, height = page.get_size()
			text = page.get_textpage()
			try:
				letters = ''.join(text.get_text_range().split())
			finally:
				text.close()
			bad = sum(1 for ch in letters if ch == '\ufffd' or 0xE000 <= ord(ch) <= 0xF8FF or ord(ch) < 32)
			area, pictures, drawn = 0.0, 0, False
			for obj in page.get_objects(filter=[pdfium_c.FPDF_PAGEOBJ_IMAGE, pdfium_c.FPDF_PAGEOBJ_PATH]):
				drawn = True
				if obj.type == pdfium_c.FPDF_PAGEOBJ_IMAGE:
					left, bottom, right, top = obj.get_bounds()
					area += max(min(right, width) - max(left, 0), 0) * max(min(top, height) - max(bottom, 0), 0)
					pictures += 1
			cover = min(area / (width * height), 1.0) if width * height else 0.0
			out[number] = PageFacts(len(letters), bad / len(letters) if letters else 0.0, cover, pictures, drawn)
		finally:
			page.close()
	return out


def classify(f: PageFacts) -> Reason | None:
	"""Pure. A page's reason to go to vision, or None. The order matters: a page with no text layer is a visual whether it
	was scanned, screenshotted or drawn.

	- under TEXT_FLOOR characters and nothing drawn: a blank page, no reason
	- under TEXT_FLOOR characters: `no_text` (scans, screenshot pages, vector-only drawings)
	- GARBLED_SHARE or more of the characters are U+FFFD, private-use or control: `unreadable_text`
	- image objects cover PICTURE_COVER or more of the page: `pictures` (the text is extracted, and the pictures may hold more)

	In the real manual doc15, screenshot pages carry 22 to 140 characters of caption and cover 0.18 to 0.63 of the page, while
	its real text pages cover at most 0.05: 0.15 sits in that gap. kordoc does not flag these pages, which is why this module
	measures cover itself.
	"""
	if f.chars < TEXT_FLOOR:
		return 'no_text' if f.drawn else None
	if f.garbled >= GARBLED_SHARE:
		return 'unreadable_text'
	if f.image_cover >= PICTURE_COVER:
		return 'pictures'
	return None


def render(raw: bytes, number: int) -> bytes:
	"""PNG of one page (1-based), long side RENDER_LONG_SIDE px. Reopens the PDF so a Visual holds no open handle."""
	with PDFIUM:
		return _render(raw, number)


def _render(raw: bytes, number: int) -> bytes:
	pdf = pdfium.PdfDocument(raw)
	try:
		page = pdf[number - 1]
		width, height = page.get_size()
		scale = RENDER_LONG_SIDE / max(width, height, 1)
		for shrink in (1.0, 0.6, 0.35):
			image = page.render(scale=scale * shrink).to_pil().convert('RGB')
			out = io.BytesIO()
			image.save(out, 'PNG')
			if out.tell() <= MAX_RENDER_BYTES:
				break
		page.close()
		return out.getvalue()
	finally:
		pdf.close()


def link_annotations(pdf: pdfium.PdfDocument, first: int, last: int) -> list[Link]:
	"""URI link annotations with the text under them. pdfium has no helper for them, so this uses its C functions."""
	links = []
	for number in range(first, last + 1):
		page = pdf[number - 1]
		try:
			text = page.get_textpage()
			try:
				for i in range(pdfium_c.FPDFPage_GetAnnotCount(page.raw)):
					annot = pdfium_c.FPDFPage_GetAnnot(page.raw, i)
					try:
						if pdfium_c.FPDFAnnot_GetSubtype(annot) != pdfium_c.FPDF_ANNOT_LINK:
							continue
						action = pdfium_c.FPDFLink_GetAction(pdfium_c.FPDFAnnot_GetLink(annot))
						if not action or pdfium_c.FPDFAction_GetType(action) != pdfium_c.PDFACTION_URI:
							continue
						size = pdfium_c.FPDFAction_GetURIPath(pdf.raw, action, None, 0)
						buffer = ctypes.create_string_buffer(size)
						pdfium_c.FPDFAction_GetURIPath(pdf.raw, action, buffer, size)
						url = buffer.value.decode('latin-1').strip()
						rect = pdfium_c.FS_RECTF()
						label = ''
						if pdfium_c.FPDFAnnot_GetRect(annot, rect):
							label = ' '.join(text.get_text_bounded(rect.left, rect.bottom, rect.right, rect.top).split())
						if url:
							links.append(Link(label or url, url, Loc(page=number)))
					finally:
						pdfium_c.FPDFPage_CloseAnnot(annot)
			finally:
				text.close()
		finally:
			page.close()
	return links


def add_pages(
	extract: Extract, raw: bytes, pdf: pdfium.PdfDocument, first: int, last: int, page_facts: dict[int, PageFacts]
) -> Extract:
	"""The extract plus a Visual for every page that needs vision, a '[visual n: p.N, reason]' line at the top of that
	page's text, URI links the text lacks, and notes on what was not handed over."""
	visuals: list[Visual] = []
	marks: dict[int, Block] = {}
	for number, f in page_facts.items():
		reason = classify(f)
		if reason is None:
			continue
		n = len(visuals)
		visuals.append(Visual(n, reason, Loc(page=number), '', '', 'image/png', lambda p=number: render(raw, p)))
		marks[number] = Block('text', f'[visual {n}: p.{number}, {REASON_WORDS[reason]}]', Loc(page=number))
	blocks: list[Block] = []
	pending = sorted(marks)
	for block in extract.blocks:
		while pending and pending[0] <= (block.loc.page or 0):
			blocks.append(marks[pending.pop(0)])
		blocks.append(block)
	blocks += [marks[p] for p in pending]
	notes = list(extract.notes)
	blank = [p for p, f in page_facts.items() if classify(f) is None and not f.drawn and f.chars < TEXT_FLOOR]
	if blank:
		notes.append(Aside(f'{len(blank)} blank pages (p.{ranges(blank)}) have no text and no drawing.'))
	small = [(p, f.pictures) for p, f in page_facts.items() if f.pictures and p not in marks]
	if small:
		shown = ', '.join(f'p.{p} ({n})' for p, n in small[:SMALL_PICTURE_PAGES])
		more = f', and {len(small) - SMALL_PICTURE_PAGES} more pages' if len(small) > SMALL_PICTURE_PAGES else ''
		notes.append(Aside(f'Small pictures on pages with text are not handed to vision: {shown}{more}.'))
	known = {link.url for link in extract.links}
	found = [link for link in link_annotations(pdf, first, last) if link.url not in known]
	return replace(
		extract,
		blocks=tuple(blocks),
		visuals=tuple(visuals),
		links=extract.links + tuple(found),
		notes=tuple(notes),
		page_count=len(pdf),
	)


__all__ = ['PDFIUM', 'PageFacts', 'add_pages', 'classify', 'facts', 'link_annotations', 'open_pdf', 'render']
