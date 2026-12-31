"""The dormitory's public notices and weekly menu (dorm.bufs.ac.kr), read from the JSON behind them.

The pages draw both with a script, so they show nothing to the page reader. The site answers them to a form POST, and
`READ_BY_POST` names the only addresses a POST may go to. The names of writers are never fields. A board other than the
notices is named as not read, because students write there under their own names. Nothing here signs in.
"""

from __future__ import annotations

import asyncio
import html
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Literal, TypeVar
from urllib.parse import parse_qs

import httpx
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

from .library import Entry

HOST = 'dorm.bufs.ac.kr'
SITE = f'https://{HOST}'
NOTICES = f'{SITE}/60/6010.do'
MENU = f'{SITE}/60/6050.do'
QUESTIONS = f'{SITE}/60/6030.do'
NOTICE = f'{SITE}/bbs/getBbsWriteView.do'  # the site's own address of one notice
NEXT_MENU = f'{SITE}/food/getWMLastNext.do'  # the site's own address of another week

NOTICE_LIST = f'{SITE}/bbs/getBbsList.do'
NOTICE_TEXT = f'{SITE}/bbs/getBbsView.do'
WEEK_MENU = f'{SITE}/food/getWeeklyMenu.do'
READ_BY_POST = frozenset({NOTICE_LIST, NOTICE_TEXT, WEEK_MENU})

CAMPUS = 'BU'  # the site's mark for this university, in every request
BOARD = 'notice'
DORMS = {'happy': '제1외성생활관', 'whesung': '제2외성생활관'}  # the two tabs of the notice page
WEEKDAYS = '월화수목금토일'
PICTURES = ('.gif', '.jpeg', '.jpg', '.png', '.webp')

Post = Callable[[str, dict[str, str]], Awaitable[bytes]]  # one public form POST; its own errors pass through
Text = Annotated[str, BeforeValidator(lambda value: '' if value is None else value)]  # an empty field can come as null


class Unreadable(Exception):
	"""The site answered with something that is not the page. Never read as a board without notices."""


@dataclass(frozen=True)
class DormPage:
	url: str
	title: str
	entries: tuple[Entry, ...] = ()
	markup: str = ''  # one notice as HTML
	pictures: tuple[str, ...] = ()  # addresses of the pictures that are attached to it
	files: tuple[tuple[str, str], ...] = ()  # name and address of its other attachments
	unseen: tuple[str, ...] = ()
	with_page: bool = False  # the page at `url` says more than the data does, such as the meal times


class _Wire(BaseModel):
	model_config = ConfigDict(hide_input_in_errors=True)


class _Row(_Wire):
	seq: int
	subject: str
	regdate: date
	topflag: Literal['Y', 'N']


class _Total(_Wire):
	cnt: int


class _Board(_Wire):
	pinned: list[_Row] = Field(alias='topList')
	newest: list[_Row] = Field(alias='list')
	total: list[_Total] = Field(alias='totalCount', min_length=1)


class _Lists(_Wire):
	root: list[_Board] = Field(min_length=1)


class _Notice(_Wire):
	seq: int
	board: Literal['notice'] = Field(alias='BBS_ID')  # an answer from another board is refused
	subject: str
	regdate: date
	sebu_gubun: Text = ''
	contents: Text = ''
	file_name1: Text = ''
	file_name2: Text = ''
	file_name3: Text = ''
	file_name4: Text = ''
	file_name5: Text = ''


class _Notices(_Wire):
	root: list[_Notice] = Field(min_length=1)


class _Day(_Wire):
	day: date
	morning: Text
	noon: Text
	evening: Text


class _Step(_Wire):
	go: str
	mon_date: date | None = None


class _Week(_Wire):
	rows: list[dict[str, str | int | None]] = Field(alias='WEEKLYMENU')  # one row holds seven days, in numbered fields
	steps: list[_Step] = Field(alias='LASTNEXT')


class _Weeks(_Wire):
	root: list[_Week] = Field(min_length=1)


T = TypeVar('T', bound=BaseModel)


def _typed(model: type[T], data: object, what: str) -> T:
	try:
		return model.model_validate_json(data) if isinstance(data, bytes) else model.model_validate(data)
	except ValidationError:
		raise Unreadable(f'{what} did not come in the expected form') from None


def _words(text: str) -> str:
	"""The site stores a quotation mark with a backslash and takes it out on the page."""
	return ' '.join(html.unescape(text.replace('\\"', '"')).split())


def _asked(url: str) -> tuple[str, int]:
	"""Which page of the site an address opens, however it is written, and the number of a notice. ('', 0) for any other."""
	other = ('', 0)
	try:
		asked = httpx.URL(url)
	except httpx.InvalidURL:
		return other
	# The whole authority must be the host, so a user name or a port is refused.
	if asked.scheme not in ('http', 'https') or asked.netloc.decode() != HOST or asked.userinfo:
		return other
	query = parse_qs(asked.query.decode())
	boards = query.get('bbs_id', [])
	if any(board != BOARD for board in boards):
		return QUESTIONS, 0
	address = SITE + re.sub(r';[^/]*|/(?=/)', '', asked.path)
	if address == NOTICE:
		seq = query.get('seq', [''])[0]
		return (NOTICE, int(seq)) if boards and seq.isascii() and seq.isdecimal() else other
	return (address, 0) if address in (NOTICES, MENU, QUESTIONS) else other


def reads(url: str) -> bool:
	"""Whether this is the notice list, one notice, the weekly menu or a board that is named as not read."""
	return _asked(url) != ('', 0)


def notice_url(seq: int) -> str:
	return f'{NOTICE}?seq={seq}&bbs_locgbn={CAMPUS}&bbs_id={BOARD}'


async def read(post: Post, url: str) -> DormPage:
	"""The page at an address that `reads` accepts. Raises Unreadable."""
	page, seq = _asked(url)
	if page == NOTICES:
		return await _notices(post)
	if page == NOTICE:
		return await _notice(post, seq)
	if page == MENU:
		return await _menu(post)
	if page == QUESTIONS:
		return DormPage(url, '기숙사 게시판', unseen=('this board was not read: students write there under their own names',))
	raise Unreadable(f'{url}: not a dormitory page that is read')


async def _notices(post: Post) -> DormPage:
	"""What the two tabs of the page show: each dormitory's pinned notices and its newest ones."""

	async def board(dorm: str) -> _Board:
		form = {'cPage': '1', 'rows': '10', 'bbs_locgbn': CAMPUS, 'bbs_id': BOARD, 'sebu_gubun': dorm}
		return _typed(_Lists, await post(NOTICE_LIST, form), 'the notice list').root[0]

	listed: dict[int, _Row] = {}
	dorms: dict[int, list[str]] = {}
	unseen = []
	for name, found in zip(DORMS.values(), await asyncio.gather(*map(board, DORMS)), strict=True):
		rows = {row.seq: row for row in (*found.pinned, *found.newest)}
		if not rows:
			unseen.append(f'{name}: the site listed no notice, so its notices are unknown')
			continue
		unseen.append(f'{name}: {len(rows)} of {found.total[0].cnt} notices are listed, the pinned and the newest ones')
		for seq, row in rows.items():
			listed[seq] = row
			dorms.setdefault(seq, []).append(name)
	if not listed:
		raise Unreadable('the site listed no notice for either dormitory')
	entries = []
	for row in sorted(listed.values(), key=lambda row: (row.regdate, row.seq), reverse=True):
		title, where = _words(row.subject), ', '.join(dorms[row.seq])
		pin = ' · 상단 고정' if row.topflag == 'Y' else ''
		text = f'{title}\n게시일: {row.regdate} · 대상: {where}{pin}'
		entries.append(Entry(f'{row.regdate} · {where} · {title}', text, notice_url(row.seq)))
	return DormPage(NOTICES, '부산외국어대학교 기숙사 공지사항 (새 글 순)', tuple(entries), unseen=tuple(unseen))


async def _notice(post: Post, seq: int) -> DormPage:
	form = {'seq': str(seq), 'bbs_locgbn': CAMPUS, 'bbs_id': BOARD}
	notice = _typed(_Notices, await post(NOTICE_TEXT, form), 'the notice').root[0]
	if notice.seq != seq:
		raise Unreadable('the site answered with another notice')
	title = _words(notice.subject)
	names = (notice.file_name1, notice.file_name2, notice.file_name3, notice.file_name4, notice.file_name5)
	download = f'{SITE}/bbs/file_Download.do?seq={seq}&bbs_locgbn={CAMPUS}&bbs_id={BOARD}&fileseq='
	attached = [(name, f'{download}{number}') for number, name in enumerate(names, 1) if name]
	where = DORMS.get(notice.sebu_gubun)
	facts = f'게시일: {notice.regdate}' + (f' · 대상: {where}' if where else '')
	# As the page does with the stored text before it shows it.
	body = notice.contents.replace('\\"', '"').replace('\\n', '')
	markup = (
		f'<html><head><meta charset="utf-8"><title>{html.escape(title)}</title></head><body><article>'
		f'<h1>{html.escape(title)}</h1><p>{html.escape(facts)}</p>{body}</article></body></html>'
	)
	written = '<img' in body or _words(re.sub(r'<[^>]*>', ' ', body))
	return DormPage(
		notice_url(seq),
		title,
		markup=markup,
		pictures=tuple(url for name, url in attached if name.lower().endswith(PICTURES)),
		files=tuple((name, url) for name, url in attached if not name.lower().endswith(PICTURES)),
		unseen=() if written or attached else ('the site sent neither text nor a file for this notice',),
	)


def _day(row: dict[str, str | int | None], number: int) -> _Day:
	"""One of the seven days of a row. A field that is missing altogether means that the site has changed."""
	fields = {'day': 'fo_date', 'morning': 'fo_menu_mor', 'noon': 'fo_menu_lun', 'evening': 'fo_menu_eve'}
	return _typed(
		_Day, {key: row[name] for key, field in fields.items() if (name := f'{field}{number}') in row}, 'the weekly menu'
	)


async def _menu(post: Post) -> DormPage:
	"""This week, and the next one when the site names it, a day at a time."""

	async def week(monday: str) -> tuple[list[_Day], list[_Step]]:
		form = {'locgbn': CAMPUS, 'sch_date': monday}
		found = _typed(_Weeks, await post(WEEK_MENU, form), 'the weekly menu').root[0]
		return [_day(row, number) for row in found.rows for number in range(1, 8)], found.steps

	unseen = []
	days, steps = await week('')
	weeks = [(days, MENU)]
	for step in steps:
		if step.go == 'next_mon' and step.mon_date:
			try:
				days, _ = await week(f'{step.mon_date}')
			except Exception:  # an error of the request too. This week's menu stands without the next one
				unseen.append(f'the menu of the week from {step.mon_date} could not be read')
				continue
			weeks.append((days, f'{NEXT_MENU}?sch_date={step.mon_date}&locgbn={CAMPUS}'))
	entries = []
	for days, address in weeks:
		if not days:
			unseen.append('the site sent no menu for a week, so that menu is unknown')
		for day in days:
			meals = (('조식', day.morning), ('중식', day.noon), ('석식', day.evening))
			lines = [f'{meal}: {_words(dishes)}' for meal, dishes in meals if dishes.strip()]
			label = f'{day.day} ({WEEKDAYS[day.day.weekday()]}) 기숙사 식단'
			if lines:
				entries.append(Entry(label, '\n'.join((label, *lines)), address))
			else:
				unseen.append(f'{day.day}: no menu is entered on the site')
	return DormPage(MENU, '부산외국어대학교 기숙사 주간식단표', tuple(entries), unseen=tuple(unseen), with_page=True)
