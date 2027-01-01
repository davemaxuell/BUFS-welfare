"""Exercise the search tools and run storage with no model, network or API credentials."""

import asyncio
import json
import threading
from collections.abc import Callable, Coroutine
from inspect import iscoroutinefunction
from typing import Any, cast
from uuid import uuid4

import httpx
import pytest
from browser_use import Tools
from starlette.testclient import TestClient

from app.core.database import connect
from app.features.chat.conversations import Conversations
from app.main import build_app
from app.research.agents.goals import Goal
from app.research.limits import RunLimits, RunMeter
from app.research.memory.notes import ResearchMemory, SearchAttempt
from app.research.search import public_search
from app.research.search.leads import SearchOrder
from app.tools.public_sites import library
from web_tools.search import Hit, SearchError, SearchResults

GOAL = Goal(
	objective='Find rent support', checks=['Eligible?', 'Deadline?'], constraints=['International student'], unknowns=[], plan=[]
)
PAGE = """<html><head><meta charset="utf-8"></head><body>
<a href="unrelated">Pinned item</a>
<div class="sch-li-con"><div class="sch_tit"><a href="/bbs/board.php?bo_table=notice_sch&amp;wr_id=42"
 class="subject">생활비 <b>장학금</b></a></div><p>Snippet only</p></div></body></html>"""
EMPTY = '<html><body><div class="empty_list"></div></body></html>'


Action = Callable[..., Coroutine[Any, Any, dict]]


def actions(memory, save) -> dict[str, Action]:
	tools = Tools()
	memory.register_tools(tools, save)
	public_search.register_search_tools(tools, memory, save)
	# All actions registered here are async and take only the arguments supplied by the model.
	assert all(not tool.takes_ctx and iscoroutinefunction(tool.function) for tool in tools.functions)
	return {tool.name: cast(Action, tool.function) for tool in tools.functions}


@pytest.fixture(autouse=True)
def offline(monkeypatch):
	monkeypatch.setattr(public_search, 'credentials', lambda: None)
	requests = []

	async def get(self, url, *, params):
		assert url == public_search.BUFS_SEARCH
		requests.append(params)
		return httpx.Response(200, text=PAGE, request=httpx.Request('GET', url, params=params))

	monkeypatch.setattr(httpx.AsyncClient, 'get', get)
	return requests


def test_query_history_is_separate_from_evidence_and_model_evaluation(offline):
	memory = ResearchMemory(GOAL.checks)
	saved = []
	tools = actions(memory, saved.append)
	search, report = tools['search_public'], tools['record_search']
	first = asyncio.run(search(1, '  생활비   장학금 ', '장학공지', 2))
	assert offline[0]['stx'] == '생활비 장학금' and offline[0]['on_table'] == 'notice_sch' and offline[0]['page'] == 2
	assert first['search_id'] == 1 and first['outcome'] == 'results'
	assert first['links'] == [
		{
			'title': '생활비 장학금',
			'url': 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_sch&wr_id=42',
			'snippet': 'Snippet only',
		}
	]
	assert saved[0].hit_count == 1 and saved[0].query == offline[0]['stx']
	assert 'Snippet only' not in saved[0].model_dump_json()
	for kwargs in ({'query': 'rewrite'}, {'source': 'another'}, {'page': 1}, {'search_id': 9}):
		with pytest.raises(ValueError):
			asyncio.run(report(1, 'partial', 'A lead', **{'search_id': 1, **kwargs}))
	with pytest.raises(ValueError):
		asyncio.run(report(2, 'partial', 'Cross-check write', search_id=1))
	with pytest.raises(ValueError):
		asyncio.run(report(1, 'empty', 'Incorrect', search_id=1))
	asyncio.run(report(1, 'partial', 'Check the eligibility section', search_id=1))
	assert len(memory.searches) == 1 and memory.searches[0].outcome == 'partial'
	assert memory.searches[0].query == saved[0].query and memory.searches[0].hit_count == 1
	assert memory.summary() == {'without_findings': [1, 2], 'open_leads': []}
	assert not memory.recall(1)['notes']
	assert not memory.recall(2, searches=True)['searches']


@pytest.mark.parametrize(
	('status', 'html', 'expected'),
	[(200, EMPTY, 'empty'), (200, '<html>unknown</html>', 'error'), (429, '', 'blocked'), (503, '', 'error')],
)
def test_empty_is_distinct_from_blocked_or_unreadable(monkeypatch, status, html, expected):
	async def get(self, url, *, params):
		return httpx.Response(status, text=html, request=httpx.Request('GET', url))

	monkeypatch.setattr(httpx.AsyncClient, 'get', get)
	memory = ResearchMemory(GOAL.checks)
	tools = actions(memory, lambda _: None)
	result = asyncio.run(tools['search_public'](1, 'rent'))
	assert result['outcome'] == expected and result['links'] == []
	assert memory.searches[0].hit_count == (0 if expected == 'empty' else None)
	with pytest.raises(ValueError):
		asyncio.run(tools['record_search'](1, 'useful', 'Incorrect', search_id=1))


def test_invalid_inputs_never_search_and_failed_writes_are_not_acknowledged(offline):
	def unavailable(attempt):
		raise RuntimeError('DB unavailable')

	memory = ResearchMemory(GOAL.checks)
	tools = actions(memory, unavailable)
	for args in ((0, 'fees'), (3, 'fees'), (1, '  '), (1, 'fees', 'Web'), (1, 'fees', 'https://example.org')):
		with pytest.raises(ValueError):
			asyncio.run(tools['search_public'](*args))
	assert not offline
	with pytest.raises(RuntimeError):
		asyncio.run(tools['search_public'](1, 'fees'))
	assert len(offline) == 1 and not memory.searches


def found(title='Funding', url='https://made-up.example/funding'):
	return SearchResults('query', 1, (Hit(title, url, 'Lead'),))


def test_the_wider_web_uses_the_same_history_and_hides_error_details(monkeypatch, caplog):
	monkeypatch.setattr(public_search, 'credentials', lambda: 'made-up')

	def fake(query, page, *, language):
		if page == 2:
			raise SearchError('network', 'sensitive provider details')
		return found()

	monkeypatch.setattr(public_search, 'brave_search', fake)
	saved = []
	tools = actions(ResearchMemory(GOAL.checks), saved.append)
	assert asyncio.run(tools['search_public'](1, 'funding', 'Web'))['outcome'] == 'results'
	assert not caplog.records
	result = asyncio.run(tools['search_public'](1, 'funding', 'Web', 2))
	assert result['outcome'] == 'error' and saved[-1].page == 2
	assert 'sensitive' not in str((result, saved)) and 'sensitive' not in caplog.text
	assert '(network)' in caplog.text, 'the owner cannot see why answers get thinner'
	with pytest.raises(ValueError, match='ends at page 10'):
		asyncio.run(tools['search_public'](1, 'funding', 'Web', 11))
	assert len(saved) == 2, 'a page that does not exist is no failed search'


def test_only_an_answered_search_of_the_web_costs_something(monkeypatch):
	monkeypatch.setattr(public_search, 'credentials', lambda: 'made-up')
	answers = {'hit': found(), 'nothing': SearchResults('query', 1, ())}

	def fake(query, page, *, language):
		if query not in answers:
			raise SearchError('rate_limited', 'the credit is used up')
		return answers[query]

	monkeypatch.setattr(public_search, 'brave_search', fake)
	published = []
	meter = RunMeter(RunLimits(max_usd=1), 5, published.append)
	tools = Tools()
	public_search.register_search_tools(tools, ResearchMemory(GOAL.checks), lambda _: None, meter=meter)
	search = next(tool.function for tool in tools.functions if tool.name == 'search_public')
	for query, source, cost in (('hit', 'BUFS', 0), ('hit', 'Web', 0.005), ('refused', 'Web', 0.005), ('nothing', 'Web', 0.01)):
		asyncio.run(search(1, query, source))
		assert meter.totals()['cost_usd'] == meter.snapshot()['cost_usd'] == pytest.approx(cost)
	assert meter.remaining()['cost'] == pytest.approx(0.99)
	assert published[-1].data['model_usage']['search/brave'] == {
		'requests': 2,
		'input': 0,
		'cache_read': 0,
		'output': 0,
		'cost_usd': pytest.approx(0.01),
	}


def test_a_search_of_the_web_that_nobody_waits_for_any_more_costs_its_fee_too(monkeypatch):
	"""Its request is already on the way, and Brave answers it."""
	asked, answered = threading.Event(), threading.Event()

	def slow(query, page, *, language):
		asked.set()
		answered.wait(5)
		return found()

	monkeypatch.setattr(public_search, 'brave_search', slow)
	meter = RunMeter(RunLimits(), 5, lambda _: None)

	async def stop():
		search = asyncio.create_task(public_search.search('hit', 'Web', meter=meter))
		await asyncio.to_thread(asked.wait, 5)
		search.cancel()
		with pytest.raises(asyncio.CancelledError):
			await search
		answered.set()

	asyncio.run(stop())
	assert meter.totals()['cost_usd'] == pytest.approx(0.005)


def test_an_agent_names_a_language_only_where_the_wider_web_can_be_searched(monkeypatch):
	assert 'language' not in SearchOrder.model_json_schema()['properties']
	assert SearchOrder.model_validate({'check_id': 1, 'query': 'rent', 'source': 'BUFS'}).language == 'ko'
	monkeypatch.setattr(public_search, 'credentials', lambda: 'made-up')
	fields = SearchOrder.model_json_schema()['properties']
	assert 'Web' in fields['source']['enum'] and 'For Web' in fields['language']['description']


def test_browser_reports_and_recall_pagination():
	memory = ResearchMemory(GOAL.checks)
	tools = actions(memory, lambda _: None)
	for i in range(5):
		asyncio.run(
			tools['record_search'](2 if i == 1 else 1, 'partial', 'Check eligibility', source='BUFS website', query=f'query {i}')
		)
	page = asyncio.run(tools['recall_research'](1, searches=True))
	assert [item['id'] for item in page['searches']] == [5, 4, 3]
	older = asyncio.run(tools['recall_research'](1, before_id=page['next_before_id'], searches=True))
	assert len(older['searches']) == 1 and older['searches'][0]['origin'] == 'browser'
	assert 'next_before_id' not in older
	with pytest.raises(ValueError):
		asyncio.run(tools['record_search'](1, 'useful', 'Not an automatic search', search_id=1))


def test_searches_survive_restart_but_stay_private_and_out_of_followups(tmp_path):
	questions = []

	async def driver(question, max_steps, emit):
		questions.append(question)
		emit(GOAL)
		if len(questions) == 1:
			tools = actions(ResearchMemory(GOAL.checks), emit)
			await tools['search_public'](1, '주거비')
			await tools['record_search'](1, 'partial', 'Found another term', search_id=1)
			await tools['search_public'](1, '생활비', source='장학공지')
		return {'type': 'done', 'answer': 'Reply', 'steps': 2}

	db = tmp_path / 'runs.db'
	app = build_app(database=db, driver=driver)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		client.get('/')
		first = {'task': 'Rent aid?', 'message_id': str(uuid4())}
		receipt = client.post('/api/messages', json=first).json()
		path = '/api/runs/' + receipt['run_id']
		assert '주거비' not in client.get(path + '/events').text
		state = client.get(path + '/research').json()
		assert [s['query'] for s in state['searches']] == ['주거비', '생활비']
		assert state['searches'][0]['outcome'] == 'partial' and state['without_findings'] == [1, 2]
		assert client.post('/api/messages', json=first).json() == receipt
		follow = {'task': 'Deadline?', 'message_id': str(uuid4()), 'parent_id': first['message_id']}
		next_run = '/api/runs/' + client.post('/api/messages', json=follow).json()['run_id']
		client.get(next_run + '/events')
		assert not client.get(next_run + '/research').json()['searches']
		assert '주거비' not in questions[1].prompt()
		client.cookies.clear()
		assert client.get(path + '/research').status_code == 401
		client.get('/')
		assert client.get(path + '/research').status_code == 404
	store = Conversations(connect(db))
	try:
		store.save_search(
			receipt['run_id'],
			SearchAttempt(id=1, check_id=1, origin='browser', query='late', source='Site', page=1, outcome='blocked'),
		)
		rows = store.db.execute('SELECT attempt FROM research_searches ORDER BY search_id').fetchall()
		assert [json.loads(row['attempt'])['query'] for row in rows] == ['주거비', '생활비']
	finally:
		store.close()


def test_a_library_search_leads_to_the_results_page_without_a_request(offline, monkeypatch):
	monkeypatch.setattr(library, 'results_url', lambda query: f'https://library.bufs.ac.kr/search?q={len(query)}')
	assert library.SOURCE in SearchOrder.model_json_schema()['properties']['source']['enum']
	assert library.SOURCE not in public_search.sources(), 'the browser and calendar agents cannot read its pages'
	outcome, hits = asyncio.run(public_search.search('TOPIK', library.SOURCE))
	assert outcome == 'results' and [hit.url for hit in hits] == ['https://library.bufs.ac.kr/search?q=5'] and not offline
