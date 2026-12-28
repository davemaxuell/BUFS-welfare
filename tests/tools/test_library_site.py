"""app/tools/public_sites/library.py against small recorded answers, trimmed to the fields that matter. The only names are authors'; the
password in them is invented."""

import asyncio
import json
import logging
import traceback
from datetime import datetime, timedelta
from urllib.parse import parse_qs, quote, urlsplit

import pytest

from app.tools.public_sites import library as lib

SITE = lib.SITE
SECRET = 'invented-Xq7'
CHECKED = '확인 2026-12-23 22:20 (한국 시간)'


@pytest.fixture(autouse=True)
def fixed_clock(monkeypatch):
	monkeypatch.setattr(lib, 'clock', lambda: datetime(2026, 12, 23, 22, 20, tzinfo=lib.KST))
	lib._kept.clear()


def ok(data):
	return {'success': True, 'code': 'success.retrieved', 'data': data}


NOTHING = {'success': True, 'code': 'success.noRecord', 'message': '조회된 결과가 없습니다.'}


def rows(*items, **extra):
	return ok({'list': list(items), 'totalCount': len(items), **extra})


class Site:
	"""A fake `get`: the first key that the path starts with answers. It records what was asked."""

	def __init__(self, answers):
		self.answers, self.asked, self.running, self.most = answers, [], 0, 0

	async def __call__(self, url):
		assert url.startswith(lib.API + '/'), url
		path = url.removeprefix(lib.API + '/')
		self.asked.append(path)
		self.running += 1
		self.most = max(self.most, self.running)
		await asyncio.sleep(0)
		self.running -= 1
		for key, answer in self.answers.items():
			if path == key or (key.endswith('*') and path.startswith(key[:-1])):
				return answer if isinstance(answer, bytes) else json.dumps(answer).encode()
		raise AssertionError(f'not asked for in this test: {path}')


def read(site, path):
	return asyncio.run(lib.read(site, path if path.startswith('http') else SITE + path))


def found(*books, total=None, fuzzy=False):
	return ok({'isFuzzy': fuzzy, 'totalCount': len(books) if total is None else total, 'list': list(books)})


def row(number, title, state='대출가능', code='READY', volume='717.6 이832토a'):
	return {
		'id': number,
		'titleStatement': title,
		'author': '이태환',
		'publisher': '한글파크',
		'publishYear': '2020',
		'dateReceived': '2026-12-01',
		'branchVolumes': [{'volume': volume, 'cState': state, 'cStateCode': code}],
	}


def copy(code, name, room='제2주제자료실(4층)', due=None, holds=0, preserved=False, assigned=False, call='717.6 이832토a'):
	return {
		'location': {'name': room, 'isPreserved': preserved, 'isAssignedLecture': assigned},
		'callNo': call,
		'circulationState': None if code is None else {'code': code, 'name': name},
		'itemState': {'code': 'ON_SHELF', 'name': '배가완료'},
		'dueDate': due,
		'holdCount': holds,
	}


def held(*copies):
	return ok({'1': list(copies)})


def search_site(words, printed, online=NOTHING, items=None):
	term = quote(f'k|a|{words}', safe='')
	return Site(
		{
			f'collections/2/search?ALL={term}&facet=false&max=20&offset=0': printed,
			f'collections/7/search?ALL={term}&facet=false&max=5&offset=0': online,
			**(items or {}),
		}
	)


def test_exact_search():
	ebook = row(9, '토픽Ⅰ[전자자료]', state='온라인 이용가능', code=None)
	site = search_site(
		'토픽',
		found(row(1, '토픽 합격 레시피'), row(2, '토픽 쓰기'), total=146),
		found(ebook),
		{
			'biblios/1/items': held(
				copy('CHARGE', '대출중', due='2027-01-04 00:00:00', holds=1),
				copy('READY', '대출가능', room='제1주제자료실(3층)'),
			),
			'biblios/2/items': held(copy('CHARGE', '대출중', due='2027-01-04 00:00:00')),
		},
	)
	page = read(site, lib.results_url('토픽'))
	summary, first, second, online, request = page.entries
	assert '인쇄본 146건' in summary.text and '2권 중 지금 대출할 수 있는 책은 1권' in summary.text
	assert '처음 2건만' in summary.text and summary.text.endswith(CHECKED)
	assert first.url == f'{SITE}/search/biblio-details/1'
	assert first.text.splitlines() == [
		'토픽 합격 레시피 / 이태환 / 한글파크 / 2020',
		'- 대출가능 · 제1주제자료실(3층) · 청구기호 717.6 이832토a · 예약 0건',
		'- 대출중 · 반납 예정일 2027-01-04 · 제2주제자료실(4층) · 청구기호 717.6 이832토a · 예약 1건',
		CHECKED,
	]
	assert '대출중' in second.text
	assert '전자책 · 온라인 이용가능' in online.text
	assert request.url == lib.request_url('토픽') and '신청' in request.text


def test_at_most_four_copies_and_four_requests_at_once():
	books = [row(n, f'책{n}') for n in range(1, 13)]
	items = {f'biblios/{n}/items': held(*[copy('CHARGE', '대출중')] * 5, copy('READY', '대출가능')) for n in range(1, 13)}
	site = search_site('책', found(*books), items=items)
	page = read(site, lib.results_url('책'))
	lines = page.entries[1].text.splitlines()
	assert lines[1].startswith('- 대출가능') and lines[5] == '- 그 밖에 2부' and len(lines) == 7
	assert site.most == 4


def test_inexact_search_gives_no_total():
	site = search_site(
		'토픾',
		found(row(1, '토픽'), total=4943, fuzzy=True),
		found(row(9, '토플'), fuzzy=True),
		{'biblios/1/items': held(copy('READY', '대출가능'))},
	)
	page = read(site, lib.results_url('토픾'))
	assert '정확히 일치하는 자료는 없습니다' in page.entries[0].text
	assert '4943' not in ''.join(e.text for e in page.entries)
	assert '비슷한 전자책' in page.entries[2].text


def test_empty_search_is_a_fact_and_offers_the_request_form():
	page = read(search_site('없는 책', NOTHING), lib.results_url('없는 책'))
	summary, request = page.entries
	assert summary.text == f'도서관 목록에 "없는 책"에 해당하는 도서가 없습니다.\n{CHECKED}'
	assert request.url == f'{SITE}/mylibrary/acq/write?title=%EC%97%86%EB%8A%94%20%EC%B1%85&author=&isbn='


def test_vietnamese_words_round_trip():
	words = 'Tiếng Việt & văn hóa?'
	url = lib.results_url(words)
	assert lib.reads(url) and parse_qs(urlsplit(url).query)['ALL'] == [f'k|a|{words}']
	site = search_site(words, NOTHING)
	assert words in read(site, url).entries[0].text


@pytest.mark.parametrize(
	'state, expected',
	[
		(copy('CHARGE', '대출중', due='2026-09-11 00:00:00'), '지남(연체), 언제 반납될지 알 수 없음'),
		(copy('CHARGE', '대출중', due='2026-12-23 00:00:00'), '대출중 · 반납 예정일 2026-12-23 ·'),
		(
			copy('NOT_AVAILABLE', '대출불가', preserved=True, room='보존서고(B1)-H'),
			'보존서고(폐가) 자료, 2층 데스크(글로컬자료실)',
		),
		(copy('FCL_ON_SHELF', '희망도서선반'), '신청한 사람을 위해 보관 중, 데스크에 문의'),
		(copy('HOLD_ON_SHELF', '예약선반'), '예약한 사람을 기다리는 중'),
		(copy('NOT_AVAILABLE', '대출불가', assigned=True, room='지정도서(2층)'), '실내에서만 열람'),
		(copy('READY', '대출가능', assigned=True), '지정도서 · 실내에서만 열람'),
		(copy(None, None, room='전자자료(e-Book)'), '- 온라인 이용가능 ·'),
		(copy(None, None), '대출 상태 표시 없음'),
	],
)
def test_one_book_states(state, expected):
	site = Site(
		{
			'biblios/7': rows({'titleStatement': '절창', 'author': '구병모', 'publication': '파주 : 문학동네,  2025'}, {}),
			'biblios/7/items': held(state),
		}
	)
	(entry,) = read(site, '/search/biblio-details/7').entries
	assert entry.text.startswith('절창 / 구병모 / 파주 : 문학동네, 2025\n')
	assert expected in entry.text and '배가완료' not in entry.text and entry.text.endswith(CHECKED)


@pytest.mark.parametrize(
	'answer',
	[
		{'success': False, 'code': 'error.idNotFound'},
		{'success': True, 'code': 'success.retrieved'},
		ok({'1': [{'location': {}}]}),
		b'<html>Please enable JavaScript</html>',
	],
)
def test_failures_and_strange_shapes_are_unreadable(answer):
	site = Site({'biblios/7': rows({'titleStatement': '절창'}), 'biblios/7/items': answer})
	with pytest.raises(lib.Unreadable):
		read(site, '/search/biblio-details/7')


def test_a_copy_without_a_state_field_is_not_an_ebook():
	bad = copy('READY', '대출가능')
	del bad['circulationState']
	site = Site({'biblios/7': rows({'titleStatement': '절창'}), 'biblios/7/items': held(bad)})
	with pytest.raises(lib.Unreadable):
		read(site, '/search/biblio-details/7')


@pytest.mark.parametrize(
	'word', ['password', 'PassWd', 'PW', '비밀번호', '패스워드', '암호', 'P<b>W</b>', '&#48708;&#48128;&#48264;&#54840;']
)
@pytest.mark.parametrize('kind, number', [('webdb', 1), ('ebook', 2), ('ejournal', 3), ('elearning', 6)])
def test_a_service_that_mentions_a_password_keeps_only_its_name(kind, number, word):
	services = rows(
		{'name': 'Value Search', 'isTrial': False, 'url': f'{SITE}/er-sso?vendor=v', 'description': f'ID: lib {word}: {SECRET}'},
		{'name': '해커스<span></span>', 'isTrial': True, 'url': 'x', 'description': '어학 강좌<br/>\n- PC에서 이용'},
	)
	page = read(Site({f'er-sources?erSourceTypeId={number}': services}), f'/search/{kind}')
	shut, open_ = page.entries
	assert SECRET not in repr(page) and shut.text == f'Value Search\n{lib.CLOSED}\n{CHECKED}'
	assert open_.text == f'해커스 (트라이얼)\n어학 강좌 - PC에서 이용\n{CHECKED}'
	assert shut.url == open_.url == f'{SITE}/search/{kind}' and 'er-sso' not in repr(page)


def test_a_refused_answer_is_not_quoted_in_the_error_or_the_log(caplog):
	bad = rows({'name': None, 'description': f'PW {SECRET}'})
	with caplog.at_level(logging.DEBUG), pytest.raises(lib.Unreadable) as error:
		read(Site({'er-sources?erSourceTypeId=1': bad}), '/search/webdb')
	assert error.value.__context__ is None and error.value.__cause__ is None
	assert SECRET not in ''.join(traceback.format_exception(error.value)) + caplog.text


def post(title='공지', content='<p>본문</p>', patron=None, private=False, files=()):
	return ok(
		{
			'title': title,
			'content': content,
			'patron': patron,
			'isPrivate': private,
			'dateCreated': '2026-12-21 17:10:59',
			'attachments': [{'logicalName': name} for name in files],
		}
	)


def listed(number, title, private=False):
	return {'id': number, 'title': title, 'dateCreated': '2026-12-21 17:10:59', 'isPrivate': private}


def test_faq_answers_every_question_but_keeps_passwords_out():
	site = Site(
		{
			'bulletin-boards/5/bulletins?offset=0&max=50': rows(listed(176, '보존서고?'), listed(161, '아이디를 잊었어요')),
			'bulletins/176': post('보존서고?', '<p>2층 데스크에 문의</p>'),
			'bulletins/161': post('아이디를 잊었어요', f'<p>비밀번호는 {SECRET}</p>'),
		}
	)
	page = read(site, '/library-guide/bulletins/faq')
	assert [e.text for e in page.entries] == ['Q. 보존서고?\nA. 2층 데스크에 문의', f'Q. 아이디를 잊었어요\n{lib.CLOSED}']
	assert SECRET not in repr(page)


def test_notice_list_and_one_notice():
	site = Site(
		{
			'bulletin-boards/23/bulletins?offset=0&max=40': rows(listed(5506, '캐럴 신청'), listed(5, '숨김', private=True)),
			'bulletins/5506': post('캐럴 신청', '<p><img src="/pyxis-api/attachments/a.png">28일까지</p>', files=['안내.hwp']),
		}
	)
	(only,) = read(site, '/library-guide/bulletins/notice').entries
	assert only.text == '2026-12-21 캐럴 신청' and only.url == f'{SITE}/library-guide/bulletins/notice/5506'
	page = read(site, only.url)
	assert page.entries[0].text == '캐럴 신청\n게시일 2026-12-21\n첨부파일: 안내.hwp'
	assert f'<img src="{SITE}/pyxis-api/attachments/a.png">' in page.html


@pytest.mark.parametrize(
	'answer',
	[
		post(patron={'name': SECRET}),
		post(private=True),
		{'success': False, 'code': 'error.idNotFound'},
		{'success': False, 'code': 'warning.bulletin.privateBulletin'},
		NOTHING,
		ok({'title': 't', 'content': 'c', 'isPrivate': False, 'dateCreated': '2026-12-21 00:00:00', 'attachments': []}),
	],
)
def test_a_post_that_is_not_a_public_notice_is_unreadable(answer):
	with pytest.raises(lib.Unreadable) as error:
		read(Site({'bulletins/1': answer}), '/library-guide/bulletins/notice/1')
	assert SECRET not in ''.join(traceback.format_exception(error.value))


def test_a_guide_resolves_addresses_and_drops_sign_on_links():
	markup = '<img src="./assets/a.png"><a href="er-sso?vendor=x">바로가기</a><a href="#top">위</a>'
	page = read(Site({'static-pages/COPYKILLER': ok(markup)}), '/research/copykiller')
	assert page.html == f'<img src="{SITE}/assets/a.png"><a>바로가기</a><a href="#top">위</a>'
	assert page.title == '연구윤리/표절예방' and not page.entries


def test_a_guide_with_tabs_shows_them_all():
	site = Site(
		{
			'static-pages/SEAT-RESERVATION-GUIDE': ok('<p>좌석</p>'),
			'static-pages/LOUNGE': ok('<p>휴게실</p>'),
			'static-pages/INTERNETZONE': NOTHING,
		}
	)
	page = read(site, '/library-services/seat/guide?tabIndex=1')
	assert page.html == '<h2>열람실 좌석</h2><p>좌석</p>\n<h2>도서관휴게실</h2><p>휴게실</p>'


def test_every_guide_address_is_read():
	for path in [*lib.GUIDES, 'research/dds/guide', 'research/ill/guide']:
		assert lib.reads(f'{SITE}/{path}'), path
	assert not lib.reads(f'{SITE}/research/thesis/guide')
	with pytest.raises(lib.Unreadable):
		read(Site({'static-pages/dds': NOTHING}), '/research/dds/guide')


def test_course_reserves_by_major():
	site = Site(
		{
			'special-collections/10': ok({'c8n': [{'id': 148, 'name': 'Global Studies', 'summary': '2026-2학기'}]}),
			'collections/1/search?sc=148&facet=false&max=50&offset=0': found(row(1, '국제학 입문')),
		}
	)
	(entry,) = read(site, '/research/collections/class-top').entries
	assert entry.label == 'Global Studies' and '국제학 입문 / 이태환' in entry.text
	assert '과목명과 교수명이 없습니다' in entry.text


def test_new_and_popular_books():
	span = quote('[2026-11-23 TO 2026-12-23]', safe='')
	new = f'collections/2/search?DATE_RECEIVED={span}&sort=date_received&order=desc&facet=false&max=20&offset=0'
	page = read(Site({new: found(row(1, '새 책'), total=130)}), '/search/new-arrival-collections')
	assert '130건 중 최신 1건' in page.entries[0].text
	assert '입수일 2026-12-01\n- 대출가능 · 청구기호' in page.entries[1].text and page.entries[1].text.endswith(CHECKED)
	popular = 'biblio-type-popular-charged-books?max=20&biblioType=1&fromDateReceived=202610&toDateReceived=202612'
	loaned = rows({'id': 3, 'titleStatement': '절창', 'author': '구병모', 'chargeCnt': 12})
	(entry,) = read(Site({popular: loaned}), '/search/popular-charged-books').entries
	assert '1위 · 대출 12회' in entry.text and entry.text.endswith(CHECKED)


def test_free_seats_are_the_librarys_own_count():
	room = {'name': '(2F)글로컬자료실', 'seats': {'total': 241, 'occupied': 1, 'available': 240, 'unavailable': 8}}
	(entry,) = read(Site({'seat-rooms?smufMethodCode=PC&branchId=1': rows(room)}), '/library-services/seat').entries
	assert '도서관 자체 집계로 빈 좌석 240석' in entry.text and entry.text.endswith(CHECKED)


@pytest.mark.parametrize(
	'url',
	[
		f'{SITE}/mylibrary/charge',
		f'{SITE}/mylibrary/acq/write?title=a',
		f'{SITE}/er-sso?vendor=hackers',
		f'{SITE}/proxy-link?url=http://www.dbpia.co.kr',
		f'{SITE}/sso/token',
		f'{SITE}/login',
		'https://www.bufs.ac.kr/search/webdb',
		'https://library.bufs.ac.kr.example.com/search/webdb',
		'http://library.bufs.ac.kr/search/webdb',
		'https://someone@library.bufs.ac.kr/search/webdb',
		'https://library.bufs.ac.kr:8443/search/webdb',
		'https://library.bufs.ac.kr:443/search/webdb',
		f'{SITE}/search/collections',
		f'{SITE}/search/collections?ALL=',
		f'{SITE}/search/collections?ALL=k%7Ca%7C',
		f'{SITE}/search/biblio-details/0',
		f'{SITE}/search/biblio-details/1/items',
		'https://[bad',
	],
)
def test_reads_refuses(url):
	assert not lib.reads(url)
	with pytest.raises(lib.Unreadable):
		asyncio.run(lib.read(Site({}), url))


def test_the_same_search_within_five_minutes_asks_the_library_once(monkeypatch):
	now = datetime(2026, 12, 23, 22, 20, tzinfo=lib.KST)
	monkeypatch.setattr(lib, 'clock', lambda: now)
	site = search_site('토픽', found(row(1, '책')), items={'biblios/1/items': held(copy('READY', '대출가능'))})
	first = read(site, lib.results_url('토픽'))
	asked = len(site.asked)
	now += timedelta(minutes=5)
	assert read(site, lib.results_url('토픽')) is first and len(site.asked) == asked
	now += timedelta(seconds=1)
	again = read(site, lib.results_url('토픽'))
	assert len(site.asked) == 2 * asked and '22:25' in again.entries[0].text


def test_only_the_first_books_are_looked_up_one_by_one():
	books = [row(i, f'책 {i}', volume=f'V{i}') for i in range(1, 21)]
	site = search_site('토픽', found(*books), items={'biblios/*': held(copy('READY', '대출가능'))})
	page = read(site, lib.results_url('토픽'))
	assert len(site.asked) == 2 + lib.LOOKED_UP and '지금 대출할 수 있는 책은 20권' in page.entries[0].text
	assert '4층' in page.entries[10].text and '4층' not in page.entries[11].text
	assert '- 대출가능 · 청구기호 V11' in page.entries[11].text and '책 페이지에' in page.entries[11].text


def test_one_book_that_cannot_be_read_does_not_cost_the_others():
	books = [row(1, '읽히는 책'), row(2, '막힌 책', '대출가능', volume='A 1')]
	answers = {'biblios/1/items': held(copy('READY', '대출가능')), 'biblios/2/items': b'<html>'}
	page = read(search_site('토픽', found(*books), items=answers), lib.results_url('토픽'))
	summary, first, second, *_ = [entry.text for entry in page.entries]
	assert '아래 2권 중 지금 대출할 수 있는 책은 2권' in summary and '제2주제자료실(4층)' in first
	assert '대출가능 · 청구기호 A 1' in second and '확인하지 않았습니다' in second and '4층' not in second
