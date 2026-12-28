"""What is read only when a question needs it: the rooms of one class, the inbox, one thread and one file.

Every address is one of the fixed list in site.py, with numbers put into it. Every read ends by itself.
"""

import asyncio
import base64
import contextlib
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Sequence
from datetime import datetime, timedelta, timezone
from functools import partial
from itertools import chain
from typing import get_args
from urllib.parse import quote, unquote

from app.core.browser.container.reads import SignedOut, Unreadable, visible

from .markup import plain
from .shapes import (
	MAX_FILE,
	MAX_PAGE,
	Average,
	Depth,
	Details,
	Download,
	Material,
	Menu,
	Page,
	Person,
	Post,
	Posts,
	Rules,
	Stored,
	Team,
	Weight,
)
from .site import LIST_SECONDS, ODD, Get, Refused, Site, _plain_name, document, listed, score

# One part of a class that has not arrived by then is unread.
PART_SECONDS = 20
MESSAGE_SECONDS = 30
# Who teaches is looked up first, when the overview could not get it.
STAFF_SECONDS = 10
FILE_SECONDS = 60
BOARD_PAGES, POSTS_A_PAGE = 3, 20
# Messages of one thread and answers of one discussion.
MOST_POSTS = 200
# In the list of threads, e-Class cuts the last message after 100 characters, with the dots that show it.
PREVIEW = 97
FIELDS = (
	'menus',
	'pages',
	'materials',
	'stored',
	'posts',
	'feedback',
	'teams',
	'weights',
	'averages',
	'quizzes',
	'unread',
	'closed',
)
# The school is in Korea. A time without a zone is meant there.
KST = timezone(timedelta(hours=9))

# One file. It returns the status and the bytes, or raises OSError when e-Class cannot be reached.
Fetch = Callable[[str], Awaitable[tuple[int, bytes]]]
# A part of a class as it arrives: where each thing belongs, and how to make it. One that cannot be made costs itself only.
Found = AsyncIterator[tuple[str, Callable[[], Iterable[object]]]]


def _rows(body: object) -> list:
	if not isinstance(body, list):
		raise Unreadable
	return body


def _inner(item: object, key: str) -> list:
	held = item.get(key) if isinstance(item, dict) else None
	return held if isinstance(held, list) else []


def _moment(value: object) -> datetime | None:
	with contextlib.suppress(ValueError):
		if isinstance(value, str):
			found = datetime.fromisoformat(value)
			return found if found.tzinfo else found.replace(tzinfo=KST)
	return None


def _count(value: object) -> int:
	return value if type(value) is int and value > 0 else 0


def _number(value: object) -> str:
	return f'{value:g}' if type(value) in (int, float) else ''


def _class_of(item: dict) -> int | None:
	"""A message names its class as course_123. Others come from a group, or from nowhere."""
	kind, _, number = str(item.get('context_code') or '').partition('_')
	return int(number) if kind == 'course' and number.isdecimal() and int(number) else None


class Inside(Site):
	def __init__(self, get: Get, fetch: Fetch):
		super().__init__(get)
		self._fetch = fetch
		# How e-Class calls each page of the inbox. A page is known once the one before it was read.
		self._inbox = ['1']

	async def details(self, course: int) -> Details:
		"""All parts of one class at once. A part that fails is named and stops none of the others."""
		await self._teachers_known()
		course = int(course)
		parts = get_args(Depth)
		held: list[list[tuple[str, object]]] = [[] for _ in parts]
		await asyncio.gather(*(self._open(course, part, into) for part, into in zip(parts, held)))
		found = {field: [] for field in FIELDS}
		for field, fact in chain.from_iterable(held):
			found[field].append(fact)
		for field in ('unread', 'closed'):
			found[field] = dict.fromkeys(found[field])
		return Details(course=course, **{field: tuple(facts) for field, facts in found.items()})

	async def _open(self, course: int, part: Depth, into: list[tuple[str, object]]):
		"""What has arrived stays, also when the rest does not."""
		try:
			async with asyncio.timeout(PART_SECONDS):
				async for field, build in getattr(self, f'_of_{part}')(course):
					try:
						into.extend((field, fact) for fact in build())
					except ODD:
						into.append(('unread', part))
		except Refused:
			into.append(('closed', part))
		except (Unreadable, TimeoutError, *ODD):
			into.append(('unread', part))

	async def _teachers_known(self):
		await self._known()
		if not self._teachers:
			with contextlib.suppress(TimeoutError):
				async with asyncio.timeout(STAFF_SECONDS):
					await self._describe()

	def _is_staff(self, course: int | None, name: object) -> bool:
		classes = self._teachers.values() if course is None else [self._teachers.get(course, set())]
		return any(_plain_name(name) in teachers for teachers in classes)

	def _by(self, name: object, number: object) -> str:
		"""Who wrote or belongs to something. The student is known by number too, whatever name is shown."""
		return '[본인]' if str(number) == str(self._me) else self._label(name or '')

	def _written(self, words: str | None) -> dict:
		"""Words that arrive as plain text, line by line."""
		lines = (' '.join(line.split()) for line in (words or '').split('\n'))
		return self._text('\n'.join(filter(None, lines)))

	# The parts of a class, by the names of Depth.

	async def _of_menus(self, course: int) -> Found:
		for tab in _rows(await self._read('menus', course=course)):
			yield 'menus', partial(self._menu, tab)

	def _menu(self, tab: dict):
		yield Menu(label=self._label(tab['label']), path=tab['html_url'])

	async def _of_files(self, course: int) -> Found:
		for item in _rows(await self._read('files', course=course)):
			yield 'materials', partial(self._material, item)

	def _material(self, item: dict):
		if item.get('published') is not False and (name := self._label(item.get('title') or '')):
			about = self._label(plain(item.get('description')).text)
			yield Material(name=name, about=about, content=document(item.get('commons_content')))

	async def _of_folder(self, course: int) -> Found:
		# Most classes keep this menu shut. Then the student does not have it either, and nothing is missing.
		with contextlib.suppress(Refused):
			for item in await self._pages('folder', course=course):
				yield 'stored', partial(self._stored, item)

	def _stored(self, item: dict):
		if item.get('hidden_for_user') is not True:
			for file in self._keep(listed([item])):
				yield Stored(**file.model_dump(), at=_moment(item.get('created_at')))

	async def _of_boards(self, course: int) -> Found:
		boards, refused = _rows(await self._read('boards', course=course)), 0
		for board in boards:
			try:
				async for found in self._board(course, board):
					yield found
			except Refused:
				refused += 1
			except (Unreadable, *ODD):
				yield 'unread', lambda: ('boards',)
		if refused:
			# One closed board says nothing about the others.
			yield 'closed' if refused == len(boards) else 'unread', lambda: ('boards',)

	async def _board(self, course: int, board: dict) -> Found:
		number, title = int(board['id']), self._label(board.get('title') or '')
		seen, private = set(), False
		for page in range(1, BOARD_PAGES + 1):
			body = await self._read('posts', course=course, board=number, page=page)
			items = _rows(body['items'])
			for item in items:
				try:
					if item['id'] in seen:
						continue
					seen.add(item['id'])
					mine = item.get('is_post_owner') is True
					secret = bool(item.get('is_secret')) and not mine and not self._is_staff(course, item.get('user_name'))
					if not item.get('depth'):
						# Another student's secret question also hides what answers it.
						private = secret
				except ODD:
					private = True
					yield 'unread', lambda: ('boards',)
					continue
				yield 'posts', partial(self._post, course, title, item, secret or (private and not mine))
			pages = body.get('pagination')
			last = pages.get('last_page') if isinstance(pages, dict) else None
			if not items or (page >= last if type(last) is int else len(items) < POSTS_A_PAGE):
				return
		yield 'unread', lambda: ('boards',)

	def _post(self, course: int, board: str, item: dict, private: bool):
		name, mine = item.get('user_name'), item.get('is_post_owner') is True
		shown = {'kind': 'reply' if item.get('depth') else 'post', 'place': board, 'course': course}
		shown |= {'title': self._label(item.get('title') or ''), 'at': _moment(item.get('created_at'))}
		shown |= {'by': '[본인]' if mine else self._label(name or ''), 'staff': not mine and self._is_staff(course, name)}
		if private:
			# It is there, and that is all another student needs to know.
			yield Post(secret=True, **shown)
			return
		yield Post(
			replies=_count(item.get('comment_count')),
			# No address of a file on a board is known.
			attached=_count(item.get('attachment_count')),
			**shown,
			**self._body(item.get('content')),
		)

	async def _of_discussions(self, course: int) -> Found:
		for topic in await self._pages('discussions', course=course):
			yield 'posts', partial(self._topic, course, topic)

	def _topic(self, course: int, item: dict):
		author = item.get('author') or {}
		name = author.get('display_name') or item.get('user_name')
		yield Post(
			kind='discussion',
			id=item['id'],
			title=self._label(item.get('title') or ''),
			by=self._by(name, author.get('id')),
			staff=self._is_staff(course, name),
			at=_moment(item.get('posted_at') or item.get('created_at')),
			replies=_count(item.get('discussion_subentry_count')),
			locked=item.get('locked') is True or item.get('locked_for_user') is True,
			own_first=item.get('user_can_see_posts') is False,
			course=course,
			**self._body(item.get('message'), item.get('attachments')),
		)

	async def _of_pages(self, course: int) -> Found:
		for page in await self._pages('pages', course=course):
			yield 'pages', partial(self._page, course, page)

	def _page(self, course: int, item: dict):
		slug = item['url']
		# The address of a page is made from its title, so it can carry the name too. Then the list of pages is linked.
		spoken = unquote(slug).replace('-', ' ').replace('_', ' ')
		one = f'/{quote(slug, safe="")}' if self._hide(spoken) == visible(spoken) else ''
		path = f'/courses/{course}/pages' + (one if len(one) <= 600 else '')
		number = self._named(course, item.get('page_id'), slug) if item.get('locked_for_user') is False else None
		yield Page(id=number, label=self._label(item.get('title') or '') or '제목 없음', path=path)

	async def _of_calendar(self, course: int) -> Found:
		for event in await self._pages('calendar', course=course):
			yield 'posts', partial(self._events, course, event)

	def _events(self, course: int, event: dict):
		# An event that is split by section is hidden itself, and the sections' own dates are inside it.
		for each in (event.get('child_events') if event.get('hidden') else None) or [event]:
			whole_day = each.get('all_day') is True
			yield Post(
				kind='event',
				title=self._label(each.get('title') or ''),
				place=self._label(each.get('location_name') or ''),
				at=_moment(each.get('start_at')),
				until=None if whole_day else _moment(each.get('end_at')),
				whole_day=whole_day,
				course=course,
				**self._body(each.get('description')),
			)

	async def _of_team(self, course: int) -> Found:
		for group in await self._pages('team', course=course):
			yield 'teams', partial(self._team, group)

	def _team(self, group: dict):
		if name := self._label(group.get('name') or ''):
			members = (self._by(user.get('name'), user.get('id')) for user in group.get('users') or [])
			yield Team(name=name, members=tuple(filter(None, members)))

	async def _of_weights(self, course: int) -> Found:
		for group in await self._pages('weights', course=course):
			yield 'weights', partial(self._weight, course, group)
			for assignment in _inner(group, 'assignments'):
				yield 'averages', partial(self._average, assignment)

	def _weight(self, course: int, group: dict):
		share, weighted = group.get('group_weight'), self._weighted.get(course)
		# A class that does not weigh its groups still has numbers on them, and they mean nothing.
		if weighted is not False and (weighted or share) and _number(share):
			yield Weight(name=self._label(group['name']), percent=f'{_number(share)}%')

	def _average(self, assignment: dict):
		if held := assignment.get('score_statistics'):
			yield Average(task=assignment['id'], mean=f'{held["mean"]:g}', low=f'{held["min"]:g}', high=f'{held["max"]:g}')

	async def _of_feedback(self, course: int) -> Found:
		for sent in await self._pages('feedback', course=course):
			for comment in _inner(sent, 'submission_comments'):
				yield 'feedback', partial(self._comment, course, sent, comment)
			yield 'feedback', partial(self._rubric, course, sent)

	def _graded(self, course: int, sent: dict) -> dict:
		"""What every word about one piece of work has in common."""
		assignment = sent.get('assignment') or {}
		return {
			'kind': 'feedback',
			'place': self._label(assignment.get('name') or ''),
			'score': score(sent, assignment.get('points_possible')),
			'course': course,
		}

	def _comment(self, course: int, sent: dict, comment: dict):
		name, author = comment.get('author_name'), comment.get('author_id')
		yield Post(
			by=self._by(name, author),
			staff=str(author) != str(self._me) and self._is_staff(course, name),
			at=_moment(comment.get('created_at')),
			files=self._keep(listed(comment.get('attachments'))),
			embedded=1 if comment.get('media_comment') else 0,
			**self._graded(course, sent),
			**self._written(comment.get('comment')),
		)

	def _rubric(self, course: int, sent: dict):
		"""The marks of the grading table, one line for each thing that was judged."""
		given = sent.get('rubric_assessment')
		if not given:
			return
		table = {row['id']: row for row in (sent.get('assignment') or {}).get('rubric') or []}
		lines = []
		for key, mark in given.items():
			row = table.get(key) or {}
			points, most = _number(mark.get('points')), _number(row.get('points'))
			level = next(
				(one.get('description') for one in row.get('ratings') or [] if one.get('id') == mark.get('rating_id')), ''
			)
			name = ' '.join(str(row.get('description') or '').split())
			marked = f'{points} / {most}' if points and most else points
			said = ' '.join(str(mark.get('comments') or '').split())
			lines.append(' · '.join(filter(None, [f'{name}: {marked}' if name and marked else name or marked, level, said])))
		if any(lines):
			yield Post(
				staff=True, at=_moment(sent.get('graded_at')), **self._graded(course, sent), **self._written('\n'.join(lines))
			)

	async def _of_quizzes(self, course: int) -> Found:
		for quiz in await self._pages('quizzes', course=course):
			yield 'quizzes', partial(self._quiz, quiz)

	def _quiz(self, item: dict):
		attempts = item.get('allowed_attempts')
		yield Rules(
			title=self._label(item.get('title') or '') or '제목 없음',
			minutes=item.get('time_limit'),
			attempts=None if attempts == -1 else attempts,
			questions=_count(item.get('question_count')),
			one_by_one=item.get('one_question_at_a_time') is True,
			no_way_back=item.get('cant_go_back') is True,
			needs_code=item.get('has_access_code') is True,
			**self._body(item.get('description')),
		)

	# Messages, answers and files.

	async def inbox(self, page: int) -> Posts:
		"""One page of the threads, the newest first, each with the beginning of its last message."""
		await self._teachers_known()
		if not 0 < page <= len(self._inbox):
			raise Unreadable
		try:
			async with asyncio.timeout(LIST_SECONDS):
				rows, after = await self._turned('inbox', self._inbox[page - 1])
		except TimeoutError:
			raise Unreadable from None
		self._inbox[page:] = [after] if after else []
		posts, more = [], False
		for row in rows:
			try:
				posts.append(self._thread_row(row))
			except ODD:
				more = True
		return Posts(posts=tuple(posts), more=more, older=bool(after))

	def _thread_row(self, row: dict) -> Post:
		names = {person['id']: person.get('name') for person in row.get('participants') or []}
		course, words, others = _class_of(row), row.get('last_message') or '', row.get('audience') or []
		known = [names[number] for number in others[:MOST_POSTS] if names.get(number)]
		people = [Person(name=shown, staff=self._is_staff(course, name)) for name in known if (shown := self._label(name))]
		people.sort(key=lambda person: not person.staff)
		# The words are the latest ones. e-Class says when the student wrote them, and not which of several others did.
		mine = 'last_author' in (row.get('properties') or [])
		writer = people[0] if people and len(others) == 1 and not mine else None
		shown = self._written(words)
		shown['cut'] = len(words) >= PREVIEW or words.endswith(('...', '…'))
		return Post(
			kind='message',
			id=row['id'],
			title=self._label(row.get('subject') or ''),
			place=self._label(row.get('context_name') or ''),
			by='[본인]' if mine else writer.name if writer else '',
			staff=bool(writer and writer.staff),
			others=tuple(people),
			at=_moment(row.get('last_message_at')),
			replies=max(_count(row.get('message_count')) - 1, 0),
			unread=row.get('workflow_state') == 'unread',
			course=course,
			**shown,
		)

	async def thread(self, number: int) -> Posts:
		"""The messages of one thread, oldest first."""
		await self._teachers_known()
		try:
			async with asyncio.timeout(MESSAGE_SECONDS):
				body = await self._read('thread', thread=number)
		except TimeoutError:
			raise Unreadable from None
		posts, more = [], False
		try:
			names = {person['id']: person.get('name') for person in body.get('participants') or []}
			held = list(_rows(body['messages']))
			# A forwarded message carries the ones before it inside.
			for message in held:
				held += _inner(message, 'forwarded_messages')[: max(MOST_POSTS - len(held), 0)]
			course = _class_of(body)
		except ODD:
			raise Unreadable from None
		for message in held:
			try:
				posts.append(self._message(course, body, names, message))
			except ODD:
				more = True
		posts.sort(key=lambda post: (post.at is not None, post.at))
		return Posts(posts=tuple(posts[-MOST_POSTS:]), more=more or len(posts) > MOST_POSTS)

	def _message(self, course: int | None, thread: dict, names: dict, message: dict) -> Post:
		author = message.get('author_id')
		return Post(
			kind='message',
			title=self._label(thread.get('subject') or ''),
			place=self._label(thread.get('context_name') or ''),
			by=self._by(names.get(author), author),
			staff=str(author) != str(self._me) and self._is_staff(course, names.get(author)),
			at=_moment(message.get('created_at')),
			course=course,
			files=self._keep(listed(message.get('attachments'))),
			embedded=1 if message.get('media_comment') else 0,
			**self._written(message.get('body')),
		)

	async def replies(self, course: int, topic: int) -> Posts:
		"""The answers of one discussion in reading order."""
		await self._teachers_known()
		course = int(course)
		try:
			async with asyncio.timeout(MESSAGE_SECONDS):
				body = await self._read('replies', course=course, topic=topic)
		except TimeoutError:
			raise Unreadable from None
		try:
			names = {person['id']: person.get('display_name') for person in body.get('participants') or []}
			held = list(reversed(_rows(body['view'])))
		except ODD:
			raise Unreadable from None
		posts, more = [], False
		while held and len(posts) < MOST_POSTS:
			entry = held.pop()
			held += reversed(_inner(entry, 'replies'))
			try:
				if not entry.get('deleted'):
					posts.append(self._answer(course, names, entry))
			except ODD:
				more = True
		return Posts(posts=tuple(posts), more=more or bool(held))

	def _answer(self, course: int, names: dict, entry: dict) -> Post:
		author = entry.get('user_id')
		attached = entry.get('attachments') or ([entry['attachment']] if entry.get('attachment') else [])
		return Post(
			kind='reply',
			by=self._by(names.get(author), author),
			staff=str(author) != str(self._me) and self._is_staff(course, names.get(author)),
			at=_moment(entry.get('created_at')),
			course=course,
			**self._body(entry.get('message'), attached),
		)

	async def page(self, course: int, number: int) -> Posts:
		"""The text of a page that a list of the class has named and that is open to the student, and of no other."""
		await self._teachers_known()
		course = int(course)
		slug = self._slugs.get((course, int(number)))
		if slug is None:
			raise Unreadable
		try:
			async with asyncio.timeout(MESSAGE_SECONDS):
				if slug.lesson:
					module, item = slug.lesson
					found = await self._read('item', course=course, module=module, item=item)
					if found['content_details']['locked_for_user'] is not False:
						raise Refused
				body = await self._read('page', slug=slug.text, course=course)
			editor = body.get('edited_by') or {}
			name = editor.get('display_name')
			written = Post(
				kind='page',
				title=self._label(body['title'] or ''),
				by=self._by(name, editor.get('id')),
				staff=self._is_staff(course, name),
				at=_moment(body.get('updated_at')),
				course=course,
				**self._body(body['body'], most=MAX_PAGE),
			)
		except (TimeoutError, *ODD):
			raise Unreadable from None
		return Posts(posts=(written,))

	async def file(self, number: int) -> Download:
		"""The bytes of a file that e-Class has listed or linked to, and no other."""
		await self._known()
		held = self._files.get(int(number))
		if held is None:
			raise Unreadable
		try:
			async with asyncio.timeout(FILE_SECONDS):
				size, locked = held.size, held.locked
				if size is None:
					info = await self._read('file', key=held.verifier, file=held.id)
					size = info.get('size') if isinstance(info, dict) else None
					locked = locked or bool(isinstance(info, dict) and info.get('locked_for_user'))
				if locked or type(size) is not int or size > MAX_FILE:
					raise Unreadable
				status, data = await self._bytes(held.id, held.verifier)
		except (TimeoutError, OSError):
			raise Unreadable from None
		if status != 200:
			# A lost sign-in shows as a redirect too. A check that cannot be made is no proof of one.
			with contextlib.suppress(OSError):
				if not await self.signed_in():
					raise SignedOut
		if status != 200 or len(data) > MAX_FILE:
			raise Unreadable
		return Download(data=base64.urlsafe_b64encode(data))

	async def _bytes(self, number: int, key: str) -> tuple[int, bytes]:
		path = self._address('bytes', key, file=number)
		async with self._turns['bytes']:
			return await self._fetch(path)

	def hidden(self, lines: Sequence[str]) -> list[str]:
		"""The same lines with the student's name, number and e-mail as [본인]."""
		if self._own is None:
			raise SignedOut
		return [self._hide(line) for line in lines]
