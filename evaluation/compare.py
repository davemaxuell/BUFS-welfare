"""Compare identical student turns and their preceding student messages across two builds."""

from collections import Counter
from math import fsum

from .metrics import measurements
from .schemas import EvaluationReview, EvaluationRun

Records = tuple[list[EvaluationRun], dict[str, EvaluationReview]]
Key = tuple[str, int]
MEASURES = ('seconds', 'cost_usd', 'tokens', 'steps', 'searches', 'reads', 'image_reads')


def review_change(old: str, new: str) -> str:
	if not {old, new} <= {'pass', 'fail'}:
		return 'undecided'
	if old == new:
		return 'unchanged'
	return 'improvement' if new == 'pass' else 'regression'


def index(runs: list[EvaluationRun]) -> dict[Key, EvaluationRun]:
	rows = {}
	for run in runs:
		key = run.case, run.turn
		if key in rows:
			raise ValueError(f'Multiple runs for {run.case} turn {run.turn}. Select one variant or batch per side.')
		rows[key] = run
	return rows


def history(rows: dict[Key, EvaluationRun], run: EvaluationRun) -> list[str] | None:
	if run.turn > len(rows):
		return None
	texts = []
	for turn in range(1, run.turn + 1):
		previous = rows.get((run.case, turn))
		if not previous or previous.conversation_id != run.conversation_id:
			return None
		texts.append(previous.question)
	return texts


def compare(before: Records, after: Records) -> dict:
	left, right = index(before[0]), index(after[0])
	pairs = []
	skipped = []
	for case, turn in sorted(left.keys() | right.keys()):
		key = case, turn
		label = {'case': case, 'turn': turn}
		if key not in left or key not in right:
			skipped.append({**label, 'reason': 'only_before' if key in left else 'only_after'})
			continue
		one, two = left[key], right[key]
		a, b = history(left, one), history(right, two)
		if a is None or b is None or a != b:
			skipped.append({**label, 'reason': 'missing_history' if a is None or b is None else 'changed_question'})
			continue
		old = measurements(one, before[1].get(one.run_id))
		new = measurements(two, after[1].get(two.run_id))
		pairs.append(
			{
				**label,
				'before': old,
				'after': new,
				'quality': review_change(old['review'], new['review']),
				'evidence_quality': review_change(old['evidence_review'], new['evidence_review']),
				'new_execution_failure': old['status'] == 'completed' and new['status'] != 'completed',
				'changed_settings': [
					field
					for field in ('model', 'step_limit', 'timeout_seconds', 'variant', 'focused', 'thorough')
					if getattr(one, field) != getattr(two, field)
				],
				'delta': {m: round(new[m] - old[m], 9) if new[m] is not None and old[m] is not None else None for m in MEASURES},
			}
		)
	metrics = {}
	for name in MEASURES:
		known = [p for p in pairs if p['delta'][name] is not None]
		metrics[name] = {
			'pairs': len(known),
			**{side: round(fsum(p[side][name] for p in known), 9) if known else None for side in ('before', 'after', 'delta')},
		}
	return {
		'matched': len(pairs),
		'skipped': skipped,
		'quality': dict(Counter(p['quality'] for p in pairs)),
		'evidence_quality': dict(Counter(p['evidence_quality'] for p in pairs)),
		'new_execution_failures': sum(p['new_execution_failure'] for p in pairs),
		'totals': metrics,
		'pairs': pairs,
	}
