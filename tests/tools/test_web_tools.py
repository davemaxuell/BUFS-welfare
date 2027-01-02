"""Offline tests for web_tools: fixture pages, fake js and http_get, mocked web searches, and local pages in headless Chrome.

No test reaches the internet or a paid API.
"""

import asyncio
import json
import re
import socket
import time
import urllib.error
import urllib.request
from email.message import Message
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib.parse import parse_qsl

import httpx
import pytest

import web_tools as wt
from tests.support.chrome import cp949_notice, fixture
from web_tools import search as search_module
from web_tools.search import SearchError, tavily_search
from web_tools.searxng import searxng_search
from web_tools.text import split_sections

VIEW_URL = 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&wr_id=1170'
LIST_URL = 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca'
EGOV_URL = 'https://stu.bufs.ac.kr/cop/bbs/selectBoardList.do?bbsId=BBSMSTR_000000000011'


def serves(body):
	"""A stand-in for the agent's http_get that returns body and records the URLs it was asked for."""

	def http_get(url, headers=None, timeout=20.0):
		http_get.urls.append(url)
		if isinstance(body, Exception):
			raise body
		return body

	http_get.urls = []
	return http_get


# Reading the main text


def test_undeclared_korean_encoding_is_guessed_like_a_browser_would():
	body = '<html><body><h1>공지</h1><p>똠방각하 계절학기 수강신청 안내입니다.</p></body></html>'.encode('cp949')
	p = wt.parse_page(body, 'https://www.bufs.ac.kr/old/notice.html')
	assert p.charset == 'cp949' and '똠방각하 계절학기' in p.text


def test_cp949_page_decodes_and_reads_as_sections_without_menus_or_footer():
	p = wt.fetch_page(serves(cp949_notice()), VIEW_URL)
	assert p.charset == 'cp949'
	assert '똠방각하' in p.text
	assert [s.title for s in p.sections] == [
		'2026학년도 동계 계절학기 수강신청 안내',
		'첨부파일',
		'1. 신청 일정',
		'2. 신청 방법',
		'3. 유의 사항',
	]
	assert '작성일**26-12-01 10:22' in p.text  # the date as the page writes it, not reinterpreted
	for chrome in ('대학소개', '일반공지', '금샘로', '개인정보처리방침', '통합검색'):
		assert chrome not in p.text


def test_merged_table_cells_are_filled_in_the_main_text():
	p = wt.parse_page(fixture('notice_view.html'), VIEW_URL)
	assert '| 수강신청 | 12월 11일(목) | 휴학생·졸업유예생 |' in p.text
	assert '| 등록금 납부 | 12월 15일(월) ~ 12월 17일(수) | 12월 15일(월) ~ 12월 17일(수) |' in p.text


def test_a_table_the_main_text_leaves_out_is_added_as_a_section():
	p = wt.parse_page(fixture('article_table.html'), 'https://www.bufs.ac.kr/academic/course.php')
	assert [s.title for s in p.sections] == ['2027학년도 1학기 수강신청 안내', 'Table 0']
	assert p.read(1) == (
		'Table 0\n'
		'| 구분 | 일정 | 대상 |\n'
		'|---|---|---|\n'
		'| 장바구니 | 2027. 1. 26.(화) ~ 1. 28.(목) | 전 학년 |\n'
		'| 본 수강신청 | 2027. 2. 9.(화) ~ 2. 11.(목) | 학년별 |\n'
		'| 수강정정 | 2027. 3. 3.(수) ~ 3. 8.(월) | 전 학년 |'
	)
	assert list(p.find('수강정정')) == ['section 1: | 수강정정 | 2027. 3. 3.(수) ~ 3. 8.(월) | 전 학년 |']
	assert p.read().endswith(p.read(1))


def test_a_long_left_out_table_is_cut_between_rows_and_repeats_its_header():
	rows = ''.join(
		f'<tr><td>{n}</td><td>2027학년도 학사 공지 제목 {n}번 안내</td><td>12-{n % 28 + 1:02}</td></tr>' for n in range(200)
	)
	html = fixture('article_table.html').replace('<tr><td>장바구니', rows + '<tr><td>장바구니')
	p = wt.parse_page(html, 'https://www.bufs.ac.kr/academic/course.php')
	parts = [s for s in p.sections if s.title.startswith('Table 0')]
	assert len(parts) > 2 and parts[0].title == f'Table 0 (1/{len(parts)})'
	assert all(len(s.text) <= 2500 for s in parts)
	assert all(s.text.splitlines()[1:3] == ['| 구분 | 일정 | 대상 |', '|---|---|---|'] for s in parts)
	body = [line for s in parts for line in s.text.splitlines()[3:]]
	assert len(body) == 203 and body[0].startswith('| 0 |') and body[-1].startswith('| 수강정정 |')


def test_a_post_made_of_pictures_says_its_words_are_in_the_images():
	html = (
		'<html><body><article><h1>2026-2학기 기말고사 종합 안내</h1><p>'
		'<img src="/data/editor/2611/8eba4e95_1795768033_973.png" alt="8eba4e95_1795768033_973.png" '
		'title="8eba4e95_1795768033_973.png"><br>'
		'<img src="calendar.png" alt="기말고사 일정표"></p></article></body></html>'
	)
	p = wt.parse_page(html, VIEW_URL)
	assert '[image 0]' in p.text and '[image 1: 기말고사 일정표]' in p.text
	assert [(i.alt, i.url) for i in p.images] == [
		('', 'https://www.bufs.ac.kr/data/editor/2611/8eba4e95_1795768033_973.png'),
		('기말고사 일정표', 'https://www.bufs.ac.kr/bbs/calendar.png'),
	]
	assert 'Note: the main content is mostly images' in str(p) and 'p.images 2' in str(p)

	worded = wt.parse_page(fixture('long_guide.html'), 'https://www.bufs.ac.kr/academic/guide.php')
	assert 'mostly images' not in str(worded)


def test_posters_separated_by_line_breaks_survive_a_following_paragraph():
	p = wt.parse_page(
		'<article><div><img src="first.png"><br><img src="second.png"><br></div><p>Published today</p></article>',
		VIEW_URL,
	)
	assert [image.url.rsplit('/', 1)[1] for image in p.images] == ['first.png', 'second.png']
	assert p.text.index('[image 0]') < p.text.index('[image 1]') < p.text.index('Published today')


def test_image_urls_are_preserved_in_article_order_even_without_an_extension():
	html = (
		'<html><head><base href="https://www.bufs.ac.kr/files/"></head><body>'
		'<nav><img src="logo.png"></nav><article><h2>장학 공지</h2>'
		'<p>먼저 <img src="공고(1).png" alt="[필독] 공고"></p>'
		'<p>다음 <img src="tiny.gif" data-src="image.php?id=20&amp;size=2"></p>'
		'</article><footer><img src="stamp.png"></footer></body></html>'
	)
	p = wt.parse_page(html, VIEW_URL)
	assert [(img.alt, img.url) for img in p.images] == [
		('[필독] 공고', 'https://www.bufs.ac.kr/files/%EA%B3%B5%EA%B3%A0(1).png'),
		('', 'https://www.bufs.ac.kr/files/image.php?id=20&size=2'),
	]
	assert p.text.index('먼저') < p.text.index('[image 0: [필독] 공고]') < p.text.index('다음') < p.text.index('[image 1]')
	assert '.png' not in p.text


def test_a_notice_with_only_one_image_and_no_heading_is_readable():
	p = wt.parse_page('<article><p><img src="/image.php?id=20"></p></article>', VIEW_URL)
	assert p.images[0].url == 'https://www.bufs.ac.kr/image.php?id=20'
	assert '[image 0]' in p.text and 'mostly images' in str(p)


def test_a_lazy_picture_keeps_its_url_when_src_is_an_inline_placeholder():
	p = wt.parse_page(
		'<article><h2>공지</h2><figure><img src="data:image/gif;base64,AA==" data-src-large="poster.png"></figure>'
		'<div hidden><img src="hidden.png"></div></article>',
		VIEW_URL,
	)
	assert [image.url for image in p.images] == ['https://www.bufs.ac.kr/bbs/poster.png']
	assert '[image 0]' in p.text


def test_section_names_read_link_text_even_with_brackets_inside():
	html = (
		'<html><body><article><p><a href="/bbs/download.php?bo_table=notice_aca&amp;wr_id=319&amp;no=0">'
		'[학생] 공인결석 신청 매뉴얼.pdf</a> (147.6K)</p><p>조기취업 공인결석은 졸업 학점을 충족한 학생만 신청할 수 '
		'있습니다.</p></article></body></html>'
	)
	p = wt.parse_page(html, LIST_URL + '&wr_id=319')
	assert p.sections[0].title == '[학생] 공인결석 신청 매뉴얼.pdf (147.6K)'


def test_printed_page_is_an_outline_plus_a_bounded_preview():
	short = str(wt.parse_page(fixture('notice_view.html'), VIEW_URL))
	assert short.startswith('2026학년도 동계 계절학기 수강신청 안내 > 학사공지 | 부산외국어대학교\n' + VIEW_URL)
	assert 'published 2026-12-01T10:22:00+09:00' in short
	assert '(all shown below)' in short and '문의: 학사지원팀 051-509-0000' in short

	guide = wt.parse_page(fixture('long_guide.html'), 'https://www.bufs.ac.kr/academic/guide.php')
	printed = str(guide)
	assert len(guide.text) > 4000
	assert len(printed) < 4200  # outline plus at most PREVIEW_CHARS of text
	assert '  [9] 9. 학사 운영 세칙 (1/2) (2,433)' in printed
	assert '[... 3 more sections: print(p.read(9))]' in printed
	assert '제29조' not in printed


def test_long_sections_split_into_parts_and_can_be_read_or_searched():
	p = wt.parse_page(fixture('long_guide.html'), 'https://www.bufs.ac.kr/academic/guide.php')
	first, second = p.read(9), p.read(10)
	assert first.startswith('## 9. 학사 운영 세칙\n\n1. 제1조')
	assert all(len(s.text) <= 2500 for s in p.sections)
	assert '제30조' in second and '제30조' not in first
	assert p.read() == p.text
	assert p.read(9, 10) == f'{first}\n\n{second}'
	assert list(p.find('제27조')) == [
		'section 10: 27. 제27조 (복학) 학생은 복학와 관련된 신청을 학사 일정에 따라 기간 안에 마쳐야 하며, '
		'기간이 지난 뒤에는 소속 학과장의 확인을 받아 학사지원팀에 별도로 요청해야 합니다.'
	]
	assert len(p.find('학사지원팀')) > 10


# Links, files, tables, search forms and pages


def test_link_urls_are_encoded_the_way_a_browser_sends_them():
	html = (
		'<html><head><meta charset="euc-kr"></head><body><article>'
		'<p>신청서는 <a href="/upload/장학금 신청서.hwp">장학금 신청서.hwp</a> 파일을 내려받아 작성한 뒤 제출하세요.</p>'
		'<p>지난 안내는 <a href="board.php?sca=장학">장학 공지</a> 게시판에서 학기별로 찾아볼 수 있습니다.</p>'
		'</article></body></html>'
	).encode('cp949')
	p = wt.parse_page(html, 'https://www.bufs.ac.kr/bbs/list.php')
	by_text = {link.text: link for link in p.links}
	hwp = by_text['장학금 신청서.hwp']
	assert hwp.url == 'https://www.bufs.ac.kr/upload/%EC%9E%A5%ED%95%99%EA%B8%88%20%EC%8B%A0%EC%B2%AD%EC%84%9C.hwp'
	assert hwp.area == 'main' and hwp.file
	assert by_text['장학 공지'].url == 'https://www.bufs.ac.kr/bbs/board.php?sca=%C0%E5%C7%D0'  # the query in cp949

	http_get = serves(fixture('board_list.html'))
	wt.fetch_page(http_get, 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&stx=휴학 신청')
	assert http_get.urls == [
		'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&stx=%ED%9C%B4%ED%95%99%20%EC%8B%A0%EC%B2%AD'
	]


def test_links_are_absolute_and_labelled_by_where_they_sit():
	p = wt.parse_page(fixture('notice_view.html'), VIEW_URL)
	by_text = {link.text: link for link in p.links}
	files = [link for link in p.links if link.file]
	assert [(f.text, f.url, f.area) for f in files] == [
		(
			'붙임1_계절학기_수강신청_안내.hwp',
			'https://www.bufs.ac.kr/bbs/download.php?bo_table=notice_aca&wr_id=1170&no=0',
			'main',
		),
		('붙임2_개설강좌_시간표.pdf', 'https://www.bufs.ac.kr/bbs/download.php?bo_table=notice_aca&wr_id=1170&no=1', 'main'),
	]
	assert by_text['대학소개'].area == 'nav' and by_text['장학공지'].area == 'nav'
	assert by_text['개인정보처리방침'].area == 'footer'
	assert by_text['계절학기 안내 페이지'].area == 'main'
	assert by_text['겨울방학 도서관 운영 시간 변경'].url == LIST_URL + '&wr_id=1171'
	assert '본문 바로가기' not in by_text  # a same-page jump link goes nowhere new
	assert p.pager is None  # previous and next posts are not page numbers


def test_file_hints_require_a_download_action_or_file_metadata():
	p = wt.parse_page(
		'<a href="/countdown">Countdown</a><a href="/news/downstream.php">Read</a>'
		'<a href="javascript:showDropdown()">Menu</a><a href="/bbs/download.php?id=1">Open</a>'
		'<a href="/FileDown.do?id=42">Form</a><a href="javascript:fn_egov_downFile(4)">Save</a>'
		'<a href="/view" download>Sheet</a><a href="/item/2">신청서.hwpx</a>',
		VIEW_URL,
	)
	assert [link.text for link in p.links if link.file] == ['Open', 'Form', 'Save', 'Sheet', '신청서.hwpx']


def test_a_document_that_only_a_script_names_is_a_file_of_the_page():
	p = wt.parse_page(
		"""<nav><script>open("/menu/guide.pdf")</script></nav><main><p>Calendar</p>
		<script src="/js/viewer.js"></script><script>
		// const url = encodeURI("https://example.org/data/last-year.pdf");
		/* show('/data/draft.pdf') */
		const url = encodeURI("https://example.org/data/2027 일정.pdf"), spinner = '/img/wait.gif';
		viewer.set('map', '/js/pdf/cmaps/'); viewer.hint('choose a .pdf'); load("https:\\/\\/example.org\\/form.hwp?v=2");
		</script></main><a href="/plan.pdf">Plan</a><script>preload('/plan.pdf')</script>""",
		VIEW_URL,
	)
	files = {link.url: (link.text, link.area) for link in p.links if link.file}
	assert files == {
		'https://www.bufs.ac.kr/menu/guide.pdf': ('', 'nav'),
		'https://example.org/data/2027%20%EC%9D%BC%EC%A0%95.pdf': ('', 'page'),
		'https://example.org/form.hwp?v=2': ('', 'page'),
		'https://www.bufs.ac.kr/plan.pdf': ('Plan', 'main'),
	}


def test_relative_links_resolve_against_the_page_not_the_site_root():
	p = wt.parse_page(fixture('board_list.html'), LIST_URL)
	assert p.pager.pages[2] == 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&page=2'
	assert '](https://www.bufs.ac.kr/board.php' not in p.text


def test_board_list_reads_as_a_table_with_links_a_search_form_and_pages():
	p = wt.parse_page(fixture('board_list.html'), LIST_URL)
	(table,) = p.tables
	assert table.caption == '학사공지 목록'
	assert table.header == ('번호', '제목', '글쓴이', '날짜', '조회')
	assert table.records()[1] == {
		'번호': '1169',
		'제목': f'[2026학년도 1학기 휴학 신청 안내]({LIST_URL}&wr_id=1169)',
		'글쓴이': '학사지원팀',
		'날짜': '11-28',
		'조회': '980',
	}
	assert '[첨부파일](https://www.bufs.ac.kr/bbs/download.php?bo_table=notice_aca&wr_id=1168&no=0)' in table.rows[2][1]

	(form,) = p.forms
	assert (form.label, form.method, form.field) == ('검색어를 입력해주세요', 'get', 'stx')
	assert form.choices['sfl'][2] == ('wr_subject||wr_content', '제목+내용')
	assert form.url('휴학 신청', sfl='wr_subject') == (
		'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&sca=&sop=and&sfl=wr_subject&stx=%ED%9C%B4%ED%95%99+%EC%8B%A0%EC%B2%AD'
	)

	pager = p.pager
	assert (pager.current, pager.last) == (1, 234)
	assert pager.next == 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&page=2'
	assert pager.url(17) == 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&page=17'
	assert 'p.pager page 1, links up to page 234' in str(p)


def test_search_urls_use_the_page_character_set():
	p = wt.fetch_page(serves(cp949_notice()), VIEW_URL)
	(form,) = p.forms
	assert form.label == '통합검색'
	assert form.url('수강신청') == (
		'https://www.bufs.ac.kr/bbs/search.php?sfl=wr_subject%7C%7Cwr_content&sop=and&stx=%BC%F6%B0%AD%BD%C5%C3%BB'
	)


def test_script_links_pages_and_post_forms_on_an_egov_board():
	p = wt.parse_page(fixture('egov_list.html'), EGOV_URL)
	by_text = {link.text: link for link in p.links}
	assert by_text['장학'].url == "javascript:fn_main_headPageMove('41','scholarship')"
	assert by_text['국가장학금_신청안내.hwp'].file
	assert by_text['국가장학금_신청안내.hwp'].url == "javascript:fn_egov_downFile('FILE_000000000045678','0')"
	assert '맨 위로' not in by_text

	pager = p.pager
	assert (pager.current, pager.last, pager.next) == (1, 25, 'javascript:fn_egov_select_noticeList(2)')
	assert pager.url(12) == 'javascript:fn_egov_select_noticeList(12)'

	(form,) = p.forms
	assert (form.method, form.field, form.choices['searchCnd'][1]) == ('post', 'searchWrd', ('1', '내용'))
	with pytest.raises(wt.PageError) as raised:
		form.url('국가장학금')
	assert raised.value.kind == 'needs_browser'
	assert '| 245 | [2027학년도 1학기 국가장학금 1차 신청 안내]' in p.text


PAGER_CASES = {
	'marked by class': (
		'<ul class="paging"><li><a href="list?page=2">2</a></li><li class="on"><a href="list?page=3">3</a></li>'
		'<li><a href="list?page=4">4</a></li></ul>',
		3,
		'https://site.example/board/list?page=4',
	),
	'number in the path': (
		'<nav><a href="/news/page/1">1</a> <span>2</span> <a href="/news/page/3">3</a></nav>',
		2,
		'https://site.example/news/page/3',
	),
	'rel next only': ('<link rel="next" href="/board/list?cursor=abc">', None, 'https://site.example/board/list?cursor=abc'),
	'pc and phone pagers under a numbered list': (
		'<table><tr><td>120</td><td><a href="view?id=120">휴학 안내</a></td></tr>'
		'<tr><td>119</td><td><a href="view?id=119">복학 안내</a></td></tr></table>'
		'<div class="pc"><a href="list?page=2">2</a> <strong>3</strong> <a href="list?page=4">4</a></div>'
		'<div class="phone"><a href="list?page=2">2</a> <b>3</b> <a href="list?page=4">4</a></div>',
		3,
		'https://site.example/board/list?page=4',
	),
}


@pytest.mark.parametrize('case', PAGER_CASES)
def test_pager_variants(case):
	html, current, following = PAGER_CASES[case]
	pager = wt.parse_page(f'<html><head></head><body>{html}</body></html>', 'https://site.example/board/list').pager
	assert (pager.current, pager.next) == (current, following)
	if case == 'rel next only':
		with pytest.raises(wt.PageError):
			pager.url(2)


def test_tables_skip_layout_wrappers_and_join_stacked_headers():
	html = """<html><body><table><tr><td>
		<table><caption>2027 일정</caption>
			<thead><tr><th rowspan="2">구분</th><th colspan="2">기간</th></tr><tr><th>시작</th><th>끝</th></tr></thead>
			<tbody><tr><td>신청</td><td>1월 2일</td><td>1월 9일</td></tr></tbody>
		</table>
		<table><tr><th>장소</th><td>본관 101호</td></tr><tr><th>문의</th><td>051-509-0000</td></tr></table>
	</td></tr></table></body></html>"""
	schedule, details = wt.parse_page(html, 'https://site.example/').tables
	assert schedule.header == ('구분', '기간 / 시작', '기간 / 끝')
	assert schedule.rows == (('신청', '1월 2일', '1월 9일'),)
	assert details.header == ()
	assert details.records() == [{'0': '장소', '1': '본관 101호'}, {'0': '문의', '1': '051-509-0000'}]


def test_pages_laid_out_with_tables_read_as_text_not_as_one_table():
	html = (
		'<html><body><table width="100%"><tr><td colspan="2"><img src="top.gif" alt="BUFS"></td></tr>'
		'<tr><td width="180"><a href="a.html">학사</a><br><a href="b.html">장학</a></td><td><h2>장학금 안내</h2><ul>'
		'<li>성적 장학금은 직전 학기 성적으로 선발합니다.</li><li>신청은 학생포털에서 합니다.</li></ul></td></tr>'
		'</table></body></html>'
	)
	p = wt.parse_page(html, 'https://www.bufs.ac.kr/sub/scholarship.html')
	assert list(p.tables) == []
	assert p.sections[0].title == '장학금 안내'
	assert '- 성적 장학금은 직전 학기 성적으로 선발합니다.' in p.text
	assert p.text.count('BUFS') <= 1


def test_repeated_headers_keep_every_column_in_records():
	html = (
		'<table><tr><th>구분</th><th colspan="2">기간</th><th>장소</th></tr>'
		'<tr><td>1차</td><td>12-01</td><td>12-05</td><td>학생회관</td></tr></table>'
	)
	(table,) = wt.parse_page(html, 'https://site.example/').tables
	assert table.records() == [{'구분': '1차', '기간': '12-01', '기간 (2)': '12-05', '장소': '학생회관'}]


def test_hostile_pages_stay_small_and_quick():
	spans = (
		f'<html><body><table><tr><td rowspan="0" colspan="50">{"가" * 10_000}</td></tr>'
		+ '<tr><td>x</td></tr>' * 100
		+ '</table></body></html>'
	)
	p = wt.parse_page(spans, 'https://site.example/')
	assert sum(len(cell) for row in p.tables[0].rows for cell in row) <= 120_000  # an 11 KB page, not 25 MB
	assert len(p.text) < 150_000 and all(len(s.text) <= 2500 for s in p.sections)

	# Both were quadratic: 40,000 lines took 14.5 s to split, and 300 small tables 11.8 s to check against the text.
	started = time.monotonic()
	assert len(split_sections('\n'.join(f'| {i} | 과목명 {i} | 3학점 |' for i in range(40_000)))) > 100
	assert split_sections('x' + '*' * 20_000)[0].title == 'x (1/9)'  # a regex over trailing markup was quadratic too
	assert time.monotonic() - started < 3
	tables = (
		'<html><body><article><p>'
		+ '본문 문장입니다. ' * 20_000
		+ '</p>'
		+ ''.join(f'<table><tr><td>a{i}</td><td>b{i}</td></tr><tr><td>c{i}</td><td>d{i}</td></tr></table>' for i in range(300))
		+ '</article></body></html>'
	)
	started = time.monotonic()
	assert len(wt.parse_page(tables, 'https://site.example/').sections) > 50
	assert time.monotonic() - started < 8

	long = wt.parse_page(
		f'<html><head><title>{"제목" * 3000}</title></head><body>'
		+ ''.join(f'<a href="/card/{i}">{"카드 설명 " * 200}</a>' for i in range(60))
		+ '</body></html>',
		'https://site.example/',
	)
	assert len(long.title) == 6000 and len(str(long)) < 6000
	assert len(str(long.links)) < 60 * 200


def test_listings_print_at_most_fifty_items():
	links = ''.join(f'<a href="/item/{i}">항목 {i}</a>' for i in range(60))
	p = wt.parse_page(f'<html><body>{links}</body></html>', 'https://site.example/')
	printed = str(p.links)
	assert printed.count('\n') == 50 and printed.endswith('... 10 more: filter or slice before printing')
	assert str(p.links[55:]).startswith('[0] 항목 55 -> https://site.example/item/55')


def test_metadata_comes_from_meta_tags_and_json_ld_as_written():
	html = """<html lang="en"><head><link rel="canonical" href="/a">
		<script type="application/ld+json">{"@graph": [{"@type": "WebPage"}, {"@type": "NewsArticle",
		"datePublished": "26-12-01", "dateModified": "2026-12-03"}]}</script></head><body><p>x</p></body></html>"""
	assert wt.parse_page(html, 'https://site.example/news/1').meta == {
		'lang': 'en',
		'canonical': 'https://site.example/a',
		'published': '26-12-01',
		'modified': '2026-12-03',
	}


def test_script_run_search_forms_ask_for_the_browser():
	html = (
		'<html><body><form name="search" action="javascript:fn_search();"><input type="text" name="searchWrd">'
		'<button>검색</button></form></body></html>'
	)
	(form,) = wt.parse_page(html, 'https://stu.bufs.ac.kr/main.do').forms
	assert form.method == 'script'
	with pytest.raises(wt.PageError) as raised:
		form.url('장학금')
	assert raised.value.kind == 'needs_browser'


def test_landing_pages_that_forward_name_their_target():
	refresh = '<html><head><meta http-equiv="refresh" content="0; url=/kor/main.do"></head><body></body></html>'
	script = '<html><body><script>location.replace("/kor/main.do");</script></body></html>'
	for html in (refresh, script):
		p = wt.parse_page(html, 'https://www.bufs.ac.kr/')
		assert p.notes == ['this page only sends the browser on to https://www.bufs.ac.kr/kor/main.do: read that page instead']


def test_utf16_pages_and_cut_emoji_still_read():
	page = '<html><body><p>본문 내용입니다.</p></body></html>'
	assert wt.parse_page(page.encode('utf-16'), 'https://site.example/').text == '본문 내용입니다.'
	snapshot = {'url': 'https://site.example/', 'title': '공지 \ud83d', 'html': '<html><body><p>a\ud83db</p></body></html>'}
	assert wt.current_page(lambda expression: snapshot).text == 'a\ufffdb'


def test_login_and_frame_pages_say_so():
	login = wt.parse_page(fixture('login.html'), 'https://portal.bufs.ac.kr/login.do')
	assert 'a login form is on this page: content behind it is out of scope' in login.notes
	assert not login.forms

	frames = wt.parse_page(fixture('frames.html'), 'https://dorm.bufs.ac.kr/guide.php')
	assert frames.frames[0].url == 'https://dorm.bufs.ac.kr/frame_menu.html'
	with pytest.raises(wt.PageError) as raised:
		frames.frame(0)
	assert (raised.value.kind, raised.value.url) == ('frame', 'https://dorm.bufs.ac.kr/frame_menu.html')
	assert 'wt.fetch_page(http_get, url)' in raised.value.detail


# Failures


@pytest.mark.parametrize(
	('error', 'kind', 'status'),
	[
		(urllib.error.HTTPError(VIEW_URL, 404, 'Not Found', Message(), None), 'http', 404),
		(urllib.error.URLError('getaddrinfo failed'), 'network', None),
		(TimeoutError('timed out'), 'network', None),
		(PermissionError('www.bufs.ac.kr is not in allowed_domains'), 'blocked', None),
	],
)
def test_fetch_failures_become_page_errors(error, kind, status):
	with pytest.raises(wt.PageError) as raised:
		wt.fetch_page(serves(error), VIEW_URL)
	assert (raised.value.kind, raised.value.url, raised.value.status) == (kind, VIEW_URL, status)


@pytest.mark.parametrize(
	'url',
	['http://127.0.0.1:7861/api/conversations', 'http://localhost:7861/', 'http://192.168.0.10/', 'file:///C:/secret.txt'],
)
def test_fetch_refuses_private_addresses_without_requesting_them(url):
	http_get = serves('<p>private</p>')
	with pytest.raises(wt.PageError) as raised:
		wt.fetch_page(http_get, url)
	assert raised.value.kind == 'blocked' and http_get.urls == []


def test_files_are_reported_instead_of_parsed():
	with pytest.raises(wt.PageError) as raised:
		wt.fetch_page(serves(b'%PDF-1.7\n' + b'\x00' * 4096), 'https://www.bufs.ac.kr/file.pdf')
	assert raised.value.kind == 'not_html' and 'PDF' in raised.value.detail


def test_browser_failures_become_page_errors():
	def snapshot(url, html='<html><body></body></html>'):
		return lambda expression: {'url': url, 'title': '', 'charset': 'UTF-8', 'html': html, 'frames': [], 'overlays': []}

	def dialog_open(expression):
		raise RuntimeError('a beforeunload dialog is open')

	cases = [
		(snapshot('about:blank'), 'empty'),
		(snapshot('chrome-error://chromewebdata/', '<html><body>ERR_NAME_NOT_RESOLVED</body></html>'), 'network'),
		(dialog_open, 'browser'),
		(lambda expression: None, 'browser'),
	]
	for js, kind in cases:
		with pytest.raises(wt.PageError) as raised:
			wt.current_page(js)
		assert raised.value.kind == kind
	assert 'ERR_NAME_NOT_RESOLVED' in str(pytest.raises(wt.PageError, wt.current_page, cases[1][0]).value)


def test_browser_snapshot_carries_frames_popups_and_status():
	snapshot = {
		'url': 'https://dorm.bufs.ac.kr/missing',
		'title': '찾을 수 없음',
		'charset': 'EUC-KR',
		'status': 404,
		'html': '<html><body><h1>페이지를 찾을 수 없습니다</h1><p>주소를 확인해 주세요.</p></body></html>',
		'frames': [{'url': 'https://dorm.bufs.ac.kr/menu', 'title': '식단', 'visible': True, 'html': fixture('frame_menu.html')}],
		'overlays': [{'text': '공지 팝업', 'controls': ['닫기'], 'selector': '#popup'}],
	}
	seen = []
	p = wt.current_page(lambda expression, target_id=None: seen.append(target_id) or snapshot, target_id='IFRAME-1')
	assert seen == ['IFRAME-1'] and p.charset == 'cp949' and p.status == 404
	assert 'the server answered HTTP 404' in p.notes
	assert repr(p.overlays[0]) == '"공지 팝업" controls: 닫기; selector #popup'
	assert p.frame(0).tables[0].rows[1] == ('화', '돈까스', '운영 안 함')


def test_unread_frames_point_to_a_way_that_works():
	snapshot = {
		'url': 'https://old.bufs.ac.kr/index.html',
		'html': '<html><body><p>본문</p></body></html>',
		'frames': [
			{'url': 'https://old.bufs.ac.kr/sub/body.html', 'visible': True, 'html': None},
			{'url': 'https://map.example.com/embed', 'visible': True, 'html': None},
		],
	}
	p = wt.current_page(lambda expression: snapshot)
	advice = []
	for i in range(2):
		with pytest.raises(wt.PageError) as raised:
			p.frame(i)
		advice.append(raised.value.detail)
	assert 'wt.fetch_page(http_get, url)' in advice[0]  # same site: iframe_target only finds other sites' frames
	assert 'iframe_target' in advice[1]


# Web search (Tavily API, mocked)


def tavily(handler) -> httpx.Client:
	return httpx.Client(transport=httpx.MockTransport(handler))


def web(*results) -> httpx.Response:
	return httpx.Response(200, json={'query': 'made-up', 'results': list(results), 'response_time': 0.5})


def refused(status: int) -> httpx.Response:
	return httpx.Response(status, json={'detail': {'error': 'Made-up reason.'}})


def test_web_search_sends_the_key_and_returns_plain_results():
	requests = []

	def handler(request):
		requests.append(request)
		return web(
			{
				'title': 'マーケティング 新卒\n求める人物像',
				'url': VIEW_URL,
				'content': '# 応募資格\n\n• 日本語 N1 相当',
				'published_date': 'Mon, 02 Nov 2026 09:30:00 GMT',
				'score': 0.9,
			},
			{'title': 'No date', 'url': 'https://made-up.example/b', 'content': None, 'published_date': None},
			{'title': 'Odd date', 'url': 'https://made-up.example/c', 'content': 'Text', 'published_date': 'last spring'},
		)

	results = tavily_search('  マーケティング   新卒 ', language='ja', key='made-up-key', client=tavily(handler))
	(request,) = requests
	assert (request.method, str(request.url)) == ('POST', 'https://api.tavily.com/search')
	assert json.loads(request.content) == {
		'query': 'マーケティング 新卒',
		'language': 'ja',
		'search_depth': 'basic',
		'max_results': 10,
		'chunks_per_source': 1,
		'include_published_date': True,
		'safe_search': True,
	}
	assert request.headers['Authorization'] == 'Bearer made-up-key' and b'made-up-key' not in request.content
	assert str(results).splitlines() == [
		'Web results for "マーケティング 新卒":',
		f'1. マーケティング 新卒 求める人物像 -> {VIEW_URL}',
		'   2026-11-02 · # 応募資格 • 日本語 N1 相当',
		'2. No date -> https://made-up.example/b',
		'3. Odd date -> https://made-up.example/c',
		'   Text',
	]


def test_a_language_that_the_service_refuses_does_not_lose_the_search():
	asked = []

	def handler(request):
		asked.append(json.loads(request.content).get('language'))
		return refused(400) if asked[-1] else web({'title': 'Job', 'url': VIEW_URL, 'content': ''})

	results = tavily_search('အလုပ်', language='my', key='k', client=tavily(handler))
	assert [hit.url for hit in results.hits] == [VIEW_URL] and asked == ['my', None]


def test_a_search_without_matches_is_empty_and_no_failure():
	assert tavily_search('인턴', key='k', client=tavily(lambda request: web())).hits == ()


@pytest.mark.parametrize(
	('status', 'body', 'kind'),
	[
		(401, {'detail': {'error': 'Made-up reason.'}}, 'auth'),
		(429, {'detail': {'error': 'Made-up reason.'}}, 'rate_limited'),
		(432, {'detail': {'error': 'Made-up reason.'}}, 'used_up'),
		(433, {'detail': {'error': 'Made-up reason.'}}, 'used_up'),
		(400, {'detail': {'error': 'Made-up reason.'}}, 'bad_request'),
		(422, {'detail': [{'msg': 'Made-up reason.'}]}, 'bad_request'),
		(500, 'Made-up reason.', 'unavailable'),
		(200, '<html>', 'unavailable'),
		(200, ['not', 'an object'], 'unavailable'),
		(200, {'results': ['not a page']}, 'unavailable'),
	],
)
def test_web_search_errors_have_kinds_and_never_echo_the_key(status, body, kind):
	with pytest.raises(SearchError) as raised:
		tavily_search('계절학기', key='made-up-key', client=tavily(lambda request: httpx.Response(status, json=body)))
	assert raised.value.kind == kind and 'made-up-key' not in str(raised.value)
	assert status == 200 or 'Made-up reason.' in raised.value.detail


def test_web_search_without_a_key_or_network_fails_clearly(monkeypatch):
	monkeypatch.delenv('TAVILY_API_KEY', raising=False)
	called = []
	for query, key, kind in (('계절학기', None, 'not_configured'), ('  ', 'k', 'bad_request')):
		with pytest.raises(SearchError) as raised:
			tavily_search(query, key=key, client=tavily(lambda request: called.append(request)))
		assert raised.value.kind == kind and called == []

	def offline(request):
		raise httpx.ConnectError('no route to host')

	with pytest.raises(SearchError) as raised:
		tavily_search('계절학기', key='k', client=tavily(offline))
	assert raised.value.kind == 'network'


def test_search_tool_is_registered_only_with_a_key(monkeypatch):
	from browser_use import Tools

	monkeypatch.delenv('TAVILY_API_KEY', raising=False)
	tools = Tools()
	assert wt.register_tools(tools) is False and tools.functions == []

	monkeypatch.setenv('TAVILY_API_KEY', 'made-up-key')
	replies = [search_module.SearchResults('부산외대', ()), SearchError('used_up', 'nothing is left')]

	def fake(query):
		reply = replies.pop(0)
		if isinstance(reply, SearchError):
			raise reply
		return reply

	monkeypatch.setattr(search_module, 'tavily_search', fake)
	assert wt.register_tools(tools) is True
	(tool,) = tools.functions
	assert tool.name == 'web_search'
	assert asyncio.run(tool.function('부산외대')) == 'No web results for "부산외대".'
	assert asyncio.run(tool.function('부산외대')) == 'Web search failed (used_up): nothing is left'


# Web search (our own SearXNG server, mocked)


@pytest.fixture
def searxng(monkeypatch):
	"""Searches with made-up answers of the server. `sent` holds the form of every request."""
	monkeypatch.setenv('SEARXNG_URL', 'http://searxng.made-up:8080/')
	sent = []

	def search(query, *answers, **options):
		def handler(request):
			assert (request.method, str(request.url)) == ('POST', 'http://searxng.made-up:8080/search'), 'words in an address'
			sent.append(dict(parse_qsl(request.content.decode())))
			return answers[len(sent) - 1]

		return searxng_search(query, client=httpx.Client(transport=httpx.MockTransport(handler)), **options)

	search.sent = sent
	return search


def test_our_own_search_server_gets_the_words_and_returns_the_ten_best_pages(searxng):
	pages = [
		{
			'title': 'マーケティング 新卒\n求める人物像',
			'url': VIEW_URL,
			'content': '応募資格   日本語 N1',
			'engines': ['google cse'],
		},
		{'title': 'No text', 'url': 'https://made-up.example/b', 'content': None},
		*({'title': f'Page {i}', 'url': f'https://made-up.example/{i}'} for i in range(3, 21)),
	]
	answer = httpx.Response(200, json={'results': pages, 'unresponsive_engines': [['duckduckgo web', 'timeout']]})
	results = searxng('  マーケティング   新卒 ', answer, language='ja')
	assert searxng.sent == [
		{
			'q': 'マーケティング 新卒',
			'format': 'json',
			'engines': 'google cse,duckduckgo web',
			'safesearch': '2',
			'language': 'ja',
		}
	]
	assert str(results).splitlines()[:4] == [
		'Web results for "マーケティング 新卒":',
		f'1. マーケティング 新卒 求める人物像 -> {VIEW_URL}',
		'   応募資格 日本語 N1',
		'2. No text -> https://made-up.example/b',
	]
	assert [hit.title for hit in results.hits[2:]] == [f'Page {i}' for i in range(3, 11)]


def test_our_own_search_server_is_asked_again_without_a_language_that_it_refuses(searxng):
	answers = httpx.Response(400, json={'error': 'Invalid value'}), httpx.Response(200, json={'results': [{'url': VIEW_URL}]})
	assert [hit.url for hit in searxng('အလုပ်', *answers, language='Burmese').hits] == [VIEW_URL]
	assert [form.get('language') for form in searxng.sent] == ['Burmese', None]


def test_no_match_is_told_apart_from_a_search_engine_that_refused(searxng):
	assert searxng('인턴', httpx.Response(200, json={'results': [], 'unresponsive_engines': []})).hits == ()
	searxng.sent.clear()
	with pytest.raises(SearchError) as raised:
		searxng('인턴', httpx.Response(200, json={'results': [], 'unresponsive_engines': [['google cse', 'CAPTCHA']]}))
	assert raised.value.kind == 'rate_limited'


@pytest.mark.parametrize(
	('status', 'body', 'kind'),
	[
		(403, '<h1>Forbidden</h1>', 'not_configured'),  # its settings do not allow JSON
		(429, 'Too Many Requests', 'rate_limited'),
		(500, 'Made-up reason.', 'unavailable'),
		(200, '<html>', 'unavailable'),
		(200, {'results': ['not a page']}, 'unavailable'),
	],
)
def test_errors_of_our_own_search_server_have_kinds(searxng, status, body, kind):
	with pytest.raises(SearchError) as raised:
		searxng('계절학기', httpx.Response(status, json=body))
	assert raised.value.kind == kind


@pytest.mark.parametrize(
	('address', 'query', 'kind'),
	[
		('', '계절학기', 'not_configured'),
		('http://made-up:8080', '  ', 'bad_request'),
		('searxng.made-up:8080', '계절학기', 'network'),  # without http://
		('http://[made-up', '계절학기', 'network'),
	],
)
def test_a_missing_or_mistyped_address_of_our_own_search_server_fails_clearly(monkeypatch, address, query, kind):
	monkeypatch.setenv('SEARXNG_URL', address)
	with pytest.raises(SearchError) as raised:
		searxng_search(query)
	assert raised.value.kind == kind


def test_a_search_waits_for_our_own_server_while_it_wakes_up(monkeypatch):
	"""A sleeping server refuses the first requests, and they wake it."""

	class Site(BaseHTTPRequestHandler):
		def do_POST(self):
			self.rfile.read(int(self.headers['Content-Length']))
			body = json.dumps({'results': [{'url': VIEW_URL}]}).encode()
			self.send_response(200)
			self.send_header('Content-Length', str(len(body)))
			self.end_headers()
			self.wfile.write(body)

		def log_message(self, format, *args):
			pass

	connect, refusals = socket.create_connection, [ConnectionRefusedError(), ConnectionRefusedError()]

	def waking(*args, **options):
		if refusals:
			raise refusals.pop()
		return connect(*args, **options)

	monkeypatch.setattr(socket, 'create_connection', waking)
	with HTTPServer(('127.0.0.1', 0), Site) as site:
		monkeypatch.setenv('SEARXNG_URL', f'http://127.0.0.1:{site.server_address[1]}')
		thread = Thread(target=site.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
		thread.start()
		try:
			assert [hit.url for hit in searxng_search('job').hits] == [VIEW_URL] and not refusals
		finally:
			site.shutdown()
			thread.join()


def test_agent_guide_names_only_real_entry_points():
	p = wt.parse_page(fixture('board_list.html'), LIST_URL)
	for name in re.findall(r'\bp\.(\w+)', wt.AGENT_GUIDE):
		assert hasattr(p, name), name
	for name in re.findall(r'\bwt\.(\w+)', wt.AGENT_GUIDE):
		assert hasattr(wt, name), name


def test_read_a_dorm_style_panel_preserves_siblings_and_requires_no_click():
	html = """
	<ul><li><a href="#one" class="selected">공용라운지</a></li><li><a href="#nine">무인택배</a></li></ul>
	<ul><li id="one"><p>휴게실 운영시간</p></li>
	<li id="nine" style="display: none;"><h2>무인택배기</h2><p>위치 C2 – F1층, 휴대폰 인증번호</p>
	<ul><li>48시간 이후 1일 1천원 (최대 2천원)</li></ul></li></ul>
	"""
	p = wt.current_page(lambda _: {'url': VIEW_URL, 'html': html})
	assert [s.label for s in p.panels] == ['공용라운지', '무인택배']
	assert '[1] 무인택배' in str(p)
	detail = p.panel(1, js=lambda _: pytest.fail('should use saved HTML'))
	assert detail.url == VIEW_URL and detail.title.startswith('무인택배')
	assert all(fact in detail.text for fact in ['C2', 'F1', '인증번호', '48시간', '1천원', '2천원'])
	assert '휴게실' not in detail.text and '휴게실' in p.text
	assert not p.panels[1].active and 'display: none' in p.doc.get_element_by_id('nine').get('style')


def test_plain_anchors_ambiguous_targets_and_orphan_hidden_content_are_not_panels():
	html = """
	<a href="#top">Top</a><a href="#two">Two</a><a href="#no">Missing</a>
	<h2 id="top">First</h2><h2 id="two">Second</h2>
	<button role="tab" aria-controls="duplicate">Bad</button>
	<div id="duplicate"></div><div id="duplicate"></div>
	<div id="private" hidden>Template</div>
	"""
	p = wt.parse_page(html, VIEW_URL)
	assert not p.panels and 'p.panels' not in str(p)


def test_structured_panels_support_details_tables_base_urls_and_attachments():
	html = '<base href="https://example.org/files/">' + fixture('panels.html')
	p = wt.parse_page(html, VIEW_URL)
	assert [item.label for item in p.panels] == ['Today', 'Night sessions', 'Weather changes', 'Getting here', 'Entry']
	assert 'red light' not in str(p) and 'east path' not in str(p)
	night = p.panel(1)
	assert night.links[0].file and night.links[0].url == 'https://example.org/files/guide.pdf'
	assert night.images[0].url == 'https://example.org/files/chart.png'
	assert 'red light' in night.text and 'east path' not in night.text
	assert 'east path' in p.panel(3).text
	assert 'Bring a pass' in p.panel(4).text
	with pytest.raises(wt.PageError) as error:
		p.panel(2, js=lambda _: pytest.fail('never click from a static document'))
	assert error.value.kind == 'needs_browser'
	table = wt.parse_page(
		'<details><summary>Times</summary><table><tr><th>Day</th><th>Time</th></tr>'
		'<tr><td>Fri</td><td>Evening</td></tr></table></details>',
		VIEW_URL,
	)
	assert 'Evening' in table.panel(0).text


def test_panel_preview_is_bounded_and_selection_is_by_original_index():
	html = ''.join(f'<details><summary>Office {i}</summary><p>Desk {i}</p></details>' for i in range(105))
	p = wt.parse_page(html, VIEW_URL)
	line = next(s for s in str(p).splitlines() if s.startswith('p.panels'))
	assert len(line) < 1000 and 'Office 104' not in line and 'Office 11' in line
	assert 'Desk 104' in p.panel(104).read()


@pytest.mark.browser
def test_chrome_reads_rendered_content_frames_and_popups(chrome):
	tab, origin = chrome
	tab.goto(f'{origin}/frames.html', ready='!!document.querySelector("#late h2")')
	p = wt.current_page(tab.js)
	assert p.source == 'browser' and p.title == '생활관 안내 | 부산외국어대학교'
	assert '2027학년도 1학기 생활관 입사는 2월 25일부터 27일까지입니다.' in p.text  # written by script after load
	assert 'setTimeout' not in p.html
	same_origin, other_origin = p.frames
	assert same_origin.html is not None and other_origin.html is None
	assert p.frame(0).tables[0].rows == (
		('월', '김치볶음밥', '운영 안 함'),
		('화', '돈까스', '운영 안 함'),
		('수', '휴무 (성탄절 전날 단축 운영)', '휴무 (성탄절 전날 단축 운영)'),
	)
	with pytest.raises(wt.PageError) as raised:
		p.frame(1)
	assert 'iframe_target' in raised.value.detail
	(popup,) = p.overlays
	assert popup.selector == '#popup_notice' and popup.text.startswith('겨울방학 생활관 운영 안내')
	assert set(popup.controls) >= {'오늘 하루 열지 않기', '닫기'}


@pytest.mark.browser
def test_chrome_uses_the_actual_picture_source_in_the_snapshot(chrome):
	tab, origin = chrome
	tab.goto(f'{origin}/notice_cp949.html')
	tab.js("""document.body.innerHTML = '<article><h2>Notice</h2><picture><source srcset="/poster?id=4">'
		+ '<img src="/fallback.png"></picture></article>'""")
	selected = tab.js("document.querySelector('img').decode().then(() => document.querySelector('img').currentSrc)")
	assert selected == f'{origin}/poster?id=4'
	p = wt.current_page(tab.js)
	assert [image.url for image in p.images] == [selected]
	assert tab.js("document.querySelector('img').getAttribute('src')") == '/fallback.png'


@pytest.mark.browser
def test_chrome_reports_the_page_character_set_and_http_status(chrome):
	tab, origin = chrome
	tab.goto(f'{origin}/notice_cp949.html')
	p = wt.current_page(tab.js)
	assert p.charset == 'cp949' and '똠방각하' in p.text and p.status == 200
	assert p.forms[0].url('수강신청').endswith('stx=%BC%F6%B0%AD%BD%C5%C3%BB')

	tab.goto(f'{origin}/no-such-page.html')
	assert wt.current_page(tab.js).status == 404

	tab.goto('about:blank')
	with pytest.raises(wt.PageError) as raised:
		wt.current_page(tab.js)
	assert raised.value.kind == 'empty'


@pytest.mark.browser
def test_fixture_pages_parse_identically_from_chrome_and_from_http(chrome):
	tab, origin = chrome
	tab.goto(f'{origin}/board_list.html')
	in_chrome = wt.current_page(tab.js)
	over_http = wt.parse_page(fixture('board_list.html'), f'{origin}/board_list.html')
	assert in_chrome.tables == over_http.tables
	assert [link.url for link in in_chrome.links] == [link.url for link in over_http.links]
	assert in_chrome.pager.next == over_http.pager.next == f'{origin}/board.php?bo_table=notice_aca&page=2'


@pytest.mark.browser
def test_only_an_explicitly_selected_lazy_panel_can_click_in_the_current_browser_page(chrome):
	tab, origin = chrome
	tab.goto(f'{origin}/panels.html')
	p = wt.current_page(tab.js)
	assert 'Night sessions' in str(p) and 'needs browser' in str(p)
	assert 'red light' not in str(p) and 'east path' not in str(p)
	assert 'red light' in p.panel(1, js=tab.js).text
	with pytest.raises(wt.PageError, match='needs_browser'):
		p.panel(2)
	assert tab.js('clicks') == 0
	assert '17:00' in p.panel(2, js=tab.js).text
	assert '17:00' in p.panel(2, js=tab.js).text  # same snapshot, no second click
	assert tab.js('clicks') == 1
	tab.js('history.replaceState(null, "", "/elsewhere")')
	with pytest.raises(wt.PageError):
		p.panel(2, js=tab.js)
	assert tab.js('clicks') == 1


@pytest.mark.browser
def test_css_only_visibility_on_old_style_switches(chrome):
	tab, origin = chrome
	tab.goto(f'{origin}/panels.html')
	tab.js("""document.body.innerHTML = '<a href="#bright">Light</a><a href="#dark">Dark</a>' +
		'<div id="bright">First mode</div><div class="folded" id="dark">Second mode</div>'""")
	p = wt.current_page(tab.js)
	assert [item.label for item in p.panels] == ['Light', 'Dark']
	assert 'Second mode' not in p.text and 'Second mode' in p.panel(1).text
	assert tab.js("!document.getElementById('dark').hidden")


@pytest.mark.browser
def test_missing_panel_never_clicks_submit_or_ambiguous_controls(chrome):
	tab, origin = chrome
	tab.goto(f'{origin}/panels.html')
	p = wt.current_page(tab.js)
	tab.js("""const button = document.querySelector('[aria-controls="cloud"]'); button.type = 'submit'""")
	with pytest.raises(wt.PageError):
		p.panel(2, js=tab.js)
	tab.js("button.type = 'button'; button.after(button.cloneNode(true))")
	with pytest.raises(wt.PageError):
		p.panel(2, js=tab.js)
	assert tab.js('clicks') == 0
