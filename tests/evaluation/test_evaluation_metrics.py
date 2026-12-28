import json
from pathlib import Path

import pytest

import evaluate
from evaluation.batch import Budget, stop_reason
from evaluation.metrics import summarize
from evaluation.reports import load_reports
from evaluation.schemas import EvaluationReview, EvaluationRun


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


def test_quality_is_reviewed_independently_and_missing_usage_is_visible():
	runs = [
		run_record('1'),
		run_record('2', completion='partial'),
		run_record('3', completion='clarify'),
		run_record('4', result={'type': 'interrupted'}),
	]
	reviews = {
		rid: EvaluationReview.model_validate(dict(run_id=rid, outcome=outcome, note='Independent review'))
		for rid, outcome in [('1', 'fail'), ('2', 'pass'), ('3', 'review')]
	}
	summary = summarize(runs, reviews)
	assert summary['completion'] == {'complete': 1, 'partial': 1, 'clarify': 1, 'none': 1}
	assert summary['decided_reviews'] == 2 and summary['review_pass_rate'] == 0.5 and summary['complete_but_failed_review'] == 1
	assert summary['partial_but_passed_review'] == 1
	assert summary['evidence_reviews'] == {'unreviewed': 4}
	assert summary['usage']['known_tokens'] == 690 and summary['usage']['cached_in_input'] == 360
	assert summary['usage']['unknown_cost_runs'] == summary['usage']['unknown_token_runs'] == 1
	assert summary['latency_seconds'] == {'measured': 3, 'median': 2, 'p95': 2}
	assert summarize(runs, {})['review_pass_rate'] is None


def test_recovered_goal_does_not_understate_usage_or_bypass_a_budget():
	result = run_record('recovered').result.model_dump()
	result.update(goal_failures=['timeout'], usage_incomplete=True)
	runs = [run_record('recovered', result=result)]
	report = summarize(runs, {})
	assert report['usage']['known_cost_usd'] == 0.02 and report['usage']['known_tokens'] == 230
	assert report['usage']['unknown_cost_runs'] == report['usage']['unknown_token_runs'] == 1
	assert report['turns'][0]['tokens'] is None and report['turns'][0]['cost_usd'] is None
	assert report['turns'][0]['goal_failures'] == ['timeout']
	assert stop_reason(runs, Budget(max_usd=2.5)) == 'unknown_cost'
	assert stop_reason(runs, Budget(max_tokens=10000)) == 'unknown_token'


def test_correct_reply_can_cite_the_wrong_image_and_vision_is_already_in_usage():
	run = run_record(
		'a',
		reads=[dict(id=1, kind='image', outcome='read', source_url='https://example.org/poster', detail='one block')],
		result=dict(
			type='done',
			status='completed',
			answer='Reply',
			completion='complete',
			success=True,
			tokens=dict(input=200, output=50, cache_read=20),
			vision_tokens=dict(input=30, output=10, cache_read=5),
		),
	)
	review = EvaluationReview(run_id='a', outcome='pass', evidence_outcome='fail', note='Cited an earlier poster.')
	report = summarize([run], {'a': review})
	assert report['review_pass_rate'] == 1 and report['complete_but_failed_review'] == 0
	assert report['evidence_reviews'] == {'fail': 1}
	assert report['turns'][0]['evidence_review'] == 'fail'
	assert report['research']['image_reads'] == 1
	assert report['usage']['known_tokens'] == 250
	assert report['usage']['vision_in_total'] == {'reported_runs': 1, 'input': 30, 'output': 10, 'cached_in_input': 5}


def test_offline_replay_and_review_binding(tmp_path, capsys):
	folder = tmp_path / 'demo'
	(folder / 'runs').mkdir(parents=True)
	run = run_record('a')
	(folder / 'runs' / 'a.json').write_text(run.model_dump_json(), encoding='utf8')
	(folder / 'reviews').mkdir()
	file = folder / 'reviews' / 'one.json'
	file.write_text(EvaluationReview(run_id='a', outcome='pass', note='Checked').model_dump_json(), encoding='utf8')
	evaluate.main(['replay', 'demo', '--output', str(tmp_path)])
	assert json.loads(capsys.readouterr().out)['reviews'] == {'pass': 1}
	file.write_text(EvaluationReview(run_id='nonexistent', outcome='pass', note='Checked').model_dump_json(), encoding='utf8')
	with pytest.raises(ValueError, match='Unknown or duplicate'):
		load_reports(folder)


def test_recovery_archive_totals_match_original_without_a_model_call():
	path = Path(__file__).resolve().parents[1] / 'output' / 'recovery-evaluation.json'
	if not path.is_file():
		pytest.skip('Recorded recovery archive unavailable')
	original = json.loads(path.read_text(encoding='utf8'))['summary']
	data = summarize(*load_reports(path))
	assert data['runs'] == original['runs'] == 10
	assert data['usage']['known_tokens'] == original['tokens']['input'] + original['tokens']['output']
	assert round(data['usage']['known_cost_usd'], 6) == original['estimated_usd']
	assert len(load_reports(path, 'baseline')[0]) == 8
	assert len(load_reports(path, 'stopping_trial')[0]) == 2
