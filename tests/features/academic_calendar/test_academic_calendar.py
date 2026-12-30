"""The calendar agent and its schedule. The model and the pages are scripted; nothing here opens a socket or calls Gemini."""

import asyncio
import json
from datetime import date, datetime, timedelta

import pytest
from pydantic_ai.exceptions import UnexpectedModelBehavior
from pydantic_ai.messages import BinaryContent, ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel

from app.core.ai.model import FLASH
from app.core.clock import KST
from app.features.academic_calendar import academic
from app.features.academic_calendar.academic import START, Entry, SchoolYear, State, due, load, restore, update, view
from app.tools.public_sites.sources import Part, Source, SourceError, SourceLink

NOW = datetime(2026, 12, 22, 10, tzinfo=KST)
BOARD, PICTURE = START
SESSION = ('동계계절학기', 'Winter session', '2026-12-21', '2027-01-12', '월', '화', False, 'break')
GRADES = ('성적확인 및 열람기간', 'Grade review', '2026-12-14', '2026-12-18', '월', '금', False, 'exam')
BREAK = ('동계방학 시작', 'Winter break begins', '2026-12-14', '2026-12-14', '월', '월', False, 'break')
FOUNDING = ('개교기념일', 'Founding day', '2027-03-12', '2027-03-12', '금', '금', True, 'holiday')


def year(number, source, *rows):
	fields = list(Entry.model_fields)
	return {
		'year': number,
		'source': source,
		'entries': [dict(zip(fields, row)) for row in rows],
	}  # notice, the last field, is optional


def answer(*years, gone=()):
	return ('final_result', {'years': list(years), 'gone': list(gone)})


def scripted(*turns):
	"""A model that plays one list of tool calls per request, and records what each request showed it."""
	left, seen = list(turns), []

	def reply(messages, info):
		seen.append(messages)
		return ModelResponse([ToolCallPart(name, args) for name, args in [left.pop(0)]])

	return FunctionModel(reply), seen


def text(message):
	return json.dumps([str(part.content) for part in message.parts], ensure_ascii=False)


@pytest.fixture
def pages(monkeypatch):
	shown = {
		BOARD: Source(
			BOARD + '&wr_id=2',
			'학사일정',
			(Part('document', '학사일정', 'https://x/2027.pdf', '', '2027.3 | 12(금) | 개교기념일'),),
		),
		PICTURE: Source(
			PICTURE,
			'2026학년도 학사일정',
			(Part('image', 'image 0', 'https://x/2026.jpg', '', tiles=((b'picture', 'image/jpeg'),)),),
		),
	}
	opened = []

	class Pages:
		async def open(self, url):
			opened.append(url)
			if url not in shown:
				raise SourceError('http', 'the site answered 404')
			return (shown[url],)

	monkeypatch.setattr(academic, 'Library', Pages)
	shown['opened'] = opened
	return shown


def run(home, *turns, now=NOW):
	model, seen = scripted(*turns)
	return asyncio.run(update(home, now=now, model=model)), seen


BOTH = answer(year(2026, PICTURE, SESSION, GRADES), year(2027, BOARD + '&wr_id=2', FOUNDING))


def test_the_public_calendar_requests_high_effort_and_preserves_image_detail(tmp_path, pages, monkeypatch):
	def reply(messages, info):
		assert info.model_request_parameters.thinking is None
		content = messages[0].parts[-1].content
		assert any(isinstance(part, BinaryContent) and part.vendor_metadata['detail'] == 'high' for part in content)
		return ModelResponse([ToolCallPart(*BOTH)])

	def public_model(*, effort):
		assert effort == 'high'
		return FunctionModel(reply, model_name=FLASH)

	monkeypatch.setattr(academic, 'public_model', public_model)
	asyncio.run(update(tmp_path, now=NOW))
	assert view(tmp_path)['years'][0]['year'] == 2026


def test_an_update_saves_what_the_official_pages_say(tmp_path, pages):
	_, seen = run(tmp_path, BOTH)
	(request,) = seen[0]
	content = request.parts[-1].content
	assert any(isinstance(part, BinaryContent) and part.data == b'picture' for part in content)
	assert '2027.3 | 12(금) | 개교기념일' in text(request)
	shown = view(tmp_path)
	assert shown['checked_at'] == NOW.isoformat()
	assert [(y['year'], y['source']) for y in shown['years']] == [(2026, PICTURE), (2027, BOARD + '&wr_id=2')]
	assert shown['years'][0]['events'] == [  # in date order, whatever order the agent used
		{
			'title': {'ko': '성적확인 및 열람기간', 'en': 'Grade review'},
			'first': '2026-12-14',
			'last': '2026-12-18',
			'day_off': False,
			'kind': 'exam',
		},
		{
			'title': {'ko': '동계계절학기', 'en': 'Winter session'},
			'first': '2026-12-21',
			'last': '2027-01-12',
			'day_off': False,
			'kind': 'break',
		},
	]


def test_a_calendar_saved_before_there_were_kinds_still_opens(tmp_path, pages):
	run(tmp_path, BOTH)
	saved = json.loads((tmp_path / 'state.json').read_text(encoding='utf-8'))
	for kept in saved['years'].values():
		for entry in kept['entries']:
			del entry['kind']
	(tmp_path / 'state.json').write_text(json.dumps(saved), encoding='utf-8')
	assert [event['kind'] for kept in view(tmp_path)['years'] for event in kept['events']] == [None, None, None]


def test_an_empty_home_is_an_empty_calendar(tmp_path):
	assert view(tmp_path) == {'checked_at': None, 'years': []}


@pytest.mark.parametrize(
	('row', 'fault'),
	[
		(('개강', 'Classes begin', '2027-03-11', '2027-03-11', '금', '금', False, 'class'), '2027-03-11 is 목, not 금'),
		(('개강', 'Classes begin', '2026-03-13', '2026-03-13', '금', '금', False, 'class'), 'outside the school year'),
		(('개강', 'Classes begin', '2027-03-12', '2027-03-11', None, None, False, 'class'), 'ends before it starts'),
		(('개강', 'Classes begin', '2027-03-12', '2027-03-12', '금', '금', False, None), 'it has no kind'),
	],
)
def test_a_misread_date_goes_back_to_the_agent(tmp_path, pages, row, fault):
	board = BOARD + '&wr_id=2'
	saved, seen = run(tmp_path, answer(year(2026, PICTURE, SESSION), year(2027, board, row)), BOTH)
	assert fault in text(seen[1][-1])
	assert saved.years[2027].entries[0].first == date(2027, 3, 12)


def test_a_page_the_agent_was_not_shown_is_not_a_source(tmp_path, pages):
	invented = answer(year(2026, 'https://www.bufs.ac.kr/invented', SESSION))
	with pytest.raises(UnexpectedModelBehavior):
		run(tmp_path, invented, invented, invented, invented)
	assert load(tmp_path).years == {}


def test_the_agent_can_search_and_open_what_it_found_and_nothing_else(tmp_path, pages, monkeypatch):
	notice = 'https://www.bufs.ac.kr/notice/9'
	pages[notice] = Source(
		notice,
		'학사일정 변경',
		(Part('page', '학사일정 변경', notice, '', '동계계절학기 변경'),),
		(SourceLink('a.pdf', 'https://x/a.pdf', True),),
	)

	async def search(query, source):
		return 'results', [academic.public_search.Hit('학사일정 변경', notice, '')]

	monkeypatch.setattr(academic.public_search, 'search', search)
	_, seen = run(
		tmp_path,
		('open_page', {'url': notice}),
		('search', {'query': '학사일정 변경', 'source': 'BUFS'}),
		('open_page', {'url': notice}),
		answer(year(2026, notice, SESSION)),
	)
	assert 'Open an address from the search results' in text(seen[1][-1])
	assert pages['opened'].count(notice) == 1
	assert '동계계절학기 변경' in text(seen[3][-1])
	assert load(tmp_path).years[2026].source == notice


def test_a_year_that_was_not_found_again_keeps_its_dates(tmp_path, pages):
	run(tmp_path, BOTH)
	del pages[PICTURE]
	later = datetime(2027, 1, 1, 9, tzinfo=KST)
	saved, _ = run(tmp_path, answer(year(2027, BOARD + '&wr_id=2', FOUNDING)), now=later)
	assert [entry.title for entry in saved.years[2026].entries] == ['성적확인 및 열람기간', '동계계절학기']
	assert saved.checked_at == later


def test_a_saved_date_leaves_only_when_the_agent_says_it_is_gone(tmp_path, pages):
	run(tmp_path, BOTH)
	short = year(2026, PICTURE, SESSION)
	with pytest.raises(UnexpectedModelBehavior):
		run(tmp_path, *[answer(short)] * 4)
	assert len(load(tmp_path).years[2026].entries) == 2
	saved, seen = run(tmp_path, answer(short), answer(short, gone=['2026-12-14']))
	assert '성적확인 및 열람기간 2026-12-14' in text(seen[1][-1]) and '동계계절학기' not in text(seen[1][-1])
	assert [entry.title for entry in saved.years[2026].entries] == ['동계계절학기']


NOTICE = 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&wr_id=1170'
EXTENDED = (*GRADES[:3], '2026-12-23', '월', '수', False, 'exam', NOTICE)


def test_a_date_that_a_notice_moved_is_checked_against_that_notice_every_time(tmp_path, pages):
	pages[NOTICE] = Source(NOTICE, '성적 확인 안내', (Part('page', '본문', NOTICE, '', '성적 확인 ~12/23 수까지'),))
	extended = answer(year(2026, PICTURE, EXTENDED))
	with pytest.raises(UnexpectedModelBehavior):
		run(tmp_path, *[extended] * 4)  # the agent names a notice it has not seen
	assert load(tmp_path).years == {}

	saved = State(checked_at=NOW, years={2026: SchoolYear(**year(2026, PICTURE, EXTENDED))})
	academic._save(tmp_path, saved)
	_, seen = run(tmp_path, extended)
	assert '성적 확인 ~12/23 수까지' in text(seen[0][0])

	del pages[NOTICE]  # BUFS takes it down, and the date still holds, also when the agent forgets the notice
	run(tmp_path, answer(year(2026, PICTURE, EXTENDED[:-1])))
	assert load(tmp_path).years == saved.years
	other = (*SESSION, NOTICE)  # but a notice that nobody can read proves no other date
	_, seen = run(tmp_path, answer(year(2026, PICTURE, EXTENDED, other)), extended)
	assert '동계계절학기' in text(seen[1][-1]) and 'not a university page you were shown' in text(seen[1][-1])


def test_a_moved_date_goes_back_only_after_the_agent_was_asked_about_its_notice(tmp_path, pages):
	pages[NOTICE] = Source(NOTICE, '성적 확인 안내', (Part('page', '본문', NOTICE, '', '성적 확인 ~12/23 수까지'),))
	saved = State(checked_at=NOW, years={2026: SchoolYear(**year(2026, PICTURE, BREAK, EXTENDED))})
	academic._save(tmp_path, saved)
	outdated = answer(year(2026, PICTURE, GRADES), gone=['2026-12-14'])  # as the yearly calendar still says
	_, seen = run(tmp_path, outdated, answer(year(2026, PICTURE, EXTENDED, BREAK)))
	assert f'which follows the notice {NOTICE}' in text(seen[1][-1])
	assert '동계방학 시작' in text(seen[1][-1]), 'it starts on the same day, so gone may not mean it'
	assert load(tmp_path).years == saved.years
	run(tmp_path, outdated, outdated)  # asked once, the agent decides
	assert [entry.last for entry in load(tmp_path).years[2026].entries] == [date(2026, 12, 18)]


def test_going_back_to_the_calendar_before_an_update_stays(tmp_path, pages):
	first, _ = run(tmp_path, BOTH, now=datetime.now(KST) - timedelta(days=40))
	short = answer(year(2026, PICTURE, SESSION), gone=['2026-12-14'])
	at = datetime(2027, 1, 1, 0, 5, tzinfo=KST)
	run(tmp_path, short, short, now=at)
	run(tmp_path, answer(year(2026, PICTURE, SESSION, BREAK)), now=at + timedelta(hours=9))  # tried again by hand that day
	restore('previous-2027-01-01.json', tmp_path)
	assert load(tmp_path).years == first.years
	assert not due(load(tmp_path), datetime.now(KST)), 'the next look would pay to undo it'
	with pytest.raises(FileNotFoundError):
		restore('previous-2020-01-01.json', tmp_path)
	assert load(tmp_path).years == first.years


def test_an_update_that_changes_nothing_keeps_no_copy(tmp_path, pages):
	run(tmp_path, BOTH)
	run(tmp_path, BOTH, now=NOW + timedelta(days=31))
	assert [file.name for file in tmp_path.iterdir()] == ['state.json']


def test_two_events_that_start_together_are_both_kept(tmp_path, pages):
	both = answer(year(2026, PICTURE, GRADES, BREAK))
	run(tmp_path, both)
	saved, seen = run(tmp_path, answer(year(2026, PICTURE, GRADES)), both)
	assert '동계방학 시작 2026-12-14' in text(seen[1][-1])
	assert len(saved.years[2026].entries) == 2


def test_a_school_year_split_in_two_goes_back_to_the_agent(tmp_path, pages):
	saved, seen = run(
		tmp_path, answer(year(2026, PICTURE, GRADES), year(2026, PICTURE, SESSION)), answer(year(2026, PICTURE, GRADES, SESSION))
	)
	assert '2026: listed 2 times' in text(seen[1][-1])
	assert len(saved.years[2026].entries) == 2


def test_a_misread_date_cannot_return_without_its_weekday(tmp_path, pages):
	wrong = ('개교기념일', 'Founding day', '2027-03-11', '2027-03-11', '금', '금', True, 'holiday')
	hidden = (*wrong[:4], None, None, True, 'holiday')
	board = BOARD + '&wr_id=2'
	saved, seen = run(
		tmp_path, *[answer(year(2026, PICTURE, SESSION), year(2027, board, row)) for row in (wrong, hidden, FOUNDING)]
	)
	assert 'its weekday did not fit before' in text(seen[2][-1])
	assert saved.years[2027].entries[0].first == date(2027, 3, 12)


def test_a_page_outside_the_university_is_not_a_source(tmp_path, pages):
	blog = 'https://blog.example.com/bufs.ac.kr'
	pages[BOARD] = Source(blog, '학사일정', (Part('page', '학사일정', blog, '', '개교기념일'),))
	with pytest.raises(UnexpectedModelBehavior):
		run(tmp_path, *[answer(year(2026, PICTURE, SESSION), year(2027, blog, FOUNDING))] * 4)


def test_a_finished_school_year_is_never_rewritten(tmp_path, pages):
	run(tmp_path, answer(year(2026, PICTURE, GRADES, SESSION)))
	partial = answer(year(2026, PICTURE, SESSION), year(2027, BOARD + '&wr_id=2', FOUNDING))
	saved, _ = run(tmp_path, partial, now=datetime(2027, 3, 1, 1, tzinfo=KST))
	assert {number: len(saved.years[number].entries) for number in saved.years} == {2026: 2, 2027: 1}


def test_without_the_running_year_the_rest_is_saved_and_the_agent_tries_again(tmp_path, pages):
	short = answer(year(2027, BOARD + '&wr_id=2', FOUNDING))
	saved, seen = run(tmp_path, short, short)
	assert 'Your answer lacks school year 2026' in text(seen[1][-1])
	assert list(saved.years) == [2027] and saved.checked_at is None
	assert not due(saved, NOW) and due(saved, NOW + timedelta(minutes=10))


def test_a_restart_during_an_update_waits_before_paying_again(tmp_path, pages):
	def stop(messages, info):
		raise asyncio.CancelledError

	with pytest.raises(asyncio.CancelledError):
		asyncio.run(update(tmp_path, now=NOW, model=FunctionModel(stop)))
	assert not due(load(tmp_path), NOW + timedelta(minutes=9))


def test_a_failed_update_does_not_undo_one_made_by_hand(tmp_path, pages):
	def meanwhile(messages, info):
		academic._save(tmp_path, State(checked_at=NOW, years={2026: SchoolYear(**year(2026, PICTURE, SESSION))}))
		raise RuntimeError('Gemini is down')

	with pytest.raises(RuntimeError):
		asyncio.run(update(tmp_path, now=NOW, model=FunctionModel(meanwhile)))
	assert list(load(tmp_path).years) == [2026] and load(tmp_path).checked_at == NOW


def test_a_failed_update_keeps_the_dates_and_waits_longer_each_time(tmp_path, pages):
	run(tmp_path, BOTH)
	pages.clear()
	pages['opened'] = []
	at = datetime(2027, 1, 1, 0, 30, tzinfo=KST)
	for minutes in (10, 20, 40):
		assert due(load(tmp_path), at)
		with pytest.raises(RuntimeError):
			run(tmp_path, now=at)
		state = load(tmp_path)
		assert state.years.keys() == {2026, 2027} and state.retry_at == at + timedelta(minutes=minutes)
		assert not due(state, state.retry_at - timedelta(minutes=1))
		at = state.retry_at


@pytest.mark.parametrize(
	('checked', 'now', 'expected'),
	[
		(None, '2026-12-22T10:00+09:00', True),
		('2026-12-22T10:00+09:00', '2026-12-31T23:59+09:00', False),
		('2026-12-22T10:00+09:00', '2026-12-31T15:00+00:00', True),  # midnight on the 1st in Korea
		('2027-01-01T00:20+09:00', '2027-01-31T12:00+09:00', False),
		('2026-12-22T10:00+09:00', '2027-02-09T08:00+09:00', True),  # the server was off on the 1st
	],
)
def test_an_update_is_due_from_the_first_of_each_month(checked, now, expected):
	state = State(checked_at=checked and datetime.fromisoformat(checked))
	assert due(state, datetime.fromisoformat(now)) is expected


def test_the_keeper_updates_once_and_survives_a_failure(tmp_path, monkeypatch):
	calls, naps = [], []

	async def failing(home):
		calls.append(home)
		if len(calls) == 1:
			raise RuntimeError('BUFS is down')
		academic._save(home, State(checked_at=datetime.now(KST), years={2026: SchoolYear(**year(2026, PICTURE, SESSION))}))

	async def nap(seconds):
		naps.append(seconds)
		if len(naps) == 4:
			raise asyncio.CancelledError

	monkeypatch.setattr(academic, 'update', failing)
	monkeypatch.setattr(academic.asyncio, 'sleep', nap)
	with pytest.raises(asyncio.CancelledError):
		asyncio.run(academic.keep(tmp_path))
	assert calls == [tmp_path, tmp_path] and naps == [600] * 4
