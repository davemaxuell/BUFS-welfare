"""Short research notes for one run. Findings still need an evidence check."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, model_validator
from pydantic.json_schema import SkipJsonSchema

if TYPE_CHECKING:
	from browser_use import Tools

PositiveID = Annotated[int, Field(strict=True, ge=1)]
Query = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Language = Annotated[str, StringConstraints(strip_whitespace=True, max_length=40)]
Observation = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
SearchOutcome = Literal['useful', 'partial', 'irrelevant', 'empty', 'blocked', 'error']
Coverage = Literal['supported', 'open', 'needs_input']
Verdict = Literal['supported', 'open', 'mismatch', 'conflict', 'needs_input']
PAGE_SIZE = 3


class SearchAttempt(BaseModel):
	"""One page of one executed search. Only the tool supplies a hit count."""

	model_config = ConfigDict(extra='forbid', frozen=True)

	id: PositiveID
	check_id: PositiveID
	origin: Literal['tool', 'browser']
	query: Query
	source: Query
	language: Language | None = Field(default=None, exclude_if=lambda language: language is None)
	page: PositiveID
	outcome: SearchOutcome | Literal['results']
	hit_count: int | None = Field(default=None, ge=0)
	observation: Observation | None = None


class SourceRead(BaseModel):
	"""An observed reader operation, separate from the agent's interpretation of the source."""

	model_config = ConfigDict(extra='forbid', frozen=True, str_strip_whitespace=True)

	id: PositiveID
	check_id: PositiveID | None = None
	kind: Literal['page', 'document', 'image']
	outcome: Literal['read', 'partial', 'empty', 'failed']
	source_url: HttpUrl | None = None
	title: str | None = Field(default=None, max_length=200)
	detail: Observation
	panel_count: PositiveID | None = Field(default=None, exclude_if=lambda count: count is None)
	limitation: Literal['archive_listing', 'visual_only', 'unreadable'] | None = None

	@property
	def usable(self) -> bool:
		"""Partial reads can contain clear facts. An unopened file or unreadable scan cannot."""
		return self.outcome in ('read', 'partial') and self.limitation is None and self.source_url is not None

	@model_validator(mode='after')
	def public_reference(self) -> Self:
		if self.source_url and (self.source_url.username or self.source_url.password):
			raise ValueError('Use a source URL without credentials.')
		if self.outcome != 'failed' and not self.source_url:
			raise ValueError('A read needs a source URL.')
		return self


class Note(BaseModel):
	model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, frozen=True)

	check_id: PositiveID
	kind: Literal['finding', 'lead', 'failed']
	content: str = Field(min_length=1, max_length=500)
	source_url: HttpUrl | None = None
	title: str | None = Field(default=None, min_length=1, max_length=200)
	location: str | None = Field(default=None, min_length=1, max_length=160)
	lead_id: PositiveID | None = None
	coverage: Verdict | None = Field(
		default=None, description='Update the check when its status changes. Mismatch and conflict keep it open.'
	)
	read_id: PositiveID | None = Field(
		default=None, description='ID of the exact source read. A URL alone can identify a read only when it is unique.'
	)
	# Written by the server for a reader's finding, so it is not part of the browser agent's note schema.
	quote: SkipJsonSchema[str | None] = Field(default=None, max_length=400, exclude_if=lambda quote: quote is None)

	@model_validator(mode='after')
	def validate_source(self) -> Self:
		if self.kind == 'finding' and self.source_url is None and self.read_id is None:
			raise ValueError('A finding needs a source read ID or the URL you inspected.')
		if self.coverage == 'supported' and self.kind != 'finding':
			raise ValueError('Only a sourced finding can mark a check supported.')
		if self.source_url and (self.source_url.username or self.source_url.password):
			raise ValueError('Use a source URL without credentials.')
		if self.kind == 'lead' and self.lead_id is not None:
			raise ValueError('Only a finding or a failed attempt can close a lead.')
		return self


@dataclass(frozen=True)
class ResearchBatch:
	first_id: int
	notes: tuple[Note, ...]


class ResearchMemory:
	"""IDs are local to a run. The original order of Goal.checks fixes the check IDs."""

	def __init__(self, checks: Sequence[str], notes: Sequence[Note] = ()):
		self.checks = tuple(checks)
		self.notes = list(notes)
		# Only inline updates explicitly written for the student may be used during a forced stop.
		self.public_facts: set[int] = set()
		# Only the public readers can supply source excerpts. None means a visual, never a text quotation.
		self.excerpts: dict[int, str | None] = {}
		self.pages: dict[
			int, str
		] = {}  # by read: the page that offers a file or picture, since some sites refuse its own address
		self.searches: list[SearchAttempt] = []
		self.reads: list[SourceRead] = []

	def summary(self) -> dict:
		with_findings = {note.check_id for note in self.notes if note.kind == 'finding'}
		followed = {note.lead_id for note in self.notes if note.lead_id is not None}
		return {
			'without_findings': [i for i in range(1, len(self.checks) + 1) if i not in with_findings],
			'open_leads': [i for i, note in enumerate(self.notes, 1) if note.kind == 'lead' and i not in followed],
		}

	def progress(
		self, final: Sequence[Coverage] | None = None, evidence: Sequence[dict] | None = None, *, live: bool = False
	) -> list[dict]:
		"""One row per original check. Only the agent assesses whether a source satisfies it."""
		rows: list[dict] = [{'id': i, 'state': 'open'} for i in range(1, len(self.checks) + 1)]
		open_leads = set(self.summary()['open_leads'])
		for i, note in enumerate(self.notes, 1):
			row = rows[note.check_id - 1]
			if note.coverage:
				row.pop('issue', None)
				row.pop('candidate_read_ids', None)
				if note.coverage == 'supported' and self.usable(note.read_id):
					row['state'] = 'supported'
					ids = row.setdefault('supporting_read_ids', [])
					if note.read_id not in ids:
						ids.append(note.read_id)
				else:
					# A vague reference cannot supersede earlier, exact evidence on its own.
					if note.coverage != 'supported':
						row.pop('supporting_read_ids', None)
					if note.coverage in ('mismatch', 'conflict'):
						row.update(state='open', issue=note.coverage)
					elif note.coverage == 'supported':
						row.update(state='open', issue='unverified_source')
						if note.read_id is None and note.source_url:
							candidates = self._matches(note.source_url)
							if candidates:
								row['candidate_read_ids'] = candidates
					else:
						row['state'] = note.coverage
			if note.kind == 'finding':
				row['finding'] = i
			if i in open_leads:
				row['lead'] = i
		for search in self.searches:
			rows[search.check_id - 1]['search'] = search.outcome
		for read in self.reads:
			if read.check_id is not None:
				rows[read.check_id - 1].update(read=f'{read.kind} {read.limitation or read.outcome}', read_id=read.id)
		if live and final is None:
			# A later failed download can hide an earlier readable source in the activity column.
			# Keep a few unassessed reads visible without giving them evidentiary weight.
			assessed = {(n.check_id, n.read_id) for n in self.notes if n.coverage}
			for read in reversed(self.reads):
				if not read.check_id or not read.usable or (read.check_id, read.id) in assessed:
					continue
				row = rows[read.check_id - 1]
				if row['state'] == 'open' and len(row.get('review_read_ids', [])) < PAGE_SIZE:
					row.setdefault('review_read_ids', []).append(read.id)
		if final is not None and len(final) == len(rows):
			cited = {r['check_id']: r['read_ids'] for r in evidence or () if r.get('verdict') == 'supported'}
			for row, state in zip(rows, final, strict=True):
				row['state'] = state
				row.pop('candidate_read_ids', None)
				if state != 'supported' or evidence is not None:
					row.pop('supporting_read_ids', None)
				ids = cited.get(row['id'])
				if state == 'supported' and ids and all(self.usable(i) for i in ids):
					row['supporting_read_ids'] = list(ids)
				# The final evidence record carries the current verdict and any remaining issue.
				row.pop('issue', None)
		return rows

	def usable(self, read_id: int | None) -> bool:
		return read_id is not None and 1 <= read_id <= len(self.reads) and self.reads[read_id - 1].usable

	def _matches(self, url: HttpUrl) -> list[int]:
		return [r.id for r in self.reads if r.source_url == url and r.usable]

	def _link(self, note: Note) -> Note:
		if note.read_id is not None:
			if note.read_id > len(self.reads):
				raise ValueError('Unknown read_id. Recall the source reads for this check.')
			source = self.reads[note.read_id - 1].source_url
			if source is None or (note.source_url and source != note.source_url):
				raise ValueError('Use the read_id and URL of the same inspected source.')
			return note.model_copy(update={'source_url': source})
		elif note.coverage and note.source_url:
			# Separate posters, pages and attachments often share one notice URL.
			matches = self._matches(note.source_url)
			if len(matches) == 1:
				return note.model_copy(update={'read_id': matches[0]})
		return note

	def record(self, notes: Sequence[Note], save: Callable[[ResearchBatch], None]) -> dict:
		# Validate the whole batch before writing. Never acknowledge a note ahead of the database.
		notes = [self._link(n) for n in notes]
		for note in notes:
			self.check(note.check_id)
			if note.lead_id is not None:
				if note.lead_id > len(self.notes):
					raise ValueError('Unknown lead ID.')
				lead = self.notes[note.lead_id - 1]
				if lead.kind != 'lead' or lead.check_id != note.check_id:
					raise ValueError('Reference a lead for the same check.')
		# Deduplicate assessments only within the current state of this check. Reopening a
		# check lets the agent reconfirm every supporting read, even in a single batch.
		plain: dict[Note, int] = {}
		current: dict[int, tuple[str, dict[Note, int]]] = {}

		def index(note: Note) -> dict[Note, int]:
			if note.coverage is None:
				return plain
			state = 'unverified' if note.coverage == 'supported' and not self.usable(note.read_id) else note.coverage
			if note.check_id not in current or current[note.check_id][0] != state:
				current[note.check_id] = (state, {})
			return current[note.check_id][1]

		for i, note in enumerate(self.notes, 1):
			index(note)[note] = i
		first = len(self.notes) + 1
		new: list[Note] = []
		ids: list[int] = []
		for note in notes:
			known = index(note)
			if note not in known:
				known[note] = first + len(new)
				new.append(note)
			ids.append(known[note])
		if new:
			save(ResearchBatch(first, tuple(new)))
			self.notes.extend(new)
		return {'ids': ids, **self.summary()}

	def check(self, check_id: int) -> None:
		if not 1 <= check_id <= len(self.checks):
			raise ValueError('Use a check number from the original goal.')

	def save_search(self, attempt: SearchAttempt, save: Callable[[SearchAttempt], None]) -> None:
		self.check(attempt.check_id)
		if attempt.id > len(self.searches) + 1:
			raise ValueError('Unknown search ID.')
		save(attempt)
		if attempt.id > len(self.searches):
			self.searches.append(attempt)
		else:
			self.searches[attempt.id - 1] = attempt

	def save_read(self, event: SourceRead, save: Callable[[SourceRead], None]) -> None:
		if event.check_id is not None:
			self.check(event.check_id)
		if event.id != len(self.reads) + 1:
			raise ValueError('Expected the next read ID.')
		save(event)
		self.reads.append(event)

	def recall(self, check_id: int, before_id: int | None = None, *, searches: bool = False, reads: bool = False) -> dict:
		self.check(check_id)
		if searches and reads:
			raise ValueError('Recall searches or reads separately.')
		entries = self.reads if reads else self.searches if searches else self.notes
		before = min(before_id or len(entries) + 1, len(entries) + 1)
		items = []
		result = {'check': self.checks[check_id - 1], 'reads' if reads else 'searches' if searches else 'notes': items}
		for i in range(before - 1, 0, -1):
			entry = entries[i - 1]
			if entry.check_id == check_id or entry.check_id is None:
				if len(items) == PAGE_SIZE:
					result['next_before_id'] = items[-1]['id']
					break
				items.append({'id': i, **entry.model_dump(mode='json', exclude_none=True)})
		return result

	def register_tools(
		self, tools: 'Tools', save: Callable[[ResearchBatch], None], *, sync_reads: Callable[[], None] | None = None
	) -> None:
		# Async actions run on the same event loop as the conversation database.
		@tools.action(
			'Batch short notes. Number goal checks from 1. Findings need a read_id or inspected URL and page/section '
			'when available. Use lead_id to link a finding or failed attempt to an earlier lead.'
		)
		async def record_research(notes: Annotated[list[Note], Field(min_length=1, max_length=10)]) -> dict:
			if sync_reads:
				sync_reads()
			return self.record(notes, save)

		@tools.action(
			'Recall notes for one check. Use searches=true for queries or reads=true for source reads and failures '
			'(including unassigned reads). Pass next_before_id as before_id for more.'
		)
		async def recall_research(
			check_id: PositiveID, before_id: PositiveID | None = None, searches: bool = False, reads: bool = False
		) -> dict:
			if reads and sync_reads:
				sync_reads()
			return self.recall(check_id, before_id, searches=searches, reads=reads)
