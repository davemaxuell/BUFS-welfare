"""The library card, step by step: agree, sign in, see the loans or the study rooms. It never calls a model."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Literal

from pydantic import UUID4, Field, model_validator

from student_portal.access import Input
from student_portal.records.workflow import SIGN_IN_SECONDS
from student_portal.sessions import Conflict
from student_portal.visit import Visit

from .bridge import LibraryBrowser
from .shapes import Rooms, Shelf

KST = timezone(timedelta(hours=9))
UNTITLED = {'ko': '제목 없는 자료', 'en': 'Untitled item'}


class StartLibrary(Input):
	op: Literal['start_library']
	language: Literal['en', 'ko']
	# The tab that the card reads after the sign-in.
	first: Literal['loans', 'rooms'] = 'loans'


class LibraryCommand(Input):
	op: Literal['library']
	message_id: UUID4
	step: UUID4
	action: Literal['connect', 'resume', 'refresh', 'loans', 'rooms']
	# Null is today in Korea.
	day: str | None = Field(default=None, pattern=r'^[0-9]{4}-[0-9]{2}-[0-9]{2}$')

	@model_validator(mode='after')
	def check_day(self):
		if self.day is not None:
			if self.action != 'rooms':
				raise ValueError('Only the study rooms have a day.')
			date.fromisoformat(self.day)
		return self


@dataclass(repr=False)
class Library(Visit):
	"""The library card. It keeps nothing of what it reads."""

	factory: Callable[[], LibraryBrowser]
	bridge: LibraryBrowser | None = None
	# What is on the student's screen, so that checking again reads the same thing.
	tab: Literal['loans', 'rooms'] = 'loans'
	day: date | None = None

	async def advance(self, command: LibraryCommand) -> dict:
		if self.step != command.step:
			raise Conflict
		await self.check()
		match self.stage, command.action:
			case 'consent', 'connect':
				return await self.connect(SIGN_IN_SECONDS)
			case 'waiting', 'resume':
				return await self.resume() or await self.look()
			case 'ready', 'refresh':
				return await self.look()
			case 'ready', 'loans' | 'rooms':
				self.tab = command.action
				if command.action == 'rooms':
					self.day = command.day and date.fromisoformat(command.day)
				return await self.look()
		raise Conflict

	async def look(self) -> dict:
		self.progress = 'reading'
		if self.tab == 'rooms':
			rooms = await self.bridge.rooms(self.day or datetime.now(KST).date())
			await self.check()
			return self.view('ready', **({'rooms': room_page(rooms)} if rooms else {'issue': 'unread'}))
		shelf = await self.bridge.shelf()
		await self.check()
		return self.view('ready', **({'shelf': page(shelf, self.language)} if shelf else {'issue': 'unread'}))


def page(shelf: Shelf, language: str) -> dict:
	"""One reading as the card shows it. Days are counted in Korea, and the book due first comes first."""
	shown = shelf.model_dump(mode='json')
	shown['taken'] = _stamp(shelf.taken)
	today = shelf.taken.astimezone(KST).date()
	for listed in (shown['loans'], shown['holds']):
		for row in listed['rows'] if listed else ():
			row['title'] = row['title'] or UNTITLED[language]
	if loans := shown['loans']:
		for row in loans['rows']:
			row['days'] = (date.fromisoformat(row['due']) - today).days if row['due'] else None
		loans['rows'].sort(key=lambda row: (row['due'] is None, row['due']))
	return shown


def room_page(rooms: Rooms) -> dict:
	"""One day's reading as the card shows it. What has passed in Korea, by the server's clock, is left out."""
	shown = rooms.model_dump(mode='json')
	shown['taken'] = _stamp(rooms.taken)
	now = rooms.taken.astimezone(KST)
	shown['days'] = [day for day in shown['days'] if date.fromisoformat(day) >= now.date()]
	# The first ten-minute slot of the shown day that has not begun yet.
	since = now - datetime(rooms.day.year, rooms.day.month, rooms.day.day, tzinfo=KST)
	slot = max(0, -(-since // timedelta(minutes=10))) * 10
	passed = f'{slot // 60:02}:{slot % 60:02}'
	for row in shown['rows']:
		row['free'] = [
			{'first': max(free['first'], passed), 'last': free['last']} for free in row['free'] if free['last'] > passed
		]
	return shown


def _stamp(taken: datetime) -> str:
	return f'{taken.astimezone(timezone.utc):%Y-%m-%dT%H:%M:%SZ}'
