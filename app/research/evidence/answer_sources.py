"""Select student-facing source passages and bind application steps to reviewed public findings."""

import re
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


def excerpt(quote: str, label: str, text: str) -> str:
	"""The research check tolerates punctuation changes. Show only words actually present, in order."""
	pieces = [' '.join(piece.split()) for piece in re.split(r'\.{3,}|…|\n| / ', quote) if piece.strip()]
	if not pieces or len(quote) > 400:
		return ''
	source = ' '.join(f'{label} {text}'.split())
	start = 0
	for piece in pieces:
		at = source.find(piece, start)
		if at < 0:
			return ''
		start = at + len(piece)
	return ' … '.join(pieces)


def _personal(value: str) -> bool:
	return any(pattern.search(value) for pattern, _ in PRIVATE)


def _hidden(value: str) -> str:
	"""Notices often name a contact beside the deadline. The original still shows it."""
	for pattern, name in PRIVATE:
		value = pattern.sub(name, value)
	return value


def for_student(memory: ResearchMemory, fields: dict, application: 'Application | None' = None) -> dict:
	"""Raw notes, draft reasoning, read IDs and rejected sources never enter the student view."""
	cited = {
		(row['check_id'], read_id)
		for row in fields.get('evidence', ())
		if row['verdict'] == 'supported' and 'issue' not in row
		for read_id in row['read_ids']
	}
	sources: list[dict] = []
	slots = {}
	needed = {step.finding_id for step in application.steps} if application else set()
	# The passages of a checklist come first, because one step without its passage costs the whole list.
	for i, passage in sorted(memory.excerpts.items(), key=lambda entry: entry[0] not in needed):
		note = memory.notes[i - 1]
		if (note.check_id, note.read_id) not in cited or not memory.usable(note.read_id):
			continue
		read = memory.reads[note.read_id - 1]
		url = memory.pages.get(read.id) or str(read.source_url)
		try:
			address = urlsplit(url)
		except ValueError:
			continue
		if address.scheme not in {'http', 'https'} or not address.hostname or address.username or address.password:
			continue
		title = _hidden(note.title or read.title or '')
		location = _hidden(note.location or '')
		card = {
			'url': url,
			'title': title,
			'location': location if location != title else '',
			'kind': 'visual' if passage is None else read.kind,
			'excerpt': _hidden(passage or ''),
		}
		if card not in sources:
			if len(sources) == MAX_SOURCES:
				continue
			sources.append(card)
		slots[i] = sources.index(card)
	if not sources:
		return {}
	result = {'sources': sources}
	if application and fields.get('completion') == 'complete' and not _personal(application.title):
		steps = _steps(application, slots, sources, seoul_now().date())
		if steps:
			result['application'] = {'title': application.title, 'steps': steps}
	return result


def _steps(application: 'Application', slots: dict[int, int], sources: list[dict], today: date) -> list[dict]:
	"""Discard an incomplete checklist as a unit. An unsupported deadline cannot become a reminder."""
	steps = []
	for item in application.steps:
		slot = slots.get(item.finding_id)
		if slot is None or not (quote := sources[slot]['excerpt']) or _personal(item.action):
			return []
		if not figures.claimed(item.action) <= figures.stated(quote):
			return []
		step = {'action': item.action, 'source': slot}
		if item.due and item.due in map(str, figures.days_in(quote, today)):
			step['due'] = item.due
			if item.time and item.due in map(str, figures.days_at(item.time, quote, today)):
				step['time'] = item.time
		if step not in steps:
			steps.append(step)
	return steps
