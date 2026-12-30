"""The words of something written on e-Class, the Canvas files in it, and a count of what only shows on the page."""

import re
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlsplit

CANVAS_HOST = 'canvas.bufs.ac.kr'
# A file of a class, a person or a group, as a page links to it or shows it.
FILE = re.compile(r'/(?:(?:courses|groups|users)/[0-9]+/)?files/([0-9]{1,18})(?:/(?:download|preview))?/?')
# The verifier opens a file to whoever has it, so it never leaves in a text.
KEY = re.compile(r'(?<=[?&])verifier=[^&#\s)]+')
VERIFIER = re.compile(r'[0-9A-Za-z_-]{1,64}')
PICTURES = ('.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.heic', '.svg')


@dataclass(frozen=True)
class Linked:
	"""A Canvas file as a text or a list shows it. A text says nothing about its size or whether it is locked."""

	id: int
	name: str
	verifier: str = ''
	picture: bool = False
	size: int | None = None
	locked: bool | None = None


@dataclass(frozen=True)
class Page:
	text: str
	files: tuple[Linked, ...]
	embedded: int


def unkeyed(text: str) -> str:
	return KEY.sub('verifier=', text)


def verifier(address: str) -> str:
	found = parse_qs(urlsplit(address).query).get('verifier', [''])[0]
	return found if VERIFIER.fullmatch(found) else ''


def _file(address: str | None) -> tuple[int, str] | None:
	"""The number and verifier of a Canvas file, when the address is one."""
	try:
		parts = urlsplit((address or '').strip())
		if parts.scheme not in ('', 'http', 'https') or parts.netloc not in ('', CANVAS_HOST):
			return None
		found = FILE.fullmatch(parts.path)
		return (int(found[1]), verifier(address.strip())) if found and int(found[1]) else None
	except ValueError:
		return None


class _Plain(HTMLParser):
	"""Reads line by line. A link keeps its address, unless it leads to a Canvas file, which is known by its number."""

	BREAKS = frozenset('p div br li tr h1 h2 h3 h4 h5 h6 table ul ol hr blockquote'.split())
	SILENT = frozenset(('script', 'style', 'template'))
	WORDLESS = frozenset(('img', 'iframe', 'embed', 'object', 'video'))

	def __init__(self):
		super().__init__(convert_charrefs=True)
		self.words, self.embedded, self.quiet = [], 0, 0
		# What the link says that is being read, and where its words begin.
		self.open_link: tuple[dict, int] | None = None
		self.files: dict[int, dict] = {}

	def handle_starttag(self, tag, attrs):
		values = dict(attrs)
		if tag in self.SILENT:
			self.quiet += 1
		elif tag == 'img' and (file := _file(values.get('src'))):
			self.hold(file, values.get('alt') or '', picture=True)
		elif tag in self.WORDLESS:
			self.embedded += 1
		elif tag == 'a':
			# A link holds no other link. As in a browser, a second one ends the first.
			self.end_link()
			self.open_link = values, len(self.words)
		elif tag in ('td', 'th'):
			self.words.append(' ')
		if tag in self.BREAKS:
			self.words.append('\n')

	def handle_endtag(self, tag):
		if tag in self.SILENT:
			self.quiet = max(0, self.quiet - 1)
		elif tag == 'a':
			self.end_link()
		if tag in self.BREAKS:
			self.words.append('\n')

	def handle_data(self, data):
		if not self.quiet:
			self.words.append(re.sub(r'\s+', ' ', data))

	def end_link(self):
		if not self.open_link:
			return
		(values, start), self.open_link = self.open_link, None
		href = values.get('href') or ''
		words = ''.join(self.words[start:])
		if file := _file(href):
			name = words.strip() or values.get('title') or ''
			self.hold(file, name, picture=name.lower().endswith(PICTURES))
		elif href.startswith(('https://', 'http://')) and href not in words:
			self.words.append(f' ({href})')

	def hold(self, file: tuple[int, str], name: str, picture: bool):
		number, key = file
		held = self.files.setdefault(number, {'name': '', 'verifier': '', 'picture': False})
		held['name'] = held['name'] or ' '.join(name.split())
		held['verifier'] = held['verifier'] or key
		held['picture'] = held['picture'] or picture


def plain(html: str | None) -> Page:
	"""A file without a name of its own is named by its place among the files of the text, such as 1."""
	parser = _Plain()
	parser.feed(html or '')
	parser.close()
	parser.end_link()
	lines = (' '.join(line.split()) for line in ''.join(parser.words).split('\n'))
	files = tuple(
		Linked(number, held['name'] or str(place), held['verifier'], held['picture'])
		for place, (number, held) in enumerate(parser.files.items(), 1)
	)
	return Page(unkeyed('\n'.join(filter(None, lines))), files, parser.embedded)
