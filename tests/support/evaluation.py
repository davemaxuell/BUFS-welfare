"""A recorded evaluation run."""

from evaluation.schemas import EvaluationRun


def run_record(name, *, completion='complete', result=None, **fields):
	return EvaluationRun.model_validate(
		dict(
			build='first',
			case=name,
			question='Student question',
			model='offline',
			run_id=name,
			step_limit=5,
			timeout_seconds=110,
			result=result
			or dict(
				type='done',
				status='completed',
				answer='Reply',
				completion=completion,
				success=completion == 'complete',
				seconds=2,
				tokens=dict(input=200, cache_read=120, output=30),
				cost_usd=0.02,
			),
			**fields,
		)
	)
