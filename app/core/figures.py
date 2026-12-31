"""Numbers, dates and times as pages and answers write them, compared by what they mean."""

import re
from datetime import date
from decimal import Decimal

_NUMBER = re.compile(r'\d+(?:,\d{3})*(?:\.\d+)?')
_WHOLE_DAY = re.compile(r'(?<![\d.])(\d{4}|\d{2})\s?[-./년]\s?(\d{1,2})\s?[-./월]\s?(\d{1,2})(?![\d.]\d|\d)')
_NAMED_DAY = re.compile(r'(?<!\d)(\d{1,2})\s?월\s?(\d{1,2})\s?일')
# Without a year, only a weekday or a span beside it tells a day from a grade such as 3.45.
_SPAN = '[~∼〜–-]'
_SHORT = r'(\d{1,2})\s?[./]\s?(\d{1,2})'
_SHORT_DAY = re.compile(
	rf'(?<![\d.,/]){_SHORT}(?=\.?\s?(?:\([월화수목금토일]|{_SPAN}))|(?<={_SPAN}){_SHORT}(?!\d|[.,/]\d)|(?<={_SPAN}\s){_SHORT}(?!\d|[.,/]\d)'
)
# Amounts are often said in ten thousands, such as 312만 5천 원.
_SPOKEN = re.compile(r'(\d[\d,]*(?:\.\d+)?)\s?만(?:\s?(\d)\s?천)?(?:\s?(\d[\d,]*))?\s?원')
_TIME = re.compile(r'(?<![\d:])([01]?\d|2[0-4]):([0-5]\d)')
# A morning hour beside 오후 or pm means the afternoon, so it is not the hour that it looks like.
_HOUR = re.compile(
	r'(?<!\d)(?:(?<!오후)(?<!오후\s)(?:0\d|1[01]):[0-5]\d(?!\s?p\.?m)|(?:1[2-9]|2[0-3]):[0-5]\d|24:00)(?!\d)', re.IGNORECASE
)


def numbers(value: str) -> list[Decimal]:
	return [Decimal(piece.replace(',', '')) for piece in _NUMBER.findall(value)]


def claimed(text: str) -> set[Decimal]:
	"""Every number a reply writes. A date or a time counts by its parts, however it is written."""
	found = set()

	def parts(match):
		found.update(Decimal(part) for part in match.groups() if part)
		return ' '

	def amount(match):
		found.add(numbers(match[1])[0] * 10_000 + int(match[2] or 0) * 1000 + sum(numbers(match[3] or '')))
		return ' '

	text = _SPOKEN.sub(amount, text)
	for pattern in (_WHOLE_DAY, _SHORT_DAY, _TIME):
		text = pattern.sub(parts, text)
	return found | set(numbers(text))


def stated(text: str) -> set[Decimal]:
	"""Every number that a line of the portal supports. 14:00 is also two in the afternoon."""
	afternoon = {Decimal(int(hour) % 12 or 12) for hour, _ in _TIME.findall(text)}
	return {*numbers(text), *claimed(text), *afternoon}


def days_in(text: str, today: date) -> list[date]:
	"""The dates a text names. Without a year, the one closest to today is meant."""

	def near(month, day):
		around = [found for year in (-1, 0, 1) if (found := _day(today.year + year, month, day))]
		return min(around, key=lambda one: abs((one - today).days), default=None)

	found = [(match.start(), _day(*match.groups())) for match in _WHOLE_DAY.finditer(text)]
	rest = _WHOLE_DAY.sub(lambda match: ' ' * len(match[0]), text)
	for pattern in (_NAMED_DAY, _SHORT_DAY):
		found += [(match.start(), near(*filter(None, match.groups()))) for match in pattern.finditer(rest)]
	return [day for _, day in sorted(found, key=lambda one: one[0]) if day]


def days_at(hour: str, text: str, today: date) -> set[date]:
	"""The days for which a text gives this hour. An hour belongs to the day written right before it."""
	before = (days_in(text[: match.start()], today) for match in _HOUR.finditer(text) if match[0] == hour)
	return {days[-1] for days in before if days}


def _day(year, month, day) -> date | None:
	year = int(year)
	try:
		return date(year + 2000 if year < 100 else year, int(month), int(day))
	except ValueError:
		return None


def total(values: list[str], lines: list[str]) -> Decimal | None:
	"""The sum of values that the lines state, each no more often than they state it."""
	left = [amount for line in lines for amount in numbers(line)]
	result = Decimal(0)
	for value in values:
		amount = numbers(value)
		if len(amount) != 1 or amount[0] not in left:
			return None
		left.remove(amount[0])
		result += amount[0]
	return result if len(values) > 1 else None


def apart(values: list[str], lines: list[str]) -> Decimal | None:
	"""The difference of two values that the lines state."""
	amounts = [numbers(value) for value in values]
	known = {amount for line in lines for amount in numbers(line)}
	if len(amounts) != 2 or any(len(found) != 1 or found[0] not in known for found in amounts):
		return None
	return abs(amounts[0][0] - amounts[1][0])


def days_between(values: list[str], lines: list[str], today: date) -> int | None:
	"""The days from today to a date that the lines state, or between two of them. Below zero it has passed."""
	days = [days_in(value, today) for value in values]
	known = {day for line in lines for day in days_in(line, today)}
	if not 1 <= len(days) <= 2 or any(len(found) != 1 or found[0] not in known for found in days):
		return None
	first, last = (today, days[0][0]) if len(days) == 1 else (days[0][0], days[1][0])
	return (last - first).days
