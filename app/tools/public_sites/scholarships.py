"""Scholarships from outside BUFS, read from the monthly file of the Korea Student Aid Foundation (한국장학재단).

The Foundation publishes the file at data.go.kr, free for any use. Its own search page shows the same scholarships and many
newer ones. So every page here has an address of that search, where a student can check what an agent read. The app itself never
asks that search. docs/decisions/outside-scholarships.md says why.
"""

from __future__ import annotations

import asyncio
import csv
import io
import logging
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Annotated
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError

from app.core.clock import seoul_now
from app.core.saved_files import read_file, replace_file

from .library import Entry

log = logging.getLogger(__name__)

SOURCE = '교외장학금'  # its name among the search sources
TITLE = '교외 장학금 목록'

NEWEST = 'https://www.data.go.kr/tcs/dss/selectFileDataDownload.do?publicDataPk=15028252'  # names the newest file
DOWNLOAD = 'https://www.data.go.kr/cmm/cmm/fileDownload.do?fileDetailSn=1&insertDataPrcus=N&atchFileId='
KEPT = timedelta(hours=12)  # after that the app asks whether there is a newer file
REST = timedelta(hours=1)  # before it asks again when that failed and an older file is at hand
SHOWN = 20  # scholarships on the page of one name

# The Foundation's search for students. It opens by its address alone and looks for `searchStr` in both names and in the place.
HOST = 'portal.kosaf.go.kr'
SEARCH = f'https://{HOST}/CO/jspAction.do'
PAGE = {
	'forwardPage': 'pt/sm/cstmdsgngoods/PTSMCstmDsgnGoods_10M',
	'beanName': 'PTSMCstmDsgnGoodsSVC',
	'methodName': 'getItgnSrchCstmDsgnGoodsList',
	'inputVOName': 'kr.go.kosaf.portal.pt.sm.cstmdsgngoods.svc.PTSMCstmDsgnGoodsSVO',
	'ignoreSession': 'Y',
	'sorting': '01',  # the latest deadline first. By itself it would begin with what has closed.
}
SAME_SEARCH = ('beanName', 'methodName')  # its searches for study abroad and for pupils have another bean

# The headings of the file that decide whether a scholarship fits a student, each with its short name on the list.
ON_THE_LIST = {
	'학자금유형구분': '유형',
	'지원내역 상세내용': '지원',
	'대학구분': '대학',
	'학년구분': '학년',
	'학과구분': '학과',
	'성적기준 상세내용': '성적',
	'소득기준 상세내용': '소득',
	'특정자격 상세내용': '자격',
	'지역거주여부 상세내용': '지역',
	'추천필요여부 상세내용': '추천',
	'자격제한 상세내용': '자격제한',
}
HOMEPAGE = '홈페이지 주소'
# What a student needs next. In spring the list would be too long for its readers with it, so only the page of a name shows it.
ONLY_BY_NAME = (
	'상품구분',
	'선발인원 상세내용',
	'선발방법 상세내용',
	'제출서류 상세내용',
	HOMEPAGE,
)
NO_LIMIT = '제한없음'
LIMITS = ('특정대학', '특정학과', '연령제한')  # choices that still say something beside it
NOTHING = ('', '해당없음', NO_LIMIT)
# These columns hold several choices with nothing between them, such as 대학2학기대학3학기.
CHOICES = {
	'대학구분': re.compile(
		'4년제|전문대학원|전문대|기술대학|원격대학|일반대학원|학점은행제 대학|해외대학|특정대학|제한없음|해당없음'
	),
	'학년구분': re.compile('대학신입생|대학[1-9]학기(?:이상)?|석사신입생|석사2학기이상|박사과정|연령제한|제한없음|해당없음'),
	'학과구분': re.compile('[가-힣]+?계열|특정학과|제한없음|해당없음'),
}
SEE_ALSO = re.compile('※ 자세한 사항은 [^○※]*(?:참고|참조)')  # ends most texts and says nothing about the scholarship
SEE_NOTICE = '공고 참고'  # for a condition that says nothing else

Get = Callable[[str], Awaitable[bytes]]  # one public GET; its own errors pass through


class Unreadable(Exception):
	"""The portal answered with something that is not the file. Never read as a list without scholarships."""


@dataclass(frozen=True)
class Scholarship:
	"""One line of the file. `said` is what an agent judges: the text under each heading."""

	organisation: str
	name: str
	opens: date
	closes: date
	said: dict[str, str]

	@property
	def title(self) -> str:
		return f'{self.organisation} · {self.name}'


@dataclass(frozen=True)
class Listed:
	"""One scholarship on the list: what decides whether it fits, and where the rest stands."""

	organisation: str
	title: str
	text: str
	url: str  # the page of its organisation


@dataclass(frozen=True)
class ScholarshipPage:
	url: str
	title: str
	head: str = ''  # what every reader of a part of the list has to know
	listed: tuple[Listed, ...] = ()
	entries: tuple[Entry, ...] = ()  # the scholarships with one name, each with its whole text
	homepages: tuple[str, ...] = ()  # as the file writes them, so not each is an address
	unseen: tuple[str, ...] = ()


@dataclass(frozen=True)
class _File:
	number: str
	day: date  # what was announced later is not in it
	data: bytes
	rows: tuple[Scholarship, ...]
	broken: int
	look_again: datetime


class _Saved(BaseModel):
	"""The file as it came. Each start reads it with the code of its own day, so a repair here does not wait for a newer file."""

	model_config = ConfigDict(ser_json_bytes='base64', val_json_bytes='base64')

	number: str
	day: date
	data: bytes


class _Wire(BaseModel):
	model_config = ConfigDict(hide_input_in_errors=True)


class _About(_Wire):
	# The name ends with the day of the data, such as 한국장학재단_학자금지원정보(대학생)_20261215.
	day: Annotated[date, BeforeValidator(lambda name: datetime.strptime(name[-8:], '%Y%m%d').date())] = Field(alias='dataNm')


class _Newest(_Wire):
	number: str = Field(alias='atchFileId', pattern=r'^\w+$')
	about: _About = Field(alias='fileDataRegistVO')


def results_url(words: str = '') -> str:
	"""The Foundation's search for students: every scholarship, or those with these words in their own or their organisation's name."""
	return f'{SEARCH}?{urlencode(PAGE | ({"searchStr": words} if words else {}), quote_via=quote, safe="/")}'


def _words(url: str) -> str | None:
	"""The words that an address of the search looks for, '' for every scholarship. None for any other address."""
	try:
		parts = urlsplit(url)
	except ValueError:
		return None
	# The whole authority must be the host, so a user name or a port is refused.
	if parts.scheme not in ('http', 'https') or f'https://{parts.netloc.lower()}{parts.path}' != SEARCH:
		return None
	query = parse_qs(parts.query)
	if any(query.get(name) != [PAGE[name]] for name in SAME_SEARCH):
		return None
	return ' '.join(query.get('searchStr', [''])[0].split())


def reads(url: str) -> bool:
	"""Whether this is the Foundation's search, which is answered here from the file."""
	return _words(url) is not None


async def read(get: Get, url: str) -> ScholarshipPage:
	"""The page at an address that `reads` accepts. Raises Unreadable."""
	file = await _newest(get)
	words = _words(url)
	return _by_name(file, words) if words else _list(file)


# ───────────────────────────────────────────── the file

_kept: _File | None = None


async def keep(get: Get, file: Path) -> None:
	"""Begins with the list from before the restart, then looks twice a day for a newer one and saves it. So no question waits for
	the portal, and a portal that fails after a restart takes nothing away."""
	global _kept
	_kept = await asyncio.to_thread(_before, file)
	saved = _kept and _kept.number
	while True:
		try:
			newest = await _newest(get)
			if newest.number != saved:
				await asyncio.to_thread(replace_file, file, _Saved(number=newest.number, day=newest.day, data=newest.data))
				saved = newest.number
		except Exception as error:
			log.warning('The list of scholarships was not loaded or saved (%s)', type(error).__name__)
		pause = _kept.look_again - seoul_now() if _kept else REST
		await asyncio.sleep(pause.total_seconds())


def _before(file: Path) -> _File | None:
	"""A file that cannot be read counts as none, because the portal still has it."""
	try:
		if saved := read_file(file, _Saved):
			return _File(saved.number, saved.day, saved.data, *_parsed(saved.data), look_again=seoul_now())
	except (ValidationError, OSError, Unreadable) as error:
		log.warning('The saved list of scholarships cannot be read (%s)', type(error).__name__)
	return None


async def _newest(get: Get) -> _File:
	"""The newest file, kept in memory. While the portal does not answer, an older one has to do."""
	global _kept
	now = seoul_now()
	if _kept and now < _kept.look_again:
		return _kept
	try:
		_kept = await _load(get, _kept, now + KEPT)
	except Exception as error:  # an error of the request too
		# Otherwise only the day on the list, or its absence, would show that the portal has changed.
		log.warning('The list of scholarships could not be renewed (%s)', type(error).__name__)
		if not _kept:
			raise
		_kept = replace(_kept, look_again=now + REST)
	return _kept


async def _load(get: Get, old: _File | None, look_again: datetime) -> _File:
	try:
		newest = _Newest.model_validate_json(await get(NEWEST))
	except ValidationError:
		raise Unreadable('the portal did not name its newest list in the expected form') from None
	if old and old.number == newest.number:
		return replace(old, look_again=look_again)
	data = await get(f'{DOWNLOAD}{newest.number}')
	rows, broken = await asyncio.to_thread(_parsed, data)
	return _File(newest.number, newest.about.day, data, rows, broken, look_again)


def _parsed(data: bytes) -> tuple[tuple[Scholarship, ...], int]:
	"""Every line that could be read, and how many could not."""
	try:
		table = list(csv.DictReader(io.StringIO(data.decode('cp949')), restval=''))
	except (UnicodeDecodeError, csv.Error):
		table = []
	rows = []
	for line in table:
		try:
			rows.append(
				Scholarship(
					organisation=_plain(line['운영기관명']),
					name=_plain(line['상품명']),
					opens=date.fromisoformat(line['모집시작일']),
					closes=date.fromisoformat(line['모집종료일']),
					said={heading: _said(heading, line[heading]) for heading in (*ON_THE_LIST, *ONLY_BY_NAME)},
				)
			)
		except (KeyError, ValueError):  # a heading that has changed is missing in every line, a date that is none only in its own
			continue
	if not rows:
		raise Unreadable('the list of scholarships did not come in the expected form')
	return tuple(rows), len(table) - len(rows)


def _plain(text: str) -> str:
	"""The file writes the points of a list without a space before their marks."""
	return ' '.join(re.sub('([○※])', r' \1 ', text).split())


def _said(heading: str, text: str) -> str:
	if heading in CHOICES:
		return _chosen(CHOICES[heading], text)
	return _homepage(_plain(text)) if heading == HOMEPAGE else _plain(text)


def _homepage(address: str) -> str:
	"""The files of today have lost every question mark. An address that had one leads to the start page of its site instead."""
	lost = '=' in address and '?' not in address and urlsplit(address).netloc
	return urljoin(address, '/') if lost else address


def _chosen(known: re.Pattern[str], text: str) -> str:
	"""The choices with a mark between them, and terms in a row as 2~4학기."""
	bare = re.sub(r'\([^)]*\)', '', text)
	found = known.findall(bare)
	if ''.join(found) != bare:
		return _plain(text)  # a choice that is new to us
	if NO_LIMIT in found:
		# Nearly all the others are ticked as well then.
		found = [NO_LIMIT, *(choice for choice in found if choice in LIMITS)]
	names = [choice.removeprefix('대학') for choice in found]
	terms = [name for name in names if re.match('[1-9]학기', name)]
	numbers = [int(term[0]) for term in terms]
	if len(terms) > 1 and numbers == list(range(numbers[0], numbers[0] + len(terms))):
		names = [*(name for name in names if name not in terms), f'{numbers[0]}~{terms[-1]}']
	return '·'.join(names)


# ───────────────────────────────────────────── the pages


def _period(scholarship: Scholarship, today: date) -> str:
	state = '접수 전' if today < scholarship.opens else '접수 중' if today <= scholarship.closes else '마감'
	return f'접수 {scholarship.opens} ~ {scholarship.closes} ({state})'


def _conditions(scholarship: Scholarship, today: date) -> str:
	said = []
	for heading, name in ON_THE_LIST.items():
		whole = scholarship.said[heading]
		text = SEE_ALSO.sub('', whole).strip('○ ') or (whole and SEE_NOTICE)
		if text not in NOTHING:
			said.append(f'{name}: {text}')
	return ' | '.join((_period(scholarship, today), *said))


def _list(file: _File) -> ScholarshipPage:
	"""Everything that is open or still to come, the next deadline first."""
	today = seoul_now().date()
	ahead = sorted((row for row in file.rows if row.closes >= today), key=lambda row: (row.closes, row.title))
	title = f'{TITLE} (한국장학재단, {file.day} 기준)'
	head = (
		f'한국장학재단 학자금지원정보 {file.day} 기준. {today} 이후에 마감하는 장학금 {len(ahead)}건, 마감이 빠른 순서. '
		'한 달에 한 번 나오는 목록이라 빠진 장학금이 많습니다. '
		f'조건이 없는 항목은 적지 않았고, "{SEE_NOTICE}"는 조건이 공고에만 있다는 뜻입니다. 자격제한은 대개 지원할 수 없는 경우입니다.'
	)
	if not ahead:
		return ScholarshipPage(results_url(), title, entries=(Entry(title, head, results_url()),), unseen=_missing(file))
	listed = tuple(Listed(row.organisation, row.title, _conditions(row, today), results_url(row.organisation)) for row in ahead)
	more = 'the documents and how they choose: the link of the organisation has them'
	return ScholarshipPage(results_url(), title, head, listed, unseen=(*_missing(file), more))


def _missing(file: _File) -> tuple[str, ...]:
	late = (
		f'scholarships announced after {file.day}, and some of the earlier ones: this list comes out once a month and misses many. '
		f'The student can look at {results_url()}'
	)
	return late, *([f'{file.broken} lines of the list could not be read'] if file.broken else [])


def _by_name(file: _File, words: str) -> ScholarshipPage:
	"""What the Foundation's search finds for these words, with their whole text. A closed one shows its last dates."""
	today = seoul_now().date()
	url, title = results_url(words), f'{words} 장학금 (한국장학재단, {file.day} 기준)'
	found = [row for row in file.rows if words in row.organisation or words in row.name]
	# First what is open or still to come, the next deadline first. Then what has closed, the latest first.
	found.sort(key=lambda row: (row.closes < today, abs(row.closes - today)))
	if not found:
		said = f'{file.day} 기준 목록에 이름이 "{words}"인 장학금이 없습니다.'
		return ScholarshipPage(url, title, entries=(Entry(title, said, url),), unseen=_missing(file))
	shown = found[:SHOWN]
	unseen = [f'changes after {file.day}: the homepage of the organisation has the last word']
	if len(found) > SHOWN:
		unseen.append(f'{len(found) - SHOWN} more scholarships with this name')
	return ScholarshipPage(
		url,
		title,
		entries=tuple(Entry(row.title, _whole(row, today), url) for row in shown),
		homepages=tuple(dict.fromkeys(row.said[HOMEPAGE] for row in shown)),
		unseen=tuple(unseen),
	)


def _whole(scholarship: Scholarship, today: date) -> str:
	said = (f'{heading.removesuffix(" 상세내용")}: {text}' for heading, text in scholarship.said.items())
	return '\n'.join((scholarship.title, _period(scholarship, today), *said))
