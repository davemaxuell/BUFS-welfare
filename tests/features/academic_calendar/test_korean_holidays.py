"""The public holidays behind the menu's calendar. Both feeds are scripted; nothing here opens a socket."""

import asyncio
import json
from datetime import date, datetime, timedelta

import httpx
import pytest

import academic_calendar
import korean_holidays
from korean_holidays import load, update, view
from notices import KST

NOW = datetime(2026, 12, 22, 10, tzinfo=KST)
ALMANAC = {
	'2025': {'2025-12-25': ['기독탄신일']},
	'2026': {'2026-12-25': ['기독탄신일']},
	'2027': {'2027-02-06': ['설날 전날'], '2027-02-07': ['설날'], '2027-05-05': ['어린이날', '부처님 오신 날']},
}
KOREAN = [
	('20261224', '크리스마스 이브', '기념일\\n기념일을 숨기려면'),
	('20261225', '크리스마스', '공휴일'),
	('20261231', '섣달 그믐날', '기념일'),
	('20270207', '설날', '공휴일'),
	('20270505', '어린이날', '공휴일'),
	('20280126', '설날', '공휴일'),  # a day early, as the real feed has it
]
ENGLISH = [
	('20261224', 'Christmas Eve', 'Observance'),
	('20261225', 'Christmas\\, Day', 'Public holiday'),
	('20261231', "New Year's Eve", 'Observance'),
	('20270207', 'Seollal', 'Public holiday'),
	('20270505', "Children's Day", 'Public holiday'),
	('20280126', 'Seollal', 'Public holiday'),
]


def ics(events):
	lines = ['BEGIN:VCALENDAR']
	for day, name, label in events:
		name = f'{name[:4]}\r\n {name[4:]}'  # the format folds long lines like this
		lines += ['BEGIN:VEVENT', f'DTSTART;VALUE=DATE:{day}', f'DESCRIPTION:{label}', f'SUMMARY:{name}', 'END:VEVENT']
	return '\r\n'.join([*lines, 'END:VCALENDAR'])


def feeds(almanac=ALMANAC, google=200):
	def answer(request):
		if request.url.host == 'holidays.hyunbin.page':
			return httpx.Response(200, json=almanac) if almanac is not None else httpx.Response(503)
		return httpx.Response(google, text=ics(KOREAN if '/ko.' in request.url.path else ENGLISH))

	return httpx.MockTransport(answer)


def run(home, transport, now=NOW):
	return asyncio.run(update(home, now=now, transport=transport))


def shown(home):
	return {day['day']: (day['title']['ko'], day['title']['en'], day['off']) for day in view(home)}


def test_the_almanac_decides_the_days_off_and_google_adds_names_and_observances(tmp_path):
	run(tmp_path, feeds())
	assert shown(tmp_path) == {
		'2026-12-24': ('크리스마스 이브', 'Christmas Eve', False),
		'2026-12-25': ('기독탄신일', 'Christmas, Day', True),
		'2026-12-31': ('한 해의 마지막 날', "New Year's Eve", False),
		'2027-02-06': ('설날 전날', 'Public holiday', True),  # missing from Google
		'2027-02-07': ('설날', 'Seollal', True),
		'2027-05-05': ('어린이날, 부처님 오신 날', "Children's Day", True),
	}


def test_without_google_the_holidays_are_updated_and_the_rest_stays(tmp_path):
	run(tmp_path, feeds())
	extra = {**ALMANAC, '2027': {**ALMANAC['2027'], '2027-01-08': ['임시공휴일']}}
	run(tmp_path, feeds(extra, google=500), NOW + timedelta(days=1))
	after = shown(tmp_path)
	assert after['2027-01-08'] == ('임시공휴일', 'Public holiday', True)
	assert after['2026-12-24'] == ('크리스마스 이브', 'Christmas Eve', False) and after['2027-02-07'][1] == 'Seollal'


@pytest.mark.parametrize('almanac', [None, {}, {'2025': ALMANAC['2025']}, {'2026': ['2026-12-25']}])
def test_a_broken_almanac_leaves_the_saved_days_alone(tmp_path, almanac):
	saved = run(tmp_path, feeds())
	with pytest.raises((httpx.HTTPStatusError, ValueError)):
		run(tmp_path, feeds(almanac), NOW + timedelta(days=1))
	assert load(tmp_path) == saved


def test_a_feed_that_drops_a_year_it_had_is_broken(tmp_path):
	saved = run(tmp_path, feeds())
	with pytest.raises(ValueError, match='2027'):
		run(tmp_path, feeds({'2026': ALMANAC['2026']}), NOW + timedelta(days=1))
	assert load(tmp_path) == saved


def test_a_finished_school_year_in_the_menu_keeps_its_holidays(tmp_path):
	entry = academic_calendar.SchoolYear.model_validate(
		{
			'year': 2026,
			'source': 'https://www.bufs.ac.kr/x',
			'entries': [
				{
					'title': '개강',
					'title_en': 'Semester begins',
					'first': '2026-03-02',
					'last': '2026-03-02',
					'first_weekday': None,
					'last_weekday': None,
					'day_off': False,
				}
			],
		}
	)
	academic_calendar.replace_file(tmp_path / 'state.json', academic_calendar.State(years={2026: entry}))
	run(tmp_path, feeds(), datetime(2027, 3, 2, 9, tzinfo=KST))
	assert {'2026-12-25', '2027-02-07', '2027-05-05'} <= set(shown(tmp_path)) and '2025-12-25' not in shown(tmp_path)


def test_a_file_that_cannot_be_read_is_written_again(tmp_path):
	(tmp_path / 'holidays.json').write_bytes(bytes(200))
	assert view(tmp_path) == []
	run(tmp_path, feeds())
	assert '2026-12-25' in shown(tmp_path)


def test_two_names_on_one_day_are_both_kept(tmp_path, monkeypatch):
	for feed, first, second in ((KOREAN, '개천절', '추석'), (ENGLISH, 'Foundation Day', 'Chuseok')):
		label = feed[1][2]
		monkeypatch.setitem(
			globals(), 'KOREAN' if feed is KOREAN else 'ENGLISH', [*feed, ('20270103', first, label), ('20270103', second, label)]
		)
	run(tmp_path, feeds({**ALMANAC, '2027': {**ALMANAC['2027'], '2027-01-03': ['개천절', '추석']}}))
	assert shown(tmp_path)['2027-01-03'] == ('개천절, 추석', 'Foundation Day, Chuseok', True)


def test_nothing_is_shown_before_the_first_update(tmp_path):
	assert view(tmp_path) == []


def test_the_keeper_updates_once_a_day_and_tries_again_after_a_failure(tmp_path, monkeypatch):
	class Stop(BaseException):
		pass

	updates, naps = [], []

	async def scripted(home):
		updates.append(home)
		if len(updates) == 1:
			raise httpx.ConnectError('offline')
		korean_holidays.replace_file(home / 'holidays.json', korean_holidays.State(checked_at=datetime.now(KST) - aged[0]))

	async def nap(seconds):
		naps.append(seconds)
		if len(naps) == 4:
			raise Stop

	monkeypatch.setattr(korean_holidays, 'update', scripted)
	monkeypatch.setattr(korean_holidays.asyncio, 'sleep', nap)
	for age, expected in ((timedelta(0), 2), (timedelta(days=1), 4)):
		aged = [age]
		updates.clear(), naps.clear()
		(tmp_path / 'holidays.json').unlink(missing_ok=True)
		with pytest.raises(Stop):
			asyncio.run(korean_holidays.keep(tmp_path))
		assert len(updates) == expected and set(naps) == {3600}


def test_the_page_gets_both_calendars_from_one_address(tmp_path, monkeypatch):
	from starlette.testclient import TestClient

	import server

	run(tmp_path, feeds())
	monkeypatch.setattr(korean_holidays, 'view', lambda: view(tmp_path))
	app = server.build_app(database=tmp_path / 'chat.sqlite')
	assert korean_holidays.keep in app.state.keepers
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		told = client.get('/api/calendar').json()
	assert set(told) == {'checked_at', 'years', 'holidays'}
	assert told['holidays'][0] == {'day': '2026-12-24', 'title': {'ko': '크리스마스 이브', 'en': 'Christmas Eve'}, 'off': False}
	assert json.dumps(told) and date.fromisoformat(told['holidays'][-1]['day']) == date(2027, 5, 5)
