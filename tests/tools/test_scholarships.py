"""app/tools/public_sites/scholarships.py through Library.open, against a made-up file in the form of the real one.

Every organisation, scholarship and condition is invented.
"""

import asyncio
import csv
import functools
import io
import json
import socket
from datetime import datetime, timedelta

import httpx
import pytest

from app.core.clock import KST
from app.core.saved_files import replace_file
from app.tools.public_sites import scholarships
from app.tools.public_sites.sources import LISTED, MAX_SHARES, SHARE_CHARS, Library, SourceError, for_browser
from tests.support.background import run_until

NOW = datetime(2031, 3, 10, 9, tzinfo=KST)
NEWEST = '/tcs/dss/selectFileDataDownload.do'
FILE = '/cmm/cmm/fileDownload.do'
SPOKEN = (
	'성적기준',
	'소득기준',
	'지원내역',
	'특정자격',
	'지역거주여부',
	'선발방법',
	'선발인원',
	'자격제한',
	'추천필요여부',
	'제출서류',
)
HEADINGS = (
	*('번호', '운영기관명', '상품명', '운영기관구분', '상품구분', '학자금유형구분', '대학구분', '학년구분', '학과구분'),
	*(f'{heading} 상세내용' for heading in SPOKEN),
	*('홈페이지 주소', '모집시작일', '모집종료일'),
)


@pytest.fixture(autouse=True)
def world(monkeypatch):
	def resolve(host, port, *args, **kwargs):
		return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.40', port or 443))]

	monkeypatch.setattr(socket, 'getaddrinfo', resolve)
	monkeypatch.setattr(scholarships, 'seoul_now', lambda: NOW)
	monkeypatch.setattr(scholarships, '_kept', None)


def run(test):
	@functools.wraps(test)
	def wrapper(*args, **kwargs):
		asyncio.run(test(*args, **kwargs))

	return wrapper


def line(organisation: str, closes: str = '2031-03-20', *, name: str = '장학생', opens: str = '2031-03-01', **said: str) -> dict:
	"""One scholarship. What is not given is written as the file writes it: there is no such condition."""
	row = dict.fromkeys(HEADINGS, '해당없음') | {'운영기관명': organisation, '상품명': name, '상품구분': '장학금'}
	row |= {'모집시작일': opens, '모집종료일': closes}
	return row | {f'{heading} 상세내용' if heading in SPOKEN else heading: text for heading, text in said.items()}


def table(*rows: dict, headings: tuple[str, ...] = HEADINGS) -> bytes:
	out = io.StringIO()
	writer = csv.DictWriter(out, headings, extrasaction='ignore')
	writer.writeheader()
	writer.writerows(rows)
	return out.getvalue().encode('cp949')


class Portal:
	"""The made-up data portal. It knows its two addresses only, so a request to any other place fails the test."""

	def __init__(self, *rows: dict, **changed) -> None:
		self.file: bytes | httpx.Response = table(*rows)
		self.number = 'FILE_1'
		self.about: object = None
		self.day = '20310305'
		self.__dict__.update(changed)
		self.asked: list[str] = []
		self.library = Library(transport=httpx.MockTransport(self.answer))

	def answer(self, request: httpx.Request) -> httpx.Response:
		assert request.method == 'GET' and request.headers['host'] == 'www.data.go.kr'
		self.asked.append(request.url.path)
		if request.url.path == NEWEST:
			assert request.url.params['publicDataPk'] == '15028252'
			named = {'atchFileId': self.number, 'fileDataRegistVO': {'dataNm': f'지어낸 목록(대학생)_{self.day}'}}
			body = self.about or json.dumps(named).encode()
		else:
			assert request.url.path == FILE and request.url.params['atchFileId'] == self.number
			body = self.file
		return body if isinstance(body, httpx.Response) else httpx.Response(200, content=body)

	async def open(self, words: str = ''):
		return await self.library.open(scholarships.results_url(words))


def listed(shares) -> list[str]:
	"""The scholarships of a list, without the part about the list as a whole."""
	assert all(share.is_list for share in shares)
	return [f'{part.label} | {part.text}' for share in shares for part in share.parts[1:]]


def later(monkeypatch, **passed: float) -> None:
	monkeypatch.setattr(scholarships, 'seoul_now', lambda: NOW + timedelta(**passed))


@run
async def test_the_list_holds_what_is_open_or_to_come_and_the_next_deadline_comes_first():
	portal = Portal(
		line('바다장학회', '2031-04-02', opens='2031-03-20'),
		line('어제장학회', '2031-03-09'),
		line('오늘장학회', '2031-03-10'),
		line('모레장학회', '2031-03-12'),
	)
	(source,) = await portal.open()
	assert listed([source]) == [
		'오늘장학회 · 장학생 | 접수 2031-03-01 ~ 2031-03-10 (접수 중)',
		'모레장학회 · 장학생 | 접수 2031-03-01 ~ 2031-03-12 (접수 중)',
		'바다장학회 · 장학생 | 접수 2031-03-20 ~ 2031-04-02 (접수 전)',
	]
	assert '2031-03-10 이후에 마감하는 장학금 3건' in source.parts[0].text
	assert source.title == '교외 장학금 목록 (한국장학재단, 2031-03-05 기준)' and source.url == scholarships.results_url()


@run
async def test_a_list_says_from_which_day_it_is_what_it_misses_and_where_newer_ones_are():
	(source,) = await Portal(line('바다장학회')).open()
	(late, _) = source.unseen
	assert 'announced after 2031-03-05' in late and late.endswith(f'The student can look at {scholarships.results_url()}')
	assert '빠진 장학금이 많습니다' in source.parts[0].text


@run
async def test_an_entry_gives_every_condition_that_decides_and_leaves_the_rest_to_its_link():
	portal = Portal(
		line(
			'바다장학회',
			지원내역='○ 300만원',
			학년구분='대학2학기대학3학기대학4학기대학신입생',
			학과구분='인문계열사회계열',
			성적기준='○ 평점 3.0/4.5 이상',
			소득기준='제한없음※ 자세한 사항은 첨부파일 또는 홈페이지 참고',
			특정자격='○ 재학생○ 봉사 30시간 이상※ 자세한 사항은 첨부파일 또는 홈페이지 참고',
			지역거주여부='※ 기관확인필요',
			자격제한='○ 휴학생○ 외국인',
			추천필요여부='○ 지도교수 추천',
			제출서류='○ 신청서',
		)
	)
	(source,) = await portal.open()
	assert listed([source]) == [
		'바다장학회 · 장학생 | 접수 2031-03-01 ~ 2031-03-20 (접수 중) | 지원: 300만원 | 학년: 신입생·2~4학기 | '
		'학과: 인문계열·사회계열 | 성적: 평점 3.0/4.5 이상 | 자격: 재학생 ○ 봉사 30시간 이상 | 지역: ※ 기관확인필요 | '
		'추천: 지도교수 추천 | 자격제한: 휴학생 ○ 외국인'
	]
	assert source.unseen[-1].startswith('the documents and how they choose: the link')


@pytest.mark.parametrize(
	'text',
	[
		'※ 자세한 사항은 첨부파일 또는 홈페이지 참고',
		'○ ※ 자세한 사항은 공고문 참조',
		'※자세한 사항은 첨부파일 또는 홈페이지 참고',
	],
)
@run
async def test_a_condition_that_only_points_to_the_notice_is_not_taken_for_none(text):
	(source,) = await Portal(line('바다장학회', 소득기준=text)).open()
	assert listed([source])[0].endswith(' (접수 중) | 소득: 공고 참고') and '"공고 참고"는' in source.parts[0].text


@pytest.mark.parametrize(
	'heading, text, shown',
	[
		('대학구분', '4년제(5~6년제포함)전문대(2~3년제)전문대학원', '대학: 4년제·전문대·전문대학원'),
		('학년구분', '대학5학기', '학년: 5학기'),
		('학년구분', '대학2학기대학4학기', '학년: 2학기·4학기'),
		('학년구분', '대학2학기대학3학기대학8학기이상', '학년: 2학기·3학기·8학기이상'),
		('학년구분', '대학7학기대학8학기이상석사신입생(1학기)', '학년: 석사신입생·7~8학기이상'),
		('학년구분', '대학2학기대학신입생연령제한제한없음', '학년: 제한없음·연령제한'),
		('학년구분', '대학2학기대학신입생제한없음', ''),
		('학과구분', '공학계열인문계열제한없음', ''),
		('학과구분', '공학계열인문계열제한없음특정학과', '학과: 제한없음·특정학과'),
		('대학구분', '4년제(5~6년제포함)특정대학제한없음', '대학: 제한없음·특정대학'),
		('대학구분', '4년제(5~6년제포함)새로운대학', '대학: 4년제(5~6년제포함)새로운대학'),
	],
)
@run
async def test_choices_that_the_file_writes_without_a_space_are_told_apart(heading, text, shown):
	(said,) = listed(await Portal(line('바다장학회', **{heading: text})).open())
	assert said.partition(' (접수 중)')[2] == (f' | {shown}' if shown else '')


@run
async def test_a_listed_scholarship_is_followed_to_everything_that_the_file_says_about_it():
	portal = Portal(
		line(
			'(재)바다장학회',
			name='새싹장학금',
			자격제한='○ 휴학생○ 외국인',
			제출서류='○ 신청서',
			**{'홈페이지 주소': 'http://sea.test/a'},
		),
		line('(재)바다장학회', '2031-03-15', name='꿈장학금', **{'홈페이지 주소': 'www.sea.test'}),
		line('산장학회'),
	)
	(overview,) = await portal.open()
	(sea, hill) = overview.links
	assert (sea.label, hill.label) == ('(재)바다장학회', '산장학회')
	assert [part.url for part in overview.parts] == [overview.url, sea.url, sea.url, hill.url], (
		'a fact leads to its own scholarship'
	)
	(source,) = await portal.library.open(sea.url, sea.label)
	assert [part.label for part in source.parts] == ['(재)바다장학회 · 꿈장학금', '(재)바다장학회 · 새싹장학금']
	said = source.parts[1].text
	assert '접수 2031-03-01 ~ 2031-03-20 (접수 중)' in said and '성적기준: 해당없음' in said
	assert '자격제한: ○ 휴학생 ○ 외국인' in said and '제출서류: ○ 신청서' in said
	assert source.url == sea.url == scholarships.results_url('(재)바다장학회')
	assert [link.url for link in source.links] == ['http://sea.test/a'], 'an address without http is text, no link'
	assert 'changes after 2031-03-05' in source.unseen[0]
	assert portal.asked == [NEWEST, FILE], 'the second page comes from the same file'


@pytest.mark.parametrize(
	'address, shown',
	[
		('http://sea.test/board.phpid=3&page=1', 'http://sea.test/'),
		('http://sea.test/board.php?id=3', 'http://sea.test/board.php?id=3'),
		('http://sea.test/notice/3', 'http://sea.test/notice/3'),
	],
)
@run
async def test_a_homepage_that_lost_its_question_mark_leads_to_the_start_page_of_its_site(address, shown):
	"""The files of today have none at all, so such an address would only show an error."""
	(source,) = await Portal(line('바다장학회', **{'홈페이지 주소': address})).open('바다장학회')
	assert [link.url for link in source.links] == [shown] and f'홈페이지 주소: {shown}' in source.parts[0].text.splitlines()


@run
async def test_the_readers_of_a_long_list_share_it_evenly_and_each_gets_the_links_of_its_own_entries():
	rows = [line(f'{i:03}장학회', 특정자격='○ ' + '가' * 250) for i in range(149)]
	shares = await Portal(*rows).open()
	assert [(share.share, len(share.parts)) for share in shares] == [((1, 3), 51), ((2, 3), 51), ((3, 3), 50)]
	for share in shares:
		assert share.parts[0].text.startswith('한국장학재단 학자금지원정보 2031-03-05 기준')
		assert [link.url for link in share.links] == [part.url for part in share.parts[1:]]
		assert [link.label for link in share.links] == [said.partition(' · ')[0] for said in listed([share])]
	assert [said[:6] for said in listed(shares)] == [f'{i:03}장학회' for i in range(149)]
	assert 'too long' not in ' '.join(shares[0].unseen)


@pytest.mark.parametrize('entries, shares', [(LISTED, [LISTED]), (LISTED + 1, [8, 8]), (47, [16, 16, 15])])
@run
async def test_a_reader_gets_no_more_entries_than_it_has_time_for_while_others_are_free(entries, shares):
	opened = await Portal(*(line(f'{i:03}장학회') for i in range(entries))).open()
	assert [len(share.parts) - 1 for share in opened] == shares


@run
async def test_what_the_readers_of_a_list_cannot_take_is_named():
	rows = [line(f'{i:03}장학회', 특정자격='○ ' + '가' * 900) for i in range(90)]
	shares = await Portal(*rows).open()
	shown = listed(shares)
	assert len(shares) == MAX_SHARES and len(shown) < 90
	assert all(
		sum(len(part.label) + len(part.text) for part in share.parts) <= SHARE_CHARS + len(share.title) for share in shares
	)
	assert f'the last {90 - len(shown)} entries of the list: it is too long' in shares[0].unseen


@run
async def test_a_day_without_an_open_scholarship_is_said_and_no_failure():
	(source,) = await Portal(line('어제장학회', '2031-03-09')).open()
	assert '2031-03-10 이후에 마감하는 장학금 0건' in source.parts[0].text and not source.links


@run
async def test_a_closed_scholarship_is_found_by_its_name_with_its_last_dates():
	portal = Portal(
		line('바다장학회', '2030-03-20', name='봄장학금', opens='2030-03-01'),
		line('바다장학회', '2030-09-20', name='가을장학금', opens='2030-09-01'),
		line('바다장학회', '2031-04-20', name='여름장학금'),
		line('산장학회', '2031-03-11', name='바다장학회 추천'),
	)
	(source,) = await portal.open('바다장학회')
	assert [part.label.partition(' · ')[2] for part in source.parts] == [
		'바다장학회 추천',
		'여름장학금',
		'가을장학금',
		'봄장학금',
	]
	assert '접수 2030-03-01 ~ 2030-03-20 (마감)' in source.parts[-1].text


@run
async def test_a_name_with_very_many_scholarships_shows_the_nearest_and_counts_the_others():
	portal = Portal(*(line('바다장학회', f'2031-04-{day:02}', name=f'{day}호') for day in range(1, 26)))
	shares = await portal.open('바다장학회')
	assert [part.label for share in shares for part in share.parts] == [f'바다장학회 · {day}호' for day in range(1, 21)]
	assert '5 more scholarships with this name' in shares[0].unseen


@run
async def test_a_name_that_is_not_on_the_list_is_said():
	(source,) = await Portal(line('바다장학회')).open('없는장학회')
	assert source.parts[0].text == '2031-03-05 기준 목록에 이름이 "없는장학회"인 장학금이 없습니다.'
	assert 'announced after 2031-03-05' in source.unseen[0]


@run
async def test_the_file_is_loaded_again_only_when_there_is_a_newer_one(monkeypatch):
	portal = Portal(line('바다장학회'))
	await portal.open()
	later(monkeypatch, hours=11)
	await portal.open()
	assert portal.asked == [NEWEST, FILE]
	for hours in (13, 14):
		later(monkeypatch, hours=hours)
		await portal.open()
		assert portal.asked == [NEWEST, FILE, NEWEST], 'the same file is not loaded twice, and not asked for at every question'
	portal.number, portal.day, portal.file = 'FILE_2', '20310311', table(line('새장학회'))
	later(monkeypatch, hours=26)
	(source,) = await portal.open()
	assert portal.asked[3:] == [NEWEST, FILE] and '2031-03-11 기준' in source.title
	assert [said.partition(' · ')[0] for said in listed([source])] == ['새장학회']


@run
async def test_what_closes_overnight_leaves_a_list_that_was_loaded_the_day_before(monkeypatch):
	portal = Portal(line('오늘장학회', '2031-03-10'), line('모레장학회', '2031-03-12'))
	later(monkeypatch, hours=14)
	assert len(listed(await portal.open())) == 2
	later(monkeypatch, hours=15)  # midnight
	(source,) = await portal.open()
	assert [said.partition(' · ')[0] for said in listed([source])] == ['모레장학회']
	assert '(마감)' in (await portal.open('오늘장학회'))[0].parts[0].text
	assert portal.asked == [NEWEST, FILE], 'only the day has changed'


@pytest.mark.parametrize('answer', [httpx.Response(500), b'<html>maintenance</html>'])
@run
async def test_an_older_file_stays_while_the_portal_fails_and_is_not_asked_for_every_question(monkeypatch, caplog, answer):
	portal = Portal(line('바다장학회'))
	await portal.open()
	portal.about = answer
	for hours, requests in ((13, 3), (13.5, 3), (14.5, 4)):
		later(monkeypatch, hours=hours)
		(source,) = await portal.open()
		assert listed([source]) and len(portal.asked) == requests
	assert len(caplog.messages) == 2 and 'could not be renewed' in caplog.text


async def start(monkeypatch, portal, file, ready):
	"""The server starts and runs until `ready()`."""
	monkeypatch.setattr(scholarships, '_kept', None)
	await run_until(ready, scholarships.keep(portal.library.markup, file))


def at_hand():
	return scholarships._kept


@run
async def test_a_restart_keeps_the_list_even_if_the_portal_fails_from_then_on(monkeypatch, tmp_path):
	file = tmp_path / 'public_sites' / 'scholarships.json'
	portal = Portal(line('바다장학회'), line('산장학회', '봄'))
	await start(monkeypatch, portal, file, file.exists)
	before = await portal.open()
	assert len(listed(before)) == 1 and any('could not be read' in note for note in before[0].unseen)
	portal.about = httpx.Response(500)
	await start(monkeypatch, portal, file, at_hand)
	assert await portal.open() == before
	assert portal.asked.count(FILE) == 1


@run
async def test_no_question_waits_for_the_portal_while_the_server_looks_for_newer_files(monkeypatch, tmp_path):
	file = tmp_path / 'scholarships.json'
	portal = Portal(line('바다장학회'))
	await start(monkeypatch, portal, file, file.exists)
	asked = list(portal.asked)
	assert listed(await portal.open()) and portal.asked == asked == [NEWEST, FILE]
	portal.number, portal.file = 'FILE_2', table(line('새장학회'))
	first = file.read_bytes()
	await start(monkeypatch, portal, file, lambda: file.read_bytes() != first)
	assert listed(await portal.open())[0].startswith('새장학회') and portal.asked == [NEWEST, FILE] * 2
	portal.about = httpx.Response(500)
	await start(monkeypatch, portal, file, at_hand)
	assert listed(await portal.open())[0].startswith('새장학회'), 'the newer file was saved'


@run
async def test_the_server_looks_twice_a_day_and_every_hour_after_a_failure(monkeypatch, tmp_path):
	portal, passed, pauses, saves = Portal(line('바다장학회')), [timedelta()], [], []
	portal.about = httpx.Response(500)
	monkeypatch.setattr(scholarships, 'seoul_now', lambda: NOW + passed[0])
	monkeypatch.setattr(scholarships, 'replace_file', lambda *args: saves.append(replace_file(*args)))

	async def sleep(seconds):
		pauses.append(seconds / 3600)
		passed[0] += timedelta(seconds=seconds)
		portal.about = httpx.Response(500) if len(pauses) == 2 else None
		if len(pauses) >= 5:
			raise asyncio.CancelledError

	with monkeypatch.context() as patch:
		patch.setattr(scholarships.asyncio, 'sleep', sleep)
		for _ in range(2):  # the second time is a restart
			with pytest.raises(asyncio.CancelledError):
				await scholarships.keep(portal.library.markup, tmp_path / 'scholarships.json')
	assert pauses == [1, 12, 1, 12, 12, 12]
	assert portal.asked == [NEWEST, NEWEST, FILE, NEWEST, NEWEST, NEWEST, NEWEST] and len(saves) == 1, 'one file, one save'


@run
async def test_a_repair_of_the_reader_reaches_the_saved_list_at_the_next_start(monkeypatch, tmp_path):
	file = tmp_path / 'scholarships.json'
	portal = Portal(line('바다장학회'))
	await start(monkeypatch, portal, file, file.exists)
	monkeypatch.setattr(scholarships, '_plain', lambda text: f'{text} (repaired)')
	await start(monkeypatch, portal, file, at_hand)
	assert listed(await portal.open())[0].startswith('바다장학회 (repaired)') and portal.asked.count(FILE) == 1


@pytest.mark.parametrize('damaged', [b'', b'{"number": "FILE_1"', b'{"number": "FILE_1", "day": "2031-03-05", "data": "MSwy"}'])
@run
async def test_a_damaged_copy_counts_as_none_and_is_replaced(monkeypatch, tmp_path, damaged):
	file = tmp_path / 'scholarships.json'
	file.write_bytes(damaged)
	portal = Portal(line('바다장학회'))
	await start(monkeypatch, portal, file, lambda: file.read_bytes() != damaged)
	assert listed(await portal.open()) and portal.asked == [NEWEST, FILE]


@run
async def test_a_disk_that_fails_does_not_cost_the_list(monkeypatch, tmp_path, caplog):
	portal = Portal(line('바다장학회'))  # a folder in place of the file can be neither read nor replaced
	await start(monkeypatch, portal, tmp_path, lambda: 'loaded or saved' in caplog.text)
	assert 'cannot be read' in caplog.text
	assert listed(await portal.open()) and portal.asked == [NEWEST, FILE]


@pytest.mark.parametrize(
	'changed, kind',
	[
		({'about': httpx.Response(500)}, 'http'),
		({'about': b'<html>maintenance</html>'}, 'unreadable'),
		({'about': b'{"atchFileId": "FILE_1"}'}, 'unreadable'),
		({'number': 'FILE_1&x=1'}, 'unreadable'),
		({'day': '봄'}, 'unreadable'),
		({'file': httpx.Response(404)}, 'http'),
		({'file': b'<html>maintenance</html>'}, 'unreadable'),
		({'file': '번호,운영기관명\n1,바다장학회'.encode('utf-16')}, 'unreadable'),
		({'file': table()}, 'unreadable'),
		({'file': table(line('바다장학회'), headings=tuple(h for h in HEADINGS if h != '지원내역 상세내용'))}, 'unreadable'),
	],
)
@run
async def test_a_broken_or_changed_answer_is_a_failure_and_never_an_empty_list(changed, kind):
	with pytest.raises(SourceError) as failed:
		await Portal(line('바다장학회'), **changed).open()
	assert failed.value.kind == kind


@run
async def test_a_line_without_a_real_date_costs_only_itself_and_is_named():
	(source,) = await Portal(line('바다장학회'), line('산장학회', '2031-02-30')).open()
	assert len(listed([source])) == 1 and '1 lines of the list could not be read' in source.unseen


SEARCH = scholarships.results_url()
ABROAD = SEARCH.replace('CstmDsgnGoodsSVC', 'CstmDsgnStdyGoodsSVC')


@pytest.mark.parametrize(
	'url, accepted',
	[
		(SEARCH, True),
		(scholarships.results_url('바다 장학회(주)'), True),
		(SEARCH + '&no=3&naviParam=MK,01,01,01', True),
		(SEARCH.replace('&sorting=01', ''), True),
		(ABROAD, False),
		(SEARCH.replace('pt/sm/', 'pt%2Fsm%2F'), True),
		(SEARCH.replace('https', 'http'), True),
		(SEARCH.replace('https', 'ftp'), False),
		(SEARCH.replace('getItgnSrchCstmDsgnGoodsList', 'getCstmDsgnGoodsDtl') + '&cstmDsgnGoodsCd=1', False),
		('https://portal.kosaf.go.kr/CO/jspAction.do', False),
		('https://portal.kosaf.go.kr/', False),
		(SEARCH.replace('kosaf.go.kr', 'kosaf.go.kr.example.com'), False),
		(SEARCH.replace('//', '//someone@'), False),
		('https://[', False),
	],
)
def test_which_addresses_are_answered_from_the_file(url, accepted):
	assert scholarships.reads(url) is accepted


@pytest.mark.parametrize('url', [ABROAD, 'https://PORTAL.kosaf.go.kr./CO/other.do'])
@run
async def test_nothing_else_of_the_foundations_portal_is_opened_by_a_reader_or_chrome(url):
	portal = Portal(line('바다장학회'))
	with pytest.raises(SourceError) as refused:
		await portal.library.open(url)
	assert refused.value.kind == 'blocked' and not portal.asked and not for_browser(url)


def test_chrome_stays_away_from_the_search_that_is_answered_from_the_file():
	assert not for_browser(SEARCH) and for_browser('https://www.kosaf.go.kr/ko/main.do')
	assert not for_browser('https://www.kosaf.go.kr:port/')
