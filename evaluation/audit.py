"""Recheck saved evidence with today's validator. Never rewrite a recording or assess a claim's meaning."""

from collections import Counter

from pydantic import ValidationError

from app.research.evidence.checks import CheckAssessment, review
from app.research.memory.notes import ResearchMemory

from .schemas import EvaluationReview, EvaluationRun


def audit_evidence(runs: list[EvaluationRun], reviews: dict[str, EvaluationReview]) -> dict:
	"""Compare the recorded review to a replay of the exact source references."""
	checked = []
	skipped = []
	for run in runs:
		label = {'case': run.case, 'turn': run.turn, 'run_id': run.run_id}
		original = run.result.evidence
		if not run.goal or not original or run.result.status != 'completed':
			skipped.append({**label, 'reason': 'no_completed_assessment'})
			continue
		if any(row.issue or not row.basis for row in original):
			# A previously rejected answer has already lost its original assessment.
			skipped.append({**label, 'reason': 'original_assessment_unavailable'})
			continue
		memory = ResearchMemory(run.goal.checks, run.notes)
		memory.reads = list(run.reads)
		try:
			assessments = [CheckAssessment.model_validate(row.model_dump(exclude_none=True)) for row in original]
		except ValidationError:
			# Older exports can contain free text longer than today's answer schema permits.
			skipped.append({**label, 'reason': 'incompatible_assessment'})
			continue
		replayed = review(memory, assessments)
		progress = memory.progress()
		flags = []
		for row in replayed:
			if 'issue' not in row:
				continue
			state = progress[row['check_id'] - 1]
			flags.append(
				{
					'check_id': row['check_id'],
					'issue': row['issue'],
					'cited': row['read_ids'],
					'saved_support': state.get('supporting_read_ids', []),
					'candidates': state.get('candidate_read_ids', []),
				}
			)
		rating = reviews.get(run.run_id)
		checked.append(
			{
				**label,
				'original_evidence_review': (rating.evidence_outcome if rating else None) or 'unreviewed',
				'flags': flags,
			}
		)
	flagged = [row for row in checked if row['flags']]
	return {
		'checked': len(checked),
		'skipped': skipped,
		'flagged': len(flagged),
		'issues': dict(Counter(f['issue'] for row in flagged for f in row['flags'])),
		'flagged_by_original_review': dict(Counter(row['original_evidence_review'] for row in flagged)),
		'turns': checked,
	}
