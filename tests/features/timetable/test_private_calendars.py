from dataclasses import replace
from datetime import date, datetime, time, timedelta
from urllib.parse import urlsplit

import pytest

from app.core.clock import KST
from app.features.timetable.answers import answer
from app.features.timetable.calendars import REVIEWED, public_question
from app.features.timetable.demo import DEMO_NOW, DEMO_TERM, example
from app.features.timetable.timetable import Slot, Term, resolve


def test_reviewed_terms_have_unique_scope_and_source():
	assert len(REVIEWED) == 8
	for term, dates in REVIEWED.items():
		assert dates.term == term and dates.first.year == term.year
		assert (dates.last.year > term.year) == (term.season == 'winter')
		assert all(dates.first <= d <= dates.last for d in dates.exams | dates.closed | dates.uncertain)
		source = urlsplit(dates.source)
		assert (source.scheme, source.netloc) == ('https', 'www.bufs.ac.kr')


def test_verified_tuesday_demo_and_clash_with_chuseok():
	timetable = resolve(example('pine'))
	result = answer(timetable, 'next', DEMO_NOW, REVIEWED[DEMO_TERM])
	assert result['date'] == '2026-09-15'
	assert result['classes'][0]['start'] == '10:00'
	assert result['calendar']['url'].endswith('wr_id=1114')
	assert answer(timetable, 'next', DEMO_NOW.replace(day=24), REVIEWED[DEMO_TERM])['date'] == '2026-09-29'


def test_every_day_of_each_reviewed_term_respects_breaks_and_exam_boundaries():
	base = resolve(example('pine'))
	for term, calendar in REVIEWED.items():
		schedule = replace(base, term=term, classes=tuple(replace(base.classes[0], slot=Slot(day, time(10))) for day in range(7)))
		for offset in range(-1, (calendar.last - calendar.first).days + 2):
			day = calendar.first + timedelta(days=offset)
			now = datetime.combine(day, time(9), KST)
			result = answer(schedule, 'today', now, calendar)
			in_term = calendar.first <= day <= calendar.last
			regular = in_term and day not in calendar.closed | calendar.exams | calendar.uncertain
			assert (result['status'] == 'scheduled') == regular
			following = answer(schedule, 'next', now, calendar)
			if following['status'] == 'scheduled':
				meeting = date.fromisoformat(following['date'])
				assert max(day, calendar.first) <= meeting <= calendar.last
				assert meeting not in calendar.closed | calendar.exams | calendar.uncertain
				assert not any(day <= exam <= meeting for exam in calendar.exams)
			if regular:
				assert following['date'] == day.isoformat()


@pytest.mark.parametrize(
	'season,stamp,expected',
	[
		('fall', '2026-12-20T10:00', 'ended'),
		('fall', '2026-12-08T10:00', 'exam'),
		('winter', '2026-12-20T10:00', '2026-12-21'),
		('winter', '2026-12-24T15:00', '2026-12-28'),
		('winter', '2026-12-31T15:00', '2027-01-04'),
		('winter', '2027-01-12T15:00', 'ended'),
	],
)
def test_winter_and_break_use_different_calendars(season, stamp, expected):
	term = Term(2026, season)
	now = datetime.fromisoformat(stamp).replace(tzinfo=KST)
	source = resolve(example('pine'))
	schedule = replace(source, term=term, classes=tuple(replace(source.classes[0], slot=Slot(day, time(11))) for day in (0, 4)))
	result = answer(schedule, 'next', now, REVIEWED[term])
	assert (result['date'] if result['status'] == 'scheduled' else result['status']) == expected


def test_special_day_without_verified_class_status_has_no_asserted_meeting_date():
	term = Term(2027, 'spring')
	dates = REVIEWED[term]
	assert dates.status(date(2027, 3, 12)) == 'unverified'
	now = datetime(2027, 3, 11, 19, tzinfo=KST)
	result = answer(replace(resolve(example('pine')), term=term), 'next', now, dates)
	assert result['status'] == 'unverified' and result['date'] is None


def test_public_research_uses_only_published_term_fields():
	question = public_question(Term(2028, 'winter'), False)
	assert 'academic year 2028' in question and 'winter' in question
	assert '2028학년도 동계 계절학기' in public_question(Term(2028, 'winter'), True)
