"""app/tools/public_sites/offices.py against a made-up guide in the form of the one of BUFS. Every office, name and number is invented."""

import asyncio
from datetime import date, datetime
from urllib.parse import parse_qs, urlsplit

import pytest

from app.core.clock import KST
from app.tools.public_sites import offices
from app.tools.public_sites.sources import SourceError
from tests.support.background import run_until

NAME = '지어낸이름'


def menu(*names):
	links = ''.join(f'<li><a href="{offices.GUIDE}&amp;sca={name}">{name}</a></li>' for name in names)
	return (
		f'<html><body><nav><a href="/bbs/board.php?bo_table=other&amp;sca=x">다른 게시판</a><ul>{links}</ul></nav></body></html>'
	)


def office(number, name, *lines, about='', staff=True):
	button = f'<a href="{offices.STAFF}?bo_table=tmp_info_webzine&amp;wr_id={number}" class="btn popup-view">구성원 전체보기</a>'
	rows = ''.join(f'<li>{line}</li>' for line in lines)
	return (
		f'<div class="gall_li " id="wr_{number}" data-subject="{name}"><div class="textSubject skin">{name}</div>'
		f'<div class="textContent skin">{about}</div>{button if staff else ""}'
		f'<ul><li class="name">{NAME}<sub>팀장</sub></li>{rows}</ul></div>'
	)


def staff(*rows, heads=('직책', '이름', '교내번호', '업무내용')):
	cells = lambda row: '<tr>' + ''.join(f'<td>{cell}</td>' for cell in row) + '</tr>'  # noqa: E731
	return f'<div>{"<table>" + "".join(map(cells, (heads, *rows))) + "</table>"}</div>'


TEL = '<span class="mr5">Tel.</span>'
FAX = '<span class="mr5">Fax.</span>'


class Site:
	def __init__(self, parts, tables=None):
		self.parts, self.tables, self.asked = parts, tables or {}, []

	async def get(self, url):
		self.asked.append(url)
		query = parse_qs(urlsplit(url).query)
		if 'wr_id' in query:
			page = self.tables.get(int(query['wr_id'][0]), SourceError('http', 'HTTP 404'))
		else:
			page = self.parts[query['sca'][0]] if 'sca' in query else menu(*self.parts)
		if isinstance(page, Exception):
			raise page
		return page.encode()

	def read(self):
		return asyncio.run(offices.read(self.get))


def test_each_task_of_an_office_becomes_a_contact_with_its_own_number():
	site = Site(
		{'학생처': office(7, '장학팀', '본관 1층 F100', f'{TEL}051.000.1000~3', f'{FAX}051.000.9999', about='장학 업무')},
		{
			7: staff(
				('직원', NAME, '051) 000-1001', '<p>- 교내장학금</p><p>- 장학통계</p>'),
				('직원', NAME, '051)000-1002/1003', '- 교외장학금'),
			)
		},
	)
	guide = site.read()
	assert [(c.task, c.phone) for c in guide.contacts] == [
		('', '051-000-1000'),
		('교내장학금, 장학통계', '051-000-1001'),
		('교외장학금', '051-000-1002'),
	]
	assert {(c.office, c.place) for c in guide.contacts} == {('장학팀', '본관 1층 F100')}
	assert guide.contacts[0].url.endswith('#wr_7')


def test_no_name_of_staff_is_kept():
	site = Site(
		{'학생처': office(7, '장학팀', f'{TEL}051.000.1000')}, {7: staff(('직원', NAME, '051) 000-1001', '- 교내장학금'))}
	)
	guide = site.read()
	assert NAME not in guide.listing() and NAME not in repr(guide)


def test_the_list_for_the_agent_has_numbers_to_choose_and_no_telephone_numbers():
	site = Site(
		{
			'학생처': office(7, '장학팀', f'{TEL}051.000.1000', about='장학 업무', staff=False),
			'교무처': office(8, '학사팀', f'{TEL}051.000.2000', staff=False),
		}
	)
	guide = site.read()
	assert guide.listing() == (
		'# 학생처\n장학팀: 장학 업무\n1. the office as a whole\n\n# 교무처\n학사팀\n2. the office as a whole'
	)
	assert guide.get(2).office == '학사팀'
	assert guide.get(0) is guide.get(3) is None


def test_a_row_without_a_task_or_a_number_is_left_out():
	site = Site(
		{'학생처': office(7, '장학팀', f'{TEL}051.000.1000')},
		{7: staff(('직원', NAME, '-', '- 교내장학금'), ('직원', NAME, '051) 000-1002', ''), ('직원', NAME))},
	)
	assert [c.task for c in site.read().contacts] == ['']


def test_a_table_that_does_not_open_costs_only_its_tasks():
	site = Site({'학생처': office(7, '장학팀', f'{TEL}051.000.1000')})
	assert [(c.office, c.task) for c in site.read().contacts] == [('장학팀', '')]


@pytest.mark.parametrize('parts', [{}, {'학생처': '<html><body>점검 중입니다</body></html>'}])
def test_a_page_of_another_form_is_never_read_as_a_university_without_offices(parts):
	with pytest.raises(offices.Unreadable):
		Site(parts).read()


# ───────────────────────────────────────────── from one start of the server to the next


@pytest.fixture
def file(tmp_path):
	return tmp_path / 'public_sites' / 'offices.json'


def small_site(phone='051.000.1000', **changed):
	return Site(
		{'학생처': office(7, '장학팀', f'{TEL}{phone}'), **changed}, {7: staff(('직원', NAME, '051) 000-1001', '- 교내장학금'))}
	)


def start(monkeypatch, site, file, ready, *, day=5):
	"""The server starts on this day of January and runs until `ready()`."""
	monkeypatch.setattr(offices, 'seoul_now', lambda: datetime(2031, 1, day, 12, tzinfo=KST))
	monkeypatch.setattr(offices, '_guide', None)
	monkeypatch.setattr(offices.Library, 'markup', lambda _, url: site.get(url))
	asyncio.run(run_until(ready, offices.keep(file)))


def looks(monkeypatch, file, site, count):
	"""What had been asked of the site at each of the first looks after a start, and the seconds between them."""
	asked, pauses = [], []

	async def pause(seconds):
		asked.append(len(site.asked))
		pauses.append(seconds)
		if len(asked) == count:
			raise asyncio.CancelledError

	monkeypatch.setattr(offices.asyncio, 'sleep', pause)
	with pytest.raises(asyncio.CancelledError):
		start(monkeypatch, site, file, lambda: False)
	assert set(pauses) == {30 * 60}
	return asked


def test_a_restart_on_the_same_day_keeps_the_offices_and_asks_the_site_nothing(monkeypatch, file):
	site = small_site()
	start(monkeypatch, site, file, file.exists)
	guide, asked = offices.current(), len(site.asked)
	assert [contact.phone for contact in guide.contacts] == ['051-000-1000', '051-000-1001'] and asked == 3
	start(monkeypatch, site, file, offices.current)
	assert offices.current() == guide and len(site.asked) == asked
	assert NAME not in file.read_text('utf-8'), 'no name of staff is saved'


def test_the_guide_of_the_day_before_helps_until_the_new_one_is_read_and_saved(monkeypatch, file):
	start(monkeypatch, small_site(), file, file.exists)
	older, shown = offices.current(), []

	class Renewed(Site):
		async def get(self, url):
			shown.append(offices.current())
			return await super().get(url)

	site = Renewed({'학생처': office(7, '장학팀', f'{TEL}051.000.2000', staff=False)})
	start(monkeypatch, site, file, lambda: b'051-000-2000' in file.read_bytes(), day=6)
	assert shown == [older, older]
	start(monkeypatch, Site({}), file, offices.current, day=6)
	assert offices.current().day == date(2031, 1, 6) and offices.current().contacts[0].phone == '051-000-2000'


def test_an_older_guide_stays_when_the_site_does_not_answer(monkeypatch, file):
	start(monkeypatch, small_site(), file, file.exists, day=3)
	older, site = offices.current(), small_site(학생처=SourceError('timeout', 'the server did not answer in time'))
	assert looks(monkeypatch, file, site, 3) == [2, 4, 6], 'it is tried again at every look'
	assert offices.current() == older and older.day == date(2031, 1, 3)


@pytest.mark.parametrize('damaged', [b'', b'{"day": "2031-01-', b'\xff\xfe', b'{"day": "2031-01-05"}', b'[]'])
def test_a_damaged_file_counts_as_none_and_is_replaced(monkeypatch, file, damaged):
	file.parent.mkdir()
	file.write_bytes(damaged)
	start(monkeypatch, small_site(), file, lambda: file.read_bytes() != damaged)
	start(monkeypatch, Site({}), file, offices.current)
	assert offices.current().contacts[0].phone == '051-000-1000'


def test_a_disk_that_fails_costs_neither_the_guide_nor_more_requests(monkeypatch, file, caplog):
	file.mkdir(parents=True)  # a folder in its place can be neither read nor replaced
	assert looks(monkeypatch, file, small_site(), 3) == [3, 3, 3]
	assert offices.current().contacts and 'cannot be read' in caplog.text and 'not read or saved' in caplog.text
