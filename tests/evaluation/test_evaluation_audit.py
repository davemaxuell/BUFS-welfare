"""Exercise the offline consistency check on archived evidence without altering the recording."""

import json

from pydantic_ai.models import override_allow_model_requests

from evaluation import cli
from evaluation.audit import audit_evidence
from evaluation.schemas import EvaluationReview
from tests.support.evaluation import run_record


def recorded(name, **overrides):
	url = 'https://campus.test/news'
	assessment = dict(check_id=1, verdict='supported', read_ids=[2], basis='Application deadline')
	assessment.update(overrides)
	return run_record(
		name,
		goal=dict(objective='When?', checks=['Which deadline?'], constraints=[], unknowns=[], plan=[]),
		reads=[dict(id=i, check_id=1, kind='image', outcome='read', source_url=url, detail=f'Image {i}') for i in [1, 2]],
		notes=[dict(id=1, check_id=1, kind='finding', read_id=1, source_url=url, content='June 10', coverage='supported')],
		result=dict(
			type='done', status='completed', answer='June 10', completion='complete', success=True, evidence=[assessment]
		),
	)


def test_audit_on_disk_preserves_reviews_and_recordings(tmp_path, capsys):
	folder = tmp_path / 'demo'
	for sub in ['runs', 'reviews']:
		(folder / sub).mkdir(parents=True)
	for run in [recorded('drift'), recorded('ok', read_ids=[1]), recorded('revised', replacement_reason='New correction')]:
		(folder / 'runs' / f'{run.run_id}.json').write_text(run.model_dump_json(), encoding='utf8')
	review = EvaluationReview(run_id='drift', outcome='pass', evidence_outcome='fail', note='Cited the wrong image.')
	(folder / 'reviews' / 'one.json').write_text(review.model_dump_json(), encoding='utf8')
	before = {p: p.read_bytes() for p in folder.rglob('*.json')}
	with override_allow_model_requests(False):
		cli.main(['audit-evidence', 'demo', '--output', str(tmp_path)])
	result = json.loads(capsys.readouterr().out)
	assert result['checked'] == 3 and result['skipped'] == []
	assert result['flagged'] == 1 and result['flagged_by_original_review'] == {'fail': 1}
	assert result['issues'] == {'changed_source': 1}
	assert result['turns'][0]['flags'] == [dict(check_id=1, issue='changed_source', cited=[2], saved_support=[1], candidates=[])]
	assert before == {p: p.read_bytes() for p in folder.rglob('*.json')}


def test_audit_separates_unavailable_assessments_from_passing_checks():
	cases = [
		run_record('incomplete', result={'type': 'interrupted'}),
		recorded('invalid', verdict='open', issue='unknown_read', basis=None),
		recorded('old', basis='x' * 401),
		recorded('unreviewed'),
	]
	result = audit_evidence(cases, {})
	assert result['checked'] == result['flagged'] == 1
	assert result['flagged_by_original_review'] == {'unreviewed': 1}
	assert [s['reason'] for s in result['skipped']] == [
		'no_completed_assessment',
		'original_assessment_unavailable',
		'incompatible_assessment',
	]
