"""Korea's public holidays and observances, which the menu's calendar shows beside the university's own dates.

	from app.features.academic_calendar import holidays
	holidays.view()          # what GET /api/calendar adds; reads one file
	await holidays.update()  # reads both feeds now and saves them
	await holidays.keep()    # updates once a day, forever (the server's lifespan)

By hand: `uv run python -m app.features.academic_calendar.holidays`. The requests are free and carry nothing about the student or the
university.

holidays-kr alone decides which days are off. It republishes the government's yearly almanac (월력요항), substitute and
election days included, and has a year only once the almanac is out. Google's public calendar adds English names and the
observances. It must not decide a day off: on 2026-12-22 it lacked 6 February 2027 and had Seollal 2028 a day early.
"""

import asyncio
import logging
import re
from datetime import date, datetime, timedelta
from pathlib import Path

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from app.core.clock import KST
from app.core.saved_files import read_file, replace_file

from . import academic
from .academic import HOME, school_year

logger = logging.getLogger('calendar')

ALMANAC = 'https://holidays.hyunbin.page/basic.json'
GOOGLE = 'https://calendar.google.com/calendar/ical/{}.south_korea%23holiday%40group.v.calendar.google.com/public/basic.ics'
LOOK_EVERY = timedelta(hours=1)  # so a failure is tried again within the hour
STALE = timedelta(days=1)
RENAMED = {'섣달 그믐날': '한 해의 마지막 날'}  # Google puts the lunar year's last day on 31 December


class Day(BaseModel):
	day: date
	title: str
	title_en: str
	off: bool


class State(BaseModel):
	checked_at: datetime | None = None
	days: list[Day] = []


def view(home: Path = HOME) -> list[dict]:
	return [
		{'day': day.day.isoformat(), 'title': {'ko': day.title, 'en': day.title_en}, 'off': day.off} for day in load(home).days
	]


async def keep(home: Path = HOME) -> None:
	while True:
		try:
			checked = load(home).checked_at
			if checked is None or datetime.now(KST) - checked >= STALE:
				await update(home)
		except Exception:
			logger.exception('the public holidays were not updated')
		await asyncio.sleep(LOOK_EVERY.total_seconds())


async def update(home: Path = HOME, *, now: datetime | None = None, transport: httpx.AsyncBaseTransport | None = None) -> State:
	"""Replaces the saved days, or raises and leaves them as they were."""
	now = now or datetime.now(KST)
	saved = load(home).days
	async with httpx.AsyncClient(timeout=20, transport=transport) as client:
		almanac, google = await asyncio.gather(_almanac(client), _google(client), return_exceptions=True)
	if isinstance(almanac, BaseException):
		raise almanac
	this_year = now.astimezone(KST).year
	if lacking := {this_year, *(day.day.year for day in saved if day.off and day.day.year > this_year)} - {
		day.year for day in almanac
	}:
		raise ValueError(f'the almanac feed lacks {sorted(lacking)}')
	if isinstance(google, BaseException):
		logger.warning('the observances and English names stay as they were: %r', google)
		google = saved
	english = {day.day: day.title_en for day in google if day.off}
	days = [
		Day(day=day, title=', '.join(names), title_en=english.get(day, 'Public holiday'), off=True)
		for day, names in almanac.items()
	]
	days += [day for day in google if not day.off and day.day not in almanac]
	running = school_year(now)
	first = date(min([running, *academic.load(home).years]), 3, 1)  # the menu can go back to every saved year
	end = date(running + 3, 3, 1)  # further ahead than BUFS publishes
	state = State(checked_at=now, days=sorted((day for day in days if first <= day.day < end), key=lambda day: day.day))
	replace_file(home / 'holidays.json', state)
	logger.info('saved %d days off and %d observances', *(sum(day.off is off for day in state.days) for off in (True, False)))
	return state


async def _almanac(client: httpx.AsyncClient) -> dict[date, list[str]]:
	years = TypeAdapter(dict[str, dict[date, list[str]]]).validate_json((await _get(client, ALMANAC)).content)
	return {day: names for year in years.values() for day, names in year.items()}


async def _google(client: httpx.AsyncClient) -> list[Day]:
	"""The two languages are separate feeds, in which one holiday has two identifiers, so the day and the label match them."""
	korean, english = [
		_events((await _get(client, GOOGLE.format(lang))).text, public)
		for lang, public in (('ko', '공휴일'), ('en', 'Public holiday'))
	]
	return [
		Day(day=day, title=', '.join(RENAMED.get(name, name) for name in names), title_en=', '.join(english[day, off]), off=off)
		for (day, off), names in korean.items()
		if (day, off) in english
	]


async def _get(client: httpx.AsyncClient, url: str) -> httpx.Response:
	return (await client.get(url, follow_redirects=True)).raise_for_status()


def _events(ics: str, public: str) -> dict[tuple[date, bool], list[str]]:
	"""The names on each day, public holidays apart from observances. Google's own label opens with `public` for the first."""
	lines = re.sub(r'\r?\n[ \t]', '', ics)  # a long line goes on after a line break and a space
	found = {}
	for event in lines.split('BEGIN:VEVENT')[1:]:
		fields = dict(re.findall(r'^(DTSTART|SUMMARY|DESCRIPTION)[^:\r\n]*:([^\r\n]*)', event, re.MULTILINE))
		name, label = (re.sub(r'\\(.)', r'\1', fields.get(key, '')) for key in ('SUMMARY', 'DESCRIPTION'))
		day = datetime.strptime(fields['DTSTART'][:8], '%Y%m%d').date()
		found.setdefault((day, label.startswith(public)), []).append(name)
	if not found:
		raise ValueError('no events in the calendar feed')
	return found


def load(home: Path) -> State:
	"""A file that cannot be read counts as none. The feeds are free, and the next look writes it again."""
	try:
		return read_file(home / 'holidays.json', State) or State()
	except ValidationError:
		logger.warning('the saved public holidays cannot be read')
		return State()


if __name__ == '__main__':
	logging.basicConfig(level=logging.INFO, format='%(asctime)s %(name)s: %(message)s', datefmt='%H:%M')
	asyncio.run(update())
	for saved in load(HOME).days:
		print(saved.day, 'off' if saved.off else '   ', saved.title, '/', saved.title_en)
