"""Links, file attachments and numbered list pages, found from page structure alone."""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urljoin, urlsplit, urlunsplit

from lxml.html import HtmlElement
from w3lib.url import safe_url_string

from .errors import PageError

Area = Literal['main', 'nav', 'footer', 'page']

FILE_EXTENSIONS = frozenset('pdf hwp hwpx doc docx xls xlsx ppt pptx zip csv txt rtf odt ods odp jpg jpeg png gif'.split())
FILE_IN_TEXT = re.compile(r'\.(?:' + '|'.join(sorted(FILE_EXTENSIONS)) + r')\b', re.I)
SCRIPT_COMMENT = re.compile(r'/\*.*?\*/|(?<![:"\'\\])//[^\n]*', re.S)
# A quoted address of a document. Pictures are left out: scripts name them for decoration.
SCRIPT_FILE = re.compile(
	r"""(["'])([^"'<>\n]*/[^"'<>\n]*\.(?:"""
	+ '|'.join(sorted(FILE_EXTENSIONS - {'jpg', 'jpeg', 'png', 'gif'}))
	+ r""")(?:\?[^"'<>\n]*)?)\1""",
	re.I,
)
DOWNLOAD_ACTION = re.compile(r'(?:^|[._-])(?:download|filedown(?:load)?|down(?:load)?file)$', re.I)
NO_TARGET = re.compile(r'#(?![/!]).*|javascript:\s*(?:void\s*\(\s*0?\s*\)\s*;?|;)?\s*|', re.I)
RETURN_VALUE = re.compile(r';?\s*return\s+(?:false|true)\s*;?\s*$', re.I)
JS_CALL = re.compile(r'javascript:\s*([\w.$]+)\s*\(')
JS_NUMBER = re.compile(r"(?<=[(,\s'\"])\d{1,6}(?=['\"]?\s*[,)])")
# Region names in id and class attributes, for sites that lay out with <div> instead of <nav> and <footer>.
NAV_NAMES = frozenset(
	'header hd gnb lnb snb nav navi navigation menu breadcrumb location quick sitemap skip util aside side sidebar'.split()
)
FOOTER_NAMES = frozenset('footer ft foot copyright'.split())
CURRENT_NAMES = frozenset('on active current selected cur now'.split())
PAGE = '{n}'
PRINT_TEXT = 100


def clean(text: str | None) -> str:
	return ' '.join((text or '').split())


def hidden(el: HtmlElement) -> bool:
	return el.get('hidden') is not None or 'display:none' in (el.get('style') or '').replace(' ', '').lower()


def absolute(base: str, raw: str, charset: str = 'utf-8') -> str:
	"""raw resolved against base and percent-encoded as a browser sends it: path in UTF-8, query in the page's charset."""
	try:
		return safe_url_string(urljoin(base, raw), encoding=charset)
	except ValueError:
		return ''


def href_of(el: HtmlElement, base: str, charset: str = 'utf-8') -> str:
	"""Where a link goes: an absolute URL, a javascript: call (also taken from onclick), or '' for nowhere."""
	raw = re.sub(r'[\t\n\r]', '', (el.get('href') or '').strip())
	if NO_TARGET.fullmatch(raw):
		call = RETURN_VALUE.sub('', clean(el.get('onclick'))).strip().rstrip(';').strip()
		call = re.sub(r'^javascript:\s*', '', call, flags=re.I)
		return f'javascript:{call}' if call else ''
	if raw[:11].lower() == 'javascript:':
		return 'javascript:' + raw[11:].strip()
	return absolute(base, raw, charset)


def label_of(el: HtmlElement) -> str:
	if text := clean(el.text_content()):
		return text
	for attr in ('aria-label', 'title'):
		if value := clean(el.get(attr)):
			return value
	return ' '.join(filter(None, (clean(img.get('alt')) for img in el.iter('img'))))


@dataclass(frozen=True)
class Link:
	text: str
	url: str
	area: Area
	file: bool

	def __repr__(self) -> str:
		tags = ', '.join(t for t in (self.area if self.area != 'page' else '', 'file' if self.file else '') if t)
		text = self.text if len(self.text) <= PRINT_TEXT else self.text[: PRINT_TEXT - 1] + '…'
		return f'{text or "(no text)"} -> {self.url}' + (f' [{tags}]' if tags else '')


def find_links(doc: HtmlElement, base: str, main_urls: set[str], charset: str = 'utf-8') -> list[Link]:
	"""Every link target once, in page order. area is 'main' when the link is in the main text.
	Then the documents that only a script names, such as the PDF a page shows in a viewer. They have no text."""
	found: dict[str, Link] = {}
	for el in doc.iter('a', 'area'):
		if not (url := href_of(el, base, charset)):
			continue
		text = label_of(el)
		area = 'main' if url in main_urls else area_of(el)
		file = _is_file(url, el, text)
		if (seen := found.get(url)) is None:
			found[url] = Link(text, url, area, file)
		else:
			found[url] = Link(seen.text or text, url, 'main' if 'main' in (seen.area, area) else seen.area, seen.file or file)
	for el in doc.iter('script'):
		for _, raw in SCRIPT_FILE.findall(SCRIPT_COMMENT.sub('', el.text or '')):
			if url := absolute(base, raw.replace('\\/', '/'), charset):
				found.setdefault(url, Link('', url, area_of(el), True))
	return list(found.values())


def _names(el: HtmlElement) -> set[str]:
	return set(re.split(r'[^a-z0-9]+', f'{el.get("id") or ""} {el.get("class") or ""}'.lower()))


def area_of(el: HtmlElement) -> Area:
	"""nav, footer, or page for an element in neither."""
	for parent in el.iterancestors():
		role = parent.get('role')
		if parent.tag == 'footer' or role == 'contentinfo' or _names(parent) & FOOTER_NAMES:
			return 'footer'
		if (
			parent.tag in ('nav', 'header', 'aside')
			or role in ('navigation', 'banner', 'menubar', 'menu', 'complementary')
			or _names(parent) & NAV_NAMES
		):
			return 'nav'
	return 'page'


def _is_file(url: str, el: HtmlElement, text: str) -> bool:
	"""Hint from link metadata or an explicit download action. The reader verifies the actual bytes."""
	if el.get('download') is not None or FILE_IN_TEXT.search(text):
		return True
	if url.startswith('javascript:'):
		call = JS_CALL.match(url)
		return bool(call and DOWNLOAD_ACTION.search(call.group(1)))
	name = urlsplit(url).path.rsplit('/', 1)[-1].lower()
	stem, _, extension = name.rpartition('.')
	if not stem:
		stem, extension = name, ''
	return extension in FILE_EXTENSIONS or (extension not in ('html', 'htm') and bool(DOWNLOAD_ACTION.search(stem)))


@dataclass(frozen=True)
class Pager:
	"""Numbered list pages. template is a page URL (or javascript: call) with {n} where the number goes."""

	template: str
	pages: Mapping[int, str]
	current: int | None
	last: int | None
	rel_next: str | None = None

	def url(self, n: int) -> str:
		if not self.template:
			raise PageError('needs_browser', self.rel_next or '', 'this page only names its next page: use .next')
		return self.template.replace(PAGE, str(n))

	@property
	def next(self) -> str | None:
		if self.rel_next:
			return self.rel_next
		if self.current is None or (self.last is not None and self.current >= self.last):
			return None
		return self.pages.get(self.current + 1) or self.url(self.current + 1)

	def summary(self) -> str:
		where = f'page {self.current or "?"}'
		if self.last and self.last > (self.current or 0):
			where += f', links up to page {self.last}'
		return where + ('' if self.next else ', no next page')

	def __repr__(self) -> str:
		numbers = sorted(self.pages)
		shown = f'links to pages {", ".join(map(str, numbers[:12]))}' if numbers else 'no numbered links'
		build = f'; .url(n) fills {self.template}' if self.template else ''
		return f'{self.summary()}; {shown}; next: {self.next or "none"}{build}'


def find_pager(doc: HtmlElement, base: str, page_url: str, charset: str = 'utf-8') -> Pager | None:
	"""The page-number links: the URL pattern that most links fill with their own text as the number."""
	pages: dict[str, dict[int, str]] = {}
	anchors: dict[str, list[HtmlElement]] = {}
	for el in doc.iter('a'):
		if not (url := href_of(el, base, charset)):
			continue
		text = label_of(el)
		for template, n in _numbered(url):
			pages.setdefault(template, {}).setdefault(n, url)
			if re.fullmatch(rf'\D*{n}\D*', text):  # '2', '[2]', or '2페이지' with screen-reader text
				anchors.setdefault(template, []).append(el)
	rel_next = _rel_next(doc, base, charset)
	best = max((t for t in anchors if len(anchors[t]) >= 2), key=lambda t: (len(anchors[t]), len(pages[t])), default=None)
	if best is None:
		return Pager('', {}, None, None, rel_next) if rel_next else None
	return Pager(
		template=best,
		pages=dict(sorted(pages[best].items())),
		current=_current(anchors[best], best, page_url, max(pages[best])),
		last=max(pages[best]),
		rel_next=rel_next,
	)


def _numbered(url: str) -> Iterator[tuple[str, int]]:
	"""Each way of reading a number out of a URL: (the URL with {n} in its place, the number)."""
	if url.startswith('javascript:'):
		for m in JS_NUMBER.finditer(url):
			yield url[: m.start()] + PAGE + url[m.end() :], int(m.group())
		return
	parts = urlsplit(url)
	pairs = parts.query.split('&') if parts.query else []
	for i, pair in enumerate(pairs):
		key, eq, value = pair.partition('=')
		if eq and _is_number(value):
			yield urlunsplit(parts._replace(query='&'.join([*pairs[:i], f'{key}={PAGE}', *pairs[i + 1 :]]))), int(value)
	segments = parts.path.split('/')
	for i, segment in enumerate(segments):
		if _is_number(segment):
			yield urlunsplit(parts._replace(path='/'.join([*segments[:i], PAGE, *segments[i + 1 :]]))), int(segment)


def _is_number(value: str) -> bool:
	return value.isascii() and value.isdigit() and len(value) <= 6


def _rel_next(doc: HtmlElement, base: str, charset: str) -> str | None:
	for el in doc.iter('link', 'a'):
		if 'next' in (el.get('rel') or '').lower().split() and (url := href_of(el, base, charset)):
			return url
	return None


def _current(anchors: list[HtmlElement], template: str, page_url: str, last: int) -> int | None:
	"""The page being shown: marked in the pager, written there without a link, or named by the page's own URL."""
	pager = _pager_box(anchors)
	if pager is not None:
		unlinked = None
		for el in pager.iter():
			if not isinstance(el.tag, str) or not _is_number(text := clean(el.text)) or not 0 < int(text) <= last + 1:
				continue
			parent = el.getparent()
			if el.get('aria-current') or (_names(el) | (_names(parent) if parent is not None else set())) & CURRENT_NAMES:
				return int(text)
			if unlinked is None and not any(a.tag == 'a' and href_of(a, '') for a in (el, *el.iterancestors())):
				unlinked = int(text)
		if unlinked is not None:
			return unlinked
	return next((n for t, n in _numbered(page_url) if t == template), None)


def _pager_box(anchors: list[HtmlElement]) -> HtmlElement | None:
	"""The element holding the first run of page links: their parent, or the list around their <li> wrappers. Boards
	that print a second pager for phones, or a table of numbered rows nearby, stay outside it."""
	for depth in range(1, 4):
		groups: dict[HtmlElement, int] = {}
		for a in anchors:
			box = next((p for i, p in enumerate(a.iterancestors(), 1) if i == depth), None)
			if box is not None:
				groups[box] = groups.get(box, 0) + 1
		if (box := next((b for b, n in groups.items() if n >= 2), None)) is not None:
			return box
	return None
