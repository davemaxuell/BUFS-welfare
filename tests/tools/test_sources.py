"""Offline tests for sources: a mocked transport and a fake DNS. No test reaches the internet or a paid API."""

import asyncio
import contextlib
import functools
import io
import socket
import time
import zipfile
from types import SimpleNamespace

import httpx
import openpyxl
import pytest
from PIL import Image, ImageDraw

from app.tools.public_sites import downloads as shared
from app.tools.public_sites import library as public_sites_library
from app.tools.public_sites import sources
from app.tools.public_sites.downloads import Downloads
from app.tools.public_sites.sources import Library, PublicTransport, SourceError
from app.tools.vision_reader.tiles import VisionError

SITE = 'https://school.test'
NOTICE = f'{SITE}/bbs/board.php?wr_id=1'
ADDRESSES = {
	'school.test': '93.184.216.34',
	'cdn.test': '93.184.216.35',
	'inside.test': '10.0.0.7',
	'nat64.test': '64:ff9b::7f00:1',
}


@pytest.fixture(autouse=True)
def dns(monkeypatch):
	def resolve(host, port, *args, **kwargs):
		if host not in ADDRESSES and not host.replace('.', '').isdigit():
			raise socket.gaierror('unknown')
		return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ADDRESSES.get(host, host), port or 443))]

	monkeypatch.setattr(socket, 'getaddrinfo', resolve)


def run(test):
	@functools.wraps(test)
	def wrapper(*args, **kwargs):
		asyncio.run(test(*args, **kwargs))

	return wrapper


def page(body: str, title: str = '공지') -> bytes:
	return f'<html><head><meta charset="utf-8"><title>{title}</title></head><body>{body}</body></html>'.encode()


def article(body: str) -> bytes:
	return page(f'<article><h1>계절학기 안내</h1><p>수강신청 일정을 안내합니다. 기간을 꼭 확인하세요.</p>{body}</article>')


def png(width: int = 400, height: int = 300) -> bytes:
	image = Image.new('RGB', (width, height), 'white')
	draw = ImageDraw.Draw(image)
	for y in range(10, height - 10, 40):
		draw.text((10, y), f'line {y}', fill='black')
	out = io.BytesIO()
	image.save(out, 'PNG')
	return out.getvalue()


def xlsx(*cells: str, hidden: bool = False) -> bytes:
	book = openpyxl.Workbook()
	for cell in cells:
		book.active.append([cell, '확인'])
	if hidden:
		book.active.sheet_state = 'hidden'
		book.create_sheet('보이는 시트')
	out = io.BytesIO()
	book.save(out)
	return out.getvalue()


def long_xlsx(sheets: int = 1, rows: int = 600) -> bytes:
	book = openpyxl.Workbook()
	book.remove(book.active)
	for s in range(sheets):
		sheet = book.create_sheet(f'sheet{s}')
		for r in range(rows):
			sheet.append([f'과목 {s}-{r}', '월요일 1교시부터 3교시까지 본관 강의실에서 진행합니다'])
	out = io.BytesIO()
	book.save(out)
	return out.getvalue()


class Site:
	"""Serves a dict of path to body, or to a function of the request. Records every request."""

	def __init__(self, routes: dict) -> None:
		self.routes = routes
		self.requests: list[httpx.Request] = []
		self.third_request = asyncio.Event()
		self.library = Library(transport=httpx.MockTransport(self.answer))

	async def answer(self, request: httpx.Request) -> httpx.Response:
		self.requests.append(request)
		if len(self.requests) == 3:
			self.third_request.set()
		key = request.url.raw_path.decode()
		body = self.routes.get(key, 404)
		if callable(body):
			body = body(request)
			if asyncio.iscoroutine(body):
				body = await body
		if isinstance(body, httpx.Response):
			return body
		return httpx.Response(body) if isinstance(body, int) else httpx.Response(200, content=body)


def texts(shares) -> str:
	return '\n'.join(part.text for share in shares for part in share.parts)


def parts(shares, kind: str):
	return [part for share in shares for part in share.parts if part.kind == kind]


@run
async def test_tabs_left_closed_are_read_and_menus_are_not():
	body = page("""
		<nav><button aria-expanded="false" aria-controls="menu">학과 메뉴</button>
		<div id="menu" hidden><p>드롭다운 속 학과 목록</p></div></nav>
		<main><div role="tablist">
		<button role="tab" aria-controls="a" aria-selected="true">식당</button>
		<button role="tab" aria-controls="b" aria-selected="false">택배</button>
		<button role="tab" aria-controls="c" aria-selected="false">통학</button></div>
		<section role="tabpanel" id="a"><p>식당은 아침 8시에 엽니다.</p></section>
		<section role="tabpanel" id="b" hidden><p>무인택배함은 1층에 있습니다.</p><p><img src="/locker.png"></p></section>
		<section role="tabpanel" id="c" hidden></section></main>""")
	site = Site({'/dorm': body, '/locker.png': png()})
	(source,) = await site.library.open(f'{SITE}/dorm')
	text = source.parts[0].text
	assert '아침 8시' in text and '## [tab] 택배' in text and '무인택배함' in text
	assert '드롭다운' not in text
	assert [part.label for part in parts((source,), 'image')] == ['image 0'] and '[image 0' in text
	assert any("'통학' loads only in a browser" in line for line in source.unseen)


@run
async def test_a_picture_comes_with_its_tiles_and_original_bytes():
	poster = png(1000, 3000)
	site = Site({'/n': article('<p><img src="/poster.png"></p>'), '/poster.png': poster})
	(source,) = await site.library.open(f'{SITE}/n')
	(image,) = parts((source,), 'image')
	assert image.url == f'{SITE}/poster.png' and image.image == poster and not image.partial
	assert len(image.tiles) >= 2 and all(media in ('image/png', 'image/jpeg') for _, media in image.tiles)


@run
async def test_attachments_are_read_as_a_visitor_of_the_notice_and_not_fetched_twice():
	def download(data):
		def serve(request):
			if 'visit=1' not in request.headers.get('cookie', '') or request.headers.get('referer') != NOTICE:
				return b'<html><script>alert("no")</script></html>'
			return data

		return serve

	notice = article('<p><a href="/bbs/download.php?no=0">일정.xlsx</a></p><p><a href="/bbs/download.php?no=1">전체.xlsx</a></p>')
	site = Site(
		{
			'/bbs/board.php?wr_id=1': httpx.Response(200, content=notice, headers={'set-cookie': 'visit=1; Path=/'}),
			'/bbs/download.php?no=0': download(xlsx('1월 5일 신청')),
			'/bbs/download.php?no=1': download(long_xlsx()),
		}
	)
	(source,) = await site.library.open(NOTICE)
	(document,) = parts((source,), 'document')
	assert '1월 5일 신청' in document.text and document.url == f'{SITE}/bbs/download.php?no=0'
	(unopened,) = [link for link in source.links if link.file]
	assert unopened.url.endswith('no=1') and 'not opened' in unopened.label
	assert any('전체.xlsx' in line and 'long' in line for line in source.unseen)

	before = len(site.requests)
	shares = await site.library.open(unopened.url)
	assert len(site.requests) == before
	assert '과목 0-0' in texts(shares) and '과목 0-599' in texts(shares)


@run
async def test_a_file_shown_in_a_viewer_is_read_with_its_page():
	viewer = """<article><p>Enter the password to open this file:</p><input type="password"><button>OK</button></article>
		<script>setTimeout(() => Viewer.open(encodeURI("/data/calendar.xlsx")), 300)</script>"""
	site = Site({'/calendar': page(viewer, '학사일정'), '/data/calendar.xlsx': xlsx('12월 20일 동계계절학기')})
	(source,) = await site.library.open(f'{SITE}/calendar')
	(document,) = parts((source,), 'document')
	assert '12월 20일 동계계절학기' in document.text and document.label == '학사일정'
	assert not source.unseen


@run
async def test_a_login_form_is_named():
	site = Site({'/login': article('<form action="/login"><input name="id"><input type="password"></form>')})
	(source,) = await site.library.open(f'{SITE}/login')
	assert source.unseen == ('this page has a login form: content behind it was not read',)


@run
async def test_a_long_source_splits_at_sections_and_names_what_was_left_out():
	paragraphs = ''.join(f'<h2>제{i}장</h2><p>{f"{i}장의 안내 문장입니다. " * 100}</p>' for i in range(60))
	site = Site({'/n': article(paragraphs + '<p><a href="/a.hwp">a.hwp</a></p>'), '/a.hwp': 404})
	shares = await site.library.open(f'{SITE}/n')
	assert [share.share for share in shares] == [(1, 3), (2, 3), (3, 3)]
	assert all(len(share.parts[0].text) <= sources.SHARE_CHARS and share.parts[0].partial for share in shares)
	assert all(share.parts[0].text.lstrip().startswith(('#', '**')) for share in shares[1:])
	assert any(line.startswith('sections ') and line.endswith('were not read') for line in shares[0].unseen)
	assert not shares[1].links


@run
async def test_pictures_over_the_budget_are_named():
	pictures = ''.join(f'<p><img src="/{i}.png"></p>' for i in range(5))
	routes = {f'/{i}.png': png(1000, 9000) for i in range(5)}
	shares = await Site({'/n': article(pictures), **routes}).library.open(f'{SITE}/n')
	assert all(sum(len(part.tiles) for part in share.parts) <= sources.SHARE_TILES for share in shares)
	assert any('image 4' in line for line in shares[0].unseen)


@run
async def test_scanned_pages_and_zip_members_are_opened():
	scan = io.BytesIO()
	Image.open(io.BytesIO(png(600, 800))).save(scan, 'PDF')
	archive = io.BytesIO()
	with zipfile.ZipFile(archive, 'w') as out:
		out.writestr('one.xlsx', xlsx('지원서 마감 2월 1일'))
		out.writestr('two.xlsx', b'not a workbook')
	body = article('<p><a href="/scan.pdf">scan.pdf</a></p><p><a href="/forms.zip">forms.zip</a></p>')
	(source,) = await Site({'/n': body, '/scan.pdf': scan.getvalue(), '/forms.zip': archive.getvalue()}).library.open(f'{SITE}/n')
	assert '지원서 마감' in texts((source,))
	(image,) = parts((source,), 'image')
	assert image.url == f'{SITE}/scan.pdf' and image.tiles
	assert any('forms.zip/two.xlsx' in line for line in source.unseen)


@run
async def test_broken_picture_and_broken_file_are_named_while_the_rest_survives():
	body = article('<p><img src="/bad.png"></p><p><img src="/good.png"></p><p><a href="/bad.hwp">bad.hwp</a></p>')
	routes = {'/n': body, '/bad.png': b'\x89PNG junk', '/good.png': png(), '/bad.hwp': b'PK\x03\x04junk'}
	(source,) = await Site(routes).library.open(f'{SITE}/n')
	assert [part.label for part in parts((source,), 'image')] == ['image 1']
	assert '수강신청 일정' in texts((source,))
	assert any(line.startswith('image 0 ') for line in source.unseen)
	assert any('bad.hwp' in line for line in source.unseen)


@pytest.mark.parametrize('target', ['http://127.0.0.1/admin', 'https://inside.test/admin', 'file:///etc/passwd'])
@run
async def test_a_redirect_to_a_private_address_is_refused_before_the_request(target):
	site = Site({'/go': httpx.Response(302, headers={'location': target})})
	with pytest.raises(SourceError) as error:
		await site.library.open(f'{SITE}/go')
	assert error.value.kind == 'blocked' and len(site.requests) == 1


@pytest.mark.parametrize(
	'url',
	['https://inside.test/', 'http://2130706433/', 'http://nat64.test/', 'http://localhost/', 'https://u:p@school.test/'],
)
@run
async def test_a_private_or_credentialed_address_is_never_requested(url):
	site = Site({})
	with pytest.raises(SourceError) as error:
		await site.library.open(url)
	assert error.value.kind == 'blocked' and not site.requests


@run
async def test_the_connection_goes_to_the_address_that_was_checked(monkeypatch):
	answers = iter(['93.184.216.34', '127.0.0.1'])
	monkeypatch.setattr(
		socket, 'getaddrinfo', lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (next(answers), 443))]
	)
	site = Site({'/n': article('')})
	await site.library.open(f'{SITE}/n')
	request = site.requests[0]
	assert (request.url.host, request.headers['host']) == ('93.184.216.34', 'school.test')
	assert request.extensions['sni_hostname'] == 'school.test'


@run
async def test_two_names_at_one_address_never_share_a_connection(monkeypatch):
	monkeypatch.setitem(ADDRESSES, 'cdn.test', ADDRESSES['school.test'])
	pools = []

	class Pool(httpx.MockTransport):
		def __init__(self, **_):
			super().__init__(self.answer)
			self.names = set()
			pools.append(self)

		async def answer(self, request):
			self.names.add(request.extensions['sni_hostname'])
			return (
				httpx.Response(302, headers={'location': 'https://cdn.test/n'})
				if len(pools) == 1
				else httpx.Response(200, content=article(''))
			)

	monkeypatch.setattr(httpx, 'AsyncHTTPTransport', Pool)
	await Library().open(f'{SITE}/n')
	assert [pool.names for pool in pools] == [{'school.test'}, {'cdn.test'}]


@run
async def test_failures_have_a_kind():
	def hang(request):
		raise httpx.ConnectTimeout('slow')

	site = Site({'/gone': 410, '/slow': hang, '/junk.hwp': b'PK\x03\x04junk'})
	for path, kind in (('/gone', 'http'), ('/slow', 'timeout'), ('/junk.hwp', 'unreadable')):
		with pytest.raises(SourceError) as error:
			await site.library.open(SITE + path)
		assert error.value.kind == kind and str(error.value) == f'{kind}: {error.value.detail}'


@run
async def test_a_page_that_only_forwards_is_followed():
	forward = page('<script>location.href="/real"</script>')
	(source,) = await Site({'/': forward, '/real': article('<p>본문입니다.</p>')}).library.open(f'{SITE}/')
	assert source.url == f'{SITE}/real' and '본문입니다' in texts((source,))


@run
async def test_links_put_the_article_first_and_leave_out_the_footer_and_the_page_itself():
	body = page("""<nav><a href="/menu">메뉴</a></nav><main><p>자세한 내용은 <a href="/detail">상세 안내</a>를 보세요.</p>
		<a href="/n#top">top</a><a href="mailto:a@b.c">mail</a></main><footer><a href="/privacy">방침</a></footer>""")
	(source,) = await Site({'/n': body}).library.open(f'{SITE}/n')
	assert [link.url for link in source.links] == [f'{SITE}/detail', f'{SITE}/menu']


@run
async def test_one_host_never_gets_more_than_four_requests_at_once():
	running, most = 0, 0

	async def slow(request):
		nonlocal running, most
		running += 1
		most = max(most, running)
		await asyncio.sleep(0.02)
		running -= 1
		return png()

	pictures = ''.join(f'<p><img src="/{i}.png"></p>' for i in range(10))
	site = Site({'/n': article(pictures), '/m': article(pictures), **{f'/{i}.png': slow for i in range(10)}})
	await asyncio.gather(site.library.open(f'{SITE}/n'), site.library.open(f'{SITE}/m'))
	assert most == 4


async def forever(request):
	await asyncio.sleep(30)


@run
async def test_the_time_limit_returns_the_page_without_the_slow_picture(monkeypatch):
	monkeypatch.setattr(sources, 'OPEN_SECONDS', 1.0)
	body = article('<p><img src="/slow.png"></p><p><img src="/good.png"></p>')
	(source,) = await Site({'/n': body, '/slow.png': forever, '/good.png': png()}).library.open(f'{SITE}/n')
	assert [part.label for part in parts((source,), 'image')] == ['image 1']
	assert 'image 0 was not loaded in time' in source.unseen


@run
async def test_a_page_that_does_not_arrive_in_time_is_a_timeout(monkeypatch):
	monkeypatch.setattr(sources, 'OPEN_SECONDS', 0.3)
	with pytest.raises(SourceError) as error:
		await Site({'/n': forever}).library.open(f'{SITE}/n')
	assert error.value.kind == 'timeout'


@run
async def test_cancelling_the_caller_leaves_no_task_behind():
	body = article('<p><img src="/slow.png"></p><p><a href="/slow.hwp">slow.hwp</a></p>')
	site = Site({'/n': body, '/slow.png': forever, '/slow.hwp': forever})
	task = asyncio.create_task(site.library.open(f'{SITE}/n'))
	async with asyncio.timeout(5):
		await site.third_request.wait()
	task.cancel()
	with pytest.raises(asyncio.CancelledError):
		await asyncio.wait_for(task, 2)
	assert asyncio.all_tasks() == {asyncio.current_task()}


LIBRARY = 'https://library.bufs.ac.kr'


def library(monkeypatch, result, *, accepts=('/library-guide', '/search', '/mylibrary/acq/guide')):
	async def read(get, url):
		if isinstance(result, Exception):
			raise result
		if callable(result):
			return await result(get, url)
		return result

	monkeypatch.setitem(ADDRESSES, 'library.bufs.ac.kr', '93.184.216.36')
	monkeypatch.setitem(ADDRESSES, 'pufs.dcollection.net', '93.184.216.37')
	monkeypatch.setattr(public_sites_library, 'reads', lambda url: url.removeprefix(LIBRARY).startswith(accepts))
	monkeypatch.setattr(public_sites_library, 'read', read)


@run
async def test_each_library_entry_is_a_part_of_its_own_and_twenty_fit_one_share(monkeypatch):
	entries = tuple(
		public_sites_library.Entry(f'책 {i}', '3층 418.24 대출가능 ' * 30, f'{LIBRARY}/search/detail/{i}') for i in range(20)
	)
	library(monkeypatch, public_sites_library.LibraryPage(f'{LIBRARY}/search', '검색', entries))
	(share,) = await Site({}).library.open(f'{LIBRARY}/search')
	assert [(p.label, p.url, p.text) for p in share.parts] == [(e.label, e.url, e.text) for e in entries]
	assert [link.url for link in share.links] == [e.url for e in entries] and not share.unseen


@run
async def test_entries_over_the_budget_of_all_shares_are_named(monkeypatch):
	entries = tuple(public_sites_library.Entry(f'책 {i}', 'x' * 9_000, f'{LIBRARY}/search/detail/{i}') for i in range(8))
	library(monkeypatch, public_sites_library.LibraryPage(f'{LIBRARY}/search', '검색', entries))
	shares = await Site({}).library.open(f'{LIBRARY}/search')
	assert [len(share.parts) for share in shares] == [2, 2, 2] and '책 6, 책 7' in shares[0].unseen[-1]


@run
async def test_a_library_guide_is_read_like_a_page_with_its_pictures_and_files(monkeypatch):
	url = f'{LIBRARY}/library-guide/floor'
	markup = '<p>3층은 인문과학 자료실입니다.</p><img src="/pyxis-api/floor.png"><a href="/pyxis-api/form.xlsx">form.xlsx</a>'
	library(monkeypatch, public_sites_library.LibraryPage(url, '층별 안내', html=markup))
	site = Site({'/pyxis-api/floor.png': png(), '/pyxis-api/form.xlsx': xlsx('신청서')})
	(share,) = await site.library.open(url)
	assert [p.kind for p in share.parts] == ['page', 'document', 'image'] and share.title == '층별 안내'
	assert share.parts[0].url == url and '인문과학' in share.parts[0].text and share.parts[2].tiles
	assert share.parts[2].url == f'{LIBRARY}/pyxis-api/floor.png'


@run
async def test_the_librarys_data_is_fetched_with_the_same_checks(monkeypatch):
	async def read(get, url):
		return public_sites_library.LibraryPage(
			url, '검색', (public_sites_library.Entry('책', (await get(f'{LIBRARY}/pyxis-api/1')).decode(), url),)
		)

	library(monkeypatch, read)
	site = Site({'/pyxis-api/1': '대출가능'.encode()})
	assert texts(await site.library.open(f'{LIBRARY}/search')) == '대출가능'
	for body, kind in ((500, 'http'), (httpx.Response(302, headers={'location': 'https://inside.test/'}), 'blocked')):
		with pytest.raises(SourceError) as failed:
			await Site({'/pyxis-api/1': body}).library.open(f'{LIBRARY}/search')
		assert failed.value.kind == kind
	library(monkeypatch, public_sites_library.Unreadable('no'))
	with pytest.raises(SourceError) as failed:
		await Site({}).library.open(f'{LIBRARY}/search')
	assert failed.value.kind == 'unreadable'


@pytest.mark.parametrize(
	'url',
	[
		f'{LIBRARY}/mylibrary/loans',
		f'{LIBRARY}/MyLibrary',
		f'{LIBRARY}/search/../sso/x',
		f'{LIBRARY}/%6Cogin',
		f'{LIBRARY}//er-sso',
		f'{LIBRARY}/proxy-link?url=x',
		'http://library.bufs.ac.kr./login',
		'https://pufs.dcollection.net/',
		'https://pufs.dcollection.net/public_resource/1.pdf',
	],
)
def test_an_address_for_the_student_is_never_requested(monkeypatch, url):
	library(monkeypatch, AssertionError('read'))
	site = Site({})

	with pytest.raises(SourceError) as failed:
		asyncio.run(site.library.open(url))
	assert failed.value.kind == 'blocked' and not site.requests


@run
async def test_no_redirect_picture_or_file_leads_to_an_address_for_the_student(monkeypatch):
	library(monkeypatch, AssertionError('read'))
	moved = httpx.Response(302, headers={'location': f'{LIBRARY}/mylibrary'})
	body = article(f'<p><img src="{LIBRARY}/sso/a.png"></p><a href="{LIBRARY}/proxy-link/a.pdf">a.pdf</a>')
	site = Site({'/moved': moved, '/n': body, '/library-services/x': page('<p>public</p>')})
	with pytest.raises(SourceError):
		await site.library.open(f'{SITE}/moved')
	(share,) = await site.library.open(f'{SITE}/n')
	assert sum('blocked' in gap for gap in share.unseen) == 2
	await site.library.open(f'{LIBRARY}/library-services/x')
	assert [r.url.path for r in site.requests] == ['/moved', '/n', '/library-services/x']


PLAN = 'https://sugang.bufs.ac.kr/MRD/EnrollTotalLectureSchedule_RD.aspx?year=2031&hakgi=1&gyogwamokCd=XYZT101&bunban=02&gyosuCd='


@run
async def test_a_course_plan_link_is_read_from_the_data_behind_its_viewer(monkeypatch):
	monkeypatch.setitem(ADDRESSES, 'sugang.bufs.ac.kr', '93.184.216.38')
	data = PLAN.replace('_RD.aspx', '_RD_XML.aspx')
	viewer = f"<script>viewer.openFile('a.mrd','/rfn [{data}]');</script>".encode()
	row = '<GYOGWAMOK_NM>구름관측입문</GYOGWAMOK_NM><GYOGWAMOK_CD>XYZT101</GYOGWAMOK_CD><BIGO_HOSIL>Z101</BIGO_HOSIL>'
	path = PLAN.removeprefix('https://sugang.bufs.ac.kr')
	routes = {path: viewer, path.replace('_RD.aspx', '_RD_XML.aspx'): f'<Table><row>{row}</row></Table>'.encode()}
	(source,) = await Site(routes).library.open(PLAN.replace('https:', 'http:'))
	assert source.url == PLAN and '구름관측입문' in source.title and '강의실: Z101' in texts((source,))
	with pytest.raises(SourceError) as failed:
		await Site(routes | {path.replace('_RD.aspx', '_RD_XML.aspx'): b'<Table/>'}).library.open(PLAN)
	assert failed.value.kind == 'unreadable'


def test_public_bytes_fetches_a_public_address_and_nothing_else(monkeypatch):
	site = Site({'/file': b'body', '/moved': httpx.Response(302, headers={'location': 'https://inside.test/x'})})
	monkeypatch.setattr(httpx, 'AsyncHTTPTransport', lambda **kwargs: httpx.MockTransport(site.answer))
	assert asyncio.run(sources.public_bytes(f'{SITE}/file')) == b'body'
	assert 'cookie' not in site.requests[0].headers
	for url, cap, kind in ((f'{SITE}/moved', 100, 'blocked'), (f'{SITE}/file', 3, 'unreadable'), (f'{SITE}/no', 100, 'http')):
		with pytest.raises(SourceError) as failed:
			asyncio.run(sources.public_bytes(url, cap))
		assert failed.value.kind == kind
	assert all(request.headers['host'] == 'school.test' for request in site.requests)


@run
async def test_bytes_in_hand_are_read_as_documents_and_gaps_are_named():
	(document,), notes = await sources.read_data(xlsx('성적표'), f'{SITE}/a', 'a.xlsx')
	assert '성적표' in document.text and document.name == 'a.xlsx' and not notes
	# A hidden sheet is shown and marked, so the remark on it names no gap.
	(document,), notes = await sources.read_data(xlsx('성적표', hidden=True), f'{SITE}/a', 'a.xlsx')
	assert '성적표' in document.text and document.notes and not notes
	archive = io.BytesIO()
	with zipfile.ZipFile(archive, 'w') as out:
		out.writestr('list.xlsx', xlsx('명단'))
		out.writestr('run.exe', b'MZ\0\0')
	(member,), notes = await sources.read_data(archive.getvalue(), f'{SITE}/b', 'b.zip')
	assert '명단' in member.text and any('run.exe' in note for note in notes)


@pytest.mark.parametrize('raised', [None, KeyError('sheet'), sources.DocumentError('encrypted', 'locked')])
def test_every_failure_to_read_bytes_is_a_document_error(monkeypatch, raised):
	def parser(*args):
		if raised:
			raise raised
		time.sleep(0.5)

	monkeypatch.setattr(sources.document_reader, 'read_document', parser)
	if not raised:
		monkeypatch.setattr(sources, 'FILE_SECONDS', 0.1)
	with pytest.raises(sources.DocumentError) as failed:
		asyncio.run(sources.read_data(b'x', f'{SITE}/a', 'a.pdf'))
	assert failed.value.kind == {type(None): 'limit', KeyError: 'malformed'}.get(type(raised), 'encrypted')


def test_a_picture_is_cut_into_tiles_and_a_blank_one_into_none():
	((data, media),), goes_on = sources.picture_tiles(png())
	assert media == 'image/png' and data and not goes_on
	blank = io.BytesIO()
	Image.new('RGB', (300, 300), 'white').save(blank, 'PNG')
	assert sources.picture_tiles(blank.getvalue()) == ((), False)
	with pytest.raises(VisionError):
		sources.picture_tiles(b'not a picture')


# What questions share


FILE = f'{SITE}/bbs/download.php?no=0'
WHOLE = ['/bbs/board.php?wr_id=1', '/poster.png', '/bbs/download.php?no=0']


class Campus(Site):
	"""A site that one question after another reads. Only the test moves its clock."""

	def __init__(self, routes: dict | None = None) -> None:
		notice = article('<p><img src="/poster.png"></p><p><a href="/bbs/download.php?no=0">일정.xlsx</a></p>')
		super().__init__(routes or dict(zip(WHOLE, (notice, png(), xlsx('1월 5일 신청')), strict=True)))
		self.now = 1000.0
		self.downloads = Downloads(transport=httpx.MockTransport(self.answer), clock=lambda: self.now)

	async def ask(self, address: str = NOTICE, **how) -> tuple[tuple, list[str]]:
		"""What one more question reads at this address, and what it asks the site for."""
		before = len(self.requests)
		private = how.pop('private', False)
		shares = await Library(self.downloads, **how).open(address, private=private)
		return shares, [request.url.raw_path.decode() for request in self.requests[before:]]


@run
async def test_the_next_question_gets_a_page_with_its_picture_and_its_file_without_a_request():
	site = Campus()
	first, asked = await site.ask()
	assert asked == WHOLE and '1월 5일 신청' in texts(first) and parts(first, 'image')
	assert await site.ask() == (first, [])
	(file,), asked = await site.ask(FILE)
	assert asked == [WHOLE[2]], 'a file opened by its own address is a request of its own'
	assert await site.ask(FILE) == ((file,), [])


@run
async def test_a_copy_is_never_older_than_a_quarter_of_an_hour():
	site = Campus()
	await site.ask()
	site.routes[WHOLE[0]] = article('<p>날짜가 바뀌었습니다.</p>')
	site.now += 14 * 60
	shares, asked = await site.ask()
	assert not asked and '바뀌었습니다' not in texts(shares)
	site.now += 60
	shares, asked = await site.ask()
	assert asked == WHOLE[:1] and '바뀌었습니다' in texts(shares)


@run
async def test_nothing_of_an_address_from_a_student_is_left_for_other_questions():
	site = Campus()
	assert (await site.ask(private=True))[1] == WHOLE
	assert (await site.ask())[1] == WHOLE
	assert (await site.ask(private=True))[1] == [], 'what others found in public is there for this student too'


@run
async def test_asking_again_loads_everything_anew_and_leaves_the_newer_copy():
	site = Campus()
	await site.ask()
	site.routes[WHOLE[0]] = article('<p>날짜가 바뀌었습니다.</p>')
	shares, asked = await site.ask(anew=True)
	assert asked == WHOLE[:1] and '바뀌었습니다' in texts(shares)
	assert await site.ask() == (shares, [])


@pytest.mark.parametrize(
	'path,broken', [(WHOLE[1], 500), (WHOLE[1], b'busy'), (WHOLE[2], 503), (WHOLE[2], b'PK\x03\x04junk'), (WHOLE[0], page(''))]
)
def test_what_could_not_be_read_is_tried_again_by_the_next_question(path, broken):
	async def work():
		site = Campus()
		site.routes[path], good = broken, site.routes[path]
		shares, _ = await site.ask()
		assert shares[0].unseen
		site.routes[path] = good
		shares, asked = await site.ask()
		assert not shares[0].unseen and '1월 5일 신청' in texts(shares) and parts(shares, 'image')
		assert asked == (WHOLE if path == WHOLE[0] else [WHOLE[0], path]), 'the rest of the page is not loaded again'

	asyncio.run(work())


@run
async def test_a_file_that_is_missing_among_the_copies_is_loaded_as_a_visitor_of_its_notice():
	site = Campus()
	notice, file = site.routes[WHOLE[0]], site.routes[WHOLE[2]]
	site.routes[WHOLE[0]] = lambda _: httpx.Response(200, content=notice, headers={'set-cookie': 'visit=1; Path=/'})
	site.routes[WHOLE[2]] = 503
	await site.ask()
	site.routes[WHOLE[2]] = lambda request: file if request.headers.get('cookie') == 'visit=1' else page('<p>잘못된 접근</p>')
	shares, asked = await site.ask()
	assert '1월 5일 신청' in texts(shares) and asked == [WHOLE[0], WHOLE[2]]
	site.routes['/other'] = article('')
	await site.ask(f'{SITE}/other')
	assert 'cookie' not in site.requests[-1].headers, 'the next question is a new visitor'


@run
async def test_an_error_page_at_the_address_of_a_file_does_not_stand_in_for_the_file():
	site = Campus()
	file = site.routes[WHOLE[2]]
	site.routes[WHOLE[2]] = (
		lambda request: file if request.headers.get('referer') == NOTICE else page('<p>잘못된 접근입니다.</p>')
	)
	shares, _ = await site.ask(FILE)
	assert '잘못된 접근' in texts(shares)
	shares, asked = await site.ask()
	assert '1월 5일 신청' in texts(shares) and asked == WHOLE


@run
async def test_the_oldest_copies_make_room(monkeypatch):
	bodies = {f'/{n}': article(f'<p>{n}번 안내입니다.</p>') for n in range(3)}
	monkeypatch.setattr(shared, 'KEPT_BYTES', 2 * len(bodies['/0']))
	site = Campus(bodies)
	for path in bodies:
		await site.ask(SITE + path)
	assert [(await site.ask(SITE + path))[1] for path in ('/2', '/1', '/0')] == [[], [], ['/0']]


@run
async def test_nothing_of_a_library_page_is_kept_because_its_address_holds_what_a_student_looks_for(monkeypatch):
	results = f'{SITE}/search?q=TOPIK'

	async def read(get, url):
		return public_sites_library.LibraryPage(url, 'TOPIK', html='<p>안내입니다.</p><p><img src="/poster.png"></p>')

	monkeypatch.setattr(public_sites_library, 'reads', lambda url: url == results)
	monkeypatch.setattr(public_sites_library, 'read', read)
	site = Campus()
	assert [(await site.ask(results))[1] for _ in range(2)] == [['/poster.png']] * 2


@contextlib.asynccontextmanager
async def server(monkeypatch, *, hangs_up: bool = False):
	"""A real server on this computer: its address, and how many requests came over each connection. With `hangs_up` it closes a
	connection on the second request without a word."""
	requests: list[int] = []

	async def serve(reader, writer):
		mine = len(requests)
		requests.append(0)
		body = article('')
		with contextlib.suppress(asyncio.IncompleteReadError):
			while await reader.readuntil(b'\r\n\r\n'):
				requests[mine] += 1
				if hangs_up and requests[mine] == 2:
					break
				writer.write(b'HTTP/1.1 200 OK\r\ncontent-type: text/html\r\ncontent-length: %d\r\n\r\n' % len(body) + body)
				await writer.drain()
		writer.close()

	async def here(url):
		return ['127.0.0.1']

	monkeypatch.setattr(sources, 'public_addresses', here)
	async with await asyncio.start_server(serve, '127.0.0.1', 0) as running:
		yield f'http://school.test:{running.sockets[0].getsockname()[1]}', requests


@run
async def test_one_question_after_another_uses_the_same_connection_until_the_server_stops(monkeypatch):
	async with server(monkeypatch) as (address, requests):
		downloads = Downloads()
		for path in ('/a', '/b', '/c'):
			await Library(downloads).open(address + path)
		assert requests == [3]
		await downloads.close()
		await Library(downloads).open(address + '/a')
		assert requests == [3, 1]
		await downloads.close()


@run
async def test_a_page_arrives_even_if_the_site_closes_the_connection_in_the_same_moment(monkeypatch):
	async with server(monkeypatch, hangs_up=True) as (address, requests):
		downloads = Downloads()
		await Library(downloads).open(address + '/a')
		shares = await Library(downloads).open(address + '/b')
		assert '수강신청 일정' in texts(shares) and requests == [2, 1]
		await downloads.close()


@run
async def test_a_form_is_never_sent_a_second_time(monkeypatch):
	async with server(monkeypatch, hangs_up=True) as (address, requests):
		async with httpx.AsyncClient(transport=PublicTransport()) as client:
			await client.post(address, data={'day': '1'})
			with pytest.raises(httpx.RemoteProtocolError):
				await client.post(address, data={'day': '2'})
		assert requests == [2]


@run
async def test_connections_to_a_site_that_nobody_reads_any_more_are_closed(monkeypatch):
	clock = SimpleNamespace(now=1000.0)
	monkeypatch.setattr(sources, 'time', SimpleNamespace(monotonic=lambda: clock.now))
	pools = []

	class Pool(httpx.MockTransport):
		closed = False

		def __init__(self, limits, **_):
			super().__init__(lambda _: httpx.Response(200, content=article('')))
			assert limits.keepalive_expiry == 30  # httpx alone would close it after 5, before the next round of a question
			pools.append(self)

		async def aclose(self):
			self.closed = True

	monkeypatch.setattr(httpx, 'AsyncHTTPTransport', Pool)
	downloads = Downloads()
	await Library(downloads).open(f'{SITE}/a')
	for path in ('/a', '/b'):
		clock.now += 40
		await Library(downloads).open(f'https://cdn.test{path}')
		assert pools[0].closed is (path == '/b') and not pools[1].closed
	assert len(pools) == 2
