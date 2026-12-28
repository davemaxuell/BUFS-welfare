"""Reading the library's answers. Every book, name and date is made up. The field names come from the library's own program."""

import json
from datetime import date, datetime, timezone

import pytest

from app.features.library import demo
from app.features.library.container.shapes import Booking, Hold, Listed, Loan, Missed, Rooms, Shelf
from app.features.library.container.site import ADDRESSES, SignedOut, Site, Unreadable
from app.features.library.flow import page, room_page

NONE = {'success': True, 'code': 'success.noRecord', 'message': '조회된 결과가 없습니다.'}
SIGNED_OUT = {'success': False, 'code': 'error.authentication.needLogin', 'message': '로그인이 필요합니다.'}


def found(*rows, total=None):
	return {
		'success': True,
		'code': 'success.retrieved',
		'data': {'totalCount': len(rows) if total is None else total, 'list': [*rows]},
	}


def loan(**how):
	return {
		'id': 1,
		'barcode': 'EM0000001',
		'patron': {'name': '가상학생', 'memberNo': '20990000'},
		'biblio': {'id': 9, 'titleStatement': '가상의  책', 'author': '아무개'},
		'chargeDate': '2026-12-11 14:05:00',
		'dueDate': '2026-12-25 23:59:59',
		'overdueDays': 0,
		'renewCnt': 0,
		'holdCnt': 2,
		'isRenewed': True,
		**how,
	}


def counts(charge=0, hold=0):
	return {'success': True, 'code': 'success.retrieved', 'data': {'charge': charge, 'hold': hold, 'overdued': 0}}


async def read(**answers) -> Shelf:
	"""A library that holds nothing except what the test says."""
	bodies = {'loans': NONE, 'holds': NONE, 'blocks': NONE, 'counts': counts(), **answers}
	known = {ADDRESSES[name]: body for name, body in bodies.items()}

	async def get(path):
		body = known[path]
		if isinstance(body, Exception):
			raise body
		return body if isinstance(body, tuple) else (200, body)

	return await Site(get).shelf()


@pytest.mark.asyncio
async def test_a_loan_keeps_only_what_the_card_shows():
	shelf = await read(loans=found(loan()), counts=counts(charge=1))
	assert shelf.loans == Listed[Loan](
		whole=True,
		rows=(Loan(title='가상의 책', due=date(2026, 12, 25), charged=date(2026, 12, 11), extend=True, extended=0, waiting=2),),
	)
	assert not any(secret in shelf.model_dump_json() for secret in ('EM0000001', '가상학생', '20990000', '아무개'))


@pytest.mark.asyncio
async def test_a_reservation_and_a_sanction_are_read():
	shelf = await read(
		holds=found(
			{
				'biblio': {'titleStatement': '기다리는 책'},
				'dateCreated': '2026-12-20 09:00:00',
				'expiryDate': '2026-12-24 23:59:59',
				'holdState': {'id': 2, 'name': '예약도서 도착'},
				'seqNo': 1,
			}
		),
		blocks=found(
			{'blockMessage': '연체', 'dateCreated': '2026-12-20 01:00:00', 'expiryDate': '2026-12-26 00:00:00', 'blockPeriod': 3}
		),
		counts=counts(hold=1),
	)
	assert shelf.holds.rows == (Hold(title='기다리는 책', state='예약도서 도착', until=date(2026, 12, 24), order=1),)
	assert shelf.holds.whole and shelf.blocks.whole
	assert shelf.blocks.rows[0].model_dump(mode='json') == {'reason': '연체', 'first': '2026-12-20', 'last': '2026-12-26'}


@pytest.mark.asyncio
async def test_an_account_with_nothing_is_empty_and_whole():
	shelf = await read()
	assert [listed.model_dump() for listed in (shelf.loans, shelf.holds, shelf.blocks)] == [{'whole': True, 'rows': ()}] * 3


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'answer',
	[
		{'success': True, 'code': 'success.retrieved', 'data': {'items': [loan()]}},
		{'success': True, 'code': 'success.retrieved', 'data': [loan()]},
		{'success': True, 'code': 'success.retrieved', 'data': {}},
		{'success': True, 'code': 'success.retrieved', 'data': {'list': [], 'totalCount': '0'}},
		found({'bookTitle': '새 이름', 'returnDate': '2026-12-25'}),
		found('a row that is not an object'),
		found(total=2),
		{'success': False, 'code': 'error.somethingNew'},
		(500, None),
		(302, None),
		(200, '<html>'),
		OSError('no answer'),
	],
)
async def test_an_answer_in_an_unknown_shape_is_unread_and_not_empty(answer):
	assert (await read(loans=answer)).loans is None


@pytest.mark.asyncio
async def test_when_nothing_at_all_can_be_read_there_is_no_shelf():
	wrong = (503, None)
	with pytest.raises(Unreadable):
		await read(loans=wrong, holds=wrong, blocks=wrong, counts=wrong)


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'answers, rows, whole',
	[
		({'loans': found(loan()), 'counts': counts(charge=1)}, 1, True),
		({'loans': found(loan()), 'counts': counts(charge=2)}, 1, False),
		({'loans': found(loan(), total=120), 'counts': counts(charge=120)}, 1, False),
		({'loans': found(loan(), {'other': 1}), 'counts': counts(charge=2)}, 1, False),
		({'loans': found(loan()), 'counts': (500, None)}, 1, False),
	],
	ids=['agrees', 'own count is higher', 'more pages', 'a row was dropped', 'own count unread'],
)
async def test_a_list_is_whole_only_when_every_count_agrees(answers, rows, whole):
	loans = (await read(**answers)).loans
	assert (len(loans.rows), loans.whole) == (rows, whole)


@pytest.mark.asyncio
async def test_none_against_a_count_of_two_is_unread():
	"""The library also answers "no record" to a wrong address, so its own count decides."""
	assert (await read(loans=NONE, counts=counts(charge=2))).loans is None


@pytest.mark.asyncio
async def test_a_book_without_its_record_still_shows_when_it_is_due():
	shelf = await read(loans=found(loan(biblio=None)), counts=counts(charge=1))
	assert shelf.loans.whole and shelf.loans.rows[0].title is None and shelf.loans.rows[0].due == date(2026, 12, 25)
	assert [page(shelf, language)['loans']['rows'][0]['title'] for language in ('ko', 'en')] == [
		'제목 없는 자료',
		'Untitled item',
	]


@pytest.mark.asyncio
async def test_a_detail_that_cannot_be_read_is_unknown_and_never_guessed():
	odd = loan(isRenewed='Y', renewCnt=None, holdCnt=-1, chargeDate='yesterday', dueDate=1766620800)
	row = (await read(loans=found(odd), counts=counts(charge=1))).loans.rows[0]
	assert row.model_dump(exclude={'title'}) == dict.fromkeys(('due', 'charged', 'extend', 'extended', 'waiting'))


@pytest.mark.asyncio
async def test_a_very_long_title_is_cut():
	row = (await read(loans=found(loan(biblio={'titleStatement': '긴' * 5000})), counts=counts(charge=1))).loans.rows[0]
	assert len(row.title) == 300


@pytest.mark.asyncio
async def test_a_sign_in_that_ended_is_told_apart_from_an_unread_list():
	with pytest.raises(SignedOut):
		await read(holds=SIGNED_OUT)


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'answer, signed_in', [(counts(), True), (SIGNED_OUT, False), ({'success': False, 'code': 'error.x'}, False)]
)
async def test_one_read_confirms_the_sign_in(answer, signed_in):
	async def get(path):
		assert path == ADDRESSES['counts']
		return 200, answer

	assert await Site(get).signed_in() is signed_in


def test_only_these_reads_are_known():
	assert ADDRESSES == {
		'loans': '/pyxis-api/1/api/charges?offset=0&max=100',
		'holds': '/pyxis-api/1/api/holds?offset=0&max=100&isExpired=false',
		'blocks': '/pyxis-api/1/api/blocks?offset=0&max=1000',
		'counts': '/pyxis-api/1/api/my-activity-count?activity=charge,hold,overdued',
		'days': '/pyxis-api/1/api/room-floors-and-chargeable-dates?roomTypeId=1',
		'rooms': '/pyxis-api/1/api/rooms?roomTypeId=1&smufMethodCode=PC&hopeDate={day}',
		'mine': '/pyxis-api/1/api/room-charges',
		'missed': '/pyxis-api/api/room-no-show-count',
	}


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'now, days',
	[
		# 14:59 UTC is 23:59 in Korea, and one minute later it is the next day there.
		(datetime(2026, 12, 25, 14, 59, tzinfo=timezone.utc), 0),
		(datetime(2026, 12, 25, 15, 0, tzinfo=timezone.utc), -1),
		(datetime(2026, 12, 23, 15, 0, tzinfo=timezone.utc), 1),
		(datetime(2027, 1, 1, 0, 0, tzinfo=timezone.utc), -7),
	],
)
async def test_days_are_counted_by_the_calendar_in_korea(now, days):
	shelf = (await read(loans=found(loan()), counts=counts(charge=1))).model_copy(update={'taken': now})
	shown = page(shelf, 'ko')
	assert shown['loans']['rows'][0]['days'] == days
	assert shown['taken'] == f'{now:%Y-%m-%dT%H:%M:%SZ}'


@pytest.mark.asyncio
async def test_the_book_due_first_comes_first_and_an_unknown_date_last():
	rows = [
		loan(biblio={'titleStatement': title}, dueDate=due)
		for title, due in (
			('later', '2027-01-03 23:59:59'),
			('unknown', None),
			('unknown too', None),
			('late', '2026-12-01 23:59:59'),
		)
	]
	shown = page(await read(loans=found(*rows), counts=counts(charge=4)), 'en')
	assert [row['title'] for row in shown['loans']['rows']] == ['late', 'later', 'unknown', 'unknown too']


@pytest.mark.asyncio
async def test_the_demo_student_shows_every_state():
	shown = page(await Site(demo.get).shelf(), 'ko')
	assert [(row['days'], row['extend'], row['extended'], row['waiting']) for row in shown['loans']['rows']] == [
		(-3, False, 0, 0),
		(2, True, 0, 0),
		(9, False, 1, 1),
	]
	assert len(shown['holds']['rows']) == len(shown['blocks']['rows']) == 1
	assert all(shown[name]['whole'] for name in ('loans', 'holds', 'blocks'))
	assert shown.keys() == {'taken', 'loans', 'holds', 'blocks'}


def test_what_leaves_the_container_is_checked_again():
	good = {'taken': '2026-12-23T05:20:00Z', 'loans': None, 'holds': {'whole': True, 'rows': []}, 'blocks': None}
	row = {'title': 'x', 'state': None, 'until': None, 'order': None}
	assert Shelf.model_validate_json(json.dumps(good))
	for wrong in (
		{**good, 'name': '가상학생'},
		{**good, 'holds': {'whole': 'yes', 'rows': []}},
		{**good, 'holds': {'whole': True, 'rows': [{**row, 'barcode': 'EM1'}]}},
		{**good, 'holds': {'whole': True, 'rows': [{**row, 'title': 'x' * 301}]}},
	):
		with pytest.raises(ValueError):
			Shelf.model_validate_json(json.dumps(wrong))


# ───────────────────────────────────────────────────────────── study rooms
#
# What these rely on, read from the library's own program (files 252 and 144 of its site):
# - A room's timeLine is a list of {hour, minutes}. The place of an entry in minutes, times ten, is its minute.
# - Hours above 23 are after midnight of the booking day. The site shows hour - 24.
# - The booking form offers a start only where class is '' and selectable is true. Other classes are 'reserved', 'active',
#   'disabled', 'reservable' and 'end'.
# - A booking may end where the next slot begins, so a free stretch ends ten minutes after its last free slot.
# - A booking is listed as 'yyyy-MM-dd HH:mm ~ HH:mm', with a second date when it ends on another day.
# No real answer of a room has been recorded, so six entries to an hour is taken from the ten-minute steps seen there.

DAY = date(2026, 12, 28)


def hour(number, slots='......'):
	"""One hour, a character for each ten minutes: . free, r reserved, e end, x not selectable."""
	classes = {'.': '', 'r': 'reserved', 'e': 'end', 'x': ''}
	return {'hour': number, 'minutes': [{'class': classes[slot], 'selectable': slot != 'x'} for slot in slots]}


def room(*hours, **how):
	return {
		'id': 6,
		'name': '스터디룸 06',
		'floor': {'label': '3층', 'value': 3},
		'quota': '2~4',
		'minQuota': 2,
		'maxQuota': 4,
		'isChargeable': True,
		'unableMessage': None,
		'timeLine': [*hours],
		**how,
	}


async def read_rooms(*given, day=DAY, offered=(DAY, date(2026, 12, 29)), asked=None, **answers) -> Rooms:
	bodies = {
		'days': {'success': True, 'code': 'success.retrieved', 'data': {'reservableDates': [d.isoformat() for d in offered]}},
		'rooms': found(*given),
		'mine': NONE,
		'missed': {'success': False, 'code': 'error.somethingNew'},
		**answers,
	}

	async def get(path):
		if asked is not None:
			asked.append(path)
		name = next(n for n, address in ADDRESSES.items() if path.split('&hopeDate=')[0] == address.split('&hopeDate=')[0])
		return 200, bodies[name]

	return await Site(get).rooms(day)


def times(row):
	return [(free['first'], free['last']) if isinstance(free, dict) else (free.first, free.last) for free in row]


def at(clock, day=DAY):
	"""A moment of that day in Korea."""
	hours, minutes = map(int, clock.split(':'))
	return (
		datetime(day.year, day.month, day.day, hours - 9, minutes, tzinfo=timezone.utc)
		if hours >= 9
		else datetime(day.year, day.month, day.day - 1, hours + 15, minutes, tzinfo=timezone.utc)
	)


@pytest.mark.asyncio
async def test_free_stretches_of_a_normal_day_match_a_count_by_hand():
	rooms = await read_rooms(
		room(hour(9), hour(10, '...rrr'), hour(11, 'rrr...'), hour(12), hour(13, 'e.....'), hour(14, 'xxx..x'))
	)
	assert times(rooms.rows[0].free) == [('09:00', '10:30'), ('11:30', '13:00'), ('13:10', '14:00'), ('14:30', '14:50')]
	assert rooms.rows[0].model_dump(exclude={'free'}) == {
		'id': 6, 'name': '스터디룸 06', 'floor': '3층', 'least': 2, 'most': 4, 'open': True, 'why': None,
	}  # fmt: skip
	assert rooms.whole and rooms.day == DAY and rooms.days == (DAY, date(2026, 12, 29))


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'now, free',
	[
		('08:00', [('13:00', '15:00'), ('16:00', '17:00')]),
		('14:00', [('14:00', '15:00'), ('16:00', '17:00')]),
		# The slot that began at 14:00 has started, so the next one is the first.
		('14:05', [('14:10', '15:00'), ('16:00', '17:00')]),
		('14:55', [('16:00', '17:00')]),
		('17:00', []),
	],
)
async def test_what_has_passed_today_in_korea_is_left_out(now, free):
	rooms = await read_rooms(room(hour(13), hour(14), hour(15, 'rrrrrr'), hour(16)))
	shown = room_page(rooms.model_copy(update={'taken': at(now)}))
	assert times(shown['rows'][0]['free']) == free


@pytest.mark.asyncio
async def test_a_room_free_over_midnight_and_the_same_day_late_at_night():
	rooms = await read_rooms(room(hour(22, 'rrrrrr'), hour(23), hour(24), hour(25, '...rrr')))
	assert times(rooms.rows[0].free) == [('23:00', '25:30')]
	# 23:55 on the booking day, then 00:25 of the next night. The day still offered is the one that was read.
	late = room_page(rooms.model_copy(update={'taken': at('23:55')}))
	assert times(late['rows'][0]['free']) == [('24:00', '25:30')]
	after = room_page(rooms.model_copy(update={'taken': datetime(2026, 12, 28, 15, 25, tzinfo=timezone.utc)}))
	assert times(after['rows'][0]['free']) == [('24:30', '25:30')]
	assert after['days'] == ['2026-12-29']


@pytest.mark.asyncio
async def test_a_room_with_no_free_time_and_a_closed_room_with_its_reason():
	closed = room(id=8, name='스터디룸 08', isChargeable=False, unableMessage='시설 점검 중', timeLine=None)
	rooms = await read_rooms(room(hour(9, 'rrrrrr'), hour(10, 'xxxxxx')), closed)
	assert [(row.open, row.why, row.free) for row in rooms.rows] == [(True, None, ()), (False, '시설 점검 중', ())]
	assert rooms.whole


STRANGE = [
	{'timeLine': None},
	{'timeLine': []},
	{'timeLine': '......'},
	{'timeLine': [{'hour': '9', 'minutes': hour(9)['minutes']}]},
	{'timeLine': [hour(9, '.')]},
	{'timeLine': [hour(10), hour(9)]},
	{'timeLine': [{'hour': 9, 'minutes': [{'class': None, 'selectable': True}] * 6}]},
	{'timeLine': [{'hour': 9, 'minutes': [{'class': '', 'selectable': 'Y'}] * 6}]},
	{'timeLine': [hour(48)]},
	{'isChargeable': 'Y'},
	{'id': '6'},
	{'name': None},
]


@pytest.mark.asyncio
@pytest.mark.parametrize('strange', STRANGE)
async def test_a_room_in_a_strange_shape_is_left_out_and_the_reading_says_so(strange):
	rooms = await read_rooms(room(hour(9)), room(hour(9), id=7) | strange)
	assert [row.id for row in rooms.rows] == [6] and not rooms.whole
	# With no room left to show, that is unread and never an empty list.
	with pytest.raises(Unreadable):
		await read_rooms(room(hour(9)) | strange)


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'answers',
	[
		{'rooms': NONE},
		{'rooms': {'success': True, 'code': 'success.retrieved', 'data': {'items': []}}},
		{'days': NONE},
		{'days': {'success': True, 'code': 'success.retrieved', 'data': {'reservableDates': [{'date': '2026-12-28'}]}}},
	],
)
async def test_an_unknown_answer_about_rooms_or_days_is_unread(answers):
	with pytest.raises(Unreadable):
		await read_rooms(room(hour(9)), **answers)


@pytest.mark.asyncio
@pytest.mark.parametrize('name', ['days', 'rooms', 'mine', 'missed'])
async def test_a_sign_in_that_ended_is_signed_out_at_every_room_read(name):
	with pytest.raises(SignedOut):
		await read_rooms(room(hour(9)), **{name: SIGNED_OUT})


@pytest.mark.asyncio
@pytest.mark.parametrize('wanted, read_day', [(DAY, DAY), (date(2026, 12, 1), DAY), (date(2027, 6, 1), DAY)])
async def test_only_a_day_that_the_library_offers_is_asked_for(wanted, read_day):
	asked = []
	rooms = await read_rooms(room(hour(9)), day=wanted, asked=asked)
	assert rooms.day == read_day
	assert [path for path in asked if 'hopeDate' in path] == [ADDRESSES['rooms'].format(day=read_day.isoformat())]


@pytest.mark.asyncio
async def test_my_bookings_keep_only_the_room_the_time_and_the_state():
	def booked(when, **how):
		return {
			'room': {'name': '스터디룸 06', 'roomType': {'name': '스터디룸'}},
			'state': {'name': '예약'},
			'reservationTime': when,
			'patron': {'name': '가상학생', 'memberNo': '20990000'},
			'companionNames': '가상친구',
			'companions': [{'name': '가상친구', 'memberNo': '20990001'}],
			**how,
		}

	rooms = await read_rooms(
		room(hour(9)),
		mine=found(
			booked('2026-12-28 14:00 ~ 16:00'),
			booked('2026-12-28 23:00 ~ 2026-12-29 01:00'),
			booked('tomorrow'),
		),
		missed={'success': True, 'code': 'success.retrieved', 'data': {'currentNoShowCount': 1, 'limitNoShowCount': 3}},
	)
	common = {'room': '스터디룸 06', 'state': '예약'}
	assert rooms.mine == Listed[Booking](
		whole=True,
		rows=(
			Booking(**common, day=DAY, first='14:00', last='16:00'),
			Booking(**common, day=DAY, first='23:00', last='25:00'),
			Booking(**common, day=None, first=None, last=None),
		),
	)
	assert rooms.missed == Missed(count=1, limit=3)
	assert not any(secret in rooms.model_dump_json() for secret in ('가상학생', '20990000', '가상친구', '20990001'))


@pytest.mark.asyncio
async def test_bookings_and_no_shows_that_cannot_be_read_are_unknown_and_never_none():
	rooms = await read_rooms(room(hour(9)), mine=found({'other': 1}))
	assert rooms.mine is None and rooms.missed is None
	assert (await read_rooms(room(hour(9)))).mine == Listed[Booking](whole=True, rows=())


@pytest.mark.asyncio
async def test_the_demo_student_has_rooms_of_every_kind():
	rooms = await Site(demo.get).rooms(datetime.now(demo.KST).date())
	shown = room_page(rooms)
	assert shown.keys() == {'taken', 'day', 'days', 'whole', 'rows', 'mine', 'missed'}
	assert len(shown['days']) == 8 and [row['open'] for row in shown['rows']] == [True, True, False, True, True]
	assert shown['mine']['rows'][0].keys() == {'room', 'day', 'first', 'last', 'state'}
	assert Rooms.model_validate_json(rooms.model_dump_json()) == rooms
