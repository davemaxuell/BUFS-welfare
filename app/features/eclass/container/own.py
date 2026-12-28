"""The student's own name, number and e-mail in the forms that people write. They are replaced before anything leaves the container."""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from itertools import pairwise

OWN = '[본인]'
# The letters of the alphabets with capitals, such as Latin and Cyrillic, and of the scripts without, such as Korean and Chinese.
CASED = 'A-Za-z\u00c0-\u024f\u0370-\u052f\u1e00-\u1fff'
OTHER = '\u0590-\u1dff\u3005\u3040-\ud7ff\uf900-\ufdff'
WORD = re.compile(f'[{CASED}]+')
# What can stand between two parts of a name, and inside a part that is stored joined, such as Min-ji for MINJI.
BETWEEN = r"[\s,_+.'`´‘’ʻʼ‐‑–-]*"
GAP = re.compile(BETWEEN)
# A name begins and ends with a word. A capital after a small letter begins a new one, as in FinalMinaTest.pdf.
SMALL, CAPITAL = (''.join(filter(kind, map(chr, range(0x2000)))) for kind in (str.islower, str.isupper))
TURN = re.compile(f'(?<=[{SMALL}])(?=[{CAPITAL}])')
END = re.compile(f'(?![{CASED}])|{TURN.pattern}')
# One small letter with spaces around it is a word and no syllable: "park in a city" is not PARK INA.
LOOSE = re.compile(f'(?<!\\S)[{SMALL}](?!\\S)')
# So many letters are hardly ever ordinary words. Fewer can be, such as "do an" for DO VAN AN or "like" for LI KE.
ENOUGH = 6


class _Base(dict):
	"""Letters without their accents and in small, so that Nguyễn and NGUYEN are the same. Each one stays one letter."""

	def __missing__(self, code: int) -> str:
		letter = unicodedata.normalize('NFD', chr(code))[0].casefold()[0]
		self[code] = {'đ': 'd', 'ı': 'i', 'ł': 'l', 'ø': 'o'}.get(letter, letter)
		return self[code]


BASE = _Base()


def _alone(word: str, rest: str) -> str:
	"""The pattern where it is not a part of something longer."""
	return f'(?<![{rest}]){word}(?![{rest}])'


def _exact(known: str) -> str:
	"""The pattern of what is found only as it is stored. A number can have spaces or lines in it, and stand inside a file name."""
	if known.isdecimal():
		return _alone('[ -]?'.join(known), '0-9')
	return _alone(f'(?i:{re.escape(known)})', CASED + '0-9')


def _unbroken(name: str) -> str:
	"""The pattern of a name in Korean or another script without capitals.

	A long one counts anywhere, also with spaces in it. A short one is often part of a word, such as 이수 in 미이수.
	"""
	word = BETWEEN.join(r'\s*'.join(part) for part in name.split())
	return word if len(''.join(name.split())) > 2 else _alone(word, OTHER)


def _begins(text: str) -> Iterator[int]:
	"""Where a name can begin."""
	for word in WORD.finditer(text):
		yield word.start()
		if not word[0][1:].islower():
			yield from (turn.start() for turn in TURN.finditer(text, *word.span()))


class Own:
	"""What e-Class knows the student by."""

	def __init__(self, names: Sequence[str], exact: Iterable[str]):
		"""The first name is the full one. The others are shown in its place."""
		fixed = {known: _exact(known) for known in exact if len(known) > 1}
		# Each name as its parts in an alphabet with capitals. A Korean one has none.
		self.names = [tuple(sorted(WORD.findall(name.translate(BASE)))) for name in names]
		every = Counter()
		for name, parts in zip(names, self.names):
			fixed |= {found: _unbroken(found) for found in re.findall(rf'[{OTHER}]\s*[{OTHER}][{OTHER}\s]*', name)}
			every |= Counter(parts)
		self.parts = tuple(every.elements())
		self.spelled = {part: re.compile(BETWEEN.join(part)) for part in every}
		self.first = tuple({part[0] for part in every})
		# The longest comes first, so nothing of it is left over.
		self.fixed = re.compile('|'.join(fixed[known] for known in sorted(fixed, key=len, reverse=True)) or '(?!)')

	def hide(self, text: str) -> str:
		text = self.fixed.sub(OWN, text)
		if not self.parts:
			return text
		plain, kept, done = text.translate(BASE), [], 0
		for begin in _begins(text):
			if begin < done or not plain.startswith(self.first, begin):
				continue
			if end := max(self._ends(text, plain, begin, self.parts), default=0):
				kept += [text[done:begin], OWN]
				done = end
		return ''.join([*kept, text[done:]])

	def _ends(self, text: str, plain: str, at: int, left: tuple[str, ...], used: tuple = ()) -> Iterator[int]:
		"""Where a stretch of different parts of the name can end so that it counts. Each part is used once, so the search is short."""
		for place, part in enumerate(left):
			end = 0 if part in left[:place] else self._part(text, plain, at, part)
			if not end:
				continue
			now = (*used, (at, end, part))
			if END.match(text, end) and self._counts(text, now):
				yield end
			yield from self._ends(text, plain, GAP.match(text, end).end(), left[:place] + left[place + 1 :], now)

	def _part(self, text: str, plain: str, at: int, part: str) -> int:
		"""Where this part ends when it begins here, and 0 when it does not."""
		if plain.startswith(part, at):
			return at + len(part)
		# It can be written in syllables, such as Min-ji.
		found = plain.startswith(part[0], at) and self.spelled[part].match(plain, at)
		return found.end() if found and not LOOSE.search(text, at, found.end()) else 0

	def _counts(self, text: str, used: tuple[tuple[int, int, str], ...]) -> bool:
		"""Whether these parts together mean the student. One part alone, or two short ones in small letters, can be ordinary words."""
		words, letters = sum(len(part) > 1 for *_, part in used), sum(len(part) for *_, part in used)
		capital = all(text[at].isupper() for at, *_ in used)
		if words > 2 or (words > 1 and (capital or letters >= ENOUGH)):
			return True
		parts = tuple(sorted(part for *_, part in used))
		if parts not in self.names or (len(used) == 1 and used[0][1] - used[0][0] > letters):
			# A name of one word is not looked for in syllables, or "has an" would be HASAN.
			return False
		# The full name counts in small letters too, when it is not joined into one word.
		apart = all(end < following for (_, end, _), (following, *_) in pairwise(used))
		return capital or (apart and letters > 3 and parts == self.names[0])
