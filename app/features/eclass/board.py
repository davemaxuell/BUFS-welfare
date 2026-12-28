"""What to do, what can still be saved and what was missed. Only e-Class's own dates decide, so no model is involved."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from enum import StrEnum

from app.core.clock import KST
from app.features.eclass.container.shapes import Course, Lesson, Notice, Posts, Snapshot, Task

CANVAS = 'https://canvas.bufs.ac.kr'
# A programme from years ago can still be open or unfinished. After this long it is folded away, not left out.
RECENT_DAYS = 30
# How far ahead the classes that meet are shown, from today on.
AHEAD_DAYS = 7


class Standing(StrEnum):
	NOW = 'now'  # Counts in full.
	LATE = 'late'  # Past the deadline and still worth doing.
	LOST = 'lost'  # A video that still plays but no longer counts for attendance.
	MISSED = 'missed'
	LATER = 'later'
	DONE = 'done'


def standing(task: Task, now: datetime) -> Standing:
	# A mark of presence settles it, even for a video that was not played to the end.
	if task.done or task.mark in ('attended', 'late', 'excused'):
		return Standing.DONE
	if task.opens and now < task.opens:
		return Standing.LATER
	if task.closes and now > task.closes:
		return Standing.MISSED
	if task.due is None or now <= task.due:
		return Standing.NOW
	if not task.attendance or (task.late and now <= task.late):
		return Standing.LATE
	return Standing.LOST


def until(task: Task, state: Standing) -> datetime | None:
	"""The moment that matters in this state: when it is due, when late ends, when it was missed or when it opens."""
	if state is Standing.LATER:
		return task.opens
	if state is Standing.LATE:
		return task.late if task.attendance else task.closes
	return task.due or task.closes


def expected(task: Task, now: datetime) -> bool:
	"""Whether e-Class asks the student to do this. A handout or a score column for an exam is not something to do."""
	if not task.handed_in:
		return task.kind != 'session' and (task.attendance or task.due is not None)
	end = task.due or task.closes
	return not task.offline or bool(end and now <= end)


def monday(day: date) -> date:
	"""The first day of its week. The weeks of a semester begin on a Monday."""
	return day - timedelta(days=day.weekday())


def clock(moment: datetime, ends: bool = False) -> tuple[date, str]:
	"""The day and time in Korea. What ends at midnight ends with the day before, so it is written as 24:00 of that day."""
	local = moment.astimezone(KST)
	if ends and (local.hour, local.minute) == (0, 0):
		return local.date() - timedelta(days=1), '24:00'
	return local.date(), f'{local:%H:%M}'


def days_left(moment: datetime, now: datetime, ends: bool = False) -> int:
	"""Calendar days in Korea. Something due tonight has 0 left."""
	return (clock(moment, ends)[0] - now.astimezone(KST).date()).days


def task_link(task: Task) -> str:
	home = f'{CANVAS}/courses/{task.course}'
	if task.item and (not task.handed_in or not task.how):
		return f'{home}/modules/items/{task.item}'
	return f'{home}/assignments/{task.id}'


def notice_link(notice: Notice) -> str:
	return f'{CANVAS}/courses/{notice.course}/discussion_topics/{notice.id}'


def attendance_link(course: Course) -> str:
	return f'{CANVAS}/courses/{course.id}/external_tools/33'


@dataclass(repr=False)
class Entry:
	"""One line of the overview. Videos of one lesson with the same dates are one line, because attendance is per lesson."""

	state: Standing
	tasks: list[Task]
	until: datetime | None
	# Items of that line which are already finished.
	finished: int = 0

	@property
	def first(self) -> Task:
		return self.tasks[0]

	def old(self, now: datetime) -> bool:
		"""Over for a long time. Something that can still be saved by a date ahead is never old."""
		due = self.first.due or self.first.closes
		if self.state is Standing.LATER or not due or (self.until and self.until > now):
			return False
		return days_left(due, now) < -RECENT_DAYS


@dataclass(repr=False)
class Meeting:
	"""A class that meets on one day. e-Class counts every hour as a lesson, and those that follow one another are one meeting."""

	course: int
	day: date
	begins: time | None
	ends: time | None
	# The day it was planned for, when it was moved.
	planned: date | None
	# The week and the number of each lesson.
	slots: list[tuple[int, int]]

	def over(self, now: datetime) -> bool:
		return datetime.combine(self.day, self.ends or time.max, KST) <= now


@dataclass(repr=False)
class Board:
	"""One reading of e-Class, sorted at one moment."""

	snapshot: Snapshot
	now: datetime
	names: dict[int, str] = field(init=False)
	entries: list[Entry] = field(init=False)
	# Each lesson that has neither a day nor a mark, with the Monday of its week. Nothing else on e-Class reminds a student of them.
	waiting: list[tuple[date, Lesson]] = field(init=False)

	@property
	def today(self) -> date:
		"""The day in Korea."""
		return self.now.astimezone(KST).date()

	@property
	def since(self) -> datetime:
		"""How far back something is still new."""
		return self.now - timedelta(days=RECENT_DAYS)

	def __post_init__(self):
		self.names = {course.id: course.name for course in self.snapshot.courses}
		self.waiting = self._waiting()
		grouped: dict[tuple, Entry] = {}
		finished = Counter()
		for task in self.snapshot.tasks:
			if not expected(task, self.now):
				continue
			state = standing(task, self.now)
			dates = (task.opens, task.due, task.late, task.closes)
			line = (task.kind, task.id) if task.handed_in else (task.kind, task.place, task.attendance, *dates)
			if state is Standing.DONE:
				finished[task.course, *line] += 1
			else:
				grouped.setdefault((task.course, *line), Entry(state, [], until(task, state))).tasks.append(task)
		for line, entry in grouped.items():
			entry.finished = finished[line]
		self.entries = list(grouped.values())

	def _waiting(self) -> list[tuple[date, Lesson]]:
		"""e-Class gives the days of a week only with the classes that meet, so the nearest week with one tells where it lies."""
		dated, found = defaultdict(list), []
		for lesson in self.snapshot.lessons:
			if day := lesson.planned or lesson.day:
				dated[lesson.course].append((lesson.week, monday(day)))
		for lesson in self.snapshot.lessons:
			if not lesson.day and not lesson.mark and (known := dated[lesson.course]):
				week, begins = min(known, key=lambda one: (abs(one[0] - lesson.week), one))
				found.append((begins + timedelta(weeks=lesson.week - week), lesson))
		return found

	def soonest(self, *states: Standing) -> list[Entry]:
		"""The nearest date first, and undated ones last."""
		found = [entry for entry in self.entries if entry.state in states]
		return sorted(found, key=lambda entry: (entry.until is None, entry.until or self.now))

	def latest(self, *states: Standing) -> list[Entry]:
		found = [entry for entry in self.entries if entry.state in states]
		return sorted(found, key=lambda entry: entry.first.due or entry.first.closes or self.now, reverse=True)

	def notices(self, course: int | None = None) -> list[Notice]:
		found = [notice for notice in self.snapshot.notices if course in (None, notice.course)]
		return sorted(found, key=lambda notice: notice.posted, reverse=True)

	def meetings(self, course: int | None = None) -> list[Meeting]:
		"""Every class that meets on a day, the earliest first."""
		dated = [lesson for lesson in self.snapshot.lessons if lesson.day and course in (None, lesson.course)]
		found: list[Meeting] = []
		for lesson in sorted(dated, key=lambda one: (one.day, one.course, one.begins or time.min, one.week, one.lesson)):
			last = found[-1] if found else None
			if last and (last.course, last.day, last.planned, last.ends) == (
				lesson.course,
				lesson.day,
				lesson.planned,
				lesson.begins,
			):
				last.ends = lesson.ends
				last.slots.append((lesson.week, lesson.lesson))
			else:
				hours = lesson.begins, lesson.ends
				found.append(Meeting(lesson.course, lesson.day, *hours, lesson.planned, [(lesson.week, lesson.lesson)]))
		return sorted(found, key=lambda one: (one.day, one.begins or time.min))

	def beside(self, meeting: Meeting) -> list[Lesson]:
		"""The lessons that wait in the week of this day. They are named once, with its next class or with its last one.

		A class that was moved keeps its number and not its week.
		"""
		week = monday(meeting.day)
		same = [one for one in self.meetings(meeting.course) if monday(one.day) == week]
		coming = [one for one in same if not one.over(self.now)]
		if meeting != (coming[0] if coming else same[-1]):
			return []
		return [one for begins, one in self.waiting if one.course == meeting.course and begins == week]

	def anytime(self) -> dict[int, list[Lesson]]:
		"""By class, the lessons that wait in this week and stand beside no coming class, because it is over or there is none."""
		shown, found = {(one.course, monday(one.day)) for one in self.ahead()}, defaultdict(list)
		for week, lesson in self.waiting:
			if week == monday(self.today) and (lesson.course, week) not in shown:
				found[lesson.course].append(lesson)
		return dict(found)

	def has_lessons(self, course: int) -> bool:
		"""Whether e-Class holds lessons of this class to open. True also when that could not be read."""
		return any(task.course == course and not task.handed_in for task in self.snapshot.tasks) or any(
			(gap.course, gap.part) == (course, 'lessons') for gap in self.snapshot.gaps
		)

	def ahead(self) -> list[Meeting]:
		"""The classes of the next days. In a break, those of the next day with a class, however far away it is."""
		coming = [meeting for meeting in self.meetings() if not meeting.over(self.now)]
		until = self.today + timedelta(days=AHEAD_DAYS)
		return [one for one in coming if one.day < until] or [one for one in coming if one.day == coming[0].day]

	def dateless(self) -> dict[int, list[Lesson]]:
		"""By class, the lessons of those for which e-Class names no day at all."""
		found = {course.id: [] for course in self.snapshot.courses}
		for lesson in self.snapshot.lessons:
			found[lesson.course].append(lesson)
		unread = {gap.course for gap in self.snapshot.gaps if gap.part == 'timetable'}
		return {one: lessons for one, lessons in found.items() if one not in unread and not any(it.day for it in lessons)}

	def unforeseen(self) -> list[Course]:
		"""The semester classes that go on and can never come up in the days ahead. Without a word they would look like free days."""
		dateless = self.dateless()
		over = {one for one, lessons in dateless.items() if lessons and all(lesson.mark for lesson in lessons)}
		return [course for course in self.snapshot.courses if course.term and course.id in dateless.keys() - over]

	def attendance(self, only: Course | None = None) -> list[tuple[Course, list[Lesson]]]:
		"""The decided lessons by class, semester classes first.

		A semester class without a decided one is named too, and a programme when only that one is wanted.
		"""
		found = []
		for course in sorted(self.snapshot.courses, key=lambda course: not course.term):
			lessons = [lesson for lesson in self.snapshot.lessons if lesson.course == course.id]
			marked = [lesson for lesson in lessons if lesson.mark]
			if only in (None, course) and (marked or lessons and (course.term or only)):
				found.append((course, marked))
		return found


def stamp(moment: datetime | None, ends: bool = False) -> str | None:
	"""Korean time for the page, such as 2026-12-23T23:59."""
	return 'T'.join(map(str, clock(moment, ends))) if moment else None


def _entry(board: Board, entry: Entry) -> dict:
	task, ends = entry.first, entry.state is not Standing.LATER
	return {
		'state': entry.state,
		'course': board.names[task.course],
		'kind': task.kind,
		'place': task.place,
		'titles': [item.title for item in entry.tasks],
		'finished': entry.finished,
		'minutes': sum(item.minutes for item in entry.tasks),
		'attendance': task.attendance,
		'until': stamp(entry.until, ends),
		'days': days_left(entry.until, board.now, ends) if entry.until else None,
		'due': stamp(task.due or task.closes, ends=True),
		'link': task_link(task),
	}


def _named(lessons: list[Lesson]) -> list[dict]:
	return [{'slot': [one.week, one.lesson], 'name': one.name} for one in lessons]


def _meeting(board: Board, meeting: Meeting) -> dict:
	begins, ends = (f'{hour:%H:%M}' if hour else None for hour in (meeting.begins, meeting.ends))
	return {
		'course': board.names[meeting.course],
		'day': meeting.day.isoformat(),
		'begins': begins,
		'ends': ends,
		'planned': meeting.planned.isoformat() if meeting.planned else None,
		'slots': meeting.slots,
		'beside': _named(board.beside(meeting)),
		'link': f'{CANVAS}/courses/{meeting.course}',
	}


def ends_early(board: Board, inbox: Posts) -> bool:
	"""Whether new threads can stand on an older page that was not read. The newest one comes first."""
	return inbox.older and all(post.at is None or post.at >= board.since for post in inbox.posts)


def letters(board: Board, inbox: Posts | None) -> dict:
	"""The newest messages that the student has not read. None is an inbox that did not answer, which is not an empty one."""
	return {
		'gap': inbox is None or inbox.more or ends_early(board, inbox),
		'unread': [
			{
				'title': post.title,
				'people': [person.name for person in post.others],
				'course': board.names.get(post.course, ''),
				'text': post.text,
				'sent': stamp(post.at),
				'link': f'{CANVAS}/conversations',
			}
			for post in (inbox.posts if inbox else ())
			if post.unread and post.at and post.at >= board.since
		],
	}


def page(board: Board) -> dict:
	"""The overview as the card shows it. Undated, missed and old work is listed too, because silence would look like nothing."""
	open_now = board.soonest(Standing.NOW)
	late, missed = board.soonest(Standing.LATE), board.latest(Standing.LOST, Standing.MISSED)

	def lines(entries):
		return [_entry(board, entry) for entry in entries]

	return {
		'taken': stamp(board.snapshot.taken),
		'today': board.today.isoformat(),
		'classes': len(board.snapshot.courses),
		'closed': board.snapshot.closed,
		'now': lines(entry for entry in open_now if entry.until),
		'late': lines(entry for entry in late if not entry.old(board.now)),
		'missed': lines(entry for entry in missed if not entry.old(board.now)),
		'later': lines(board.soonest(Standing.LATER)),
		'ahead': [_meeting(board, meeting) for meeting in board.ahead()],
		'anytime': [
			{'course': board.names[course], 'lessons': _named(lessons), 'link': f'{CANVAS}/courses/{course}'}
			for course, lessons in board.anytime().items()
		],
		'unforeseen': [course.name for course in board.unforeseen()],
		'undated': lines(entry for entry in open_now if not entry.until),
		'old': lines(entry for entry in board.latest(Standing.LATE, Standing.LOST, Standing.MISSED) if entry.old(board.now)),
		'notices': [
			{
				'id': notice.id,
				'course': board.names[notice.course],
				'title': notice.title,
				'text': notice.text,
				'cut': notice.cut,
				'posted': stamp(notice.posted),
				'read': notice.read,
				'files': [file.name for file in notice.files if not file.picture],
				'pictures': notice.embedded + sum(file.picture for file in notice.files),
				'link': notice_link(notice),
			}
			for notice in board.notices()
		],
		'attendance': [
			{
				'course': course.name,
				'counts': {
					mark: sum(lesson.mark == mark for lesson in lessons) for mark in ('attended', 'late', 'absent', 'excused')
				},
				'lost': [
					{
						'week': lesson.week,
						'lesson': lesson.lesson,
						'mark': lesson.mark,
						'day': lesson.day.isoformat() if lesson.day else None,
					}
					for lesson in lessons
					if lesson.mark in ('late', 'absent')
				],
				'link': attendance_link(course),
			}
			for course, lessons in board.attendance()
		],
		'gaps': [{'course': board.names[gap.course], 'part': gap.part} for gap in board.snapshot.gaps],
	}
