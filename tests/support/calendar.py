"""Made-up calendar entries."""

import calendar
from datetime import date, datetime, timedelta

from app.core.clock import KST

TODAY = datetime.now(KST).date()
FIRST = TODAY.replace(day=1)
LAST = TODAY.replace(day=calendar.monthrange(TODAY.year, TODAY.month)[1])
AFTER = LAST + timedelta(days=1)
SOURCE = 'https://www.bufs.ac.kr/bbs/board.php?bo_table=gjb_schedule&wr_id=2'


def written_day(day: date, language: str = 'en', this_year: int = TODAY.year) -> str:
	"""A day as the page writes it: 1월 5일 (화), or Tue, Jan 5. The year is there when it is not this one."""
	if language == 'ko':
		year = '' if day.year == this_year else f'{day.year}년 '
		return f'{year}{day.month}월 {day.day}일 ({"월화수목금토일"[day.weekday()]})'
	return f'{day:%a}, {day:%b} {day.day}' + ('' if day.year == this_year else f', {day.year}')


def written_hour(clock: str, language: str = 'en') -> str:
	"""An hour as the page writes it: 오후 5:00, or 5:00 PM."""
	hour, minute = map(int, clock.split(':'))
	shown = f'{hour % 12 or 12}:{minute:02}'
	return f'{"오전" if hour < 12 else "오후"} {shown}' if language == 'ko' else f'{shown} {"AM" if hour < 12 else "PM"}'


def written_moment(day: date, clock: str, language: str = 'en', this_year: int = TODAY.year) -> str:
	return written_day(day, language, this_year) + (' ' if language == 'ko' else ' at ') + written_hour(clock, language)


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
