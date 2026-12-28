"""Reference joins independent of browser, authentication or language model."""

from dataclasses import replace
from datetime import time, timezone

import pytest

from app.features.timetable.demo import DEMO_NOW, DEMO_TERM, example
from app.features.timetable.timetable import Meeting, Registration, Section, Slot, Term, Timetable, resolve


def test_same_course_different_student_different_room():
	assert DEMO_NOW.weekday() == 1
	pine = resolve(example('pine')).classes[0]
	sea = resolve(example('sea')).classes[0]
	assert pine.course.title == sea.course.title == 'Media Studies'
	assert (pine.course.section.number, pine.slot.start, pine.room) == ('01', time(10), 'B204')
	assert (sea.course.section.number, sea.slot.start, sea.room) == ('02', time(13, 30), 'D301')
	assert pine.via_listing and sea.via_listing


def test_removing_a_room_never_uses_the_other_section():
	listings = example('pine').listings[1:]
	assert resolve(replace(example('pine'), listings=listings)).classes[0].room is None
	assert resolve(replace(example('sea'), listings=listings)).classes[0].room == 'D301'


def test_no_room_guess_from_other_year_term_course_or_start():
	table = example('pine')
	own = table.personal[0]
	wrong = tuple(
		replace(own, section=key, room='Wrong')
		for key in [
			replace(own.section, term=Term(2025, 'fall')),
			replace(own.section, term=Term(2026, 'winter')),
			replace(own.section, code='DEMO102'),
		]
	) + (replace(own, slot=Slot(1, time(12)), room='Not this meeting'),)
	rows = resolve(replace(table, listings=wrong)).classes
	assert len(rows) == 3
	assert rows[0].room is None


def test_keep_personal_room_if_listing_is_older_and_reject_conflicting_supplements():
	table = example('pine')
	own = replace(table.personal[0], room='A25')
	conflict = replace(table, listings=(*table.listings, own))
	assert resolve(conflict).classes[0].room is None
	assert resolve(replace(conflict, personal=(own,))).classes[0].room == 'A25'
	assert not resolve(replace(conflict, personal=(own,))).classes[0].via_listing


def test_online_and_unknown_locations_stay_distinct():
	_, online, unknown = resolve(example('pine')).classes
	assert online.online and online.room is None
	assert not unknown.online and unknown.room is None


def test_cancelled_duplicate_and_out_of_term():
	t = example('sea')
	key = t.registered[0].section
	other = Registration(Section(Term(2026, 'spring'), 'OTHER', '01'), t.registered[0].title)
	extra = Meeting(other.section, Slot(0, time(7)), 'Other')
	src = replace(t, registered=(*t.registered, *t.registered, other), personal=(*t.personal, extra), cancelled=frozenset({key}))
	assert [s.course.title for s in resolve(src).classes] == ['Korean Culture'] * 2


def test_untimed_courses_differ_from_no_registration_and_listing_only():
	t = example('pine')
	known = resolve(replace(t, personal=()))
	assert len(known.classes) == 1
	assert known.classes[0].via_listing
	assert known.unscheduled == t.registered[1:]
	empty = resolve(Timetable(DEMO_TERM, (), (), listings=t.listings))
	assert not empty.unscheduled and not empty.classes


@pytest.mark.parametrize('day,start', [(-1, time(1)), (7, time(1)), (0, time(1, tzinfo=timezone.utc))])
def test_reject_invalid_local_slots(day, start):
	with pytest.raises(ValueError):
		Slot(day, start)
