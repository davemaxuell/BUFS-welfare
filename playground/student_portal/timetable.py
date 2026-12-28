"""Join a single student's registrations, weekly timetable and optional course listings."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone
from typing import Literal, Protocol

KST = timezone(timedelta(hours=9), 'KST')
Season = Literal['spring', 'summer', 'fall', 'winter']


@dataclass(frozen=True, slots=True)
class Term:
	year: int  # Academic year, including the January of the following year for winter.
	season: Season


@dataclass(frozen=True, slots=True)
class Section:
	term: Term
	code: str
	number: str


@dataclass(frozen=True, slots=True)
class Registration:
	section: Section
	title: str


@dataclass(frozen=True, order=True, slots=True)
class Slot:
	weekday: int  # datetime.weekday(), Monday = 0
	start: time

	def __post_init__(self):
		if not 0 <= self.weekday <= 6 or self.start.tzinfo is not None:
			raise ValueError('Expected a weekday and a local Seoul start time.')


@dataclass(frozen=True, slots=True)
class Meeting:
	section: Section
	slot: Slot
	room: str | None = None
	online: bool = False


@dataclass(frozen=True, slots=True)
class Timetable:
	term: Term
	registered: tuple[Registration, ...]
	personal: tuple[Meeting, ...]
	listings: tuple[Meeting, ...] = ()
	cancelled: frozenset[Section] = frozenset()


class Reader(Protocol):
	"""A reader is already bound to one grant. Callers cannot provide URLs or student IDs."""

	async def read_timetable(self) -> Timetable: ...


@dataclass(frozen=True, slots=True)
class ClassTime:
	course: Registration
	slot: Slot
	room: str | None
	online: bool
	via_listing: bool


@dataclass(frozen=True, slots=True)
class Schedule:
	term: Term
	classes: tuple[ClassTime, ...]
	unscheduled: tuple[Registration, ...]


def resolve(table: Timetable) -> Schedule:
	"""Personal times win. A room can be supplemented only for exactly the same meeting."""
	classes: list[ClassTime] = []
	unscheduled: list[Registration] = []
	for course in dict.fromkeys(table.registered):
		key = course.section
		if key.term != table.term or key in table.cancelled:
			continue
		personal = [r for r in table.personal if r.section == key]
		listed = [r for r in table.listings if r.section == key]
		slots = {r.slot for r in personal or listed}
		if not slots:
			unscheduled.append(course)
		for slot in slots:
			preferred = [r for r in personal if r.slot == slot]
			fallback = [r for r in listed if r.slot == slot]
			locations = {(r.online, r.room) for r in preferred if r.online or r.room}
			via_listing = not locations and bool(fallback)
			if via_listing:
				locations = {(r.online, r.room) for r in fallback if r.online or r.room}
			# A conflict, like a missing location, is a reason to check with the department.
			online, room = next(iter(locations)) if len(locations) == 1 else (False, None)
			classes.append(ClassTime(course, slot, None if online else room, online, via_listing))
	return Schedule(table.term, tuple(sorted(classes, key=lambda c: c.slot)), tuple(unscheduled))


def seoul_now() -> datetime:
	return datetime.now(KST)
