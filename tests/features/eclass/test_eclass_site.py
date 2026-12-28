"""The reader, from e-Class's JSON to the facts that may leave the container. Every name below is fictional."""

import asyncio
import time
import unicodedata
from datetime import date
from urllib.parse import quote, urlsplit

import pytest

from app.core.browser.container.reads import SignedOut
from app.features.eclass.board import expected
from app.features.eclass.container.shapes import MAX_TEXT, Course, File, Gap, Terms
from app.features.eclass.container.site import ADDRESSES, Answer, Site, identity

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
CLASS = {'id': COURSE, 'name': '바다와 문화', 'term': {'name': '연습 학기', 'start_at': '2026-03-01T00:00:00Z'}}


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
	async def instantly(seconds):
		pass

	monkeypatch.setattr('app.features.eclass.container.site.asyncio.sleep', instantly)


def address(part, course=COURSE, page=1):
	return ADDRESSES[part].format(course=course, page=page)


def school(courses=(CLASS,), classes=(), **parts):
	"""What e-Class answers for one student. A part that is not given is an empty list."""
	answers = {address('me'): ME, address('courses'): list(courses), address('classes'): list(classes)}
	for course in courses:
		for part in ('lessons', 'work', 'notices', 'attendance', 'timetable'):
			answers[address(part, course['id'])] = parts.get(part, [])
	return answers


class Eclass:
	def __init__(self, answers):
		self.answers, self.asked = answers, []

	async def get(self, path):
		self.asked.append(path)
		held = self.answers.get(path, (404, None))
		return held if isinstance(held, tuple) else (200, held)


async def read(**parts):
	return await Site(Eclass(school(**parts)).get).overview()


def lesson(title='1주차', *items):
	return {'title': title, 'module_items': list(items)}


def video(number, title='영상', duration=600, kind='commons', **content):
	return {
		'module_item_id': 7000 + number,
		'content_type': 'attendance_item',
		'title': title,
		'content_data': {
			'item_id': 8000 + number,
			'item_content_type': kind,
			'item_content_data': {'duration': duration} if duration else {},
			'use_attendance': True,
			**content,
		},
	}


def placed(number, content_type, content_id, title='과제'):
	return {'module_item_id': 7000 + number, 'content_type': content_type, 'content_id': content_id, 'title': title}


def work(number, name='과제', how='online_upload', **extra):
	return {'id': number, 'name': name, 'submission_types': [how], **extra}


def notice(number=901, title='안내', message='', **extra):
	return {'id': number, 'title': title, 'message': message, 'created_at': '2026-03-02T01:00:00Z', **extra}


async def test_the_students_name_number_and_email_never_leave_the_reader():
	me = f'{NAME} {NUMBER} {EMAIL}'
	attached = [{'id': 5, 'display_name': f'Mina_Testperson_{NUMBER}.pdf'}, {'id': 6, 'display_name': 'testperson-mina.docx'}]
	linked = f'<a href="/courses/{COURSE}/files/7?verifier=abc">{me}.pdf</a><img src="/files/8/preview" alt="{me}">'
	answers = school(
		courses=({**CLASS, 'name': f'{NAME.upper()} 보충반 {NUMBER}', 'term': {'name': me, 'start_at': '2026-03-01T00:00:00Z'}},),
		classes=[{'id': COURSE, 'syllabus_body': f'<p>{me}</p>', 'teachers': [{'display_name': me}]}],
		lessons=[
			lesson(
				f'{me} 주차',
				{'content_type': 'sub_header', 'title': me},
				video(1, f'{me} 영상'),
				{'module_item_id': 7002, 'content_type': 'wiki_page', 'title': me},
			)
		],
		work=[
			work(
				501,
				f'{me} 과제',
				description=f'<p>{me}</p><p><a href="https://example.invalid/?u={NUMBER}">제출</a></p>{linked}',
				submission={'attachments': attached},
			)
		],
		notices=[notice(title=f'{me} 안내', message=f'<p>{me} 학생, {EMAIL.upper()}</p>', attachments=attached)],
	)
	snapshot = await Site(Eclass(answers).get).overview()
	handed = next(task for task in snapshot.tasks if task.kind == 'assignment')
	assert handed.sent and handed.files and snapshot.notices[0].files and not snapshot.gaps
	out = snapshot.model_dump_json().casefold()
	for private in (NAME, NUMBER, EMAIL, 'Testperson, Mina', 'testperson', 'mina_'):
		assert private.casefold() not in out
	assert '[본인]' in out


@pytest.mark.parametrize('gap', ['  ', '\t ', ' \xa0'], ids=['two-spaces', 'tab-and-space', 'space-and-nbsp'])
async def test_a_name_written_with_extra_space_in_a_title_is_still_hidden(gap):
	answers = school(notices=[notice(title=f'Mina{gap}Testperson 면담')])
	answers[address('me')] = {**ME, 'short_name': NAME, 'sortable_name': NAME}
	title = (await Site(Eclass(answers).get).overview()).notices[0].title
	assert 'Mina' not in title and 'Testperson' not in title


async def test_a_part_that_fails_is_a_gap_and_not_an_empty_list():
	other = {**CLASS, 'id': 102, 'name': '생활 글쓰기'}
	answers = school(courses=(CLASS, other), work=[work(501)])
	del answers[address('work', 102)], answers[address('notices')]
	snapshot = await Site(Eclass(answers).get).overview()
	assert set(snapshot.gaps) == {Gap(course=102, part='work'), Gap(course=COURSE, part='notices')}
	assert [task.course for task in snapshot.tasks] == [COURSE]


@pytest.mark.parametrize('lost', [OSError('reset'), (500, None), (502, None)], ids=['no-reply', '500', '502'])
async def test_a_reply_that_is_lost_once_is_asked_for_again(lost):
	eclass = Eclass(school(work=[work(501)]))
	failed = []

	async def get(path):
		if path == address('work') and not failed:
			failed.append(path)
			if isinstance(lost, OSError):
				raise lost
			return lost
		return await eclass.get(path)

	snapshot = await Site(get).overview()
	assert failed and not snapshot.gaps and [task.id for task in snapshot.tasks] == [501]


async def test_a_part_that_stays_unreachable_is_a_gap():
	eclass = Eclass(school(work=[work(501)]))

	async def get(path):
		if path == address('work'):
			raise OSError('down')
		return await eclass.get(path)

	snapshot = await Site(get).overview()
	assert snapshot.gaps == (Gap(course=COURSE, part='work'),)


async def test_a_session_that_ends_in_the_middle_raises_signed_out():
	eclass = Eclass(school(work=[work(501)]))
	over = []

	async def get(path):
		if path == address('courses'):
			over.append(path)
			return await eclass.get(path)
		return (401, None) if over else await eclass.get(path)

	with pytest.raises(SignedOut):
		await Site(get).overview()


async def test_one_forbidden_list_is_a_gap_while_the_student_is_still_signed_in():
	eclass = Eclass(school())

	async def get(path):
		return (401, None) if path == address('notices') else await eclass.get(path)

	snapshot = await Site(get).overview()
	assert snapshot.gaps == (Gap(course=COURSE, part='notices'),)


async def test_nothing_is_read_for_someone_who_is_not_signed_in():
	asked = []

	async def get(path):
		asked.append(path)
		return 401, None

	with pytest.raises(SignedOut):
		await Site(get).overview()
	assert {urlsplit(path).path for path in asked} == {'/api/v1/users/self/profile'}


@pytest.mark.parametrize('sizes', [(50,), (50, 1), (50, 50, 20), (0, 3)], ids=['one', 'one-more', 'three', 'an-empty-first'])
async def test_a_long_list_is_read_to_its_end_however_few_rows_a_page_has(sizes):
	"""e-Class gives 50 rows a page, whatever was asked for. Only what it calls the next page tells whether there is one."""
	numbers, names = iter(range(1, 1000)), ['1', '2', 'bookmark:WyI&/x"]'][: len(sizes)]
	answers = school()
	for size, name, after in zip(sizes, names, [*names[1:], '']):
		answers[address('work', page=quote(name, safe=''))] = Answer(200, [work(next(numbers)) for _ in range(size)], after)
	snapshot = await Site(Eclass(answers).get).overview()
	assert not snapshot.gaps and [task.id for task in snapshot.tasks] == list(range(1, sum(sizes) + 1))


async def test_a_list_that_never_ends_is_a_gap_and_not_a_silent_cut():
	answers = school(work=Answer(200, [work(1)], '1'))
	snapshot = await Site(Eclass(answers).get).overview()
	assert snapshot.gaps == (Gap(course=COURSE, part='work'),) and not snapshot.tasks


async def test_an_assignment_shown_in_a_lesson_appears_once_and_knows_its_place():
	snapshot = await read(
		lessons=[
			lesson(
				'13주차',
				{'content_type': 'sub_header', 'title': '2차시'},
				placed(8, 'assignment', 501),
				placed(9, 'quiz', 61),
			)
		],
		work=[work(501, '답사 보고서'), work(502, '퀴즈 1', how='online_quiz', quiz_id=61), work(503, '자유 과제')],
	)
	found = {task.id: task for task in snapshot.tasks}
	assert sorted(task.id for task in snapshot.tasks) == [501, 502, 503]
	assert (found[501].place, found[501].item) == ('13주차 · 2차시', 7008)
	assert (found[502].kind, found[502].place, found[502].item) == ('quiz', '13주차 · 2차시', 7009)
	assert (found[503].place, found[503].item) == ('', None)


async def test_a_graded_discussion_shown_in_a_lesson_appears_once():
	sent = {'workflow_state': 'submitted', 'submitted_at': '2026-03-03T01:00:00Z'}
	snapshot = await read(
		lessons=[lesson('3주차', placed(8, 'discussion', 880, '첫 토론'))],
		work=[work(540, '첫 토론', how='discussion_topic', discussion_topic={'id': 880}, submission=sent)],
	)
	assert [(task.title, task.done, task.place) for task in snapshot.tasks] == [('첫 토론', True, '3주차')]


async def test_a_document_is_not_a_video():
	snapshot = await read(lessons=[lesson('1주차', video(1, '강의', duration=1850), video(2, '읽기 자료', duration=None))])
	assert [(task.title, task.kind, task.minutes) for task in snapshot.tasks] == [('강의', 'video', 31), ('읽기 자료', 'file', 0)]


async def test_a_notice_becomes_readable_lines_with_link_addresses_and_a_picture_count():
	html = (
		'<style>p {color: red}</style><h2>기말시험</h2><p>장소는\n   A동 &amp; B동</p><ul><li>필기구</li><li>학생증</li></ul>'
		'<p><a href="https://example.invalid/apply">신청하기</a></p>'
		'<p><a href="https://example.invalid/map">https://example.invalid/map</a></p>'
		'<p><a href="/courses/101/files/1">첨부</a><br>끝</p>'
		'<table><tr><td>날짜</td><td>3일</td></tr></table><p><img src="a.png"><img src="b.png"/></p><script>track()</script>'
	)
	found = (await read(notices=[notice(message=html)])).notices[0]
	assert found.text.split('\n') == [
		'기말시험',
		'장소는 A동 & B동',
		'필기구',
		'학생증',
		'신청하기 (https://example.invalid/apply)',
		'https://example.invalid/map',
		'첨부',
		'끝',
		'날짜 3일',
	]
	assert (found.embedded, found.files) == (2, (File(id=1, name='첨부'),))


async def test_class_days_that_cannot_be_read_are_a_gap_and_the_absence_stays():
	answers = school(attendance=[{'week_position': 3, 'lesson_position': 1, 'attendance_status': 'absent'}])
	del answers[address('timetable')]
	snapshot = await Site(Eclass(answers).get).overview()
	assert [(item.week, item.mark, item.day) for item in snapshot.lessons] == [(3, 'absent', None)]
	assert snapshot.gaps == (Gap(course=COURSE, part='timetable'),)


def hour(position, day, begins='10:00:00', ends='11:00:00', **extra):
	return {'lesson_position': position, 'class_date': day, 'class_start_time': begins, 'class_end_time': ends, **extra}


async def test_every_class_day_is_read_with_its_hours_also_without_a_mark():
	moved = {'makeup_date': '2026-03-13', 'makeup_start_time': '18:00:00', 'makeup_end_time': '19:00:00'}
	same = {'makeup_date': '2026-03-17', 'makeup_start_time': '10:00:00', 'makeup_end_time': '11:00:00'}
	online = {'lesson_position': 2, 'class_date': None, 'display_class_date': '온라인 강좌 1'}
	snapshot = await read(
		timetable=[
			{'week_position': 1, 'lessons': [hour(1, '2026-03-03'), online]},
			{'week_position': 2, 'lessons': [hour(1, '2026-03-10', **moved), hour(2, 'soon'), 'odd', {'lesson_position': 'x'}]},
			{'week_position': 3, 'lessons': [hour(1, '2026-03-17', **same)]},
			{'week_position': 4},
		],
		attendance=[{'week_position': 1, 'lesson_position': 1, 'attendance_status': 'absent'}],
	)
	told = [
		(one.week, one.lesson, one.mark, one.day, one.begins and one.begins.hour, one.ends and one.ends.hour, one.planned)
		for one in snapshot.lessons
	]
	assert told == [
		(1, 1, 'absent', date(2026, 3, 3), 10, 11, None),
		(1, 2, None, None, None, None, None),
		(2, 1, None, date(2026, 3, 13), 18, 19, date(2026, 3, 10)),
		(3, 1, None, date(2026, 3, 17), 10, 11, None),
	]
	assert [one.name for one in snapshot.lessons] == ['', '온라인 강좌 1', '', '']
	# What had an unexpected shape is named, and the rest still counts.
	assert snapshot.gaps == (Gap(course=COURSE, part='timetable'),)


SENT = '2026-03-03T01:00:00Z'
GRADED = {'workflow_state': 'graded', 'submitted_at': None}
ZERO, BLANK = {**GRADED, 'score': 0, 'grade': '0'}, {**GRADED, 'score': None, 'grade': None}
SCORED = {**GRADED, 'score': 18, 'grade': '18'}
HANDED = {'workflow_state': 'submitted', 'submitted_at': SENT}


def case(name, how, submission, done):
	return pytest.param(how, submission, done, id=name)


@pytest.mark.parametrize(
	'how, submission, done',
	[
		case('untouched', 'online_upload', {'workflow_state': 'unsubmitted'}, False),
		case('excused', 'online_upload', {'excused': True}, True),
		case('submitted', 'online_upload', HANDED, True),
		case('submitted-scored-zero', 'online_upload', {**ZERO, 'submitted_at': SENT}, True),
		case('scored-never-submitted', 'online_upload', SCORED, True),
		case('missing-zero', 'online_upload', {**ZERO, 'missing': True}, False),
		case('missing-scored-by-the-site', 'online_upload', {**SCORED, 'score': 2, 'missing': True, 'grader_id': None}, False),
		case('missing-scored-by-a-person', 'online_upload', {**SCORED, 'missing': True, 'grader_id': 31}, True),
		case('called-missing-by-a-person', 'online_upload', {**SCORED, 'late_policy_status': 'missing', 'grader_id': 31}, False),
		case('zero', 'online_upload', ZERO, False),
		case('paper-called-missing', 'on_paper', {**ZERO, 'late_policy_status': 'missing', 'missing': True}, False),
		case('graded-without-score', 'online_upload', BLANK, False),
		case('scored-before-grading-ends', 'online_upload', {'workflow_state': 'pending_review', 'score': 5}, True),
		case('asked-again-after-submitting', 'online_upload', {**HANDED, 'redo_request': True}, False),
		case('asked-again-after-a-score', 'online_upload', {**SCORED, 'redo_request': True}, False),
		case('paper-zero', 'on_paper', ZERO, True),
		case('nothing-to-hand-in-without-score', 'none', BLANK, True),
		case('not-graded-zero', 'not_graded', ZERO, True),
	],
)
async def test_when_an_assignment_counts_as_done(how, submission, done):
	snapshot = await read(work=[work(501, how=how, submission=submission)])
	assert snapshot.tasks[0].done is done


@pytest.mark.parametrize(
	'part, answered, kept',
	[
		('lessons', [lesson('1주차', video(1, '온전한 영상'), {**video(2), 'content_data': {}})], ['온전한 영상', '과제']),
		('work', [work(501, '과제'), work(502, '이상한 날짜', due_at='곧')], ['온전한 영상', '과제']),
		('work', [work(501, '과제'), work(502, '이상한 토론', discussion_topic=7)], ['온전한 영상', '과제', '이상한 토론']),
		('attendance', {'message': 'unexpected'}, ['온전한 영상', '과제']),
		('attendance', {}, ['온전한 영상', '과제']),
	],
	ids=['lesson-item-without-id', 'odd-date', 'odd-discussion', 'attendance-object', 'attendance-empty-object'],
)
async def test_one_item_that_cannot_be_read_is_a_gap_and_the_rest_stays(part, answered, kept):
	other = {**CLASS, 'id': 102, 'name': '생활 글쓰기'}
	record = [{'week_position': 1, 'lesson_position': 1, 'attendance_status': 'attendance'}]
	answers = school(
		courses=(CLASS, other),
		lessons=[lesson('1주차', video(1, '온전한 영상'))],
		work=[work(501, '과제')],
		attendance=record,
	)
	answers[address(part)] = answered
	snapshot = await Site(Eclass(answers).get).overview()
	assert snapshot.gaps == (Gap(course=COURSE, part=part),)
	for course, titles in ((COURSE, kept), (102, ['온전한 영상', '과제'])):
		assert sorted(task.title for task in snapshot.tasks if task.course == course) == sorted(titles)
	assert [item.course for item in snapshot.lessons if item.course == 102] == [102]


async def test_embedded_things_in_an_assignments_instructions_are_counted():
	description = '<p>아래 표를 보고 쓰세요.</p><img src="a.png"><p><img src="b.png"/></p>'
	snapshot = await read(work=[work(501, description=description), work(502, description='<p>글</p>')])
	assert [task.embedded for task in snapshot.tasks] == [2, 0]


async def long_texts(body):
	answers = school(
		notices=[notice(message=f'<p>{body}</p>')],
		work=[work(501, description=f'<p>{body}</p>')],
		classes=[{'id': COURSE, 'syllabus_body': f'<p>{body}</p>'}],
	)
	snapshot = await Site(Eclass(answers).get).overview()
	return [(held.text, held.cut) for held in (snapshot.notices[0], snapshot.tasks[0], snapshot.courses[0].about)]


async def test_text_that_is_cut_for_length_ends_with_a_mark_and_says_so():
	for text, cut in await long_texts('가' * (MAX_TEXT + 1)):
		assert len(text) <= MAX_TEXT and text.endswith('가…') and cut


async def test_text_that_just_fits_is_not_marked_as_cut():
	body = '가' * MAX_TEXT
	assert await long_texts(body) == [(body, False)] * 3


async def title_for(name, title):
	answers = school(notices=[notice(title=title)])
	answers[address('me')] = {**ME, 'name': name, 'short_name': name, 'sortable_name': name}
	return (await Site(Eclass(answers).get).overview()).notices[0].title


@pytest.mark.parametrize(
	'name, title, private',
	[
		pytest.param('한바다', '지도학생한바다님 면담', '한바다', id='three-syllables-inside-a-word'),
		pytest.param('한바다(20990000)', '한바다 면담', '한바다', id='name-stored-with-a-number'),
		pytest.param('이수', '이수 학생 면담', '이수', id='two-syllables-alone'),
		pytest.param('An', '면담 대상 An', 'An', id='short-latin-alone'),
		pytest.param('한바다', '한 바다 학생', '바다', id='with-a-space'),
		pytest.param('SORA TEST NAMI', 'Nami Sora: well done', 'Sora', id='given-name-first'),
		pytest.param('SORA TEST NAMI', 'Ms. Test Nami', 'Nami', id='two-of-three-parts'),
		pytest.param('SORA TEST NAMI', 'soratestnami.docx', 'nami', id='joined-in-a-file-name'),
		pytest.param('TO AN', '면담 대상 To An', 'To An', id='short-parts'),
		pytest.param('Kim An', 'kim an 학생', 'kim', id='short-parts-in-small-letters'),
		pytest.param('Lina', 'lina_hw1.pdf', 'lina', id='one-word-in-small-letters'),
		pytest.param('do van an', 'Do Van An 학생', 'Van', id='stored-in-small-letters'),
		pytest.param('SORA TEST NAMI', 'nami_sora.docx', 'nami', id='two-parts-in-small-letters'),
		pytest.param('SORA TEST NAMI', 'test nami sora 발표', 'sora', id='all-parts-in-small-letters-and-another-order'),
		pytest.param('LI KE', 'LiKe_HW1.pdf와 li ke', 'K', id='short-parts-joined-with-capitals'),
		pytest.param('SORA TEST NAMI', '20990000SoraTestNami_HW1.pdf', 'Nami', id='right-after-the-number'),
		pytest.param('SORA TEST NAMI', 'HW1SoraTestNami2.pdf', 'Sora', id='between-digits'),
		pytest.param('KIM MIN JI', 'Minji Kim 발표', 'Minji', id='given-name-first-and-joined'),
		pytest.param('KIM MIN JI', 'minji kim 발표', 'minji', id='the-same-in-small-letters'),
		pytest.param('KIM MIN JI', 'minji-kim.pdf', 'minji', id='the-same-in-a-file-name'),
		pytest.param('TRAN THI THU HA', 'Thuha Tran', 'Thuha', id='three-of-four-parts'),
		pytest.param('DO VAN AN', 'what to do. An Do', 'An', id='after-a-word-that-is-a-part-too'),
		pytest.param('NGUYEN THI HOA', 'Nguyễn Thị Hoa 학생', 'Hoa', id='with-its-accents'),
		pytest.param('NGUYEN THI HOA', 'FinalNguyenHoaReport.pdf', 'Hoa', id='inside-a-joined-file-name'),
		pytest.param("O'BRIEN PAT", 'Pat O’Brien', 'Brien', id='with-an-apostrophe'),
		pytest.param('한바다 Hanna Test', '한바다 님, Test Hanna', '바다', id='in-two-scripts'),
		pytest.param('KIM MINJI', 'Kim Min-ji 발표', 'Min', id='stored-joined-and-written-in-syllables'),
		pytest.param('KIM AYOUNG', 'A-young Kim', 'young', id='with-a-syllable-of-one-letter'),
		pytest.param('KIM JIA', '20990000_Kim Ji-a_HW1.pdf', 'Ji', id='ending-in-one-letter'),
		pytest.param('TO`LQIN G`ANIYEV', 'To`lqin G`aniyev', 'aniyev', id='with-the-sign-of-uzbek-names'),
		pytest.param('KARIMOV JORABEK', 'Karimov Jo‘rabek', 'rabek', id='with-a-sign-that-is-not-stored'),
		pytest.param('DO VAN AN', 'BàiTậpĐỗVănAnNộp.docx', 'V', id='joined-with-its-accents'),
		pytest.param('Иванов Иван', 'Иван_Иванов.pdf', 'Иван', id='cyrillic'),
		pytest.param('王 小明', '王小明 과제', '小明', id='chinese'),
		pytest.param('田中 太郎', '田中_太郎です', '太郎', id='japanese'),
	],
)
async def test_the_name_is_hidden_as_a_word(name, title, private):
	assert private not in await title_for(name, title)


async def test_the_number_is_hidden_inside_a_file_name_and_not_inside_a_longer_number():
	own = identity({'name': 'KIM MIN JI', 'login_id': '20990000'})
	assert own.hide('hw20990000.pdf 20990000KimMinJi.pdf 2099-0000') == 'hw[본인].pdf [본인][본인].pdf [본인]'
	assert own.hide('120990000과 209900001') == '120990000과 209900001'


@pytest.mark.parametrize('full', ['NGUYEN VAN LONG', '한바다'])
async def test_a_one_word_name_beside_the_full_one_counts_only_with_its_capital(full):
	own = identity({'name': full, 'short_name': 'Long', 'sortable_name': full})
	assert own.hide(f'How long is the exam, Long? {full}!') == 'How long is the exam, [본인]? [본인]!'


@pytest.mark.parametrize(
	'name, title',
	[
		('이수', '이수로 확인과 미이수 안내'),
		('An', 'Final exam plan'),
		('DO VAN AN', 'How to do an exercise'),
		('do van an', 'How to do an exercise'),
		('LI KE', 'I would like to ask'),
		('A B Testperson', '답은 A, B, C 가운데 하나'),
		('TRAN THI HA', 'ha ha ha'),
		('PARK INA', 'Meet at the park in a week'),
		('HASAN', 'Has an exam date been set? It has an answer'),
		('Иванов Иван', 'Иванов Иванович'),
	],
	ids=[
		'korean',
		'latin',
		'parts-that-are-words',
		'the-same-in-small-letters',
		'a-word-when-joined',
		'parts-of-one-letter',
		'one-part-again-and-again',
		'a-part-that-is-two-words',
		'one-word-that-is-two-words',
		'a-longer-name-in-cyrillic',
	],
)
async def test_a_short_name_does_not_damage_other_words(name, title):
	assert await title_for(name, title) == title


@pytest.mark.parametrize(
	'name, text',
	[
		('LI LILI', 'LI'),
		('NA NANA', 'na'),
		('AN ANAN ANANAN AN', 'an'),
		('ANAN ANAN', 'anan, '),
		('MD MD MD MD MD MD MD MD', 'MD'),
		('A AA AAA AAAA AAAAA', 'a '),
		('한바다', '한 '),
	],
)
async def test_a_name_that_repeats_itself_is_looked_for_in_reasonable_time(name, text):
	own = identity({'name': name})
	began = time.perf_counter()
	own.hide(text * 2000 + 'x')
	assert time.perf_counter() - began < 5


async def test_a_closing_date_that_comes_first_moves_the_other_dates_forward():
	dates = {'due_at': '2026-03-08T14:59:00Z', 'late_at': '2026-03-15T14:59:00Z', 'lock_at': '2026-03-05T14:59:00Z'}
	snapshot = await read(
		lessons=[lesson('1주차', video(1, **dates))], work=[work(501, **dates), work(502, due_at=dates['due_at'])]
	)
	lecture, closed, open_ended = snapshot.tasks
	assert lecture.due == lecture.late == lecture.closes == closed.due == closed.closes
	assert open_ended.due and open_ended.due > closed.due and open_ended.closes is None


async def test_a_class_closed_by_date_is_counted_and_not_dropped_in_silence():
	answers = school()
	answers[address('courses')].append({'id': 102, 'access_restricted_by_date': True})
	snapshot = await Site(Eclass(answers).get).overview()
	assert (len(snapshot.courses), snapshot.closed) == (1, 1)


async def test_a_class_with_an_invisible_name_does_not_cost_the_student_the_others():
	answers = school(courses=(CLASS, {**CLASS, 'id': 102, 'name': '\u200b'}), work=[work(501)])
	snapshot = await Site(Eclass(answers).get).overview()
	assert [course.name for course in snapshot.courses] == ['바다와 문화', '이름 없는 수업'] and len(snapshot.tasks) == 2


@pytest.mark.parametrize(
	'inside', ['<iframe src="https://example.invalid/v"></iframe>', '<video src="a.mp4"></video>', '<embed src="a.pdf">']
)
async def test_a_notice_that_only_embeds_something_says_that_there_is_more_to_see(inside):
	found = (await read(notices=[notice(message=f'<p>{inside}</p>')])).notices[0]
	assert (found.text, found.embedded) == ('', 1)


@pytest.mark.parametrize(
	'written',
	[
		unicodedata.normalize('NFD', '한바다_보고서.pdf'),
		'한\u200b바다_보고서.pdf',
		'한\xad바다_보고서.pdf',
		'\u200b'.join(unicodedata.normalize('NFD', '한바다')) + '_보고서.pdf',
	],
	ids=['stored-by-a-mac', 'zero-width-space', 'soft-hyphen', 'both'],
)
async def test_a_name_that_only_looks_the_same_is_hidden_too(written):
	answers = school(notices=[notice(title=written)])
	answers[address('me')] = {**ME, 'name': '한바다', 'short_name': '한바다', 'sortable_name': '한바다'}
	assert (await Site(Eclass(answers).get).overview()).notices[0].title == '[본인]_보고서.pdf'


async def test_a_name_that_eclass_stores_the_way_a_mac_does_is_hidden():
	answers = school(notices=[notice(title='한바다 학생 면담')])
	answers[address('me')] = {**ME, 'name': unicodedata.normalize('NFD', '한바다')}
	assert (await Site(Eclass(answers).get).overview()).notices[0].title == '[본인] 학생 면담'


@pytest.mark.parametrize('space', ['\xa0', '\t', '\u3000'], ids=['no-break', 'tab', 'wide'])
async def test_any_kind_of_space_still_separates_two_words(space):
	snapshot = await read(notices=[notice(title=f'중간{space}과제'), notice(902, title=f'Mina{space}Testperson')])
	assert [told.title for told in snapshot.notices] == ['중간 과제', '[본인]']


async def test_a_list_that_never_arrives_is_a_gap_and_the_others_still_reach_the_student(monkeypatch):
	monkeypatch.setattr('app.features.eclass.container.site.LIST_SECONDS', 0.3)
	others = [{**CLASS, 'id': number, 'name': f'수업 {number}'} for number in range(102, 121)]
	eclass = Eclass(school(courses=(CLASS, *others), work=[work(501)], notices=[notice()]))

	async def slow(path):
		if '/assignments' in path:
			await asyncio.Event().wait()
		return await eclass.get(path)

	async with asyncio.timeout(5):
		snapshot = await Site(slow).overview()
	assert len(snapshot.courses) == len(snapshot.notices) == 20 and not snapshot.tasks
	assert snapshot.gaps == tuple(Gap(course=number, part='work') for number in range(101, 121))


async def test_a_missed_lesson_stays_known_when_its_day_never_arrives(monkeypatch):
	monkeypatch.setattr('app.features.eclass.container.site.LIST_SECONDS', 0.3)
	mark = {'week_position': 3, 'lesson_position': 1, 'attendance_status': 'absent'}
	eclass = Eclass(school(attendance=[mark]))

	async def slow(path):
		if path == address('timetable'):
			await asyncio.Event().wait()
		return await eclass.get(path)

	async with asyncio.timeout(5):
		snapshot = await Site(slow).overview()
	assert [(lesson.mark, lesson.day) for lesson in snapshot.lessons] == [('absent', None)]
	assert snapshot.gaps == (Gap(course=COURSE, part='timetable'),)


async def test_losing_the_line_while_checking_the_sign_in_is_not_a_sign_out():
	eclass, asked = Eclass(school(work=[work(501)])), []

	async def shaky(path):
		asked.append(path)
		if path == address('work') and asked.count(path) == 1:
			return 401, None
		if path == address('me') and asked.count(path) == 2:
			raise OSError
		return await eclass.get(path)

	snapshot = await Site(shaky).overview()
	assert [task.id for task in snapshot.tasks] == [501] and not snapshot.gaps


# What the list of classes adds, and nothing else, hangs on that list.

RICH = {
	'lessons': [lesson('1주차', video(1, '온전한 영상'), placed(2, 'assignment', 501))],
	'work': [
		work(501, '과제', description='<p>읽고 쓰기</p>', due_at='2026-03-09T14:59:00Z'),
		work(502, '퀴즈', how='online_quiz'),
	],
	'notices': [notice(message='<p>장소는 A동</p>', attachments=[{'id': 5, 'display_name': '범위.pdf'}])],
	'attendance': [{'week_position': 3, 'lesson_position': 1, 'attendance_status': 'absent'}],
}
DESCRIBED = {
	'id': COURSE,
	'syllabus_body': '<p>바다를 배워요.</p><p><a href="/courses/101/files/9?verifier=xyz">계획.pdf</a></p>',
	'teachers': [{'id': 31, 'display_name': '윤가람'}],
	'enrollments': [{'type': 'student', 'computed_current_score': 87.5}],
}


async def test_the_list_of_classes_adds_the_teachers_the_class_page_and_the_total():
	snapshot = await Site(Eclass(school(classes=[DESCRIBED], **RICH)).get).overview()
	course = snapshot.courses[0]
	assert (course.teachers, course.total, course.described) == (('윤가람',), '87.5%', True)
	assert course.about.text == '바다를 배워요.\n계획.pdf' and course.about.files == (File(id=9, name='계획.pdf'),)


@pytest.mark.parametrize(
	'broken',
	[
		OSError('down'),
		(500, None),
		(401, None),
		(404, None),
		(200, {'message': 'unexpected'}),
		(200, ['unexpected']),
		(200, [{'id': COURSE, 'teachers': 5}]),
		(200, [{**DESCRIBED, 'syllabus_body': 7}]),
		'never',
		RuntimeError('something nobody expected'),
	],
	ids=['no-reply', '500', '401', '404', 'object', 'text-rows', 'odd-teachers', 'odd-page', 'never', 'unforeseen'],
)
async def test_the_overview_stays_the_same_when_every_new_address_fails(broken, monkeypatch):
	monkeypatch.setattr('app.features.eclass.container.site.EXTRA_SECONDS', 0.3)
	answers = school(classes=[DESCRIBED], **RICH)
	whole = await Site(Eclass(answers).get).overview()
	old = {address(part) for part in ('me', 'courses', 'lessons', 'work', 'notices', 'attendance', 'timetable')}

	async def get(path):
		if path in old:
			return await Eclass(answers).get(path)
		if broken == 'never':
			await asyncio.Event().wait()
		if isinstance(broken, Exception):
			raise broken
		return broken

	async with asyncio.timeout(5):
		snapshot = await Site(get).overview()
	plain = tuple(Course(id=course.id, name=course.name, term=course.term, described=False) for course in whole.courses)
	expected_one = whole.model_copy(update={'courses': plain, 'taken': snapshot.taken})
	assert snapshot.model_dump_json() == expected_one.model_dump_json()
	assert snapshot.tasks and snapshot.notices and snapshot.lessons and not snapshot.gaps


@pytest.mark.parametrize('kind', ['wiki_page', 'external_url', 'a_kind_added_later'])
async def test_a_page_or_a_link_in_a_lesson_can_be_named_and_is_never_something_to_do(kind):
	other = {
		'module_item_id': 7002,
		'content_type': kind,
		'title': '읽어 보기',
		'content_data': {'due_at': '2026-03-09T00:00:00Z'},
	}
	snapshot = await read(lessons=[lesson('2주차', other, {'content_type': kind, 'title': 'no number'})])
	task = snapshot.tasks[0]
	assert (task.kind, task.title, task.place, task.item, task.due) == ('lesson', '읽어 보기', '2주차', 7002, None)
	assert not expected(task, snapshot.taken) and not snapshot.gaps


async def test_a_page_in_a_lesson_is_known_by_its_number_and_its_name_stays_in_the_container():
	page = {'module_item_id': 7002, 'content_type': 'wiki_page', 'content_id': 41, 'title': '준비물'}
	week = {**lesson('2주차', {**page, 'content_data': {'url': 'junbimul'}}), 'module_id': 14}
	snapshot = await read(lessons=[week])
	task = snapshot.tasks[0]
	assert (task.kind, task.page, task.item, task.title, task.place) == ('page', 41, 7002, '준비물', '2주차')
	assert not expected(task, snapshot.taken) and not snapshot.gaps
	assert 'junbimul' not in snapshot.model_dump_json()


@pytest.mark.parametrize(
	'broken',
	[
		{'content_id': None},
		{'content_id': '41'},
		{'content_data': None},
		{'content_data': {'url': '..'}},
		{'content_data': {'url': 5}},
	],
	ids=['no-number', 'number-as-text', 'no-data', 'dots', 'odd-address'],
)
async def test_a_page_in_a_lesson_that_cannot_be_found_again_is_only_named(broken):
	page = {
		'module_item_id': 7002,
		'content_type': 'wiki_page',
		'content_id': 41,
		'title': '준비물',
		'content_data': {'url': 'a'},
	}
	snapshot = await read(lessons=[{**lesson('2주차', {**page, **broken}), 'module_id': 14}])
	assert [(task.kind, task.page, task.title) for task in snapshot.tasks] == [('lesson', None, '준비물')]
	assert not snapshot.gaps


async def test_a_file_in_a_lesson_can_be_opened_by_its_number():
	held = {'module_item_id': 7003, 'content_type': 'attachment', 'content_id': 77, 'title': f'{NUMBER} 사진.png'}
	task = (await read(lessons=[lesson('2주차', held)])).tasks[0]
	assert (task.kind, task.item, task.files) == ('lesson', 7003, (File(id=77, name='[본인] 사진.png', picture=True),))


async def test_what_the_professor_wrote_beside_a_video_is_read_and_the_mark_of_a_check_in_is_not():
	said = video(1, description='<p>3분부터 보세요</p>')
	check_in = video(2, kind='smart_attendance', duration=None, description='machine-mark')
	odd = video(3, description={'not': 'text'})
	snapshot = await read(lessons=[lesson('1주차', said, check_in, odd)])
	assert [task.text for task in snapshot.tasks] == ['3분부터 보세요', '', ''] and not snapshot.gaps


RUBRIC = [
	{
		'id': 'r1',
		'description': '사진과  설명',
		'points': 8.0,
		'long_description': '<p>직접 찍은 사진</p>',
		'ratings': [
			{'description': '충분함', 'points': 8, 'long_description': '사진마다  언제 어디인지 적음'},
			{'description': '부족함', 'points': 2.5, 'long_description': ''},
		],
	},
	{'id': 'r2', 'description': '맺음말', 'points': 12},
]
LEVEL = '(사진마다 언제 어디인지 적음)'


async def test_an_assignment_says_what_it_is_worth_what_it_takes_and_how_it_is_graded():
	asked = work(
		501,
		points_possible=20.0,
		allowed_extensions=['.PDF', 'hwp', 'pdf', 'a b'],
		allowed_attempts=3,
		group_category_id=5,
		rubric=RUBRIC,
		submission={'attempt': 1, 'extra_attempts': None},
	)
	terms = (await read(work=[asked])).tasks[0].terms
	assert (terms.points, terms.endings, terms.tries, terms.tried, terms.group) == ('20', ('pdf', 'hwp'), 3, 1, True)
	assert terms.table.text == f'사진과 설명: 8 · 직접 찍은 사진 · 충분함 8 {LEVEL}, 부족함 2.5\n맺음말: 12'


async def test_more_tries_for_one_student_are_counted():
	again = work(501, allowed_attempts=1, submission={'attempt': 1, 'extra_attempts': 2})
	terms = (await read(work=[again])).tasks[0].terms
	assert (terms.tries, terms.tried) == (3, 1)


async def test_a_level_that_stands_for_a_range_of_points_says_so():
	ranged = work(501, rubric=[{**RUBRIC[0], 'criterion_use_range': True}])
	table = (await read(work=[ranged])).tasks[0].terms.table
	assert table.text == f'사진과 설명: 8 · 직접 찍은 사진 · 충분함 ≤8 {LEVEL}, 부족함 ≤2.5'


async def test_a_grading_table_whose_points_the_professor_hid_shows_none():
	hidden = work(501, rubric=RUBRIC, rubric_settings={'hide_points': True})
	table = (await read(work=[hidden])).tasks[0].terms.table
	assert table.text == f'사진과 설명 · 직접 찍은 사진 · 충분함 {LEVEL}, 부족함\n맺음말'


@pytest.mark.parametrize(
	'extra',
	[
		{},
		{'points_possible': None, 'allowed_extensions': None, 'allowed_attempts': -1, 'rubric': None},
		{'points_possible': 'many'},
		{'rubric': 'text'},
		{'rubric': [{'ratings': 5}]},
		{'rubric_settings': 'text'},
		{'submission': {'attempt': 'two'}},
	],
	ids=['nothing', 'empty', 'odd-points', 'odd-table', 'odd-levels', 'odd-settings', 'odd-count'],
)
async def test_terms_in_an_odd_shape_cost_only_themselves(extra):
	snapshot = await read(work=[work(501, '답사 보고서', due_at='2026-03-09T14:59:00Z', **extra)])
	assert not snapshot.gaps and snapshot.tasks[0].title == '답사 보고서' and snapshot.tasks[0].due
	assert snapshot.tasks[0].terms == Terms()


@pytest.mark.parametrize(
	'data, content',
	[
		({'content_id': 'abc123def', 'content_type': 'sharedocs'}, 'abc123def'),
		({'content_id': 'abc123def'}, 'abc123def'),
		({'content_id': 'abc123def', 'content_type': 'readystream'}, None),
		({'content_id': 'a/../b', 'content_type': 'sharedocs'}, None),
		({'content_id': 'abc123def', 'duration': 600}, None),
		({}, None),
	],
	ids=['document', 'no-type', 'video-type', 'odd-id', 'has-a-length', 'nothing'],
)
async def test_only_a_document_of_a_lesson_keeps_its_id(data, content):
	held = video(1, duration=None)
	held['content_data']['item_content_data'] = data
	assert (await read(lessons=[lesson('1주차', held)])).tasks[0].content == content
