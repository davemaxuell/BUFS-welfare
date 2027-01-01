"""The days, hours and numbers that a text writes, to make sure that nothing is told which does not stand there.

People write days in many ways, and "1. 10월 20일" can be read in two. So every way to read a page counts, and a second model
looks at what passes. In a reply only what can be nothing but a day or a time has to stand on the page, and it counts as a
whole: April 13 is not on a page that names April 20 and May 13.
"""

import re
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from . import figures

MONTHS = 'January February March April May June July August September October November December'.split()
MONTH = '|'.join(f'{name[:3]}(?:t|{name[3:]})?|{name[:3].upper()}(?:T|{name[3:].upper()})?' for name in MONTHS)
DAY = r'(3[01]|[12]\d|0?[1-9])'
TH = '(?:st|nd|rd|th)?'
WEEKDAY = r'\.?\s?\([월화수목금토일]\)'
# Every number that can be a month before a day: 11월 14일, 11月14日, 11/14, 2026-11-14, and 11.14, which can be a score as well.
DATED = re.compile(
	rf'(?<!\d)(?=(?P<whole>(1[0-2]|0?[1-9])\s?([./-]|[월月])\s?{DAY}(?!\d)(?P<sure>\s?(?:일(?!간)|日(?!間))|(?={WEEKDAY}))?))'
)
YEAR_BEFORE = re.compile(r'(?<![\d:])(?:(20\d\d)\s?[-./년年]|([23]\d)(?:[-./]|[년年]))\s?$')
# June 12 and 12 June are the same date as 6월 12일. Capitals matter, because "quiz 2 may be late" names no month.
NAMED = (
	re.compile(rf'\b(?P<month>{MONTH})\b[\s.,-]*(?P<day>{DAY})(?!\d)'),
	re.compile(rf'(?<![\d:])(?P<day>{DAY}){TH}[\s,-]+(?:of\s+)?(?P<month>{MONTH})\b'),
)
YEAR_AFTER = re.compile(rf'{TH},?\s+(20\d\d)(?!\d)')
# A month beside any number, such as June 2026.
MONTH_BESIDE = re.compile(rf'\b({MONTH})\b[\s.,-]*\d|\d{TH}[\s,-]+(?:of\s+)?({MONTH})\b')
# A further day of the month: 10/20~22, 10. 20.(화) ~ 22.(목), 10월 20일부터 22일, October 20 to 22, and 20-22 October.
AND = '(?:[~∼〜–—,·&/-]|부터|에서|과|와|및|to|and)'
ON = re.compile(
	rf'(?:{TH}|\s?일)\.?\s?(?:\([^()\d]{{1,10}}\))?\s?{AND}\s?{DAY}(?!\d|[:시월%]|[./]\d|\s?[ap]\.?m)(?P<sure>\s?일(?!간)|(?={WEEKDAY}))?'
)
# The last day of a span often stands there without the year of the first one: 2027. 3. 2.(화) 10:00 ~ 3. 15.(월)
TO = re.compile(
	rf'(?:{TH}|\s?[일日])\.?\s?(?:\([^()\d]{{1,10}}\))?\s?(?:\d{{1,2}}(?::\d\d|\s?시))?\s?(?:[~∼〜～–—-]|부터|から|to)\s?'
)
# In "October 20-22" the 22 can be nothing but a day, in "October 20, 22 students" it can.
UNTIL = re.compile(rf'{TH}(?:[~∼〜–-]|\s?to\s)')
BACK = re.compile(rf'(?<!\d){DAY}{TH}\s?{AND}\s?$')
# A day that stands further behind its month, as in 11월에는 3일(화)에.
ALONE = re.compile(rf'(?<![\d./:-]){DAY}(?=\s?일(?!간)|\s?\([월화수목금토일]\))')
ALONE_MONTH = re.compile(r'(?<!\d)(1[0-2]|0?[1-9])\s?월')
SPAN = '[~∼〜–-]|to'
HALF = r'\s?[ap]\.?m(?![a-z])'
MARKED = rf'(?::[0-5]\d|\s?시(?!간)|{HALF})'
CLOCK = re.compile(
	r'(?<![\d:])(?P<hour>[01]?\d|2[0-4])'
	r'(?:(?P<exact>:)(?P<minute>[0-5]\d)|\s?시(?!간)(?:\s?(?P<minutes>[0-5]?\d)\s?분|\s?(?P<half>반)|(?P<bare>[0-5]\d)(?!\d))?'
	rf'|(?=\s?(?:{SPAN})\s?\d{{1,2}}{MARKED})|(?={HALF}))',
	re.IGNORECASE,
)
TWELVE = re.compile(r'정오|자정|\b(?:noon|midnight)\b', re.IGNORECASE)

Days = dict[tuple[int, int], set[int | None]]


@dataclass(frozen=True, slots=True)
class Written:
	"""One way to read a month and a day in a text."""

	start: int
	end: int
	month: int
	day: int
	year: int | None
	# Whether it can be nothing else. 3.13 can be a score, and 3-4 two weeks.
	sure: bool


def _month(name: str) -> int:
	return next(i for i, month in enumerate(MONTHS, 1) if month[:3] == name[:3].title())


def _dates(text: str) -> list[Written]:
	"""Every way to read a day right beside its month. Two of them can share a number."""
	found = []
	for one in DATED.finditer(text):
		year = YEAR_BEFORE.search(text, max(0, one.start() - 8), one.start())
		known = int(year[1] or 2000 + int(year[2])) if year else None
		sure = one['sure'] is not None or bool(year and year[1])
		found.append(Written(*one.span('whole'), int(one[2]), int(one[4]), known, sure))
	for pattern in NAMED:
		for one in pattern.finditer(text):
			year = YEAR_AFTER.match(text, one.end())
			found.append(Written(*one.span(), _month(one['month']), int(one['day']), int(year[1]) if year else None, True))
	return sorted(found, key=lambda one: one.start)


def _readings(text: str) -> Iterator[Written]:
	"""The days beside their month, and those that follow them without a month of their own."""
	for one in _dates(text):
		yield one
		day, at = one.day, one.end
		while (more := ON.match(text, at)) and int(more[1]) > day:
			joined = text[at : more.start(1)]
			day, start, at = int(more[1]), more.start(1), more.end()
			yield Written(
				start, at, one.month, day, one.year, one.sure and bool(more['sure'] is not None or UNTIL.fullmatch(joined))
			)
		if (first := BACK.search(text, max(0, one.start - 12), one.start)) and int(first[1]) < one.day:
			yield Written(*first.span(1), one.month, int(first[1]), one.year, False)


def days_of(text: str) -> Days:
	"""Every month and day that the text can name, with the years it stands with. None is a date without a year."""
	found, readings = defaultdict(set), sorted(_readings(text), key=lambda one: one.start)
	beside = bytearray(len(text))
	first = None  # the latest day with a year
	for one in readings:
		found[one.month, one.day].add(one.year)
		beside[one.start : one.end] = bytes([1]) * (one.end - one.start)
		if one.year:
			first = one
		elif first and TO.fullmatch(text, first.end, one.start):
			found[one.month, one.day].add(first.year + (one.month < first.month))
	alone = [int(one[1]) for one in ALONE_MONTH.finditer(text)], [one.start() for one in ALONE_MONTH.finditer(text)]
	dated = [one.month for one in readings], [one.start for one in readings]
	for match in ALONE.finditer(text):
		for months, starts in () if beside[match.start()] else (alone, dated):
			if at := bisect_left(starts, match.start()):
				found[months[at - 1], int(match[1])].add(None)
	return dict(found)


def names(days: Days, day: date | Written) -> bool:
	"""Whether one of these dates can be this day. A date without a year can be one of any year."""
	years = days.get((day.month, day.day), set())
	return bool(years) and (day.year is None or not years.isdisjoint({day.year, None}))


def _hands(one: re.Match[str]) -> set[tuple[int, int]]:
	"""A time of day as the hands of a clock show it, because 14:00 is 오후 2시. 2시20 can be 2:20, or 2:00 before another number."""
	hour, minute = int(one['hour']) % 12, one['minute'] or one['minutes'] or one['bare']
	return {(hour, 30 if one['half'] else int(minute or 0)), *([(hour, 0)] if one['bare'] else [])}


def hours_of(text: str) -> set[tuple[int, int]]:
	found = {hands for one in CLOCK.finditer(text) for hands in _hands(one)}
	return found | {(0, 0)} if TWELVE.search(text) else found


def claimed(text: str) -> set[Decimal]:
	"""Every number in a text. A date counts by its parts, and a month written as a word by its number."""
	months = {_month(word) for found in MONTH_BESIDE.findall(text) for word in found if word}
	return {*figures.claimed(text), *map(Decimal, months)}


def loose(text: str, lines: Iterable[str]) -> list[str]:
	"""The dates, times and numbers of a text that stand in none of these lines, as the text writes them."""
	days, hours, numbers = defaultdict(set), set(), set()
	for line in lines:
		for day, years in days_of(line).items():
			days[day] |= years
		hours |= hours_of(line)
		numbers |= {*claimed(line), *figures.numbers(line)}
	readings = [(one, names(days, one)) for one in _readings(text)]
	standing = [one for one, stands in readings if stands]
	gone = [one for one, stands in readings if one.sure and not stands]
	# In "Quiz 2, October 20" the 2 is no day, because the 20 is one.
	gone = [one for one in gone if not any(other.sure and other.start < one.end and one.start < other.end for other in standing)]
	kept = list(text)
	for one in (*standing, *gone):
		kept[one.start : one.end] = ' ' * (one.end - one.start)
	rest, missing = ''.join(kept), [' '.join(text[one.start : one.end].split()) for one in gone]
	for one in reversed([*CLOCK.finditer(rest)]):
		stands = not hours.isdisjoint(_hands(one))
		# 3시 can still be a number of another kind, 15:00 cannot.
		if stands or one['exact']:
			rest = f'{rest[: one.start()]} {rest[one.end() :]}'
			missing += [] if stands else [one[0]]
	return [*missing, *map(str, sorted(claimed(rest) - numbers))]
