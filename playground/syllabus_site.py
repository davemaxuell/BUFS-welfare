"""The school's public course plans (수업계획서 at sugang.bufs.ac.kr), read from the data behind them.

The page draws the plan in a report viewer, so it shows nothing to the page reader. Its script names the XML that the viewer
draws. The lines made here are labelled like the drawn form. Nothing here signs in.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date
from urllib.parse import parse_qs, urljoin, urlsplit
from xml.etree import ElementTree

from student_portal.records.view import PRIVATE, STAFF, split

HOST = 'sugang.bufs.ac.kr'
PAGE = '/MRD/EnrollTotalLectureSchedule_RD.aspx'
LINE_CHARS = 600

Get = Callable[[str], Awaitable[bytes]]  # one public GET; its own errors pass through


class Unreadable(Exception):
	"""The school answered with something that is not a course plan, or with a plan that has nothing in it."""


@dataclass(frozen=True)
class Week:
	name: str  # such as 제8주
	first: date
	last: date
	lines: tuple[str, ...]  # its part of the lines of the plan
	said: tuple[tuple[str, str], ...]  # what the professor wrote for it, each column with its label
	event: str  # what the school's calendar names in it, such as an exam period

	@property
	def text(self) -> str:
		return '\n'.join(f'{label}: {words}' for label, words in self.said)


@dataclass(frozen=True)
class Syllabus:
	url: str  # where a student opens it, always https
	title: str
	lines: tuple[str, ...]  # each can be cited alone; key facts first, the plan for each week last
	grading: tuple[str, ...] = ()  # the lines about grading and exams
	weeks: tuple[Week, ...] = ()  # the weeks whose days the plan names


# The viewer's script: viewer.openFile('<form>', '/rfn [<data address>]')
DATA = re.compile(r'/rfn\s*\[([^\[\]\s]+)\]')
# Where an address stops in running text: at a space, a bracket or a Korean word.
ADDRESS = re.compile(rf'https?://{re.escape(HOST)}{re.escape(PAGE)}\?[\w%&=.+-]*', re.ASCII | re.IGNORECASE)
# The mark after each choice of a tick list. A bracket with other words in it, such as (PBL), belongs to the choice.
TICK = re.compile(r'\(\s*([Oo○]?)\s*\)')
ISBN = re.compile(r'(?:\d[- ]?){9}(?:(?:\d[- ]?){3})?[\dXx]')

# Field of the data: its label on the form.
RATIOS = {
	'CHULSEOK': '출석',
	'중간고사': '중간고사',
	'GIMAL': '기말고사',
	'QUIZ': '퀴즈',
	'GWAJE': '과제수행',
	'TOITORON': '토의토론',
	'JUTHE': '발표',
	'ETC': '기타',
	# Not on the usual form, so they are only named when a class counts them.
	'SUSI': '수시평가',
	'TEAMHAKSEUP': '팀학습',
	'SILHEOMSILSEUP': '실험실습',
	'MUNJEHAEGYEL': '문제해결',
	'PROJECT': '프로젝트',
	'YEONGUBOGOSEO': '연구보고서',
	'HYEONJANSILESUP': '현장실습',
	'JAGISEONGCHAL': '자기성찰',
}
ABOUT = {
	'GANGJWA_MOKJEOK': '교과목 개요',
	'GANGJWA_GOAL': '수업 목표',
	'GANGJWA_OP_BANGBEOP': '강좌 운영방법',
	'GANGJWA_JUNBI': '학습준비사항',
	'CHAMGO_SAHANG': '학습준비사항 및 참고사항',
	'GAESEONSAHANG': '전년도 강좌 개선사항',
}
# The columns of a week. The form for practical classes names them in its own way.
WEEKLY = (
	('F_JUCHA{}', '수업내용 및 학습 목표'),
	('F_JUCHA{}_BANGBEOP', '방법 및 과제물'),
	('F_JUCHA{}_BIGO', '비고'),
	('J_GANGUI_CONTENTS_{}', '강의내용'),
	('J_GANGUI_BANGBEOP_{}', '강의방법'),
	('J_BIGO_{}', '비고'),
)
SPAN = re.compile(r'(\d{4}-\d{2}-\d{2})\s*~\s*(\d{4}-\d{2}-\d{2})')
# A field of one week. Each can be the only one that holds something.
WEEK = r'(?:F_JUCHA|J_JUCHA_|J_GANGUI_CONTENTS_|J_GANGUI_BANGBEOP_|J_BIGO_|주차)(\d+)(?:_BANGBEOP|_BIGO|기간|학사일정)?'
SKILLS = {
	'개발 역량 반영비율': {'PSC_H1': 'P(문제발견·해결)', 'PSC_H2': 'S(자기주도학습)', 'PSC_H3': 'C(협업)'},
	'세부역량 반영비율': {
		'PSC_01': '창의적 문제해결 능력',
		'PSC_02': '비판적 사고력',
		'PSC_03': '자기관리 역량',
		'PSC_04': 'AI 리터러시 능력',
		'PSC_05': '대인관계 협업 능력',
		'PSC_06': '글로벌 커뮤니케이션 능력',
	},
}


def reads(url: str) -> bool:
	"""Whether this is the address of one course plan."""
	try:
		parts = urlsplit(url)
	except ValueError:
		return False
	# The whole authority must be the host, so a user name or a port is refused.
	if parts.scheme not in ('http', 'https') or parts.netloc.lower() != HOST or parts.path.lower() != PAGE.lower():
		return False
	query = {key.lower(): values for key, values in parse_qs(parts.query).items()}
	return re.fullmatch(r'[A-Za-z0-9]+', query.get('gyogwamokcd', [''])[0]) is not None


def secure(url: str) -> str:
	return 'https://' + url.partition('://')[2]


def find(text: str) -> str | None:
	"""The first course plan address in a text, in its https form."""
	for found in ADDRESS.finditer(text):
		url = found[0].rstrip('.')
		if reads(url):
			return secure(url)
	return None


async def read(get: Get, url: str) -> Syllabus:
	"""The plan at an address that `reads` accepts. Raises Unreadable."""
	if not reads(url):
		raise Unreadable(f'{url}: not a course plan address')
	url = secure(url)
	named = DATA.search((await get(url)).decode('utf-8', 'replace'))
	if named is None:
		raise Unreadable('the page does not name the data of a plan')
	address = urljoin(url, named[1])
	parts = urlsplit(address)
	if parts.scheme != 'https' or parts.netloc.lower() != HOST:
		raise Unreadable('the page names data that is not on the school site')
	return plan(url, await get(address))


# ───────────────────────────────────────────── the data as lines


def fields_of(data: bytes) -> dict[str, str]:
	try:
		text = data.decode('utf-8-sig')
		if '<!ENTITY' in text:
			raise Unreadable('the data declares an entity')
		row = ElementTree.fromstring(text).find('row')
	except (UnicodeDecodeError, ElementTree.ParseError):
		raise Unreadable('the data is not XML') from None
	fields = {}
	for field in row if row is not None else []:
		value = '\n'.join(line.strip() for line in (field.text or '').splitlines() if line.strip())
		# The school's data begins some pasted texts with a character that it could not store.
		value = value.removeprefix('?').lstrip()
		if value and value != 'N':
			fields[field.tag] = value
	return fields


def masked(text: str) -> str:
	"""Free text without the contacts that someone typed into it."""
	for pattern, name in (*STAFF, *PRIVATE):
		text = pattern.sub(name, text)
	return text


def cited(label: str, text: str) -> list[str]:
	"""Labelled lines of bounded length. The line breaks of the text stay; a long text repeats its label."""
	if not text:
		return []
	room = LINE_CHARS - len(label) - 2
	chunks: list[str] = []
	for piece in (piece for line in text.split('\n') for piece in split(line)):
		if chunks and len(chunks[-1]) + 1 + len(piece) <= room:
			chunks[-1] += f'\n{piece}'
		else:
			chunks.append(piece)
	return [f'{label}: {chunk}' for chunk in chunks]


def ticked(text: str) -> list[str]:
	parts = TICK.split(text)
	return [choice.strip() for choice, mark in zip(parts[::2], parts[1::2]) if mark]


def shares(fields: dict[str, str], labels: dict[str, str]) -> str:
	"""The percentages that are not zero, under their labels."""
	found = []
	for tag, label in labels.items():
		value = fields.get(tag, '')
		if value.strip('0.'):
			found.append(f'{label} {value}%')
	return ', '.join(found)


def grading(fields: dict[str, str]) -> list[str]:
	method, ratios = fields.get('성적평가구분', ''), shares(fields, RATIOS)
	if ratios and fields.get('TOTAL'):
		ratios += f' (계 {fields["TOTAL"]}%)'
	words = [f'성적평가 방법: {masked(method)}' if method else '', f'성적평가 비율: {ratios}' if ratios else '']
	line = ' · '.join(filter(None, words))
	return [line] if line else []


def numbers(fields: dict[str, str], shape: str) -> list[str]:
	"""The numbers that fields of this shape carry, in order."""
	found = (re.fullmatch(shape, tag) for tag in fields)
	return sorted({match[1] for match in found if match}, key=int)


def textbooks(fields: dict[str, str]) -> list[str]:
	lines = []
	for n in numbers(fields, r'BOOK_(?:NM|AUTHOR)_(\d+)'):
		words = [
			f'{label} {masked(value)}'
			for tag, label in (('NM', '서명'), ('AUTHOR', '저자명'), ('PUBLISHER', '출판사'), ('YEAR', '출판년도'))
			if (value := fields.get(f'BOOK_{tag}_{n}'))
		]
		if isbn := fields.get(f'BOOK_ISBN_{n}'):
			# A book number is long enough to be taken for a phone or account number.
			words.append(f'ISBN {isbn if ISBN.fullmatch(isbn) else masked(isbn)}')
		lines += cited(f'교재 및 참고자료 {int(n)}', ' · '.join(words))
	return lines


def weeks(fields: dict[str, str]) -> tuple[list[str], list[Week]]:
	"""The plan for each week as lines, and again by its days. Without any text of the professor one line says so."""
	lines, found, planned = [], [], False
	for n in sorted({int(n) for n in numbers(fields, WEEK)}):
		columns = [(label, fields.get(tag.format(n)) or fields.get(tag.format(f'{n:02}'))) for tag, label in WEEKLY]
		said = [(label, masked(text)) for label, text in columns if text]
		planned, event = planned or bool(said), masked(fields.get(f'주차{n}학사일정', ''))
		if not said and not event:
			continue
		written = tuple(said)
		if event:
			said.append(('학사일정', event))
		name, dates = f'제{n}주', fields.get(f'주차{n}기간', '')
		head = name + (f' ({dates})' if dates else '')
		whole = '\n'.join([head, *(f'{label}: {words}' for label, words in said)])
		week = [whole] if len(whole) <= LINE_CHARS else [one for label, words in said for one in cited(f'{head} {label}', words)]
		lines += week
		if span := SPAN.fullmatch(dates):
			with contextlib.suppress(ValueError):
				found.append(Week(name, *map(date.fromisoformat, span.groups()), tuple(week), written, event))
	return lines if planned else ['주차별 수업내용: 이 계획서에서 찾지 못했어요', *lines], found


def plan(url: str, data: bytes) -> Syllabus:
	fields = fields_of(data)
	name, code = fields.get('GYOGWAMOK_NM'), fields.get('GYOGWAMOK_CD')
	# A wrong class code gives the form with nothing in it.
	if not name or not code:
		raise Unreadable('there is no course plan at this address')
	name, section = masked(name), fields.get('BUNBAN', '')
	heading = fields.get('제목') or f'{fields.get("YEAR", "")}학년도 {fields.get("HAKGI", "")}학기 수업계획서'
	lines = [f'과목명: {name} · 과목번호(분반): {code}' + (f'({section})' if section else '')]
	for tag, label in (
		('GYOSU_NM', '담당교수'),
		('BIGO_TIME', '수업시간'),
		('BIGO_HOSIL', '강의실'),
		('HAKJEOM', '학점'),
		('SANGDAM_PL', '상담안내'),
		('SANGDAM_TIME_NM', '상담안내'),
	):
		lines += cited(label, masked(fields.get(tag, '')))
	graded = [*grading(fields), *cited('시험', masked(fields.get('SIHEOM', '')))]
	lines += graded
	for n in numbers(fields, r'GWAJE(\d+)'):
		lines += cited(f'과제{n}', masked(fields.get(f'GWAJE{n}', '')))
	lines += cited('과제형태', ', '.join(ticked(fields.get('과제형태', ''))))
	for tag, label in ABOUT.items():
		lines += cited(label, masked(fields.get(tag, '')))
	kinds = [kind for tag in ('강좌구분', '학습형태', '수업유형') for kind in ticked(fields.get(tag, ''))]
	lines += cited('교과목 유형', ', '.join(kinds))
	if fields.get('VIRTUAL_GANGJWA') == 'Y':
		lines.append('원격수업 여부: O')
	lines += cited('주야구분', fields.get('JUYA_GB_NM', ''))
	lines += cited('이수구분', fields.get('ISU_GB_NM', ''))
	if year := fields.get('ISU_HAKNYEON', '').strip('0'):
		lines.append(f'이수학년: {year}학년')
	departments = [fields.get(tag) for tag in ('DANGWA_DAEHAK_NM', 'HAKGWA_NM', 'JEONGONG_NM')]
	lines += cited('개설 학과·전공', ' · '.join(filter(None, departments)))
	for label, names in SKILLS.items():
		lines += cited(label, shares(fields, names))
	lines += textbooks(fields)
	planned, by_days = weeks(fields)
	lines += planned
	title = f'{" ".join(heading.split())} · {name} ({code}{f"-{section}" if section else ""})'
	return Syllabus(url, title, tuple(lines), tuple(graded), tuple(by_days))
