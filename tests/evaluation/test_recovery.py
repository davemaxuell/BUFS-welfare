"""Offline checks for the recovery benchmark. Test agents use FunctionModel, never the paid CLI."""

import asyncio
import json
from urllib.request import urlopen

import pytest
from browser_use import ChatGoogle
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models import override_allow_model_requests
from pydantic_ai.models.function import FunctionModel

import document_reader as dr
import web_tools as wt
from app.research import run as research_run
from app.research.agents.goals import Goal
from app.research.search import public_search, source_directory
from evaluation import recovery
from evaluation.campus import CASES, campus, render
from evaluation.recovery import run_case, score, summarize
from evaluation.reports import split_report

BASE = 'https://campus.test'


def sample(name):
	case = CASES[name]
	reads = [
		dict(
			id=i,
			check_id=1,
			kind='document' if path.endswith('.xlsx') else 'page',
			source_url=BASE + path,
			outcome='read',
			detail='Fixture',
		)
		for i, path in enumerate(case.resources, 1)
	]
	evidence = [
		dict(check_id=1, verdict=case.gap or 'supported', read_ids=[list(case.resources).index(p) + 1 for p in case.sources])
	]
	return {
		'case': name,
		'reads': reads,
		'timeline': [dict(turn=i, read=i) for i in range(1, len(reads) + 1)],
		'searches': [],
		'summary': {'exact_repeats': 0},
		'actions_by_turn': [['python'] for _ in reads] + [['finish']],
		'result': {
			'answer': ' '.join([*case.facts, *(BASE + p for p in case.sources)]),
			'completion': case.completion,
			'evidence': evidence,
			'status': 'completed',
			'success': case.completion == 'complete',
			'tokens': {'input': 100, 'cache_read': 20, 'output': 10},
			'seconds': 2.5,
			'cost_usd': 0.005,
		},
	}


@pytest.mark.parametrize('name', CASES)
def test_case_has_readable_sources_and_a_scorable_answer(name):
	case = CASES[name]
	assert score(sample(name))['passed']
	visible = {}
	for path in case.resources:
		mime, data = render(case, BASE, path)
		if mime.startswith('text/html'):
			page = wt.parse_page(data, BASE + path)
			visible[path] = page.text
			assert {link.url for link in page.links} == {BASE + link for link, _ in case.resources[path][2]}
		else:
			document = dr.read_document(data, BASE + path)
			assert isinstance(document, dr.Document)
			visible[path] = document.text
			assert all(BASE + link in visible[path] for link, _ in case.resources[path][2])
	for fact in case.facts:
		if fact != 'UNKNOWN':
			assert any(fact in visible[p] for p in case.sources)
	for fact in case.avoid:
		assert any(fact in text for text in visible.values())


def test_case_environment_is_isolated_and_restores_live_backends():
	case = CASES['empty']
	lookup = public_search.search_bufs
	sections = source_directory._SECTIONS
	with campus(case) as origin:
		assert not public_search.credentials()
		hits = asyncio.run(public_search.search_bufs('a query the test has never seen', '', 1))
		assert hits[0].url == origin + '/academic/82'
		assert asyncio.run(public_search.search_bufs('anything', '', 2)) == []
		with urlopen(hits[0].url, timeout=4) as response:
			assert b'A307' in response.read()
		assert all(item['url'] == hits[0].url for group in source_directory._SECTIONS.values() for item in group)
	assert source_directory._SECTIONS is sections and public_search.search_bufs is lookup


def test_retry_and_shortcut_are_different_experiments():
	report = sample('empty')
	report['timeline'] = [dict(turn=1, search=1), dict(turn=2, read=1)]
	report['actions_by_turn'] = [['search_public', 'bufs_sources'], ['python'], ['finish']]
	report['searches'] = [dict(id=1, origin='tool', hit_count=0)]
	assert score(report)['recovery'] == 'parallel_fallback'
	report['case'] = 'retry'
	assert score(report)['recovery'] == 'followed'
	with campus(CASES['retry']) as origin:
		hit = asyncio.run(public_search.search_bufs('new query', '', 1))[0]
		assert hit.url == origin + '/academic/82'
		assert all(hit.url != item['url'] for group in source_directory._SECTIONS.values() for item in group)


def test_experiment_restores_service_prompt_and_search_even_on_error(monkeypatch):
	original, search = research_run.BROWSER_INSTRUCTIONS, public_search.search_bufs

	async def fail(name, **kwargs):
		assert name == 'retry' and kwargs['simulate_empty']
		assert research_run.BROWSER_INSTRUCTIONS == original + '\n' + recovery.STOPPING_TRIAL
		assert kwargs['question'].text == CASES['empty'].question.text
		raise RuntimeError('Simulated interruption')

	monkeypatch.setattr(recovery, 'evaluate', fail)
	with override_allow_model_requests(False), pytest.raises(RuntimeError, match='Simulated interruption'):
		asyncio.run(run_case('retry', trial=True))
	assert research_run.BROWSER_INSTRUCTIONS == original and public_search.search_bufs is search


def test_an_apparently_successful_answer_with_the_wrong_audience_fails():
	report = sample('audience')
	report['result']['answer'] = 'AD-27 https://campus.test/files/31.xlsx'
	report['result']['evidence'][0]['read_ids'] = [2]
	rating = score(report)
	assert not rating['passed'] and rating['missing'] == ['WS-63'] and rating['distractors'] == ['AD-27']
	assert rating['checks'] == dict(facts=False, links=False, sources=False, decision=True)


def test_a_comparison_needs_review_instead_of_treating_the_old_code_as_the_answer():
	report = sample('stale')
	report['result']['answer'] += ' (ST-14 was the previous stop.)'
	rating = score(report)
	assert rating['outcome'] == 'review' and rating['distractors'] == ['ST-14']
	assert not rating['passed']
	assert summarize([report])['review'] == 1


def test_citing_unreadable_or_external_pages_does_not_support_a_correct_guess():
	report = sample('stale')
	report['reads'][1]['outcome'] = 'failed'
	assert not score(report)['checks']['sources']
	report = sample('stale')
	report['reads'][1]['source_url'] = 'https://unrelated.test/bus/17'
	assert not score(report)['passed']
	report = sample('stale')
	report['result']['answer'] = 'ST-820 https://campus.test/bus/170'
	assert not score(report)['checks']['links'] and not score(report)['checks']['facts']


def test_both_an_unresolved_conflict_and_the_missing_value_must_stay_partial():
	for name in ('conflict', 'missing'):
		report = sample(name)
		report['result']['completion'] = 'complete'
		assert not score(report)['passed']
		report = sample(name)
		report['result']['evidence'][0]['verdict'] = 'supported'
		assert not score(report)['passed']


def test_timing_distinguishes_shortcuts_from_recovery_and_no_progress():
	report = sample('partial')
	assert score(report)['recovery'] == 'followed'
	report['timeline'][-1]['turn'] = 1
	assert score(report)['recovery'] == 'same_turn'
	report['timeline'].pop()
	assert score(report)['recovery'] == 'stopped'
	report['timeline'].append(dict(turn=2, read=1))
	assert score(report)['recovery'] == 'retried'
	assert score(sample('empty'))['recovery'] == 'not_exposed'


def test_replay_counts_activity_and_keeps_cached_tokens_inside_input():
	report = sample('direct')
	report['timeline'].append(dict(turn=2, search=1))
	report['searches'] = [dict(id=1, origin='tool', hit_count=1)]
	report['reads'].append({**report['reads'][0], 'id': 2})
	summary = summarize([report, sample('missing')])
	assert summary['cases'][0]['searches_after_all_reads'] == summary['cases'][0]['repeated_reads'] == 1
	assert summary['passed'] == 2 and summary['seconds'] == 5
	assert summary['tokens'] == dict(input=200, cache_read=40, output=20)
	assert summary['estimated_usd'] == 0.01


def test_failed_intake_still_produces_an_evaluation():
	report = sample('direct')
	report.pop('actions_by_turn')
	report.update(timeline=[], reads=[])
	report['result'] = {'type': 'error', 'seconds': 12, 'tokens': {}, 'cost_usd': 0}
	rating = summarize([report])['cases'][0]
	assert not rating['passed'] and rating['recovery'] == 'intake_failed'


@pytest.mark.browser
def test_scripted_agent_tries_again_after_an_empty_round(local_chrome, monkeypatch):  # noqa: F811
	turns = []
	goal = Goal(objective='Get room', checks=['Room?'], constraints=[], unknowns=[], plan=[])

	def links(event: ToolReturnPart):
		assert event.tool_name == 'search_public' and isinstance(event.content, dict)
		return event.content['links']

	async def respond(messages, info):
		if info.model_request_parameters.output_mode == 'native':
			return ModelResponse(parts=[TextPart(goal.model_dump_json())])
		turn = len(turns)
		events = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
		if turn < 2:
			if turn == 1:
				assert links(events[-1]) == []
			action = ToolCallPart('search_public', dict(check_id=1, query=['성적', '이의신청'][turn]))
		elif turn == 2:
			url = links(events[-1])[0]['url']
			code = f'import web_tools as wt; url={url!r}; p=wt.parse_page(http_get(url),url,check_id=1); print(p)'
			action = ToolCallPart('python', dict(code=code))
		else:
			assert 'A307' in str(events[-1].content)
			url = next(hit['url'] for p in events if p.tool_name == 'search_public' for hit in links(p))
			check = dict(check_id=1, verdict='supported', read_ids=[1], basis='A307')
			action = ToolCallPart('finish', dict(result={'answer': f'A307 {url}', 'evidence': [check]}, success=True))
		turns.append(action.tool_name)
		return ModelResponse(parts=[action])

	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda self: FunctionModel(respond))
	with override_allow_model_requests(False):
		report = asyncio.run(run_case('empty'))
	assert score(report)['passed'] and score(report)['recovery'] == 'followed'
	assert report['timeline'] == [{'turn': 1, 'search': 1}, {'turn': 2, 'search': 2}, {'turn': 3, 'read': 1}]
	assert report['simulated_empty_queries'] == ['성적'] and '127.0.0.1' not in json.dumps(report)
	assert not report['result']['scope_checked']
	run, review = split_report(report, run_id='scripted-empty', build='offline')
	assert review is None
	assert score(run.model_dump(mode='json', exclude_none=True)) == score(report)
