"""Reads one student's loans and the study rooms from the library. A fixed table of reads, and nothing that changes anything."""

import asyncio
import contextlib
import re
from collections.abc import Awaitable, Callable
from datetime import date, datetime, timezone

from app.core.browser.container.reads import SignedOut, Unreadable, visible

from .shapes import Block, Booking, Fact, Hold, Listed, Loan, Missed, Room, Rooms, Shelf, Stretch

ADDRESSES = {
	'loans': '/pyxis-api/1/api/charges?offset=0&max=100',
	'holds': '/pyxis-api/1/api/holds?offset=0&max=100&isExpired=false',
	'blocks': '/pyxis-api/1/api/blocks?offset=0&max=1000',
	'counts': '/pyxis-api/1/api/my-activity-count?activity=charge,hold,overdued',
	# Study rooms. Only the day varies, and only a day that the library itself has just offered is put in.
	'days': '/pyxis-api/1/api/room-floors-and-chargeable-dates?roomTypeId=1',
	'rooms': '/pyxis-api/1/api/rooms?roomTypeId=1&smufMethodCode=PC&hopeDate={day}',
	# Read with GET, this is the list of the student's own bookings.
	'mine': '/pyxis-api/1/api/room-charges',
	'missed': '/pyxis-api/api/room-no-show-count',
}
SHELF = ('loans', 'holds', 'blocks', 'counts')
# The site's own program writes a booking as 2026-12-25 14:00 ~ 16:00, with a second date when it ends on another day.
BOOKED = re.compile(r'(\d{4}-\d\d-\d\d) (\d\d):(\d\d) ~ (?:(\d{4}-\d\d-\d\d) )?(\d\d):(\d\d)')
# How the library's own count names each list. It has none for sanctions.
COUNTED = {'loans': 'charge', 'holds': 'hold'}

# One GET. It returns the status and the decoded JSON, or raises OSError when the library cannot be reached.
Get = Callable[[str], Awaitable[tuple[int, object]]]


def _text(value: object) -> str | None:
	return ' '.join(visible(value).split())[:300].strip() or None if isinstance(value, str) else None


def _count(value: object) -> int | None:
	return value if type(value) is int and 0 <= value <= 100_000 else None


def _flag(value: object) -> bool | None:
	return value if isinstance(value, bool) else None


def _day(value: object) -> date | None:
	"""The library writes 2026-12-25 23:59:59 in Korean time, so the day needs no conversion."""
	with contextlib.suppress(ValueError):
		return date.fromisoformat(value[:10]) if isinstance(value, str) else None
	return None


def _inside(row: dict, part: str, name: str) -> object:
	held = row.get(part)
	return held.get(name) if isinstance(held, dict) else None


def _loan(row: dict) -> Loan | None:
	loan = Loan(
		title=_text(_inside(row, 'biblio', 'titleStatement')),
		due=_day(row.get('dueDate')),
		charged=_day(row.get('chargeDate')),
		# Despite its name, the library's own page takes this for "can be extended".
		extend=_flag(row.get('isRenewed')),
		extended=_count(row.get('renewCnt')),
		waiting=_count(row.get('holdCnt')),
	)
	return loan if loan.title or loan.due else None


def _hold(row: dict) -> Hold | None:
	hold = Hold(
		title=_text(_inside(row, 'biblio', 'titleStatement')),
		state=_text(_inside(row, 'holdState', 'name')),
		until=_day(row.get('expiryDate')),
		order=_count(row.get('seqNo')),
	)
	return hold if hold.title or hold.state else None


def _block(row: dict) -> Block | None:
	block = Block(
		reason=_text(row.get('blockMessage')),
		first=_day(row.get('dateCreated')),
		last=_day(row.get('expiryDate')),
	)
	return block if block.reason or block.last else None


ROWS: dict[str, Callable[[dict], Fact | None]] = {'loans': _loan, 'holds': _hold, 'blocks': _block}


def _listed(name: str, data: dict | None, counts: dict) -> Listed | None:
	"""The rows of one answer. None when they cannot be told, which is never the same as an empty list."""
	if data is None:
		return None
	given, total = data.get('list'), _count(data.get('totalCount'))
	if not isinstance(given, list) or total is None:
		return None
	rows = tuple(row for item in given if isinstance(item, dict) and (row := ROWS[name](item)))
	known = {total, _count(counts.get(COUNTED[name]))} if name in COUNTED else {total}
	# Something is there, and not one row of it could be read.
	if not rows and (given or any(known)):
		return None
	return Listed(whole=len(rows) == len(given) and known == {len(rows)}, rows=rows)


def _clock(minutes: int) -> str:
	return f'{minutes // 60:02}:{minutes % 60:02}'


def _free(time_line: object) -> tuple[Stretch, ...] | None:
	"""The free stretches of one room's day, or None when the time line is not the shape the library's form reads.

	It is a list of hours, each with six slots of ten minutes, and the place of a slot gives its minute. Hour 24 and above
	is after midnight. The form lets a booking start at a slot whose class is empty and which is selectable. A booking may
	end where the next slot begins, whatever that slot is.
	"""
	if not isinstance(time_line, list) or not time_line:
		return None
	found: list[list[int]] = []
	before = -1
	for entry in time_line:
		hour, slots = (entry.get('hour'), entry.get('minutes')) if isinstance(entry, dict) else (None, None)
		if type(hour) is not int or not before < hour <= 47 or not isinstance(slots, list) or len(slots) != 6:
			return None
		before = hour
		for place, slot in enumerate(slots):
			if not isinstance(slot, dict) or not isinstance(slot.get('class'), str) or _flag(slot.get('selectable')) is None:
				return None
			if slot['class'] or not slot['selectable']:
				continue
			start = hour * 60 + place * 10
			if found and found[-1][1] == start:
				found[-1][1] = start + 10
			else:
				found.append([start, start + 10])
	return tuple(Stretch(first=_clock(first), last=_clock(last)) for first, last in found)


def _room(row: dict) -> Room | None:
	number, name, open_ = row.get('id'), _text(row.get('name')), _flag(row.get('isChargeable'))
	free = _free(row.get('timeLine')) if open_ else ()
	if type(number) is not int or not 1 <= number <= 1_000_000 or not name or open_ is None or free is None:
		return None
	return Room(
		id=number,
		name=name,
		floor=_text(_inside(row, 'floor', 'label')),
		least=_count(row.get('minQuota')),
		most=_count(row.get('maxQuota')),
		open=open_,
		why=None if open_ else _text(row.get('unableMessage')),
		free=free,
	)


def _when(value: object) -> dict:
	blank = {'day': None, 'first': None, 'last': None}
	found = BOOKED.fullmatch(value.strip()) if isinstance(value, str) else None
	if not found:
		return blank
	start_day, hour, minute, end_day, end_hour, end_minute = found.groups()
	day = _day(start_day)
	over = (_day(end_day) - day).days if day and end_day and _day(end_day) else 0
	first, last = int(hour) * 60 + int(minute), over * 1440 + int(end_hour) * 60 + int(end_minute)
	if not day or over not in (0, 1) or int(minute) % 10 or int(end_minute) % 10 or not first < last <= 2880:
		return blank
	return {'day': day, 'first': _clock(first), 'last': _clock(last)}


def _booking(row: dict) -> Booking | None:
	"""Only the room, the time and the state. The record also names the student and the companions."""
	room = _text(_inside(row, 'room', 'name'))
	return Booking(room=room, state=_text(_inside(row, 'state', 'name')), **_when(row.get('reservationTime'))) if room else None


def _mine(data: dict | None) -> Listed[Booking] | None:
	given = data.get('list') if data else None
	if not isinstance(given, list):
		return None
	rows = tuple(row for item in given if isinstance(item, dict) and (row := _booking(item)))
	if given and not rows:
		return None
	return Listed[Booking](whole=len(rows) == len(given) and data.get('totalCount') in (None, len(rows)), rows=rows)


def _missed(data: dict | None) -> Missed | None:
	count = _count(data.get('currentNoShowCount')) if data else None
	return None if count is None else Missed(count=count, limit=_count(data.get('limitNoShowCount')))


class Site:
	"""One signed-in student. The transport is given, so tests and the demonstration need no network."""

	def __init__(self, get: Get):
		self._get = get

	async def signed_in(self) -> bool:
		with contextlib.suppress(SignedOut, Unreadable):
			await self._read('counts')
			return True
		return False

	async def shelf(self) -> Shelf:
		found = dict(zip(SHELF, await asyncio.gather(*map(self._part, SHELF))))
		lists = {name: _listed(name, found[name], found['counts'] or {}) for name in ROWS}
		if not any(lists.values()):
			raise Unreadable
		return Shelf(taken=datetime.now(timezone.utc), **lists)

	async def rooms(self, day: date) -> Rooms:
		"""The study rooms of one day. A day the library does not offer gives the next one it does."""
		given = (await self._read('days')).get('reservableDates')
		days = sorted({found for value in given if (found := _day(value))})[:31] if isinstance(given, list) else []
		if not days:
			raise Unreadable
		day = next((offered for offered in days if offered >= day), days[0])
		data, mine, missed = await asyncio.gather(self._read('rooms', day=day), self._part('mine'), self._part('missed'))
		listed = data.get('list')
		if not isinstance(listed, list):
			raise Unreadable
		rows = tuple(room for item in listed if isinstance(item, dict) and (room := _room(item)))
		# The university has study rooms, so an answer without one is not believed.
		if not rows:
			raise Unreadable
		return Rooms(
			taken=datetime.now(timezone.utc),
			day=day,
			days=tuple(days),
			whole=len(rows) == len(listed) and data.get('totalCount') in (None, len(rows)),
			rows=rows,
			mine=_mine(mine),
			missed=_missed(missed),
		)

	async def _part(self, name: str) -> dict | None:
		with contextlib.suppress(Unreadable):
			return await self._read(name)
		return None

	async def _read(self, name: str, **part: date) -> dict:
		"""The data of one answer. The library sends every answer as HTTP 200 and tells them apart in the body."""
		try:
			status, body = await self._get(ADDRESSES[name].format(**part))
		except OSError:
			raise Unreadable from None
		answer = body if status == 200 and isinstance(body, dict) else {}
		if answer.get('code') == 'error.authentication.needLogin':
			raise SignedOut
		if answer.get('success') is True:
			if answer.get('code') == 'success.noRecord':
				return {'list': [], 'totalCount': 0}
			if isinstance(answer.get('data'), dict):
				return answer['data']
		raise Unreadable
