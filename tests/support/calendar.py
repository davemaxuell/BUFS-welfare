"""Made-up calendar entries."""

import calendar
from datetime import date, datetime, timedelta

from app.core.clock import KST

TODAY = datetime.now(KST).date()
FIRST = TODAY.replace(day=1)
LAST = TODAY.replace(day=calendar.monthrange(TODAY.year, TODAY.month)[1])
AFTER = LAST + timedelta(days=1)
SOURCE = 'https://www.bufs.ac.kr/bbs/board.php?bo_table=gjb_schedule&wr_id=2'


def private_day(day: date, language: str, this_year: int) -> str:
	"""Private cards put the year before the weekday, as in Jan 1, 2027, Fri."""
	if language == 'ko':
		prefix = '' if day.year == this_year else f'{day.year}.'
		return f'{prefix}{day.month}.{day.day} ({"월화수목금토일"[day.weekday()]})'
	year = '' if day.year == this_year else f', {day.year}'
	return f'{day:%b} {day.day}{year}, {day:%a}'


def event(title, first, last, day_off=False, kind='class'):
	return {
		'title': {'ko': f'{title} (ko)', 'en': title},
		'first': first.isoformat(),
		'last': last.isoformat(),
		'day_off': day_off,
		'kind': kind,
	}


def feed(*events):
	years = [
		{'year': year, 'source': SOURCE, 'events': list(events) if year == TODAY.year else []}
		for year in (TODAY.year - 1, TODAY.year)
	]
	return {'checked_at': datetime.now(KST).isoformat(), 'years': years}
