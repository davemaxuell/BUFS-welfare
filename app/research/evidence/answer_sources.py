"""Select student-facing source passages and bind application steps to reviewed public findings."""

import re
from collections import Counter
from datetime import date
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from app.core import figures
from app.core.clock import seoul_now
from app.core.personal_data import PRIVATE
from app.research.memory.notes import ResearchMemory

if TYPE_CHECKING:
	from app.research.agents.team import Application

MAX_SOURCES = 24
# A link on a page as its words alone. They can hold brackets of their own, such as [학부].
_LINK = re.compile(r'\[((?:[^\[\]]|\[[^\[\]]*\])*)\]\([^()\s]*\)')


def excerpt(quote: str, label: str, text: str) -> str:
	"""The page's own words for a quote that the research check accepted. Like that check, it forgives other marks between the words,
	such as a list dash or a line break in a table cell. Its pieces have to stand on the page in this order."""
	page = _LINK.sub(r'\1', f'{label}\n{text}')
	shown, end = [], 0
	for piece in re.split(r'\.{3,}|…|\n| / ', quote if len(quote) <= 400 else ''):
		words = re.findall(r'\d+|[^\W\d_]', piece)
		if not words:
			continue
		# A number stays whole. No gap can match in two ways, so even a page full of marks is searched quickly.
		wording = r'[\W_]*'.join(rf'(?<!\d){word}(?!\d)' if word.isdecimal() else re.escape(word) for word in words)
		found = re.compile(wording, re.IGNORECASE).search(page, end)
		if not found:
			return ''
		first, end = found.span()
		# A mark at either end, such as a bracket or a percent sign, comes along when the quote has it as well.
		before, *_, after = re.split(r'[^\W_]+', piece)
		while first and page[first - 1] in before:
			first -= 1
		while end < len(page) and page[end] in after:
			end += 1
		shown.append(' '.join(page[first:end].replace('**', '').split()))
	return ' … '.join(shown)


def _personal(value: str) -> bool:
	return any(pattern.search(value) for pattern, _ in PRIVATE)


def hidden(value: str) -> str:
	"""Notices often name a contact beside the deadline. The original still shows it."""
	for pattern, name in PRIVATE:
		value = pattern.sub(name, value)
	return value


def card_of(memory: ResearchMemory, finding_id: int) -> dict | None:
	"""What a student sees of a finding: where it stands and the page's own words. None if it has no source to show."""
	note = memory.notes[finding_id - 1]
	if finding_id not in memory.excerpts or not memory.usable(note.read_id):
		return None
	passage, read = memory.excerpts[finding_id], memory.reads[note.read_id - 1]
	url = memory.pages.get(read.id) or str(read.source_url)
	try:
		address = urlsplit(url)
	except ValueError:
		return None
	if address.scheme not in {'http', 'https'} or not address.hostname or address.username or address.password:
		return None
	title = hidden(note.title or read.title or '')
	location = hidden(note.location or '')
	return {
		'url': url,
		'title': title,
		'location': location if location != title else '',
		'kind': 'visual' if passage is None else read.kind,
		'excerpt': hidden(passage or ''),
	}


def for_student(memory: ResearchMemory, fields: dict, application: 'Application | None' = None) -> dict:
	"""Raw notes, draft reasoning, read IDs and rejected sources never enter the student view."""
	cited = {
		(row['check_id'], read_id)
		for row in fields.get('evidence', ())
		if row['verdict'] == 'supported' and 'issue' not in row
		for read_id in row['read_ids']
	}
	needed = {step.finding_id for step in application.steps} if application else set()
	cards = {}
	for i in sorted(memory.excerpts, key=lambda finding_id: finding_id not in needed):
		note = memory.notes[i - 1]
		if (note.check_id, note.read_id) in cited and (card := card_of(memory, i)):
			cards[i] = card
	sources = _shown(cards, needed)
	slots = {i: sources.index(card) for i, card in cards.items() if card in sources}
	if not sources:
		return {}
	result = {'sources': sources}
	if application and fields.get('completion') == 'complete' and not _personal(application.title):
		steps = _steps(application, slots, sources, seoul_now().date())
		if steps:
			result['application'] = {'title': application.title, 'steps': steps}
	return result


def _shown(cards: dict[int, dict], needed: set[int]) -> list[dict]:
	"""The passages that fit on the page. Those of a checklist come first, because one step without its passage costs the whole list.
	Then every page gets one before another gets its second, because each is a link that the student needs."""
	passages: list[dict] = []
	places = []
	turns: Counter[str] = Counter()
	for i, card in cards.items():
		if card not in passages:
			passages.append(card)
			places.append((i not in needed, turns[card['url']]))
			turns[card['url']] += 1
	kept = sorted(range(len(passages)), key=places.__getitem__)[:MAX_SOURCES]
	return [passages[n] for n in sorted(kept)]


def _steps(application: 'Application', slots: dict[int, int], sources: list[dict], today: date) -> list[dict]:
	"""Discard an incomplete checklist as a unit. An unsupported deadline cannot become a reminder."""
	# One step often joins two rules, so any passage of the answer can state its figures. A date needs the step's own passage.
	stated = figures.stated('\n'.join(f'{card["title"]}\n{card["location"]}\n{card["excerpt"]}' for card in sources))
	steps = []
	for item in application.steps:
		slot = slots.get(item.finding_id)
		if slot is None or not (quote := sources[slot]['excerpt']) or _personal(item.action):
			return []
		if not figures.claimed(item.action) <= stated:
			return []
		step = {'action': item.action, 'source': slot}
		if item.due and item.due in map(str, figures.days_in(quote, today)):
			step['due'] = item.due
			if item.time and item.due in map(str, figures.days_at(item.time, quote, today)):
				step['time'] = item.time
		if step not in steps:
			steps.append(step)
	return steps
