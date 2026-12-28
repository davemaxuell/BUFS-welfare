"""What the assistant can look at, as lines of text. Each line names its class and what it is, so it can be cited alone."""

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal, NamedTuple

from pydantic import BaseModel, ConfigDict

from app.features.eclass.container.shapes import (
	Course,
	Depth,
	Details,
	Kind,
	Lesson,
	Notice,
	Part,
	Post,
	Posts,
	Rules,
	Snapshot,
	Task,
	Writing,
)
from app.tools.public_sites.syllabus import Syllabus, Week

from .board import (
	AHEAD_DAYS,
	CANVAS,
	Board,
	Entry,
	Meeting,
	Standing,
	attendance_link,
	clock,
	days_left,
	expected,
	notice_link,
	standing,
	task_link,
	until,
)
from .hiding import parted
from .words import HOW, WORDS

Room = Literal[
	'todo',
	'notices',
	'work',
	'lessons',
	'timetable',
	'attendance',
	'syllabus',
	'files',
	'boards',
	'scores',
	'messages',
	'guide',
]


class Place(BaseModel):
	"""One room of one class, by its number in the index. Number 0 is all classes together."""

	model_config = ConfigDict(extra='forbid', frozen=True)

	number: int
	room: Room


# The rooms that number 0 has. The others make sense for one class only.
SHARED = ('todo', 'notices', 'work', 'timetable', 'attendance', 'syllabus', 'files', 'scores', 'messages')
LINE = 400
# How many people of a thread its line names.
MOST_OTHERS = 3


class Needs(NamedTuple):
	"""What a room relies on. A part that did not arrive is told in the room, or its silence would look like nothing."""

	parts: tuple[Part, ...] = ()
	depths: tuple[Depth, ...] = ()
	# The details are read only for classes that have a task of this kind.
	only: Kind | None = None
	# What the room takes from the class page, by its word.
	page: str = ''


ROOMS: dict[Room, Needs] = {
	'todo': Needs(('lessons', 'work', 'timetable')),
	'notices': Needs(('notices',)),
	'work': Needs(('work',), ('quizzes',), only='quiz'),
	'lessons': Needs(('lessons',)),
	'timetable': Needs(('timetable',)),
	'attendance': Needs(('attendance',)),
	'syllabus': Needs(page='about_page'),
	'files': Needs(('notices', 'work', 'lessons'), ('files', 'folder', 'boards', 'discussions', 'feedback'), page='about_page'),
	'boards': Needs(depths=('boards', 'discussions')),
	'scores': Needs(('work',), ('weights', 'feedback'), page='sum'),
	'messages': Needs(),
	'guide': Needs(depths=('menus', 'pages', 'calendar', 'team'), page='professors'),
}
# Rooms that are written class by class, also for all classes together.
BY_CLASS = ('lessons', 'files', 'boards', 'scores', 'guide')
# Rooms that size themselves by their lines, once what they need was read.
DEEP = ('syllabus', 'files', 'boards', 'scores', 'messages', 'guide')
# The rooms whose files the file room lists, each file with the line it has there.
WITH_FILES = ('notices', 'work', 'lessons', 'syllabus', 'boards', 'scores')
# A link to a page of a class, as a student copies it from the browser. Korean words can follow it without a space.
LINKED = re.compile(
	r'https?://(?:canvas|eclass)\.bufs\.ac\.kr/courses/(\d{1,12})((?:/[A-Za-z0-9_-]{1,200}){0,3})(?:(?!https?://)[!-~])*',
	re.IGNORECASE,
)
# Where the quizzes and the discussions of a class have pages of their own.
PAGES = {'quiz': 'quizzes', 'discussion': 'discussion_topics'}


@dataclass(frozen=True, slots=True, repr=False)
class Lead:
	"""Something a line leads to, whose content is read only when the model asks for it by the number of the line."""

	kind: Literal['file', 'document', 'pictures', 'page', 'thread', 'older', 'replies', 'part']
	# What the container or the reader needs to find it. Never an address.
	key: tuple[int | str, ...]
	# What it is, for every line that is read from it.
	name: str
	source: str
	link: str


@dataclass(frozen=True, slots=True, repr=False)
class Row:
	text: str
	# The class and room it was read in, for the student.
	source: str
	link: str
	lead: Lead | None = None


@dataclass(frozen=True, slots=True, repr=False)
class Paper:
	"""What opening a lead gave. What could not be read is named, in the student's language."""

	rows: tuple[Row, ...]
	unread: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True, repr=False)
class CoursePlan:
	"""The school's course plan of one class, or why there is none."""

	# The link on e-Class that leads to it. None when the class has no such link.
	address: str | None = None
	plan: Syllabus | None = None
	# Whether there is or may be a plan that could not be read.
	lost: bool = False


@dataclass(repr=False)
class Stock:
	"""What was read on demand since the last reading of e-Class."""

	details: dict[int, Details] = field(default_factory=dict)
	plans: dict[int, CoursePlan] = field(default_factory=dict)
	# The newest threads. Older ones are opened like a file.
	inbox: Posts | None = None
	# The threads of the last weeks, for the card. They can go beyond the newest page.
	letters: Posts | None = None
	# What lines led to, so a follow-up does not fetch it again.
	opened: dict[tuple, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True, repr=False)
class Shelf:
	"""What one room showed in the space it was given. What it could not show is said, or an answer would look complete."""

	rows: tuple[Row, ...]
	# The parts that e-Class did not give and the texts that were cut, by name.
	unread: tuple[str, ...]
	# How many lines did not fit, and whether these are only parts of long texts, while every title is there.
	left: int = 0
	titled: bool = False
	# Texts whose beginning is shown, with the lead that opens the rest. Each is unread until that was opened.
	pending: tuple[tuple[str, tuple], ...] = ()


@dataclass(repr=False)
class Sheet:
	"""A room while it is written. Titles and everything that can be opened come before any long text."""

	heads: list[Row] = field(default_factory=list)
	texts: list[Row] = field(default_factory=list)
	unread: list[str] = field(default_factory=list)
	pending: list[tuple[str, tuple]] = field(default_factory=list)


def pieces(text: str) -> Iterable[str]:
	"""Paragraphs joined into citable lines."""
	held = ''
	for piece in (piece for line in text.split('\n') for piece in parted(line, LINE)):
		if held and len(held) + len(piece) > LINE:
			yield held
			held = ''
		held = f'{held} {piece}'.strip()
	if held:
		yield held


def fitted(rows: Sequence[Row], limit: int) -> tuple[list[Row], int]:
	"""The lines that fit, at least one, and how many do not."""
	kept, size = 0, 0
	for row in rows:
		size += len(row.text)
		if kept and size > limit:
			break
		kept += 1
	return list(rows[:kept]), len(rows) - kept


def listed(snapshot: Snapshot) -> list[Course]:
	"""The classes in the order of their numbers. Semester classes come first."""
	return sorted(snapshot.courses, key=lambda course: not course.term)


class Library:
	"""One reading of e-Class in the student's language, with what was read on demand since."""

	def __init__(self, board: Board, language: str, stock: Stock | None = None):
		self.board, self.language, self.words = board, language, WORDS[language]
		self.courses = listed(board.snapshot)
		self.stock = stock or Stock()

	def index(self) -> dict[str, str]:
		"""Each class by number with how much each room holds. 0 is all of them together. A room without a size is not read yet."""
		snapshot = self.board.snapshot

		def held(number: int, course: int | None) -> str:
			gaps = {gap.part for gap in snapshot.gaps if course in (None, gap.course)}
			tasks = [task for task in snapshot.tasks if course in (None, task.course)]
			sizes = {
				'todo': sum(course in (None, entry.first.course) for entry in self.board.entries),
				'notices': len(self.board.notices(course)),
				'work': sum(task.handed_in for task in tasks),
				'lessons': sum(not task.handed_in for task in tasks),
				'timetable': len(self.board.meetings(course)),
				'attendance': sum(bool(lesson.mark) and course in (None, lesson.course) for lesson in snapshot.lessons),
			}
			found = []
			for room, needs in ROOMS.items():
				place = Place(number=number, room=room)
				if not self.holds(place):
					continue
				if room in DEEP:
					sheet = self._sheet(place) if self.ready(place) else None
					found.append(f'{room} {len(sheet.heads) + len(sheet.texts)}' if sheet else room)
				else:
					found.append(f'{room} {sizes[room]}' + (' (not all read)' if gaps.intersection(needs.parts) else ''))
			return ', '.join(found)

		closed = f' ({self.words["closed"].format(snapshot.closed)})' if snapshot.closed else ''
		found = {'0': f'{self.words["all"]}: {held(0, None)}{closed}'}
		for number, course in enumerate(self.courses, 1):
			term = f' ({course.term})' if course.term else ''
			found[str(number)] = f'{course.name}{term}: {held(number, course.id)}'
		return found

	def refer(self, text: str) -> str:
		"""A link to a page of one of the student's classes, as the number of that class and the page. Other links stay."""
		numbers = {course.id: number for number, course in enumerate(self.courses, 1)}

		def named(found: re.Match[str]) -> str:
			course, page = int(found[1]), found[2].strip('/')
			if course not in numbers:
				return found[0]
			# A page below an item, such as assignments/501/submissions, belongs to that item.
			titles, item = self._titles(), '/'.join(page.split('/')[:2])
			title = titles.get((course, page)) or titles.get((course, item))
			return f'[e-Class: class {numbers[course]}{", " + page if page else ""}{": " + title if title else ""}]'

		return LINKED.sub(named, text)

	def _titles(self) -> dict[tuple[int, str], str]:
		"""The title of each single item by its class and the end of its address. An item can have several addresses."""
		snapshot = self.board.snapshot
		found = {(notice.course, f'discussion_topics/{notice.id}'): notice.title for notice in snapshot.notices}
		written = [(item.course, item) for item in (*snapshot.notices, *snapshot.tasks)]
		written += [(course.id, course.about) for course in snapshot.courses]
		for details in self.stock.details.values():
			found |= {(details.course, f'discussion_topics/{post.id}'): post.title for post in details.posts if post.id}
			# The address of a page that holds the student's name is left out, and then its path ends with the list of pages.
			paths = {page.path.split('/', 3)[3]: page.label for page in details.pages}
			found |= {(details.course, path): title for path, title in paths.items() if '/' in path}
			written += [(details.course, post) for post in (*details.posts, *details.feedback)]
		for task in snapshot.tasks:
			if task.item:
				found[task.course, f'modules/items/{task.item}'] = task.title
			if task.page and task.kind in PAGES:
				found[task.course, f'{PAGES[task.kind]}/{task.page}'] = task.title
			if task.handed_in and task.page != task.id:
				found[task.course, f'assignments/{task.id}'] = task.title
		files = [(course, file) for course, item in written for file in item.files]
		files += [(details.course, file) for details in self.stock.details.values() for file in details.stored]
		return found | {(course, f'files/{file.id}'): file.name for course, file in files}

	def holds(self, place: Place) -> bool:
		return place.room in SHARED if place.number == 0 else 0 < place.number <= len(self.courses)

	def course(self, place: Place) -> Course | None:
		return self.courses[place.number - 1] if place.number else None

	def among(self, place: Place) -> list[Course]:
		course = self.course(place)
		return [course] if course else self.courses

	def deep(self, place: Place) -> list[Course]:
		"""The classes whose details this room needs."""
		needs = ROOMS[place.room]
		if not needs.depths:
			return []
		tasks = self.board.snapshot.tasks
		return [
			course
			for course in self.among(place)
			if not needs.only or any(task.kind == needs.only and task.course == course.id for task in tasks)
		]

	def planned(self, place: Place) -> list[Course]:
		"""The classes whose course plan this room uses."""
		return self.among(place) if place.room in ('todo', 'syllabus') else []

	def ready(self, place: Place) -> bool:
		"""Whether everything the room needs beyond the overview was read."""
		stock = self.stock
		return (
			all(course.id in stock.details for course in self.deep(place))
			and (place.room != 'messages' or stock.inbox is not None)
			and all(course.id in stock.plans for course in self.planned(place))
		)

	def label(self, place: Place) -> str:
		course = self.course(place)
		return f'{course.name if course else self.words["all"]} · {self.words[place.room]}'

	def link(self, place: Place) -> str:
		course = self.course(place)
		return f'{CANVAS}/courses/{course.id}' if course else f'{CANVAS}/'

	def open(self, place: Place, limit: int) -> Shelf:
		"""The lines of one room. Every title and everything that can be opened is listed before any long text."""
		label, link = self.label(place), self.link(place)
		sheet = self._sheet(place)
		rows = [*sheet.heads, *sheet.texts] or [Row(f'{label}: {self.words["none"]}', label, link)]
		kept, left = fitted(rows, limit)
		if left:
			kept.append(Row(f'{label}: {self.words["more"].format(left)}', label, link))
		titled = bool(left) and len(rows) - left >= len(sheet.heads)
		return Shelf(tuple(kept), tuple(dict.fromkeys(sheet.unread)), left, titled, tuple(sheet.pending))

	def _sheet(self, place: Place) -> Sheet:
		sheet, course = Sheet(), self.course(place)
		self._gaps(place, sheet)
		for one in self.courses if course is None and place.room in BY_CLASS else [course]:
			getattr(self, f'_{place.room}')(one, sheet)
		return sheet

	def _gaps(self, place: Place, sheet: Sheet):
		words, needs, course = self.words, ROOMS[place.room], self.course(place)
		label, link = self.label(place), self.link(place)

		def gap(name: str, why: str = 'gap'):
			sheet.heads.append(Row(f'{name}: {words[why]}', label, link))
			sheet.unread.append(name)

		for missing in self.board.snapshot.gaps:
			if missing.part in needs.parts and (course is None or missing.course == course.id):
				gap(f'{self.board.names[missing.course]} · {words[missing.part]}')
		among = self.among(place)
		if lacking := [one.name for one in among if needs.page and not one.described]:
			# When the whole list failed, one line says so for all classes.
			for name in [words['all']] if len(lacking) == len(among) > 1 else lacking:
				gap(f'{name} · {words[needs.page]}')
		for one in self.deep(place):
			details = self.stock.details.get(one.id)
			if details is None:
				gap(f'{one.name} · {", ".join(words[depth] for depth in needs.depths)}')
				continue
			for depth in needs.depths:
				if depth in details.unread:
					gap(f'{one.name} · {words[depth]}', 'partial')
				elif depth in details.closed:
					sheet.heads.append(Row(f'{one.name} · {words[depth]}: {words["shut"]}', label, link))
		if place.room == 'messages' and self.stock.inbox is None:
			gap(label)
		plans = self.stock.plans
		lacking = [one.name for one in self.planned(place) if one.id not in plans or plans[one.id].lost]
		for name in [words['all']] if len(lacking) == len(among) > 1 else lacking:
			gap(f'{name} · {words["plan"]}')

	def day(self, value: date) -> str:
		if self.language == 'ko':
			return f'{value.year}년 {value.month}월 {value.day}일({self.words["days_names"][value.weekday()]})'
		return f'{self.words["days_names"].split()[value.weekday()]} {value.day} {value:%b %Y}'

	def moment(self, value: datetime, ends: bool = False) -> str:
		day, time = clock(value, ends)
		return f'{self.day(day)} {time}'

	def _source(self, course: int, room: str) -> str:
		return f'{self.board.names[course]} · {self.words[room]}'

	def _left(self, value: datetime) -> str:
		days = days_left(value, self.board.now, ends=True)
		return self.words[('today', 'tomorrow')[days]] if days < 2 else self.words['days'].format(days)

	def _due(self, value: datetime) -> str:
		"""When something is due, or how long it has been over. Without that, work of two years ago reads like yesterday's."""
		words, said = self.words, self.moment(value, ends=True)
		if value >= self.board.now:
			return words['due'].format(said)
		days = -days_left(value, self.board.now, ends=True)
		return words['ended_ago'].format(said, days) if days else words['ended'].format(said)

	def _dates(self, task: Task, state: Standing) -> list[str]:
		words, due, end = self.words, task.due or task.closes, until(task, state)
		if state is Standing.LATER:
			opens = [words['opens'].format(self.moment(task.opens))]
			return opens + [self._due(due)] if due else opens
		if not due:
			return [words['undated']]
		dated = [self._due(due)]
		if state is Standing.NOW:
			return [*dated, self._left(due)]
		if state is not Standing.LATE:
			return dated
		still = 'late_until' if task.attendance else 'accepted_until' if task.handed_in else 'open_until'
		return [
			*dated,
			words[still].format(self.moment(end, ends=True)) if end else words['accepted' if task.handed_in else 'open'],
		]

	def _mark(self, mark: str) -> str:
		return self.words['late_mark' if mark == 'late' else mark]

	def _task(self, task: Task) -> str:
		words, state = self.words, standing(task, self.board.now)
		facts = [self.board.names[task.course], words[task.kind], task.place, task.title]
		due = task.due or task.closes
		if task.done or state is Standing.LATER or expected(task, self.board.now):
			facts += [words[state], *self._dates(task, state)]
		elif due:
			# A paper exam or a check-in that is over. Whether it was done is not known, so only its date is told.
			facts.append(self._due(due))
		if task.minutes:
			facts.append(words['minutes'].format(task.minutes))
		if task.mark:
			late = task.done and task.mark in ('late', 'absent') and task.kind != 'session'
			facts.append(words['watched_late' if late else 'marked'].format(self._mark(task.mark)))
		if task.submitted:
			facts.append(words['submitted'].format(self.moment(task.submitted)))
		if task.sent:
			facts.append(words['sent'].format(', '.join(task.sent)))
		if task.score:
			facts.append(words['score'].format(task.score))
		elif task.terms.points:
			facts.append(words['worth'].format(task.terms.points))
		if how := [HOW[self.language][code] for code in task.how if code in HOW[self.language]]:
			facts.append(words['how'].format(', '.join(how)))
		if task.terms.endings:
			facts.append(words['endings'].format(', '.join(task.terms.endings)))
		if task.terms.tries:
			facts.append(words['tries'].format(task.terms.tries, task.terms.tried))
		if task.terms.group:
			facts.append(words['in_group'])
		return ' · '.join(filter(None, [*facts, self._embedded(task)]))

	def _entry(self, entry: Entry) -> str:
		task, words = entry.first, self.words
		if len(entry.tasks) == 1 and not entry.finished:
			return self._task(task)
		minutes = sum(item.minutes for item in entry.tasks)
		facts = [
			self.board.names[task.course],
			words[task.kind],
			task.place,
			', '.join(item.title for item in entry.tasks),
			words['finished'].format(entry.finished + len(entry.tasks), entry.finished),
			words[entry.state],
			*self._dates(task, entry.state),
			words['minutes'].format(minutes) if minutes else '',
		]
		return ' · '.join(filter(None, facts))

	def _todo(self, course: Course | None, sheet: Sheet):
		board = self.board

		def among(entries):
			return [entry for entry in entries if course is None or entry.first.course == course.id]

		open_now, late = among(board.soonest(Standing.NOW)), among(board.soonest(Standing.LATE))
		later, missed = among(board.soonest(Standing.LATER)), among(board.latest(Standing.LOST, Standing.MISSED))
		ahead = [meeting for meeting in board.ahead() if course is None or meeting.course == course.id]
		anytime = [(one, lessons) for one, lessons in board.anytime().items() if course is None or one == course.id]
		label = f'{course.name if course else self.words["all"]} · {self.words["todo"]}'
		totals = self.words['totals'].format(
			now=sum(bool(entry.until) for entry in open_now),
			undated=sum(not entry.until for entry in open_now),
			late=len(late),
			missed=len(missed),
			later=len(later),
			ahead=len(ahead),
		)
		sheet.heads.append(Row(f'{label}: {totals}', label, f'{CANVAS}/courses/{course.id}' if course else f'{CANVAS}/'))
		sheet.heads += map(self._meeting, ahead)
		sheet.heads += [
			self._row(self._source(one, 'timetable'), f'{CANVAS}/courses/{one}', *self._waiting('anytime', one, lessons))
			for one, lessons in anytime
		]
		sheet.heads += [self._dateless(one) for one in board.unforeseen() if course in (None, one)]

		def listed(entries):
			return [Row(self._entry(one), self._source(one.first.course, 'todo'), task_link(one.first)) for one in entries]

		# The plans come last, because they are long and have a room of their own.
		sheet.heads += [*listed([*open_now, *late, *later, *missed]), *self._weeks(course, self._near)]

	def _waiting(self, word: str, course: int, lessons: list[Lesson]) -> list[str]:
		"""What to do in a week beside coming to class."""
		words = self.words
		if not lessons:
			return []
		told = [f'{words["slot"].format(one.week, one.lesson)} {one.name}'.strip() for one in lessons]
		return [words[word].format(', '.join(told)), '' if self.board.has_lessons(course) else words['no_videos']]

	def _dateless(self, course: Course) -> Row:
		"""That nobody can tell from e-Class when this class meets."""
		told = self.words['dateless'].format(len(self.board.dateless()[course.id]))
		return self._row(self._source(course.id, 'timetable'), f'{CANVAS}/courses/{course.id}', told)

	def _meeting(self, meeting: Meeting) -> Row:
		"""One class on one day."""
		words, source = self.words, self._source(meeting.course, 'timetable')
		begins, ends = (f'{hour:%H:%M}' if hour else '' for hour in (meeting.begins, meeting.ends))
		hours, days = words['hours'].format(begins, ends) if ends else begins, (meeting.day - self.board.today).days
		if meeting.over(self.board.now):
			when = words['over']
		else:
			when = words['in_days'].format(days) if days > 1 else words[('this_day', 'next_day')[days]]
		facts = [
			f'{self.day(meeting.day)} {hours}'.strip(),
			when,
			', '.join(words['slot'].format(*slot) for slot in meeting.slots),
			words['moved'].format(self.day(meeting.planned)) if meeting.planned else '',
			*self._waiting('beside', meeting.course, self.board.beside(meeting)),
		]
		return self._row(source, f'{CANVAS}/courses/{meeting.course}', *facts)

	def _timetable(self, course: Course | None, sheet: Sheet):
		"""The days still to come, the earliest first, and then the ones that are over, the latest first."""
		board = self.board
		meetings, first = board.meetings(course.id if course else None), len(sheet.heads)
		coming, over = ([one for one in meetings if one.over(board.now) == past] for past in (False, True))
		sheet.heads += map(self._meeting, [*coming, *reversed(over)])
		self._counted(sheet, first, course, 'timetable', len(meetings))
		dateless = board.dateless()
		for one in [course] if course else self.courses:
			if one.id in dateless:
				# A programme outside the semesters has no timetable. That is worth a line only when it is asked for.
				if one.term or course and dateless[one.id]:
					sheet.heads.append(self._dateless(one))
				continue
			floating = sum(lesson.course == one.id and not lesson.day and not lesson.mark for lesson in board.snapshot.lessons)
			if floating:
				source = self._source(one.id, 'timetable')
				sheet.heads.append(self._row(source, f'{CANVAS}/courses/{one.id}', self.words['floating'].format(floating)))

	def _row(self, source: str, link: str, *facts: str, lead: Lead | None = None) -> Row:
		return Row(' · '.join(filter(None, [source, *facts])), source, link, lead)

	def written(
		self, sheet: Sheet, writing: Writing, source: str, link: str, name: str, what: str = '', rest: Lead | None = None
	):
		"""The files and the words of one text. Each file has a line of its own, which can be opened by its number.

		rest is the lead that opens the whole of a text whose beginning this is. Its line says so.
		"""
		words = self.words
		for file in writing.files:
			held = f'{name} · {words["picture" if file.picture else "attached"].format(file.name)}'
			sheet.heads.append(self._row(source, link, held, lead=Lead('file', (file.id,), held, source, link)))
		start = ' · '.join(filter(None, [source, name, what]))
		sheet.texts += [Row(f'{start}: {piece}', source, link) for piece in pieces(writing.text)]
		if writing.cut and rest:
			sheet.pending.append((f'{source} · {name}', (rest.kind, *rest.key)))
		elif writing.cut:
			sheet.texts.append(Row(f'{source} · {name}: {words["cut"]}', source, link))
			sheet.unread.append(f'{source} · {name}')

	def _embedded(self, writing: Writing) -> str:
		return self.words['embedded'].format(writing.embedded) if writing.embedded else ''

	def post(self, sheet: Sheet, post: Post, source: str, link: str, under: str = '', lead: Lead | None = None):
		"""One thing a person wrote: a line that says who, when and what follows, a line for each file, and the words."""
		words = self.words
		name = under or ' · '.join(
			filter(None, [words['feedback_on' if post.kind == 'feedback' else post.kind], post.place, post.title])
		)
		by = '' if post.secret else self._person(post.by, post.staff)
		others = [self._person(person.name, person.staff) for person in post.others]
		between = ''
		# Who a thread is with, unless that is who wrote its last message.
		if others and others != [by]:
			shown, rest = ', '.join(others[:MOST_OTHERS]), len(others) - MOST_OTHERS
			between = words['with_more'].format(shown, rest) if rest > 0 else words['with'].format(shown)
		when = ''
		if post.at:
			when = self.day(clock(post.at)[0]) if post.whole_day else self.moment(post.at)
		if post.at and post.until and post.until != post.at:
			when = words['from_to'].format(when, self.moment(post.until, ends=True))
		if when and post.kind == 'page':
			when = words['changed'].format(when)
		follows = (
			'earlier' if post.kind == 'message' else 'own_first' if post.own_first else 'answers' if lead else 'answers_there'
		)
		# Only a thread holds the rest of its message. The answers to a post do not hold the rest of the post.
		rest = lead if lead and lead.kind == 'thread' else None
		more = [
			words['secret'] if post.secret else '',
			words['unread'] if post.unread else '',
			words['score'].format(post.score) if post.score else '',
			words[follows].format(post.replies) if post.replies else '',
			words['locked'] if post.locked else '',
			words['attached_there'].format(post.attached) if post.attached else '',
			self._embedded(post),
			words['preview'] if post.cut and rest else '',
		]
		# Who wrote it and when stands before its words too, so a line of its own is only for what the words do not say.
		if lead or any(more) or not post.text:
			said = [between, words['by'].format(by) if by else '', when, *more]
			sheet.heads.append(self._row(source, link, name, *said, lead=lead))
		self.written(sheet, post, source, link, name, ' · '.join(filter(None, [between, by, when])), rest)

	def _person(self, name: str, staff: bool) -> str:
		return self.words['staff'].format(name) if name and staff else name

	def _notices(self, course: Course | None, sheet: Sheet):
		for notice in self.board.notices(course.id if course else None):
			source, link = self._source(notice.course, 'notices'), notice_link(notice)
			sheet.heads.append(Row(self.headline(notice), source, link))
			self.written(sheet, notice, source, link, notice.title, self.words['says'])

	def headline(self, notice: Notice) -> str:
		words = self.words
		facts = [
			self.board.names[notice.course],
			words['notices'],
			notice.title,
			words['posted'].format(self.day(clock(notice.posted)[0])),
		]
		if notice.files:
			facts.append(words['with_files'].format(', '.join(file.name for file in notice.files)))
		return ' · '.join(filter(None, [*facts, self._embedded(notice)]))

	def _work(self, course: Course | None, sheet: Sheet):
		tasks = [task for task in self.board.snapshot.tasks if task.handed_in and (course is None or task.course == course.id)]
		first = len(sheet.heads)
		for task in sorted(tasks, key=lambda task: task.due or task.closes or self.board.now, reverse=True):
			source, link = self._source(task.course, 'work'), task_link(task)
			sheet.heads.append(Row(self._task(task), source, link))
			self.written(sheet, task, source, link, task.title, self.words['describes'])
			self.written(sheet, task.terms.table, source, link, task.title, self.words['table'])
		self._counted(sheet, first, course, 'work', len(tasks))
		for one in self.deep(Place(number=self.courses.index(course) + 1 if course else 0, room='work')):
			details, source = self.stock.details.get(one.id), self._source(one.id, 'work')
			for rules in details.quizzes if details else ():
				self._rules(sheet, rules, source, f'{CANVAS}/courses/{one.id}/quizzes')

	def _rules(self, sheet: Sheet, rules: Rules, source: str, link: str):
		words = self.words
		facts = [
			words['no_limit'] if rules.minutes is None else words['limit'].format(rules.minutes),
			words['any_attempts'] if rules.attempts is None else words['attempts'].format(rules.attempts),
			words['questions'].format(rules.questions) if rules.questions else '',
			*(words[key] for key in ('one_by_one', 'no_way_back', 'needs_code') if getattr(rules, key)),
			self._embedded(rules),
		]
		name = f'{words["quiz"]} {rules.title}'
		sheet.heads.append(self._row(source, link, name, f'{words["rules"]}: {", ".join(filter(None, facts))}'))
		self.written(sheet, rules, source, link, name, words['describes'])

	def _lessons(self, course: Course, sheet: Sheet):
		tasks = [task for task in self.board.snapshot.tasks if not task.handed_in and task.course == course.id]
		first = len(sheet.heads)
		for task in tasks:
			source, link = self._source(task.course, 'lessons'), task_link(task)
			lead = self._leaf(task.course, task.page, task.title, source, link) if task.kind == 'page' else None
			sheet.heads.append(Row(self._task(task), source, link, lead))
			if task.content:
				held = ' · '.join(filter(None, [task.place, self.words['handout'].format(task.title)]))
				sheet.heads.append(self._row(source, link, held, lead=Lead('document', (task.content,), held, source, link)))
			self.written(sheet, task, source, link, task.title, self.words['describes'])
		self._counted(sheet, first, course, 'lessons', len(tasks))

	def _leaf(self, course: int, number: int, title: str, source: str, link: str) -> Lead:
		"""A page that a professor wrote. Its line gives the title, and the text is read when the model opens it."""
		return Lead('page', (course, number), f'{self.words["page"]} {title}', source, link)

	def _counted(self, sheet: Sheet, first: int, course: Course | None, room: str, count: int, said: str = 'count'):
		"""Counting is done here, never by the model."""
		if count:
			label = f'{course.name if course else self.words["all"]} · {self.words[room]}'
			sheet.heads.insert(first, Row(f'{label}: {self.words[said].format(count)}', label, sheet.heads[first].link))

	def _attendance(self, course: Course | None, sheet: Sheet):
		words, found = self.words, self.board.attendance(course)
		if found and not course:
			missed = sum(any(lesson.mark in ('late', 'absent') for lesson in lessons) for _, lessons in found)
			label, marked = f'{words["all"]} · {words["attendance"]}', sum(bool(lessons) for _, lessons in found)
			sheet.heads.append(Row(f'{label}: {words["marked_classes"].format(marked, missed)}', label, f'{CANVAS}/'))
		for listed, lessons in found:
			source, link = self._source(listed.id, 'attendance'), attendance_link(listed)
			counts = {mark: sum(lesson.mark == mark for lesson in lessons) for mark in ('attended', 'late', 'absent', 'excused')}
			whole = sum(lesson.course == listed.id for lesson in self.board.snapshot.lessons)
			told = words['marks'].format(**counts, lessons=whole, open=whole - len(lessons))
			sheet.heads.append(Row(f'{source}: {told}', source, link))
			for lesson in lessons:
				if lesson.mark in ('late', 'absent'):
					slot = self.words['slot'].format(lesson.week, lesson.lesson)
					sheet.heads.append(
						self._row(source, link, slot, self.day(lesson.day) if lesson.day else '', self._mark(lesson.mark))
					)

	def _near(self, week: Week) -> bool:
		"""This week and the next one."""
		today = self.board.today
		return week.last >= today and week.first <= today + timedelta(days=AHEAD_DAYS)

	def _planned(self, course: Course, plan: Syllabus, lines: Iterable[str]) -> list[Row]:
		start, source = f'{course.name} · {self.words["plan"]}', self._source(course.id, 'syllabus')
		return [Row(f'{start} · {line}', source, plan.url) for line in lines]

	def _weeks(self, course: Course | None, wanted: Callable[[Week], bool]) -> list[Row]:
		"""The weeks of the course plans that are wanted, the earliest first."""
		found = []
		for one in [course] if course else self.courses:
			if (held := self.stock.plans.get(one.id)) and held.plan:
				found += [(week.first, self._planned(one, held.plan, week.lines)) for week in held.plan.weeks if wanted(week)]
		return [row for _, rows in sorted(found, key=lambda week: week[0]) for row in rows]

	def outlook(self) -> dict:
		"""For the page: what the course plans say for this week and the next one, and the classes whose plan was not read."""
		plans = [(course, self.stock.plans.get(course.id)) for course in self.courses]
		return {
			'weeks': [
				{
					'course': course.name,
					'first': week.first.isoformat(),
					'said': week.said,
					'event': week.event,
					'link': held.plan.url,
				}
				for course, held in plans
				if held and held.plan
				for week in held.plan.weeks
				if self._near(week)
			],
			'lost': [course.name for course, held in plans if held is None or held.lost],
		}

	def passages(self, course: Course) -> list[tuple[str, str]]:
		"""What was planned for this class, from this week on. Each passage comes with the week it stands in, if it is one."""
		held = self.stock.plans.get(course.id)
		found = [('', piece) for piece in pieces(course.about.text)]
		if held and held.plan:
			weekly = {line for week in held.plan.weeks for line in week.lines}
			found += [('', line) for line in held.plan.lines if line not in weekly]
			ahead = [week for week in held.plan.weeks if week.last >= self.board.today]
			found += [(f'{week.name} ({week.first}~{week.last})', week.text) for week in ahead]
		return found

	def _syllabus(self, course: Course | None, sheet: Sheet):
		words = self.words
		if course is None:
			# What can be compared between classes. The rest of each plan stands in the room of its class.
			for one in self.courses:
				if (held := self.stock.plans.get(one.id)) and held.plan:
					sheet.heads += self._planned(one, held.plan, held.plan.grading)
			sheet.heads += self._weeks(None, self._near)
			for past in (False, True):
				sheet.heads += self._weeks(
					None, lambda week: week.event and not self._near(week) and (week.last < self.board.today) == past
				)
			if sheet.heads:
				label = f'{words["all"]} · {words["syllabus"]}'
				sheet.heads.append(Row(f'{label}: {words["other_weeks"]}', label, f'{CANVAS}/'))
			return
		source, link = self._source(course.id, 'syllabus'), f'{CANVAS}/courses/{course.id}/assignments/syllabus'
		held = self.stock.plans.get(course.id)
		if held and held.plan:
			sheet.heads.append(Row(f'{course.name} · {words["plan"]}: {held.plan.title}', source, held.plan.url))
			sheet.texts += self._planned(course, held.plan, held.plan.lines)
		elif held and not held.lost:
			sheet.heads.append(self._row(source, link, words['no_plan']))
		if embedded := self._embedded(course.about):
			sheet.heads.append(self._row(source, link, words['about_page'], embedded))
		self.written(sheet, course.about, source, link, words['about_page'], words['about_text'])

	def _files(self, course: Course, sheet: Sheet):
		words, source, home = self.words, self._source(course.id, 'files'), f'{CANVAS}/courses/{course.id}'
		details, first = self.stock.details.get(course.id), len(sheet.heads)
		for material in details.materials if details else ():
			held = ' · '.join(filter(None, [words['material'].format(material.name), material.about]))
			if material.content:
				lead = Lead('document', (material.content,), held, source, f'{home}/external_tools/3')
				sheet.heads.append(self._row(source, lead.link, held, lead=lead))
			else:
				sheet.heads.append(self._row(source, f'{home}/external_tools/3', held, words['cannot_open']))
		number = self.courses.index(course) + 1
		for room in WITH_FILES:
			heads = self._sheet(Place(number=number, room=room)).heads
			sheet.heads += [row for row in heads if row.lead and row.lead.kind in ('file', 'document')]
		# The menu 파일 also holds the files that hang on a notice or an assignment.
		known = {row.lead.key for row in sheet.heads[first:] if row.lead and row.lead.kind == 'file'}
		for file in details.stored if details else ():
			if (file.id,) not in known:
				link = f'{home}/files'
				held = words['stored'].format(file.name)
				added = words['added'].format(self.day(clock(file.at)[0])) if file.at else ''
				sheet.heads.append(self._row(source, link, held, added, lead=Lead('file', (file.id,), held, source, link)))
		self._counted(sheet, first, course, 'files', len(sheet.heads) - first)

	def _boards(self, course: Course, sheet: Sheet):
		details, source, home = (
			self.stock.details.get(course.id),
			self._source(course.id, 'boards'),
			f'{CANVAS}/courses/{course.id}',
		)
		for post in details.posts if details else ():
			if post.kind == 'event':
				continue
			lead, link = None, home
			if post.kind == 'discussion' and post.id:
				link = f'{home}/discussion_topics/{post.id}'
				if post.replies and not post.own_first:
					name = ' · '.join(filter(None, [self.words['discussion'], post.title, self.words['answers_of']]))
					lead = Lead('replies', (course.id, post.id), name, source, link)
			self.post(sheet, post, source, link, lead=lead)

	def _scores(self, course: Course, sheet: Sheet):
		words, source, link = self.words, self._source(course.id, 'scores'), f'{CANVAS}/courses/{course.id}/grades'
		details = self.stock.details.get(course.id) or Details(course=course.id)
		if course.total:
			sheet.heads.append(self._row(source, link, words['total'].format(course.total)))
		sheet.heads += [
			self._row(source, link, words['weight'].format(weight.name, weight.percent)) for weight in details.weights
		]
		averages = {average.task: average for average in details.averages}
		for task in self.board.snapshot.tasks:
			average = averages.get(task.id)
			if task.course == course.id and task.handed_in and (task.score or average):
				facts = [
					f'{words[task.kind]} {task.title}',
					words['score'].format(task.score) if task.score else '',
					words['average'].format(average.mean, average.low, average.high) if average else '',
				]
				sheet.heads.append(self._row(source, task_link(task), *facts))
		for post in details.feedback:
			self.post(sheet, post, source, link)

	def _messages(self, course: Course | None, sheet: Sheet):
		"""The newest page of the inbox."""
		if found := self.stock.inbox:
			posts, first = [post for post in found.posts if course is None or post.course == course.id], len(sheet.heads)
			for post in posts:
				self.thread(sheet, post)
			self._counted(sheet, first, course, 'messages', len(posts), 'newest' if found.older else 'count')
			self.earlier(sheet, found, 2, course)

	def thread(self, sheet: Sheet, post: Post):
		"""One thread of the inbox, with the beginning of its last message."""
		words, link = self.words, f'{CANVAS}/conversations'
		source = self._source(post.course, 'messages') if post.course in self.board.names else words['messages']
		name = post.title or words['message']
		self.post(sheet, post, source, link, name, Lead('thread', (post.id,), name, source, link) if post.id else None)

	def earlier(self, sheet: Sheet, found: Posts, page: int, course: Course | None = None):
		"""What the pages before this one do not hold: a line that leads to the older threads, and one for what was not read."""
		words, link = self.words, f'{CANVAS}/conversations'
		if found.older:
			last = min((post.at for post in found.posts if post.at), default=self.board.now)
			# It holds the messages of every class, whichever room leads there.
			name, source = words['older'].format(self.day(clock(last)[0])), words['messages']
			sheet.heads.append(self._row(source, link, name, lead=Lead('older', (page,), name, source, link)))
		if found.more:
			label = f'{course.name if course else words["all"]} · {words["messages"]}'
			sheet.heads.append(Row(f'{label}: {words["partial"]}', label, link))
			sheet.unread.append(label)

	def by_class(self, posts: Iterable[Post]) -> list[tuple[str, list[Post]]]:
		"""Threads sorted by class, also by one of an earlier semester, each with its name, how many there are and from when."""
		words, classes = self.words, {}
		for post in posts:
			classes.setdefault((post.course, post.place), []).append(post)
		found = []
		for (_, place), held in classes.items():
			days = sorted(clock(post.at)[0] for post in held if post.at)
			span = words['from_to'].format(self.day(days[0]), self.day(days[-1])) if days else ''
			unread = sum(post.unread for post in held)
			facts = [
				place or words['no_class'],
				words['count'].format(len(held)),
				span,
				unread and words['still_unread'].format(unread),
			]
			found.append((' · '.join(filter(None, facts)), held))
		return found

	def _guide(self, course: Course, sheet: Sheet):
		words, source, home = self.words, self._source(course.id, 'guide'), f'{CANVAS}/courses/{course.id}'
		details = self.stock.details.get(course.id) or Details(course=course.id)
		if course.teachers:
			sheet.heads.append(self._row(source, home, words['teachers'].format(', '.join(course.teachers))))
		sheet.heads += [self._row(source, CANVAS + menu.path, words['menu'].format(menu.label)) for menu in details.menus]
		for page in details.pages:
			link = CANVAS + page.path
			lead = self._leaf(course.id, page.id, page.label, source, link) if page.id else None
			held = [f'{words["page"]} {page.label}', '' if lead else words['page_locked']]
			sheet.heads.append(self._row(source, link, *held, lead=lead))
		for team in details.teams:
			members = words['members'].format(', '.join(team.members)) if team.members else ''
			sheet.heads.append(self._row(source, f'{home}/groups', words['my_team'].format(team.name), members))
		for post in details.posts:
			if post.kind == 'event':
				self.post(sheet, post, source, f'{CANVAS}/calendar')
