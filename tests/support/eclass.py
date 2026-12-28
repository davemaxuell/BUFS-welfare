"""Made-up classes, and an e-Class that is not there."""

import asyncio
import json
import threading
from datetime import date, datetime
from datetime import time as hour
from uuid import uuid4

from app.core.clock import KST
from app.features.eclass.container.shapes import (
	Average,
	Course,
	Details,
	File,
	Lesson,
	Material,
	Menu,
	Notice,
	Page,
	Post,
	Posts,
	Rules,
	Snapshot,
	Stored,
	Task,
	Team,
	Weight,
	Writing,
)
from app.tools.public_sites.sources import SourceError

from . import eclass
from .private import request_private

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


class Browser(eclass.Bridge):
	"""Follows the EclassBrowser protocol over the made-up student of the reading tests."""

	live = False

	def __init__(self, **how):
		self.failure = ''
		self.signed_in = True
		self.readings = 0
		# Replies of e-Class that are lost, and reads after which the sign-in is over.
		self.unreadable = 0
		self.ends_on = ()
		self.closed = threading.Event()
		super().__init__(**how)

	async def open(self):
		self.log.append('open')

	async def verify(self, *, refresh=False):
		confirmed = self.signed_in.pop(0) if isinstance(self.signed_in, list) else self.signed_in
		self.log.append(('verify', confirmed))
		return confirmed

	async def overview(self):
		self.log.append('overview')
		if 'overview' in self.ends_on:
			self.failure = 'signed_out'
			return None
		if self.unreadable:
			self.unreadable -= 1
			return None
		self.readings += 1
		if self.readings == 1:
			return SNAPSHOT
		# A later reading is told apart by the names of its classes.
		courses = tuple(course.model_copy(update={'name': f'{course.name} (새로 읽음)'}) for course in SNAPSHOT.courses)
		return SNAPSHOT.model_copy(update={'courses': courses})

	async def details(self, course):
		if 'details' in self.ends_on:
			self.failure = 'signed_out'
			return None
		return await super().details(course)

	async def close(self):
		self.closed.set()


class Model:
	"""Every notice is one to know about. A question looks where it is told and finds nothing, unless scripted."""

	def __init__(self):
		self.shown = []
		self.places = [{'number': 0, 'room': 'todo'}]
		self.holding = ''
		# What it answers, and a word of the lines that say so.
		self.answer = None
		# The notices cannot be judged.
		self.deaf = False
		self.held, self.cancelled = threading.Event(), threading.Event()
		self.release = threading.Event()

	async def structured(self, messages, schema, **options):
		data = json.loads(messages[-1]['content'])
		self.shown.append((schema.__name__, data))
		if schema.__name__ == self.holding:
			self.held.set()
			try:
				# The test thread sets it, so it cannot be an asyncio.Event.
				while not self.release.is_set():  # noqa: ASYNC110
					await asyncio.sleep(0.01)
			except asyncio.CancelledError:
				self.cancelled.set()
				raise
		if schema.__name__ == 'Faults':
			return schema(gists=[], dates=[])
		if schema.__name__ == 'Notes':
			if self.deaf:
				return None
			return schema(
				notices=[
					{'notice': int(key), 'matters': 'Know', 'gist': '확인해 주세요.', 'dates': []} for key in data['notices']
				]
			)
		if schema.__name__ == 'Plan':
			return schema(request='Look', places=self.places)
		if schema.__name__ == 'Check':
			return schema(result='Supported', fault='')
		if self.answer:
			reply, word = self.answer
			evidence = [int(key) for key, line in data['lines'].items() if word in line]
			return schema(result='Answer', evidence=evidence, reply=reply, places=[], open=[])
		return schema(result='Missing', evidence=[], reply='', places=[], open=[])

	def asked(self, schema):
		return sum(name == schema for name, _ in self.shown)


class Visit:
	def __init__(self, client, **how):
		self.client, self.browsers = client, []
		self.model = client.app.state.private_interpreter = Model()

		def factory():
			self.browsers.append(Browser(**how))
			return self.browsers[-1]

		client.app.state.eclass_factory = factory
		self.start()

	def start(self):
		start = request_private(self.client, 'start_eclass', language='ko').json()
		self.proof, self.step = start['proof'], start['step']

	@property
	def browser(self):
		return self.browsers[-1]

	def command(self, action, **extra):
		return {'step': self.step, 'message_id': str(uuid4()), 'action': action, **extra}

	def post(self, command):
		return request_private(self.client, 'eclass', self.proof, **command)

	def act(self, action, **extra):
		response = self.post(self.command(action, **extra))
		assert response.status_code == 200, response.text
		result = response.json()['result']
		self.step = result['step']
		return result

	def signed_in(self):
		self.act('connect')
		return self.act('resume')

	def notes(self):
		return request_private(self.client, 'eclass_notes', self.proof)

	def status(self):
		return request_private(self.client, 'status', self.proof)
