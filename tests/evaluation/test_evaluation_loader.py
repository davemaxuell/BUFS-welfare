import json

import pytest

from evaluation import cli
from evaluation.loader import describe, load_cases, select_cases


def test_current_dataset_and_labels():
	cases = load_cases()
	summary = describe(cases)
	assert len(cases) == len(set(summary['ids'])) == 40
	assert summary['messages'] == 46
	assert summary['languages'] == {'ko': 20, 'en': 12, 'mixed': 8}
	assert len(summary['categories']) == 7
	assert len(select_cases(cases, difficulties=['time-sensitive'])) == 19
	follow = select_cases(cases, difficulties=['follow-up'])
	assert len(follow) == 6 and all(len(c.messages) > 1 for c in follow)
	assert len(select_cases(follow, limit=1)[0].messages) == 2
	transport = select_cases(cases, languages=['ko', 'mixed'], categories=['transportation'])
	assert [c.id for c in transport] == ['tr-02', 'tr-03', 'tr-05']
	assert [c.id for c in select_cases(cases, ids=['tr-05', 'ac-01'])] == ['ac-01', 'tr-05']
	with pytest.raises(ValueError):
		select_cases(cases, limit=0)
	with pytest.raises(ValueError, match='Unknown case'):
		select_cases(cases, ids=['ac-01', 'missing'])
	with pytest.raises(ValueError, match='Unknown difficulty'):
		select_cases(cases, difficulties=['part'])
	with pytest.raises(ValueError, match='No cases match'):
		select_cases(cases, languages=['en'], ids=['ac-01'])


def test_validation_collects_errors_before_applying_filters(tmp_path):
	with pytest.raises(ValueError, match='No case'):
		load_cases(tmp_path)
	case = load_cases()[0]
	first = tmp_path / 'a.json'
	first.write_text(case.model_dump_json(), encoding='utf-8-sig')
	assert load_cases(first) == [case]
	(tmp_path / 'b.json').write_text(case.model_dump_json(), encoding='utf8')
	(tmp_path / 'c.json').write_text('{"oops":', encoding='utf8')
	(tmp_path / 'd.json').write_text(case.model_copy(update={'language': 'oops'}).model_dump_json(), encoding='utf8')
	with pytest.raises(ValueError) as error:
		load_cases(tmp_path)
	assert all(s in str(error.value) for s in ['Duplicate ID', 'b.json', 'c.json', 'd.json', 'Unsupported language'])


def test_cli_preview_only_includes_metadata(capsys):
	cli.main(['validate', '--case', 'ac-01'])
	data = json.loads(capsys.readouterr().out)
	assert data['ids'] == ['ac-01']
	assert 'messages' in data and data['messages'] == 1 and 'evaluation_intent' not in data
