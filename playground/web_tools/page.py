"""Page: one parsed document with its outline, main text, links, tables, search forms, pager, frames and popups."""

import http.client
import ipaddress
import json
import re
import urllib.error
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Any, Literal, SupportsIndex, TypeVar, overload
from urllib.parse import urljoin, urlsplit

import lxml.etree
import lxml.html
from lxml.html import HtmlElement
from w3lib.encoding import html_body_declared_encoding, html_to_unicode, resolve_encoding
from w3lib.url import safe_url_string

from reader_events import in_worker, worker_event

from .errors import PageError
from .forms import SearchForm, find_forms
from .links import Link, Pager, absolute, clean, find_links, find_pager
from .panels import Panel, find_panels, panel_html, without_closed_panels
from .tables import Table, find_tables
from .text import Image, MainText, Section, left_out, main_text, split_sections, table_sections

PageSource = Literal['browser', 'http', 'html']
T = TypeVar('T', covariant=True)
SNAPSHOT_JS = Path(__file__).with_name('snapshot.js').read_text(encoding='utf-8')
PREVIEW_CHARS = 3000
OUTLINE_SECTIONS = 40
PRINT_ITEMS = 50
XML_DECLARATION = re.compile(r'^\s*<\?xml[^>]*\?>')
SURROGATE = re.compile('[\ud800-\udfff]')  # page script can cut an emoji in half; lxml refuses the leftover
UNICODE_BOMS = (b'\xef\xbb\xbf', b'\xff\xfe', b'\xfe\xff')
REFRESH_URL = re.compile(r'url\s*=\s*[\'"]?([^\'"\s>]+)', re.I)
SCRIPT_REDIRECT = re.compile(
	r'location(?:\.href)?\s*=\s*[\'"]([^\'"]+)[\'"]|location\.(?:replace|assign)\(\s*[\'"]([^\'"]+)[\'"]'
)
PRINT_TITLE = 200
MARKDOWN_LINK = re.compile(r'\]\((\S+?)\)')
IMAGE_MARKER = re.compile(r'\[image \d+[^\]]*\]')
PICTURE_POST_CHARS = 300  # under this many characters beside its images, a post's words are in the pictures
BINARY_SIGNATURES = (
	(b'%PDF', 'PDF'),
	(b'PK\x03\x04', 'ZIP-based document (docx, xlsx, pptx, hwpx or zip)'),
	(b'\xd0\xcf\x11\xe0', 'OLE document (hwp, doc, xls or ppt)'),
	(b'HWP Document File', 'HWP'),
	(b'\x89PNG', 'PNG image'),
	(b'\xff\xd8\xff', 'JPEG image'),
	(b'GIF8', 'GIF image'),
)


class Listing(tuple[T, ...]):
	"""A tuple that prints one numbered item per line, at most PRINT_ITEMS of them."""

	@overload
	def __getitem__(self, key: SupportsIndex, /) -> T: ...

	@overload
	def __getitem__(self, key: slice, /) -> 'Listing[T]': ...

	def __getitem__(self, key):
		if isinstance(key, slice):
			return Listing(super().__getitem__(key))
		return super().__getitem__(key)

	def __str__(self) -> str:
		lines = [f'[{i}] {item!r}' for i, item in enumerate(tuple.__getitem__(self, slice(PRINT_ITEMS)))]
		if len(self) > PRINT_ITEMS:
			lines.append(f'... {len(self) - PRINT_ITEMS} more: filter or slice before printing')
		return '\n'.join(lines) or '(none)'

	__repr__ = __str__


@dataclass(frozen=True)
class Frame:
	url: str
	title: str
	visible: bool
	html: str | None = field(default=None, repr=False)

	def __repr__(self) -> str:
		state = ('readable' if self.html is not None else 'not loaded here') + ('' if self.visible else ', hidden')
		return f'{self.title or "frame"} -> {self.url or "(no src)"} [{state}]'


@dataclass(frozen=True)
class Overlay:
	"""Something drawn over the page, such as a notice popup or a dialog."""

	text: str
	controls: tuple[str, ...]
	selector: str

	def __repr__(self) -> str:
		return f'"{self.text[:160]}" controls: {", ".join(self.controls) or "none"}; selector {self.selector}'


class Page:
	"""A read page. print(page) shows its outline and the start of its main text; the attributes hold the rest."""

	def __init__(
		self,
		html: str,
		url: str,
		*,
		title: str = '',
		source: PageSource = 'html',
		charset: str = 'utf-8',
		status: int | None = None,
		frames: tuple[Frame, ...] | None = None,
		overlays: tuple[Overlay, ...] = (),
	) -> None:
		self.html = html
		self.url = url
		self.source: PageSource = source
		self.status = status
		self.charset = resolve_encoding(charset) or 'utf-8'
		try:
			html = SURROGATE.sub('\ufffd', XML_DECLARATION.sub('', html, count=1))
			self.doc: HtmlElement = lxml.html.document_fromstring(html)
		except (lxml.etree.ParserError, ValueError) as e:
			raise PageError('empty', url, f'the page has no HTML document ({e})') from None
		base = self.doc.find('.//base[@href]')
		self.base = urljoin(url, base.get('href', '').strip()) if base is not None else url
		self.title = clean(title) or clean(self.doc.findtext('.//title'))
		self.frames = Listing(frames if frames is not None else _frames_in(self.doc, self.base, self.charset))
		self.overlays = Listing(overlays)

	@cached_property
	def _content(self) -> HtmlElement:
		return without_closed_panels(self.doc) if any(p.active is False for p in self.panels) else self.doc

	@cached_property
	def _main(self) -> MainText:
		return main_text(self._content, self.url, self.charset, base=self.base)

	@cached_property
	def sections(self) -> Listing[Section]:
		"""The main text by heading, then each data table it left out (list pages lose theirs), in row-whole parts."""
		sections = split_sections(self._main.markdown)
		for i in left_out(self._main.markdown, self.tables):
			sections += table_sections(self.tables[i], i)
		return Listing(sections)

	@cached_property
	def text(self) -> str:
		"""The whole main text as markdown, tables it left out included."""
		return '\n\n'.join(section.text for section in self.sections)

	@property
	def images(self) -> Listing[Image]:
		"""Images in the main text, numbered as its [image i] markers."""
		return Listing(self._main.images)

	@cached_property
	def links(self) -> Listing[Link]:
		return Listing(find_links(self.doc, self.base, set(MARKDOWN_LINK.findall(self.text)), self.charset))

	@cached_property
	def tables(self) -> Listing[Table]:
		return Listing(find_tables(self._content, self.base, self.charset))

	@cached_property
	def forms(self) -> Listing[SearchForm]:
		return Listing(find_forms(self.doc, self.base, self.url, self.charset))

	@cached_property
	def pager(self) -> Pager | None:
		return find_pager(self.doc, self.base, self.url, self.charset)

	@cached_property
	def meta(self) -> dict[str, str]:
		return _meta(self.doc, self.base)

	@cached_property
	def panels(self) -> Listing[Panel]:
		return Listing(find_panels(self.doc))

	def panel(self, i: int, *, check_id: int | None = None, js: Callable[..., Any] | None = None) -> 'Page':
		"""Read one panel as a new source. Passing js permits opening a verified, unloaded browser panel."""
		panel = self.panels[i]

		def read() -> Page:
			html = panel_html(panel, self.url, self.base, js if self.source == 'browser' else None)
			return Page(
				html,
				self.url,
				title=f'{panel.label} | {self.title}',
				charset=self.charset,
				status=self.status,
				source=self.source,
			)

		return _read_page(read, self.url, check_id, panel_index=i)

	def read(self, *indices: int) -> str:
		"""The full text of the given sections, or the whole main text with no arguments."""
		if not indices:
			return self.text
		return '\n\n'.join(self.sections[i].text for i in indices)

	def find(self, words: str) -> Listing[str]:
		"""Lines of the main text containing words (any case), with the section they are in."""
		key = clean(words).casefold()
		hits = []
		for i, section in enumerate(self.sections):
			for line in section.text.splitlines():
				if key and (at := line.casefold().find(key)) >= 0:
					start = max(0, at - 80)
					hits.append(f'section {i}: {"…" if start else ""}{line[start : at + len(key) + 120]}')
		return Listing(hits)

	def frame(self, i: int) -> 'Page':
		"""The document inside frame i, when it was read along with this page."""
		f = self.frames[i]
		if f.html is None:
			other_site = urlsplit(f.url).netloc not in ('', urlsplit(self.url).netloc)
			how = (
				'wt.current_page(js, target_id=iframe_target(...))'
				if self.source == 'browser' and other_site
				else 'wt.fetch_page(http_get, url) (no JavaScript runs there)'
			)
			raise PageError('frame', f.url, f'this frame was not read with the page: read it with {how}')
		return Page(f.html, f.url, source=self.source, charset=self.charset)

	@cached_property
	def forwards_to(self) -> str:
		"""The address a landing page sends the browser on to, or ''."""
		return _redirect_target(self.doc, self.base, self.charset)

	@property
	def login_form(self) -> bool:
		"""A password field in a form. One outside a form belongs to a script, such as a PDF viewer."""
		return bool(self.doc.xpath('//form//input[translate(@type, "PASWORD", "pasword")="password"]'))

	@property
	def notes(self) -> list[str]:
		notes = []
		if self.status and self.status >= 400:
			notes.append(f'the server answered HTTP {self.status}')
		if self.doc.find('.//frameset') is not None:
			notes.append('this is a frameset page: its content is in p.frames')
		if self.login_form:
			notes.append('a login form is on this page: content behind it is out of scope')
		if self._main.fallback:
			notes.append('no article found: the main text comes from a less precise fallback')
		elif self.images and len(IMAGE_MARKER.sub('', self._main.markdown).strip()) < PICTURE_POST_CHARS:
			notes.append('the main content is mostly images: their words are not in the text; see p.images')
		elif not self.text:
			body = self.doc.find('body')
			empty = body is None or not clean(body.text_content())
			if target := self.forwards_to:
				notes.append(f'this page only sends the browser on to {target}: read that page instead')
			elif empty and self.source == 'browser':
				notes.append('the page body is empty; it may still be loading: wait_for_load() and read again')
			else:
				notes.append('no main text found: see p.links and p.tables')
		if self.overlays:
			notes.append('something is drawn over the page: see p.overlays before clicking')
		return notes

	def __str__(self) -> str:
		title = self.title if len(self.title) <= PRINT_TITLE else self.title[: PRINT_TITLE - 1] + '…'
		lines = [title or '(no title)', self.url]
		facts = [f'{k} {self.meta[k]}' for k in ('published', 'modified', 'type', 'site_name', 'lang') if k in self.meta]
		if facts:
			lines.append(' · '.join(facts))
		if description := self.meta.get('description'):
			lines.append(f'description: {description[:160]}')
		shown, budget = 0, PREVIEW_CHARS
		while shown < len(self.sections) and len(self.sections[shown].text) <= budget:
			budget -= len(self.sections[shown].text) + 2
			shown += 1
		if self.sections:
			everything = shown == len(self.sections)
			lines.append(
				f'Main text: {len(self.text):,} chars in {len(self.sections)} sections'
				+ (' (all shown below)' if everything else '; print(p.read(i)) for more:')
			)
			if not everything:
				lines += [f'  [{i}] {s.title[:80]} ({len(s.text):,})' for i, s in enumerate(self.sections[:OUTLINE_SECTIONS])]
				if len(self.sections) > OUTLINE_SECTIONS:
					lines.append(f'  ... {len(self.sections) - OUTLINE_SECTIONS} more sections')
		counts = []
		if self.links:
			main = sum(link.area == 'main' for link in self.links)
			files = sum(link.file for link in self.links)
			counts.append(f'p.links {len(self.links)} ({main} in main text, {files} files)')
		for name, items, what in (
			('images', self.images, ''),
			('tables', self.tables, ''),
			('forms', self.forms, ' search'),
			('frames', self.frames, ''),
		):
			if items:
				counts.append(f'p.{name} {len(items)}{what}')
		if self.pager:
			counts.append(f'p.pager {self.pager.summary()}')
		if self.overlays:
			counts.append(f'p.overlays {len(self.overlays)}')
		if counts:
			lines.append(' · '.join(counts))
		if self.panels:
			items = ' · '.join(f'[{i}] {item!r}' for i, item in enumerate(self.panels[:12]))
			lines.append(f'p.panels ({len(self.panels)}), inspect with print(p.panel(i, check_id=n)): {items}')
			if len(self.panels) > 12:
				lines.append('More panels: print(p.panels) or use enumerate(p.panels[12:], 12)')
		lines += [f'Note: {note}' for note in self.notes]
		if shown:
			lines += ['---', '\n\n'.join(s.text for s in self.sections[:shown])]
			if shown < len(self.sections):
				lines.append(f'[... {len(self.sections) - shown} more sections: print(p.read({shown}))]')
		return '\n'.join(lines)

	def __repr__(self) -> str:
		return f'<Page {self.title[:60]!r} {self.url}>'


def _read_page(load: Callable[[], Page], url: str, check_id: int | None, *, panel_index: int | None = None) -> Page:
	if not in_worker():
		return load()
	try:
		page = load()
	except PageError as exc:
		worker_event('page', check_id, exc.url or url, '', 'failed', f'HTTP {exc.status}' if exc.status else exc.kind)
		raise
	if page.status and page.status >= 400:
		outcome, detail = 'failed', f'HTTP {page.status}'
	else:
		outcome = 'read' if page.text or page.images or page.links else 'empty'
		detail = (
			f'{page.source} · {len(page.sections)} sections · {len(page.images)} images · '
			f'{sum(link.file for link in page.links)} file links'
		)
	if panel_index is not None:
		detail += f' · panel {panel_index}'
	elif page.panels:
		detail += f' · {len(page.panels)} panels'
	worker_event('page', check_id, page.url, page.title, outcome, detail, panel_count=len(page.panels))
	return page


def current_page(js: Callable[..., Any], target_id: str | None = None, *, check_id: int | None = None) -> Page:
	"""Read the open browser tab (or, with target_id, a cross-origin iframe) as Chrome has rendered it."""
	return _read_page(lambda: _current_page(js, target_id), '', check_id)


def _current_page(js: Callable[..., Any], target_id: str | None) -> Page:
	try:
		snap = js(SNAPSHOT_JS) if target_id is None else js(SNAPSHOT_JS, target_id=target_id)
	except Exception as e:  # browser-harness raises RuntimeError for timeouts, open dialogs and closed tabs
		raise PageError('browser', '', f'{type(e).__name__}: {e}'[:400]) from None
	if not isinstance(snap, dict) or not isinstance(snap.get('html'), str):
		raise PageError('browser', '', f'the tab returned no document ({str(snap)[:120]})')
	url = snap.get('url') or ''
	if url in ('', 'about:blank'):
		raise PageError('empty', url, 'no page is open: goto_url(url) and wait_for_load() first')
	if url.startswith('chrome-error:'):
		text = clean(lxml.html.document_fromstring(snap['html']).text_content())
		raise PageError('network', url, f'Chrome could not load the page: {text[:300]}')
	return Page(
		snap['html'],
		url,
		title=snap.get('title') or '',
		source='browser',
		charset=snap.get('charset') or 'utf-8',
		status=snap.get('status') or None,
		frames=tuple(
			Frame(f.get('url') or '', f.get('title') or '', bool(f.get('visible')), f.get('html'))
			for f in snap.get('frames') or ()
		),
		overlays=tuple(
			Overlay(o.get('text') or '', tuple(o.get('controls') or ()), o.get('selector') or '')
			for o in snap.get('overlays') or ()
		),
	)


def fetch_page(http_get: Callable[..., str | bytes], url: str, *, timeout: float = 20.0, check_id: int | None = None) -> Page:
	"""Read a page over plain HTTP with the agent's http_get: no JavaScript runs, so it suits static pages."""
	return _read_page(lambda: _fetch_page(http_get, url, timeout), url, check_id)


def _fetch_page(http_get: Callable[..., str | bytes], url: str, timeout: float) -> Page:
	url = safe_url_string(url.strip())  # a URL typed with Korean or spaces in it
	check_public(url)
	try:
		body = http_get(url, timeout=timeout)
	except PermissionError as e:  # Browser(allowed_domains=...) refused the URL
		raise PageError('blocked', url, str(e)) from None
	except urllib.error.HTTPError as e:
		raise PageError('http', url, f'the server answered HTTP {e.code} {e.reason}', status=e.code) from None
	except urllib.error.URLError as e:
		raise PageError('network', url, f'could not connect: {e.reason}') from None
	except (TimeoutError, OSError) as e:
		raise PageError('network', url, f'{type(e).__name__}: {e}') from None
	except (ValueError, http.client.InvalidURL) as e:
		raise PageError('blocked', url, f'not a URL that can be opened: {e}') from None
	html, charset = _decode(body, url)
	return Page(html, url, source='http', charset=charset)


def parse_page(html: str | bytes, url: str, *, check_id: int | None = None) -> Page:
	"""Read HTML the agent already has (bytes are decoded like a fetched page). url resolves relative links."""

	def parse() -> Page:
		text, charset = _decode(html, url)
		return Page(text, url, source='html', charset=charset)

	return _read_page(parse, url, check_id)


def _decode(body: str | bytes, url: str) -> tuple[str, str]:
	"""The page's text and character set, found the way browsers do (declared, else guessed from bytes and domain)."""
	if isinstance(body, str):
		return body, resolve_encoding(html_body_declared_encoding(body) or 'utf-8') or 'utf-8'
	for signature, kind in BINARY_SIGNATURES:
		if body.startswith(signature):
			raise PageError('not_html', url, f'this is a {kind} file ({len(body) // 1024:,} KB), not a web page')
	if b'\x00' in body[:1024] and not body.startswith(UNICODE_BOMS):  # UTF-16 text is full of zero bytes
		raise PageError('not_html', url, f'this is a binary file ({len(body) // 1024:,} KB), not a web page')
	charset, text = html_to_unicode(None, body, url=url)
	return text, charset


def check_public(url: str) -> None:
	parts = urlsplit(url)
	if parts.scheme not in ('http', 'https') or parts.username or parts.password:
		raise PageError('blocked', url, 'only public http and https pages can be fetched')
	host = (parts.hostname or '').rstrip('.').lower()
	if not host or host == 'localhost' or host.endswith('.localhost'):
		raise PageError('blocked', url, 'this is not a public address')
	try:
		address = ipaddress.ip_address(host)
	except ValueError:
		return
	if not address.is_global:
		raise PageError('blocked', url, 'this is not a public address')


def _frames_in(doc: HtmlElement, base: str, charset: str) -> tuple[Frame, ...]:
	frames = []
	for el in doc.iter('iframe', 'frame'):
		src = (el.get('src') or '').strip()
		frames.append(Frame(absolute(base, src, charset) if src else '', clean(el.get('title') or el.get('name')), True))
	return tuple(frames)


def _redirect_target(doc: HtmlElement, base: str, charset: str) -> str:
	"""Where a landing page forwards to, by <meta http-equiv=refresh> or a script that sets location."""
	for el in doc.iter('meta'):
		if (el.get('http-equiv') or '').strip().lower() == 'refresh' and (m := REFRESH_URL.search(el.get('content') or '')):
			return absolute(base, m.group(1), charset)
	for script in doc.iter('script'):
		if m := SCRIPT_REDIRECT.search(script.text or ''):
			return absolute(base, m.group(1) or m.group(2), charset)
	return ''


def _meta(doc: HtmlElement, base: str) -> dict[str, str]:
	"""Description, canonical URL, language, type and dates as the page states them (dates are not reinterpreted)."""
	meta: dict[str, str] = {}
	if lang := clean(doc.get('lang')):
		meta['lang'] = lang
	names = {
		'description': 'description',
		'og:type': 'type',
		'og:site_name': 'site_name',
		'article:published_time': 'published',
		'datepublished': 'published',
		'date': 'published',
		'dc.date': 'published',
		'dcterms.created': 'published',
		'article:modified_time': 'modified',
		'datemodified': 'modified',
		'dcterms.modified': 'modified',
		'og:updated_time': 'modified',
	}
	for el in doc.iter('meta'):
		key = names.get((el.get('property') or el.get('name') or el.get('itemprop') or '').strip().lower())
		if key and (value := clean(el.get('content'))):
			meta.setdefault(key, value)
	for el in doc.iter('link'):
		if 'canonical' in (el.get('rel') or '').lower().split() and (href := (el.get('href') or '').strip()):
			meta.setdefault('canonical', urljoin(base, href))
	for script in doc.iter('script'):
		if (script.get('type') or '').strip().lower() == 'application/ld+json':
			try:
				data = json.loads(script.text or '', strict=False)
			except ValueError:
				continue
			for item in _json_objects(data):
				for source, key in (('datePublished', 'published'), ('dateModified', 'modified')):
					if isinstance(value := item.get(source), str) and value.strip():
						meta.setdefault(key, value.strip())
	return meta


def _json_objects(data: Any, depth: int = 0) -> list[dict]:
	if depth > 4:
		return []
	if isinstance(data, list):
		return [obj for item in data for obj in _json_objects(item, depth + 1)]
	if isinstance(data, dict):
		return [data, *_json_objects(data.get('@graph'), depth + 1)]
	return []
