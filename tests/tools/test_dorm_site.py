"""app/tools/public_sites/dorm.py through Library.open, against made-up answers in the form of the dormitory site's data.

Every notice, name and dish is invented.
"""

import asyncio
import functools
import io
import json
import socket
from urllib.parse import parse_qs

import httpx
import openpyxl
import pytest
from PIL import Image, ImageDraw

from app.tools.public_sites import dorm
from app.tools.public_sites.sources import Library, SourceError

SITE = 'https://dorm.bufs.ac.kr'
NOTICES = f'{SITE}/60/6010.do'
LIST = '/bbs/getBbsList.do'
VIEW = '/bbs/getBbsView.do'
MENU = '/food/getWeeklyMenu.do'
WRITER = '지어낸작성자'


@pytest.fixture(autouse=True)
def dns(monkeypatch):
	def resolve(host, port, *args, **kwargs):
		address = '93.184.216.40' if host == 'dorm.bufs.ac.kr' else '10.0.0.7'
		return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (address, port or 443))]

	monkeypatch.setattr(socket, 'getaddrinfo', resolve)


def run(test):
	@functools.wraps(test)
	def wrapper(*args, **kwargs):
		asyncio.run(test(*args, **kwargs))

	return wrapper


def row(seq: int, subject: str, day: str, pinned: bool = False) -> dict:
	return {'seq': seq, 'subject': subject, 'regdate': day, 'topflag': 'Y' if pinned else 'N', 'regname': WRITER}


def board(pinned: list[dict], newest: list[dict], total: int = 40) -> dict:
	return {'root': [{'topList': pinned, 'list': newest, 'totalCount': [{'cnt': total}]}]}


PINNED = row(11, '&lt;2031-1 사생 모집 안내&gt;', '2031-01-05', pinned=True)
HAPPY = board([PINNED], [PINNED, row(13, '세탁실 점검 안내', '2031-02-10'), row(14, '함께 올린 안내', '2031-01-20')])
WHESUNG = board([], [row(12, '냉장고 청소 안내', '2031-02-01'), row(14, '함께 올린 안내', '2031-01-20')])

NOTICE = {
	'seq': 13,
	'BBS_ID': 'notice',
	'subject': '세탁실 \\"점검\\" 안내',
	'regdate': '2031-02-10',
	'sebu_gubun': 'happy',
	'contents': '<p>세탁실 선반의 물건은 \\"2월 20일\\"까지 가져가세요.</p>\\n<p>남은 물건은 버립니다.</p>',
	'file_name1': '안내문.png',
	'file_name2': '물품 목록.xlsx',
	'file_view_flag1': 'Y',
	'regname': WRITER,
	'regid': 'writer-id',
}


def monday(first: int, month: str = '2031-03') -> dict:
	fields: dict = {'today': f'{month}-{first:02}', 'seq': 1}
	for n in range(1, 8):
		fields[f'fo_date{n}'] = f'{month}-{first + n - 1:02}'
		fields[f'fo_menu_mor{n}'] = '' if n > 5 else f'아침죽{first + n}'
		fields[f'fo_menu_lun{n}'] = '' if n == 7 else f'점심국수{first + n}'
		fields[f'fo_menu_eve{n}'] = '' if n == 7 else f'저녁덮밥{first + n}'
	return fields


def week(first: int, following: str = '') -> dict:
	step = {'go': 'next_mon'} | ({'mon_date': following} if following else {})
	return {'root': [{'WEEKLYMENU': [monday(first)], 'LASTNEXT': [step]}]}


def picture() -> bytes:
	image = Image.new('RGB', (400, 300), 'white')
	ImageDraw.Draw(image).text((10, 10), 'notice', fill='black')
	out = io.BytesIO()
	image.save(out, 'PNG')
	return out.getvalue()


def sheet() -> bytes:
	book = openpyxl.Workbook()
	book.active.append(['빨래 바구니', '2월 20일'])
	out = io.BytesIO()
	book.save(out)
	return out.getvalue()


class Dorm:
	"""The made-up site. Records every request and its form."""

	def __init__(self, **changed) -> None:
		self.lists = {'happy': HAPPY, 'whesung': WHESUNG}
		self.notice: object = {'root': [NOTICE]}
		self.weeks = {'': week(3, '2031-03-10'), '2031-03-10': week(10)}
		self.__dict__.update(changed)
		self.requests: list[httpx.Request] = []
		self.library = Library(transport=httpx.MockTransport(self.answer))

	def answer(self, request: httpx.Request) -> httpx.Response:
		self.requests.append(request)
		path = request.url.path
		form = {key: values[0] for key, values in parse_qs(request.content.decode(), keep_blank_values=True).items()}
		if request.method == 'POST':
			assert form.get('bbs_id', 'notice') == 'notice'
			data = {
				LIST: lambda: self.lists[form['sebu_gubun']],
				VIEW: lambda: self.notice,
				MENU: lambda: self.weeks[form['sch_date']],
			}
			body = data[path]()
			if isinstance(body, httpx.Response):
				return body
			return httpx.Response(200, content=body if isinstance(body, bytes) else json.dumps(body).encode())
		if path == '/bbs/file_Download.do':
			files = {'1': picture(), '2': sheet()}
			return httpx.Response(200, content=files[request.url.params['fileseq']])
		if path == '/60/6050.do':
			page = '<html><body><article><h1>식당</h1><p>평일 조식은 07:30에 시작합니다. 시간을 꼭 확인하세요.</p></article></body></html>'
			return httpx.Response(200, content=page.encode())
		return httpx.Response(404)

	def posted(self) -> list[str]:
		return [request.url.path for request in self.requests if request.method == 'POST']

	async def open(self, url: str):
		return await self.library.open(url)


def texts(shares) -> str:
	return '\n'.join(part.text for share in shares for part in share.parts)


def gaps(shares) -> str:
	return '\n'.join(shares[0].unseen)


@run
async def test_the_notice_page_lists_both_dormitories_newest_first_each_with_its_own_address():
	site = Dorm()
	(source,) = await site.open(NOTICES)
	assert [part.label for part in source.parts] == [
		'2031-02-10 · 제1외성생활관 · 세탁실 점검 안내',
		'2031-02-01 · 제2외성생활관 · 냉장고 청소 안내',
		'2031-01-20 · 제1외성생활관, 제2외성생활관 · 함께 올린 안내',
		'2031-01-05 · 제1외성생활관 · <2031-1 사생 모집 안내>',
	]
	assert source.parts[-1].text == '<2031-1 사생 모집 안내>\n게시일: 2031-01-05 · 대상: 제1외성생활관 · 상단 고정'
	assert [part.url for part in source.parts] == [dorm.notice_url(seq) for seq in (13, 12, 14, 11)]
	assert [link.url for link in source.links] == [part.url for part in source.parts]
	assert '제1외성생활관: 3 of 40 notices are listed' in gaps((source,)) and WRITER not in repr(source)
	assert site.posted() == [LIST, LIST]


@run
async def test_a_listed_notice_is_followed_to_its_words_picture_and_attachment():
	site = Dorm()
	(listed,) = await site.open(NOTICES)
	shares = await site.open(listed.links[0].url)
	source = shares[0]
	assert source.url == dorm.notice_url(13) and source.title == '세탁실 "점검" 안내'
	said = texts(shares)
	assert '"2월 20일"까지 가져가세요' in said and '게시일: 2031-02-10 · 대상: 제1외성생활관' in said
	assert '빨래 바구니' in said and WRITER not in repr(shares)
	(image,) = [part for part in source.parts if part.kind == 'image']
	assert image.tiles and 'fileseq=1' in image.url and not source.unseen
	assert site.posted()[-1] == VIEW


@run
async def test_the_menu_gives_the_meal_times_of_the_page_and_the_dishes_of_this_week_and_the_next():
	site = Dorm()
	shares = await site.open(f'{SITE}/60/6050.do')
	said = texts(shares)
	assert '07:30' in said
	assert '2031-03-03 (월) 기숙사 식단\n조식: 아침죽4\n중식: 점심국수4\n석식: 저녁덮밥4' in said
	assert '점심국수11' in said and '2031-03-09: no menu is entered on the site' in gaps(shares)
	urls = {part.url for share in shares for part in share.parts if part.detail == 'dormitory entry'}
	assert urls == {f'{SITE}/60/6050.do', f'{SITE}/food/getWMLastNext.do?sch_date=2031-03-10&locgbn=BU'}
	assert site.posted() == [MENU, MENU]
	assert not any(link.url in urls for share in shares for link in share.links), 'a day has nothing behind it to follow'


@pytest.mark.parametrize('answer', [b'<html>error</html>', httpx.Response(500), {'root': [{}]}])
@run
async def test_this_weeks_menu_stays_when_the_next_one_cannot_be_read(answer):
	shares = await Dorm(weeks={'': week(3, '2031-03-10'), '2031-03-10': answer}).open(f'{SITE}/60/6050.do')
	assert '점심국수4' in texts(shares) and 'the menu of the week from 2031-03-10 could not be read' in gaps(shares)


@run
async def test_a_field_that_the_site_left_empty_is_no_text_and_a_missing_one_is_a_changed_site():
	days = monday(3) | {'fo_menu_mor1': None, 'fo_menu_mor2': None, 'fo_menu_lun2': None, 'fo_menu_eve2': None}
	said = {'root': [{'WEEKLYMENU': [days], 'LASTNEXT': []}]}
	shares = await Dorm(weeks={'': said}).open(f'{SITE}/60/6050.do')
	assert '2031-03-03 (월) 기숙사 식단\n중식: 점심국수4' in texts(shares) and '2031-03-04: no menu is entered' in gaps(shares)
	notice = NOTICE | {'contents': None, 'file_name1': None, 'file_name3': None, 'sebu_gubun': None}
	assert '빨래 바구니' in texts(await Dorm(notice={'root': [notice]}).open(dorm.notice_url(13)))
	del days['fo_menu_eve7']
	with pytest.raises(SourceError) as failed:
		await Dorm(weeks={'': said}).open(f'{SITE}/60/6050.do')
	assert failed.value.kind == 'unreadable'


@pytest.mark.parametrize(
	'url',
	[
		f'{SITE}/60/6030.do',
		f'{SITE}/60/6030.do;jsessionid=1',
		f'{SITE}//60/6030.do',
		f'{SITE}/60/x/../6030.do?cPage=2',
		dorm.notice_url(13).replace('bbs_id=notice', 'bbs_id=qna'),
		f'{SITE}{LIST}?bbs_id=notice&bbs_id=qna',
	],
)
@run
async def test_a_board_where_students_write_is_named_as_not_read_and_never_requested(url):
	site = Dorm()
	(source,) = await site.open(url)
	assert not source.parts and 'not read: students write there under their own names' in gaps((source,))
	assert not site.requests


@pytest.mark.parametrize(
	'changed, url',
	[
		({'lists': {'happy': b'<html>error</html>', 'whesung': WHESUNG}}, NOTICES),
		({'lists': {'happy': {'root': []}, 'whesung': WHESUNG}}, NOTICES),
		({'lists': {'happy': {'root': [{'items': []}]}, 'whesung': WHESUNG}}, NOTICES),
		({'lists': {'happy': board([], []), 'whesung': board([], [])}}, NOTICES),
		({'notice': {'root': []}}, dorm.notice_url(13)),
		({'notice': {'root': [NOTICE | {'BBS_ID': 'qna'}]}}, dorm.notice_url(13)),
		({'notice': {'root': [NOTICE]}}, dorm.notice_url(99)),
		({'weeks': {'': {'root': [{}]}}}, f'{SITE}/60/6050.do'),
	],
)
@run
async def test_a_broken_or_changed_answer_is_unreadable(changed, url):
	with pytest.raises(SourceError) as failed:
		await Dorm(**changed).open(url)
	assert failed.value.kind == 'unreadable'


@run
async def test_a_dormitory_without_any_listed_notice_is_named_as_unknown():
	shares = await Dorm(lists={'happy': HAPPY, 'whesung': board([], [], 0)}).open(NOTICES)
	assert '제2외성생활관: the site listed no notice, so its notices are unknown' in gaps(shares)


@run
async def test_a_notice_without_text_or_file_says_so():
	empty = {key: value for key, value in NOTICE.items() if not key.startswith('file_')} | {'contents': '<p><br></p>'}
	shares = await Dorm(notice={'root': [empty]}).open(dorm.notice_url(13))
	assert 'neither text nor a file' in gaps(shares)


@pytest.mark.parametrize('target', [f'{SITE}/bbs/elsewhere.do', 'https://inside.test/'])
@run
async def test_a_redirected_post_is_refused(target):
	site = Dorm(notice=httpx.Response(302, headers={'location': target}))
	with pytest.raises(SourceError) as failed:
		await site.open(dorm.notice_url(13))
	assert failed.value.kind == 'blocked' and len(site.requests) == 1


@run
async def test_the_dormitory_data_is_never_asked_at_a_private_address(monkeypatch):
	private = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('10.0.0.7', 443))]
	monkeypatch.setattr(socket, 'getaddrinfo', lambda *args, **kwargs: private)
	site = Dorm()
	with pytest.raises(SourceError) as failed:
		await site.open(NOTICES)
	assert failed.value.kind == 'blocked' and not site.requests


@pytest.mark.parametrize(
	'address', [f'{SITE}/bbs/deleteBbs.do', f'{SITE}/bbs/getBbsList.do?seq=1', 'https://school.test/bbs/getBbsList.do']
)
@run
async def test_a_post_goes_nowhere_but_to_the_read_addresses(monkeypatch, address):
	async def read(post, url):
		await post(address, {'seq': '1'})

	monkeypatch.setattr(dorm, 'read', read)
	site = Dorm()
	with pytest.raises(SourceError) as failed:
		await site.open(NOTICES)
	assert failed.value.kind == 'blocked' and not site.requests


@pytest.mark.parametrize(
	'url, accepted',
	[
		(NOTICES, True),
		(f'{NOTICES}?msebu=whesung', True),
		(NOTICES.replace('https:', 'http:'), True),
		(dorm.notice_url(13), True),
		(dorm.notice_url(13).replace('bbs_id=notice', 'bbs_id=qna'), True),
		(dorm.notice_url(13).replace('seq=13', 'seq=x'), False),
		(f'{SITE}/60/6020.do', False),
		(f'{SITE}/', False),
		(NOTICES.replace('bufs.ac.kr', 'bufs.ac.kr.example.com'), False),
		(NOTICES.replace('//', '//someone@'), False),
		('https://[', False),
	],
)
def test_which_addresses_are_answered_here_and_not_by_the_page_reader(url, accepted):
	assert dorm.reads(url) is accepted
