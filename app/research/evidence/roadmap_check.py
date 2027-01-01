"""What code can check in a roadmap, and the form in which the student gets it.

The agents judge what a plan means and whether it can work. Code knows the calendar, and it compares figures and days with the words
of the sources. An entry with a figure that its findings do not state loses them, so the page calls it a suggestion. A sentence that
belongs to no entry goes with such a figure. So does a deadline that no finding names. One that has passed, or that stands there
without a year, only tells when it usually is.
"""

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Literal, NamedTuple, Self, get_args

from app.core.dates import days_of, loose
from app.research.evidence.answer_sources import card_of, hidden
from app.research.memory.notes import ResearchMemory
from app.research.search.leads import ADDRESS

if TYPE_CHECKING:
	from app.research.agents.roadmap import Found, Plan

Part = Literal['winter', 'spring', 'summer', 'fall']
Lane = Literal['courses', 'programmes', 'skills', 'experience', 'applying']
PERIODS = 24  # six years, which is enough for four years of study, a break and a second attempt
SOURCES_EACH = 2  # a third page that says the same helps nobody
STEPS = 12  # of a checklist, as for an application
# The plan chooses the semester, and the number is only its name.
SEMESTER = re.compile(r'(?<!\d)[12]\s?학기')
# A dot behind a number belongs to a date such as 2027. 3. 2. as often as to the end of a sentence.
SENTENCES = re.compile(r'(?<=[^\d\s][.!?])\s+')


class Period(NamedTuple):
	year: int
	part: Part


def calendar(today: date) -> list[Period]:
	"""The semesters and vacations from today on. In Korea the school year begins in March and its second semester in September."""
	now = sum(today.month >= first for first in (3, 7, 9))
	return [Period(today.year + place // 4, get_args(Part)[place % 4]) for place in range(now, now + PERIODS)]


def named(period: Period, language: str) -> str:
	return WORDS[language][period.part].format(period.year)


@dataclass(frozen=True)
class Evidence:
	"""The findings that a plan can cite, by number: the source as the student sees it, its words, and what its reader understood."""

	cards: dict[int, dict]
	words: dict[int, str]
	facts: dict[int, str] = field(default_factory=dict)

	@classmethod
	def of(cls, memory: ResearchMemory, finding_ids: Iterable[int]) -> Self:
		cards, words, facts = {}, {}, {}
		for i in dict.fromkeys(finding_ids):
			if 1 <= i <= len(memory.notes) and (card := card_of(memory, i)):
				# Code cannot read a picture, so there the reader's transcription has to do. The page says so to the student.
				cards[i], words[i] = card, _words(card, memory.notes[i - 1].quote or '')
				facts[i] = memory.notes[i - 1].content
		return cls(cards, words, facts)

	@classmethod
	def recalled(cls, roadmap: dict, sources: Sequence[dict]) -> Self:
		"""That of an earlier roadmap. Its sources count from 1 here. What it said with a source was checked then, also when that
		source is a picture, whose words nobody has kept."""
		words = {i: _words(card) for i, card in enumerate(sources, 1)}
		for entry in (*roadmap['needs'], *roadmap['more'], *(item for row in roadmap['periods'] for item in row['items'])):
			said = [str(value) for name, value in entry.items() if name not in ('needs', 'sources')]
			if 'usual' in entry:
				said.append('{}월 {}일'.format(*entry['usual'].split('-')))
			for place in entry['sources']:
				words[place + 1] += '\n' + '\n'.join(said)
		return cls(dict(enumerate(sources, 1)), words)


def _words(card: dict, transcribed: str = '') -> str:
	return '\n'.join((card['title'], card['location'], card['excerpt'] or transcribed))


def unstated(text: str, finding_ids: Iterable[int], words: Mapping[int, str], known: str) -> list[str]:
	"""The days, hours and figures of a text that neither these findings nor what is known anyway state."""
	return loose(SEMESTER.sub(' ', text), [known, *(words[i] for i in finding_ids)])


def _deadline(said: str, ids: Sequence[int], evidence: Evidence, today: date) -> tuple[dict, list[int]]:
	"""How the page may show a last day, with the finding that names it in front. It binds only if it is still to come and stands in
	a text with its year. Any other is the usual one."""
	whole = len(said) > 5
	try:
		day = date.fromisoformat(said if whole else f'2000-{said}')  # a leap year
	except ValueError:
		return {}, list(ids)
	usual = None
	for i in ids:
		years = days_of(evidence.words[i]).get((day.month, day.day))
		if years is None:
			continue
		first = sorted(ids, key=lambda one: one != i)
		if whole and day >= today and day.year in years and evidence.cards[i]['kind'] != 'visual':
			return {'due': str(day)}, first
		usual = usual or ({'usual': f'{day:%m-%d}'}, first)
	return usual or ({}, list(ids))


def plain(text: str) -> str:
	"""The page shows these words as they are. A link belongs to a source, where it was checked."""
	return hidden(' '.join(ADDRESS.sub('', text).replace('**', '').split()))


class Shown:
	"""The list of sources below a roadmap. Each entry names its own by their places there."""

	def __init__(self, evidence: Evidence):
		self.evidence = evidence
		self.sources: list[dict] = []

	def places(self, finding_ids: Iterable[int]) -> list[int]:
		cards = []
		for i in finding_ids:
			if (card := self.evidence.cards[i]) not in cards:
				cards.append(card)
		for card in cards[:SOURCES_EACH]:
			if card not in self.sources:
				self.sources.append(card)
		return [self.sources.index(card) for card in cards[:SOURCES_EACH]]

	def needs(self, found: 'Found') -> list[dict]:
		return [
			{
				'name': plain(need.name),
				'detail': plain(need.detail),
				'required': need.required,
				'sources': self.places(need.finding_ids),
			}
			for need in found.needs
		]


def settle(plan: 'Plan', found: 'Found', periods: Sequence[Period], known: str, today: date) -> tuple[dict, list[str]]:
	"""The roadmap with its sources as the student gets it, and what is wrong with the plan, in words for the agent that drew it.
	`known` holds the figures that need no source: what the student said, and the years of the calendar."""
	words, shown, problems = found.evidence.words, Shown(found.evidence), []
	needs = shown.needs(found)
	rows: dict[Period, list[dict]] = {}
	taken = set()

	def proven(about: str, text: str, finding_ids: Iterable[int]) -> bool:
		"""Whether every figure of the text has its source."""
		if missing := unstated(text, finding_ids, words, known):
			problems.append(f'In {about}, no finding gives {", ".join(missing)}.')
		return not missing

	def told(about: str, text: str) -> str:
		"""What may stay of a text that shows no source. There the student could not tell a guess from a fact."""
		return ' '.join(one for one in SENTENCES.split(plain(text)) if proven(about, one, words))

	def serves(numbers: Iterable[int]) -> list[int]:
		return [number for number in dict.fromkeys(numbers) if 1 <= number <= len(needs)]

	for item in plan.items:
		if not 1 <= item.period <= len(periods):
			problems.append(f'"{item.title}" stands in no period of the calendar.')
			continue
		offer = found.offers[item.offer - 1] if item.offer and 1 <= item.offer <= len(found.offers) else None
		if offer:
			taken.add(item.offer)
		ids = [i for i in dict.fromkeys((*item.finding_ids, *(offer.finding_ids if offer else ()))) if i in words]
		# What the goal asks for has sources of its own, so an entry may repeat a figure of it.
		asked = [i for number in serves(item.needs) for i in found.needs[number - 1].finding_ids]
		if not proven(f'"{item.title}"', f'{item.title} {item.why}', [*ids, *asked]):
			ids = []
		day = {}
		if item.deadline:
			day, ids = _deadline(item.deadline, ids, found.evidence, today)
			if not day:
				problems.append(f'No finding of "{item.title}" names the deadline {item.deadline}.')
		row = {'lane': item.lane, 'title': plain(item.title), 'why': plain(item.why), 'needs': serves(item.needs), **day}
		rows.setdefault(periods[item.period - 1], []).append(row | {'sources': shown.places(ids)})
	graduation = periods[plan.graduation - 1] if plan.graduation and 1 <= plan.graduation <= len(periods) else None
	if graduation:
		rows.setdefault(graduation, [])
	roadmap = {
		'goal': plain(plan.goal),
		'summary': told('summary', plan.summary),
		'have': _listed(plan.have),
		'fit': plan.fit,
		'reason': told('reason', plan.reason),
		'other_ways': _listed(told('other_ways', way) for way in plan.other_ways) if plan.fit != 'enough' else [],
		'assumed': _listed(plan.assumed),
		'needs': needs,
		'periods': [
			{
				**period._asdict(),
				**({'graduation': True} if period == graduation else {}),
				'items': sorted(rows[period], key=lambda row: get_args(Lane).index(row['lane'])),
			}
			for period in periods
			if period in rows
		],
		'more': [
			{
				'title': plain(offer.title),
				'what': plain(offer.what),
				'needs': serves(offer.needs),
				'sources': shown.places(offer.finding_ids),
			}
			for number, offer in enumerate(found.offers, 1)
			if number not in taken
		],
	}
	return {'roadmap': roadmap, 'sources': shown.sources}, problems


def _listed(texts: Iterable[str]) -> list[str]:
	return [text for text in map(plain, texts) if text]


def next_steps(roadmap: dict, periods: Sequence[Period]) -> dict | None:
	"""What the student can keep in My tasks: everything from now to the end of the period after this one."""
	steps = [
		{
			'action': item['title'],
			**({'source': item['sources'][0]} if item['sources'] else {}),
			**({'due': item['due']} if 'due' in item else {}),
		}
		for row in roadmap['periods']
		if Period(row['year'], row['part']) in periods[:2]
		for item in row['items']
	]
	return {'title': roadmap['goal'], 'steps': steps[:STEPS]} if steps else None


WORDS = {
	'ko': {
		'winter': '{}년 겨울방학 (1–2월)',
		'spring': '{}년 1학기 (3–6월)',
		'summer': '{}년 여름방학 (7–8월)',
		'fall': '{}년 2학기 (9–12월)',
		'graduation': '졸업',
		'courses': '수업',
		'programmes': '학교 프로그램',
		'skills': '역량',
		'experience': '경험',
		'applying': '지원',
		'enough': '시간이 충분해요.',
		'tight': '시간이 빠듯해요.',
		'too_short': '시간이 모자라요.',
		'other_ways': '다른 길',
		'have': '출발점',
		'needs': '이 목표에 필요한 것',
		'required': '꼭 필요해요',
		'valued': '있으면 좋아요',
		'assumed': '이렇게 생각하고 짰어요',
		'more': '다른 선택지',
		'due': '{}까지',
		'usual': '보통 {month}월 {day}일쯤 마감',
		'suggestion': '제안',
		'check': '과목과 프로그램은 해마다 바뀔 수 있어요. 신청할 때 다시 확인하세요.',
	},
	'en': {
		'winter': 'Winter vacation {} (January–February)',
		'spring': 'Spring semester {} (March–June)',
		'summer': 'Summer vacation {} (July–August)',
		'fall': 'Fall semester {} (September–December)',
		'graduation': 'graduation',
		'courses': 'Courses',
		'programmes': 'BUFS programmes',
		'skills': 'Skills',
		'experience': 'Experience',
		'applying': 'Applying',
		'enough': 'There is enough time.',
		'tight': 'Time is tight.',
		'too_short': 'Time is too short.',
		'other_ways': 'Other ways',
		'have': 'Where you start',
		'needs': 'What this goal asks for',
		'required': 'a must',
		'valued': 'a plus',
		'assumed': 'What I assumed',
		'more': 'Other options',
		'due': 'by {}',
		'usual': 'usually due around {day} {name}',
		'suggestion': 'a suggestion',
		'check': 'Courses and programmes can change every year. Check again when you register.',
	},
}


def as_text(roadmap: dict, sources: Sequence[dict], language: str) -> str:
	"""The whole roadmap as Markdown: for the clipboard, for the next questions in this chat, and wherever no timeline is drawn."""
	words = WORDS[language]

	def step(item: dict) -> str:
		day = words['due'].format(item['due']) if 'due' in item else ''
		if 'usual' in item:
			month, number = map(int, item['usual'].split('-'))
			day = words['usual'].format(month=month, day=number, name=f'{date(2000, month, 1):%B}')
		return _line(item['title'], item['why'], [words[item['lane']], day, _links(item, sources) or words['suggestion']])

	def period(row: dict) -> str:
		name = named(Period(row['year'], row['part']), language) + (f' · {words["graduation"]}' if row.get('graduation') else '')
		return _block(name, map(step, row['items'])) or f'### {name}'

	blocks = [
		f'## {roadmap["goal"]}',
		roadmap['summary'],
		f'{words[roadmap["fit"]]} {roadmap["reason"]}'.rstrip(),
		_block(words['other_ways'], [f'- {way}' for way in roadmap['other_ways']]),
		_block(words['have'], [f'- {thing}' for thing in roadmap['have']]),
		needs_as_text(roadmap['needs'], sources, language),
		*map(period, roadmap['periods']),
		_block(words['more'], [_line(offer['title'], offer['what'], [_links(offer, sources)]) for offer in roadmap['more']]),
		_block(words['assumed'], [f'- {thing}' for thing in roadmap['assumed']]),
		words['check'],
	]
	return '\n\n'.join(filter(None, blocks))


def needs_as_text(needs: Sequence[dict], sources: Sequence[dict], language: str) -> str:
	words = WORDS[language]
	return _block(
		words['needs'],
		[
			_line(need['name'], need['detail'], [words['required' if need['required'] else 'valued'], _links(need, sources)])
			for need in needs
		],
	)


def _block(name: str, lines: Iterable[str]) -> str:
	lines = list(lines)
	return '\n'.join([f'### {name}', *lines]) if lines else ''


def _line(title: str, said: str, aside: Iterable[str]) -> str:
	return f'- **{title}**: {said} ({", ".join(filter(None, aside))})'


def _links(entry: dict, sources: Sequence[dict]) -> str:
	"""A bracket of a title or an address would end the link too early."""
	cards = [sources[i] for i in entry['sources']]
	return ', '.join(
		f'[{re.sub(r"[][]", "", card["title"]) or card["url"]}]({card["url"].replace("(", "%28").replace(")", "%29")})'
		for card in cards
	)
