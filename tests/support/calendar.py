"""Made-up calendar entries."""

import calendar
from datetime import datetime, timedelta

from app.core.clock import KST

TODAY = datetime.now(KST).date()
FIRST = TODAY.replace(day=1)
LAST = TODAY.replace(day=calendar.monthrange(TODAY.year, TODAY.month)[1])
AFTER = LAST + timedelta(days=1)
SOURCE = 'https://www.bufs.ac.kr/bbs/board.php?bo_table=gjb_schedule&wr_id=2'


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
