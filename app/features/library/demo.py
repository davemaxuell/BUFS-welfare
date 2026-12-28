"""A made-up student with made-up books, in the shape the library itself answers. Dates move with today, so every state shows."""

from datetime import datetime, timedelta

from app.core.clock import KST
from app.features.library.container.site import ADDRESSES


def _day(days: int, clock: str = '23:59:59') -> str:
	return f'{datetime.now(KST).date() + timedelta(days=days)} {clock}'


def _loan(number: int, title: str, charged: int, due: int, extend: bool, extended: int = 0, waiting: int = 0) -> dict:
	return {
		'id': number,
		'barcode': f'DEMO{number}',
		'biblio': {'id': number, 'titleStatement': title, 'author': '가상 저자'},
		'branch': {'name': '중앙도서관'},
		'chargeDate': _day(charged, '14:05:00'),
		'dueDate': _day(due),
		'overdueDays': max(0, -due),
		'renewCnt': extended,
		'holdCnt': waiting,
		'isRenewed': extend,
	}


def _found(rows: list[dict]) -> dict:
	return {'success': True, 'code': 'success.retrieved', 'data': {'totalCount': len(rows), 'list': rows}}


def _time_line(*busy: tuple[int, int]) -> list[dict]:
	"""One room's day from 00:00 to 02:00 of the next night, reserved during the given hours."""
	return [
		{
			'hour': hour,
			'minutes': [{'class': 'reserved' if any(first <= hour < last for first, last in busy) else '', 'selectable': True}]
			* 6,
		}
		for hour in range(26)
	]


def _room(number: int, name: str, floor: int, least: int, most: int, *busy: tuple[int, int], why: str = '') -> dict:
	return {
		'id': number,
		'name': name,
		'floor': {'label': f'{floor}층', 'value': floor},
		'quota': f'{least}~{most}',
		'minQuota': least,
		'maxQuota': most,
		'isChargeable': not why,
		'unableMessage': why or None,
		'timeLine': [] if why else _time_line(*busy),
	}


ROOMS = [
	_room(2, '스터디룸 02', 2, 2, 4, (0, 9), (10, 14), (18, 21)),
	_room(6, '스터디룸 06 (PC)', 3, 2, 4, (0, 9), (9, 13), (15, 17)),
	_room(8, '스터디룸 08 (PC)', 3, 2, 4, why='시설 점검 중'),
	_room(12, '스터디룸 12 (PC)', 4, 4, 8, (0, 15), (20, 23)),
	_room(13, '스터디룸 13 (PC)', 4, 3, 6, (0, 11), (12, 24)),
]


def answers() -> dict[str, dict]:
	"""Every address that the reader may ask for, and nothing else."""
	days = [_day(ahead)[:10] for ahead in range(8)]
	booked = {
		'id': 6,
		'room': {'id': 6, 'name': '스터디룸 06 (PC)'},
		'state': {'code': 'RESERVE', 'name': '예약'},
		'reservationTime': f'{days[2]} 14:00 ~ 16:00',
		'patron': {'name': '가상학생', 'memberNo': '20990000'},
		'companionNames': '가상친구',
	}
	return {
		ADDRESSES['days']: {'success': True, 'code': 'success.retrieved', 'data': {'reservableDates': days}},
		**{ADDRESSES['rooms'].format(day=day): _found(ROOMS) for day in days},
		ADDRESSES['mine']: _found([booked]),
		ADDRESSES['missed']: {
			'success': True,
			'code': 'success.retrieved',
			'data': {'currentNoShowCount': 1, 'limitNoShowCount': 3, 'currentNoDischargeCount': 0, 'limitNoDischargeCount': 3},
		},
		ADDRESSES['loans']: _found(
			[
				_loan(1, '등대지기의 한국어 수업', -12, 2, True),
				_loan(2, '항구 도시를 걷는 법', -17, -3, False),
				_loan(3, '바다를 건넌 낱말들', -10, 9, False, extended=1, waiting=1),
			]
		),
		ADDRESSES['holds']: _found(
			[
				{
					'id': 4,
					'biblio': {'id': 4, 'titleStatement': '섬마을 요리 노트'},
					'branchName': '중앙도서관',
					'dateCreated': _day(-6, '10:20:00'),
					'expiryDate': _day(1),
					'holdState': {'id': 2, 'name': '예약도서 도착'},
					'seqNo': 1,
				}
			]
		),
		ADDRESSES['blocks']: _found(
			[{'id': 5, 'blockMessage': '연체로 인한 대출정지', 'dateCreated': _day(-2, '00:10:00'), 'expiryDate': _day(3)}]
		),
		ADDRESSES['counts']: {'success': True, 'code': 'success.retrieved', 'data': {'charge': 3, 'hold': 1, 'overdued': 1}},
	}


async def get(path: str) -> tuple[int, object]:
	known = answers()
	return (200, known[path]) if path in known else (404, None)
