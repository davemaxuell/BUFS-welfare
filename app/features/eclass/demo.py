"""A made-up student with made-up classes, in the shape e-Class itself answers. Dates move with today, so every state shows."""

import io
import re
import zipfile
from datetime import date, datetime, time, timedelta, timezone
from functools import cache
from urllib.parse import parse_qs, urlsplit
from xml.sax.saxutils import escape

from app.core.clock import KST
from app.features.eclass.container.site import ADDRESSES

from .board import CANVAS

TERM = {'name': '연습 학기', 'start_at': '2026-08-31T15:00:00Z'}
SEA, WRITING, HARBOR, SAFETY = 101, 102, 103, 201
CLASSES = (
	(SEA, '바다와 문화 01분반', TERM),
	(WRITING, '생활 글쓰기 02분반', TERM),
	(HARBOR, '항구 도시 데이터 01분반', TERM),
	(SAFETY, '[안전센터] 재학생 안전교육', {'name': '기본 학기', 'start_at': None}),
)
MENUS = (
	('과목홈', ''),
	('공지', '/announcements'),
	('과제 및 평가', '/assignments'),
	('주차학습', '/external_tools/49'),
	('강의자료실', '/external_tools/3'),
)
# The made-up professors. The safety training has none.
TEACHERS = {SEA: (31, '윤가람'), WRITING: (32, '문서진'), HARBOR: (33, '남궁솔')}
STUDENT = 1
# The school's course plan of the first class, under a class code that does not exist.
PLAN_CODE = 'ZZZZ101'
SUGANG = 'https://sugang.bufs.ac.kr/MRD/EnrollTotalLectureSchedule_RD'
COMMONS = 'https://commons.bufs.ac.kr'
DOCUMENT_INFO = '/viewer/ssplayer/uniplayer_support/content.php'
SLIDES, READING = 'demoslides0001', 'demoreading0001'
TEAM_PICTURE, EXAM_RANGE, REPORT_FORM, MEETING, BOOKS = 1, 90101, 5011, 6001, 5021
PACKING, MANNERS, REVIEW = 4401, 4402, 4403
# How the made-up e-Class calls the second page of the inbox.
OLDER = 'older'


def _at(days: int, hour: int = 23, minute: int = 59) -> str:
	"""A moment some days from today in Korea, written the way e-Class writes it."""
	day = datetime.now(KST).date() + timedelta(days=days)
	return datetime.combine(day, time(hour, minute), KST).astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def _video(
	number: int, title: str, minutes: int, opens: int, due: int, done: bool = False, mark: str | None = None, late: int = 7
) -> dict:
	return {
		'module_item_id': 7000 + number,
		'content_type': 'attendance_item',
		'title': title,
		'completed': done,
		'attendance_status': mark,
		'content_data': {
			'item_id': 8000 + number,
			'item_content_type': 'commons',
			'item_content_data': {'duration': minutes * 60},
			'use_attendance': True,
			'unlock_at': _at(opens, 0, 0),
			'due_at': _at(due),
			'late_at': _at(due + late),
			'lock_at': _at(due + 60),
		},
	}


def _heading(number: int, title: str) -> dict:
	return {'module_item_id': 7000 + number, 'content_type': 'sub_header', 'title': title}


def _placed(number: int, assignment: int, title: str) -> dict:
	return {
		'module_item_id': 7000 + number,
		'content_type': 'assignment',
		'content_id': assignment,
		'title': title,
		'content_data': {},
	}


def _work(number: int, name: str, text: str, due: int | None, closes: int | None, how: str = 'online_upload', **sent) -> dict:
	return {
		'id': number,
		'name': name,
		'description': text,
		'due_at': None if due is None else _at(due),
		'lock_at': None if closes is None else _at(closes),
		'unlock_at': None,
		'submission_types': [how],
		'points_possible': 20,
		'submission': {'workflow_state': 'unsubmitted', 'submitted_at': None, 'grade': None, **sent},
	}


def _notice(number: int, title: str, message: str, days: int, read: bool = False, files: tuple[str, ...] = ()) -> dict:
	return {
		'id': number,
		'title': title,
		'message': message,
		'posted_at': _at(-days, 10, 0),
		'created_at': _at(-days, 10, 0),
		'read_state': 'read' if read else 'unread',
		'attachments': [_attachment(100 * number + i) for i in range(1, len(files) + 1)],
	}


# In how many days the class that was called off is made up for.
MAKEUP = 5


def _korean(days: int) -> str:
	day = datetime.now(KST).date() + timedelta(days=days)
	return f'{day.month}월 {day.day}일({"월화수목금토일"[day.weekday()]})'


def _lessons() -> dict[int, list[dict]]:
	return {
		SEA: [
			{
				'title': '12주차',
				'module_items': [
					_heading(1, '1차시'),
					_video(2, '등대와 항로 이야기 1', 24, -12, -5, done=True, mark='attendance'),
					_heading(3, '2차시'),
					_video(4, '바닷길과 이주', 31, -12, -5),
				],
			},
			{
				'title': '13주차',
				'module_items': [
					_heading(5, '1차시'),
					_video(6, '섬마을의 노래 1', 18, -5, 1, done=True),
					_video(7, '섬마을의 노래 2', 22, -5, 1),
					_placed(8, 501, '현장 답사 보고서'),
				],
			},
			{
				'module_id': 14,
				'title': '14주차',
				'module_items': [
					_heading(9, '1차시'),
					_video(10, '항구의 음식', 27, 3, 10),
					_handout(14, '항구 음식 읽기 자료', READING),
					{
						'module_item_id': 7015,
						'content_type': 'wiki_page',
						'content_id': PACKING,
						'title': _pages()[PACKING][0],
						'content_data': {'url': _pages()[PACKING][1]},
					},
				],
			},
		],
		WRITING: [],
		HARBOR: [
			{
				'title': '11주차',
				'module_items': [_heading(11, '1차시'), _video(12, '물동량 자료 읽기', 35, -30, -16, mark='absent')],
			}
		],
		SAFETY: [{'title': '안전교육', 'module_items': [_video(13, '실험실 안전 기초', 50, -20, 6, late=0)]}],
	}


def _pages() -> dict[int, tuple[str, str, str]]:
	"""The pages that the professor of the first class wrote, by number: the title, the name in the address and the text."""
	form = f'<a href="/courses/{SEA}/files/{REPORT_FORM}?verifier=demo{REPORT_FORM}&amp;wrap=1">보고서_양식.docx</a>'
	return {
		PACKING: (
			'현장 답사 준비물',
			'hyeonjang-dabsa-junbimul',
			'<h2>꼭 챙길 것</h2><ul><li>학생증 (박물관 무료 입장)</li><li>필기구와 작은 수첩</li><li>물 한 병</li></ul>'
			f'<p>비가 와도 답사는 갑니다. 우산보다 비옷이 편해요.</p><p>수첩에 적을 내용은 {form}을 미리 보고 오세요.</p>',
		),
		MANNERS: (
			'수업 규칙',
			'sueob-gyucig',
			'<p>수업 시작 10분이 지나서 오면 지각, 30분이 지나면 결석입니다.</p>'
			'<p>늦게 낸 과제는 하루에 1점씩 뺍니다. 사정이 있으면 마감 전에 알려 주세요.</p>',
		),
		REVIEW: ('기말시험 정리 문제', 'gimalsiheom-jeongri-munje', '<p>시험 일주일 전에 엽니다.</p>'),
	}


def _page_list() -> list[dict]:
	return [
		{'page_id': number, 'title': title, 'url': name, 'locked_for_user': number == REVIEW}
		for number, (title, name, _) in _pages().items()
	]


def _page(number: int) -> dict:
	title, name, body = _pages()[number]
	teacher, by = TEACHERS[SEA]
	return {
		'title': title,
		'url': name,
		'body': body,
		'updated_at': _at(-4, 9, 30),
		'edited_by': {'id': teacher, 'display_name': by},
	}


def _all_work() -> dict[int, list[dict]]:
	return {
		SEA: [
			{
				**_work(
					501,
					'현장 답사 보고서',
					'<p>답사한 곳의 사진 2장과 느낀 점을 A4 2쪽으로 정리해 PDF로 올려 주세요.</p><p>표지에는 과목명만 적습니다.</p>'
					f'<p>양식: <a href="{CANVAS}/courses/{SEA}/files/{REPORT_FORM}?verifier=demo{REPORT_FORM}&amp;wrap=1">'
					'보고서_양식.docx</a></p>',
					3,
					5,
				),
				'allowed_extensions': ['pdf'],
				'allowed_attempts': 3,
				'rubric': [
					{
						'id': 'r1',
						'description': '사진과 설명',
						'points': 8,
						'long_description': '직접 찍은 사진 2장에 언제 어디인지 적기',
						'ratings': [{'description': '충분함', 'points': 8}, {'description': '하나가 빠짐', 'points': 4}],
					},
					{'id': 'r2', 'description': '수업 내용과 이어지는 점', 'points': 12, 'ratings': []},
				],
			},
			_work(
				502,
				'중간 소감문',
				'<p>한 쪽 분량입니다.</p>',
				-40,
				-38,
				workflow_state='graded',
				submitted_at=_at(-41, 21, 10),
				grade='18',
			),
		],
		WRITING: [
			_work(511, '자기소개서 고쳐 쓰기', '<p>첫 원고에 받은 의견을 반영해 다시 제출하세요.</p>', -1, 2),
			_work(512, '독서 기록 4', '<p>책 한 권을 골라 기록장 양식에 맞춰 적습니다.</p>', -9, -9),
			{**_work(513, '문장 부호 퀴즈', '', 2, 2, how='online_quiz'), 'quiz_id': 61},
		],
		HARBOR: [{**_work(521, '팀 발표 자료', '<p>팀장 한 명만 제출합니다.</p>', 8, 8), 'group_category_id': 7}],
		SAFETY: [_work(531, '안전교육 만족도 조사', '<p>영상 시청 뒤에 참여해 주세요.</p>', None, None)],
	}


def _notices() -> dict[int, list[dict]]:
	return {
		SEA: [
			_notice(
				901,
				'기말시험 안내',
				f'<p>기말시험은 {_korean(9)} 10:00에 A동 201호에서 봅니다.</p><p>필기구와 학생증을 가져오세요. 범위는 9주차부터 14주차까지입니다.</p>',
				1,
				files=('기말시험_범위.docx',),
			),
			_notice(902, '가을 학기를 시작하며', '<p>만나서 반갑습니다. 한 학기 동안 즐겁게 공부해요.</p>', 100, read=True),
		],
		WRITING: [
			_notice(
				911,
				'이번 주 휴강과 보강',
				f'<p>{_korean(2)} 수업은 쉽니다. 보강은 {_korean(MAKEUP)} 18:00에 B동 105호에서 합니다.</p>',
				0,
			)
		],
		HARBOR: [_notice(921, '팀 구성표', '<p><img src="/files/1/preview" alt=""></p>', 6)],
		SAFETY: [
			_notice(
				931,
				'안전교육 이수 안내',
				f'<p>{_korean(6)}까지 영상을 끝까지 보아야 이수로 처리됩니다. 문의: 051-000-0000</p>'
				'<p><a href="https://example.invalid/safety">자세한 안내</a></p>',
				12,
			)
		],
	}


def _attendance() -> tuple[dict[int, list[dict]], dict[int, list[dict]]]:
	marks = {
		SEA: {(4, 2): 'absent', (9, 1): 'late'},
		WRITING: {},
		HARBOR: {(3, 1): 'absent', (6, 2): 'absent', (11, 1): 'absent'},
	}
	recorded = {
		course: [
			{
				'week_position': week,
				'lesson_position': lesson,
				'attendance_status': odd.get((week, lesson), 'attendance' if week < 13 else 'none'),
			}
			for week in range(1, 16)
			for lesson in (1, 2)
		]
		for course, odd in marks.items()
	}
	return recorded, _timetable()


def _timetable() -> dict[int, list[dict]]:
	"""Two classes meet twice a week. The third meets once and is online for the rest, and its next class was moved."""
	today = datetime.now(KST).date()
	off, instead = today + timedelta(days=2), today + timedelta(days=MAKEUP)

	def lesson(number: int, day: date | None, hour: int) -> dict:
		moved = {'makeup_date': instead.isoformat(), 'makeup_start_time': '18:00:00', 'makeup_end_time': '19:00:00'}
		return {
			'lesson_position': number,
			'class_date': day and day.isoformat(),
			'class_start_time': f'{hour}:00:00' if day else None,
			'class_end_time': f'{hour + 1}:00:00' if day else None,
			'display_class_date': None if day else '온라인 강좌 1',
			**(moved if hour == 13 and day == off else {'makeup_date': None}),
		}

	found: dict[int, list[dict]] = {SEA: [], WRITING: [], HARBOR: []}
	for week in range(1, 16):
		monday = _monday() + timedelta(weeks=week - 1)
		days = [monday + timedelta(days=1), monday + timedelta(days=2)]
		for course, hour in ((SEA, 11), (HARBOR, 15)):
			held = [lesson(number, day, hour) for number, day in enumerate(days, 1)]
			found[course].append({'week_position': week, 'lessons': held})
		once = [lesson(1, monday + timedelta(days=off.weekday()), 13), lesson(2, None, 13)]
		found[WRITING].append({'week_position': week, 'lessons': once})
	return found


# The files of the made-up classes are built here, so that nothing from a real class is kept in the project.
NAMESPACES = 'http://schemas.openxmlformats.org'
OFFICE = 'application/vnd.openxmlformats-officedocument'
WORD = f'{NAMESPACES}/wordprocessingml/2006/main'
SLIDE = (
	f'xmlns:p="{NAMESPACES}/presentationml/2006/main" xmlns:a="{NAMESPACES}/drawingml/2006/main" '
	f'xmlns:r="{NAMESPACES}/officeDocument/2006/relationships"'
)


def _packed(parts: dict[str, str]) -> bytes:
	held = io.BytesIO()
	with zipfile.ZipFile(held, 'w', zipfile.ZIP_DEFLATED) as packed:
		for name, content in parts.items():
			# A fixed date, so that the same words always make the same file.
			entry = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
			entry.compress_type = zipfile.ZIP_DEFLATED
			packed.writestr(entry, '<?xml version="1.0" encoding="UTF-8"?>' + content)
	return held.getvalue()


def _types(kinds: dict[str, str]) -> str:
	overrides = ''.join(f'<Override PartName="/{name}" ContentType="{OFFICE}.{kind}+xml"/>' for name, kind in kinds.items())
	return (
		f'<Types xmlns="{NAMESPACES}/package/2006/content-types">'
		'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
		f'<Default Extension="xml" ContentType="application/xml"/>{overrides}</Types>'
	)


def _relations(*targets: tuple[str, str]) -> str:
	rows = ''.join(
		f'<Relationship Id="rId{number}" Type="{NAMESPACES}/officeDocument/2006/relationships/{kind}" Target="{target}"/>'
		for number, (kind, target) in enumerate(targets, 1)
	)
	return f'<Relationships xmlns="{NAMESPACES}/package/2006/relationships">{rows}</Relationships>'


@cache
def docx(title: str, *blocks: str | tuple) -> bytes:
	"""A Word document. A block is a paragraph, or a list of rows for a table."""

	def paragraph(text: str) -> str:
		return f'<w:p><w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p>'

	body = [paragraph(title)]
	for block in blocks:
		if isinstance(block, str):
			body.append(paragraph(block))
			continue
		rows = ''.join(f'<w:tr>{"".join(f"<w:tc>{paragraph(cell)}</w:tc>" for cell in row)}</w:tr>' for row in block)
		body.append(f'<w:tbl><w:tblPr/><w:tblGrid>{"<w:gridCol/>" * len(block[0])}</w:tblGrid>{rows}</w:tbl>')
	return _packed(
		{
			'[Content_Types].xml': _types({'word/document.xml': 'wordprocessingml.document.main'}),
			'_rels/.rels': _relations(('officeDocument', 'word/document.xml')),
			'word/document.xml': f'<w:document xmlns:w="{WORD}"><w:body>{"".join(body)}</w:body></w:document>',
		}
	)


def _shapes(lines: tuple[str, ...]) -> str:
	"""The first line is the title of the slide, the others its text."""

	def shape(number: int, kind: str, held: tuple[str, ...]) -> str:
		paragraphs = ''.join(f'<a:p><a:r><a:t>{escape(line)}</a:t></a:r></a:p>' for line in held)
		return (
			f'<p:sp><p:nvSpPr><p:cNvPr id="{number}" name="Text {number}"/><p:cNvSpPr/><p:nvPr><p:ph type="{kind}"/></p:nvPr>'
			f'</p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/>{paragraphs}</p:txBody></p:sp>'
		)

	tree = shape(2, 'title', lines[:1]) + (shape(3, 'body', lines[1:]) if lines[1:] else '')
	return (
		'<p:cSld><p:spTree><p:nvGrpSpPr><p:cNvPr id="1" name=""/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr><p:grpSpPr/>'
		f'{tree}</p:spTree></p:cSld>'
	)


@cache
def pptx(*slides: tuple[tuple[str, ...], str]) -> bytes:
	"""A presentation. Each slide is its lines and the speaker's notes, which can be empty."""
	parts, kinds, ids = {}, {'ppt/presentation.xml': 'presentationml.presentation.main'}, []
	for number, (lines, notes) in enumerate(slides, 1):
		name = f'ppt/slides/slide{number}.xml'
		kinds[name] = 'presentationml.slide'
		parts[name] = f'<p:sld {SLIDE}>{_shapes(lines)}</p:sld>'
		ids.append(f'<p:sldId id="{255 + number}" r:id="rId{number}"/>')
		if notes:
			held = f'ppt/notesSlides/notesSlide{number}.xml'
			kinds[held] = 'presentationml.notesSlide'
			parts[held] = f'<p:notes {SLIDE}>{_shapes(("", notes))}</p:notes>'
			parts[f'ppt/slides/_rels/slide{number}.xml.rels'] = _relations(
				('notesSlide', f'../notesSlides/notesSlide{number}.xml')
			)
			parts[f'ppt/notesSlides/_rels/notesSlide{number}.xml.rels'] = _relations(('slide', f'../slides/slide{number}.xml'))
	return _packed(
		{
			'[Content_Types].xml': _types(kinds),
			'_rels/.rels': _relations(('officeDocument', 'ppt/presentation.xml')),
			'ppt/presentation.xml': f'<p:presentation {SLIDE}><p:sldIdLst>{"".join(ids)}</p:sldIdLst>'
			'<p:sldSz cx="12192000" cy="6858000"/><p:notesSz cx="6858000" cy="9144000"/></p:presentation>',
			'ppt/_rels/presentation.xml.rels': _relations(
				*(('slide', f'slides/slide{number}.xml') for number in range(1, len(slides) + 1))
			),
			**parts,
		}
	)


@cache
def picture(*rows: tuple[str, ...]) -> bytes:
	"""A table drawn as a picture, in plain Latin letters. The first row is its heading."""
	from PIL import Image, ImageDraw, ImageFont

	image = Image.new('RGB', (900, 90 + 70 * (len(rows) - 1)), 'white')
	draw, font = ImageDraw.Draw(image), ImageFont.load_default(size=30)
	draw.text((30, 28), rows[0][0], fill='black', font=font)
	for number, row in enumerate(rows[1:]):
		top = 90 + 70 * number
		draw.line((20, top - 12, 880, top - 12), fill='gray', width=2)
		for left, cell in zip((30, 250, 650), row):
			draw.text((left, top), cell, fill='black', font=font)
	held = io.BytesIO()
	image.save(held, 'PNG')
	return held.getvalue()


def _handout(number: int, title: str, content: str) -> dict:
	"""A document in a lesson. It has no length and no dates, and reading it is not asked for."""
	return {
		'module_item_id': 7000 + number,
		'content_type': 'attendance_item',
		'title': title,
		'content_data': {
			'item_id': 8000 + number,
			'item_content_type': 'commons',
			'item_content_data': {'content_id': content, 'content_type': 'sharedocs'},
			'use_attendance': False,
		},
	}


def _files() -> dict[int, tuple[str, str, bytes]]:
	"""Every file of the made-up classes by number: its name, its type and its bytes."""
	word = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
	return {
		TEAM_PICTURE: (
			'team.png',
			'image/png',
			picture(
				('PORT DATA 01 - TEAM LIST', ''),
				('TEAM', 'TOPIC', 'TALK'),
				('Team 1', 'Ferry routes', 'Week 14'),
				('Team 2', 'Ship arrivals', 'Week 14'),
				('Team 3', 'Container volume', 'Week 15'),
			),
		),
		EXAM_RANGE: (
			'기말시험_범위.docx',
			word,
			docx(
				'바다와 문화 기말시험 범위',
				'9주차부터 14주차까지의 강의와 읽기 자료에서 나옵니다.',
				(
					('주차', '주제'),
					('9~10주차', '항구의 탄생'),
					('11~12주차', '바닷길과 이주'),
					('13~14주차', '섬과 항구의 생활'),
				),
				'서술형 3문항과 단답형 10문항입니다. 교재는 볼 수 없습니다.',
			),
		),
		REPORT_FORM: (
			'보고서_양식.docx',
			word,
			docx('현장 답사 보고서', '1. 다녀온 곳과 날짜', '2. 본 것과 들은 것', '3. 수업 내용과 이어지는 점'),
		),
		MEETING: (
			'면담_안내.docx',
			word,
			docx('글쓰기 면담 안내', '한 사람에 15분씩 만납니다.', '고쳐 쓴 원고를 한 부 가져오세요.'),
		),
		BOOKS: (
			'참고문헌_목록.docx',
			word,
			docx(
				'보고서에 쓸 수 있는 참고문헌',
				'「바다의 인문학」',
				'「항구 도시의 탄생」',
				'보고서에는 이 가운데 두 권 이상을 인용하세요.',
			),
		),
	}


def _attachment(number: int) -> dict:
	name, kind, data = _files()[number]
	return {
		'id': number,
		'display_name': name,
		'filename': name,
		'content-type': kind,
		'url': f'{CANVAS}/files/{number}/download?download_frd=1&verifier=demo{number}',
		'size': len(data),
		'locked_for_user': False,
		'created_at': _at(-20, 10, 0),
	}


def _monday() -> date:
	"""The first day of week 1. This week is week 13."""
	today = datetime.now(KST).date()
	return today - timedelta(days=today.weekday() + 7 * 12)


def _semester() -> tuple[int, int]:
	first = _monday()
	return first.year, 2 if first.month >= 8 else 1


def _plan_address(kind: str = '') -> str:
	year, half = _semester()
	return f'{SUGANG}{kind}.aspx?year={year}&hakgi={half}&gyogwamokCd={PLAN_CODE}&bunban=01&gyosuCd='


def _plan_page() -> str:
	data = _plan_address('_XML')
	return (
		'<!DOCTYPE html><html><head><meta charset="utf-8"><title>수업계획서</title></head><body>'
		'<div id="crownix-viewer"></div><script type="text/javascript">\n//<![CDATA[\n'
		"window.onload =function(){  var viewer = new m2soft.crownix.Viewer('https://rdserver.example.invalid/service',"
		"'crownix-viewer');  viewer.openFile('https://sugang.bufs.ac.kr/MRD/%2fPLAN.mrd','/rfn "
		f"[{data}]');}};\n//]]>\n</script></body></html>"
	)


WEEKS = (
	('수업 소개와 바다를 보는 눈', '강의'),
	('지도에 그린 바다', '강의'),
	('배를 만드는 사람들', '강의, 영상'),
	('등대와 항로', '강의, 토론'),
	('바다의 신앙과 축제', '강의'),
	('어촌의 하루', '강의, 영상'),
	('바다를 건넌 말과 음식', '강의, 토론'),
	('중간시험', '시험'),
	('항구의 탄생 1', '강의'),
	('항구의 탄생 2', '강의, 발표'),
	('바닷길과 이주 1', '강의'),
	('바닷길과 이주 2', '강의, 토론'),
	('섬마을의 노래와 생활', '강의, 영상'),
	('항구의 음식과 현장 답사 발표', '발표'),
	('기말시험', '시험'),
)


def presentation() -> date:
	"""Next week's day that only the course plan names."""
	return _monday() + timedelta(weeks=13, days=3)


def _plan() -> str:
	"""The data behind the course plan, with the field names the school uses."""
	year, half = _semester()
	fields = {
		'제목': f'{year}학년도 {half}학기 수업계획서',
		'YEAR': str(year),
		'HAKGI': str(half),
		'GYOGWAMOK_CD': PLAN_CODE,
		'GYOGWAMOK_NM': '바다와 문화',
		'BUNBAN': '01',
		'GYOSU_NM': TEACHERS[SEA][1],
		'ISU_GB_NM': '교양선택',
		'HAKJEOM': '3.0',
		'BIGO_TIME': '화3, 목3',
		'BIGO_HOSIL': 'A201',
		'GANGJWA_GOAL': '바다와 항구가 사람들의 생활과 문화를 어떻게 만들었는지 설명할 수 있다.',
		'GANGJWA_OP_BANGBEOP': '강의와 토론으로 진행하고, 학기 중에 현장 답사를 한 번 갑니다.',
		'GYOJAE': '별도 교재 없이 강의자료를 나누어 줍니다.',
		'중간고사': '30',
		'GIMAL': '30',
		'GWAJE': '20',
		'QUIZ': '10',
		'CHULSEOK': '10',
		'TOTAL': '100',
		'MID_YN': 'Y',
		'GIMAL_YN': 'Y',
		'GWAJE_YN': 'Y',
		'QUIZ_YN': 'Y',
		'CHULSEOK_YN': 'Y',
		'GWAJE1': '현장 답사 보고서 (A4 2쪽, 사진 2장)',
		'SANGDAM_PL': '수요일 15시-16시, 인문관 3층 연구실',
		'CHAMGO_SAHANG': '수업 시간의 3분의 1을 넘게 결석하면 성적을 받을 수 없습니다.',
		# The school's data holds these too. They never reach a student's screen.
		'EMAIL': 'professor@example.invalid',
		'TEL_NO': '051-000-0000',
		'BOOK_NO_01': '1',
		'BOOK_NM_01': '바다에서 읽는 도시 이야기',
	}
	for week, (topic, how) in enumerate(WEEKS, 1):
		first = _monday() + timedelta(weeks=week - 1)
		fields |= {
			f'F_JUCHA{week}': topic,
			f'F_JUCHA{week}_BANGBEOP': how,
			f'주차별관리_주차{week}': '1',
			f'주차{week}기간': f'{first.isoformat()}~{(first + timedelta(days=6)).isoformat()}',
		}
	day, start = presentation(), _monday() + timedelta(weeks=13)
	fields['F_JUCHA14_BIGO'] = f'발표회 {day.month}/{day.day}({"월화수목금토일"[day.weekday()]}) 13:00, 모두 참석'
	ends = start + timedelta(days=4)
	fields['주차14학사일정'] = f'{start.month}/{start.day}(월)~{ends.month}/{ends.day}(금) 기말고사'
	rows = ''.join(f'<{name}>{escape(value)}</{name}>' for name, value in fields.items())
	return f'<?xml version="1.0"?><Table><row>{rows}</row></Table>'


def _document_info(content: str) -> str:
	address = f'/index.php?module=xn_media_content2013&act=download&content_id={content}&file_subpath=original'
	return (
		'<?xml version="1.0" encoding="utf-8"?><content version="1.0"><content_playing_info version="1.0">'
		f'<content_id>{content}</content_id><content_type>sharedocs</content_type><content_duration>0</content_duration>'
		f'<content_download_uri>{escape(address)}</content_download_uri></content_playing_info></content>'
	)


def _documents() -> dict[str, bytes]:
	"""The class documents that the video server holds, by their names there."""
	return {
		SLIDES: pptx(
			(('1주차: 바다를 보는 눈', '바다는 길이자 일터였습니다.', '이번 학기에 다룰 것: 항로, 이주, 항구의 생활'), ''),
			(
				('항구가 생기는 조건', '배가 쉴 수 있는 잔잔한 물', '짐을 옮길 수 있는 땅', '사람이 모이는 시장'),
				'기말시험에서 세 조건을 예와 함께 설명하게 할 수 있습니다.',
			),
			(('다음 시간 준비', '내가 가 본 항구나 바닷가를 하나 떠올려 오세요.'), ''),
		),
		READING: docx(
			'참고 문헌 목록',
			'1. 바다에서 읽는 도시 이야기, 3장 "항구의 음식"',
			'2. 섬마을 구술 자료집, 노래 편',
			'3. 등대 박물관 전시 안내문',
		),
	}


def _classes() -> list[dict]:
	found = []
	for course, name, _ in CLASSES:
		body = f'<p>{name} 수업입니다. 질문은 수업 뒤에 받아요.</p>'
		if course == SEA:
			body += f'<p><a href="{escape(_plan_address())}">수업계획서 보기</a></p>'
		teacher = TEACHERS.get(course)
		found.append(
			{
				'id': course,
				'syllabus_body': body,
				'teachers': [{'id': teacher[0], 'display_name': teacher[1]}] if teacher else [],
				'enrollments': [{'type': 'student', 'computed_current_score': 90.0 if course == SEA else None}],
				'apply_assignment_group_weights': course == SEA,
			}
		)
	return found


def _resources(course: int) -> list[dict]:
	if course != SEA:
		return [{'title': '1주차 강의자료.pdf'}, {'title': '참고 문헌 목록.pdf'}]

	def held(number: int, title: str, about: str, content: str, kind: str, name: str) -> dict:
		return {
			'resource_id': number,
			'title': title,
			'description': about,
			'position': number,
			'published': True,
			'commons_content': {'content_id': content, 'content_type': kind, 'file_name': name},
		}

	return [
		held(1, '1주차 강의자료', '수업에서 보여 준 발표 자료예요.', SLIDES, 'sharedocs', 'week1.pptx'),
		held(2, '참고 문헌 목록', '', READING, 'sharedocs', 'reading.docx'),
		held(3, '항로 지도 영상', '', 'demovideo0001', 'readystream', 'routes.mp4'),
	]


def _post(number: int, name: str, title: str, content: str | None, days: int, depth: int = 0, **extra) -> dict:
	written = datetime.now(KST).date() - timedelta(days=days)
	return {
		'id': number,
		'depth': depth,
		'user_name': name,
		'is_post_owner': False,
		'title': title,
		'is_notice': False,
		'is_secret': False,
		'view_count': 12,
		'attachment_count': 0,
		'comment_count': 0,
		'created_at': f'{written.isoformat()} 14:20:00',
		'content': content,
		**extra,
	}


def _boards() -> dict[str, object]:
	posts = [
		_post(
			3001,
			'정다온',
			'답사 보고서 사진은 꼭 직접 찍어야 하나요?',
			'<p>박물관 안에서는 사진을 못 찍는 곳이 있어서요.</p>',
			3,
		),
		_post(
			3002,
			TEACHERS[SEA][1],
			'직접 찍은 사진이 좋아요',
			'<p>직접 찍은 사진이 가장 좋아요. 못 찍는 곳은 안내문 사진이나 직접 그린 그림도 괜찮고, 출처를 꼭 적어 주세요.</p>',
			2,
			depth=1,
		),
		_post(
			3003,
			'한바다',
			'2차시 영상이 중간에 멈춰요',
			'<p>20분쯤에서 멈추는데 출석이 될까요?</p>',
			8,
			is_post_owner=True,
		),
		_post(3004, '서하늘', '비밀글입니다', None, 9, is_secret=True),
	]
	found = {ADDRESSES['boards'].format(course=course): [] for course, _, _ in CLASSES if course != SEA}
	found[ADDRESSES['boards'].format(course=SEA)] = [
		{'id': 11, 'slug': 'qna', 'type': 'qna', 'title': '질문 게시판', 'use_secret_post': True}
	]
	found[ADDRESSES['posts'].format(course=SEA, board=11, page=1)] = {
		'items': posts,
		'pagination': {'total': len(posts), 'current_page': 1, 'last_page': 1, 'per_page': 20},
	}
	return found


def _discussion() -> tuple[list[dict], dict]:
	topics = [
		{
			'id': 880,
			'title': '내가 아는 바다 이야기',
			'message': '<p>고향이나 여행에서 만난 바다 이야기를 하나씩 들려주세요. 다섯 줄이면 충분해요.</p>',
			'posted_at': _at(-10, 9, 0),
			'author': {'id': TEACHERS[SEA][0], 'display_name': TEACHERS[SEA][1]},
			'discussion_subentry_count': 2,
		}
	]
	view = {
		'participants': [{'id': 21, 'display_name': '정다온'}, {'id': 22, 'display_name': '오이든'}],
		'view': [
			{
				'id': 9001,
				'user_id': 21,
				'message': '<p>할머니 댁 앞바다에서는 새벽마다 미역을 널었어요.</p>',
				'created_at': _at(-8, 20, 15),
			},
			{
				'id': 9002,
				'user_id': 22,
				'message': '<p>처음 본 등대가 생각보다 작아서 놀랐던 기억이 있어요.</p>',
				'created_at': _at(-6, 11, 40),
			},
		],
	}
	return topics, view


def _messages() -> dict[str, object]:
	teacher, writer = TEACHERS[SEA], TEACHERS[WRITING]
	system, classmate, me = (90, 'e-Class 알림'), (21, '정다온'), (STUDENT, '한바다')
	long = '\n'.join(
		(
			'여러분, 현장 답사 준비를 안내해요.',
			f'답사는 {_korean(5)} 14:00에 정문 앞에서 모여 함께 출발합니다. 늦으면 기다리기 어려우니 10분 전까지 와 주세요.',
			'교통비는 학교에서 내고, 박물관 입장은 학생증을 보여 주면 무료입니다.',
			'걷는 시간이 길어서 편한 신발을 신고 오세요. 바닷가는 바람이 세니 겉옷도 챙기면 좋아요.',
			'사진을 찍어도 되는 곳과 안 되는 곳이 있으니 안내해 주시는 분의 말씀을 잘 들어 주세요.',
			'답사에 올 수 없는 사람은 미리 알려 주면 다른 과제를 드릴게요.',
			'보고서는 답사 뒤 과제 화면에서 냅니다.',
		)
	)
	threads = (
		(7001, '현장 답사 준비 안내', SEA, teacher, [(teacher, long, 1, ())]),
		(
			7002,
			'글쓰기 면담 일정',
			WRITING,
			writer,
			[(writer, '면담 안내를 파일로 보내요. 가능한 시간을 답장해 주세요.', 2, (MEETING,))],
		),
		(7003, '과제 마감 알림', SEA, system, [(system, '현장 답사 보고서 마감이 3일 남았습니다.', 0, ())]),
		(7004, '출석 알림', HARBOR, system, [(system, '11주차 1차시 출석이 결석으로 처리되었습니다.', 15, ())]),
		(
			7005,
			'팀 발표 역할',
			HARBOR,
			classmate,
			[
				(classmate, '제가 자료를 모을게요. 그래프는 누가 만들까요?', 5, ()),
				(me, '제가 그래프를 만들게요.', 4, ()),
				(classmate, '좋아요. 그럼 수요일까지 모아서 보내 드릴게요.', 4, ()),
			],
		),
		(7006, '첫 수업 안내', SEA, teacher, [(teacher, '첫 수업은 A동 201호에서 해요. 강의계획서를 미리 읽어 오세요.', 88, ())]),
	)
	unread = (7001, 7003)
	names = {course: name for course, name, _ in CLASSES}
	rows, found = [], {}
	for number, subject, course, other, messages in threads:
		people = [{'id': other[0], 'name': other[1]}, {'id': me[0], 'name': me[1]}]
		sent = [
			{
				'id': number * 10 + place,
				'author_id': author[0],
				'body': body,
				'created_at': _at(-days, 9 + place, 30),
				'attachments': [_attachment(file) for file in files],
				'forwarded_messages': [],
			}
			for place, (author, body, days, files) in enumerate(messages)
		]
		common = {'id': number, 'subject': subject, 'context_code': f'course_{course}', 'context_name': names[course]}
		rows.append(
			{
				**common,
				'last_message': sent[-1]['body'][:100],
				'last_message_at': sent[-1]['created_at'],
				'message_count': len(sent),
				'workflow_state': 'unread' if number in unread else 'read',
				'participants': people,
				'audience': [other[0]],
			}
		)
		# e-Class gives the newest message first.
		found[ADDRESSES['thread'].format(thread=number)] = {**common, 'participants': people, 'messages': sent[::-1]}
	rows.sort(key=lambda row: row['last_message_at'], reverse=True)
	found[ADDRESSES['inbox'].format(page=1)] = rows[:5]
	found[ADDRESSES['inbox'].format(page=OLDER)] = rows[5:]
	return found


def _weights() -> list[dict]:
	def group(name: str, weight: int, *assignments: dict) -> dict:
		return {'name': name, 'group_weight': weight, 'assignments': list(assignments)}

	return [
		group('과제', 20, {'id': 501}, {'id': 502, 'score_statistics': {'min': 11.0, 'mean': 15.4, 'max': 20.0}}),
		group('퀴즈', 10),
		group('시험', 60),
		group('출석', 10),
	]


def _feedback() -> list[dict]:
	teacher, name = TEACHERS[SEA]
	return [
		{
			'assignment_id': 502,
			'assignment': {
				'name': '중간 소감문',
				'points_possible': 20,
				'rubric': [
					{'id': 'c1', 'description': '자기 경험', 'points': 10, 'ratings': []},
					{'id': 'c2', 'description': '수업 내용과의 연결', 'points': 10, 'ratings': []},
				],
			},
			'workflow_state': 'graded',
			'grade': '18',
			'score': 18,
			'graded_at': _at(-33, 16, 0),
			'rubric_assessment': {
				'c1': {'points': 10, 'comments': '겪은 일이 생생하게 드러났어요.'},
				'c2': {'points': 8, 'comments': '4주차 등대 이야기와 이어 보면 더 좋아요.'},
			},
			'submission_comments': [
				{
					'author_id': teacher,
					'author_name': name,
					'comment': '마지막 문단이 특히 좋았어요. 다음에는 참고한 자료의 출처를 적어 주세요.',
					'created_at': _at(-33, 16, 5),
				}
			],
		}
	]


def _quizzes() -> list[dict]:
	return [
		{
			'id': 61,
			'title': '문장 부호 퀴즈',
			'description': '<p>쉼표와 마침표의 쓰임을 묻습니다. 수업 자료를 보고 풀어도 돼요.</p>',
			'time_limit': 15,
			'allowed_attempts': 1,
			'question_count': 10,
			'one_question_at_a_time': True,
			'cant_go_back': True,
			'has_access_code': False,
		}
	]


def answers() -> dict[str, object]:
	"""Every address that the reader may ask for, and nothing else."""
	pages: dict[str, object] = {
		ADDRESSES['me']: {
			'id': STUDENT,
			'name': '한바다',
			'short_name': '한바다',
			'login_id': '20990000',
			'primary_email': 'bada@example.invalid',
		},
		ADDRESSES['courses'].format(page=1): [{'id': number, 'name': name, 'term': term} for number, name, term in CLASSES],
		ADDRESSES['classes'].format(page=1): _classes(),
	}
	lessons, work, notices, (attendance, weeks) = _lessons(), _all_work(), _notices(), _attendance()
	topics, view = _discussion()
	for course, _, _ in CLASSES:
		for part, held in (
			('lessons', lessons[course]),
			('work', work[course]),
			('notices', notices[course]),
			('attendance', attendance.get(course, [])),
			('timetable', weeks.get(course, [])),
			('files', _resources(course)),
			('folder', [_attachment(EXAM_RANGE), _attachment(BOOKS)] if course == SEA else []),
			('menus', [{'label': label, 'html_url': f'/courses/{course}{path}'} for label, path in MENUS]),
			('discussions', topics if course == SEA else []),
			('pages', _page_list() if course == SEA else []),
			(
				'calendar',
				[
					{
						'title': '현장 답사: 등대 박물관',
						'start_at': _at(5, 14, 0),
						'end_at': _at(5, 17, 0),
						'location_name': '정문 앞에서 출발',
						'description': '<p>학생증을 꼭 가져오세요.</p>',
					}
				]
				if course == SEA
				else [],
			),
			(
				'team',
				[
					{
						'name': '3조 · 컨테이너 물동량',
						'users': [{'id': STUDENT, 'name': '한바다'}, {'id': 21, 'name': '정다온'}, {'id': 22, 'name': '오이든'}],
					}
				]
				if course == HARBOR
				else [],
			),
			('weights', _weights() if course == SEA else []),
			('feedback', _feedback() if course == SEA else []),
			('quizzes', _quizzes() if course == WRITING else []),
		):
			pages[ADDRESSES[part].format(course=course, page=1)] = held
	pages[ADDRESSES['replies'].format(course=SEA, topic=880)] = view
	for number, (_, name, _) in _pages().items():
		pages[ADDRESSES['page'].format(course=SEA, slug=name)] = _page(number)
	pages[ADDRESSES['item'].format(course=SEA, module=14, item=7015)] = {'content_details': {'locked_for_user': False}}
	for number in _files():
		pages[ADDRESSES['file'].format(file=number)] = _attachment(number)
	return {**pages, **_boards(), **_messages()}


async def get(path: str) -> tuple:
	# The verifier only says that the file was handed out. The made-up e-Class takes any.
	known, path = answers(), re.sub(r'\?verifier=[^&]*$', '', path)
	return (200, known[path], OLDER if path == ADDRESSES['inbox'].format(page=1) else '') if path in known else (404, None)


async def fetch(path: str) -> tuple[int, bytes]:
	found = re.match(r'/files/([0-9]+)/download\?', path)
	held = found and _files().get(int(found[1]))
	return (200, held[2]) if held else (404, b'')


async def public(url: str) -> bytes:
	"""The addresses of the school that need no sign-in: the course plan and the class documents."""
	parts = urlsplit(url)
	asked = {name: values[0] for name, values in parse_qs(parts.query).items()}
	address = f'https://{parts.netloc}{parts.path}'
	if asked.get('gyogwamokCd') == PLAN_CODE:
		if address == f'{SUGANG}.aspx':
			return _plan_page().encode()
		if address == f'{SUGANG}_XML.aspx':
			return _plan().encode()
	held = _documents().get(asked.get('content_id', ''))
	if held and address == COMMONS + DOCUMENT_INFO:
		return _document_info(asked['content_id']).encode()
	if held and address == f'{COMMONS}/index.php':
		return held
	# The demonstration reaches no network.
	from app.tools.public_sites.sources import SourceError

	raise SourceError('http', 'not part of the demonstration')
