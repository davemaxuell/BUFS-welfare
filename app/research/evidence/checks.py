"""Run-local source checks. Gemini assesses meaning, the server checks the references."""

from collections import Counter
from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict, Field

from app.research.memory.notes import PositiveID, ResearchMemory, Verdict


class CheckAssessment(BaseModel):
	"""One short, auditable conclusion for a goal check."""

	model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

	check_id: PositiveID
	verdict: Verdict
	read_ids: list[PositiveID] = Field(
		description='Exact read IDs for these facts. For supported, [] reuses this check’s supporting_read_ids.'
	)
	replacement_reason: str | None = Field(
		default=None,
		max_length=200,
		description='Only when replacing earlier support, explain why the new evidence supersedes it.',
	)
	basis: str = Field(
		min_length=1,
		max_length=400,
		description='In the student’s language, a short source fact and its location, the gap, or the question to ask.',
	)


def review(memory: ResearchMemory, assessments: Sequence[CheckAssessment]) -> list[dict]:
	"""Return one row per original check, even if delivery skipped or duplicated one."""
	counts = Counter(item.check_id for item in assessments)
	by_id = {item.check_id: item for item in assessments}
	if any(i > len(memory.checks) for i in counts):
		return [dict(check_id=i, verdict='open', read_ids=[], issue='unknown_check') for i in range(1, len(memory.checks) + 1)]
	# A document and the images of its pages have different read IDs. Rejecting that
	# source applies to this check only, until an explicit reassessment of the source.
	disputed: set[tuple[int, str]] = set()
	for note in memory.notes:
		if note.source_url:
			key = (note.check_id, str(note.source_url).partition('#')[0])
			if note.coverage in ('mismatch', 'conflict'):
				disputed.add(key)
			elif note.coverage == 'supported' and memory.usable(note.read_id):
				disputed.discard(key)

	rows: list[dict] = []
	for progress in memory.progress():
		check_id = progress['id']
		if counts[check_id] != 1:
			rows.append(dict(check_id=check_id, verdict='open', read_ids=[], issue='missing_or_duplicate_check'))
			continue
		item = by_id[check_id]
		ids = list(dict.fromkeys(item.read_ids))
		saved = progress.get('supporting_read_ids', [])
		candidates = progress.get('candidate_read_ids', [])
		if item.verdict == 'supported' and progress['state'] == 'supported' and not ids and not item.replacement_reason:
			ids = saved.copy()
		row = dict(check_id=check_id, verdict=item.verdict, read_ids=ids, basis=item.basis)
		if any(i > len(memory.reads) for i in ids):
			row['issue'] = 'unknown_read'
		elif item.verdict == 'supported':
			if not ids or not all(memory.usable(i) for i in ids):
				row['issue'] = 'unverified_source'
			elif any((check_id, str(memory.reads[i - 1].source_url).partition('#')[0]) in disputed for i in ids):
				row['issue'] = 'disputed_source'
			elif not set(saved).issubset(ids) or (candidates and set(candidates).isdisjoint(ids)):
				# A replacement can be legitimate. Never quietly exchange one finding's
				# evidence for a different read just because that read exists.
				if item.replacement_reason:
					row['replacement_reason'] = item.replacement_reason
				else:
					row['issue'] = 'changed_source'
		if 'issue' in row:
			row['verdict'] = 'open'
			row['read_ids'] = [i for i in ids if i <= len(memory.reads)]
			row.pop('basis')
		rows.append(row)
	return rows
