"""Reads one student's classes from e-Class. A fixed list of addresses, and only ones that e-Class does not record as activity.

Opening a lesson, a page, a message or a single assignment can mark it as seen or count as attendance. Lists do not, so
the overview comes from lists. An address below that is no list says why it leaves no mark. Nothing in this file can send,
submit or play anything.
"""

import asyncio
import contextlib
import json
import re
from collections.abc import Awaitable, Callable, Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from typing import NamedTuple, get_args
from urllib.parse import parse_qs, quote, urlsplit

from app.core.browser.container.reads import SignedOut, Unreadable, visible

from .markup import PICTURES, Linked, plain, unkeyed, verifier
from .own import Own
from .shapes import MAX_TEXT, OFFLINE, Course, File, Gap, Lesson, Notice, Part, Snapshot, Task, Terms, Writing, at

ADDRESSES = {
	'me': '/api/v1/users/self/profile',
	'courses': '/api/v1/courses?enrollment_state=active&include[]=term&per_page=100&page={page}',
	'classes': '/api/v1/courses?enrollment_state=active&include[]=syllabus_body&include[]=total_scores&include[]=teachers'
	'&per_page=100&page={page}',
	'work': '/api/v1/courses/{course}/assignments?include[]=submission&per_page=100&page={page}',
	'notices': '/api/v1/courses/{course}/discussion_topics?only_announcements=true&per_page=100&page={page}',
	'lessons': '/learningx/api/v1/courses/{course}/modules?include_detail=true',
	'attendance': '/learningx/api/v1/courses/{course}/lessons/attendances',
	'timetable': '/learningx/api/v1/courses/{course}/lessons',
	# Everything below is read only when a question needs it.
	'menus': '/api/v1/courses/{course}/tabs',
	'files': '/learningx/api/v1/courses/{course}/resources_db',
	'folder': '/api/v1/courses/{course}/files?per_page=100&page={page}',
	'boards': '/learningx/api/v1/learningx_board/courses/{course}/boards',
	'posts': '/learningx/api/v1/learningx_board/courses/{course}/boards/{board}/posts?page={page}',
	'discussions': '/api/v1/courses/{course}/discussion_topics?per_page=100&page={page}',
	'replies': '/api/v1/courses/{course}/discussion_topics/{topic}/view',
	# Only the list. Asking it for the texts would mark every page as viewed, and so would the address of a single page.
	'pages': '/api/v1/courses/{course}/pages?per_page=100&page={page}',
	# The newest text of one page, from its history. It leaves no mark, and it does not look at the lock of the page either. So
	# it is asked only for a page that is open to the student, which the list of pages or the item of the lesson says.
	'page': '/api/v1/courses/{course}/pages/{slug}/revisions/latest',
	'item': '/api/v1/courses/{course}/modules/{module}/items/{item}?include[]=content_details',
	'calendar': '/api/v1/calendar_events?type=event&all_events=true&context_codes[]=course_{course}&per_page=100&page={page}',
	'team': '/api/v1/courses/{course}/groups?only_own_groups=true&include[]=users&per_page=100&page={page}',
	'weights': '/api/v1/courses/{course}/assignment_groups?include[]=assignments&include[]=submission&include[]=score_statistics'
	'&per_page=100&page={page}',
	'feedback': '/api/v1/courses/{course}/students/submissions?include[]=submission_comments&include[]=rubric_assessment'
	'&include[]=assignment&per_page=100&page={page}',
	'quizzes': '/api/v1/courses/{course}/quizzes?per_page=100&page={page}',
	'inbox': '/api/v1/conversations?scope=inbox&per_page=100&page={page}',
	# Without the option, reading a message marks it as read.
	'thread': '/api/v1/conversations/{thread}?auto_mark_as_read=false',
	'file': '/api/v1/files/{file}',
	# Without preview=1, e-Class records the download and marks the file as viewed in its lesson.
	'bytes': '/files/{file}/download?download_frd=1&preview=1',
}
# e-Class gives 50 rows a page, however many are asked for.
MAX_PAGES = 10
# Each kind of list waits in a line of its own, so one slow address holds up only its own kind.
AT_ONCE = 3
# A list that has not arrived by then is a gap. With 20 classes, that happens once every reply takes over six seconds.
LIST_SECONDS = 45
# The list of classes. With everything after it, the overview still ends before the server gives up.
COURSES_SECONDS = 30
# Teachers, class pages and totals are read beside the overview. It waits this much longer for them than for the rest.
EXTRA_SECONDS = 5
# Video types of the university's video server. A document can be read without a sign-in, a video is never opened.
VIDEOS = frozenset(('readystream', 'movie', 'video', 'audio', 'everlec', 'youtube', 'mp4', 'mp3'))

KINDS = {
	'commons': 'video',
	'external_video': 'video',
	'external_youtube': 'video',
	'external_video_contents': 'video',
	'video_conference': 'live',
	'metaverse_conference': 'live',
	'engageli_session': 'live',
	'smart_attendance': 'session',
	'offline_attendance': 'session',
}
MARKS = {'attendance': 'attended', 'late': 'late', 'absent': 'absent', 'excused': 'excused'}
# The part of a Link header that leads to the next page of a list.
NEXT = re.compile(r'<([^<>]*)>\s*;\s*rel="?next\b')


class Answer(NamedTuple):
	status: int
	# The decoded JSON.
	body: object
	# How e-Class calls the next page of a list. Empty on the last one. Some lists have names for their pages and no numbers.
	after: str = ''


def unguarded(body: bytes) -> object:
	"""The JSON of an answer. None when it is something else. Canvas starts it with a guard against script inclusion."""
	try:
		return json.loads(body.removeprefix(b'while(1);'))
	except ValueError:
		return None


def following(link: str) -> str:
	"""How e-Class calls the next page of a list. Only that name is taken from the header, never the address it stands in."""
	found = NEXT.search(link)
	return parse_qs(urlsplit(found[1]).query).get('page', [''])[0] if found else ''


# One GET. It returns an Answer, or its first two fields, or raises OSError when e-Class cannot be reached.
Get = Callable[[str], Awaitable[tuple]]

# What an answer in a shape nobody expected raises. Pydantic's errors are ValueErrors.
ODD = (KeyError, TypeError, ValueError, AttributeError)


class Refused(Unreadable):
	"""e-Class does not show this to the student."""


def identity(me: dict) -> Own:
	"""Everything e-Class knows the student by."""
	name, short, listed_as, number, address = (
		visible(str(me.get(key) or '')).strip() for key in ('name', 'short_name', 'sortable_name', 'login_id', 'primary_email')
	)
	names = [name, short, listed_as]
	# A name can carry the student number, such as 한바다(20990000).
	numbered = [known for known in names if re.search('[0-9(]', known)]
	return Own([known.split('(')[0].strip() for known in names], [number, address, *numbered])


def listed(attachments: list | None) -> list[Linked]:
	"""The files of an attachment list, in the form Canvas gives them."""
	found = []
	for item in attachments or []:
		name = str(item.get('display_name') or item.get('filename') or '')
		kind = str(item.get('content-type') or '')
		size, locked = item.get('size'), item.get('locked_for_user', item.get('locked'))
		found.append(
			Linked(
				item['id'],
				name,
				verifier(str(item.get('url') or '')),
				picture=kind.startswith('image/') or name.lower().endswith(PICTURES),
				size=size if type(size) is int and size >= 0 else None,
				locked=None if locked is None else bool(locked),
			)
		)
	return found


def document(held: dict | None) -> str | None:
	"""The id under which the video server gives a document. Empty for a video, and whenever in doubt."""
	if not isinstance(held, dict) or held.get('progress_support'):
		return None
	number, kind = held.get('content_id'), str(held.get('content_type') or '').lower()
	if kind in VIDEOS or not isinstance(number, str) or not re.fullmatch('[0-9A-Za-z_-]{6,64}', number):
		return None
	return number


def score(sent: dict, points: float | None) -> str:
	"""The score of graded work, such as 18 / 20."""
	grade = sent.get('grade')
	if sent.get('workflow_state') != 'graded' or grade is None or points is None:
		return ''
	return f'{grade} / {points:g}'[:40]


def _plain_name(name: object) -> str:
	"""A name without its number and spaces, because the two parts of e-Class write the same person differently."""
	return ''.join(visible(str(name or '')).split('(')[0].split()).casefold()


@dataclass(frozen=True)
class Slug:
	"""How a list of e-Class names a page in its address."""

	text: str
	# The module and the item of the lesson that holds the page. e-Class says only there whether it is locked.
	lesson: tuple[int, int] | None = None


class Site:
	"""One signed-in student. The transport is given, so tests and the demonstration need no network."""

	def __init__(self, get: Get):
		self._get = get
		self._turns = {name: asyncio.Semaphore(AT_ONCE) for name in ADDRESSES}
		self._own: Own | None = None
		self._me = None
		# Each file that e-Class has listed or linked to, by number. No other file is ever asked for.
		self._files: dict[int, Linked] = {}
		# Each page that a list of a class has named, by class and number. No other page is ever asked for.
		self._slugs: dict[tuple[int, int], Slug] = {}
		# Of each class: the names of its teachers, and whether its groups of assignments are weighted.
		self._teachers: dict[int, set[str]] = {}
		self._weighted: dict[int, bool] = {}

	async def signed_in(self) -> bool:
		"""Whether e-Class answers, and still for the same student. The words to hide are theirs, so anybody else counts as a no."""
		status, me, _ = Answer(*await self._get(ADDRESSES['me']))
		if status != 200 or not isinstance(me, dict) or not me.get('id') or self._me not in (None, me['id']):
			return False
		self._own, self._me = identity(me), me['id']
		return True

	async def _known(self):
		"""Nothing is read before it is known which words to hide."""
		if self._own is None and not await self.signed_in():
			raise SignedOut

	async def overview(self) -> Snapshot:
		await self._known()
		describing = asyncio.create_task(self._describe())
		try:
			try:
				async with asyncio.timeout(COURSES_SECONDS):
					rows = await self._pages('courses')
			except TimeoutError:
				raise Unreadable from None
			named = [item for item in rows if item.get('name')]
			read = await asyncio.gather(*(self._class(item['id']) for item in named))
			await asyncio.wait({describing}, timeout=EXTRA_SECONDS)
			extras = describing.result() if describing.done() else {}
		finally:
			describing.cancel()
		courses = tuple(self._course(item, extras.get(item['id'])) for item in named)
		tasks, notices, lessons, gaps = ([fact for facts in kind for fact in facts] for kind in zip(*read)) if read else ([],) * 4
		return Snapshot(
			taken=datetime.now(timezone.utc),
			courses=courses,
			tasks=tuple(tasks),
			notices=tuple(notices),
			lessons=tuple(lessons),
			gaps=tuple(gaps),
			closed=len(rows) - len(courses),
		)

	async def _describe(self) -> dict[int, dict]:
		"""Teachers, class page and total of each class that could be read. Nothing else depends on it."""
		try:
			async with asyncio.timeout(LIST_SECONDS):
				rows = await self._pages('classes')
		except Exception:  # whatever goes wrong here, the overview is still whole
			return {}
		found = {}
		for item in rows:
			try:
				course = item['id']
				names = [teacher['display_name'] for teacher in item.get('teachers') or []]
				total = next(
					(
						f'{held["computed_current_score"]:g}%'
						for held in item.get('enrollments') or []
						if held.get('type') == 'student' and held.get('computed_current_score') is not None
					),
					'',
				)
				found[course] = {
					'teachers': tuple(filter(None, map(self._label, names))),
					'about': Writing(**self._body(item.get('syllabus_body'))),
					'total': total,
				}
				self._teachers[course] = set(filter(None, map(_plain_name, names)))
				if isinstance(item.get('apply_assignment_group_weights'), bool):
					self._weighted[course] = item['apply_assignment_group_weights']
			except Exception:  # one class in an unexpected shape keeps the others
				continue
		return found

	async def _class(self, course: int) -> tuple[list[Task], list[Notice], list[Lesson], list[Gap]]:
		"""Everything one class shows. An item in a shape nobody expected leaves a gap, and all others still count."""
		parts = get_args(Part)
		found = dict(zip(parts, await asyncio.gather(*(self._part(course, part) for part in parts))))
		unread = {part for part in parts if found[part] is None}
		lessons, work, notices, attendance, weeks = (found[part] or [] for part in parts)

		@contextlib.contextmanager
		def noted(part: Part):
			try:
				yield
			except ODD:
				unread.add(part)

		tasks, told = [], []
		# Lessons and assignments are two lists on e-Class. An assignment shown in a lesson appears in both, so it is joined.
		handed: dict[tuple[str, int], int] = {}
		for item in work:
			with noted('work'):
				topic = item.get('discussion_topic') or {}
				for kind, number in (('assignment', item['id']), ('quiz', item.get('quiz_id')), ('discussion', topic.get('id'))):
					if number:
						handed[kind, number] = item['id']
		placed: dict[int, tuple[str, int]] = {}
		with noted('lessons'):
			for module, place, item in self._placed(lessons):
				with noted('lessons'):
					kind, content = item.get('content_type'), item.get('content_data') or {}
					if kind == 'attendance_item':
						tasks.append(self._lesson(course, item, content, place))
					elif kind in ('assignment', 'quiz', 'discussion'):
						if known := handed.get((kind, item['content_id'])):
							placed[known] = place, item['module_item_id']
						else:
							tasks.append(self._listed(course, item, content, kind, place))
					elif isinstance(kind, str):
						# A page, a file, a link and the like. They can be named and never become something to do.
						with contextlib.suppress(*ODD):
							tasks.append(self._other(course, item, place, module))
		for item in work:
			with noted('work'):
				tasks.append(self._work(course, item, *placed.get(item['id'], ('', None))))
		for item in notices:
			with noted('notices'):
				told.append(self._notice(course, item))
		# When a lesson meets stands in the timetable, and how it was counted in the attendance record. They share its number.
		slots: dict[tuple[int, int], Lesson] = {}
		for week in weeks:
			with noted('timetable'):
				for item in week['lessons']:
					with noted('timetable'):
						slots[week['week_position'], item['lesson_position']] = self._slot(course, week['week_position'], item)
		for item in attendance:
			with noted('attendance'):
				number = item['week_position'], item['lesson_position']
				slot = slots.get(number) or Lesson(course=course, week=number[0], lesson=number[1])
				slots[number] = slot.model_copy(update={'mark': MARKS.get(item['attendance_status'])})
		return tasks, told, list(slots.values()), [Gap(course=course, part=part) for part in parts if part in unread]

	async def _part(self, course: int, part: Part) -> list[dict] | None:
		"""None is a part that could not be read, which is not the same as an empty one."""
		with contextlib.suppress(Unreadable, TimeoutError):
			async with asyncio.timeout(LIST_SECONDS):
				rows = await (self._pages if part in ('work', 'notices') else self._read)(part, course=course)
				if isinstance(rows, list) and all(isinstance(item, dict) for item in rows):
					return rows
		return None

	def _placed(self, lessons: list[dict]) -> Iterator[tuple[object, str, dict]]:
		"""Each item of the lesson list with the number of its module, and its week and lesson."""
		for module in lessons:
			lesson = ''
			for item in module.get('module_items') or []:
				if item.get('content_type') == 'sub_header':
					lesson = item.get('title') or ''
				else:
					place = ' · '.join(dict.fromkeys(filter(None, (module.get('title'), lesson))))
					yield module.get('module_id'), self._label(place, 120), item

	async def _pages(self, name: str, **ids: int) -> list[dict]:
		rows, page = [], '1'
		for _ in range(MAX_PAGES):
			found, page = await self._turned(name, page, **ids)
			rows += found
			if not page:
				return rows
		raise Unreadable

	async def _turned(self, name: str, page: str, **ids: int) -> tuple[list, str]:
		"""One page of a list, and how e-Class calls the next one. How many rows came says nothing about whether it was the last."""
		answer = await self._ask(name, page=page, **ids)
		if not isinstance(answer.body, list):
			raise Unreadable
		return answer.body, answer.after

	@staticmethod
	def _address(name: str, key: str = '', slug: str = '', page: int | str = 1, **ids: int) -> str:
		"""One listed address with numbers put in. The key is the verifier of a file, and the slug the name of a page of a class.

		e-Class gave both, and also what it calls the next page of a list. Each stays one part of the address, whatever is in it.
		"""
		numbers = {part: int(number) for part, number in ids.items()}
		path = ADDRESSES[name].format(slug=quote(slug, safe=''), page=quote(str(page), safe=''), **numbers)
		return f'{path}{"&" if "?" in path else "?"}verifier={key}' if key else path

	async def _read(self, name: str, **given):
		"""What stands at one listed address."""
		return (await self._ask(name, **given)).body

	async def _ask(self, name: str, **given) -> Answer:
		"""One listed address. A read has no effect on e-Class, so a lost reply is simply asked for again."""
		path = self._address(name, **given)
		for attempt in range(2):
			try:
				async with self._turns[name]:
					answer = Answer(*await self._get(path))
				if answer.status == 401 and not await self.signed_in():
					raise SignedOut
			except OSError:
				answer = Answer(0, None)
			status, body, _ = answer
			if status == 200:
				return answer
			# A refusal comes as JSON. The same number without it means that e-Class was asked too often in a short time.
			busy = status == 429 or (status == 403 and body is None)
			if status in (401, 403, 404) and not busy:
				raise Refused
			if 0 < status < 500 and not busy:
				break
			if not attempt:
				await asyncio.sleep(0.5)
		raise Unreadable

	def _hide(self, text: str) -> str:
		return self._own.hide(unkeyed(visible(text)))

	def _label(self, text: str, size: int = 200) -> str:
		return ' '.join(self._hide(text).split())[:size].strip()

	def _text(self, text: str, most: int = MAX_TEXT) -> dict:
		"""Words cut to the length that one text may have."""
		text = self._hide(text)
		cut = len(text) > most
		return {'text': text[: most - 1] + '…' if cut else text, 'cut': cut}

	def _body(self, html: str | None, attachments: list | None = None, most: int = MAX_TEXT) -> dict:
		"""The words of something written on a page, its files, and a count of what only shows on the page."""
		page = plain(html)
		files = self._keep([*listed(attachments), *page.files])
		return {**self._text(page.text, most), 'files': files, 'embedded': page.embedded}

	def _keep(self, found: Iterable[Linked]) -> tuple[File, ...]:
		"""The files by number and name. Their addresses stay here, so that they can be fetched later."""
		kept: dict[int, File] = {}
		for place, file in enumerate(found, 1):
			shown = File(id=file.id, name=self._label(file.name) or str(place), picture=file.picture)
			if held := self._files.get(file.id):
				file = replace(
					file,
					verifier=file.verifier or held.verifier,
					size=held.size if file.size is None else file.size,
					locked=held.locked if file.locked is None else file.locked,
				)
			self._files[file.id] = file
			kept.setdefault(file.id, shown)
		return tuple(kept.values())

	def _named(self, course: int, number: object, slug: object, lesson: tuple[int, int] | None = None) -> int | None:
		"""The number by which the server can ask for a page. None when the list does not say enough to find it again."""
		# A name of dots alone would lead out of the pages.
		if type(number) is not int or number <= 0 or not isinstance(slug, str) or not slug.strip('.'):
			return None
		self._slugs[course, number] = Slug(slug, lesson)
		return number

	@staticmethod
	def _dates(item: dict) -> dict:
		"""Nothing can be done after the closing date, so one that comes first moves the other dates forward."""
		closes = at(item.get('lock_at'))
		due, late = (min(day, closes or day) if (day := at(item.get(key))) else None for key in ('due_at', 'late_at'))
		return {'opens': at(item.get('unlock_at')), 'due': due, 'late': late, 'closes': closes}

	def _course(self, item: dict, extra: dict | None) -> Course:
		term = item.get('term') or {}
		# A programme outside the semesters sits in a term that never starts.
		return Course(
			id=item['id'],
			name=self._label(item['name']) or '이름 없는 수업',
			term=self._label(term.get('name') or '', 60) if term.get('start_at') else '',
			described=extra is not None,
			**(extra or {}),
		)

	def _slot(self, course: int, week: int, item: dict) -> Lesson:
		"""When one lesson meets. A lesson that was moved takes place on its new day."""
		planned, moved = item.get('class_date'), item.get('makeup_date')
		kind = 'makeup' if moved else 'class'
		return Lesson(
			course=course,
			week=week,
			lesson=item['lesson_position'],
			day=item.get(f'{kind}_date'),
			begins=item.get(f'{kind}_start_time'),
			ends=item.get(f'{kind}_end_time'),
			# e-Class also calls it a make-up class when nothing but its hour, or nothing at all, was changed.
			planned=planned if moved and moved != planned else None,
			name=self._label(item.get('display_class_date') or ''),
		)

	def _notice(self, course: int, item: dict) -> Notice:
		return Notice(
			course=course,
			id=item['id'],
			title=self._label(item.get('title') or '') or '제목 없음',
			posted=at(item.get('posted_at') or item['created_at']),
			read=item.get('read_state') == 'read',
			**self._body(item.get('message'), item.get('attachments')),
		)

	def _lesson(self, course: int, item: dict, content: dict, place: str) -> Task:
		data = content.get('item_content_data') or {}
		seconds = data.get('duration')
		kind = KINDS.get(content.get('item_content_type'), 'lesson')
		# Videos and documents share one type on e-Class. Only a video has a length.
		handout = content.get('item_content_type') == 'commons' and not seconds
		# The description of a check-in is only a mark of the machine.
		said = content.get('description') if kind != 'session' else None
		return Task(
			course=course,
			id=content['item_id'],
			kind='file' if handout else kind,
			content=document(data) if handout else None,
			title=self._label(item.get('title') or '') or '제목 없음',
			place=place,
			**self._dates(content),
			attendance=content.get('use_attendance') is True,
			done=item.get('completed') is True,
			mark=MARKS.get(item.get('attendance_status')),
			minutes=round(seconds / 60) if isinstance(seconds, (int, float)) else 0,
			item=item['module_item_id'],
			**self._body(said if isinstance(said, str) else None),
		)

	def _other(self, course: int, item: dict, place: str, module: object) -> Task:
		number, title = item.get('content_id'), str(item.get('title') or '')
		known, page, files = type(number) is int and number > 0, None, ()
		if item['content_type'] == 'wiki_page' and type(module) is int:
			page = self._named(course, number, (item.get('content_data') or {}).get('url'), (module, item['module_item_id']))
		elif item['content_type'] == 'attachment' and known:
			files = self._keep([Linked(number, title, picture=title.lower().endswith(PICTURES))])
		return Task(
			course=course,
			id=number if known else item['module_item_id'],
			kind='page' if page else 'lesson',
			title=self._label(title) or '제목 없음',
			place=place,
			done=item.get('completed') is True,
			item=item['module_item_id'],
			page=page,
			files=files,
		)

	def _listed(self, course: int, item: dict, content: dict, kind: str, place: str) -> Task:
		"""A practice quiz or an ungraded activity. e-Class shows it in the lesson only."""
		return Task(
			course=course,
			id=item['content_id'],
			kind=kind,
			title=self._label(item.get('title') or '') or '제목 없음',
			place=place,
			**self._dates(content),
			done=item.get('completed') is True,
			item=item['module_item_id'],
			page=None if kind == 'assignment' else item['content_id'],
		)

	def _work(self, course: int, item: dict, place: str, lesson: int | None) -> Task:
		sent = item.get('submission') or {}
		how = tuple(code for code in item.get('submission_types') or [] if re.fullmatch('[a-z_]{1,40}', code))
		points = item.get('points_possible')
		graded = sent.get('workflow_state') == 'graded'
		# e-Class can give missing work a score by itself, and then no person is named as the grader.
		missing = sent.get('late_policy_status') == 'missing' or (sent.get('missing') and (sent.get('grader_id') or 0) <= 0)
		# A professor's score without a submission means that the work came another way. Zero means that nothing came,
		# except for work that is never handed in on e-Class.
		scored = not missing and (sent.get('score') or (graded and OFFLINE.issuperset(how)))
		came = sent.get('submitted_at') or scored
		# Only the names. A list in another shape costs the names and nothing else.
		names = ()
		with contextlib.suppress(*ODD):
			names = tuple(filter(None, (self._label(file.get('display_name') or '') for file in sent.get('attachments') or [])))
		kind, page = 'assignment', None
		if 'online_quiz' in how:
			kind, page = 'quiz', item.get('quiz_id')
		elif 'discussion_topic' in how:
			kind, page = 'discussion', (item.get('discussion_topic') or {}).get('id')
		return Task(
			course=course,
			id=item['id'],
			page=page,
			kind=kind,
			title=self._label(item.get('name') or '') or '제목 없음',
			place=place,
			**self._dates(item),
			done=bool(sent.get('excused') or (came and not sent.get('redo_request'))),
			submitted=at(sent.get('submitted_at')),
			sent=names,
			score=score(sent, points),
			how=how,
			terms=self._terms(item, sent),
			**self._body(item.get('description')),
			item=lesson,
		)

	def _terms(self, item: dict, sent: dict) -> Terms:
		"""e-Class adds these to some assignments only. In a shape nobody expected they cost nothing but themselves."""
		with contextlib.suppress(*ODD):
			points, tries, takes = (item.get(key) for key in ('points_possible', 'allowed_attempts', 'allowed_extensions'))
			endings = [str(one).strip(' .').lower() for one in takes] if isinstance(takes, list) else []
			return Terms(
				points=f'{points:g}' if points else '',
				endings=tuple(one for one in dict.fromkeys(endings) if re.fullmatch('[0-9a-z]{1,10}', one)),
				# A professor can give one student more tries than the others.
				tries=tries + (sent.get('extra_attempts') or 0) if type(tries) is int and tries > 0 else None,
				tried=sent.get('attempt') or 0,
				group=bool(item.get('group_category_id')),
				table=Writing(**self._text('\n'.join(filter(None, self._table(item))))),
			)
		return Terms()

	@staticmethod
	def _table(item: dict) -> Iterator[str]:
		"""The grading table: what is judged, how much it counts, and what each level stands for."""
		silent = (item.get('rubric_settings') or {}).get('hide_points')

		def told(row: dict, between: str) -> str:
			points, name = row.get('points'), ' '.join(str(row.get('description') or '').split())
			worth = f'{points:g}' if type(points) in (int, float) and not silent else ''
			return between.join(filter(None, [name, worth]))

		def more(row: dict) -> str:
			return ' '.join(plain(row.get('long_description')).text.split())

		for row in item.get('rubric') or []:
			# A level can stand for all points up to its own.
			worth = ' ≤' if row.get('criterion_use_range') else ' '
			levels = [told(level, worth) + (f' ({held})' if (held := more(level)) else '') for level in row.get('ratings') or []]
			yield ' · '.join(filter(None, [told(row, ': '), more(row), ', '.join(levels)]))
