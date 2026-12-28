"""What may leave the private e-Class container. Checked on both sides, and never the student's name, number or login."""

from datetime import date, datetime, time
from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, Base64UrlBytes, BaseModel, ConfigDict, Field, StringConstraints, model_validator

# One page of a long notice. The student can always open the original.
MAX_TEXT = 6000
# The text of a page that a professor wrote. It is read alone, so it can be longer.
MAX_PAGE = 60_000
# The largest file that is read, in bytes.
MAX_FILE = 20_000_000

Id = Annotated[int, Field(gt=0, strict=True)]
Count = Annotated[int, Field(ge=0, strict=True)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
# A label that can be missing.
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]
Text = Annotated[str, StringConstraints(max_length=MAX_TEXT)]
Code = Annotated[str, StringConstraints(pattern=r'^[a-z_]{1,40}$')]
Points = Annotated[str, StringConstraints(max_length=40)]
# How the university's video server names one document. Whoever has the name can read the document without signing in.
ContentId = Annotated[str, StringConstraints(pattern=r'^[0-9A-Za-z_-]{6,64}$')]
Path = Annotated[str, StringConstraints(pattern=r'^/courses/[0-9]+(/[A-Za-z0-9_%.~-]{1,600}){0,2}$')]

# Submission types that leave nothing to hand in on e-Class. It cannot tell whether such work was done.
OFFLINE = frozenset(('none', 'not_graded', 'on_paper'))

# The parts of a class that are read for the overview.
Part = Literal['lessons', 'work', 'notices', 'attendance', 'timetable']
# The parts of a class that are read only when a question needs them.
Depth = Literal[
	'menus', 'files', 'folder', 'boards', 'discussions', 'pages', 'calendar', 'team', 'weights', 'feedback', 'quizzes'
]
# session is a check-in during a class that meets, so nobody can do it later. lesson is any item e-Class adds in future.
Kind = Literal['video', 'live', 'file', 'session', 'page', 'lesson', 'assignment', 'quiz', 'discussion']
Mark = Literal['attended', 'late', 'absent', 'excused']


class Fact(BaseModel):
	model_config = ConfigDict(extra='forbid', frozen=True)


class File(Fact):
	"""Something attached to a text or shown in it. The container keeps its address, so the server can only name the number."""

	id: Id
	name: Label
	picture: bool = False


class Writing(Fact):
	"""Words that somebody put on e-Class, with the files that belong to them."""

	text: Text = ''
	# Whether the text goes on after that.
	cut: bool = False
	files: tuple[File, ...] = ()
	# Embedded pages, videos and pictures from other sites are only counted. What they say is not in the text.
	embedded: Count = 0


class Course(Fact):
	id: Id
	name: Label
	# Empty for training and programmes outside a semester. e-Class leaves those out of its own to-do list.
	term: Annotated[str, StringConstraints(max_length=60)] = ''
	teachers: tuple[Label, ...] = ()
	# The page 수업 계획서 of the class. It usually holds a link to the school's own course plan.
	about: Writing = Writing()
	# What e-Class has worked out from the scores entered so far, such as 87.5%. It is not the grade of the semester.
	total: Points = ''
	# Whether teachers, about and total could be read. The overview does not need them.
	described: bool = True


class Terms(Fact):
	"""What an assignment asks for, beside its text and its dates."""

	# The most points it can give.
	points: Points = ''
	# The endings of the files that it takes, such as pdf. Empty when it takes any.
	endings: tuple[Annotated[str, StringConstraints(pattern=r'^[0-9a-z]{1,10}$')], ...] = ()
	# How often it can be handed in, and how often it was. The first is empty when e-Class sets no limit.
	tries: Count | None = None
	tried: Count = 0
	# Whether a group hands it in together.
	group: bool = False
	# The grading table, with a line for each thing that is judged.
	table: Writing = Writing()


class Task(Writing):
	"""Something to watch, read, hand in or attend, with the dates e-Class itself uses."""

	course: Id
	id: Id
	kind: Kind
	title: Label
	# Where it sits in the class, such as 3주차 · 1차시.
	place: Annotated[str, StringConstraints(max_length=120)] = ''
	opens: AwareDatetime | None = None
	due: AwareDatetime | None = None
	# The last moment a video still counts as late.
	late: AwareDatetime | None = None
	closes: AwareDatetime | None = None
	# Whether not doing it is recorded as an absence.
	attendance: bool = False
	done: bool = False
	mark: Mark | None = None
	minutes: Annotated[int, Field(ge=0, le=6000)] = 0
	submitted: AwareDatetime | None = None
	# The names of the files that the student handed in.
	sent: tuple[Label, ...] = ()
	score: Points = ''
	# How it is handed in, in the site's own codes, such as online_upload.
	how: tuple[Code, ...] = ()
	terms: Terms = Terms()
	# The lesson page that holds it, when it has one.
	item: Id | None = None
	# The number of the quiz, the discussion or the page itself. An assignment that belongs to it has another one.
	page: Id | None = None
	# Only for a document. A video is never opened.
	content: ContentId | None = None

	@property
	def handed_in(self) -> bool:
		return self.kind in ('assignment', 'quiz', 'discussion')

	@property
	def offline(self) -> bool:
		return bool(self.how) and OFFLINE.issuperset(self.how)


class Notice(Writing):
	course: Id
	id: Id
	title: Label
	posted: AwareDatetime
	read: bool = False


class Lesson(Fact):
	"""One 차시 as the attendance record counts it. It can hold several videos, or a class that meets on a date."""

	course: Id
	week: Annotated[int, Field(ge=0, le=60)]
	lesson: Annotated[int, Field(ge=0, le=60)]
	# Empty until e-Class decides it.
	mark: Mark | None = None
	# When the class meets, in Korean time. Empty for a lesson that is watched online in its week.
	day: date | None = None
	begins: time | None = None
	ends: time | None = None
	# The day it was planned for, when it was moved to another one.
	planned: date | None = None
	# What e-Class calls a lesson that has no day, such as 온라인 강좌 1.
	name: Short = ''


class Gap(Fact):
	"""A part that could not be read, or not all of it. The overview says so, because silence would look like nothing is due."""

	course: Id
	part: Part


class Snapshot(Fact):
	taken: AwareDatetime
	courses: tuple[Course, ...]
	tasks: tuple[Task, ...] = ()
	notices: tuple[Notice, ...] = ()
	lessons: tuple[Lesson, ...] = ()
	gaps: tuple[Gap, ...] = ()
	# Classes that e-Class lists without a name or content, because it closed them to students by date.
	closed: Count = 0

	@model_validator(mode='after')
	def belongs(self) -> Self:
		known = {course.id for course in self.courses}
		if len(known) != len(self.courses) or any(
			item.course not in known for item in (*self.tasks, *self.notices, *self.lessons, *self.gaps)
		):
			raise ValueError('Every item belongs to one listed class.')
		return self


class Menu(Fact):
	label: Label
	path: Path


class Page(Menu):
	"""A page that a professor wrote. Its text is read only when a question needs it."""

	# Empty while e-Class keeps the page locked.
	id: Id | None = None


class Material(Fact):
	"""One entry of the file room of a class (강의자료실)."""

	name: Label
	about: Short = ''
	# Missing for a video, and for anything else that is not a document.
	content: ContentId | None = None


class Stored(File):
	"""One entry of the menu 파일, where a professor can leave a file without telling anybody."""

	at: AwareDatetime | None = None


class Person(Fact):
	name: Label
	# Whether it is a professor or an assistant of the class.
	staff: bool = False


class Post(Writing):
	"""One thing that a person wrote: on a board, a page, in a discussion, in a message, or about the student's work."""

	kind: Literal['post', 'discussion', 'event', 'message', 'reply', 'feedback', 'page']
	text: Annotated[str, StringConstraints(max_length=MAX_PAGE)] = ''
	# Zero for something that cannot be opened by itself.
	id: Count = 0
	title: Short = ''
	# Where it stands: the name of the board, or the assignment that the feedback is about.
	place: Short = ''
	by: Short = ''
	# Whether a professor or an assistant of the class wrote it.
	staff: bool = False
	# Everybody in a thread beside the student. The list of threads does not say which of them wrote last.
	others: tuple[Person, ...] = ()
	at: AwareDatetime | None = None
	# The end of an event.
	until: AwareDatetime | None = None
	# A score that comes with the feedback, such as 8 / 10.
	score: Points = ''
	# Answers, or the messages before this one, that this reading does not hold.
	replies: Count = 0
	# Files on it that open only on its page on e-Class.
	attached: Count = 0
	# An event of a day and not of an hour.
	whole_day: bool = False
	# A message that the student has not opened yet.
	unread: bool = False
	# Whether it is another student's secret, or an answer to one. Who wrote it is then only for hiding the name.
	secret: bool = False
	# Whether it takes no answers now.
	locked: bool = False
	# Whether e-Class shows the answers only to students who have written one.
	own_first: bool = False
	# Empty for a message that belongs to no class.
	course: Id | None = None


class Posts(Fact):
	posts: tuple[Post, ...] = ()
	# Whether some that belong here are missing.
	more: bool = False
	# Whether another page of the inbox follows, with older threads.
	older: bool = False


class Team(Fact):
	name: Label
	members: tuple[Label, ...] = ()


class Weight(Fact):
	"""How much one group of assignments counts, such as 과제 30%."""

	name: Label
	percent: Points


class Average(Fact):
	"""How the class did on one assignment. e-Class gives it only when the professor allows it."""

	task: Id
	mean: Points
	low: Points
	high: Points


class Rules(Writing):
	"""How a quiz is taken. Its questions are never read."""

	title: Label
	minutes: Count | None = None
	# Empty when it can be taken again and again.
	attempts: Count | None = None
	questions: Count = 0
	one_by_one: bool = False
	no_way_back: bool = False
	needs_code: bool = False


class Details(Fact):
	"""Everything about one class that the overview does not show."""

	course: Id
	menus: tuple[Menu, ...] = ()
	pages: tuple[Page, ...] = ()
	materials: tuple[Material, ...] = ()
	stored: tuple[Stored, ...] = ()
	posts: tuple[Post, ...] = ()
	feedback: tuple[Post, ...] = ()
	teams: tuple[Team, ...] = ()
	weights: tuple[Weight, ...] = ()
	averages: tuple[Average, ...] = ()
	quizzes: tuple[Rules, ...] = ()
	# Parts that did not arrive, or not whole.
	unread: tuple[Depth, ...] = ()
	# Parts that e-Class does not show to students of this class.
	closed: tuple[Depth, ...] = ()


class Download(Fact):
	data: Base64UrlBytes


class Lines(Fact):
	lines: tuple[str, ...]


def at(value: str | None) -> datetime | None:
	"""e-Class writes UTC. An empty date is a date the class never set."""
	return datetime.fromisoformat(value) if value else None
