"""Fictional sections shared by the simulator and its offline checks."""

from datetime import datetime, time
from typing import Literal

from app.core.clock import KST

from .timetable import Meeting, Registration, Section, Slot, Term, Timetable

Profile = Literal['pine', 'sea']
DEMO_NOW = datetime(2026, 9, 15, 9, 15, tzinfo=KST)
DEMO_TERM = Term(2026, 'fall')


def example(profile: Profile) -> Timetable:
	"""Same course and day, different times and rooms. No connection to a university account."""
	if profile not in ('pine', 'sea'):
		raise ValueError('Unknown example.')
	one = Section(DEMO_TERM, 'DEMO101', '01')
	two = Section(DEMO_TERM, 'DEMO101', '02')
	other = Section(DEMO_TERM, 'DEMO205', '01')
	listings = (
		Meeting(one, Slot(1, time(10)), 'B204'),
		Meeting(two, Slot(1, time(13, 30)), 'D301'),
	)
	key = one if profile == 'pine' else two
	return Timetable(
		DEMO_TERM,
		(Registration(key, 'Media Studies'), Registration(other, 'Korean Culture')),
		(
			Meeting(key, listings[0 if key == one else 1].slot),
			Meeting(other, Slot(2, time(11)), online=True),
			Meeting(other, Slot(4, time(14))),
		),
		listings,
	)
