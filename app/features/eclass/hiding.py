"""What Gemini never reads: links, contact details and long numbers. The student still sees them in the original."""

import re
from collections.abc import Iterable, Iterator
from datetime import date

from app.features.eclass.container.own import BASE, CASED, OWN

GAP = r'[\s.·)‐‑–—−-]{0,3}'
DASH = r'[‐‑–—−-]?'
# A hidden number never runs on into the date that follows it.
DATE = r'20\d\d\s?[-./년]\s?\d{1,2}\s?[-./월]\s?\d{1,2}(?!\d)'
VALUES = re.compile(
	rf'(?P<date>(?<!\d){DATE})'
	r'|(?P<링크>(?:https?://|www\.)\S+|(?<![\w@.-])(?:[a-z0-9-]+\.)+[a-z]{2,}/\S*)'
	r'|(?P<이메일>(?<![a-z0-9._%+-])[a-z0-9._%+-]+ ?@ ?[a-z0-9-]+(?:\.[a-z0-9-]+)+)'
	r'|(?P<day>(?<!\d)20\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(?!\d))'
	rf'|(?P<전화번호>\+\d(?:{GAP}(?!{DATE})\d){{8,12}}(?!\d)'
	rf'|(?<![\d.])\(?0\d{{1,2}}{GAP}\d{{3,4}}{GAP}\d{{4}}(?!\d)|(?<![\d-])[2-9]\d\d-\d{{4}}(?![\d-]))'
	rf'|(?P<번호>(?<!\d)\d{{6}}-\d[\d*]{{6}}|(?<![\d.,])(?:\d(?:{DASH}(?!{DATE})\d){{8,}}|\d{{7,}})(?![\d원])'
	r'|(?<!\d)\d{3,4}(?: \d{3,4}){2,}(?!\d))',
	re.IGNORECASE,
)

SPACE = re.compile(r'\s')


def _shown(found: re.Match[str], today: date) -> str:
	kind, text = found.lastgroup, found[0]
	if kind != 'day':
		return text if kind == 'date' else f'[{kind}]'
	# A student number starts with a year too. Eight digits are a date only when they are about now.
	try:
		day = date(int(text[:4]), int(text[4:6]), int(text[6:]))
	except ValueError:
		return '[번호]'
	return day.isoformat() if -31 <= (day - today).days <= 200 else '[번호]'


def hide(text: str, today: date) -> str:
	return VALUES.sub(lambda found: _shown(found, today), text)


def parted(line: str, size: int) -> Iterator[str]:
	"""A line in pieces of about this size, and never of more than twice as much.

	It breaks at a space, and never inside a hidden value, because half of one is not recognised.
	"""
	at = 0
	while len(line) - at > size:
		window = line[at : at + 2 * size]
		values = [found.span() for found in VALUES.finditer(window) if found.lastgroup != 'date']
		free = (n for n in range(size, size // 2, -1) if window[n].isspace() and not any(a < n < b for a, b in values))
		place = next(free, size)
		place = next((end for start, end in values if start < place < end), place)
		yield window[:place].strip()
		at += place
		if place == 2 * size:
			# A link that long goes on to the next space. Gemini never reads links, so its rest is left out.
			rest = SPACE.search(line, at)
			at = rest.start() if rest else len(line)
	yield line[at:].strip()


LETTERS = 'ABCDEFGHIJKLMNOPQRSTUVWXYZ'


def letter(number: int) -> str:
	"""A, B, ... Z, AA, AB. Letters, because a digit would look like a fact to the check of numbers."""
	found = ''
	while True:
		number, last = divmod(number, len(LETTERS))
		found = LETTERS[last] + found
		if not number:
			return found
		number -= 1


def _key(name: str) -> str:
	"""A name without its spaces and number, such as 한바다 for 한 바다(20990000)."""
	return ''.join(name.split('(')[0].split()).casefold()


def _bare(text: str) -> str:
	"""Only the letters, so that a name can be looked for in a text before its spaces and accents matter."""
	return ''.join(text.split()).translate(BASE)


def _spelled(name: str) -> str:
	"""The pattern of one name, with or without its spaces and number. Korean puts endings behind a name without a space.

	A Korean name of two syllables is often a part of a word, such as 이상 in 이상이면. It counts only where it stands alone.
	"""
	word, whole = r'\s*'.join(map(re.escape, name.split())), ''.join(name.split())
	if not re.fullmatch('[가-힣]{3,}', whole):
		letters = '가-힣' if re.fullmatch('[가-힣]+', whole) else CASED
		word = f'(?<![{letters}]){word}(?![{letters}])'
	return word + r'(?:\(\d+\))?'


class Names:
	"""Everybody but the professors of the student's classes, by letter. The finished reply gets the names back.

	Gemini never reads who they are. e-Class does not say it either: a professor of an earlier class looks like a classmate.
	"""

	def __init__(self, staff: Iterable[str] = ()):
		self.keep: set[str] = set()
		self.open(staff)
		self.letters: dict[str, str] = {}
		# Each letter with the name as e-Class writes it.
		self.written: dict[str, str] = {}
		# Each letter with the bare name. The longest comes first, so a full name is never left as a letter with a rest.
		self.sought: list[tuple[str, str]] = []

	def open(self, staff: Iterable[str]):
		"""Professors are named in the open, as on every class page."""
		self.keep |= set(map(_key, staff))

	def add(self, names: Iterable[str]):
		for name in names:
			key = _key(name)
			# One character would be found inside ordinary words.
			if len(key) > 1 and key != OWN and key not in self.keep and key not in self.letters:
				mark = self.letters[key] = f'[이름 {letter(len(self.letters))}]'
				self.written[mark] = ' '.join(name.split('(')[0].split())
		bare = [(mark, _bare(name)) for mark, name in self.written.items()]
		self.sought = sorted(bare, key=lambda pair: len(pair[1]), reverse=True)

	def hide(self, text: str) -> str:
		# A message to a whole class brings hundreds of names, and nearly all of them are in no line.
		bare = _bare(text)
		here = [mark for mark, name in self.sought if name in bare]
		if not here:
			return text
		pattern = re.compile('|'.join(f'({_spelled(self.written[mark])})' for mark in here), re.IGNORECASE)
		# Which name it was, and not what was found: the same name can be written with other letters, such as Yıldız and YILDIZ.
		return pattern.sub(lambda found: here[found.lastindex - 1], text)

	def show(self, text: str) -> str:
		"""The reply with every letter turned back into the name."""
		return re.sub(r'\[이름 [A-Z]+\]', lambda found: self.written.get(found[0], found[0]), text)
