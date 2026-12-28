import json
from pathlib import Path

import pytest

import evaluate
from evaluation.compare import compare
from evaluation.schemas import EvaluationReview, EvaluationRun


def recording(build, case, turn=1, *, question='Question?', cost: float | None = 0.02, failed=False, completion='complete'):
	result = (
		{'type': 'error'}
		if failed
		else {
			'type': 'done',
			'status': 'completed',
			'answer': 'Reply',
			'success': completion == 'complete',
			'completion': completion,
			'cost_usd': cost,
		}
	)
	return EvaluationRun.model_validate(
		dict(
			case=case,
			turn=turn,
			question=question,
			conversation_id=f'{build}-{case}',
			build=build,
			run_id=f'{build}-{case}-{turn}',
			model='test',
			step_limit=3,
			timeout_seconds=15,
			result=result,
		)
	)


def reviewed(runs, outcomes):
	return runs, {
		r.run_id: EvaluationReview.model_validate(dict(run_id=r.run_id, outcome=o, note='Checked'))
		for r, o in zip(runs, outcomes, strict=True)
		if o
	}


def test_compare_judgments_and_failures_separately():
	left = [recording('v1', name) for name in 'abcd']
	right = [
		recording('v2', 'a', cost=0.01),
		recording('v2', 'b', cost=0.02, completion='partial'),
		recording('v2', 'c', failed=True),
		recording('v2', 'd', cost=None),
	]
	data = compare(reviewed(left, ['pass', 'fail', 'pass', None]), reviewed(right, ['fail', 'pass', None, 'review']))
	assert data['matched'] == 4 and data['new_execution_failures'] == 1
	assert data['quality'] == {'regression': 1, 'improvement': 1, 'undecided': 2}
	assert data['totals']['cost_usd'] == {'pairs': 2, 'before': 0.04, 'after': 0.03, 'delta': -0.01}
	assert data['totals']['seconds']['delta'] is None


def test_require_same_question_and_history_never_pair_by_position():
	left = [recording('v1', 'a'), recording('v1', 'a', 2), recording('v1', 'b'), recording('v1', 'c', 2)]
	right = [recording('v2', 'd'), recording('v2', 'a', 2), recording('v2', 'a', question='Changed'), recording('v2', 'c', 2)]
	data = compare((left, {}), (right, {}))
	assert data['matched'] == 0
	assert [s['reason'] for s in data['skipped']] == [
		'changed_question',
		'changed_question',
		'only_before',
		'missing_history',
		'only_after',
	]
	with pytest.raises(ValueError, match='Multiple runs'):
		compare((left + left, {}), (right, {}))


def test_evidence_can_improve_while_the_answer_stays_correct():
	left = reviewed([recording('v1', name) for name in 'ab'], ['pass', 'pass'])
	right = reviewed([recording('v2', name) for name in 'ab'], ['pass', 'pass'])
	for (runs, reviews), outcome in ((left, 'fail'), (right, 'pass')):
		key = runs[0].run_id
		reviews[key] = reviews[key].model_copy(update={'evidence_outcome': outcome})
	report = compare(left, right)
	assert report['quality'] == {'unchanged': 2}
	assert report['evidence_quality'] == {'improvement': 1, 'undecided': 1}


def test_cli_compare_saved_trials(capsys):
	path = Path(__file__).resolve().parents[1] / 'output' / 'recovery-evaluation.json'
	if not path.is_file():
		pytest.skip('Recorded recovery archive unavailable')
	evaluate.main(['compare', str(path), str(path), '--before-variant', 'baseline', '--after-variant', 'stopping_trial'])
	data = json.loads(capsys.readouterr().out)
	assert data['matched'] == 2 and len(data['skipped']) == 6
	assert data['quality'] == {'unchanged': 2}
	assert data['totals']['seconds'] == {'pairs': 2, 'before': 58.8, 'after': 48.0, 'delta': -10.8}
