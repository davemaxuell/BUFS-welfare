"""Compute timetable answers from structured records. Language interpretation lives elsewhere."""

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from app.core.clock import KST

from .timetable import ClassTime, Schedule, Term

WEEK = ('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday')
Action = Literal[
	'next', 'today', 'tomorrow', 'week', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'
]


@dataclass(frozen=True, slots=True)
class TeachingDates:
	term: Term
	first: date
	last: date
	closed: frozenset[date]
	exams: frozenset[date]
	source: str
	checked: date
	uncertain: frozenset[date] = frozenset()

	def status(self, day: date) -> str:
		if not self.first <= day <= self.last:
			return 'outside'
		if day in self.closed:
			return 'closed'
		if day in self.exams:
			return 'exam'
		if day in self.uncertain:
			return 'unverified'
		return 'teaching'


def _display(row: ClassTime) -> dict:
	return {
		'title': row.course.title,
		'section': row.course.section.number,
		'weekday': row.slot.weekday,
		'start': row.slot.start.strftime('%H:%M'),
		'room': row.room,
		'online': row.online,
		'via_listing': row.via_listing,
	}


def answer(schedule: Schedule, action: Action, now: datetime, calendar: TeachingDates | None = None) -> dict:
	"""Only assert a calendar date for a verified teaching day in the selected term."""
	if now.tzinfo is None:
		raise ValueError('A timezone-aware clock is required.')
	if calendar and calendar.term != schedule.term:
		calendar = None
	now = now.astimezone(KST)
	today = now.date()
	classes = schedule.classes
	weekly = action in WEEK or action == 'week'
	result = {
		'action': action,
		'checked_at': now.isoformat(timespec='minutes'),
		'year': schedule.term.year,
		'season': schedule.term.season,
		'unscheduled': len(schedule.unscheduled),
	}
	if calendar and not weekly:
		result['calendar'] = {'url': calendar.source, 'checked': calendar.checked.isoformat()}

	def reply(status: str, rows=(), day: date | None = None) -> dict:
		return {**result, 'status': status, 'classes': [_display(row) for row in rows], 'date': day.isoformat() if day else None}

	if not classes:
		return reply('unscheduled' if schedule.unscheduled else 'empty')
	if weekly:
		rows = classes if action == 'week' else tuple(c for c in classes if c.slot.weekday == WEEK.index(action))
		return reply('weekly' if rows else 'no_slot', rows)

	if action in ('today', 'tomorrow'):
		target = today + timedelta(days=int(action == 'tomorrow'))
		rows = [c for c in classes if c.slot.weekday == target.weekday()]
		if not calendar or calendar.status(target) == 'unverified':
			return reply('unverified', rows)
		status = calendar.status(target)
		if status != 'teaching':
			return reply(status, day=target)
		return reply('scheduled' if rows else 'no_slot', rows, target)

	# Keep only the earliest start, including ties. Never move a room from another section.
	day = max(today, calendar.first) if calendar else today
	last = calendar.last if calendar else today + timedelta(days=7)
	while day <= last:
		status = calendar.status(day) if calendar else 'unverified'
		if status == 'exam':
			return reply('exam', day=day)
		if status != 'closed':
			options = [c for c in classes if c.slot.weekday == day.weekday() and (day != today or c.slot.start > now.time())]
			if options:
				tied = [c for c in options if c.slot.start == options[0].slot.start]
				return reply('scheduled' if status == 'teaching' else 'unverified', tied, day if status == 'teaching' else None)
		day += timedelta(days=1)
	return reply('ended')
