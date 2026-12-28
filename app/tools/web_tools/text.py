"""A page's main text as markdown (trafilatura), split into sections the agent can read one at a time."""

import re
import secrets
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass
from typing import NamedTuple

import trafilatura
from lxml.html import HtmlElement
from trafilatura.settings import use_config

from .links import absolute, clean, hidden
from .tables import Table, flatten_spans, leaf_tables, row_markdown, unwrap_layout

SECTION_CHARS = 2500
HEADING = re.compile(r'(#{1,6})\s+(.+)')
ESCAPED = re.compile(r'\\([\\`*_{}\[\]()#+\-.!~>])')  # trafilatura's markdown escapes, except \| inside tables
BRACKETED = r'\[((?:[^\[\]]|\[[^\[\]]*\])*)\]'  # link text, which may hold one level of brackets: [[학생] 매뉴얼.pdf]
IMAGE_TOKEN = re.compile(r'BUFSIMG[0-9a-f]{16}')
LINK = re.compile(r'!?' + BRACKETED + r'\([^)\s]*\)')
IMAGE_FILE = re.compile(r'\S+\.(?:png|jpe?g|gif|webp|bmp|svg)', re.I)
EMPHASIS = re.compile(r'\*\*|</?u>|\s+')
# Short pages (a login box, a five-row board) fall under trafilatura's 250-character minimum, and its fallback then
# returns one line per element with headings and tables gone. Signal timeouts are off: the agent may call from a thread.
CONFIG = use_config()
CONFIG.set('DEFAULT', 'MIN_EXTRACTED_SIZE', '1')
CONFIG.set('DEFAULT', 'EXTRACTION_TIMEOUT', '0')


@dataclass(frozen=True)
class Section:
	title: str
	text: str

	def __repr__(self) -> str:
		return f'{self.title} ({len(self.text):,} chars)'


@dataclass(frozen=True)
class Image:
	"""An image in the main content, written [image i] in the text."""

	alt: str
	url: str

	def __repr__(self) -> str:
		return f'{self.alt or "(no alt text)"} -> {self.url}'


class MainText(NamedTuple):
	markdown: str
	images: tuple[Image, ...]
	fallback: bool  # the less precise extractor produced it


def _image_url(img: HtmlElement, base: str, charset: str) -> str:
	"""Prefer the lazy source over a placeholder, including on pages with a <base> URL."""
	for attr in ('data-src', 'src', *(key for key in img.keys() if key.startswith('data-src-'))):
		raw = (img.get(attr) or '').strip()
		if not raw or raw.startswith('#') or raw.lower().startswith(('data:', 'javascript:', 'blob:')):
			continue
		url = absolute(base, raw, charset)
		if url.startswith(('http://', 'https://')):
			return url
	return ''


def _place_images(doc: HtmlElement, base: str, charset: str) -> dict[str, Image]:
	"""Let the text extractor choose placement. Keep the actual URL and label outside its Markdown conversion."""
	pictures = {}
	for img in doc.iter('img'):
		# Plain text also keeps an image-only post readable when there is no heading.
		img.tag = 'span'
		if hidden(img) or any(hidden(parent) for parent in img.iterancestors()):
			continue
		if not (url := _image_url(img, base, charset)):
			continue
		# The extractor can discard the first inline line of a block when other paragraphs exist.
		# Keep standalone posters as paragraphs, leaving images inside sentences inline.
		parent = img.getparent()
		if parent is not None and parent.tag in ('div', 'section', 'article', 'main'):
			prev, following = img.getprevious(), img.getnext()
			if (prev is None or prev.tag == 'br') and (following is None or following.tag == 'br'):
				if not clean(prev.tail if prev is not None else parent.text) and not clean(img.tail):
					img.tag = 'p'
		alt = IMAGE_FILE.sub('', clean(img.get('alt') or img.get('title'))).strip()
		token = 'BUFSIMG' + secrets.token_hex(8)
		pictures[token] = Image(alt, url)
		img.text = token
	return pictures


def main_text(doc: HtmlElement, url: str, charset: str = 'utf-8', *, base: str | None = None) -> MainText:
	"""The main content as markdown, without menus and footers; its images become [image i] markers."""
	work = deepcopy(doc)
	pictures = _place_images(work, base or url, charset)
	# trafilatura resolves relative links against the site root, so links are made absolute first, and encoded the
	# way p.links encodes them so the two can be matched.
	work.make_links_absolute(url, resolve_base_href=True, handle_failures='ignore')
	for el in work.iter('a'):
		if (value := el.get('href')) and not value.lower().startswith(('javascript:', 'data:')):
			el.set('href', absolute(url, value, charset))
	unwrap_layout(work)
	for table in list(leaf_tables(work)):
		flatten_spans(table)
	markdown = trafilatura.extract(
		work,
		url=url or None,
		output_format='markdown',
		include_formatting=True,  # keeps headings, and short labelled lines like 작성일 that plain text drops
		include_tables=True,
		include_links=True,
		include_images=True,  # Keep the surrounding <picture> and <figure> elements.
		include_comments=False,
		deduplicate=False,
		favor_recall=True,
		config=CONFIG,
	)
	fallback = not markdown
	if fallback:
		_, markdown, _ = trafilatura.baseline(deepcopy(work))
	images: list[Image] = []

	def mark(found: re.Match) -> str:
		picture = pictures.get(found[0])
		if picture is None:
			return found[0]
		images.append(picture)
		return f'[image {len(images) - 1}' + (f': {picture.alt[:80]}]' if picture.alt else ']')

	text = IMAGE_TOKEN.sub(mark, _tidy(markdown or ''))
	return MainText(text, tuple(images), fallback and bool(text))


def _tidy(markdown: str) -> str:
	markdown = '\n'.join(line.rstrip(' \t') for line in ESCAPED.sub(r'\1', markdown).split('\n'))
	return re.sub(r'\n{3,}', '\n\n', markdown).strip()


def split_sections(markdown: str) -> list[Section]:
	"""One section per heading; a section longer than SECTION_CHARS is cut at paragraph breaks into numbered parts."""
	blocks: list[tuple[str, list[str]]] = []
	title, lines, has_body = '', [], False  # a heading with nothing under it yet joins the next one's block
	for line in markdown.splitlines():
		heading = HEADING.fullmatch(line)
		if heading and has_body:
			blocks.append((title, lines))
			title, lines, has_body = '', [], False
		if heading and not title:
			title = heading.group(2).strip()
		lines.append(line)
		has_body = has_body or (not heading and bool(line.strip()))
	blocks.append((title, lines))
	sections = []
	for title, lines in blocks:
		text = '\n'.join(lines).strip()
		if not text:
			continue
		parts = _cut(text, SECTION_CHARS)
		name = title or _first_line(text)
		for i, part in enumerate(parts, 1):
			sections.append(Section(f'{name} ({i}/{len(parts)})' if len(parts) > 1 else name, part))
	return sections


def left_out(markdown: str, tables: Sequence[Table]) -> list[int]:
	"""The data tables outside menus and footers whose words the main text lacks: the longest cell of most of their
	first three rows."""
	flat = _bare(markdown)
	missing = []
	for i, table in enumerate(tables):
		samples = [s for s in (_bare(max(row, key=len)) for row in table.rows[:3]) if s]
		if table.area == 'page' and samples and 3 * sum(s in flat for s in samples) < 2 * len(samples):
			missing.append(i)
	return missing


def table_sections(table: Table, number: int) -> list[Section]:
	"""A table the main text left out, as sections of whole rows, each repeating the header. A row too long for a
	section is cut short; table.rows keeps it whole."""
	name = f'Table {number}' + (f': {table.caption[:80]}' if table.caption else '')
	head = [name] + [line[: SECTION_CHARS // 4] for line in _header_lines(table)]
	room = SECTION_CHARS - sum(len(line) + 1 for line in head)
	parts: list[list[str]] = [[]]
	for i, row in enumerate(map(row_markdown, table.rows)):
		if len(row) > room:
			row = row[: room - 40] + f'… (whole row: p.tables[{number}].rows[{i}])'
		if parts[-1] and sum(len(r) + 1 for r in parts[-1]) + len(row) > room:
			parts.append([])
		parts[-1].append(row)
	return [
		Section(f'{name} ({i}/{len(parts)})' if len(parts) > 1 else name, '\n'.join(head + rows))
		for i, rows in enumerate(parts, 1)
	]


def _header_lines(table: Table) -> list[str]:
	return [row_markdown(table.header), '|' + '---|' * len(table.header)] if table.header else []


def _bare(text: str) -> str:
	"""Text without link targets, emphasis or spaces, so a cell matches however the extractor wrapped it."""
	return EMPHASIS.sub('', LINK.sub(r'\1', text))


def _first_line(text: str) -> str:
	lines = (LINK.sub(r'\1', ln).strip().lstrip('#>*-| \t').rstrip('*| \t') for ln in text.splitlines())
	line = next((ln for ln in lines if ln), '')
	return line if len(line) <= 60 else line[:59] + '…'


def _cut(text: str, limit: int) -> list[str]:
	"""Pack paragraphs into parts of at most limit characters; a longer paragraph is cut between lines, then words."""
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
