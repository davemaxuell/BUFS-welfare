from dataclasses import replace
from datetime import date, timezone

import pytest

from app.features.timetable.answers import TeachingDates, answer
from app.features.timetable.demo import DEMO_NOW, DEMO_TERM, example
from app.features.timetable.timetable import Term, resolve

SCHOOL = TeachingDates(
	DEMO_TERM, date(2026, 8, 31), date(2026, 12, 11), frozenset(), frozenset(), 'https://example.test/calendar', date(2026, 8, 30)
)
SCHEDULE = resolve(example('pine'))


def test_next_is_only_the_upcoming_section_and_unknown_date_means_only_weekly_slot():
	result = answer(SCHEDULE, 'next', DEMO_NOW)
	assert result['status'] == 'unverified'
	assert not result['date'] and 'calendar' not in result
	assert result['classes'] == [
		{
			'title': 'Media Studies',
			'section': '01',
			'weekday': 1,
			'start': '10:00',
			'room': 'B204',
			'online': False,
			'via_listing': True,
		}
	]
	other = answer(resolve(example('sea')), 'next', DEMO_NOW)
	assert other['classes'][0]['room'] == 'D301'


def test_clock_is_in_seoul_and_already_started_meetings_are_excluded():
	started = DEMO_NOW.replace(hour=10, minute=0)
	utc = started.astimezone(timezone.utc)
	result = answer(SCHEDULE, 'next', utc, SCHOOL)
	assert result['checked_at'] == '2026-09-15T10:00+09:00'
	assert result['date'] == '2026-09-16' and result['classes'][0]['online']
	assert answer(SCHEDULE, 'today', started, SCHOOL)['classes'][0]['room'] == 'B204'
	with pytest.raises(ValueError):
		answer(SCHEDULE, 'next', started.replace(tzinfo=None))


def test_tomorrow_and_weekday_are_different_questions():
	follow = answer(SCHEDULE, 'tomorrow', DEMO_NOW, SCHOOL)
	assert follow['date'] == '2026-09-16'
	weekly = answer(SCHEDULE, 'wednesday', DEMO_NOW, SCHOOL)
	assert weekly['status'] == 'weekly' and weekly['date'] is None
	assert 'calendar' not in weekly and weekly['classes'] == follow['classes']
	assert answer(SCHEDULE, 'sunday', DEMO_NOW, SCHOOL)['status'] == 'no_slot'
	assert answer(SCHEDULE, 'week', DEMO_NOW)['classes'][2]['room'] is None


def test_unknown_rooms_and_time_clashes_are_not_hidden():
	first, second, third = SCHEDULE.classes
	overlap = replace(second, slot=first.slot)
	tie = answer(replace(SCHEDULE, classes=(first, overlap, third)), 'next', DEMO_NOW, SCHOOL)
	assert len(tie['classes']) == 2
	missing = answer(SCHEDULE, 'next', DEMO_NOW.replace(day=17), SCHOOL)
	assert missing['date'] == '2026-09-18'
	assert missing['classes'][0]['start'] == '14:00' and missing['classes'][0]['room'] is None


def test_empty_unplaced_and_partial_terms():
	table = example('pine')
	untimed = replace(table, personal=(), listings=())
	assert answer(resolve(untimed), 'next', DEMO_NOW)['status'] == 'unscheduled'
	assert answer(resolve(replace(untimed, registered=())), 'next', DEMO_NOW)['status'] == 'empty'
	assert answer(resolve(replace(table, personal=())), 'next', DEMO_NOW)['unscheduled'] == 1


def test_weekly_only_next_start_rolls_to_the_next_week_without_inventing_a_date():
	one = replace(SCHEDULE, classes=SCHEDULE.classes[:1])
	answer_only = answer(one, 'next', DEMO_NOW.replace(hour=15))
	assert answer_only['classes'][0]['weekday'] == 1 and answer_only['date'] is None
	assert answer(one, 'next', DEMO_NOW.replace(hour=15), SCHOOL)['date'] == '2026-09-22'


def test_holidays_and_boundaries_stop_regular_recurrence():
	holiday = replace(SCHOOL, closed=frozenset({DEMO_NOW.date()}))
	assert answer(SCHEDULE, 'next', DEMO_NOW, holiday)['date'] == '2026-09-16'
	assert answer(SCHEDULE, 'today', DEMO_NOW, holiday)['status'] == 'closed'
	assert answer(SCHEDULE, 'next', DEMO_NOW.replace(month=12), SCHOOL)['status'] == 'ended'
	assert answer(SCHEDULE, 'today', DEMO_NOW.replace(month=12), SCHOOL)['status'] == 'outside'
	assert answer(SCHEDULE, 'next', DEMO_NOW.replace(month=8), SCHOOL)['date'] == '2026-09-01'


def test_exam_period_never_uses_a_regular_classroom():
	exam = replace(SCHOOL, exams=frozenset({DEMO_NOW.date()}))
	for action in ['next', 'today']:
		result = answer(SCHEDULE, action, DEMO_NOW, exam)
		assert result['status'] == 'exam' and not result['classes']


def test_separate_terms_and_unconfirmed_dates_do_not_share_an_answer():
	wrong = replace(SCHOOL, term=Term(2026, 'summer'))
	for action in ['next', 'today', 'tomorrow']:
		result = answer(SCHEDULE, action, DEMO_NOW, wrong)
		assert result['status'] == 'unverified' and not result['date']
		assert 'calendar' not in result
