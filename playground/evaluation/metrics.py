"""Offline measurements. Only an independent review can label an answer correct."""

from collections import Counter
from math import ceil, fsum
from statistics import median

from .schemas import EvaluationReview, EvaluationRun


def usage(runs: list[EvaluationRun]) -> dict:
	tokens = [r.result.tokens for r in runs]
	known = [t.input + t.output for t in tokens if t and t.input is not None and t.output is not None]
	costs = [r.result.cost_usd for r in runs if r.result.cost_usd is not None]
	return {
		'known_tokens': sum(known),
		'known_cost_usd': fsum(costs),
		'unknown_token_runs': sum(
			1
			for r in runs
			if r.result.usage_incomplete
			or r.result.tokens is None
			or r.result.tokens.input is None
			or r.result.tokens.output is None
		),
		'unknown_cost_runs': sum(1 for r in runs if r.result.usage_incomplete or r.result.cost_usd is None),
	}


def measurements(run: EvaluationRun, review: EvaluationReview | None) -> dict:
	if review and review.run_id != run.run_id:
		raise ValueError('Review belongs to another run.')
	result = run.result
	t = None if result.usage_incomplete else result.tokens
	keys = [(a.source, a.query, a.page) for a in run.searches if a.origin == 'tool']
	return {
		'case': run.case,
		'turn': run.turn,
		'run_id': run.run_id,
		'build': run.build,
		'variant': run.variant,
		'status': result.status if result.type == 'done' else result.type,
		'completion': result.completion,
		'review': review.outcome if review else 'unreviewed',
		'evidence_review': review.evidence_outcome if review and review.evidence_outcome else 'unreviewed',
		'steps': result.steps,
		'seconds': result.seconds,
		'cost_usd': None if result.usage_incomplete else result.cost_usd,
		**({'goal_failures': list(result.goal_failures)} if result.goal_failures else {}),
		'tokens': t.input + t.output if t and t.input is not None and t.output is not None else None,
		'searches': len(run.searches),
		'exact_tool_repeats': len(keys) - len(set(keys)),
		'reads': len(run.reads),
		'usable_reads': sum(r.usable for r in run.reads),
		'image_reads': sum(r.kind == 'image' for r in run.reads),
	}


def summarize(runs: list[EvaluationRun], reviews: dict[str, EvaluationReview]) -> dict:
	rows = [measurements(run, reviews.get(run.run_id)) for run in runs]
	judgments = Counter(row['review'] for row in rows)
	resolved = judgments['pass'] + judgments['fail']
	latencies = sorted(r.result.seconds for r in runs if r.result.seconds is not None)
	usage_stats = usage(runs)
	tokens = [r.result.tokens for r in runs]
	vision = [r.result.vision_tokens for r in runs if r.result.vision_tokens is not None]
	return {
		'runs': len(runs),
		'cases': len({r.case for r in runs}),
		'status': dict(Counter(row['status'] for row in rows)),
		'completion': dict(Counter(row['completion'] or 'none' for row in rows)),
		'reviews': dict(judgments),
		'evidence_reviews': dict(Counter(row['evidence_review'] for row in rows)),
		'decided_reviews': resolved,
		'review_pass_rate': judgments['pass'] / resolved if resolved else None,
		'complete_but_failed_review': sum(row['review'] == 'fail' and row['completion'] == 'complete' for row in rows),
		'partial_but_passed_review': sum(row['review'] == 'pass' and row['completion'] == 'partial' for row in rows),
		'latency_seconds': {
			'measured': len(latencies),
			'median': median(latencies) if latencies else None,
			'p95': latencies[ceil(0.95 * len(latencies)) - 1] if latencies else None,
		},
		'usage': {
			**usage_stats,
			'known_cost_usd': round(usage_stats['known_cost_usd'], 9),
			'input': sum(t.input for t in tokens if t and t.input is not None),
			'output': sum(t.output for t in tokens if t and t.output is not None),
			'cached_in_input': sum(t.cache_read for t in tokens if t and t.cache_read is not None),
			# The server already includes image processing in the totals above.
			'vision_in_total': {
				'reported_runs': len(vision),
				'input': sum(t.input for t in vision if t.input is not None),
				'output': sum(t.output for t in vision if t.output is not None),
				'cached_in_input': sum(t.cache_read for t in vision if t.cache_read is not None),
			},
		},
		'research': {
			key: sum(row[key] for row in rows)
			for key in ('searches', 'exact_tool_repeats', 'reads', 'usable_reads', 'image_reads')
		},
		'verdicts': dict(Counter(e.verdict for r in runs for e in r.result.evidence or ())),
		'turns': rows,
	}
