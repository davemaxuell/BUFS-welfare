"""What is read when a question needs it, from e-Class's JSON to the facts that may leave. Every name below is fictional."""

import asyncio
import re
import zipfile
from io import BytesIO
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

import pytest

from app.core.browser.container.reads import SignedOut, Unreadable
from app.features.eclass import demo
from app.features.eclass.container.inside import Inside
from app.features.eclass.container.shapes import MAX_FILE, MAX_PAGE, Average, File, Person, Team, Weight
from app.features.eclass.container.site import ADDRESSES, Answer

pytestmark = pytest.mark.asyncio
COURSE = 101
NAME, NUMBER, EMAIL = 'Mina Testperson', '20995555', 'mina.t@example.invalid'
ME = {
	'id': 7,
	'name': NAME,
	'short_name': 'Mina',
	'sortable_name': 'Testperson, Mina',
	'login_id': NUMBER,
	'primary_email': EMAIL,
}
TEACHER, CLASSMATE = '윤가람', '정다온'
PARTS = ('menus', 'files', 'folder', 'boards', 'discussions', 'pages', 'calendar', 'team', 'weights', 'feedback', 'quizzes')


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
	async def instantly(seconds):
		pass

	monkeypatch.setattr('app.features.eclass.container.site.asyncio.sleep', instantly)


def address(part, **ids):
	return ADDRESSES[part].format(**{'course': COURSE, 'page': 1, **ids})


def post(number, name=CLASSMATE, title='질문', content='<p>내용</p>', **extra):
	return {'id': number, 'depth': 0, 'user_name': name, 'title': title, 'content': content, **extra}


def posts(*items, last=1):
	return {'items': list(items), 'pagination': {'last_page': last, 'per_page': 20}}


def attachment(number, name='자료.pdf', size=10, **extra):
	return {'id': number, 'display_name': name, 'size': size, 'url': f'https://x.invalid/?verifier=key{number}', **extra}


def linked(number, name='자료.pdf', key=''):
	return f'<a href="https://canvas.bufs.ac.kr/courses/{COURSE}/files/{number}?verifier={key or f"key{number}"}">{name}</a>'


BOARD = {'id': 11, 'type': 'qna', 'title': '질문 게시판'}
# One good item of every part.
ROOMS = {
	'menus': [{'label': '공지', 'html_url': f'/courses/{COURSE}/announcements'}],
	'files': [{'title': '1주차 자료', 'description': '<p>발표</p>', 'commons_content': {'content_id': 'abc123def'}}],
	'folder': [attachment(71, '일정표.xlsx', created_at='2026-03-02T01:00:00Z')],
	'boards': [BOARD],
	'discussions': [
		{'id': 880, 'title': '첫 토론', 'message': '<p>이야기해요</p>', 'author': {'id': 31, 'display_name': TEACHER}}
	],
	'pages': [{'title': '준비물', 'url': '준비물', 'page_id': 41, 'locked_for_user': False}],
	'calendar': [{'title': '답사', 'start_at': '2026-03-05T05:00:00Z', 'end_at': '2026-03-05T07:00:00Z'}],
	'team': [{'name': '3조', 'users': [{'id': 7, 'name': NAME}, {'id': 21, 'name': CLASSMATE}]}],
	'weights': [
		{
			'name': '과제',
			'group_weight': 30,
			'assignments': [{'id': 501, 'score_statistics': {'min': 1.0, 'mean': 7.5, 'max': 10.0}}],
		}
	],
	'feedback': [
		{
			'assignment': {'name': '보고서', 'points_possible': 10, 'rubric': [{'id': 'c1', 'description': '근거', 'points': 5}]},
			'workflow_state': 'graded',
			'grade': '8',
			'rubric_assessment': {'c1': {'points': 4, 'comments': '출처를 적어요'}},
			'submission_comments': [{'author_id': 31, 'author_name': TEACHER, 'comment': '잘 썼어요'}],
		}
	],
	'quizzes': [{'title': '퀴즈 1', 'time_limit': 15, 'allowed_attempts': -1, 'question_count': 5, 'cant_go_back': True}],
}


def school(**rooms):
	"""What e-Class answers about one class. A part that is not given holds one good item."""
	rooms = {**ROOMS, **rooms}
	answers = {
		address('me'): ME,
		address('classes'): [{'id': COURSE, 'teachers': [{'display_name': TEACHER}], 'apply_assignment_group_weights': True}],
		address('posts', board=11): posts(post(1)),
		address('inbox'): [],
	}
	for part, held in rooms.items():
		answers[address(part)] = held
	return answers


class Eclass:
	"""Answers from a table. A value can also be a status, a failure or 'never'."""

	def __init__(self, answers, files=None):
		self.answers, self.files, self.asked = answers, files or {}, []

	async def get(self, path):
		self.asked.append(path)
		held = self.answers.get(re.sub(r'[?&]verifier=[^&]*$', '', path), (404, None))
		if held == 'never':
			await asyncio.Event().wait()
		if isinstance(held, OSError):
			raise held
		return held if isinstance(held, tuple) else (200, held)

	async def fetch(self, path):
		self.asked.append(path)
		held = self.files.get(int(path.split('/')[2]), (404, b''))
		if held == 'never':
			await asyncio.Event().wait()
		return held if isinstance(held, tuple) else (200, held)

	def site(self):
		return Inside(self.get, self.fetch)


async def details(**rooms):
	return await Eclass(school(**rooms)).site().details(COURSE)


def sizes(found):
	fields = ('menus', 'materials', 'stored', 'posts', 'pages', 'teams', 'weights', 'averages', 'feedback', 'quizzes')
	return {field: len(getattr(found, field)) for field in fields}


WHOLE = {
	'menus': 1,
	'materials': 1,
	'stored': 1,
	# A post of a board, a discussion and an event.
	'posts': 3,
	'pages': 1,
	'teams': 1,
	'weights': 1,
	'averages': 1,
	# A comment and the grading table.
	'feedback': 2,
	'quizzes': 1,
}


async def test_every_part_of_a_class_is_read():
	found = await details()
	assert sizes(found) == WHOLE and not found.unread and not found.closed
	assert (found.materials[0].name, found.materials[0].about, found.materials[0].content) == ('1주차 자료', '발표', 'abc123def')
	assert [(post.kind, post.title, post.id) for post in found.posts] == [
		('post', '질문', 0),
		('discussion', '첫 토론', 880),
		('event', '답사', 0),
	]
	assert found.teams == (Team(name='3조', members=('[본인]', CLASSMATE)),)
	assert found.weights == (Weight(name='과제', percent='30%'),)
	assert found.averages == (Average(task=501, mean='7.5', low='1', high='10'),)
	comment, table = found.feedback
	assert (comment.text, comment.by, comment.staff, comment.place, comment.score) == (
		'잘 썼어요',
		TEACHER,
		True,
		'보고서',
		'8 / 10',
	)
	assert table.text == '근거: 4 / 5 · 출처를 적어요'
	quiz = found.quizzes[0]
	assert (quiz.minutes, quiz.attempts, quiz.questions, quiz.no_way_back, quiz.one_by_one) == (15, None, 5, True, False)


@pytest.mark.parametrize(
	'part, odd',
	[
		('menus', {'label': '밖', 'html_url': 'https://elsewhere.invalid/'}),
		('files', 'text'),
		('folder', 'text'),
		('boards', {'id': 'none'}),
		('discussions', {'id': 'none'}),
		('pages', {'title': '주소 없음'}),
		('calendar', {'child_events': 'x', 'hidden': True}),
		('team', 7),
		('weights', {'group_weight': 5}),
		('feedback', 'text'),
		('quizzes', {'title': '이상', 'time_limit': 'long'}),
	],
)
async def test_an_item_in_an_unexpected_shape_is_named_and_all_others_still_count(part, odd):
	found = await details(**{part: [*ROOMS[part], odd]})
	assert found.unread == (part,) and not found.closed
	assert sizes(found) == WHOLE


@pytest.mark.parametrize('part', PARTS)
async def test_a_part_that_answers_with_something_else_is_unread_and_the_others_stay(part):
	found = await details(**{part: {'message': 'unexpected'}})
	assert found.unread == (part,)
	assert sum(sizes(found).values()) < sum(WHOLE.values())


@pytest.mark.parametrize(
	'answer, where',
	[
		((401, None), 'closed'),
		((403, {'status': 'unauthorized'}), 'closed'),
		((404, None), 'closed'),
		((500, None), 'unread'),
		((429, None), 'unread'),
		((403, None), 'unread'),
		(OSError('reset'), 'unread'),
		('never', 'unread'),
	],
	ids=['401', '403', '404', '500', '429', '403-asked-too-often', 'no-reply', 'never'],
)
async def test_a_part_that_is_refused_is_closed_and_one_that_fails_is_unread(answer, where, monkeypatch):
	monkeypatch.setattr('app.features.eclass.container.inside.PART_SECONDS', 0.3)
	async with asyncio.timeout(5):
		found = await details(quizzes=answer, pages=answer)
	assert getattr(found, where) == ('pages', 'quizzes')
	assert not getattr(found, 'unread' if where == 'closed' else 'closed')
	assert sizes(found) == {**WHOLE, 'pages': 0, 'quizzes': 0}


@pytest.mark.parametrize('count, unread', [(3, ()), (4, ('boards',))])
async def test_a_board_is_read_up_to_three_pages_and_says_when_it_has_more(count, unread):
	pinned = post(999, title='공지')
	answers = school()
	for page in range(1, count + 1):
		answers[address('posts', board=11, page=page)] = posts(pinned, post(page), last=count)
	found = await Eclass(answers).site().details(COURSE)
	assert [p.title for p in found.posts if p.kind == 'post'] == ['공지', '질문', '질문', '질문']
	assert found.unread == unread


async def test_what_arrived_of_a_board_stays_when_a_later_page_fails():
	answers = school()
	answers[address('posts', board=11)] = posts(post(1), last=2)
	answers[address('posts', board=11, page=2)] = (500, None)
	found = await Eclass(answers).site().details(COURSE)
	assert found.unread == ('boards',) and [p.kind for p in found.posts][0] == 'post'


async def test_a_board_tells_answers_from_questions_and_keeps_other_students_secrets():
	answers = school(discussions=[], calendar=[])
	answers[address('posts', board=11)] = posts(
		post(1, title='남의 비밀', content='<p>비밀 질문</p>', is_secret=True),
		post(2, TEACHER, title='비밀 답', content='<p>비밀 답변</p>', depth=1),
		post(3, NAME, title='내 비밀', content='<p>내 질문</p>', is_secret=True, is_post_owner=True, comment_count=2),
		post(4, TEACHER, title='내게 답', content='<p>내게 주는 답</p>', depth=1, is_secret=True, attachment_count=1),
		post(5, TEACHER, title='교수 안내', content='<p>모두에게</p>', is_secret=True, created_at='2026-03-02 10:00:00'),
		post(6, title='빈 비밀', content=None, is_secret=True),
		post(7, title='공개 질문', content='<p>모두 보는 질문</p>'),
		post(8, title='비밀 댓글', content='<p>남의 비밀 답변</p>', depth=1, is_secret=True),
		post(9, title='공개 댓글', content='<p>모두 보는 답</p>', depth=1),
	)
	found = (await Eclass(answers).site().details(COURSE)).posts
	assert [(p.kind, p.title, p.by, p.text, p.secret) for p in found] == [
		# Who wrote a secret is known, so that the name can be hidden where the title holds it.
		('post', '남의 비밀', CLASSMATE, '', True),
		('reply', '비밀 답', TEACHER, '', True),
		('post', '내 비밀', '[본인]', '내 질문', False),
		('reply', '내게 답', TEACHER, '내게 주는 답', False),
		('post', '교수 안내', TEACHER, '모두에게', False),
		('post', '빈 비밀', CLASSMATE, '', True),
		('post', '공개 질문', CLASSMATE, '모두 보는 질문', False),
		('reply', '비밀 댓글', CLASSMATE, '', True),
		('reply', '공개 댓글', CLASSMATE, '모두 보는 답', False),
	]
	assert [p.staff for p in found] == [p.by == TEACHER for p in found]
	assert (found[2].replies, found[3].attached, found[3].embedded) == (2, 1, 0)
	assert found[4].at.isoformat() == '2026-03-02T10:00:00+09:00' and found[0].at is None


@pytest.mark.parametrize('open_too, told', [(True, ('unread', 1)), (False, ('closed', 0))], ids=['one-of-two', 'all'])
async def test_a_closed_board_does_not_close_the_others(open_too, told):
	boards = [{'id': 12, 'title': '닫힌 게시판'}, *([BOARD] if open_too else [])]
	answers = school(boards=boards, discussions=[], calendar=[])
	answers[address('posts', board=12)] = (403, {'status': 'unauthorized'})
	found = await Eclass(answers).site().details(COURSE)
	field, posted = told
	assert getattr(found, field) == ('boards',) and len(found.posts) == posted
	assert not getattr(found, 'closed' if field == 'unread' else 'unread')


async def test_a_discussion_says_when_it_takes_no_answers_and_when_the_students_own_comes_first():
	topics = [{'id': 1}, {'id': 2, 'locked': True}, {'id': 3, 'locked_for_user': True}, {'id': 4, 'user_can_see_posts': False}]
	found = (await details(discussions=topics, boards=[], calendar=[])).posts
	assert [(p.locked, p.own_first) for p in found] == [(False, False), (True, False), (True, False), (False, True)]


async def test_an_event_of_a_whole_day_has_no_time():
	day = {'title': '학회', 'start_at': '2026-03-04T15:00:00Z', 'end_at': '2026-03-04T15:00:00Z', 'all_day': True}
	event = (await details(calendar=[day], boards=[], discussions=[])).posts[0]
	assert event.whole_day and event.until is None and event.at.isoformat() == '2026-03-04T15:00:00+00:00'


def written(body='<p>학생증을 가져오세요</p>', **extra):
	"""The newest text of a page, as its history gives it."""
	return {
		'title': '준비물',
		'body': body,
		'updated_at': '2026-03-02T01:00:00Z',
		'edited_by': {'id': 31, 'display_name': TEACHER},
		**extra,
	}


def in_a_lesson(number=41, slug='junbimul', module=14, item=7015):
	"""The lesson list of a class whose only item is a page."""
	page = {'module_item_id': item, 'content_type': 'wiki_page', 'content_id': number, 'title': '준비물'}
	return [{'module_id': module, 'title': '3주차', 'module_items': [{**page, 'content_data': {'url': slug}}]}]


async def test_a_page_is_read_from_its_history_with_its_files_and_who_changed_it():
	answers = school(pages=[{'title': '준비물', 'url': '3주차/준비물?', 'page_id': 41, 'locked_for_user': False}])
	answers[address('page', slug='3%EC%A3%BC%EC%B0%A8%2F%EC%A4%80%EB%B9%84%EB%AC%BC%3F')] = written(
		f'<p>학생증</p>{linked(6)}<iframe src="https://elsewhere.invalid"></iframe>'
	)
	eclass = Eclass(answers, {6: b'data'})
	site = eclass.site()
	page = (await site.details(COURSE)).pages[0]
	eclass.asked.clear()
	[found] = (await site.page(COURSE, page.id)).posts
	assert (found.kind, found.title, found.by, found.staff, found.text, found.embedded) == (
		'page',
		'준비물',
		TEACHER,
		True,
		'학생증\n자료.pdf',
		1,
	)
	assert found.files == (File(id=6, name='자료.pdf'),) and found.at.isoformat() == '2026-03-02T01:00:00+00:00'
	assert [path.split('/pages/')[1].split('/', 1)[1] for path in eclass.asked] == ['revisions/latest']


@pytest.mark.parametrize(
	'item, shown',
	[
		({'content_details': {'locked_for_user': False}}, True),
		({'content_details': {'locked_for_user': True, 'lock_info': {}}}, False),
		({'content_details': {}}, False),
		({'id': 7015}, False),
		((404, None), False),
		((500, None), False),
	],
	ids=['open', 'locked', 'no-word-about-a-lock', 'no-details', 'gone', 'fails'],
)
async def test_a_page_in_a_lesson_is_read_only_once_eclass_says_that_it_is_open(item, shown):
	answers = school(pages=(404, None))
	answers |= {
		address('courses'): [{'id': COURSE, 'name': '바다와 문화'}],
		address('lessons'): in_a_lesson(),
		address('item', module=14, item=7015): item,
		address('page', slug='junbimul'): written(),
	}
	eclass = Eclass(answers)
	site = eclass.site()
	task = (await site.overview()).tasks[0]
	assert (task.kind, task.page, task.item, task.place) == ('page', 41, 7015, '3주차')
	if shown:
		assert (await site.page(COURSE, 41)).posts[0].text == '학생증을 가져오세요'
	else:
		with pytest.raises(Unreadable):
			await site.page(COURSE, 41)
	assert (address('page', slug='junbimul') in eclass.asked) == shown


async def test_a_page_that_is_locked_or_that_no_list_named_is_not_asked_for():
	pages = [
		{'title': '잠긴 글', 'url': 'locked', 'page_id': 42, 'locked_for_user': True},
		{'title': '알 수 없는 글', 'url': 'unsure', 'page_id': 43},
		{'title': '이상한 주소', 'url': '..', 'page_id': 44, 'locked_for_user': False},
	]
	eclass = Eclass(school(pages=pages))
	site = eclass.site()
	found = (await site.details(COURSE)).pages
	assert [(page.label, page.id) for page in found] == [('잠긴 글', None), ('알 수 없는 글', None), ('이상한 주소', None)]
	eclass.asked.clear()
	for number in (42, 43, 44, 45):
		with pytest.raises(Unreadable):
			await site.page(COURSE, number)
	with pytest.raises(Unreadable):
		await site.page(COURSE + 1, 42)
	assert not eclass.asked


@pytest.mark.parametrize(
	'answer',
	[(403, {'status': 'unauthorized'}), (500, None), {'title': '제목뿐'}, 'text'],
	ids=['refused', 'fails', 'no-text', 'odd'],
)
async def test_a_page_that_does_not_arrive_is_unreadable(answer):
	answers = school(pages=[{'title': '글', 'url': 'p', 'page_id': 41, 'locked_for_user': False}])
	answers[address('page', slug='p')] = answer
	site = Eclass(answers).site()
	await site.details(COURSE)
	with pytest.raises(Unreadable):
		await site.page(COURSE, 41)


async def test_a_long_page_is_read_further_than_a_notice():
	answers = school(pages=[{'title': '글', 'url': 'p', 'page_id': 41, 'locked_for_user': False}])
	answers[address('page', slug='p')] = written('<p>' + '가' * (MAX_PAGE - 1) + '</p>')
	site = Eclass(answers).site()
	await site.details(COURSE)
	[whole] = (await site.page(COURSE, 41)).posts
	answers[address('page', slug='p')] = written('<p>' + '가' * (MAX_PAGE + 1) + '</p>')
	[cut] = (await site.page(COURSE, 41)).posts
	assert (len(whole.text), whole.cut, len(cut.text), cut.cut) == (MAX_PAGE - 1, False, MAX_PAGE, True)


async def test_the_list_of_pages_is_linked_when_a_page_address_holds_the_name():
	found = await details(pages=[{'title': '면담', 'url': 'mina-testperson-면담'}, {'title': '안내', 'url': '1주차-안내'}])
	assert [page.path for page in found.pages] == [
		f'/courses/{COURSE}/pages',
		f'/courses/{COURSE}/pages/1%EC%A3%BC%EC%B0%A8-%EC%95%88%EB%82%B4',
	]


# Messages and the answers of a discussion.


def thread_row(number, **extra):
	return {
		'id': number,
		'subject': '면담',
		'last_message': '내일 만나요',
		'last_message_at': '2026-03-02T01:00:00Z',
		'message_count': 3,
		'context_code': f'course_{COURSE}',
		'context_name': '바다와 문화',
		'participants': [{'id': 31, 'name': TEACHER}, {'id': 7, 'name': NAME}],
		'audience': [31],
		**extra,
	}


def message(number, author, body, at, **extra):
	return {'id': number, 'author_id': author, 'body': body, 'created_at': f'2026-03-0{at}T01:00:00Z', **extra}


async def test_the_inbox_names_who_each_thread_is_with_and_how_much_is_not_shown():
	answers = school()
	answers[address('inbox')] = [thread_row(1), thread_row(2, context_code=None, participants=[], audience=[]), 'odd']
	found = await Eclass(answers).site().inbox(1)
	assert [(p.id, p.by, p.staff, p.replies, p.course, p.text) for p in found.posts] == [
		(1, TEACHER, True, 2, COURSE, '내일 만나요'),
		(2, '', False, 2, None, '내일 만나요'),
	]
	assert found.more


async def test_a_thread_names_everybody_in_it_and_only_the_writer_that_is_certain():
	people = [{'id': 21, 'name': CLASSMATE}, {'id': 31, 'name': TEACHER}, {'id': 7, 'name': NAME}]
	answers = school()
	answers[address('inbox')] = [
		# e-Class does not say which of two people wrote the last message.
		thread_row(1, participants=people, audience=[21, 31]),
		thread_row(2, participants=people, audience=[21], properties=['last_author']),
		thread_row(3, participants=people, audience=[21]),
		# The other one has no name on e-Class any more.
		thread_row(4, participants=people[:1], audience=[21, 99]),
	]
	found = (await Eclass(answers).site().inbox(1)).posts
	teacher, classmate = Person(name=TEACHER, staff=True), Person(name=CLASSMATE)
	assert [(p.by, p.staff, p.others) for p in found] == [
		('', False, (teacher, classmate)),
		('[본인]', False, (classmate,)),
		(CLASSMATE, False, (classmate,)),
		('', False, (classmate,)),
	]


async def test_the_last_words_of_a_thread_can_be_the_students_own_and_can_be_cut():
	rows = [
		thread_row(1, properties=['last_author']),
		thread_row(2, last_message='가' * 97 + '...'),
		thread_row(3, last_message='가' * 96, properties=['attachments']),
	]
	answers = school()
	answers[address('inbox')] = rows
	found = (await Eclass(answers).site().inbox(1)).posts
	assert [(p.by, p.staff, p.cut) for p in found] == [('[본인]', False, False), (TEACHER, True, True), (TEACHER, True, False)]


async def test_the_inbox_is_read_page_by_page_as_eclass_names_them():
	answers = school()
	answers[address('inbox')] = Answer(200, [thread_row(1, workflow_state='unread')], 'bookmark:x')
	answers[address('inbox', page='bookmark%3Ax')] = [thread_row(2, workflow_state='read')]
	site = Eclass(answers).site()
	with pytest.raises(Unreadable):
		# Nobody knows its name before the first page was read.
		await site.inbox(2)
	first, second = await site.inbox(1), await site.inbox(2)
	assert [(post.id, post.unread) for post in (*first.posts, *second.posts)] == [(1, True), (2, False)]
	assert (first.older, second.older, first.more, second.more) == (True, False, False, False)
	for page in (0, 3):
		with pytest.raises(Unreadable):
			await site.inbox(page)


async def test_the_file_menu_gives_what_the_class_shows_and_a_shut_one_is_no_gap():
	hidden = attachment(72, '정답.pdf', hidden_for_user=True)
	found = await details(folder=[*ROOMS['folder'], hidden])
	assert [(file.id, file.name, file.at.isoformat()) for file in found.stored] == [
		(71, '일정표.xlsx', '2026-03-02T01:00:00+00:00')
	]
	shut = await details(folder=(401, None))
	assert not shut.stored and not shut.unread and not shut.closed
	assert (await details(folder=(500, None))).unread == ('folder',)


async def test_an_inbox_that_does_not_answer_is_unreadable_and_not_empty():
	answers = school()
	del answers[address('inbox')]
	with pytest.raises(Unreadable):
		await Eclass(answers).site().inbox(1)


async def test_a_thread_reads_oldest_first_and_marks_the_students_own_messages():
	answers = school()
	answers[address('thread', thread=5)] = {
		'subject': '면담',
		'context_code': f'course_{COURSE}',
		'participants': [{'id': 31, 'name': TEACHER}, {'id': 7, 'name': 'Other Display Name'}],
		'messages': [
			message(2, 7, '네, 갈게요.\n수고하세요.', 3),
			message(
				1,
				31,
				'금요일에 만나요.',
				2,
				attachments=[attachment(61, '안내.docx')],
				forwarded_messages=[message(0, 31, '처음 안내', 1)],
			),
		],
	}
	found = await Eclass(answers).site().thread(5)
	assert [(p.by, p.staff, p.text) for p in found.posts] == [
		(TEACHER, True, '처음 안내'),
		(TEACHER, True, '금요일에 만나요.'),
		('[본인]', False, '네, 갈게요.\n수고하세요.'),
	]
	assert found.posts[1].files == (File(id=61, name='안내.docx'),) and not found.more


async def test_the_answers_of_a_discussion_come_in_reading_order():
	answers = school()
	answers[address('replies', topic=880)] = {
		'participants': [{'id': 21, 'display_name': CLASSMATE}, {'id': 31, 'display_name': TEACHER}],
		'view': [
			{
				'id': 1,
				'user_id': 21,
				'message': '<p>첫째</p>',
				'replies': [{'id': 2, 'user_id': 31, 'message': '<p>첫째의 답</p>', 'attachment': attachment(62)}],
			},
			{'id': 3, 'deleted': True, 'replies': [{'id': 4, 'user_id': 7, 'message': f'<p>{NAME} 입니다</p>'}]},
			{'id': 5, 'user_id': 21, 'message': '<p>둘째</p>'},
		],
	}
	found = await Eclass(answers).site().replies(COURSE, 880)
	assert [(p.by, p.text) for p in found.posts] == [
		(CLASSMATE, '첫째'),
		(TEACHER, '첫째의 답'),
		('[본인]', '[본인] 입니다'),
		(CLASSMATE, '둘째'),
	]
	assert found.posts[1].staff and found.posts[1].files == (File(id=62, name='자료.pdf'),) and not found.more


async def test_a_very_long_discussion_is_cut_and_says_so():
	answers = school()
	answers[address('replies', topic=880)] = {'view': [{'id': n, 'message': '글'} for n in range(1, 260)]}
	found = await Eclass(answers).site().replies(COURSE, 880)
	assert (len(found.posts), found.more) == (200, True)


# Files.


async def met(files, *, text='', listed=(), answers=None):
	"""A site that has seen these files in a discussion."""
	held = school(discussions=[{'id': 880, 'message': text, 'attachments': list(listed)}], boards=[])
	held.update(answers or {})
	eclass = Eclass(held, files)
	site = eclass.site()
	await site.details(COURSE)
	eclass.asked.clear()
	return site, eclass


async def test_a_listed_file_is_fetched_without_asking_about_it_again():
	site, eclass = await met({5: b'%PDF bytes'}, listed=[attachment(5)])
	assert (await site.file(5)).data == b'%PDF bytes'
	assert eclass.asked == ['/files/5/download?download_frd=1&preview=1&verifier=key5']


async def test_a_linked_file_is_asked_about_first_for_its_size():
	site, eclass = await met(
		{6: b'data'}, text=linked(6), answers={address('file', file=6): {'size': 4, 'locked_for_user': False}}
	)
	assert (await site.file(6)).data == b'data'
	assert eclass.asked == ['/api/v1/files/6?verifier=key6', '/files/6/download?download_frd=1&preview=1&verifier=key6']


async def test_a_file_that_eclass_never_showed_is_not_asked_for():
	site, eclass = await met({9: b'x'}, listed=[attachment(5)])
	with pytest.raises(Unreadable):
		await site.file(9)
	assert eclass.asked == []


@pytest.mark.parametrize(
	'listed, info',
	[
		(attachment(5, size=MAX_FILE + 1), None),
		(attachment(5, locked_for_user=True), None),
		(None, {'size': MAX_FILE + 1}),
		(None, {'size': 4, 'locked_for_user': True}),
		(None, {'message': 'no size'}),
		(None, (403, None)),
	],
	ids=['large-in-list', 'locked-in-list', 'large', 'locked', 'no-size', 'refused'],
)
async def test_a_large_or_locked_file_is_not_downloaded(listed, info):
	answers = {} if info is None else {address('file', file=5): info}
	site, eclass = await met({5: b'data'}, listed=[listed] if listed else [], text='' if listed else linked(5), answers=answers)
	with pytest.raises(Unreadable):
		await site.file(5)
	assert not [path for path in eclass.asked if path.startswith('/files/')]


@pytest.mark.parametrize(
	'answer', [(302, b''), (404, b''), b'x' * (MAX_FILE + 1), 'never'], ids=['redirect', 'gone', 'larger-than-said', 'never']
)
async def test_a_file_that_does_not_arrive_whole_is_unreadable(answer, monkeypatch):
	monkeypatch.setattr('app.features.eclass.container.inside.FILE_SECONDS', 0.3)
	site, _ = await met({5: answer}, listed=[attachment(5)])
	async with asyncio.timeout(5):
		with pytest.raises(Unreadable):
			await site.file(5)


async def test_a_file_after_the_sign_in_ended_says_signed_out():
	site, eclass = await met({5: (302, b'')}, listed=[attachment(5)])
	eclass.answers[address('me')] = (401, None)
	with pytest.raises(SignedOut):
		await site.file(5)


@pytest.mark.parametrize('key', ['a%26preview%3D0', 'a/b', 'a%20b', 'x' * 65])
async def test_a_verifier_that_is_not_plain_is_left_out_of_the_address(key):
	site, eclass = await met({5: b'data'}, text=linked(5, key=key), answers={address('file', file=5): {'size': 4}})
	assert (await site.file(5)).data == b'data'
	assert eclass.asked == ['/api/v1/files/5', '/files/5/download?download_frd=1&preview=1']


@pytest.mark.parametrize(
	'href',
	[
		'https://elsewhere.invalid/files/5',
		'//commons.bufs.ac.kr/files/5',
		'/files/5/../../courses/1/quizzes/2',
		'/courses/101/quizzes/5',
		'/files/0',
		'http://[',
	],
)
async def test_a_link_that_is_no_file_of_eclass_gives_nothing_to_fetch(href):
	site, eclass = await met({5: b'data'}, text=f'<a href="{href}">자료</a>')
	with pytest.raises(Unreadable):
		await site.file(5)
	assert eclass.asked == []


async def test_the_verifier_of_a_file_never_leaves_in_a_text():
	text = (
		f'{linked(5, key="SECRETKEY")} <a href="/files/6?verifier=SECRETKEY"></a>'
		'<img src="/files/7/preview?verifier=SECRETKEY"><p>https://canvas.bufs.ac.kr/files/8?verifier=SECRETKEY&amp;wrap=1</p>'
		'<a href="https://canvas.bufs.ac.kr/courses/1/files?verifier=SECRETKEY">폴더</a>'
	)
	found = await details(discussions=[{'id': 880, 'message': text}])
	discussion = next(p for p in found.posts if p.kind == 'discussion')
	assert [(file.id, file.name, file.picture) for file in discussion.files] == [
		(5, '자료.pdf', False),
		(6, '2', False),
		(7, '3', True),
	]
	assert 'SECRETKEY' not in found.model_dump_json()


# What may be asked for, and what may leave.

FORBIDDEN = (
	r'include\[\]=body',
	r'/pages/(?![^/?]+/revisions/latest$)',
	r'/modules/(?!\d+/items/\d+\?include\[\]=content_details$)\d',
	r'/conversations/(?!\d+\?auto_mark_as_read=false$)\d',
	r'/quizzes/',
	r'/submissions/\d',
	r'/assignments/\d',
	r'/learningx/lti/',
	r'commons\.bufs',
	r'/files/\d+/download(?!.*[?&]preview=1(&|$))',
)


async def everything(eclass):
	"""One reading of all there is, the way questions would lead to it."""
	site = eclass.site()
	snapshot = await site.overview()
	found = [snapshot, *[await site.details(course.id) for course in snapshot.courses]]
	inbox = await site.inbox(1)
	found += [inbox, *[await site.thread(post.id) for post in inbox.posts]]
	topics = [post for part in found[1 : len(snapshot.courses) + 1] for post in part.posts if post.kind == 'discussion']
	found += [await site.replies(topic.course, topic.id) for topic in topics]
	pages = {(task.course, task.page) for task in snapshot.tasks if task.kind == 'page'}
	pages |= {(part.course, page.id) for part in found[1 : len(snapshot.courses) + 1] for page in part.pages if page.id}
	found += [await site.page(*page) for page in sorted(pages)]
	for number in sorted({file.id for part in found for file in files_of(part)}):
		await site.file(number)
	return found


def files_of(part):
	yield from getattr(part, 'stored', ())
	for field in ('notices', 'tasks', 'posts', 'feedback', 'quizzes'):
		for item in getattr(part, field, ()):
			yield from item.files
	for course in getattr(part, 'courses', ()):
		yield from course.about.files


async def test_a_full_reading_asks_for_nothing_that_eclass_would_record():
	eclass = Eclass({})
	eclass.answers = demo.answers()
	eclass.files = {number: data for number, (_, _, data) in demo._files().items()}
	found = await everything(eclass)
	assert len(found) > 10 and len([path for path in eclass.asked if path.startswith('/files/')]) == len(eclass.files)
	# The list of pages says that the third one is locked.
	assert len([path for path in eclass.asked if path.endswith('/revisions/latest')]) == len(demo._pages()) - 1
	for path in eclass.asked:
		assert not [pattern for pattern in FORBIDDEN if re.search(pattern, path)], path
		if path.startswith('/files/'):
			assert parse_qs(urlsplit(path).query)['preview'] == ['1']


async def test_the_students_name_number_and_email_never_leave_any_reading():
	me = f'{NAME} {NUMBER} {EMAIL}'
	file = attachment(5, f'Mina_Testperson_{NUMBER}.pdf')
	text = f'<p>{me}</p>{linked(6, me)}<img src="/files/7/preview" alt="{me}">'
	answers = school(
		menus=[{'label': me, 'html_url': f'/courses/{COURSE}/grades'}],
		files=[{'title': f'{me}.pdf', 'description': me}],
		boards=[{**BOARD, 'title': me}],
		discussions=[{'id': 880, 'title': me, 'message': text, 'author': {'id': 7, 'display_name': me}}],
		pages=[{'title': me, 'url': f'{NUMBER}-note', 'page_id': 41, 'locked_for_user': False}],
		calendar=[{'title': me, 'location_name': me, 'description': text}],
		team=[{'name': f"{NAME}'s team", 'users': [{'id': 7, 'name': 'Another Name'}, {'id': 9, 'name': NAME}]}],
		weights=[{'name': me, 'group_weight': 5}],
		feedback=[
			{
				'assignment': {'name': me, 'rubric': [{'id': 'c', 'description': me}]},
				'rubric_assessment': {'c': {'comments': me}},
				'submission_comments': [{'author_id': 7, 'author_name': me, 'comment': me, 'attachments': [file]}],
			}
		],
		quizzes=[{'title': me, 'description': text}],
	)
	answers[address('posts', board=11)] = posts(post(1, me, me, f'<p>{me}</p>'), post(2, 'x', me, me, is_post_owner=True))
	answers[address('inbox')] = [thread_row(1, subject=me, last_message=me, context_name=me, audience=[7])]
	answers[address('thread', thread=1)] = {
		'subject': me,
		'context_name': me,
		'participants': [{'id': 7, 'name': me}],
		'messages': [message(1, 7, f'{me}\n{me}', 1, attachments=[file])],
	}
	answers[address('replies', topic=880)] = {
		'participants': [{'id': 7, 'display_name': me}],
		'view': [{'id': 1, 'user_id': 7, 'message': text, 'attachment': file}],
	}
	answers[address('page', slug=f'{NUMBER}-note')] = written(text, title=me, edited_by={'id': 7, 'display_name': 'Another Name'})
	site = Eclass(answers).site()
	found = [await site.details(COURSE), await site.inbox(1), await site.thread(1), await site.replies(COURSE, 880)]
	found.append(await site.page(COURSE, 41))
	details_, inbox, thread, replies, page = found
	assert not details_.unread and not details_.closed
	assert details_.teams[0].members == ('[본인]', '[본인]')
	assert [p.by for p in (*thread.posts, *replies.posts, *page.posts)] == ['[본인]'] * 3
	assert {p.by for p in details_.posts if p.kind == 'post'} == {'[본인] [본인] [본인]', '[본인]'}
	lines = site.hidden([me, '', f'학번 {NUMBER}', 'Testperson, Mina 학생'])
	assert lines == ['[본인] [본인] [본인]', '', '학번 [본인]', '[본인] 학생']
	out = ''.join(part.model_dump_json() for part in found).casefold()
	for private in (NAME, NUMBER, EMAIL, 'testperson', 'mina_', 'mina '):
		assert private.casefold() not in out, private


async def test_nothing_is_read_or_hidden_for_someone_who_is_not_signed_in():
	asked = []

	async def get(path):
		asked.append(path)
		return 401, None

	site = Inside(get, None)
	reads = (site.details(COURSE), site.inbox(1), site.thread(1), site.replies(COURSE, 1), site.page(COURSE, 1), site.file(1))
	for read in reads:
		with pytest.raises(SignedOut):
			await read
	with pytest.raises(SignedOut):
		site.hidden(['text'])
	assert {urlsplit(path).path for path in asked} == {'/api/v1/users/self/profile'}


async def test_a_file_stays_only_unreadable_when_the_sign_in_cannot_be_checked():
	site, eclass = await met({5: (302, b'')}, listed=[attachment(5)])
	eclass.answers[address('me')] = OSError('down')
	with pytest.raises(Unreadable):
		await site.file(5)


async def test_a_thread_with_very_many_forwarded_messages_is_cut_and_says_so():
	answers = school()
	forwarded = [message(number, 31, '전달', 1) for number in range(250)]
	first = message(900, 31, '맨 위', 2, forwarded_messages=forwarded)
	answers[address('thread', thread=5)] = {'messages': [first, *[message(n, 31, '뒤', 3) for n in range(230)]]}
	found = await Eclass(answers).site().thread(5)
	assert (len(found.posts), found.more) == (200, True)


async def test_messages_do_not_wait_long_for_the_names_of_the_teachers(monkeypatch):
	monkeypatch.setattr('app.features.eclass.container.inside.STAFF_SECONDS', 0.3)
	answers = school()
	answers[address('classes')] = 'never'
	answers[address('inbox')] = [thread_row(1)]
	async with asyncio.timeout(5):
		found = await Eclass(answers).site().inbox(1)
	assert [(p.by, p.staff) for p in found.posts] == [(TEACHER, False)]


@pytest.mark.parametrize('read', ['inbox', 'thread', 'replies', 'page'])
async def test_a_read_of_messages_ends_by_itself(read, monkeypatch):
	monkeypatch.setattr('app.features.eclass.container.inside.MESSAGE_SECONDS', 0.3)
	monkeypatch.setattr('app.features.eclass.container.inside.LIST_SECONDS', 0.3)
	answers = school()
	answers.update({address('inbox'): 'never', address('thread', thread=1): 'never', address('replies', topic=1): 'never'})
	answers[address('page', slug='%EC%A4%80%EB%B9%84%EB%AC%BC')] = 'never'
	site = Eclass(answers).site()
	await site.details(COURSE)
	calls = {
		'inbox': lambda: site.inbox(1),
		'thread': lambda: site.thread(1),
		'replies': lambda: site.replies(COURSE, 1),
		'page': lambda: site.page(COURSE, 41),
	}
	async with asyncio.timeout(5):
		with pytest.raises(Unreadable):
			await calls[read]()


# The made-up student.


async def test_the_demonstration_has_something_in_every_room_and_nothing_that_fails():
	site = Inside(demo.get, demo.fetch)
	snapshot = await site.overview()
	classes = [await site.details(course.id) for course in snapshot.courses]
	assert all(course.described for course in snapshot.courses)
	assert not snapshot.gaps and not any(c.unread or c.closed for c in classes)
	assert all(sum(map(len, (getattr(c, field) for c in classes))) for field in WHOLE)
	inbox = await site.inbox(1)
	assert len(inbox.posts) == 5 and inbox.older and len((await site.inbox(2)).posts) == 1
	assert len((await site.replies(demo.SEA, 880)).posts) == 2
	open_pages = [page.id for part in classes for page in part.pages if page.id]
	assert open_pages == [demo.PACKING, demo.MANNERS]
	assert all([(await site.page(demo.SEA, number)).posts[0].text for number in open_pages])
	assert (await site.file(demo.TEAM_PICTURE)).data.startswith(b'\x89PNG')


async def test_the_demonstration_answers_for_the_course_plan_and_the_class_documents():
	snapshot = await Inside(demo.get, demo.fetch).overview()
	plan = re.search(r'https://sugang\S+?gyosuCd=', snapshot.courses[0].about.text)[0]
	page = (await demo.public(plan)).decode()
	data = ElementTree.fromstring(await demo.public(re.search(r"'/rfn \[(\S+?)\]'", page)[1]))
	assert data.findtext('row/GYOGWAMOK_CD') == demo.PLAN_CODE and data.findtext('row/F_JUCHA15')
	for content in (demo.SLIDES, demo.READING):
		info = ElementTree.fromstring(await demo.public(f'{demo.COMMONS}{demo.DOCUMENT_INFO}?content_id={content}'))
		document = await demo.public(demo.COMMONS + info.findtext('content_playing_info/content_download_uri'))
		with zipfile.ZipFile(BytesIO(document)) as packed:
			assert packed.testzip() is None and '[Content_Types].xml' in packed.namelist()
			for name in packed.namelist():
				ElementTree.fromstring(packed.read(name))
			if content == demo.SLIDES:
				assert {'ppt/presentation.xml', 'ppt/_rels/presentation.xml.rels'} <= set(packed.namelist())
