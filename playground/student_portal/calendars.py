"""Reviewed public data, independent of every student's records and browser."""

import json
from datetime import date, timedelta
from pathlib import Path

from .answers import TeachingDates
from .timetable import Term


def _reviewed() -> dict[Term, TeachingDates]:
	catalog = {}
	for item in json.loads(Path(__file__).with_name('calendars.json').read_text(encoding='utf-8')):
		term = Term(item['year'], item['season'])
		first, last = date.fromisoformat(item['first']), date.fromisoformat(item['last'])
		exams: set[date] = set()
		for start, end in item['exams']:
			begin, finish = date.fromisoformat(start), date.fromisoformat(end)
			if not first <= begin <= finish <= last:
				raise ValueError('Exam outside term.')
			exams.update(begin + timedelta(days=i) for i in range((finish - begin).days + 1))
		catalog[term] = TeachingDates(
			term,
			first,
			last,
			frozenset(map(date.fromisoformat, item['closed'])),
			frozenset(exams),
			item['source'],
			date.fromisoformat(item['checked']),
			frozenset(map(date.fromisoformat, item.get('uncertain', []))),
		)
	return catalog


REVIEWED = _reviewed()


def public_question(term: Term, korean: bool) -> str:
	"""Narrow bridge to public research. Accept no course, time, location, identity, free text or history."""
	if korean:
		name = {'spring': '1학기', 'summer': '하계 계절학기', 'fall': '2학기', 'winter': '동계 계절학기'}[term.season]
		return (
			f'부산외대 {term.year}학년도 {name} 학부 수업 시작일과 종료일, 휴업일, 시험 기간을 '
			'학교의 최신 공식 학사일정과 변경 공지에서 확인해 주세요. 출처와 확인되지 않은 부분을 알려 주세요.'
		)
	return (
		f'Check the BUFS undergraduate calendar for the {term.season} term of academic year {term.year}. '
		'Find the first and last teaching days, breaks and exams. Check official updates, cite sources and flag uncertain dates.'
	)
