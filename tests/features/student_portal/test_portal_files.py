"""Files that a public portal page links to: only those are read, without the student's sign-in, and like any page."""

import asyncio
import io
import re
import socket
from unicodedata import normalize
from urllib.parse import quote

import httpx
import openpyxl
import pytest
from PIL import Image, ImageDraw

from app.features.student_portal import research
from app.features.student_portal.container.boundary import checked_reply
from app.features.student_portal.container.catalog import HOME, REPORTS, Access
from app.features.student_portal.container.view import (
	BACK,
	FIND,
	GOTO,
	MORE,
	NEAREST_PAGE,
	NO_SUCH_PAGE,
	NOT_FOUND,
	PORTAL,
	UNREAD_FILE,
	WHOLE,
	checked_view,
	compose,
	file_at,
)
from app.features.student_portal.files import OpenFile, Shelf
from app.features.student_portal.reasoning import Reading
from app.features.student_portal.research import Investigation
from app.features.student_portal.workflow import Records
from app.tools.document_lines import Text, heading_rows, read_lines
from app.tools.public_sites.sources import Library, SourceError
from document_reader import Document, Loc, Table
from document_reader._model import Block, Extract
from tests.support.documents import box, deck, slide_xml
from tests.support.portal import Planner, ScriptedBrowser, control, link, notes, page, press
from tests.support.portal_pages import ROOT, campus, connected, pick

GUIDE = 'curriculum_guide'
PRIVATE_PAGE = next(k for k, r in REPORTS.items() if r.access is Access.OPEN and not r.public and not r.tabs)
ADDRESS = '/DownloadFile/2022학년도교육과정.pdf'
HERE = PORTAL + REPORTS[GUIDE].address
LINK = {'kind': 'link', 'label': '교육과정 다운로드', 'href': PORTAL + ADDRESS, 'at': 0, 'locked': False}


@pytest.mark.parametrize(
	'href,address',
	[
		(PORTAL + '/DownloadFile/%EA%B5%90%EC%9C%A1%EA%B3%BC%EC%A0%95.pdf', '/DownloadFile/교육과정.pdf'),
		(PORTAL + '/DownloadFile/2017~2020.PDF', '/DownloadFile/2017~2020.PDF'),
		(PORTAL + '/form/신청서.hwp', '/form/신청서.hwp'),
		(PORTAL + '/form/설명회.pptx', '/form/설명회.pptx'),
		(PORTAL + '/Common/Down.ashx?file=a.pdf', None),
		(PORTAL + '/a.pdf?student=1', None),
		(PORTAL + '/x/../GRAD/a.pdf', None),
		(PORTAL + '/x/%2e%2e/a.pdf', None),
		(PORTAL + '/x%5Ca.pdf', None),
		(PORTAL + '/GRAD/GRAD9999.ASPX', None),
		('https://m.bufs.ac.kr@other.test/a.pdf', None),
		('https://other.test/a.pdf', None),
		('http://m.bufs.ac.kr/a.pdf', None),
		('javascript:open("/a.pdf")', None),
		('https://[', None),
	],
)
def test_only_plain_file_addresses_on_the_portal_count(href, address):
	assert file_at(href) == address


@pytest.mark.parametrize('key,inner,allowed', [(GUIDE, False, True), (GUIDE, True, False), (PRIVATE_PAGE, False, False)])
def test_a_file_can_be_opened_from_a_public_page_only(key, inner, allowed):
	view, items = compose({'lines': ['안내'], 'controls': [LINK], 'identity': []}, key, HERE, inner=inner)
	name = '' if key == PRIVATE_PAGE or inner else ' (2022학년도교육과정.pdf)'
	assert view['controls'] == [{'kind': 'file', 'label': f'교육과정 다운로드{name}', 'usable': allowed}]
	assert items[0]['href'] == LINK['href'] and checked_view(view, key) == view
	forged = {**view, 'controls': [{**view['controls'][0], 'usable': True}]}
	assert (checked_view(forged, key) is not None) == allowed


@pytest.mark.parametrize(
	'op,address,passes',
	[
		('use', ADDRESS, True),
		('look', ADDRESS, False),
		('use', '/DownloadFile/a.pdf?student=1', False),
		('use', '//other.test/a.pdf', False),
		('use', '/x/../a.pdf', False),
		('use', '/a%2Fb.pdf', False),
		('use', '/GRAD/GRAD9999.ASPX', False),
		('use', '/\ud800.pdf', False),
		('use', ['/a.pdf'], False),
	],
)
def test_the_browser_tells_no_more_than_where_a_file_lies(op, address, passes):
	reply = {'state': 'file', 'address': address}
	assert checked_reply(op, reply, GUIDE) == (reply if passes else {'state': 'expired'})
	assert checked_reply(op, {**reply, 'name': 'student'}, GUIDE) == {'state': 'expired'}


def document(pages, tables=(), form='pdf', count=None):
	"""A document whose pages hold paragraphs, or a table by its number."""
	blocks = tuple(
		Block('table', '', Loc(page=n), table=item) if isinstance(item, int) else Block('text', item, Loc(page=n))
		for n, items in pages.items()
		for item in items
	)
	extract = Extract(form, blocks, tuple(tables), page_count=count or max(pages))
	return Document.build(extract, '교육과정.pdf', PORTAL + '/교육과정.pdf', '0' * 64)


CREDITS = Table(
	0,
	(
		('출석점수',) * 5,
		('결석', '1시간', '1시간', '2시간', '2시간'),
		('6', 'F', 'F', '4', '6'),
		('12', '', '', '', '3'),
		('13', '', '', '', ''),
		('', '', '', '', ''),
	),
	((0, 0, 1, 5), (1, 1, 1, 2), (1, 3, 1, 2)),
	Loc(page=2),
)


def test_blank_cells_keep_their_place_and_every_page_is_named():
	text = read_lines(document({1: ['# 목차\n\n가. 학점'], 2: [0], 4: ['[visual 0]', '끝']}, [CREDITS], count=5))
	assert [line.text for line in text.lines] == [
		'# 교육과정.pdf · 1쪽',
		'목차',
		'가. 학점',
		'# 교육과정.pdf · 2쪽부터',
		'출석점수',
		'결석 | 1시간 | 1시간 | 2시간 | 2시간',
		'6 | F | F | 4 | 6',
		'12 | (빈칸) | (빈칸) | (빈칸) | 3',
		'13',
		'# 교육과정.pdf · 4쪽',
		'[그림이라 글자를 읽을 수 없어요]',
		'끝',
	]
	assert (text.pages, text.total) == (5, 5)


def test_a_caption_beside_many_rows_is_not_taken_for_column_names():
	rows = (('구분', '이수구분'), *(('교양', f'영역 {n}') for n in range(9)))
	assert heading_rows(Table(0, rows, ((1, 0, 9, 1),), Loc())) == range(1)
	assert heading_rows(
		Table(0, (('교양', '채플'), *(('교양', f'영역 {n}') for n in range(8))), ((0, 0, 9, 1),), Loc())
	) == range(1)
	assert heading_rows(Table(0, (('과목', '학부'), ('과목', '학과'), ('영어', '영문')), ((0, 0, 2, 1),), Loc())) == range(2)


def long_file():
	rows = (('과목번호', '교과목명', '학점'), *((f'ENG{n:03}', f'영어 회화 {n}', str(n % 3 + 1)) for n in range(400)))
	return read_lines(document({1: ['차례'], 3: [0], 7: ['졸업학점은 130학점입니다.']}, [Table(0, rows, (), Loc(page=3))]))


def opened(text=None):
	return OpenFile(text or long_file(), GUIDE, 2, 4)


def shown(file):
	"""The part on view, after the same checks as any page of the portal."""
	view = file.view()
	assert checked_reply('look', view, GUIDE) == view
	return view


def kinds(view):
	return [item['kind'] for item in view['controls']]


def test_every_line_of_a_long_file_is_shown_once_and_a_later_part_names_page_and_columns_again():
	file = opened()
	seen, view = [], shown(file)
	assert kinds(view) == [MORE, FIND, GOTO, BACK] and (view['entry'], view['turn']) == (2, 4)
	while True:
		seen += [line for line in view['lines'] if line.startswith('ENG')]
		if view['part'][0] > 1 and any(line.startswith('ENG') for line in view['lines']):
			assert view['lines'][:2] == ['# 교육과정.pdf · 3쪽부터', '과목번호 | 교과목명 | 학점']
		if MORE not in kinds(view):
			break
		file.use(MORE, None)
		view = shown(file)
	assert seen == [f'ENG{n:03} | 영어 회화 {n} | {n % 3 + 1}' for n in range(400)]


def test_find_brings_the_page_and_the_column_names_and_goto_lands_on_the_text():
	file = opened()
	file.use(FIND, '영어회화 399')
	view = shown(file)
	assert view['lines'] == ['# 교육과정.pdf · 3쪽부터', '과목번호 | 교과목명 | 학점', 'ENG399 | 영어 회화 399 | 1']
	assert view['sought'] == '영어회화 399' and kinds(view) == [FIND, WHOLE, GOTO, BACK]
	file.use(FIND, '없는 말')
	view = shown(file)
	assert view['notices'] == [NOT_FOUND] and view['sought'] == '영어회화 399'
	file.use(GOTO, '7')
	view = shown(file)
	assert '졸업학점은 130학점입니다.' in view['lines'] and not view['sought'] and not view['notices']
	file.use(GOTO, '5')
	view = shown(file)
	assert view['lines'][0] == '# 교육과정.pdf · 3쪽부터' and view['notices'] == [NEAREST_PAGE]
	for wrong in ('8', '0', '일곱'):
		file.use(GOTO, wrong)
		again = shown(file)
		assert again['notices'] == [NO_SUCH_PAGE] and again['lines'] == view['lines']
	file.use(WHOLE, None)
	assert shown(file)['part'][0] == 1


def test_a_file_that_was_not_read_to_its_end_says_so():
	view = shown(opened(read_lines(document({1: ['차례'], 2: ['끝']}, count=400))))
	assert view['notices'] == ['이 파일은 400쪽 중 300쪽까지만 읽었어요.']


def sheet():
	book = openpyxl.Workbook()
	book.active.title = '전공'
	for cells in (['과목', '학점'], ['영어회화', 3]):
		book.active.append(cells)
	out = io.BytesIO()
	book.save(out)
	return out.getvalue()


def scan(pages=1):
	"""A PDF of pictures only, as a scanner makes it."""
	picture = Image.new('RGB', (800, 1100), 'white')
	ImageDraw.Draw(picture).rectangle((50, 50, 700, 900), fill='black')
	picture.save(data := io.BytesIO(), 'PDF', save_all=True, append_images=[picture] * (pages - 1))
	return data.getvalue()


def torn():
	"""A PDF that names a page it does not hold."""
	data = scan(2)
	kids = re.search(rb'/Kids \[ (\d+ 0 R) (\d+) 0 R \]', data)
	return data[: kids.start(2)] + b'9' * len(kids[2]) + data[kids.end(2) :]


@pytest.fixture
def portal_site(monkeypatch):
	"""The public side of the portal, without the internet. It answers as it would to a visitor who is not signed in."""
	monkeypatch.setattr(
		socket, 'getaddrinfo', lambda host, port, *_, **__: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))]
	)
	asked = []
	body = {
		'/f/표.xlsx': sheet(),
		'/f/안내.pptx': deck(
			(slide_xml(box('수강신청 안내', ph='title'), box('기간 1.20 ~ 1.24')), []),
			(slide_xml(box('문의처', ph='title'), box('학사지원팀')), []),
		),
		'/f/login.pdf': '<html><body><p>로그인이 필요합니다</p></body></html>'.encode(),
		'/f/bad.pdf': b'%PDF-1.4 x',
		'/f/scan.pdf': scan(),
		'/f/torn.pdf': torn(),
	}

	def answer(request):
		asked.append(request)
		return httpx.Response(200, content=body[request.url.path]) if request.url.path in body else httpx.Response(404)

	return Shelf(lambda: Library(transport=httpx.MockTransport(answer))), asked


@pytest.mark.asyncio
async def test_a_file_is_downloaded_once_without_any_sign_in(portal_site):
	shelf, asked = portal_site
	text = await shelf.read('/f/표.xlsx')
	assert [line.text for line in text.lines] == ['# 표.xlsx · 시트 전공', '전공', '과목 | 학점', '영어회화 | 3']
	assert await shelf.read('/f/표.xlsx') is text and len(asked) == 1
	assert asked[0].headers['host'] == 'm.bufs.ac.kr' and not {'cookie', 'authorization', 'referer'} & set(asked[0].headers)
	view = shown(opened(text))
	assert kinds(view) == [BACK]


@pytest.mark.asyncio
async def test_the_slides_of_a_presentation_are_read_as_its_pages(portal_site):
	text = await portal_site[0].read('/f/안내.pptx')
	assert [(line.page, line.text) for line in text.lines] == [
		(1, '# 안내.pptx · 1쪽'),
		(1, '수강신청 안내'),
		(1, '기간 1.20 ~ 1.24'),
		(2, '# 안내.pptx · 2쪽'),
		(2, '문의처'),
		(2, '학사지원팀'),
	]


@pytest.mark.asyncio
@pytest.mark.parametrize('address', ['/f/login.pdf', '/f/bad.pdf', '/f/gone.pdf'])
async def test_a_file_that_needs_a_sign_in_or_is_broken_is_tried_again_later(portal_site, address):
	shelf, asked = portal_site
	for _ in range(2):
		with pytest.raises(SourceError):
			await shelf.read(address)
	assert len(asked) == 2


@pytest.mark.asyncio
async def test_a_reading_goes_on_for_the_next_question_when_someone_stops_waiting():
	go, times = asyncio.Event(), []

	class Slow:
		async def read_file(self, url, label):
			times.append(url)
			await go.wait()
			return [document({1: ['졸업학점은 130학점입니다.']})]

	shelf = Shelf(Slow)
	with pytest.raises(TimeoutError):
		async with asyncio.timeout(0.05):
			await shelf.read('/f/long.pdf')
	both = [asyncio.create_task(shelf.read('/f/long.pdf')) for _ in range(2)]
	await asyncio.sleep(0)
	go.set()
	first, second = await asyncio.gather(*both)
	assert first is second and first.lines[1].text == '졸업학점은 130학점입니다.' and len(times) == 1


@pytest.mark.parametrize('name', ['홍길동.pdf', normalize('NFD', '홍길동') + '.pdf', '20231234.pdf'])
def test_the_name_of_a_file_on_a_personal_page_is_never_told(name):
	item = {**LINK, 'label': '다운로드', 'href': f'{PORTAL}/u/{quote(name)}'}
	view, _ = compose({'lines': ['안내'], 'controls': [item], 'identity': ['홍길동', '20231234']}, PRIVATE_PAGE, HERE)
	assert view['controls'] == [{'kind': 'file', 'label': '다운로드', 'usable': False}]


@pytest.mark.parametrize('label', ['가' * 38 + '홍길동', '가' * 35 + '20231234'])
def test_a_long_label_on_a_personal_page_is_hidden_before_it_is_cut(label):
	raw = {'lines': ['안내'], 'controls': [{**LINK, 'label': label}], 'identity': ['홍길동', '20231234']}
	told = compose(raw, PRIVATE_PAGE, HERE)[0]['controls'][0]['label']
	assert '홍길' not in told and '2023' not in told


def table_lines(cells, merges=(), **extra):
	table = Table(0, tuple(map(tuple, cells)), tuple(merges), Loc(page=1), **extra)
	return [line.text for line in read_lines(document({1: [0]}, [table])).lines[1:]]


def test_equal_figures_in_a_row_keep_their_columns():
	cells = [['학년', '1학기', '2학기'], ['3', '3', '3'], ['', '2', '2'], ['0', '0', ''], ['합계', '합계', '합계']]
	expected = ['학년 | 1학기 | 2학기', '3 | 3 | 3', '(빈칸) | 2 | 2', '0 | 0', '합계']
	assert table_lines(cells, [(4, 0, 1, 3)]) == expected


def test_a_text_across_a_table_is_read_line_by_line_even_beside_a_blank_column():
	contents = 'Ⅰ. 교육과정 구성 1\nⅡ. 주요 변경 사항 20'
	cells = [['', contents, contents], ['', '2', '2'], ['출석', '출석', '출석']]
	expected = ['Ⅰ. 교육과정 구성 1', 'Ⅱ. 주요 변경 사항 20', '(빈칸) | 2 | 2', '출석']
	assert table_lines(cells, [(0, 1, 1, 2), (1, 1, 1, 2), (2, 0, 1, 3)]) == expected
	assert table_lines([[contents]]) == expected[:2]


@pytest.mark.parametrize('mark', ['\x0b', '\x0c', '\x85', '\u2028', '\u2029'])
def test_an_odd_line_break_in_a_cell_does_not_repeat_the_table(mark):
	cells = [['항목', '금액', '비고'], ['가', f'1{mark}2', 'x'], ['다', '', 'z']]
	assert table_lines(cells) == ['항목 | 금액 | 비고', '가 | 1 2 | x', '다 | (빈칸) | z']


def test_hidden_rows_and_columns_are_marked():
	cells = [['과목', '학점', '메모'], ['영어', '3', '옛 자료'], ['독어', '2', '']]
	place = {'first_row': 1, 'first_col': 1, 'hidden_rows': frozenset({3}), 'hidden_cols': frozenset({3})}
	expected = ['과목 | 학점 | 메모 (숨겨진 열)', '영어 | 3 | 옛 자료 (숨겨진 열)', '(숨겨진 행) 독어 | 2']
	assert table_lines(cells, **place) == expected


@pytest.mark.parametrize('text', ['[table 9]', '[table 0]', '[table 0, rows 1-2]'])
def test_words_that_look_like_a_table_mark_are_a_text(text):
	table = Table(0, (('가', '나'), ('1', '2')), (), Loc(page=1))
	lines = [line.text for line in read_lines(document({1: [text, 0]}, [table])).lines]
	assert lines[1:] == [text, '가 | 나', '1 | 2']


def test_all_rows_of_a_tall_heading_are_named_again():
	cells = [['구분', *'abcd'], ['', *'efgh'], ['', *'ijkl'], *([f'r{i}', *['가' * 60] * 4] for i in range(60))]
	table = Table(0, tuple(map(tuple, cells)), ((0, 0, 3, 1),), Loc(page=1))
	file = OpenFile(read_lines(document({1: [0]}, [table])), GUIDE, 1, 1, part=1)
	lines = file.view()['lines']
	assert lines[0].startswith('# ') and lines[1].endswith('d') and lines[2].endswith('h') and lines[3].endswith('l')


def test_a_table_that_certainly_runs_on_says_where_it_begins():
	table = Table(0, tuple((f'과목{i}', '3') for i in range(400)), (), Loc(page=2))

	def headings(pages, count):
		return [line.text for line in read_lines(document(pages, [table], count=count)).lines if line.text.startswith('# ')]

	assert headings({1: ['표지'], 2: [0], 5: ['끝']}, 5) == [
		'# 교육과정.pdf · 1쪽',
		'# 교육과정.pdf · 2쪽부터',
		'# 교육과정.pdf · 5쪽',
	]
	assert headings({1: ['표지'], 2: ['안내', 0]}, 3) == [
		'# 교육과정.pdf · 1쪽',
		'# 교육과정.pdf · 2쪽',
		'# 교육과정.pdf · 2쪽부터',
	]
	assert headings({1: ['표지'], 2: [0], 3: ['끝']}, 3) == [
		'# 교육과정.pdf · 1쪽',
		'# 교육과정.pdf · 2쪽',
		'# 교육과정.pdf · 3쪽',
	]


def test_what_the_reader_left_out_is_told_first():
	file = OpenFile(Text(long_file().lines, 3, 3, ('A table was cut short.',)), GUIDE, 1, 1)
	assert any('A table was cut short.' in notice for notice in file.view()['notices'])
	file.use(MORE, None)
	assert not file.view()['notices']


@pytest.mark.asyncio
@pytest.mark.parametrize('address', ['/f/scan.pdf', '/f/torn.pdf'])
async def test_a_scan_or_a_torn_file_is_said_to_be_unreadable(portal_site, address):
	with pytest.raises(SourceError):
		await portal_site[0].read(address)


@pytest.mark.asyncio
async def test_a_scan_without_text_is_not_presented_as_an_empty_answer():
	class Scans:
		async def read_file(self, url, label):
			return [document({1: ['[visual 0]'], 2: ['[visual 1]']})]

	with pytest.raises(SourceError):
		await Shelf(Scans).read('/f/scan.pdf')


FILE = control('file', '교육과정 다운로드 (2022학년도교육과정.pdf)')


def guide(*notices, **extra):
	return page('2022학번 적용', key=GUIDE, controls=[FILE], notices=notices, entry=3, turn=3, **extra)


def told(address=ADDRESS):
	return {'state': 'file', 'address': address, 'cursor': None}


class Reporting(ScriptedBrowser):
	"""Only the reply about a file has no cursor."""

	async def navigate(self, *args, **params):
		view = await super().navigate(*args, **params)
		if view['state'] == 'file':
			view = {name: value for name, value in view.items() if name != 'cursor'}
		return view


def investigation(monkeypatch, browser, model, text, key=GUIDE):
	asked = []

	class Fake:
		async def read(self, address):
			asked.append(address)
			if text is None:
				raise SourceError('http', 'HTTP 404')
			return text

	monkeypatch.setattr(research, 'SHELF', Fake())
	browser.signed_in = True
	flow = Records('en', verified=True, bridge=browser)
	return Investigation(browser, model, flow.check, flow.phase, (key,), 'How many credits do I need?', 'en'), asked


@pytest.mark.asyncio
async def test_an_answer_can_come_from_inside_a_file_and_names_its_page(monkeypatch):
	browser = Reporting(link(GUIDE), guide(), told())
	model = Planner(
		press('file 교육과정'),
		{**press('find'), 'text': '졸업학점'},
		{'move': 'answer', 'keep': [2]},
		readings=[Reading(result='Direct', evidence=[1], reply='You need 130 credits.')],
		checks=['Supported'],
	)
	agent, asked = investigation(monkeypatch, browser, model, long_file())
	result = await agent.run()
	assert asked == [ADDRESS] and [row.text for row in result.rows] == ['교육과정.pdf · 7쪽 · 졸업학점은 130학점입니다.']
	# Moving inside the file asks the portal for nothing.
	assert [visit[1] for visit in browser.visits] == ['survey', 'follow', 'use']
	assert result.answer


@pytest.mark.asyncio
async def test_leaving_a_file_shows_the_page_below_as_it_was(monkeypatch):
	browser = Reporting(link(GUIDE), guide(), told(), guide())
	model = Planner(press('file 교육과정'), {**press('goto'), 'text': '7'}, press('back'), {'move': 'answer', 'keep': [1]})
	agent, _ = investigation(monkeypatch, browser, model, long_file())
	result = await agent.run()
	assert [visit[1] for visit in browser.visits] == ['survey', 'follow', 'use', 'look']
	assert agent.file is None and [row.text for row in result.rows] == ['2022학번 적용']


@pytest.mark.asyncio
async def test_a_file_that_cannot_be_read_is_said_and_never_taken_for_an_absent_answer(monkeypatch):
	browser = Reporting(link(GUIDE), guide(), told(), guide())
	model = Planner(press('file 교육과정'), {'move': 'stop'}, {'move': 'stop'})
	agent, asked = investigation(monkeypatch, browser, model, None)
	result = await agent.run()
	assert asked == [ADDRESS] and result.issue == 'navigation' and agent.missed
	assert UNREAD_FILE in model.given('Offered')[1]['messages']


@pytest.mark.asyncio
async def test_a_file_named_by_a_personal_page_is_not_even_asked_for(monkeypatch):
	button = [control('button', '안내문')]
	below = page('안내', key=PRIVATE_PAGE, controls=button)
	browser = Reporting(link(PRIVATE_PAGE), below, told(), {**below, 'cursor': '0' * 32})
	model = Planner(press('button 안내문'), {'move': 'stop'}, {'move': 'stop'}, effects=['Shows'])
	agent, asked = investigation(monkeypatch, browser, model, long_file(), PRIVATE_PAGE)
	await agent.run()
	assert not asked and agent.file is None and not notes(model.given('Offered')[0])


BODY = f"""<div id="content"><h3>2022교육과정<a href="{ADDRESS}">다운로드</a></h3>
<button type="button" onclick="window.open('{ADDRESS}')">새 창으로 보기</button>
<button type="button" onclick="location.href='{ADDRESS}'">바로 보기</button>
<iframe srcdoc="<p>1쪽 미리보기</p><button title='다음 페이지'>다음</button><b></b>
<script>setInterval(() => document.querySelector('b').textContent = Date.now(), 20)</script>" style="width:600px;height:400px"></iframe></div>"""


@pytest.mark.browser
@pytest.mark.asyncio
@pytest.mark.parametrize('label', ['다운로드 (2022학년도교육과정.pdf)', '새 창으로 보기', '바로 보기'])
async def test_the_browser_names_the_file_and_neither_loads_it_nor_leaves_the_page(label):
	api = pytest.importorskip('playwright.async_api')
	asked = []

	async def serve(route):
		asked.append(route.request.url)
		body = campus((REPORTS[GUIDE].address, REPORTS[GUIDE].title)) if route.request.url == HOME else BODY
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=body)

	portal = await connected(api, serve)
	try:
		await portal.page.goto(HOME)
		assert await portal.verify()
		found = await portal.navigate('survey', GUIDE)
		started = asyncio.get_running_loop().time()
		view = await portal.navigate('follow', GUIDE, found['cursor'], 1)
		# The preview inside a public page is not read sheet by sheet, and the page counts as unchanged while it loads.
		assert asyncio.get_running_loop().time() - started < 8 and '1쪽 미리보기' not in ' '.join(view['lines'])
		assert not view['notices']
		reply = await portal.navigate('use', GUIDE, view['cursor'], pick(view, label))
		assert reply == {'state': 'file', 'address': ADDRESS} and checked_reply('use', reply, GUIDE) == reply
		again = await portal.navigate('look', GUIDE)
		assert again['lines'] == view['lines'] and not any('.pdf' in url for url in asked)
		assert again['entry'] == view['entry'] and asked.count(ROOT + REPORTS[GUIDE].address) == 1
	finally:
		await portal.close()
