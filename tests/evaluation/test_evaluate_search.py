"""Check the evaluation setup without opening Chrome or contacting a provider."""

import asyncio
import importlib
from types import SimpleNamespace

import pytest
from browser_use import ChatGoogle
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models import override_allow_model_requests
from pydantic_ai.models.function import FunctionModel

import evaluation as package
from app.research import limits
from app.research import run as research_run
from app.research.agents.goals import Goal
from app.research.evidence.checks import CheckAssessment
from app.research.memory.notes import Note, ResearchBatch, SearchAttempt, SourceRead
from app.research.search import public_search
from app.research.skills import SKILLS
from evaluation import search as evaluation


def test_no_evaluation_uses_the_web_search_because_its_terms_forbid_that(monkeypatch):
	monkeypatch.setenv('BRAVE_SEARCH_API_KEY', 'made-up-key')
	assert public_search.WEB in public_search.sources()
	importlib.reload(package)
	assert public_search.WEB not in public_search.sources()


def test_every_skill_has_a_case_to_measure_it():
	cases = {case.skill: case for case in evaluation.CASES.values() if case.skill}
	assert set(cases) == set(SKILLS)
	for skill, case in cases.items():
		# Without details about the student there is nothing to compare a condition with.
		assert bool(case.profile.facts()) == skill.compares


def test_empty_round_suppresses_one_batch_then_restores_real_tools(monkeypatch):
	async def request():
		return 'model response'

	async def lookup(query, table, page):
		return [query]

	model = SimpleNamespace(request=request)
	monkeypatch.setattr(public_search, 'search_bufs', lookup)

	async def exercise():
		with evaluation.empty_first_round(model) as skipped:
			await model.request()
			await model.request()
			assert await public_search.search_bufs('first', '', 1) == []
			assert await public_search.search_bufs('second', 'notice_aca', 1) == []
			await model.request()
			assert await public_search.search_bufs('third', '', 1) == ['third']
			assert skipped == ['first', 'second']
		assert public_search.search_bufs is lookup and model.request is request

	asyncio.run(exercise())


def test_repeats_distinguish_board_page_and_reported_browser_actions():
	attempt = SearchAttempt(id=1, check_id=1, origin='tool', query='성적', source='BUFS', page=1, outcome='empty')
	entries = [
		attempt.model_copy(update={'id': i, **changes})
		for i, changes in enumerate([{}, {'page': 2}, {'source': '학사공지'}, {'origin': 'browser'}, {}], start=1)
	]
	summary = evaluation.search_summary(entries)
	assert summary['calls'] == 4 and summary['exact_repeats'] == 1


def test_turn_deadline_cancels_blocked_intake_without_retry_or_browser(monkeypatch):
	calls = []

	async def respond(messages, info):
		calls.append(True)
		await asyncio.Event().wait()

	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda self: FunctionModel(respond))
	monkeypatch.setattr(evaluation, 'Browser', lambda *a, **kw: pytest.fail('intake cannot start a browser'))
	with override_allow_model_requests(False):
		report = asyncio.run(evaluation.evaluate('dorm', timeout=2, record=True))
	assert len(calls) == 1 and report['result']['limit_reason'] == 'time'
	assert report['result']['completion'] == 'partial' and report['result']['usage_incomplete']


def test_runner_uses_development_settings_and_restores_driver(monkeypatch):
	goal = Goal(objective='Meal menu', checks=['Official link?'], constraints=[], unknowns=[], plan=[])
	original_agent, original_browser = research_run.Agent, research_run.Browser

	def respond(messages, info):
		assert info.model_request_parameters.output_object.name == 'Goal'
		return ModelResponse(parts=[TextPart(goal.model_dump_json())])

	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda self: FunctionModel(respond))
	monkeypatch.setattr(evaluation, 'Browser', lambda engine, headless: (engine, headless))

	class OfflineAgent:
		def __init__(self, **kwargs):
			assert kwargs['browser'] == ('chromium', True) and not kwargs['judge']
			assert kwargs['extend_system_message'].endswith(evaluation.FOCUSED)
			self.model = kwargs['llm']

		async def run(self, max_steps, timeout):
			assert max_steps == 4 and timeout == 110
			self.model.memory.reads.append(
				SourceRead(id=1, check_id=1, kind='page', outcome='read', source_url='https://example.org/menu', detail='Meals')
			)
			entry = CheckAssessment(check_id=1, verdict='supported', read_ids=[1], basis='Dorm menu link')
			return SimpleNamespace(
				status='completed',
				success=True,
				usage={},
				steps=1,
				messages=[ModelResponse(parts=[ToolCallPart('finish', {})])],
				structured_output=research_run.ResearchAnswer(answer='Link', evidence=[entry]),
				final_result=lambda: 'Link',
			)

	monkeypatch.setattr(evaluation, 'Agent', OfflineAgent)
	with override_allow_model_requests(False):
		report = asyncio.run(evaluation.evaluate('dorm', focused=True))
	assert report['result']['answer'] == 'Link' and report['result']['scope_checked'] is False
	assert report['progress'] == [{'id': 1, 'state': 'supported'}]
	assert report['result']['evidence'][0]['read_ids'] == [1]
	assert report['actions_by_turn'] == [['finish']] and report['simulated_empty_queries'] == []
	assert research_run.Agent is original_agent and research_run.Browser is original_browser


def test_runner_distinguishes_a_read_from_a_saved_finding(monkeypatch):
	async def drive(question, limit, capture, *, scope_check, limits):
		assert question == evaluation.CASES['work'] and limit == 8 and not scope_check and limits.max_seconds == 210
		capture(Goal(objective='Route and manual', checks=['Route?', 'Manual?'], constraints=[], unknowns=[], plan=[]))
		url = 'https://www.bufs.ac.kr/notice'
		capture(SourceRead(id=1, check_id=1, kind='page', outcome='read', source_url=url, detail='2 images'))
		capture(ResearchBatch(1, (Note(check_id=1, kind='lead', content='Read the poster', source_url=url),)))
		capture(ResearchBatch(2, (Note(check_id=2, kind='finding', content='Manual', source_url=url, location='File 1'),)))
		return {'type': 'done'}

	monkeypatch.setattr(research_run, 'drive', drive)
	report = asyncio.run(evaluation.evaluate('work', steps=8, timeout=210))
	assert report['timeout_seconds'] == 210
	assert report['reads'][0]['source_url'] == report['notes'][1]['source_url'] == 'https://www.bufs.ac.kr/notice'
	assert report['notes'][1]['id'] == 2 and report['notes'][1]['location'] == 'File 1'
	assert report['checks_with_findings'] == [2]
	assert report['summary']['without_findings'] == [1] and report['summary']['open_leads'] == [1]
	assert report['progress'] == [
		{'id': 1, 'state': 'open', 'read': 'page read', 'read_id': 1, 'lead': 1},
		{'id': 2, 'state': 'open', 'finding': 2},
	]


@pytest.mark.parametrize('steps', [0, limits.STEPS_LIMIT + 1])
def test_invalid_eval_budget_is_rejected_before_any_model_call(steps):
	with override_allow_model_requests(False), pytest.raises(ValueError, match='Steps'):
		asyncio.run(evaluation.evaluate('work', steps=steps))


def test_invalid_timeout_is_rejected_before_any_model_call():
	with override_allow_model_requests(False), pytest.raises(ValueError, match='Timeout'):
		asyncio.run(evaluation.evaluate('work', timeout=0))
