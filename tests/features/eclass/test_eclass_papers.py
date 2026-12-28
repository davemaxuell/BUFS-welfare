"""What a question can read beyond the overview: rooms, files, pictures, messages and the course plan. Everything is made up."""

import asyncio
import json
import time
from collections import Counter
from datetime import date, datetime, timedelta
from datetime import time as hour
from types import SimpleNamespace

import pytest

import sources
from document_reader import DocumentError
from document_reader._model import Document, Listing, Loc, Section, Visual
from eclass import demo
from eclass.assistant import Dated, Inquiry, judge_plans, notes, plan_days
from eclass.board import KST, Board
from eclass.board import letters as letters_on_card
from eclass.hiding import Names, hide
from eclass.papers import FAILED, Papers, download
from eclass.rooms import LINE, ROOMS, CoursePlan, Lead, Library, Place, Stock, pieces
from eclass.shapes import (
	Average,
	Course,
	Details,
	File,
	Lesson,
	Material,
	Menu,
	Notice,
	Page,
	Person,
	Post,
	Posts,
	Rules,
	Snapshot,
	Stored,
	Task,
	Team,
	Terms,
	Weight,
	Writing,
)
from sources import SourceError
from syllabus_site import Syllabus, Week
from test_document_reader import deck, pic, png, slide_xml

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 3, 10, 12, 0, tzinfo=KST)
SEA, WRITING = 101, 102
ME, MATE, PROFESSOR = '나학생', '마친구', '바교수'
PLAN_LINK = 'http://sugang.bufs.ac.kr/MRD/EnrollTotalLectureSchedule_RD.aspx?year=2026&hakgi=1&gyogwamokCd=SEA101&bunban=01'
CONTENT = 'abc123def'


def on(month, day, hour=23, minute=59):
	return datetime(2026, month, day, hour, minute, tzinfo=KST)


RANGE = File(id=7001, name='시험범위.pdf')
POSTER = File(id=7002, name='포스터.png', picture=True)
FORM = File(id=7003, name='보고서 양식.hwp')
BOOK = File(id=7004, name='교재.pdf')
SCAN = File(id=7005, name='스캔.pdf')
MARKED = File(id=7006, name='첨삭.pdf')
FILES = {file.id: file for file in (RANGE, POSTER, FORM, BOOK, SCAN, MARKED)}

COURSES = (
	Course(
		id=SEA,
		name='바다와 문화',
		term='연습 학기',
		teachers=(PROFESSOR,),
		about=Writing(text=f'수업계획서는 여기서 보세요. {PLAN_LINK}\n출석은 매주 확인합니다.', files=(BOOK,)),
		total='87.5%',
	),
	Course(id=WRITING, name='생활 글쓰기', term='연습 학기', teachers=('사교수',), about=Writing(text='첫 주에 안내합니다.')),
)
TASKS = (
	Task(
		course=SEA,
		id=501,
		kind='assignment',
		title='답사 보고서',
		due=on(3, 13),
		how=('online_upload',),
		score='8 / 10',
		sent=('답사 최종본.hwp',),
		files=(FORM,),
	),
	Task(course=SEA, id=502, kind='quiz', title='1주차 퀴즈', due=on(3, 12), how=('online_quiz',)),
	Task(
		course=SEA, id=503, kind='video', title='바다의 역사', place='2주차 · 1차시', due=on(3, 15), attendance=True, minutes=25
	),
	Task(course=SEA, id=504, kind='file', title='2주차 읽기 자료', place='2주차 · 1차시', content=CONTENT),
	Task(course=WRITING, id=601, kind='assignment', title='자기소개 글', due=on(3, 20), how=('online_text_entry',)),
)
NOTICES = (
	Notice(
		course=SEA,
		id=901,
		title='기말시험 안내',
		text='기말시험은 3월 19일에 A동 201호에서 봅니다. 범위는 첨부 파일을 보세요.',
		posted=on(3, 9, 10, 0),
		files=(RANGE, POSTER),
		embedded=1,
	),
)


def lesson(week, number, day=None, begins=10, **facts):
	hours = {'day': day, 'begins': hour(begins), 'ends': hour(begins + 1)} if day else {}
	return Lesson(course=SEA, week=week, lesson=number, **hours, **facts)


LESSONS = (
	lesson(1, 1, date(2026, 3, 4), mark='attended'),
	lesson(2, 1, date(2026, 3, 11)),
	lesson(2, 2, date(2026, 3, 11), 11),
	lesson(3, 1, date(2026, 3, 20), 18, planned=date(2026, 3, 18)),
	lesson(3, 2, name='온라인 강좌 1'),
)
SNAPSHOT = Snapshot(taken=NOW, courses=COURSES, tasks=TASKS, notices=NOTICES, lessons=LESSONS)
DETAILS = Details(
	course=SEA,
	menus=(Menu(label='강의콘텐츠', path='/courses/101/external_tools/1'),),
	pages=(
		Page(id=41, label='수업 규칙', path='/courses/101/pages/rules'),
		Page(label='기말 정리', path='/courses/101/pages/summary'),
	),
	materials=(Material(name='1주차 강의안', about='PDF', content=CONTENT), Material(name='소개 영상')),
	stored=(Stored(**RANGE.model_dump()), Stored(id=7007, name='영수증 양식.hwp', at=on(3, 6))),
	posts=(
		Post(kind='post', id=0, title='범위 질문', place='질문게시판', by=MATE, at=on(3, 8, 9, 0), text='5장도 시험에 나오나요?'),
		Post(
			kind='reply',
			title='범위 질문',
			place='질문게시판',
			by=PROFESSOR,
			staff=True,
			at=on(3, 8, 15, 0),
			text='5장은 나오지 않습니다.',
		),
		Post(
			kind='discussion',
			id=801,
			title='바다와 나',
			by=PROFESSOR,
			staff=True,
			at=on(3, 2, 9, 0),
			text='바다에 얽힌 기억을 써 봅시다.',
			replies=2,
		),
		Post(kind='event', title='현장 답사', at=on(3, 21, 10, 0), until=on(3, 21, 16, 0), text='부산항에 모입니다.'),
	),
	feedback=(
		Post(
			kind='feedback',
			place='답사 보고서',
			by=PROFESSOR,
			staff=True,
			at=on(3, 9, 9, 0),
			score='8 / 10',
			text='사진 설명이 좋습니다. 결론을 더 써 보세요.',
			files=(MARKED,),
		),
	),
	teams=(Team(name='3조', members=(ME, MATE)),),
	weights=(Weight(name='과제', percent='30%'), Weight(name='기말시험', percent='40%')),
	averages=(Average(task=501, mean='7.2', low='4', high='10'),),
	quizzes=(Rules(title='1주차 퀴즈', minutes=20, attempts=1, questions=10, one_by_one=True, no_way_back=True),),
)
INBOX = Posts(
	posts=(
		Post(
			kind='message',
			id=31,
			title='조별 발표 순서',
			by=MATE,
			at=on(3, 9, 20, 0),
			text='우리 조는 두 번째래.',
			cut=True,
			replies=1,
			course=SEA,
		),
		Post(
			kind='message',
			id=32,
			title='휴강 안내',
			by=PROFESSOR,
			staff=True,
			at=on(3, 7, 9, 0),
			text='3월 16일은 휴강입니다.',
			course=SEA,
		),
	)
)
THREAD = Posts(
	posts=(
		Post(kind='message', by=ME, at=on(3, 9, 19, 0), text='발표 순서 정해졌어?'),
		Post(kind='message', by=MATE, at=on(3, 9, 20, 0), text='우리 조는 두 번째래. 발표는 3월 18일 2교시야.', files=(SCAN,)),
	)
)
REPLIES = Posts(
	posts=(
		Post(kind='reply', by=MATE, at=on(3, 3, 9, 0), text='해운대에서 본 일출이 기억나요.'),
		Post(kind='reply', by=ME, at=on(3, 4, 9, 0), text='저는 영도 다리요.'),
	)
)
PAGE = Posts(
	posts=(
		Post(
			kind='page',
			title='수업 규칙',
			by=PROFESSOR,
			staff=True,
			at=on(3, 2, 10, 0),
			text='수업 시작 10분이 지나서 오면 지각입니다.',
			files=(FORM,),
			course=SEA,
		),
	)
)


def week(number, first, text, event=''):
	"""One week of the made-up plan, which begins on this day of March 2026."""
	begins = date(2026, 3, 1) + timedelta(days=first - 1)
	ends = begins + timedelta(days=6)
	head = f'{number}주차 ({begins.month}월 {begins.day}일~{ends.month}월 {ends.day}일)'
	line = '\n'.join(filter(None, [head, text, f'학사일정: {event}' if event else '']))
	said = tuple(tuple(column.split(': ', 1)) for column in text.split('\n'))
	return Week(f'{number}주차', begins, ends, (line,), said, event)


WEEKS = (
	week(1, 2, '내용: 수업 안내', '3/4(수) 수강신청 확인'),
	week(2, 9, '내용: 바다의 정의\n비고: 퀴즈'),
	week(3, 16, '내용: 항구의 역사\n방법: 강의'),
	week(4, 23, '내용: 섬의 생활'),
	week(8, 51, '내용: 중간시험 (서술형)', '4/20(월)~4/24(금) 중간고사'),
	week(10, 65, '내용: 현장 답사\n비고: 답사는 5/9(토) 09:00, 모두 참석'),
)
GRADED = '성적 평가: 중간고사 30%, 기말고사 40%, 과제 30%'
PLAN = Syllabus(
	url=PLAN_LINK.replace('http:', 'https:'),
	title='2026학년도 1학기 수업계획서 · 바다와 문화 (SEA101-01)',
	lines=(GRADED, '교재: 바다의 인문학', *(line for one in WEEKS for line in one.lines)),
	grading=(GRADED,),
	weeks=WEEKS,
)


def document(name, *pages, form='pdf', visuals=(), notes=()):
	"""A read file. Each page is its text."""
	sections = [Section(n, '', (), text, Loc(doc=name, page=n + 1)) for n, text in enumerate(pages) if text]
	return Document(
		name, '', form, len(pages) or None, (), Listing(sections), Listing(), Listing(), Listing(visuals), tuple(notes)
	)


def picture(name, page=None):
	return Visual(0, 'image_file', Loc(doc=name, page=page), name, '', 'image/png', lambda: b'PICTURE')


# What each made-up file holds, by its bytes.
HELD = {
	b'range': lambda: ([document('시험범위.pdf', '기말시험 범위: 1장부터 4장까지', '서술형 2문제, 객관식 20문제')], []),
	b'poster': lambda: ([document('포스터.png', form='image', visuals=(picture('포스터.png'),))], []),
	b'scan': lambda: ([document('스캔.pdf', '', '', visuals=(picture('스캔.pdf', 1), picture('스캔.pdf', 2)))], []),
	b'long': lambda: ([document('교재.pdf', *(f'{n}쪽의 내용입니다. ' + '바다 이야기. ' * 150 for n in range(1, 31)))], []),
	b'cut': lambda: ([document('교재.pdf', '앞부분')], ['교재.pdf: only pages 1-60 of 200 were read']),
	b'blank': lambda: ([document('빈 문서.pdf', '')], []),
	b'slides': lambda: ([document('강의안.pptx', '바다의 정의', '항구의 역할', form='pptx')], []),
	b'mixed': lambda: (
		[
			document(
				'강의안.pptx',
				'바다의 정의',
				'항구의 역할',
				'',
				form='pptx',
				visuals=(picture('강의안.pptx', 2), picture('강의안.pptx', 2), picture('강의안.pptx', 3)),
			)
		],
		[],
	),
}


READ_DATA = sources.read_data


async def read_data(data, url, label):
	if data in HELD:
		return HELD[data]()
	# Any other file fails for the reason it is named after. A text says nothing that the real reader knows.
	reason = data.strip(b'\0').decode(errors='ignore')
	raise DocumentError(reason if reason in FAILED else 'unsupported', 'made up')


LISTING = b'<?xml version="1.0"?><content><content_playing_info><content_download_uri>/index.php?act=down&amp;content_id=abc123def</content_download_uri></content_playing_info></content>'


class Bridge:
	"""Answers like the container for the made-up student, whose own name it hides."""

	def __init__(self, **how):
		self.files = {RANGE.id: b'range', POSTER.id: b'poster', FORM.id: b'encrypted', BOOK.id: b'long', SCAN.id: b'scan'}
		self.public_files = {'content.php': LISTING, 'index.php': b'slides'}
		self.log, self.hidden = [], []
		self.pages = {41: PAGE}
		# The container gives no answer to these reads.
		self.silent = ()
		vars(self).update(how)

	async def details(self, course):
		self.log.append(('details', course))
		return None if 'details' in self.silent else DETAILS if course == SEA else Details(course=course)

	async def inbox(self, page):
		self.log.append(('inbox', page))
		return None if 'inbox' in self.silent else INBOX

	async def thread(self, number):
		self.log.append(('thread', number))
		return None if 'thread' in self.silent else THREAD

	async def replies(self, course, topic):
		self.log.append(('replies', course, topic))
		return REPLIES

	async def page(self, course, number):
		self.log.append(('page', course, number))
		return self.pages.get(number)

	async def file(self, number):
		self.log.append(('file', number))
		return self.files.get(number)

	async def hide(self, lines):
		self.hidden += lines
		return None if 'hide' in self.silent else [line.replace(ME, '[본인]') for line in lines]

	async def public(self, url):
		self.log.append(('public', url))
		for name, body in self.public_files.items():
			if name in url:
				if isinstance(body, Exception):
					raise body
				return body
		raise SourceError('http', 'HTTP 404')


class Model:
	"""Replies in order. A reply can be a function of what the model was shown. Pictures are read as the same two lines."""

	def __init__(self, *replies, seen=('신청 기간 | 3월 2일~3월 6일', '장소 | [?]관 301호')):
		self.replies, self.shown, self.pictures, self.options, self.seen = list(replies), [], [], [], seen

	async def structured(self, messages, schema, **options):
		data = json.loads(messages[-1]['content'])
		self.options.append((schema.__name__, options))
		if schema.__name__ == 'Seen':
			self.pictures.append(options['pictures'])
			return None if self.seen is None else schema(lines=list(self.seen))
		self.shown.append((schema.__name__, data))
		assert self.replies, f'No reply scripted for {schema.__name__}'
		reply = self.replies.pop(0)
		if callable(reply):
			reply = reply(data)
		return None if reply is None else schema(**reply)

	def read(self, number=-1):
		"""The lines of one reading, the last by default."""
		return [data for name, data in self.shown if name == 'Reading'][number]['lines']

	def told(self):
		return json.dumps([data for _, data in self.shown], ensure_ascii=False)


def plan(*places, request='Look'):
	return {'request': request, 'places': [{'number': number, 'room': room} for number, room in places]}


def numbers_of(data, *pieces):
	"""The numbers of the lines that hold all given pieces of text."""
	return [int(key) for key, line in data['lines'].items() if all(piece in line for piece in pieces)]


def open_lines(*pieces, places=()):
	"""Opens every line that can be opened and holds the pieces."""

	def read(data):
		found = [number for number in numbers_of(data, *pieces) if number in data['can_open']]
		assert found or places, f'Nothing to open with {pieces}'
		return {'result': 'More', 'evidence': [], 'reply': '', 'places': plan(*places)['places'], 'open': found}

	return read


def answer(reply, *pieces):
	def read(data):
		return {'result': 'Answer', 'evidence': numbers_of(data, *pieces), 'reply': reply, 'places': [], 'open': []}

	return read


MISSING = {'result': 'Missing', 'evidence': [], 'reply': '', 'places': [], 'open': []}
SUPPORTED = {'result': 'Supported', 'fault': ''}


@pytest.fixture(autouse=True)
def readers(monkeypatch):
	"""Stands in for the file reader, the picture cutter and the school's course plan site."""
	monkeypatch.setattr(sources, 'read_data', read_data, raising=False)
	monkeypatch.setattr(sources, 'picture_tiles', lambda data: (((data, 'image/png'),), False), raising=False)

	async def read(get, url):
		await get(url)
		return PLAN

	site = SimpleNamespace(find=lambda text: PLAN_LINK if PLAN_LINK in text else None, read=read, Unreadable=LookupError)
	monkeypatch.setattr('eclass.papers.syllabus_site', site)


def world(bridge=None, language='ko', snapshot=SNAPSHOT):
	library = Library(Board(snapshot, NOW), language, Stock())
	bridge = bridge or Bridge(public_files={'content.php': LISTING, 'index.php': b'slides', 'sugang': b''})
	names = Names(teacher for course in snapshot.courses for teacher in course.teachers)
	return bridge, library, names


async def ask(model, question='시험 범위가 뭐야?', bridge=None, previous=(), language='ko', snapshot=SNAPSHOT):
	bridge, library, names = world(bridge, language, snapshot)

	async def check():
		pass

	reader = Papers(bridge, library, names, model)
	reply = await Inquiry(model, library, reader, check, lambda progress: None, question, list(previous)).run()
	return reply, bridge


async def room(number, name, bridge=None, language='ko', limit=24000):
	"""The lines of one room after everything it needs was read."""
	bridge, library, names = world(bridge, language)
	place = Place(number=number, room=name)
	await Papers(bridge, library, names, None).supply([place])
	return library.open(place, limit)


async def test_a_file_is_opened_by_the_number_of_its_line_and_the_answer_comes_from_inside_it():
	model = Model(
		plan((1, 'notices')),
		open_lines('시험범위.pdf'),
		answer('바다와 문화 기말시험 범위는 1장부터 4장까지예요.', '1장부터 4장까지'),
		SUPPORTED,
	)
	reply, bridge = await ask(model)
	assert (reply.kind, reply.text) == ('answer', '바다와 문화 기말시험 범위는 1장부터 4장까지예요.')
	(row,) = reply.rows
	assert row.text == '바다와 문화 · 공지 · 기말시험 안내 · 첨부 파일 시험범위.pdf · 1쪽: 기말시험 범위: 1장부터 4장까지'
	assert row.link.endswith('/courses/101/discussion_topics/901')
	assert ('file', RANGE.id) in bridge.log and reply.unread == ()


async def test_the_model_never_sees_the_number_or_the_address_of_a_file():
	model = Model(plan((1, 'files'), (1, 'notices'), (1, 'lessons')), open_lines('1주차 강의안'), MISSING)
	await ask(model)
	told = model.told()
	assert '7001' not in told and CONTENT not in told and 'commons' not in told and 'sugang' not in told


async def test_a_long_file_comes_as_an_outline_and_is_read_part_by_part():
	model = Model(
		plan((1, 'syllabus')),
		open_lines('교재.pdf'),
		open_lines('교재.pdf', '2번째 부분'),
		answer('교재 8쪽에 나와요.', '8쪽의 내용입니다'),
		SUPPORTED,
	)
	reply, bridge = await ask(model, '교재 8쪽에 뭐가 있어?')
	outline = [line for line in model.read(1).values() if '번째 부분' in line]
	assert len(outline) > 3 and '1~4쪽' in outline[0] and '첫머리: 1쪽의 내용입니다.' in outline[0]
	assert not any('8쪽의 내용입니다' in line for line in model.read(1).values())
	assert reply.kind == 'answer' and bridge.log.count(('file', BOOK.id)) == 1
	# Parts that nobody opened are not read, and the student is told.
	assert reply.unread == ('바다와 문화 · 수업계획서 · e-Class 수업계획서 메뉴 · 첨부 파일 교재.pdf',)
	assert sum(map(len, model.read().values())) < 30_000


async def test_a_picture_is_read_by_the_model_and_its_lines_say_so():
	model = Model(
		plan((1, 'notices')),
		open_lines('포스터.png'),
		answer('신청은 3월 2일~3월 6일이에요. 그림을 꼭 확인해 주세요.', '신청 기간'),
		SUPPORTED,
	)
	reply, _ = await ask(model, '포스터에 뭐라고 써 있어?')
	assert reply.kind == 'answer'
	assert reply.rows[0].text == (
		'바다와 문화 · 공지 · 기말시험 안내 · 그림 포스터.png · 그림에서 기계가 읽은 글이라 틀릴 수 있어요:\n'
		'신청 기간 | 3월 2일~3월 6일\n장소 | [?]관 301호'
	)
	assert model.pictures == [((b'PICTURE', 'image/png'),)]
	assert ('Seen', {'pictures': ((b'PICTURE', 'image/png'),), 'tokens': 4096}) in model.options
	assert ('Reading', {'tokens': 2048}) in model.options and ('Plan', {}) in model.options


async def test_a_file_of_scanned_pages_is_read_page_by_page_within_the_picture_budget(monkeypatch):
	monkeypatch.setattr(sources, 'picture_tiles', lambda data: (((data, 'image/png'),) * 8, False))
	bridge, library, names = world()
	model = Model()
	reader = Papers(bridge, library, names, model)
	paper = await reader.open(Lead('file', (SCAN.id,), '스캔.pdf', '바다와 문화 · 메시지', ''), 24000)
	assert [len(tiles) for tiles in model.pictures] == [8]
	assert '그림에서 기계가 읽은 글' in paper.rows[0].text and paper.unread == ()
	# What did not fit into this look has a line of its own, which the next look can open.
	rest = paper.rows[1].lead
	assert paper.rows[1].text == '바다와 문화 · 메시지 · 스캔.pdf · 2쪽 · 안에 있는 그림 1개' and rest.kind == 'pictures'
	assert '그림에서 기계가 읽은 글' in (await reader.open(rest, 24000)).rows[0].text and len(model.pictures) == 2


async def test_pictures_beyond_the_budget_of_one_question_are_told_and_can_be_read_with_the_next(monkeypatch):
	monkeypatch.setattr(sources, 'picture_tiles', lambda data: (((data, 'image/png'),) * 8, False))
	bridge, library, names = world()
	lead = Lead('file', (POSTER.id,), '포스터.png', '바다와 문화 · 공지', '')
	reader, model = Papers(bridge, library, names, Model()), Model()
	reader.tiles = 5
	paper = await reader.open(lead, 24000)
	assert paper.unread == (
		'바다와 문화 · 공지 · 포스터.png: 질문 하나로 볼 수 있는 그림 수를 넘었어요. 이것만 따로 물어보면 읽을 수 있어요',
	)
	assert reader.model.pictures == []
	# A new question has a budget of its own, and the file was not remembered as unreadable.
	paper = await Papers(bridge, library, names, model).open(lead, 24000)
	assert paper.unread == () and len(model.pictures) == 1


async def test_a_picture_with_nothing_on_it_is_not_sent(monkeypatch):
	monkeypatch.setattr(sources, 'picture_tiles', lambda data: ((), False))
	bridge, library, names = world()
	model = Model()
	paper = await Papers(bridge, library, names, model).open(Lead('file', (POSTER.id,), '포스터.png', '공지', ''), 24000)
	assert paper.unread == ('공지 · 포스터.png: 읽을 수 있는 글이 없어요',) and model.pictures == []


async def test_a_deck_of_pictures_is_read_at_once_like_a_scan(monkeypatch):
	monkeypatch.setattr(sources, 'read_data', READ_DATA)
	slides = [(slide_xml(pic('rId1')), [('image', f'../media/{n}.png')]) for n in range(1, 15)]
	data = deck(*slides, extra={f'ppt/media/{n}.png': png(300 + n, 200) for n in range(1, 15)})
	bridge, library, names = world(Bridge(files={RANGE.id: data}))
	model = Model()
	paper = await Papers(bridge, library, names, model).open(Lead('file', (RANGE.id,), '강의.pptx', '공지', ''), 24000)
	assert len(model.pictures) == 12 and paper.unread == ()
	assert '슬라이드 1 · 그림에서 기계가 읽은 글' in paper.rows[0].text
	assert paper.rows[-1].text == '공지 · 강의.pptx · 슬라이드 13~14 · 안에 있는 그림 2개' and paper.rows[-1].lead


async def test_the_pictures_on_a_page_of_a_file_are_opened_by_a_line_of_their_own():
	bridge = Bridge(public_files={'content.php': LISTING, 'index.php': b'mixed'})
	model = Model(
		plan((1, 'files')),
		open_lines('1주차 강의안'),
		open_lines('슬라이드 2 · 안에 있는 그림 2개'),
		answer('신청은 3월 2일~3월 6일이에요.', '신청 기간'),
		SUPPORTED,
	)
	reply, bridge = await ask(model, '강의안에 있는 표에 뭐라고 써 있어?', bridge)
	name = '바다와 문화 · 파일 · 강의자료 1주차 강의안 · PDF'
	assert [line for line in model.read(1).values() if line.startswith(f'{name} · 슬라이드')] == [
		f'{name} · 슬라이드 1: 바다의 정의',
		f'{name} · 슬라이드 2: 항구의 역할',
		f'{name} · 슬라이드 2 · 안에 있는 그림 2개 · 아직 열지 않았어요',
		f'{name} · 슬라이드 3 · 안에 있는 그림 1개 · 아직 열지 않았어요',
	]
	assert reply.kind == 'answer' and len(model.pictures) == 2
	assert reply.rows[0].text.startswith(f'{name} · 슬라이드 2 · 그림에서 기계가 읽은 글이라 틀릴 수 있어요:\n')
	# Slide 3 stayed closed, so the file is not called read.
	assert reply.unread == (name,)


async def test_a_deck_of_pictures_with_a_hidden_slide_is_still_read_at_once(monkeypatch):
	monkeypatch.setattr(sources, 'read_data', READ_DATA)
	slides = [(slide_xml(pic('rId1'), show=n != 2), [('image', f'../media/{n}.png')]) for n in range(1, 4)]
	data = deck(*slides, extra={f'ppt/media/{n}.png': png(300 + n, 200) for n in range(1, 4)})
	bridge, library, names = world(Bridge(files={RANGE.id: data}))
	model = Model()
	paper = await Papers(bridge, library, names, model).open(Lead('file', (RANGE.id,), '판서.pptx', '공지', ''), 24000)
	assert len(model.pictures) == 3 and paper.unread == ()
	assert [row.text.split(' · ')[2] for row in paper.rows] == ['슬라이드 1', '슬라이드 2', '슬라이드 3']


async def test_the_name_of_a_line_does_not_grow_with_every_further_look_at_the_pictures():
	pages = tuple(picture('스캔.pdf', page) for page in range(1, 31))
	HELD[b'thick'] = lambda: ([document('스캔.pdf', '', visuals=pages)], [])
	bridge, library, names = world(Bridge(files={SCAN.id: b'thick'}))
	reader, named = Papers(bridge, library, names, Model()), []
	lead = Lead('file', (SCAN.id,), '스캔.pdf', '공지', '')
	for _ in range(3):
		paper = await reader.open(lead, 24000)
		named += [paper.rows[0].text.split(':')[0], paper.rows[-1].text]
		lead = paper.rows[-1].lead
	seen = '그림에서 기계가 읽은 글이라 틀릴 수 있어요'
	assert named[:4] == [
		f'공지 · 스캔.pdf · 1쪽 · {seen}',
		'공지 · 스캔.pdf · 13~30쪽 · 안에 있는 그림 18개',
		f'공지 · 스캔.pdf · 13쪽 · {seen}',
		'공지 · 스캔.pdf · 25~30쪽 · 안에 있는 그림 6개',
	]
	assert named[4] == f'공지 · 스캔.pdf · 25쪽 · {seen}' and lead is None


async def test_pictures_that_could_not_be_read_are_named_with_their_place():
	bridge = Bridge(public_files={'content.php': LISTING, 'index.php': b'mixed'})
	model = Model(plan((1, 'files')), open_lines('1주차 강의안'), open_lines('슬라이드 2 · 안에 있는 그림'), MISSING, seen=None)
	reply, _ = await ask(model, '강의안에 있는 표에 뭐라고 써 있어?', bridge)
	name = '바다와 문화 · 파일 · 강의자료 1주차 강의안 · PDF'
	assert f'{name} · 슬라이드 2 · 안에 있는 그림 2개: 그림을 읽지 못했어요' in reply.unread


async def test_a_file_that_hangs_in_two_places_is_named_by_the_one_it_was_opened_from():
	bridge, library, names = world(Bridge(files={BOOK.id: b'mixed'}))
	reader = Papers(bridge, library, names, Model())
	places = [('공지', '시험 안내 · 첨부 파일 교재.pptx'), ('수업계획서', '첨부 파일 교재.pptx')]
	for source, name in places:
		paper = await reader.open(Lead('file', (BOOK.id,), name, source, ''), 24000)
		assert all(row.text.startswith(f'{source} · {name} · ') for row in paper.rows)
		inside = next(row.lead for row in paper.rows if row.lead)
		seen = await reader.open(inside, 24000)
		assert all(row.text.startswith(f'{source} · {name} · 슬라이드 2 · 그림에서') for row in seen.rows)
	assert bridge.log.count(('file', BOOK.id)) == 2 and len(reader.model.pictures) == 2


@pytest.mark.parametrize('encoding', ['utf-8', 'utf-8-sig', 'utf-16', 'cp949'])
async def test_a_plain_text_file_is_read_line_by_line(encoding):
	bridge = Bridge()
	bridge.files[RANGE.id] = '시험 범위\n1장,바다의 정의\n2장,항구의 역할\n'.encode(encoding)
	model = Model(plan((1, 'notices')), open_lines('시험범위.pdf'), answer('1장은 바다의 정의예요.', '바다의 정의'), SUPPORTED)
	reply, _ = await ask(model, bridge=bridge)
	assert reply.rows[0].text.endswith('시험범위.pdf:\n시험 범위\n1장,바다의 정의\n2장,항구의 역할') and not reply.unread


async def test_a_text_file_without_line_breaks_is_read_in_short_pieces(monkeypatch):
	monkeypatch.setattr(sources, 'read_data', READ_DATA)
	data = ('항구와 바다 이야기 ' * 9000 + '끝말').encode()
	bridge, library, names = world(Bridge(files={RANGE.id: data}))
	reader = Papers(bridge, library, names, None)
	async with asyncio.timeout(20):
		outline = await reader.open(Lead('file', (RANGE.id,), '이야기.txt', '공지', ''), 24000)
	*_, last = (row.lead for row in outline.rows if row.lead)
	assert '끝말' in (await reader.open(last, 24000)).rows[-1].text and outline.unread == ()


@pytest.mark.parametrize('lines, whole', [(1500, True), (2500, False)], ids=['whole', 'longer-than-is-read'])
async def test_a_text_file_with_padded_lines_is_read_to_its_end_or_says_that_it_goes_on(lines, whole, monkeypatch):
	monkeypatch.setattr(sources, 'read_data', READ_DATA)
	data = ('\r\n'.join(f'{number}번 항목'.ljust(200) for number in range(lines)) + '\r\n끝말').encode('cp949')
	bridge, library, names = world(Bridge(files={RANGE.id: data}))
	paper = await Papers(bridge, library, names, None).open(Lead('file', (RANGE.id,), '목록.txt', '공지', ''), 24000)
	assert any('끝말' in row.text for row in paper.rows) == whole
	assert paper.unread == (() if whole else ('공지 · 목록.txt: 일부만 읽었어요',))


async def test_no_piece_of_a_line_is_long_and_no_hidden_value_is_cut_in_two():
	link, mail, number = 'https://example.invalid/' + 'a' * 5000, 'someone.long.name@example.invalid', '010-0000-0000'
	for before in range(LINE - 40, LINE + 5):
		line = f'{"가" * before} {number} {mail} {link} 끝말'
		found = [hide(piece, NOW.date()) for piece in pieces(line)]
		told = ' '.join(found)
		assert max(map(len, pieces(line))) <= 2 * LINE and told.endswith('끝말')
		assert not any(part in told for part in ('0000', 'someone', 'example', 'aaaa')), before


@pytest.mark.parametrize(
	'made',
	[
		demo.docx('시험 안내', '범위는 1장부터 4장까지입니다.', (('장', '주제'), ('1', '바다'))),
		demo.pptx((('시험 안내', '범위는 1장부터 4장까지입니다.'), '')),
	],
	ids=['word', 'slides'],
)
async def test_an_ordinary_file_is_not_called_partly_read(made, monkeypatch):
	"""The real file reader adds remarks, such as that a Word file stores no page numbers. They are no gap."""
	monkeypatch.setattr(sources, 'read_data', READ_DATA)
	bridge, library, names = world()
	bridge.files[RANGE.id] = made
	paper = await Papers(bridge, library, names, Model()).open(Lead('file', (RANGE.id,), '안내', '바다와 문화 · 공지', ''), 24000)
	assert any('범위는 1장부터 4장까지입니다.' in row.text for row in paper.rows) and paper.unread == ()


async def test_a_question_that_is_running_late_starts_no_new_class_and_names_it(monkeypatch):
	monkeypatch.setattr('eclass.papers.SUPPLY_SECONDS', -1)
	shelf = await room(0, 'files')
	missing = '파일, 파일 메뉴, 게시판, 토론, 점수와 피드백'
	assert shelf.unread == (f'바다와 문화 · {missing}', f'생활 글쓰기 · {missing}')
	assert any('시험범위.pdf' in row.text and row.lead for row in shelf.rows)


async def test_a_page_of_the_professor_is_opened_from_the_guide_and_read():
	model = Model(
		plan((1, 'guide')),
		open_lines('페이지 수업 규칙'),
		answer('수업 시작 10분이 지나면 지각이에요.', '10분이 지나서'),
		SUPPORTED,
	)
	reply, bridge = await ask(model, '몇 분 늦으면 지각이야?')
	place = '바다와 문화 · 메뉴와 안내 · 페이지'
	assert ('page', SEA, 41) in bridge.log and (reply.kind, reply.unread) == ('answer', ())
	assert f'{place} 수업 규칙 · 아직 열지 않았어요' in model.read(0).values()
	assert reply.rows[0].text == (
		f'{place} 수업 규칙 · {PROFESSOR} (교수·조교) · 2026년 3월 2일(월) 10:00에 마지막으로 고침: '
		'수업 시작 10분이 지나서 오면 지각입니다.'
	)
	# A file on the page can be opened from there, and a page that is still locked cannot be opened at all.
	assert any(line.startswith(f'{place} 수업 규칙 · 첨부 파일 보고서 양식.hwp') for line in model.read().values())
	locked = [
		int(key) for key, line in model.read(0).items() if line == f'{place} 기말 정리 · 아직 잠겨 있어서 내용은 볼 수 없어요'
	]
	assert len(locked) == 1 and locked[0] not in model.shown[1][1]['can_open']


IN_LESSON = Task(course=SEA, id=41, page=41, item=7015, kind='page', title='수업 규칙', place='1주차 · 1차시')


async def test_a_page_of_the_professor_is_opened_from_its_lesson():
	snapshot = SNAPSHOT.model_copy(update={'tasks': (*TASKS, IN_LESSON)})
	model = Model(plan((1, 'lessons')), open_lines('페이지', '수업 규칙'), MISSING)
	_, bridge = await ask(model, snapshot=snapshot)
	assert '바다와 문화 · 페이지 · 1주차 · 1차시 · 수업 규칙 · 아직 열지 않았어요' in model.read(0).values()
	assert ('page', SEA, 41) in bridge.log
	assert any(line.startswith('바다와 문화 · 강의 · 페이지 수업 규칙 · ') and '10분이' in line for line in model.read().values())


@pytest.mark.parametrize(
	'found, reason',
	[
		(None, 'e-Class가 이 페이지를 보여 주지 않았어요. 아직 잠겨 있을 수 있어요'),
		(Posts(posts=(Post(kind='page', title='수업 규칙'),)), '읽을 수 있는 글이 없어요'),
		(Posts(posts=(Post(kind='page', title='수업 규칙', text='첫 부분', cut=True),)), '일부만 읽었어요'),
	],
	ids=['not-shown', 'empty', 'cut'],
)
async def test_a_page_that_was_not_read_says_which_reason_it_was(found, reason):
	model = Model(plan((1, 'guide')), open_lines('페이지 수업 규칙'), MISSING)
	reply, _ = await ask(model, bridge=Bridge(pages={41: found}))
	assert f'바다와 문화 · 메뉴와 안내 · 페이지 수업 규칙: {reason}' in reply.unread


async def test_a_page_that_only_embeds_something_says_that_there_is_more_to_see():
	page = Posts(posts=(Post(kind='page', title='수업 규칙', embedded=2),))
	model = Model(plan((1, 'guide')), open_lines('페이지 수업 규칙'), MISSING)
	reply, _ = await ask(model, bridge=Bridge(pages={41: page}))
	assert reply.unread == ()
	assert any('다른 곳에서 가져온 화면이나 그림 2개, 그 내용은 여기서 읽지 못했어요' in line for line in model.read().values())


async def test_a_long_page_comes_as_an_outline_that_quotes_the_words_of_each_part():
	text = '\n'.join(f'{number}번 규칙. ' + '바다 이야기. ' * 40 for number in range(1, 160))
	page = Posts(posts=(Post(kind='page', title='수업 규칙', by=PROFESSOR, staff=True, text=text),))
	bridge, library, names = world(Bridge(pages={41: page}))
	lead = Lead('page', (SEA, 41), '페이지 수업 규칙', '바다와 문화 · 메뉴와 안내', '')
	outline = await Papers(bridge, library, names, None).open(lead, 24000)
	quoted = [row.text.split('첫머리: ')[1] for row in outline.rows if row.lead]
	assert len(quoted) > 5 and quoted[0].startswith('바교수 (교수·조교): 1번 규칙. 바다') and outline.unread == ()
	assert all('번 규칙. 바다' in begins and '수업 규칙 ·' not in begins for begins in quoted)


def inbox(*posts):
	class Holding(Bridge):
		async def inbox(self, page):
			return Posts(posts=posts)

	return Holding()


async def test_a_thread_says_who_it_is_with_even_when_the_student_wrote_last():
	bridge = inbox(Post(kind='message', id=33, by='[본인]', others=(Person(name=MATE),), text=f'{MATE} 자료 고마워', course=SEA))
	model = Model(plan((1, 'messages')), answer('[이름 A]님과 나눈 메시지예요.', '자료 고마워'), SUPPORTED)
	reply, _ = await ask(model, bridge=bridge)
	assert reply.text == f'{MATE}님과 나눈 메시지예요.'
	assert reply.rows[0].text == f'바다와 문화 · 메시지 · 메시지 · 상대 {MATE} · [본인]: {MATE} 자료 고마워'
	assert MATE not in model.told() and '상대 [이름 A] · [본인]: [이름 A] 자료 고마워' in model.told()


async def test_a_thread_of_several_people_names_them_and_not_a_guessed_writer():
	people = [Person(name=PROFESSOR, staff=True), *(Person(name=name) for name in (MATE, '사친구', '아친구', '자친구'))]
	bridge = inbox(Post(kind='message', id=34, title='조별', others=tuple(people), text='저는 못 가요', course=SEA))
	model = Model(plan((1, 'messages')), MISSING)
	await ask(model, bridge=bridge)
	shown = '바다와 문화 · 메시지 · 조별 · 상대 바교수 (교수·조교), [이름 A], [이름 B] 외 2명'
	assert f'{shown}: 저는 못 가요' in model.read(0).values()
	assert not any(name in model.told() for name in (MATE, '사친구', '아친구', '자친구'))


async def test_a_secret_post_gives_its_title_without_the_name_of_whoever_wrote_it():
	bridge = posted(Post(kind='post', title=f'{MATE} 결석 문의', place='질문게시판', by=MATE, secret=True, at=on(3, 8, 9, 0)))
	model = Model(plan((1, 'boards')), MISSING)
	await ask(model, bridge=bridge)
	told = '바다와 문화 · 게시판 · 게시글 · 질문게시판 · [이름 A] 결석 문의'
	assert f'{told} · 2026년 3월 8일(일) 09:00 · 비밀글이라 제목만 볼 수 있어요' in model.read(0).values()
	assert MATE not in model.told()


async def test_the_file_room_says_when_the_class_page_that_can_hold_files_was_not_read():
	bridge, library, names = world(snapshot=without(WRITING, described=False, about=Writing()))
	place = Place(number=2, room='files')
	await Papers(bridge, library, names, None).supply([place])
	assert library.open(place, 24000).unread == ('생활 글쓰기 · e-Class 수업계획서 메뉴',)


async def test_an_assignment_tells_what_it_asks_for_and_how_it_is_graded():
	terms = Terms(
		points='20', endings=('pdf', 'hwp'), tries=3, tried=1, group=True, table=Writing(text='사진과 설명: 8\n맺음말: 12')
	)
	task = Task(course=SEA, id=505, kind='assignment', title='팀 발표', due=on(3, 20), terms=terms)
	snapshot = SNAPSHOT.model_copy(update={'tasks': (task, task.model_copy(update={'id': 506, 'score': '18 / 20'}))})
	bridge, library, names = world(snapshot=snapshot)
	count, asked, graded, *table = [row.text for row in library.open(Place(number=1, room='work'), 24000).rows]
	assert asked.endswith('배점 20점 · 받는 파일 형식 pdf, hwp · 제출은 3번까지, 지금까지 1번 냈어요 · 팀이 함께 내는 과제')
	# The score says the points already.
	assert '점수 18 / 20 · 받는 파일' in graded and '배점' not in graded
	assert table[0] == '바다와 문화 · 과제 · 팀 발표 · 채점 기준: 사진과 설명: 8 맺음말: 12'


async def test_a_message_thread_is_opened_and_read_with_who_wrote_when():
	model = Model(
		plan((0, 'messages')),
		open_lines('조별 발표 순서'),
		answer('발표는 3월 18일 2교시예요. [이름 A]님이 알려 줬어요.', '3월 18일 2교시'),
		SUPPORTED,
	)
	reply, bridge = await ask(model, '조별 발표 언제야?')
	assert reply.text == f'발표는 3월 18일 2교시예요. {MATE}님이 알려 줬어요.'
	assert reply.rows[0].text == (
		f'바다와 문화 · 메시지 · 조별 발표 순서 · {MATE} · 2026년 3월 9일(월) 20:00: 우리 조는 두 번째래. 발표는 3월 18일 2교시야.'
	)
	assert ('thread', 31) in bridge.log
	# The file in the thread can be opened from there.
	assert any('스캔.pdf' in line and '아직 열지 않았어요' in line for line in model.read().values())


def posted(*posts, inbox=False):
	"""A class, or an inbox, that holds only these."""

	class Holding(Bridge):
		async def details(self, course):
			return Details(course=course, posts=() if inbox or course != SEA else posts)

		async def inbox(self, page):
			return Posts(posts=posts if inbox else ())

	return Holding()


async def test_a_line_says_what_can_only_be_seen_on_eclass():
	wall = {'by': PROFESSOR, 'staff': True, 'at': on(3, 2, 9, 0), 'text': '읽어 보세요.', 'replies': 2}
	shelf = await room(
		1,
		'boards',
		posted(
			Post(kind='post', title='자료', place='자료실', attached=2, **{**wall, 'replies': 0}),
			Post(kind='discussion', id=802, title='찬반', own_first=True, **wall),
			Post(kind='discussion', id=803, title='끝난 토론', locked=True, **wall),
		),
	)
	files, own_first, locked = [row for row in shelf.rows if '읽어 보세요' not in row.text]
	assert files.text.endswith('첨부 파일 2개는 e-Class에서 볼 수 있어요')
	assert own_first.text.endswith('답글 2개는 내 글을 먼저 올려야 볼 수 있어요') and own_first.lead is None
	assert locked.text.endswith('답글 2개 · 지금은 답글을 쓸 수 없어요') and locked.lead


async def test_an_event_of_a_whole_day_is_told_without_a_time():
	shelf = await room(1, 'guide', posted(Post(kind='event', title='학회', at=on(3, 5, 0, 0), whole_day=True)))
	assert any(row.text.endswith('학회 · 2026년 3월 5일(목)') for row in shelf.rows)


async def test_a_cut_message_says_that_only_its_beginning_is_shown():
	first, second = (row.text for row in (await room(1, 'messages')).rows if row.lead)
	assert first.endswith('앞선 메시지 1개 · 앞부분만 보여요. 열면 전부 읽을 수 있어요') and '앞부분만' not in second


async def test_many_unopened_threads_are_named_as_one():
	threads = [Post(kind='message', id=n, title=f'이야기 {n}', by=MATE, text='앞부분', cut=True, course=SEA) for n in range(1, 6)]
	model = Model(plan((1, 'messages')), MISSING)
	reply, _ = await ask(model, '메시지에 뭐 있어?', posted(*threads, inbox=True))
	assert reply.unread == ('바다와 문화 · 메시지의 긴 글 일부',)


async def test_older_messages_are_opened_from_a_line_that_says_how_far_back_the_list_goes():
	old = Post(
		kind='message', id=35, title='지난 학기', by=PROFESSOR, staff=True, at=on(1, 5, 9, 0), text='교재는 도서관에 있어요.'
	)
	pages = {1: INBOX.model_copy(update={'older': True}), 2: Posts(posts=(old,), older=True)}

	class Holding(Bridge):
		async def inbox(self, page):
			return pages.get(page)

	model = Model(plan((1, 'messages')), open_lines('2026년 3월 7일(토) 전에 온 메시지'), MISSING)
	reply, _ = await ask(model, '지난 학기 교재 메시지 있었어?', Holding())
	assert '바다와 문화 · 메시지: 가장 최근 2개' in model.read(0).values()
	assert any('교재는 도서관에 있어요.' in line for line in model.read(1).values())
	# What was opened is read, and what lies before it is not.
	assert '2026년 1월 5일(월) 전에 온 메시지' in reply.unread and not any('3월 7일' in name for name in reply.unread)
	model = Model(plan((1, 'messages')), answer('3월 16일은 휴강이에요.', '3월 16일은 휴강입니다.'), SUPPORTED)
	reply, _ = await ask(model, '휴강 있어?', Holding())
	assert reply.kind == 'answer' and not any('전에 온 메시지' in name for name in reply.unread)


def letters(first, count, course, place, **facts):
	"""Threads of one class, a day apart, each as long as e-Class shows them."""
	return tuple(
		Post(
			kind='message',
			id=first + n,
			title=f'{place} 안내 {n}',
			by=PROFESSOR,
			staff=True,
			at=on(1, 30, 9, 0) - timedelta(days=n),
			text=f'{n}번째 소식이에요. ' + '가' * 80,
			course=course,
			place=place,
			**facts,
		)
		for n in range(count)
	)


class Archive(Bridge):
	"""An inbox of three pages. The last two hold an earlier semester."""

	def __init__(self, *pages):
		super().__init__()
		self.pages, self.asked = pages, []

	async def inbox(self, page):
		self.asked.append(page)
		held = self.pages[page - 1]
		return held and Posts(posts=held, older=page < len(self.pages))


GONE = letters(100, 70, 77, '반도체의 이해'), (*letters(200, 30, 78, '국제 경제', unread=True), *letters(300, 4, None, ''))


async def test_all_older_messages_come_at_once_by_class_and_a_class_opens_by_its_line():
	model = Model(
		plan((0, 'messages')), open_lines('전에 온 메시지'), open_lines('반도체의 이해 · 모두 70개', '1번째 부분'), MISSING
	)
	bridge = Archive(INBOX.posts, *GONE)
	reply, _ = await ask(model, '작년 반도체 수업 메시지 뭐 있었어?', bridge)
	assert bridge.asked == [1, 2, 3]
	outline = [line for line in model.read(1).values() if line not in model.read(0).values()]
	assert any(x.endswith('수업별로 나눴어요. 필요한 수업을 열면 그 메시지를 읽을 수 있어요') for x in outline)
	assert not any('번째 소식' in x for x in outline)
	assert any(
		'국제 경제 · 모두 30개 · 2026년 1월 1일(목)부터 2026년 1월 30일(금)까지 · 학생이 아직 읽지 않은 메시지 30개' in x
		for x in outline
	)
	assert any('수업과 관계없는 메시지 · 모두 4개' in x for x in outline)
	# A class with many messages has parts of its own, and the model goes on with the one it needs.
	assert any('반도체의 이해 · 모두 70개' in x and '2번째 부분' in x for x in outline)
	opened = '\n'.join(model.read(2).values())
	assert '0번째 소식이에요' in opened and '반도체의 이해 안내 69' not in opened and '국제 경제 안내' not in opened
	assert reply.unread[-1] == '메시지 · 2026년 3월 7일(토) 전에 온 메시지'


async def test_what_is_older_than_a_page_that_did_not_come_can_be_asked_for_again():
	model = Model(plan((0, 'messages')), open_lines('전에 온 메시지'), open_lines('2025년 11월 22일(토) 전에 온 메시지'), MISSING)
	bridge = Archive(INBOX.posts, GONE[0], None, GONE[1])
	reply, _ = await ask(model, '옛날 메시지 찾아 줘', bridge)
	assert bridge.asked == [1, 2, 3, 3]
	assert '메시지 · 2025년 11월 22일(토) 전에 온 메시지' in ' '.join(reply.unread)


async def test_files_that_are_opened_together_are_read_side_by_side(monkeypatch):
	waiting, most = 0, 0

	async def read(data, url, label):
		nonlocal waiting, most
		waiting += 1
		most = max(most, waiting)
		await asyncio.sleep(0.05)
		waiting -= 1
		return [document(label, f'{label}의 내용')], []

	names = ('시험범위.pdf', '교재.pdf', '보고서 양식.hwp')

	def three(data):
		lines = {name: number for name in names for number in numbers_of(data, name) if number in data['can_open']}
		return {'result': 'More', 'evidence': [], 'reply': '', 'places': [], 'open': list(lines.values())}

	monkeypatch.setattr(sources, 'read_data', read)
	model = Model(plan((1, 'files')), three, MISSING)
	await ask(model, '파일들에 뭐라고 써 있어?')
	assert most == 3 and all(f'{name}의 내용' in '\n'.join(model.read(1).values()) for name in names)


async def test_a_message_that_the_student_has_not_read_says_so():
	unread = Post(
		kind='message', id=36, title='휴강', by=PROFESSOR, staff=True, unread=True, at=on(3, 9), text='쉽니다.', course=SEA
	)
	shelf = await room(0, 'messages', inbox(unread))
	assert any('휴강' in row.text and '학생이 아직 읽지 않은 메시지' in row.text for row in shelf.rows)


async def test_the_answers_to_a_discussion_are_opened_from_its_line():
	model = Model(plan((1, 'boards')), open_lines('바다와 나'), MISSING)
	_, bridge = await ask(model, '토론에 다들 뭐라고 썼어?')
	assert ('replies', SEA, 801) in bridge.log
	assert any('해운대에서 본 일출' in line and '토론 · 바다와 나 · 답글' in line for line in model.read().values())


async def test_class_days_tell_what_comes_first_what_was_moved_and_what_has_no_day():
	shelf = await room(1, 'timetable')
	assert [row.text for row in shelf.rows] == [
		'바다와 문화 · 수업 일정: 모두 3개',
		'바다와 문화 · 수업 일정 · 2026년 3월 11일(수) 10:00~12:00 · 내일 · 2주차 1차시, 2주차 2차시',
		'바다와 문화 · 수업 일정 · 2026년 3월 20일(금) 18:00~19:00 · 10일 뒤 · 3주차 1차시 · 보강 (원래 2026년 3월 18일(수))'
		' · 같은 주에 날짜 없이 따로 들을 차시, 아직 출석 기록 없음: 3주차 2차시 온라인 강좌 1',
		'바다와 문화 · 수업 일정 · 2026년 3월 4일(수) 10:00~11:00 · 지난 수업 · 1주차 1차시',
		'바다와 문화 · 수업 일정 · 날짜가 없고 아직 출석 기록도 없는 차시 1개 (보통 온라인 강의예요)',
	]
	# What comes up in the next days also stands with the things to do.
	todo = [row.text for row in (await room(0, 'todo')).rows]
	assert todo[0].endswith('다가오는 수업 1개') and '내일 · 2주차 1차시, 2주차 2차시' in todo[1]
	marks = [row.text for row in (await room(0, 'attendance')).rows]
	assert marks[:2] == [
		'모든 과목 · 출석: 출석 기록이 있는 수업 1개, 그중 지각이나 결석이 있는 수업 0개',
		'바다와 문화 · 출석: 모두 5차시 중 출석 1번, 지각 0번, 결석 0번, 공결 0번, 아직 기록 없음 4번',
	]


async def test_a_file_that_only_the_file_menu_holds_can_be_opened_and_the_others_stand_there_once():
	bridge = Bridge(public_files={'content.php': LISTING, 'index.php': b'slides', 'sugang': b''})
	bridge.files[7007] = b'range'
	model = Model(plan((1, 'files')), open_lines('영수증 양식.hwp'), MISSING)
	await ask(model, '영수증 양식 있어?', bridge)
	lines = list(model.read(0).values())
	assert any(
		line.startswith('바다와 문화 · 파일 · 파일 메뉴에 있는 파일 영수증 양식.hwp · 2026년 3월 6일(금) 올림') for line in lines
	)
	assert sum('시험범위.pdf' in line for line in lines) == 1
	assert ('file', 7007) in bridge.log and any('1장부터 4장까지' in line for line in model.read(1).values())


async def test_online_lessons_of_a_class_without_videos_on_eclass_say_so():
	kept = tuple(task for task in TASKS if task.handed_in)
	bridge, library, names = world(snapshot=SNAPSHOT.model_copy(update={'tasks': kept}))
	told = [row.text for row in library.open(Place(number=1, room='timetable'), 24000).rows if '온라인 강좌 1' in row.text]
	assert [text.endswith('이 수업의 영상은 e-Class에 올라와 있지 않아요') for text in told] == [True]
	assert not any('올라와 있지 않아요' in row.text for row in (await room(1, 'timetable')).rows)


@pytest.mark.parametrize('number', [0, 1])
@pytest.mark.parametrize('name', ['timetable', 'todo'])
async def test_a_class_without_any_day_is_no_empty_timetable(name, number):
	lessons = tuple(
		one.model_copy(update={'day': None, 'begins': None, 'ends': None, 'planned': None, 'mark': None})
		if one.course == SEA
		else one
		for one in SNAPSHOT.lessons
	)
	_, library, _ = world(snapshot=SNAPSHOT.model_copy(update={'lessons': lessons}))
	rows = [row.text for row in library.open(Place(number=number, room=name), 24000).rows]
	held = sum(one.course == SEA for one in lessons)
	told = f'바다와 문화 · 수업 일정 · 수업 날짜가 e-Class에 없어서 언제 수업하는지 알 수 없어요 (차시 {held}개)'
	assert rows.count(told) == 1 and held


async def test_the_place_chosen_first_gets_more_room_and_a_cut_list_is_named_by_its_end():
	many = tuple(
		Task(
			course=SEA, id=2000 + n, kind='assignment', title=f'과제 {n} ' + '긴 이름 ' * 20, due=on(4, 1), how=('online_upload',)
		)
		for n in range(80)
	)
	snapshot = SNAPSHOT.model_copy(update={'tasks': many})
	model = Model(plan((1, 'todo'), (1, 'work'), (1, 'notices')), MISSING)
	reply, _ = await ask(model, snapshot=snapshot)
	held = Counter(' · '.join(line.split(' · ')[:2]) for line in model.read(0).values())
	sizes = [sum(len(line) for line in model.read(0).values() if line.startswith(name)) for name in held]
	assert sum(sizes) < 24_500 and max(sizes) > 10_000
	assert '바다와 문화 · 할 일의 뒷부분' in reply.unread and not any('공지' in name for name in reply.unread)


async def test_when_only_long_texts_were_cut_the_warning_says_so():
	long = [notice.model_copy(update={'id': 910 + n, 'text': '긴 설명입니다. ' * 600}) for n, notice in enumerate(NOTICES * 9)]
	model = Model(plan((1, 'notices')), MISSING)
	reply, _ = await ask(model, snapshot=SNAPSHOT.model_copy(update={'notices': tuple(long)}))
	assert '바다와 문화 · 공지의 긴 글 일부' in reply.unread and '바다와 문화 · 공지' not in reply.unread


async def test_the_syllabus_room_holds_the_schools_plan_and_what_the_class_wrote():
	shelf = await room(1, 'syllabus')
	texts = [row.text for row in shelf.rows]
	assert texts[0] == '바다와 문화 · 학교 수업계획서: 2026학년도 1학기 수업계획서 · 바다와 문화 (SEA101-01)'
	assert '바다와 문화 · 학교 수업계획서 · 성적 평가: 중간고사 30%, 기말고사 40%, 과제 30%' in texts
	# One week stays one line, however many lines it has.
	assert '바다와 문화 · 학교 수업계획서 · 3주차 (3월 16일~3월 22일)\n내용: 항구의 역사\n방법: 강의' in texts
	assert any('교수님이 e-Class에 쓴 글: ' in text and '출석은 매주 확인합니다.' in text for text in texts)
	assert shelf.rows[0].link.startswith('https://sugang.bufs.ac.kr/') and shelf.unread == ()


async def test_the_plans_of_all_classes_stand_side_by_side_with_the_weeks_that_matter_now():
	shelf = await room(0, 'syllabus')
	told = [row.text.replace('바다와 문화 · 학교 수업계획서 · ', '') for row in shelf.rows]
	assert told[0] == GRADED and [text.split(' ')[0] for text in told[1:5]] == ['2주차', '3주차', '8주차', '1주차']
	assert '학사일정: 4/20(월)~4/24(금) 중간고사' in told[3]
	assert told[5:] == ['모든 과목 · 수업계획서: 다른 주의 계획은 각 과목의 수업계획서에 있어요'] and shelf.unread == ()


async def test_what_a_plan_says_for_this_and_the_next_week_stands_among_the_things_to_do():
	for number in (0, 1):
		rows = (await room(number, 'todo')).rows
		weeks = [row for row in rows if '학교 수업계획서' in row.text]
		assert [row.text.split(' · ')[2].split(' ')[0] for row in weeks] == ['2주차', '3주차']
		assert all(row.link.startswith('https://sugang.bufs.ac.kr/') for row in weeks)
	assert not any('학교 수업계획서' in row.text for row in (await room(2, 'todo')).rows)
	silent = Bridge(public_files={'sugang': SourceError('timeout', 'slow')})
	assert (await room(0, 'todo', silent)).unread == ('바다와 문화 · 학교 수업계획서',)


def judged_plans(*days, wrong=()):
	"""A model that finds these days in the plan it was shown first, and a checker that names the wrong plans."""
	dates = [{'day': day, 'time': clock, 'what': what} for day, clock, what in days]
	return Model({'plans': [{'plan': 1, 'dates': dates}]}, {'gists': [], 'dates': list(wrong)})


async def planned(model, known=None, bridge=None):
	bridge, library, names = world(bridge)
	reader, known = Papers(bridge, library, names, model), {} if known is None else known
	await reader.supply([Place(number=0, room='syllabus')])
	await judge_plans(model, library, known, reader)
	return plan_days(library, known)


async def test_a_day_that_only_the_course_plan_names_is_kept_and_asked_for_once():
	model, known = judged_plans(('2026-05-09', '09:00', '현장 답사, 모두 참석')), {}
	day = {'course': '바다와 문화', 'link': PLAN.url, 'day': '2026-05-09', 'time': '09:00', 'what': '현장 답사, 모두 참석'}
	assert await planned(model, known) == {'days': [day], 'unchecked': []}
	# Only what writes a date was sent: no other week, no grading, and nothing of the class without a plan.
	(sent,) = model.shown[0][1]['plans'].values()
	assert sent.startswith('바다와 문화\n10주차 (2026-05-04~2026-05-10)\n') and '5/9(토)' in sent
	assert '항구' not in sent and '중간고사' not in sent
	assert await planned(Model(), known) == {'days': [day], 'unchecked': []}


@pytest.mark.parametrize(
	'day, what, unchecked',
	[
		# Nobody planned these. They only say where the week lies.
		('2026-05-04', '답사 준비', []),
		('2026-05-10', '답사 정리', []),
		('2026-03-02', '개강', []),
		# Something is planned and got lost, so the student has to look at the plan.
		('2026-05-08', '답사', ['바다와 문화']),
		('2026-05-09', '답사 30명', ['바다와 문화']),
		('5월 9일', '답사', ['바다와 문화']),
	],
	ids=['the-week-begins', 'the-week-ends', 'past', 'another-day', 'a-number-from-nowhere', 'no-date'],
)
async def test_a_day_that_the_professor_did_not_write_is_dropped_and_not_in_silence(day, what, unchecked):
	assert await planned(judged_plans((day, '', what))) == {'days': [], 'unchecked': unchecked}


async def test_a_summary_and_a_planned_day_name_people_again_that_gemini_never_read():
	bridge, library, names = world()
	names.add(['오조교'])
	reader = Papers(bridge, library, names, None)
	told = Notice(id=990, course=SEA, title='과제', posted=NOW, text='과제는 3월 20일까지 오조교에게 내세요.')
	held = Library(Board(SNAPSHOT.model_copy(update={'notices': (told,)}), NOW), 'ko', Stock())
	dates = [{'day': '2026-03-20', 'time': '', 'what': '[이름 A]에게 과제 제출'}]
	model = Model(
		{'notices': [{'notice': 1, 'matters': 'Act', 'gist': '과제를 3월 20일까지 [이름 A]에게 내야 해요.', 'dates': dates}]},
		{'gists': [], 'dates': []},
	)
	found = (await notes(model, held, {}, reader))[990]
	assert '오조교' not in model.told()
	assert (found['gist'], found['dates'][0]['what']) == ('과제를 3월 20일까지 오조교에게 내야 해요.', '오조교에게 과제 제출')
	plan = Dated(library.courses[0], PLAN.url, '바다와 문화\n5/9 답사, 오조교', '5/9 답사, 오조교', date(2026, 6, 30))
	model, known = judged_plans(('2026-05-09', '', '답사, [이름 A]')), {}
	with pytest.MonkeyPatch.context() as patch:
		patch.setattr('eclass.assistant.dated', lambda library: [plan])
		await judge_plans(model, library, known, reader)
		assert plan_days(library, known)['days'][0]['what'] == '답사, 오조교'
	assert '오조교' not in model.told()


async def test_the_card_looks_a_month_back_even_when_one_page_of_the_inbox_covers_days():
	def page(first, days, **facts):
		posts = tuple(
			Post(kind='message', id=first + n, title=f'메시지 {first + n}', at=NOW - timedelta(days=days + n), unread=True)
			for n in range(3)
		)
		return Posts(posts=posts, **facts)

	pages = {1: page(1, 1, older=True), 2: page(4, 10, older=True), 3: page(7, 29, older=True), 4: page(10, 60)}

	class Busy(Bridge):
		async def inbox(self, number):
			self.log.append(number)
			return pages.get(number)

	async def letters_of(bridge):
		_, library, names = world(bridge)
		await Papers(bridge, library, names, None).recent()
		return letters_on_card(library.board, library.stock.letters), library.stock

	found, stock = await letters_of(bridge := Busy())
	assert [one['title'] for one in found['unread']] == [f'메시지 {n}' for n in (1, 2, 3, 4, 5, 6, 7, 8)] and not found['gap']
	# What is older is not read, and a question still begins with the newest page alone.
	assert bridge.log == [1, 2, 3] and stock.inbox is pages[1]
	del pages[3]
	found, _ = await letters_of(Busy())
	assert found['gap'] and len(found['unread']) == 6


async def test_long_course_plans_never_push_out_what_was_missed():
	missed = tuple(
		Task(course=SEA, id=5000 + n, kind='assignment', title=f'놓친 과제 {n}', how=('text',), due=at, closes=at)
		for n in range(8)
		for at in [NOW - timedelta(days=n + 1)]
	)
	library = Library(Board(SNAPSHOT.model_copy(update={'tasks': missed}), NOW), 'ko', Stock())
	week = Week('제2주', date(2026, 3, 9), date(2026, 3, 15), tuple(f'제2주 {"글 " * 280}{n}' for n in range(20)), (), '')
	library.stock.plans[SEA] = CoursePlan(PLAN.url, Syllabus(PLAN.url, '', week.lines, (), (week,)), False)
	texts = [row.text for row in library.open(Place(number=0, room='todo'), 6000).rows]
	assert all(any(f'놓친 과제 {n}' in text for text in texts) for n in range(8)) and any('제2주' in text for text in texts)


async def test_days_that_nobody_judged_or_that_the_checker_turned_down_name_their_class():
	nothing = {'days': [], 'unchecked': ['바다와 문화']}
	assert await planned(judged_plans(('2026-05-09', '', '현장 답사'), wrong=[1])) == nothing
	assert await planned(Model(None, None)) == nothing
	assert await planned(None) == nothing
	assert (
		await planned(
			judged_plans(('2026-05-09', '', '현장 답사')), bridge=Bridge(silent=('hide',), public_files={'sugang': b''})
		)
		== nothing
	)


async def test_a_class_without_a_plan_link_says_so_and_is_not_called_unread():
	shelf = await room(2, 'syllabus')
	texts = [row.text for row in shelf.rows]
	assert any('학교 수업계획서로 가는 링크가 없어서' in text for text in texts)
	assert any('첫 주에 안내합니다.' in text for text in texts) and shelf.unread == ()


@pytest.mark.parametrize('failure', [SourceError('timeout', 'slow'), LookupError()], ids=['no-answer', 'empty-plan'])
async def test_a_plan_that_could_not_be_read_is_named(failure, monkeypatch):
	bridge = Bridge()
	bridge.public_files = {'sugang': failure}
	if isinstance(failure, LookupError):

		async def read(get, url):
			raise failure

		monkeypatch.setattr('eclass.papers.syllabus_site.read', read)
	shelf = await room(1, 'syllabus', bridge)
	assert shelf.unread == ('바다와 문화 · 학교 수업계획서',)
	assert shelf.rows[0].text == '바다와 문화 · 학교 수업계획서: 이번에 읽지 못했어요. 비어 있다는 뜻이 아니에요'
	assert any('출석은 매주 확인합니다.' in row.text for row in shelf.rows)


def without(course, **changes):
	courses = tuple(one.model_copy(update=changes) if one.id == course else one for one in COURSES)
	return SNAPSHOT.model_copy(update={'courses': courses})


@pytest.mark.parametrize(
	'changes, unread',
	[
		({'described': False, 'about': Writing()}, ('생활 글쓰기 · e-Class 수업계획서 메뉴', '생활 글쓰기 · 학교 수업계획서')),
		(
			{'about': Writing(text='첫 주에 안내합니다.', cut=True)},
			('생활 글쓰기 · 학교 수업계획서', '생활 글쓰기 · 수업계획서 · e-Class 수업계획서 메뉴'),
		),
	],
	ids=['page-not-read', 'page-cut'],
)
async def test_a_plan_whose_link_may_stand_where_nobody_read_is_not_called_missing(changes, unread):
	bridge, library, names = world(snapshot=without(WRITING, **changes))
	place = Place(number=2, room='syllabus')
	await Papers(bridge, library, names, None).supply([place])
	shelf = library.open(place, 24000)
	assert shelf.unread == unread and not any('링크가 없어서' in row.text for row in shelf.rows)


async def test_a_total_and_the_professors_that_were_not_read_are_named():
	bridge, library, names = world(snapshot=without(WRITING, described=False, teachers=()))
	places = [Place(number=2, room='scores'), Place(number=2, room='guide')]
	await Papers(bridge, library, names, None).supply(places)
	assert [library.open(place, 24000).unread for place in places] == [
		('생활 글쓰기 · 지금까지의 합계',),
		('생활 글쓰기 · 담당 교수',),
	]
	# When the whole list is missing, one line says so for all classes.
	bare = tuple(course.model_copy(update={'described': False}) for course in COURSES)
	bridge, library, names = world(snapshot=SNAPSHOT.model_copy(update={'courses': bare}))
	await Papers(bridge, library, names, None).supply([Place(number=0, room='scores')])
	assert library.open(Place(number=0, room='scores'), 24000).unread == ('모든 과목 · 지금까지의 합계',)


HOME = 'https://canvas.bufs.ac.kr/courses'


@pytest.mark.parametrize(
	'asked, told',
	[
		(
			f'{HOME}/102/assignments/syllabus?module_item_id=5 여기 뭐라고 써 있어?',
			'[e-Class: class 2, assignments/syllabus] 여기 뭐라고 써 있어?',
		),
		(f'{HOME}/999/files 이건?', '[링크] 이건?'),
		(f'{HOME}/101/assignments/501에서 언제까지야?', '[e-Class: class 1, assignments/501: 답사 보고서]에서 언제까지야?'),
		(f'{HOME}/101/discussion_topics/901#x 설명해줘', '[e-Class: class 1, discussion_topics/901: 기말시험 안내] 설명해줘'),
		(f'{HOME}/101이 뭐야', '[e-Class: class 1]이 뭐야'),
		(
			f'{HOME}/101/assignments/501/submissions/7 이거',
			'[e-Class: class 1, assignments/501/submissions: 답사 보고서] 이거',
		),
		(f'{HOME}/101/files/7001?wrap=1 요약해줘', '[e-Class: class 1, files/7001: 시험범위.pdf] 요약해줘'),
		(
			f'{HOME}/101/assignments/501,{HOME}/101/assignments/502 비교',
			'[e-Class: class 1, assignments/501: 답사 보고서][e-Class: class 1, assignments/502: 1주차 퀴즈] 비교',
		),
	],
	ids=['course-plan', 'not-my-class', 'an-assignment', 'a-notice', 'a-class', 'a-submission', 'a-file', 'two-links'],
)
async def test_a_pasted_link_names_its_class_and_page_without_an_address(asked, told):
	model = Model(plan((2, 'syllabus')), MISSING)
	await ask(model, asked)
	assert model.shown[0][1]['question'] == told


async def test_a_pasted_link_to_a_page_gets_its_title_once_the_pages_were_read():
	bridge, library, names = world(snapshot=SNAPSHOT.model_copy(update={'tasks': (*TASKS, IN_LESSON)}))
	link = f'{HOME}/101/pages/rules?module_item_id=7015'
	assert library.refer(link) == '[e-Class: class 1, pages/rules]'
	assert library.refer(f'{HOME}/101/modules/items/7015') == '[e-Class: class 1, modules/items/7015: 수업 규칙]'
	await Papers(bridge, library, names, None).supply([Place(number=1, room='guide')])
	assert library.refer(link) == '[e-Class: class 1, pages/rules: 수업 규칙]'


async def test_the_work_room_names_the_files_that_were_handed_in():
	assert any('답사 보고서' in row.text and '낸 파일 답사 최종본.hwp' in row.text for row in (await room(1, 'work')).rows)


async def test_a_classmate_is_hidden_however_the_name_is_spelled():
	names = Names(['바 교수'])
	names.add(['마 친구(12)', 'Mina Test', '바교수(3)', '[본인]'])
	assert names.hide('마친구가 묻고 마 친구(12)는 답했어요. 바교수님, mina test, MinaTest, minatesting') == (
		'[이름 A]가 묻고 [이름 A]는 답했어요. 바교수님, [이름 B], [이름 B], minatesting'
	)
	assert names.show('[이름 A]님과 [이름 B]님, [이름 C]님') == '마 친구님과 Mina Test님, [이름 C]님'


async def test_a_classmate_with_a_name_of_two_syllables_is_hidden_only_where_it_stands_alone():
	names = Names()
	names.add(['이상'])
	assert names.hide('이상, 결석 3번 이상이면 F예요. (이상)') == '[이름 A], 결석 3번 이상이면 F예요. ([이름 A])'


@pytest.mark.parametrize('spelled', ['YILDIZ DENEME', 'Yıldız Deneme', 'yildiz deneme', 'YILDİZ DENEME'])
async def test_a_classmate_whose_name_has_a_turkish_letter_ends_no_visit(spelled):
	names = Names()
	names.add(['Yıldız Deneme'])
	assert names.hide(f'{spelled}: 안녕') == '[이름 A]: 안녕'


async def test_hundreds_of_classmates_do_not_hold_up_an_answer():
	names, syllables = Names(), '가나다라마바사아자차카타파하'
	names.add(first + second + third for first in '김이박최' for second in syllables for third in syllables)
	assert len(names.written) == 784
	lines = [f'수업 시작 10분이 지나서 오면 지각이에요. {name}님, 안녕하세요? ' * 3 for name in ['박나다', '한 줄'] * 300]
	began = time.perf_counter()
	hidden = [names.hide(line) for line in lines]
	assert time.perf_counter() - began < 5
	assert '박나다' not in hidden[0] and hidden[0].count('[이름 ') == 3 and hidden[1] == lines[1]


async def test_other_students_are_letters_for_the_model_and_names_again_for_the_student():
	model = Model(
		plan((1, 'boards'), (1, 'guide')),
		answer('[이름 A]님이 범위를 물었고, 교수님은 5장은 나오지 않는다고 답했어요.', '5장'),
		SUPPORTED,
	)
	reply, bridge = await ask(
		model, f'{MATE}가 뭐 물어봤어? 나는 {ME}야', previous=[{'question': f'{MATE} 알아?', 'reply': 'missing'}]
	)
	# Who the classmates are is known once the class was read. Until then only the student's own name is hidden.
	assert model.shown[0][1]['question'] == f'{MATE}가 뭐 물어봤어? 나는 [본인]야'
	told = json.dumps([data for _, data in model.shown[1:]], ensure_ascii=False)
	assert MATE not in told and ME not in model.told()
	assert '[이름 A]가 뭐 물어봤어? 나는 [본인]야' in told and '[이름 A] 알아?' in told
	assert '팀원 [본인], [이름 A]' in told and f'작성 {PROFESSOR} (교수·조교)' in told
	assert reply.text == f'{MATE}님이 범위를 물었고, 교수님은 5장은 나오지 않는다고 답했어요.'
	assert any(MATE in row.text for row in reply.rows)
	# Everything the model read went through the container first.
	assert all(line in bridge.hidden for line in (row.text for row in reply.rows))


@pytest.mark.parametrize(
	'data, reason',
	[
		(b'\0unsupported', '여기서 읽을 수 없는 형식의 파일이에요'),
		(b'limit', '파일이 너무 커서 읽지 못했어요'),
		(b'encrypted', '암호가 걸려 있어서 읽지 못했어요'),
		(b'malformed', '파일이 손상되어 읽지 못했어요'),
		(b'blank', '읽을 수 있는 글이 없어요'),
		(None, 'e-Class가 파일을 내주지 않았어요. 잠겨 있거나 20MB보다 큰 파일일 수 있어요'),
		(b'cut', '일부만 읽었어요'),
	],
	ids=['kind', 'too-large', 'password', 'damaged', 'no-text', 'locked-or-too-large', 'partly'],
)
async def test_a_file_that_was_not_read_says_which_reason_it_was(data, reason):
	bridge = Bridge()
	bridge.files[RANGE.id] = data
	model = Model(plan((1, 'notices')), open_lines('시험범위.pdf'), MISSING)
	reply, _ = await ask(model, bridge=bridge)
	named = f'바다와 문화 · 공지 · 기말시험 안내 · 첨부 파일 시험범위.pdf: {reason}'
	assert reply.unread == (named,)
	assert named in model.read().values()


async def test_unread_reasons_are_told_in_english_too():
	bridge = Bridge()
	bridge.files[RANGE.id] = b'encrypted'
	model = Model(plan((1, 'notices')), open_lines('시험범위.pdf'), MISSING)
	reply, _ = await ask(model, bridge=bridge, language='en')
	assert reply.unread == ('바다와 문화 · Notices · 기말시험 안내 · attached file 시험범위.pdf: protected by a password',)


async def test_a_picture_the_model_could_not_read_and_a_tall_one_are_named(monkeypatch):
	model = Model(plan((1, 'notices')), open_lines('포스터.png'), MISSING, seen=None)
	reply, _ = await ask(model)
	assert reply.unread == ('바다와 문화 · 공지 · 기말시험 안내 · 그림 포스터.png: 그림을 읽지 못했어요',)

	monkeypatch.setattr(sources, 'picture_tiles', lambda data: (((data, 'image/png'),), True))
	model = Model(plan((1, 'notices')), open_lines('포스터.png'), MISSING)
	reply, _ = await ask(model)
	assert reply.unread == ('바다와 문화 · 공지 · 기말시험 안내 · 그림 포스터.png: 그림이 길어서 아래쪽은 읽지 못했어요',)


@pytest.mark.parametrize(
	'files, reason',
	[
		(
			{'content.php': LISTING, 'index.php': SourceError('unreadable', 'over the 20 MB limit')},
			'파일이 너무 커서 읽지 못했어요',
		),
		({'content.php': SourceError('timeout', 'slow')}, '이번에는 가져오지 못했어요'),
		({'content.php': b'<content><content_playing_info/></content>'}, '여기서 읽을 수 없는 형식의 파일이에요'),
	],
	ids=['too-large', 'no-answer', 'a-video'],
)
async def test_a_class_document_that_was_not_read_says_why(files, reason):
	model = Model(plan((1, 'files')), open_lines('1주차 강의안'), MISSING)
	reply, _ = await ask(model, bridge=Bridge(public_files=files))
	assert reply.unread == (f'바다와 문화 · 파일 · 강의자료 1주차 강의안 · PDF: {reason}',)


async def test_a_class_document_is_fetched_from_the_schools_document_server_only():
	model = Model(plan((1, 'files')), open_lines('1주차 강의안'), answer('1쪽은 바다의 정의예요.', '바다의 정의'), SUPPORTED)
	reply, bridge = await ask(model, '강의안에 뭐가 있어?')
	assert reply.rows[0].text == '바다와 문화 · 파일 · 강의자료 1주차 강의안 · PDF · 슬라이드 1: 바다의 정의'
	assert [url for kind, *(url,) in bridge.log if kind == 'public'] == [
		'https://commons.bufs.ac.kr/viewer/ssplayer/uniplayer_support/content.php?content_id=abc123def',
		'https://commons.bufs.ac.kr/index.php?act=down&content_id=abc123def',
	]
	for elsewhere in ('https://example.invalid/a.pdf', 'http://commons.bufs.ac.kr/a.pdf', '//example.invalid/a.pdf'):
		listing = f'<content><content_download_uri>{elsewhere}</content_download_uri></content>'.encode()
		with pytest.raises(Exception, match='kind'):
			download(listing)
	with pytest.raises(Exception, match='broken'):
		download(b'<!DOCTYPE content [<!ENTITY a "b">]><content><content_download_uri>/a</content_download_uri></content>')


@pytest.mark.parametrize('silent, kind', [(('hide',), 'offline'), ((), 'missing')])
async def test_nothing_is_asked_when_the_container_cannot_hide_the_question(silent, kind):
	model = Model(plan((0, 'todo')), MISSING)
	reply, _ = await ask(model, bridge=Bridge(silent=silent))
	assert reply.kind == kind and bool(model.shown) == (kind == 'missing')


async def test_a_file_whose_lines_the_container_could_not_hide_counts_as_unread():
	bridge = Bridge()
	hide = bridge.hide

	async def choosy(lines):
		return None if any('1장부터' in line for line in lines) else await hide(lines)

	bridge.hide = choosy
	model = Model(plan((1, 'notices')), open_lines('시험범위.pdf'), MISSING)
	reply, _ = await ask(model, bridge=bridge)
	assert '1장부터' not in model.told()
	assert reply.unread == ('바다와 문화 · 공지 · 기말시험 안내 · 첨부 파일 시험범위.pdf',)


@pytest.mark.parametrize(
	'wrong',
	[
		{'open': [999, 0, -3]},
		# A line without a lead, and one that is open already.
		{'open': [1]},
		{'places': [{'number': 9, 'room': 'files'}, {'number': 0, 'room': 'boards'}, {'number': 1, 'room': 'notices'}]},
	],
	ids=['unknown-lines', 'a-line-that-leads-nowhere', 'places-that-do-not-exist'],
)
async def test_a_wrong_number_from_the_model_opens_nothing_and_is_answered_once_with_why(wrong):
	model = Model(plan((1, 'notices')), *[{**MISSING, 'result': 'More', **wrong}] * 2)
	reply, bridge = await ask(model)
	assert reply.kind == 'missing' and not [read for read in bridge.log if read[0] != 'public']
	assert reply.places == (Place(number=1, room='notices'),) and len(model.shown) == 3
	assert model.shown[2][1]['rejected']['why'].startswith('What you chose is open already or cannot be opened.')


async def test_at_most_eight_places_then_four_places_and_four_leads_are_opened_at_a_time():
	every = [(1, room) for room in ROOMS] + [(2, 'notices'), (2, 'work')]

	def greedy(data):
		return {**MISSING, 'result': 'More', 'open': data['can_open'], 'places': plan(*every)['places']}

	model = Model(plan(*every), greedy, MISSING)
	reply, bridge = await ask(model)
	assert len(reply.places) == 8 + 4
	leads = ('file', 'page', 'thread', 'replies')
	opened = [read for read in bridge.log if read[0] in leads or 'content.php' in str(read[-1])]
	assert len(opened) == 4


async def test_a_question_stops_after_six_rounds_and_within_its_budget_of_lines():
	def greedy(data):
		assert sum(map(len, data['lines'].values())) < 62_000
		return {**MISSING, 'result': 'More', 'open': data['can_open'], 'places': plan(*((1, room) for room in ROOMS))['places']}

	model = Model(plan((1, 'syllabus')), *[greedy] * 6)
	reply, _ = await ask(model)
	assert reply.kind == 'missing' and sum(name == 'Reading' for name, _ in model.shown) == 6
	assert any('교재.pdf' in name for name in reply.unread)


async def test_the_last_round_is_told_that_nothing_more_can_be_opened():
	rooms = ('work', 'todo', 'guide', 'lessons', 'boards', 'scores')
	model = Model(plan((1, 'notices')), *({**MISSING, 'result': 'More', 'places': plan((1, name))['places']} for name in rooms))
	reply, _ = await ask(model)
	asked = [data for name, data in model.shown if name == 'Reading']
	assert len(asked) == 6 and reply.kind == 'missing' and len(reply.places) == 6
	assert asked[-1]['over'] and asked[-1]['can_open'] == [] and not any('over' in data for data in asked[:-1])


async def test_one_look_adds_no_more_than_its_share_of_lines():
	model = Model(plan((1, 'syllabus')), open_lines('교재.pdf'), MISSING)
	await ask(model)
	before, after = model.read(0), model.read(1)
	assert sum(map(len, after.values())) - sum(map(len, before.values())) < 24_500


async def test_a_reply_with_a_number_that_is_only_in_an_unopened_file_never_reaches_the_student():
	model = Model(plan((1, 'notices')), *[answer('범위는 1장부터 4장까지예요.', '시험범위.pdf')] * 6)
	reply, _ = await ask(model)
	assert (reply.kind, reply.text) == ('missing', '')


async def test_details_that_did_not_arrive_are_named_and_what_is_known_is_still_shown():
	shelf = await room(1, 'scores', Bridge(silent=('details',)))
	texts = [row.text for row in shelf.rows]
	assert texts[0] == '바다와 문화 · 성적 반영 비율, 점수와 피드백: 이번에 읽지 못했어요. 비어 있다는 뜻이 아니에요'
	assert any('지금까지의 합계 87.5%' in text for text in texts)
	assert shelf.unread == ('바다와 문화 · 성적 반영 비율, 점수와 피드백',)
	shelf = await room(0, 'messages', Bridge(silent=('inbox',)))
	assert shelf.unread == ('모든 과목 · 메시지',)


async def test_parts_that_eclass_did_not_give_or_does_not_show_are_told_apart():
	bridge = Bridge()

	async def details(course):
		return DETAILS.model_copy(update={'unread': ('boards',), 'closed': ('discussions',)})

	bridge.details = details
	shelf = await room(1, 'boards', bridge)
	texts = [row.text for row in shelf.rows]
	assert '바다와 문화 · 게시판: 다 읽지 못했어요. 여기 없는 내용이 더 있을 수 있어요' in texts
	assert '바다와 문화 · 토론: 이 수업에서는 볼 수 없어요. 쓰지 않거나 학생에게 닫혀 있어요' in texts
	assert shelf.unread == ('바다와 문화 · 게시판',)


async def test_only_classes_with_a_quiz_need_their_details_for_the_work_room():
	bridge = Bridge()
	shelf = await room(0, 'work', bridge)
	assert bridge.log == [('details', SEA)]
	assert any(
		row.text
		== '바다와 문화 · 과제 · 퀴즈 1주차 퀴즈 · 응시 방법: 제한 시간 20분, 응시 1번까지, 문제 10개, 한 문제씩 보여 줌, 지나간 문제로 돌아갈 수 없음'
		for row in shelf.rows
	)


async def test_what_was_read_once_is_not_fetched_again_for_a_follow_up():
	bridge, library, names = world()
	reader = Papers(bridge, library, names, Model())
	lead = Lead('file', (RANGE.id,), '시험범위.pdf', '바다와 문화 · 공지', '')
	for _ in range(2):
		await reader.supply([Place(number=1, room='files'), Place(number=0, room='messages'), Place(number=1, room='syllabus')])
		assert len((await reader.open(lead, 24000)).rows) == 2
	assert sorted(read[0] for read in bridge.log) == ['details', 'file', 'inbox', 'public']


async def test_the_index_gives_sizes_only_for_rooms_that_were_read():
	bridge, library, names = world()
	before = library.index()['1']
	assert 'notices 1, work 2, lessons 2, timetable 3, attendance 1' in before and before.endswith(
		'syllabus, files, boards, scores, messages, guide'
	)
	await Papers(bridge, library, names, None).supply([Place(number=1, room='boards'), Place(number=1, room='messages')])
	after = library.index()['1']
	assert 'boards 4' in after and 'messages 5' in after and 'syllabus,' in after
	assert library.index()['0'].startswith(
		'모든 과목: todo 4, notices 1, work 3, timetable 3, attendance 1, syllabus, files, scores, messages 5'
	)


@pytest.mark.parametrize('language', ['ko', 'en'])
async def test_every_line_of_every_room_names_its_class_and_stands_alone(language):
	bridge, library, names = world(language=language)
	reader = Papers(bridge, library, names, Model())
	for name in ROOMS:
		place = Place(number=1, room=name)
		await reader.supply([place])
		shelf = library.open(place, 24000)
		assert shelf.rows and shelf.unread == (), name
		for row in shelf.rows:
			assert row.text.startswith('바다와 문화 · '), row.text
			assert row.source.startswith('바다와 문화 · ') and row.link.startswith('https://'), row.text
			if row.lead:
				paper = await reader.open(row.lead, 24000)
				assert all(line.text.startswith(f'{row.lead.source} · {row.lead.name}') for line in paper.rows), row.text
