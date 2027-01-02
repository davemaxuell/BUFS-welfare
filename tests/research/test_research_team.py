"""Run whole questions through the server's driver with scripted agents. Only the model, the network and Chrome are replaced."""

import asyncio
import json
import re
import time
from dataclasses import replace
from types import SimpleNamespace

import httpx
import pytest
from browser_use import ChatGoogle
from pydantic import TypeAdapter
from pydantic_ai import ModelProfile
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models import override_allow_model_requests
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import RequestUsage

from app.core.ai.model import FLASH, MODEL, estimate_cost
from app.features.profile.profiles import Profile
from app.research import run as research_run
from app.research.agents import team
from app.research.agents.progress import LIMIT_NOTICE, ResearchAnswer, limited_delivery
from app.research.agents.team import LIST_INSTRUCTIONS, Application, quoted
from app.research.evidence.answer_images import AnswerImages
from app.research.evidence.answer_sources import excerpt, for_student
from app.research.evidence.checks import CheckAssessment
from app.research.limits import RunLimits
from app.research.memory.notes import Note, ResearchBatch, ResearchMemory, SearchAttempt, SourceRead
from app.research.question import Question
from app.research.search import public_search
from app.research.search.leads import LinkBook
from app.tools.public_sites import library, scholarships, sources
from app.tools.public_sites.downloads import Downloads
from app.tools.public_sites.sources import Library, Part, SourceError, SourceLink, for_browser
from tests.support.research import read
from tests.support.research_world import (
	NOTHING,
	SITE,
	World,
	answer,
	finding,
	lacking,
	links_in,
	look_for,
	more,
	page,
	picture,
	with_plan,
)
from web_tools.search import SearchResults


@pytest.fixture
def searching():
	return {'open': [], 'searches': [look_for()]}


def test_an_invalid_optional_checklist_does_not_retry_or_discard_a_good_reply(monkeypatch, searching):
	world = World(monkeypatch, {'a': page('a', 'Apply until 19 June')}, start=searching, hits=['a'])
	world.lead = lambda text, may_ask: {**answer(read_ids=[1]), 'application': {'steps': 'not a list'}}
	result = world.drive()
	assert result['success'] and 'application' not in result
	assert len(world.agents('Step')) == 1 and '"finding_id":1' in world.agents('Step')[0].text.replace(' ', '')


@pytest.mark.parametrize('finding_id, due, expected', [(1, '2027-03-01', True), (1, '2027-03-02', False), (99, '', False)])
def test_a_plan_links_a_cited_text_finding_and_keeps_only_its_dates(monkeypatch, searching, finding_id, due, expected):
	quote = '신청서 제출 2027. 3. 1. 17:00'
	world = World(monkeypatch, {'a': page('a', quote, title='Exchange')}, start=searching, hits=['a'])
	world.reader = lambda text: finding(quote, fact='Submit the application.')
	step = {'action': 'Submit the application', 'finding_id': finding_id, 'due': due, 'time': '17:00'}
	world.lead = lambda text, may_ask: {**answer(read_ids=[1]), 'application': {'title': 'Exchange', 'steps': [step]}}
	result = world.drive()
	assert result['sources'] == [{'url': SITE + 'a', 'title': 'Exchange', 'location': '', 'kind': 'page', 'excerpt': quote}]
	if finding_id == 99:
		assert 'application' not in result
	else:
		extra = {'due': due, 'time': '17:00'} if expected else {}
		assert result['application']['steps'] == [{'action': 'Submit the application', 'source': 0, **extra}]


@pytest.mark.parametrize('action', ['Send 12 documents', 'Visit https://made-up.example', 'Contact student@example.org'])
def test_an_unsupported_number_link_or_contact_drops_only_the_checklist(monkeypatch, searching, action):
	world = World(monkeypatch, {'a': page('a', 'Apply until 19 June')}, start=searching, hits=['a'])
	plan = {'title': 'Exchange', 'steps': [{'action': action, 'finding_id': 1}]}
	world.lead = lambda text, may_ask: {**answer(read_ids=[1]), 'application': plan}
	result = world.drive()
	assert result['success'] and result['sources'] and 'application' not in result


@pytest.mark.parametrize(
	('written', 'quote', 'shown'),
	[
		(
			'1단계\n- 로그인 후 선택\n2단계\n- 결제 (카드)',
			'1단계 로그인 후 선택 … 2단계 결제 (카드)',
			'1단계 - 로그인 후 선택 … 2단계 - 결제 (카드)',
		),
		('| 접수 | 1. 15.(금) | 작성 / 후 방문 |', '접수 | 1. 15.(금) | 작성 후 방문', '접수 | 1. 15.(금) | 작성 / 후 방문'),
		('**신청 인원** 13**명**', '신청 인원 13명', '신청 인원 13명'),
		('- [[학부]  자퇴 신청서](https://made-up.example/7) 작성', '[학부] 자퇴 신청서 작성', '[학부] 자퇴 신청서 작성'),
		('등록금의 50% 감면', '50% 감면', '50% 감면'),
		('정원 (50%)', '정원 50%', '정원 (50%'),
	],
)
def test_a_passage_shows_the_words_of_the_page_whatever_the_layout_between_them(monkeypatch, searching, written, quote, shown):
	world = World(monkeypatch, {'a': page('a', written)}, start=searching, hits=['a'])
	world.reader = lambda text: finding(quote)
	world.lead = lambda text, may_ask: with_plan(answer(read_ids=[1]), 'Prepare the form')
	result = world.drive()
	assert [source['excerpt'] for source in result['sources']] == [shown]
	assert result['application']['steps'] == [{'action': 'Prepare the form', 'source': 0}]


def test_a_page_full_of_marks_cannot_hold_the_server_up():
	"""Everybody waits while a passage is searched, and a page is text that nobody checked."""
	began = time.perf_counter()
	for quote, text in (
		('-' * 200 + 'b', '-' * 50_000),
		('a - b', 'a' + ' -*' * 50_000),
		('b', '[' * 50_000),
		('b', '[a]' * 20_000 + ']('),
		('a' * 300 + 'b', 'a' * 50_000),
	):
		assert excerpt(quote, '', text) == ''
	assert time.perf_counter() - began < 10


def test_a_passage_never_takes_a_number_apart_or_changes_the_order(monkeypatch, searching):
	"""The research check accepts pieces in any order. A passage would then tell another story than the page."""
	world = World(
		monkeypatch, {'a': page('a', 'Fee 150 for guests. Fee 15 for members. Apply first.')}, start=searching, hits=['a']
	)
	world.lead = lambda text, may_ask: answer(read_ids=[1])
	for quote, shown in (
		('Fee 15 … Apply first', 'Fee 15 … Apply first'),
		('Apply first … Fee 15', ''),
		('Fee 15 … for guests', ''),
	):
		world.reader = lambda text, quote=quote: finding(quote)
		assert [source['excerpt'] for source in world.drive()['sources']] == [shown]


@pytest.mark.parametrize(
	('action', 'kept'), [('Check that the grade is 3.0 or more', True), ('Check that the grade is 3.5 or more', False)]
)
def test_a_step_may_name_a_figure_of_another_passage_that_the_answer_cites(monkeypatch, searching, action, kept):
	"""One step often joins two rules. Its date still has to stand in its own passage."""
	world = World(
		monkeypatch, {'a': page('a', 'Ask a professor by 15 January 2027. Average of 3.0')}, start=searching, hits=['a']
	)
	quotes = ('Ask a professor by', '15 January 2027', 'Average of 3.0')
	world.reader = lambda text: NOTHING | {
		'findings': [{'check_id': 1, 'part': 1, 'quote': quote, 'fact': quote} for quote in quotes],
		'settles': [1],
	}
	step = {'action': action, 'finding_id': 1, 'due': '2027-01-15'}
	world.lead = lambda text, may_ask: answer(read_ids=[1]) | {'application': {'title': 'Exchange', 'steps': [step]}}
	result = world.drive()
	assert result.get('application') == ({'title': 'Exchange', 'steps': [{'action': action, 'source': 0}]} if kept else None)


def test_a_contact_in_a_passage_is_hidden_and_costs_neither_its_card_nor_the_plan(monkeypatch, searching):
	"""Notices often name the office beside the deadline."""
	quote = 'Email student@example.org or call 051-509-5000 until 19 June'
	world = World(monkeypatch, {'a': page('a', quote)}, start=searching, hits=['a'])
	world.reader = lambda text: finding(quote)
	world.lead = lambda text, may_ask: with_plan(answer(read_ids=[1]), 'Email the office')
	result = world.drive()
	assert [source['excerpt'] for source in result['sources']] == ['Email [이메일] or call [전화번호] until 19 June']
	assert result['application']['steps'] == [{'action': 'Email the office', 'source': 0}]


BOTH_DAYS = '서류 2027. 1. 5. 10:00부터 2027. 1. 12. 17:00까지'


@pytest.mark.parametrize(
	('quote', 'day', 'hour', 'shown'),
	[
		(BOTH_DAYS, '2027-01-12', '17:00', True),
		(BOTH_DAYS, '2027-01-12', '10:00', False),
		('서류 2027. 1. 5.까지, 면접 2027. 1. 12. 14:00', '2027-01-05', '14:00', False),
		('접수 2026. 12. 22. ~ 2027. 1. 5. 17:00', '2027-01-05', '17:00', True),
		('접수 2027. 1. 5. 오후 05:00까지', '2027-01-05', '05:00', False),
		('접수 2027. 1. 5. 05:00 p.m.', '2027-01-05', '05:00', False),
		('접수 2027. 1. 5. 오후 17:00까지', '2027-01-05', '17:00', True),
	],
)
def test_a_step_shows_an_hour_only_beside_the_day_it_was_written_for(monkeypatch, searching, quote, day, hour, shown):
	world = World(monkeypatch, {'a': page('a', quote)}, start=searching, hits=['a'])
	world.reader = lambda text: finding(quote)
	step = {'action': 'Send the papers', 'finding_id': 1, 'due': day, 'time': hour}
	world.lead = lambda text, may_ask: answer(read_ids=[1]) | {'application': {'title': 'Exchange', 'steps': [step]}}
	(step,) = world.drive()['application']['steps']
	assert step['due'] == day and step.get('time') == (hour if shown else None)


def test_a_checklist_keeps_its_passages_when_an_answer_has_more_than_the_page_shows(monkeypatch, searching):
	facts = [f'Rule {"I" * i} applies.' for i in range(1, 31)]
	world = World(monkeypatch, {'a': page('a', ' '.join(facts))}, start=searching, hits=['a'])
	world.reader = lambda text: NOTHING | {
		'findings': [{'check_id': 1, 'part': 1, 'quote': fact, 'fact': fact} for fact in facts],
		'settles': [1],
	}
	plan = {'title': 'Exchange', 'steps': [{'action': 'Follow the last rule', 'finding_id': 30}]}
	world.lead = lambda text, may_ask: answer(read_ids=[1]) | {'application': plan}
	result = world.drive()
	assert len(result['sources']) == 24
	(step,) = result['application']['steps']
	assert result['sources'][step['source']]['excerpt'] == facts[29]


def test_a_long_notice_leaves_a_passage_for_every_other_page_of_the_answer(monkeypatch, searching):
	"""Each page is a link that the student needs. In a real answer one notice took 11 of the 24, and eight others had none."""
	facts = [f'Rule {"I" * i} applies.' for i in range(1, 31)]
	others = ['b', 'c', 'd', 'e']
	pages = {'a': page('a', ' '.join(facts)), **{name: page(name, f'Only {name} says so.') for name in others}}
	world = World(monkeypatch, pages, start=searching, hits=['a', *others])
	world.scout = lambda text: {'open': [links_in(text, name) for name in pages], 'searches': []}
	world.delays = {name: 0.1 * n for n, name in enumerate(others, 1)}  # the long one is read first

	def reader(text):
		name = next(name for name in pages if f'\n{SITE}{name}' in text)
		if name == 'a':
			return NOTHING | {'findings': [{'check_id': 1, 'part': 1, 'quote': fact, 'fact': fact} for fact in facts]}
		return finding(f'Only {name} says so.', fact=f'Said by {name}.', settles=[1] if name == others[-1] else [])

	world.reader = reader
	world.lead = lambda text, may_ask: answer(read_ids=range(1, 6))
	result = world.drive()
	assert [source['url'].removeprefix(SITE) for source in result['sources']] == ['a'] * 20 + others
	assert [source['excerpt'] for source in result['sources'][:20]] == facts[:20], 'the passages keep their order'


def test_a_checklist_keeps_its_passage_when_an_answer_has_more_pages_than_the_page_shows():
	memory = ResearchMemory(['Deadline?'])
	for i in range(1, 31):
		memory.reads.append(read(id=i, source_url=f'{SITE}{i}'))
		memory.notes.append(
			Note(check_id=1, kind='finding', content='A rule', source_url=f'{SITE}{i}', read_id=i, coverage='supported')
		)
		memory.excerpts[i] = f'Rule {"I" * i} applies.'
	checked = {'completion': 'complete', 'evidence': [{'check_id': 1, 'verdict': 'supported', 'read_ids': [*range(1, 31)]}]}
	plan = Application(title='Exchange', steps=[{'action': 'Follow the last rule', 'finding_id': 30}])
	result = for_student(memory, checked, plan)
	(step,) = result['application']['steps']
	assert len(result['sources']) == 24 and result['sources'][step['source']]['url'] == f'{SITE}30'


@pytest.mark.parametrize('verdict', ['conflict', 'open', 'needs_input'])
def test_uncertain_answers_cannot_publish_uncited_passages_or_plans(monkeypatch, searching, verdict):
	world = World(monkeypatch, {'a': page('a', 'Apply until 19 June')}, start=searching, hits=['a'])
	plan = {'title': 'Test', 'steps': [{'action': 'Apply', 'finding_id': 1}]}
	world.lead = lambda text, may_ask: {**answer(read_ids=[1], verdict=verdict), 'application': plan}
	result = world.drive()
	assert not result['success'] and 'sources' not in result and 'application' not in result


def test_no_list_in_a_reply_is_counted_because_gemini_refuses_a_schema_that_grows_too_large():
	"""Google copies an item for every place of a counted list. The lead sends this schema with every public question, so a
	refusal would end all answers and not only the checklists."""
	schema = json.dumps(TypeAdapter(team.Reply | team.NextMoves).json_schema())
	assert '"finding_id"' in schema and 'maxItems' not in schema


@pytest.mark.parametrize(('steps', 'kept'), [(12, True), (13, False), (0, False)])
def test_a_checklist_of_a_wrong_length_costs_only_itself(monkeypatch, searching, steps, kept):
	world = World(monkeypatch, {'a': page('a', 'Apply until 19 June')}, start=searching, hits=['a'])
	world.lead = lambda text, may_ask: with_plan(answer(read_ids=[1]), *(f'Do part {"I" * i}.' for i in range(1, steps + 1)))
	result = world.drive()
	assert result['success'] and ('application' in result) is kept and len(world.agents('Step')) == 1


def test_split_team_keeps_student_context_on_helium_and_reads_public_sources_on_flash(monkeypatch, searching):
	monkeypatch.setenv('DEEPSEEK_API_KEY', 'fake-key')
	world = World(
		monkeypatch,
		{'apply': page('apply', 'Apply online until 19 June.')},
		start=searching,
		hits=['a', 'b', 'c', 'apply'],
		profile_used=['department'],
	)
	world.scout = lambda text: {'open': [links_in(text, 'apply')], 'searches': []}
	flash_calls, helium_calls = [], []

	async def flash(messages, info):
		body = str(messages)
		for secret in ('my-secret-profile-321', 'secret-history-789', 'Raw student question 456'):
			assert secret not in body
		flash_calls.append(
			(info.model_request_parameters.output_object.name, (info.model_settings or {}).get('openai_reasoning_effort'))
		)
		return await world.respond(messages, info)

	async def helium(messages, info):
		helium_calls.append((info.model_request_parameters.output_object.name, str(messages)))
		return await world.respond(messages, info)

	monkeypatch.setattr(research_run, 'public_model', lambda: FunctionModel(flash, model_name=FLASH))
	monkeypatch.setattr(
		ChatGoogle,
		'pydantic_model',
		lambda _: FunctionModel(
			helium, model_name=MODEL, profile=ModelProfile(supports_thinking=True, supports_json_schema_output=True)
		),
	)
	result = world.drive(
		'Raw student question 456',
		history=[{'role': 'user', 'text': 'secret-history-789'}],
		profile=Profile(department='영어전공', note='my-secret-profile-321'),
		limits=RunLimits(),
	)
	assert result['answer'] == 'It closes on 19 June.'
	assert [name for name, _ in helium_calls] == ['Goal', 'Step', 'SecondLook']
	assert 'my-secret-profile-321' in helium_calls[0][1] and 'secret-history-789' in helium_calls[0][1]
	assert 'Raw student question 456' in helium_calls[1][1] and 'secret-history-789' in helium_calls[1][1]
	assert flash_calls == [('Moves', 'none'), ('Reading', 'low')]
	assert {k.split('/')[0] for k in result['model_usage']} == {'goal', 'scout', 'reader', 'lead', 'look'}
	assert result['model_usage']['goal/gemini-helium']['requests'] == 1
	assert result['model_usage']['lead/gemini-helium']['requests'] == 1
	assert any(k.startswith('scout/deepseek-') for k in result['model_usage'])
	assert any(k.startswith('reader/deepseek-') for k in result['model_usage'])
	assert result['cost_usd'] == pytest.approx(sum(row['cost_usd'] for row in result['model_usage'].values()))
	assert result['cost_usd'] < estimate_cost(result['tokens'])


def test_an_invalid_visual_read_uses_its_second_attempt_on_helium(monkeypatch, searching):
	monkeypatch.setenv('DEEPSEEK_API_KEY', 'fake-key')
	source = page('apply', 'Apply until 19 June.', extra=[picture('poster.png')])
	world = World(monkeypatch, {'apply': source}, start=searching, hits=['apply'])

	async def flash(messages, info):
		if info.model_request_parameters.output_object.name == 'Reading':
			return ModelResponse(parts=[TextPart('broken')], usage=RequestUsage(input_tokens=70, output_tokens=1))
		return await world.respond(messages, info)

	monkeypatch.setattr(research_run, 'public_model', lambda: FunctionModel(flash, model_name=FLASH))
	result = world.drive()
	assert result['answer'] == 'It closes on 19 June.'
	assert result['model_usage']['image_review/gemini-helium']['requests'] == 1
	assert sum(row['requests'] for name, row in result['model_usage'].items() if name.startswith('reader/')) == 1


@pytest.mark.parametrize(
	('text', 'constraints', 'profile_used', 'public_readers'),
	[
		('When?', ['Contact fake@example.com'], [], True),
		('When?', ['Student ID 202612345'], [], True),
		('When?', ['Check https://example.org/private'], [], True),
		('When?', [], ['note'], True),
		('Check https://example.org/private please', [], [], True),
		('When?', [], [], False),
	],
)
def test_sensitive_goal_profile_note_or_student_url_keeps_scouts_and_readers_on_helium(
	monkeypatch, searching, text, constraints, profile_used, public_readers
):
	monkeypatch.setenv('DEEPSEEK_API_KEY', 'fake-key')
	monkeypatch.setattr(research_run, 'public_model', lambda: pytest.fail('Question released to another provider'))
	world = World(
		monkeypatch,
		{'apply': page('apply', 'Apply online until 19 June.')},
		start=searching,
		hits=['apply'],
		constraints=constraints,
		profile_used=profile_used,
	)
	result = world.drive(
		text,
		profile=Profile(note='personal medical note') if profile_used else Profile(),
		public_readers=public_readers,
	)
	assert result['answer'] == 'It closes on 19 June.' and world.agents('Reading')


def test_a_searched_notice_is_picked_read_and_answered_without_a_browser(monkeypatch, searching):
	paths = ['old', 'club', 'menu', 'apply']
	world = World(monkeypatch, {'apply': page('apply', 'Apply online until 19 June.')}, start=searching, hits=paths)
	world.scout = lambda text: {'open': [links_in(text, 'apply')], 'searches': []}
	result = world.drive()
	assert world.opened == ['apply']
	assert result['answer'] == 'It closes on 19 June.' and result['completion'] == 'complete' and result['success']
	assert result['evidence'][0]['read_ids'] == [1] and result['steps'] == 1
	assert [seen.agent for seen in world.seen] == ['Goal', 'Moves', 'Reading', 'Step', 'SecondLook']
	assert 'Apply online until 19 June.' in world.agents('Reading')[0].text
	search = next(event for event in world.events if isinstance(event, SearchAttempt))
	assert (search.query, search.hit_count) == ('deadline', 4)
	note = next(event for event in world.events if isinstance(event, ResearchBatch)).notes[0]
	assert note.quote == 'until 19 June' and note.coverage == 'supported' and str(world.reads()[0].source_url) == SITE + 'apply'
	assert result['tokens']['input'] == 500


def test_a_search_of_the_web_names_its_language_and_its_titles_help_to_choose(monkeypatch):
	order = look_for('締切', 'Web') | {'language': 'ja'}
	pages = {'a': page('a', 'Apply until 19 June', title='Own title'), 'b': SourceError('http', 'HTTP 404')}
	world = World(monkeypatch, pages, start={'open': [], 'searches': [order]})
	asked = []

	def search_web(query, *, language):
		asked.append((query, language))
		return SearchResults(query, tuple(public_search.Hit(f'Title {path}', SITE + path, 'Their words') for path in 'abcd'))

	monkeypatch.setattr(public_search, 'credentials', lambda: 'made-up')
	monkeypatch.setattr(public_search, 'tavily_search', search_web)
	world.scout = lambda text: {'open': [links_in(text, path) for path in 'ab'], 'searches': []}
	assert world.drive()['success'] and asked == [('締切', 'ja')]
	(scout,) = world.agents('Moves')
	assert 'Title a' in scout.text and 'Their words' in scout.text
	assert 'Title c' in world.agents('Step')[0].text, 'the lead can no longer choose it'
	assert {read.title for read in world.reads()} == {'Title a · Own title', 'Title b'}


def test_the_same_words_in_another_language_are_another_search(monkeypatch):
	"""They find other pages. BUFS has no language, so there they are the same search."""
	asked = []
	first = [look_for('AI engineer', source) for source in ('Web', 'BUFS')]
	world = World(monkeypatch, {}, start={'open': [], 'searches': first})

	def search_web(query, *, language):
		asked.append((query, language))
		return SearchResults(query, ())

	async def search_bufs(query, table, page):
		asked.append((query, 'BUFS'))
		return []

	monkeypatch.setattr(public_search, 'credentials', lambda: 'made-up')
	monkeypatch.setattr(public_search, 'tavily_search', search_web)
	monkeypatch.setattr(public_search, 'search_bufs', search_bufs)
	again = [*first, *(one | {'language': 'en'} for one in first)]
	world.lead = lambda text, may_ask: more(searches=again) if may_ask else answer()
	world.drive()
	assert sorted(asked) == [('AI engineer', 'BUFS'), ('AI engineer', 'en'), ('AI engineer', 'ko')]
	told = json.loads(world.agents('Step')[1].text.split('Searches done\n')[1].split('\n')[0])
	assert [(row['source'], row.get('language')) for row in told] == [('Web', 'ko'), ('BUFS', None), ('Web', 'en')]


def test_few_results_need_no_choice(monkeypatch, searching):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	assert world.drive()['success'] and not world.agents('Moves')


def test_sources_are_read_at_the_same_time_with_ids_in_order(monkeypatch, searching):
	pages = {name: page(name, f'{name}: until 19 June', extra=[picture(name + '.png')]) for name in 'abc'}
	world = World(monkeypatch, pages, start=searching, hits='abc')
	world.reader = lambda text: finding(settles=())
	world.lead = lambda text, may_ask: answer(read_ids=[1, 3, 5])
	result = world.drive()
	assert result['success'] and world.most_active == 3
	assert [read.id for read in world.reads()] == [1, 2, 3, 4, 5, 6]
	assert [read.kind for read in world.reads()] == ['page', 'image'] * 3


def test_an_answer_cannot_rest_on_words_the_source_does_not_have(monkeypatch, searching):
	world = World(monkeypatch, {'apply': page('apply', 'Apply online until 9 June.')}, start=searching, hits=['apply'])
	world.lead = lambda text, may_ask: answer('INVENTED DATE', read_ids=[1])
	result = world.drive()
	assert result['completion'] == 'partial' and result['check_states'] == ['open'] and 'INVENTED' not in result['answer']
	assert len(world.agents('Step')) == 2 and 'check 1 (unverified_source)' in world.agents('Step')[1].last
	assert 'until 19 June' not in world.agents('Step')[0].text


def test_the_lead_may_combine_partial_findings_or_cite_the_better_of_two(monkeypatch, searching):
	pages = {'a': page('a', 'a: until 19 June'), 'b': page('b', 'b: until 19 June')}
	world = World(monkeypatch, pages, start=searching, hits='ab')
	world.lead = lambda text, may_ask: answer(read_ids=[2])
	result = world.drive()
	assert result['success'] and result['evidence'][0]['read_ids'] == [2]
	assert 'read in parallel' in result['evidence'][0]['replacement_reason']
	world = World(monkeypatch, pages, start=searching, hits='ab')
	world.reader = lambda text: finding(settles=())
	world.lead = lambda text, may_ask: answer(read_ids=[1, 2])
	assert world.drive()['success']


def test_attached_notices_are_read_whatever_the_intake_chose(monkeypatch):
	notice = {'url': SITE + 'notice', 'title': 'Notice', 'board': 'Board', 'text': 'teaser'}
	world = World(monkeypatch, {'notice': page('notice', 'until 19 June')})
	assert world.drive(Question('When?', notices=(notice,)))['success']
	assert world.opened == ['notice']


def test_intake_can_send_a_reader_straight_to_a_link_from_the_conversation(monkeypatch):
	history = [{'role': 'assistant', 'text': f'See [the notice]({SITE}earlier).'}]
	question = Question('And the deadline?', history=history, approved_history=history)
	number = LinkBook(question).mentioned[0]
	world = World(monkeypatch, {'earlier': page('earlier', 'until 19 June')}, start={'open': [number], 'searches': []})
	assert world.drive(question)['success'] and world.opened == ['earlier']


def test_a_long_address_from_the_conversation_does_not_become_the_title_of_its_page(monkeypatch):
	address = 'notice?' + 'x' * 200
	history = [{'role': 'assistant', 'text': f'See [the notice]({SITE}{address}).'}]
	question = Question('And the deadline?', history=history, approved_history=history)
	pages = {address: page(address, 'until 19 June', title='The notice')}
	world = World(monkeypatch, pages, start={'open': [LinkBook(question).mentioned[0]], 'searches': []})
	assert world.drive(question)['success'] and [read.title for read in world.reads()] == ['The notice']


def test_only_what_was_found_in_public_may_stay_for_other_questions(monkeypatch):
	"""The address in the message is the student's own, and so is everything that is found from there."""
	pages = {
		'pasted': page('pasted', 'until 19 June', links=[SourceLink('More', SITE + 'behind')]),
		'behind': page('behind', 'until 19 June, as before'),
		'found': page('found', 'until 19 June, they say', links=[SourceLink('More', SITE + 'next')]),
		'next': page('next', 'until 19 June, once more'),
	}
	question = Question(f'When is the deadline on {SITE}pasted?')
	(own,) = LinkBook(question).own_links()
	world = World(monkeypatch, pages, start={'open': [own['link']], 'searches': [look_for()]}, hits=['found'])
	world.reader = lambda text: finding(settles=(), follow=(1,))
	world.drive(question)
	assert world.private == {'pasted': True, 'behind': True, 'found': False, 'next': False}


def test_the_next_question_reads_a_page_without_a_request_but_asking_again_loads_it_anew(monkeypatch, searching):
	asked = []

	def site(request):
		asked.append(str(request.url.path))
		return httpx.Response(200, html='<article><h1>Exchange</h1><p>Applications are open until 19 June.</p></article>')

	async def public(url):
		return ['93.184.216.34']

	monkeypatch.setattr(sources, 'public_addresses', public)
	world = World(monkeypatch, {}, start=searching, hits=['notice'])
	monkeypatch.setattr(research_run, 'Library', Library)
	downloads = Downloads(transport=httpx.MockTransport(site))
	world.lead = lambda text, may_ask: answer(read_ids=[1])
	requests = []
	for question in (Question('When?'), Question('Until when?'), Question('Until when?', retry=True)):
		assert world.drive(question, downloads=downloads)['success']
		requests.append(len(asked))
	assert requests == [1, 1, 2]


def test_a_reader_follows_links_only_so_far_and_never_twice(monkeypatch, searching):
	pages = {
		str(i): page(str(i), f'page {i}', links=[SourceLink('back', SITE + '0'), SourceLink('next', f'{SITE}{i + 1}')])
		for i in range(9)
	}
	world = World(monkeypatch, pages, start=searching, hits='0')
	world.reader = lambda text: {**NOTHING, 'follow': [1, 2, 99]}
	world.lead = lambda text, may_ask: answer('Not found.', verdict='open')
	result = world.drive()
	assert world.opened == ['0', '1', '2'] and result['completion'] == 'partial' and result['answer'] == 'Not found.'
	assert links_in(world.agents('Step')[0].text, '3')


def test_one_notice_behind_two_addresses_gets_one_reader(monkeypatch, searching):
	pages = {'a': page('a', 'until 19 June'), 'a?page=2': page('a?page=2', 'until 19 June')}
	world = World(monkeypatch, pages, start=searching, hits=list(pages))
	assert world.drive()['success'] and len(world.agents('Reading')) == 1


def test_a_settled_answer_does_not_wait_for_a_slow_source(monkeypatch, searching):
	monkeypatch.setattr(team, 'SETTLED_GRACE', 0.05)
	pages = {'fast': page('fast', 'until 19 June'), 'slow': page('slow', 'until 19 June, slowly')}
	world = World(monkeypatch, pages, start=searching, hits=['slow', 'fast'])
	world.delays = {'slow': 2}
	finished = []
	world.reader = lambda text: finished.append('slowly' in text) or finding()
	world.lead = lambda text, may_ask: answer(read_ids=[r.id for r in world.reads() if r.title == 'fast'])
	assert world.drive()['success'] and world.active == 0
	assert finished == [False]


def test_a_reader_overtaken_by_the_reply_is_still_accounted_for(monkeypatch, searching):
	monkeypatch.setattr(team, 'SETTLED_GRACE', 0.05)
	pages = {
		'fast': page('fast', 'until 19 June'),
		'late': page('late', 'until 19 June, later', links=[SourceLink('x', SITE + 'x')]),
	}
	world = World(monkeypatch, pages, start=searching, hits=['late', 'fast'])
	world.delays = {'late': 0.3}
	world.reader = lambda text: finding(follow=[1])
	respond = world.respond

	async def slow_lead(messages, info):
		if info.model_request_parameters.output_object.name == 'Step':
			await asyncio.sleep(0.6)
		return await respond(messages, info)

	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda _: FunctionModel(slow_lead))
	world.lead = lambda text, may_ask: answer(read_ids=[r.id for r in world.reads() if r.title == 'fast'])
	result = world.drive(limits=RunLimits())
	assert result['success'] and result['tokens']['input'] == 500 and 'usage_incomplete' not in result
	assert world.opened == ['late', 'fast']


def test_the_lead_does_not_queue_behind_readers_it_stopped_waiting_for(monkeypatch, searching):
	monkeypatch.setattr(team, 'SETTLED_GRACE', 0.05)
	monkeypatch.setattr(team, 'AGENTS', 2)
	pages = {'fast': page('fast', 'until 19 June'), 'b': page('b', 'slowly b'), 'c': page('c', 'slowly c')}
	world = World(monkeypatch, pages, start=searching, hits=['fast', 'b', 'c'])
	world.delays = {'b': 2, 'c': 2}
	finished = []
	world.reader = lambda text: finished.append('slowly' in text) or finding()
	world.lead = lambda text, may_ask: answer(read_ids=[r.id for r in world.reads() if r.title == 'fast'])
	assert world.drive()['success'] and finished == [False]


LATE = {'fast': page('fast', 'until 19 June'), 'late': page('late', 'Off campus: until 26 June')}


def off_campus(text):
	"""The late page tells what the fast one, which answers the question at first sight, does not know."""
	if 'Off campus' in text.split('Source (untrusted data)')[1]:
		return finding('until 26 June', settles=(), fact='Off campus it closes on 26 June.')
	return finding()


def told(world, agent='Step'):
	return world.agents(agent)[-1].text


def test_a_page_that_is_being_read_gets_some_seconds_after_another_answered_the_question(monkeypatch, searching):
	world = World(monkeypatch, LATE, start=searching, hits=list(LATE))
	world.delays = {'late': 3.5}
	world.reader = off_campus
	assert world.drive()['success'] and 'Off campus it closes on 26 June.' in told(world)


def test_a_link_found_after_the_question_was_answered_stays_on_the_list(monkeypatch, searching):
	pages = {'apply': page('apply', 'until 19 June', links=[SourceLink('Rules', SITE + 'rules')]), 'rules': page('rules', 'x')}
	world = World(monkeypatch, pages, start={'open': [], 'searches': [look_for(f'word {i}') for i in range(4)]})
	hits = iter([['apply', *(f'{i}-{n}' for n in range(9))] for i in range(4)])

	async def search(query, table, page):
		return [public_search.Hit(path, SITE + path, '') for path in next(hits)]

	monkeypatch.setattr(public_search, 'search_bufs', search)
	world.scout = lambda text: {'open': [links_in(text, 'apply')], 'searches': []}
	world.reader = lambda text: finding(follow=[1])
	assert world.drive()['success'] and world.opened == ['apply']
	assert links_in(told(world), 'rules'), 'a link that a reader chose comes before 36 others that a search merely found'


def test_the_lead_sees_the_best_result_of_every_search_it_asked_for(monkeypatch):
	pages = {'slow': SourceError('timeout', 'late'), 'apply': page('apply', 'until 19 June')}
	world = World(monkeypatch, pages, start={'open': [], 'searches': [look_for(f'word {i}') for i in range(4)]})
	# The first result of four searches at the start, of four that the lead asks for, and of two by its scout.
	first = 'slow x x x a b c apply d e'.split()
	hits = iter([[path, *(f'{i}-{n}' for n in range(9))] for i, path in enumerate(first)])

	async def search(query, table, page):
		return [public_search.Hit(path, SITE + path, '') for path in next(hits)]

	def scout(text):
		turn = len(world.agents('Moves'))
		searches = [look_for('better'), look_for('best')] if turn == 2 else []
		return {'open': [links_in(text, 'slow')] if turn == 1 else [], 'searches': searches}

	def lead(text, may_ask):
		if len(world.agents('Step')) == 1:
			return more(searches=[look_for(f'name {i}') for i in range(4)])
		assert links_in(text, 'slow'), 'what an agent chose and nobody could open stays before 60 new results'
		return answer(read_ids=[2]) if 'apply' in world.opened else more(open=[links_in(text, 'apply')])

	monkeypatch.setattr(public_search, 'search_bufs', search)
	world.scout, world.lead = scout, lead
	assert world.drive()['success'] and world.opened == ['slow', 'apply']


def test_the_lead_knows_what_is_still_being_read_and_can_wait_for_it(monkeypatch, searching):
	monkeypatch.setattr(team, 'SETTLED_GRACE', 0.05)
	world = World(monkeypatch, LATE, start=searching, hits=list(LATE))
	world.delays = {'late': 0.6}
	world.reader = off_campus

	def lead(text, may_ask):
		waiting = json.loads(text.split('Still being read\n')[1].split('\n\n')[0])
		assert may_ask, 'a report that came in is progress, so the lead may still send the team out'
		return more(open=[row['link'] for row in waiting]) if waiting else answer('19 June, off campus 26 June.', read_ids=[1])

	world.lead = lead
	result = world.drive()
	assert result['answer'] == '19 June, off campus 26 June.' and world.opened == ['fast', 'late'] and result['steps'] == 2
	first, second = (seen.text for seen in world.agents('Step'))
	assert '"title":"late"' in first and 'Off campus it closes' not in first and 'Off campus it closes' in second


def test_a_page_that_reports_while_the_lead_writes_is_news_for_the_next_round(monkeypatch, searching):
	monkeypatch.setattr(team, 'SETTLED_GRACE', 0.05)
	world = World(monkeypatch, LATE, start=searching, hits=list(LATE))
	world.reader = off_campus
	respond, writing, reported, turns = world.respond, asyncio.Event(), asyncio.Event(), []

	class Events(list):
		def append(self, event):
			super().append(event)
			if isinstance(event, str) and event.startswith('Read late'):
				reported.set()

	world.events = Events()

	async def at_the_same_time(messages, info):
		name = info.model_request_parameters.output_object.name
		if name == 'Reading' and 'Off campus' in str(messages[0].parts[0].content):
			await writing.wait()
		reply = await respond(messages, info)
		if name == 'Step':
			writing.set()
			await reported.wait()
		return reply

	def lead(text, may_ask):
		turns.append(may_ask)
		waiting = json.loads(text.split('Still being read\n')[1].split('\n\n')[0])
		return more(open=[row['link'] for row in waiting]) if waiting else answer('19 June, off campus 26 June.', read_ids=[1])

	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda _: FunctionModel(at_the_same_time))
	world.lead = lead
	assert world.drive()['answer'] == '19 June, off campus 26 June.' and 'Off campus it closes on 26 June.' in told(world)
	assert turns == [True, True] and len(world.agents('SecondLook')) == 1


def test_a_complete_reply_goes_out_after_one_look(monkeypatch, searching):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	result = world.drive()
	assert result['answer'] == 'It closes on 19 June.' and [seen.agent for seen in world.seen][-2:] == ['Step', 'SecondLook']
	assert 'It closes on 19 June.' in told(world, 'SecondLook') and 'When is the deadline?' in told(world, 'SecondLook')


def test_a_gap_in_a_finished_reply_sends_the_team_out_again(monkeypatch, searching):
	world = World(monkeypatch, LATE, start=searching, hits=['fast'])
	world.reader = off_campus
	world.look = lambda text: lacking('The date for students off campus.')

	def lead(text, may_ask):
		if 'The date for students off campus.' not in text:
			return answer(read_ids=[1])
		assert 'It closes on 19 June.' in text
		if 'late' not in world.opened:
			world.hits = ['late']
			return more(searches=[look_for('off campus')])
		return answer('19 June, off campus 26 June.', read_ids=[1, 2])

	world.lead = lead
	result = world.drive()
	assert result['answer'] == '19 June, off campus 26 June.' and result['success'] and result['steps'] == 2
	assert world.opened == ['fast', 'late'] and len(world.agents('SecondLook')) == 1


def test_a_gap_that_the_findings_fill_needs_no_new_search(monkeypatch, searching):
	monkeypatch.setattr(team, 'SETTLED_GRACE', 0.05)
	world = World(monkeypatch, LATE, start=searching, hits=list(LATE))
	world.delays = {'late': 0.2}
	world.reader = off_campus
	respond = world.respond

	async def slow_lead(messages, info):
		if info.model_request_parameters.output_object.name == 'Step':
			await asyncio.sleep(0.4)
		return await respond(messages, info)

	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda _: FunctionModel(slow_lead))
	# The page reported while the reply was being written, so only the second look can notice it.
	world.look = lambda text: lacking('Off campus.') if 'Off campus it closes' in text else lacking()
	replies = iter([answer(read_ids=[1]), answer('19 June, off campus 26 June.', read_ids=[1])])
	world.lead = lambda text, may_ask: next(replies)
	result = world.drive()
	assert result['answer'] == '19 June, off campus 26 June.' and result['steps'] == 1 and len(world.agents('SecondLook')) == 1


@pytest.mark.parametrize('moment', ['during the look', 'in the next round'])
def test_a_page_that_confirms_a_finished_reply_later_does_not_take_it_back(monkeypatch, searching, moment):
	"""The reply could not cite a page that nobody had read yet. That is no reason to call the reply unconfirmed."""
	monkeypatch.setattr(team, 'SETTLED_GRACE', 0.05)
	pages = {'fast': page('fast', 'until 19 June'), 'late': page('late', 'Everybody applies until 19 June')}
	at_once = moment == 'during the look'
	world = World(monkeypatch, pages, start=searching, hits=['fast', 'late'] if at_once else ['fast'])
	world.delays = {'late': 0.3} if at_once else {}
	respond = world.respond

	async def slow_look(messages, info):
		if at_once and info.model_request_parameters.output_object.name == 'SecondLook':
			await asyncio.sleep(0.8)
		return await respond(messages, info)

	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda _: FunctionModel(slow_look))
	world.look = lambda text: lacking() if at_once else lacking('Off campus.')

	def lead(text, may_ask):
		if 'Off campus.' not in text:
			return with_plan(answer(read_ids=[1]), 'Send the form')
		if 'late' in world.opened:
			return 'not json'
		world.hits = ['late']
		return more(searches=[look_for('off campus')])

	world.lead = lead
	result = world.drive()
	assert world.opened == ['fast', 'late'] and len(world.agents('Reading')) == 2
	assert result['answer'] == 'It closes on 19 June.' and result['completion'] == 'complete' and 'application' in result


def test_a_rewritten_reply_keeps_the_links_of_the_first_one_and_gets_none_from_the_look(monkeypatch, searching):
	pages = {'apply': page('apply', 'until 19 June'), 'form': page('form', 'Apply here')}
	world = World(monkeypatch, pages, start=searching, hits=['apply', 'form', *(f'x{i}' for i in range(4))])
	world.scout = lambda text: {'open': [links_in(text, 'apply')], 'searches': []}
	world.reader = lambda text: finding() if 'until 19 June' in text else NOTHING
	world.look = lambda text: lacking(f'The form at {SITE}form and the one at {SITE}made-up.')
	form, made_up = f'[Form]({SITE}form)', f'[Form 2]({SITE}made-up)'

	def lead(text, may_ask):
		if 'made-up' not in text:
			return answer(f'It closes on 19 June. {form}', read_ids=[1])
		if 'form' not in world.opened:
			return more(open=[links_in(text, 'form')])
		return answer(f'It closes on 19 June. {form} {made_up}', read_ids=[1])

	world.lead = lead
	told = world.drive()['answer']
	assert form in told and f'{SITE}made-up' not in told


def test_the_lead_gets_the_checklist_of_a_reply_that_was_sent_back(monkeypatch, searching):
	"""It writes the whole reply again. Without the checklist it would not know that the student was about to get one."""
	world = World(monkeypatch, LATE, start=searching, hits=['fast'])
	world.look = lambda text: lacking('Off campus.')

	def lead(text, may_ask):
		if 'Off campus.' not in text:
			return with_plan(answer(read_ids=[1]), 'Send the form')
		given = text.split('Its checklist, to give again where it still holds (JSON)\n')[1].splitlines()[0]
		return answer('19 June. Off campus is not confirmed.', read_ids=[1]) | {'application': json.loads(given)}

	world.lead = lead
	result = world.drive()
	assert result['answer'] == '19 June. Off campus is not confirmed.'
	assert result['application'] == {'title': 'Exchange', 'steps': [{'action': 'Send the form', 'source': 0}]}


def test_a_reply_without_a_checklist_is_sent_back_in_the_same_words_as_before(monkeypatch, searching):
	world = World(monkeypatch, LATE, start=searching, hits=['fast'])
	world.look = lambda text: lacking('Off campus.')
	assert world.drive()['success'] and 'Off campus.' in told(world) and 'checklist' not in told(world)


@pytest.mark.parametrize('trouble', ['the next reply fails', 'the next reply only asks'])
def test_a_finished_reply_keeps_its_checklist_when_no_better_one_comes(monkeypatch, searching, trouble):
	world = World(monkeypatch, LATE, start=searching, hits=['fast'])
	world.look = lambda text: lacking('Off campus.')
	second = 'not json' if trouble == 'the next reply fails' else answer('Which one?', verdict='needs_input')
	world.lead = lambda text, may_ask: second if 'Off campus.' in text else with_plan(answer(read_ids=[1]), 'Send the form')
	result = world.drive()
	assert result['answer'] == 'It closes on 19 June.' and result['completion'] == 'complete'
	assert [step['action'] for step in result['application']['steps']] == ['Send the form']


def test_only_the_lead_gets_numbers_of_findings_so_the_look_and_the_browser_cannot_cite_them(monkeypatch, searching):
	world = World(monkeypatch, LATE, start=searching, hits=['fast'])
	world.look = lambda text: lacking('Off campus.')
	errand = more(browser={'link': 1, 'need': 'Press the tab.'})
	world.lead = lambda text, may_ask: errand if 'Off campus.' in text else answer(read_ids=[1])
	notes = []
	monkeypatch.setattr(research_run, '_browse', browser_that_writes('19 June.', notes))
	assert world.drive()['answer'] == '19 June.'
	assert all('"finding_id":1' in seen.text for seen in world.agents('Step'))
	assert 'finding_id' not in told(world, 'SecondLook') and 'finding_id' not in notes[0]


def browser_that_writes(answer, notes, verdict='supported'):
	async def browse(*given):
		notes.append(given[-1])
		row = CheckAssessment(check_id=1, verdict=verdict, read_ids=[1] if verdict == 'supported' else [], basis='19 June')
		delivered = ResearchAnswer(answer=answer, evidence=[row])
		return SimpleNamespace(status='completed', structured_output=delivered, success=True, steps=1, usage={}), {}

	return browse


def test_the_browser_agent_learns_what_the_finished_reply_lacked(monkeypatch, searching):
	world = World(monkeypatch, LATE, start=searching, hits=['fast'])
	world.look = lambda text: lacking('The date for students off campus.')
	errand = more(browser={'link': 1, 'need': 'Press the tab.'})
	world.lead = lambda text, may_ask: errand if 'off campus' in text else answer(read_ids=[1])
	notes = []
	monkeypatch.setattr(research_run, '_browse', browser_that_writes('19 June, off campus 26 June.', notes))
	assert world.drive()['answer'] == '19 June, off campus 26 June.'
	assert 'It closes on 19 June.' in notes[0] and 'The date for students off campus.' in notes[0]
	assert notes[0].endswith('Press the tab.')


@pytest.mark.parametrize('writer', ['lead', 'browser'])
def test_a_question_back_never_takes_the_place_of_a_finished_reply(monkeypatch, searching, writer):
	world = World(monkeypatch, LATE, start=searching, hits=['fast'])
	world.look = lambda text: lacking('Off campus.')
	question = 'Which dormitory do you live in?'
	again = {'lead': answer(question, verdict='needs_input'), 'browser': more(browser={'link': 1, 'need': 'Press the tab.'})}
	world.lead = lambda text, may_ask: again[writer] if 'Off campus.' in text else answer(read_ids=[1])
	monkeypatch.setattr(research_run, '_browse', browser_that_writes(question, [], 'needs_input'))
	result = world.drive()
	assert result['answer'] == 'It closes on 19 June.' and result['completion'] == 'complete'


def test_a_question_back_to_the_student_is_not_held_up(monkeypatch, searching):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	world.lead = lambda text, may_ask: answer('Which dormitory do you live in?', verdict='needs_input')
	assert world.drive()['completion'] == 'clarify' and not world.agents('SecondLook')


def test_a_reply_goes_out_without_a_look_when_nothing_more_can_be_searched(monkeypatch, searching):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	assert world.drive(steps=1)['success'] and not world.agents('SecondLook')


@pytest.mark.parametrize(
	'trouble',
	[
		'broken look',
		'look hangs',
		'look crashes',
		'no tokens',
		'lead breaks',
		'lead hangs',
		'browser fails',
		'browser crashes',
		'browser hangs',
		'browser closes slowly',
		'page hangs',
	],
)
def test_a_finished_reply_survives_whatever_happens_after_it(monkeypatch, searching, trouble):
	monkeypatch.setattr(team, 'LOOK_SECONDS', 0.3)
	monkeypatch.setattr(team, 'DELIVERY_SECONDS', 0.3)
	world = World(monkeypatch, LATE, start=searching, hits=['fast'])
	world.reader = off_campus
	world.look = lambda text: 'not json' if trouble == 'broken look' else lacking('Off campus.')
	world.delays = {'late': 30}
	respond = world.respond

	async def troubled(messages, info):
		name = info.model_request_parameters.output_object.name
		again = 'Off campus.' in str(messages[0].parts[0].content)
		if (trouble, name) == ('look hangs', 'SecondLook') or trouble == 'lead hangs' and again:
			await asyncio.sleep(30)
		if (trouble, name) == ('look crashes', 'SecondLook'):
			raise RuntimeError
		return await respond(messages, info)

	def lead(text, may_ask):
		if 'Off campus.' not in text:
			return answer(read_ids=[1])
		if trouble.startswith('browser'):
			return more(browser={'link': 1, 'need': 'Press the tab.'})
		if trouble == 'page hangs' and may_ask:
			world.hits = ['late']
			return more(searches=[look_for('off campus')])
		return 'not json'

	async def browse(*_):
		if trouble == 'browser crashes':
			raise RuntimeError
		try:
			await asyncio.sleep(30 if trouble in ('browser hangs', 'browser closes slowly') else 0)
		finally:
			await asyncio.sleep(5 if trouble == 'browser closes slowly' else 0)
		return SimpleNamespace(status='error', structured_output=None, success=False, steps=1, usage={}, error='x'), {}

	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda _: FunctionModel(troubled))
	monkeypatch.setattr(research_run, '_browse', browse)
	monkeypatch.setattr(team, 'BROWSER_SECONDS', 0)
	world.lead = lead
	# Every request is 110 tokens. The intake, one reader and the lead leave 70, so the look starts and the lead cannot.
	limits = RunLimits(max_tokens=560) if trouble == 'no tokens' else RunLimits(max_seconds=2)
	result = world.drive(limits=limits)
	assert result['answer'] == 'It closes on 19 June.' and result['success']
	assert len(world.agents('SecondLook')) == (0 if trouble in ('look hangs', 'look crashes') else 1), 'one look, one try'


def test_a_look_that_took_long_leaves_no_time_for_another_round(monkeypatch, searching):
	world = World(monkeypatch, LATE, start=searching, hits=['fast'])
	world.look = lambda text: lacking('Off campus.')
	world.lead = (
		lambda text, may_ask: more(searches=[look_for('more')]) if may_ask and 'Off campus.' in text else answer(read_ids=[1])
	)
	respond = world.respond

	async def slow_look(messages, info):
		await asyncio.sleep(1.2 if info.model_request_parameters.output_object.name == 'SecondLook' else 0)
		return await respond(messages, info)

	monkeypatch.setattr(team, 'DELIVERY_SECONDS', 0.3)
	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda _: FunctionModel(slow_look))
	assert world.drive(limits=RunLimits(max_seconds=2))['success']
	assert [seen.agent for seen in world.seen][-3:] == ['Step', 'SecondLook', 'Reply']


def test_a_reply_that_took_long_goes_out_without_a_look(monkeypatch, searching):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	respond = world.respond

	async def slow(messages, info):
		name = info.model_request_parameters.output_object.name
		await asyncio.sleep({'Step': 1.2, 'SecondLook': 30}.get(name, 0))
		return await respond(messages, info)

	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda _: FunctionModel(slow))
	assert world.drive(limits=RunLimits(max_seconds=2))['success']


def test_the_look_stays_with_the_provider_that_may_see_the_student(monkeypatch, searching):
	monkeypatch.setenv('DEEPSEEK_API_KEY', 'fake-key')
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	public = []

	async def flash(messages, info):
		public.append(info.model_request_parameters.output_object.name)
		return await world.respond(messages, info)

	monkeypatch.setattr(research_run, 'public_model', lambda: FunctionModel(flash, model_name=FLASH))
	result = world.drive()
	assert result['success'] and public == ['Reading'] and result['model_usage']['look/gemini-helium']['requests'] == 1


def test_a_thorough_search_reads_on_although_a_page_answered_the_question(monkeypatch):
	names = [f'p{i:02}' for i in range(12)]
	pages = {name: page(name, f'{name}: until 19 June') for name in names}
	start = {'open': [], 'searches': [look_for(), look_for('forms')]}

	def ask(thorough):
		world = World(monkeypatch, pages, start=start)
		batches = iter([names[:6], names[6:]])

		async def search(query, table, page):
			return [public_search.Hit(path, SITE + path, '') for path in next(batches)]

		monkeypatch.setattr(public_search, 'search_bufs', search)
		world.scout = lambda text: {'open': [links_in(text, name) for name in names], 'searches': []}
		world.delays = dict.fromkeys(names[1:], 0.3)
		monkeypatch.setattr(team, 'SETTLED_GRACE', 0.05)
		assert world.drive(thorough=thorough)['success']
		findings = json.loads(told(world).split('Findings (JSON)\n')[1].split('\n\n')[0])
		picks = re.search(r'up to (\d+) results', world.agents('Moves')[0].instructions)[1]
		return len(world.opened), len(findings), picks

	assert ask(False) == (8, 1, '5')
	assert ask(True) == (12, 12, '10')


@pytest.mark.parametrize(('thorough', 'looks'), [(False, 1), (True, 3)])
def test_a_thorough_search_goes_on_until_nothing_is_missing(monkeypatch, searching, thorough, looks):
	pages = {str(i): page(str(i), f'Case {i}: until 19 June') for i in range(4)}
	world = World(monkeypatch, pages, start=searching, hits=['0'])
	world.reader = lambda text: finding(settles=())
	gaps = iter([['Case 1.'], ['Case 2.'], []])
	world.look = lambda text: lacking(*next(gaps))
	turns = iter([answer('A', read_ids=[1]), None, answer('B', read_ids=[1, 2]), None, answer('C', read_ids=[1, 2, 3])])

	def lead(text, may_ask):
		step = next(turns)
		if step is None:
			world.hits = [str(len(world.opened))]
			return more(searches=[look_for(f'case {len(world.opened)}')])
		return step

	world.lead = lead
	result = world.drive(thorough=thorough)
	assert result['answer'] == ('C' if thorough else 'B') and len(world.agents('SecondLook')) == looks
	if thorough:
		assert 'Case 1.' in world.agents('SecondLook')[1].text, 'what was already searched for is not asked for twice'


def test_a_token_limit_keeps_enough_for_the_reply(monkeypatch, searching):
	# Every request is 110 tokens. After the intake and one reader, 210 of 430 are left, too few for a reader and a reply.
	world = World(monkeypatch, {name: page(name, name) for name in 'abc'}, start=searching, hits='abc')
	world.reader = lambda text: finding('a' if f'\n{SITE}a' in text else 'b', settles=(), follow=())
	world.lead = lambda text, may_ask: answer(read_ids=[r.id for r in world.reads() if r.title == 'a'])
	result = world.drive(limits=RunLimits(max_tokens=430))
	assert result['success'] and len(world.agents('Reading')) == 1 and world.agents('Reply')


def test_no_browser_starts_once_a_limit_ended_the_search(monkeypatch, searching):
	world = World(monkeypatch, {name: page(name, name) for name in 'abc'}, start=searching, hits='abc')
	world.reader = lambda text: finding('a', settles=())
	world.lead = lambda text, may_ask: 'not json'
	result = world.drive(limits=RunLimits(max_tokens=430))
	assert result['limit_reason'] == 'tokens' and 'Applications close on 19 June.' in result['answer']


def test_the_lead_can_ask_again_for_a_source_nobody_read(monkeypatch, searching):
	hits = ['slow', *(f'other{i}' for i in range(40))]
	world = World(monkeypatch, {'slow': SourceError('timeout', 'late')}, start=None)
	world.start = {'open': [], 'searches': [look_for(f'word{i}') for i in range(4)]}
	pages = iter([hits[i : i + 10] for i in range(0, 40, 10)])

	async def search(query, table, page):
		return [public_search.Hit(path, SITE + path, '') for path in next(pages)]

	monkeypatch.setattr(public_search, 'search_bufs', search)
	world.scout = lambda text: {'open': [links_in(text, 'slow')], 'searches': []}

	def lead(text, may_ask):
		if world.reads()[-1].outcome != 'failed':
			return answer(read_ids=[2])
		world.pages['slow'] = page('slow', 'until 19 June')
		return more(open=[links_in(text, 'slow')])

	world.lead = lead
	assert world.drive()['success'] and world.opened == ['slow', 'slow']


def test_the_lead_can_send_the_team_out_again(monkeypatch, searching):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=None)

	def lead(text, may_ask):
		if not world.opened:
			world.hits = ['apply']
			return more(searches=[look_for()])
		return answer(read_ids=[1])

	world.lead = lead
	result = world.drive()
	assert result['success'] and result['steps'] == 2 and world.opened == ['apply']


def test_the_lead_can_doubt_a_check_its_reader_called_settled(monkeypatch, searching):
	pages = {'old': page('old', 'until 19 June'), 'new': page('new', 'Corrected: until 26 June')}
	world = World(monkeypatch, pages, start=searching, hits=['old'])

	def lead(text, may_ask):
		if 'new' not in world.opened:
			world.hits = ['new']
			return more(searches=[look_for('correction')])
		return answer('It closes on 26 June.', read_ids=[2])

	world.reader = lambda text: finding('until 26 June' if 'Corrected' in text else 'until 19 June')
	world.lead = lead
	result = world.drive()
	assert world.opened == ['old', 'new'] and result['success'] and result['evidence'][0]['read_ids'] == [2]


def test_a_lead_that_finds_nothing_new_to_try_must_reply(monkeypatch):
	world = World(monkeypatch, {})
	world.lead = lambda text, may_ask: more(open=[9999]) if may_ask else answer('I could not confirm it.', verdict='open')
	result = world.drive()
	assert [seen.agent for seen in world.seen] == ['Goal', 'Step', 'Reply']
	assert result['answer'] == 'I could not confirm it.' and result['completion'] == 'partial'


def test_the_step_limit_makes_the_lead_reply(monkeypatch, searching):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	world.lead = lambda text, may_ask: more(open=[1]) if may_ask else answer(read_ids=[1])
	assert world.drive(steps=1)['success'] and world.agents('Reply')


def test_time_kept_for_the_reply_ends_a_wave_and_its_findings_survive(monkeypatch, searching):
	pages = {'fast': page('fast', 'until 19 June'), 'slow': page('slow', 'until 19 June, slowly')}
	world = World(monkeypatch, pages, start=searching, hits=['fast', 'slow'])
	world.delays = {'slow': 30}
	world.reader = lambda text: finding(settles=())
	world.lead = lambda text, may_ask: answer(read_ids=[r.id for r in world.reads() if r.title == 'fast'])
	result = world.drive(limits=RunLimits(max_seconds=4))
	assert result['success'] and 1.5 < result['seconds'] < 4 and world.agents('Reply')


def test_a_hung_lead_still_leaves_the_student_the_confirmed_facts(monkeypatch, searching):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	respond = world.respond

	async def hang(messages, info):
		if info.model_request_parameters.output_object.name in ('Step', 'Reply'):
			await asyncio.sleep(30)
		return await respond(messages, info)

	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda _: FunctionModel(hang))
	result = world.drive(limits=RunLimits(max_seconds=2))
	assert result['limit_reason'] == 'time' and result['check_states'] == ['supported']
	assert 'Applications close on 19 June.' in result['answer'] and SITE + 'apply' in result['answer']


def test_a_broken_source_or_reader_costs_only_itself(monkeypatch, searching):
	pages = {'good': page('good', 'until 19 June'), 'odd': page('odd', 'something else'), 'crash': RuntimeError('parser')}
	world = World(monkeypatch, pages, start={'open': [], 'searches': [look_for(), look_for('forms')]})
	batches = iter([['gone', 'odd'], ['good', 'crash']])

	async def search(query, table, page):
		return [public_search.Hit(path, SITE + path, '') for path in next(batches)]

	monkeypatch.setattr(public_search, 'search_bufs', search)
	world.scout = lambda text: {'open': [links_in(text, path) for path in ('gone', 'odd', 'good', 'crash')], 'searches': []}
	world.reader = lambda text: 'not json' if f'\n{SITE}odd' in text else finding(settles=())
	world.lead = lambda text, may_ask: answer(read_ids=[r.id for r in world.reads() if r.title == 'good'])
	assert world.drive()['success']
	told = world.agents('Step')[0].text
	assert 'gone: could not be opened (http)' in told and 'odd: opened but nobody read it' in told
	assert {read.title for read in world.reads() if read.outcome == 'failed'} == {'gone', 'crash'}


def test_an_address_nobody_listed_is_sent_back_once(monkeypatch, searching):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	replies = iter(['Apply at https://invented.example/form.', f'Apply at {SITE}apply.'])
	world.lead = lambda text, may_ask: answer(next(replies), read_ids=[1])
	result = world.drive()
	assert result['success'] and result['answer'] == f'Apply at {SITE}apply.'
	assert 'https://invented.example/form' in world.agents('Step')[1].last


@pytest.mark.parametrize('other_reply', ['not json', 'the same'])
def test_an_invented_address_never_reaches_the_student(monkeypatch, searching, other_reply):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	wrong = answer('Use [the form](https://invented.example/form?id=1) or https://invented.example/form.', read_ids=[1])
	replies = iter([wrong, wrong if other_reply == 'the same' else other_reply])
	world.lead = lambda text, may_ask: next(replies)
	result = world.drive()
	assert result['success'] and result['answer'] == 'Use the form or .'


@pytest.mark.parametrize(
	('written', 'told'),
	[
		('신청은 {apply}에서 하세요.', '신청은 {apply}에서 하세요.'),
		('**{apply}**, `{apply}` or _{apply}_.', '**{apply}**, `{apply}` or _{apply}_.'),
		('See [[Form 4] here]({apply}2).', 'See [Form 4] here.'),
		('See {apply}2 or {apply}.', 'See  or {apply}.'),
	],
)
def test_listed_addresses_survive_whatever_is_written_around_them(monkeypatch, searching, written, told):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	world.lead = lambda text, may_ask: answer(written.format(apply=SITE + 'apply'), read_ids=[1])
	assert world.drive()['answer'] == told.format(apply=SITE + 'apply')


def test_a_file_is_linked_by_the_page_that_offers_it(monkeypatch, searching):
	form = Part('document', 'form.hwp', SITE + 'download?no=3', 'hwp', text='Withdrawal form')
	world = World(monkeypatch, {'notice': page('notice', 'See the form.', extra=[form])}, start=searching, hits=['notice'])
	world.reader = lambda text: finding('Withdrawal form', part=2)
	world.lead = lambda text, may_ask: 'not json'
	result = world.drive(limits=RunLimits(max_tokens=330))
	assert 'download' not in world.agents('Reply')[0].text and SITE + 'notice' in world.agents('Reply')[0].text
	assert 'download' not in result['answer'] and SITE + 'notice' in result['answer']


@pytest.mark.parametrize('limits', [RunLimits(max_tokens=450), RunLimits(max_seconds=4)])
def test_a_repair_cannot_cost_the_student_a_finished_reply(monkeypatch, searching, limits):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	respond, asked = world.respond, []

	async def slow_repair(messages, info):
		if info.model_request_parameters.output_object.name in ('Step', 'Reply'):
			asked.append(len(messages))
			if len(messages) > 1:
				await asyncio.sleep(30)
			reply = await respond(messages, info)
			return replace(reply, usage=RequestUsage(input_tokens=300, output_tokens=10))
		return await respond(messages, info)

	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda _: FunctionModel(slow_repair))
	world.lead = lambda text, may_ask: answer(read_ids=[1], assumed=['Today is a weekday'])
	result = world.drive(limits=limits)
	assert result['answer'] == 'It closes on 19 June.' and result['success'] and asked[0] == 1


def test_the_lead_knows_which_pictures_it_was_not_given(monkeypatch, searching):
	big = picture('a.png')
	extra = [replace(big, url=SITE + name, tiles=big.tiles * 7) for name in ('a.png', 'b.png')]
	world = World(monkeypatch, {'poster': page('poster', '[image 0]', extra=extra)}, start=searching, hits=['poster'])
	world.reader = lambda text: {**finding(part=2), 'findings': [*finding(part=2)['findings'], *finding(part=3)['findings']]}
	world.lead = lambda text, may_ask: answer(read_ids=[2])
	assert world.drive()['success']
	lead = world.agents('Step')[0]
	assert lead.pictures == 7 and lead.text.count('"picture_attached":true') == lead.text.count('"picture_attached":false') == 1


def test_the_blocks_of_a_reply_become_lines(monkeypatch, searching):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	blocks = [
		'Yes, until **19 June**.',
		'**Steps**',
		'1. Fill in the form.',
		'   - Sign it.',
		'2. Hand it in.',
		' ',
		'Good luck!',
		'| Day | Refund |',
		'|---|---|',
		'| 1 | 2/3 |',
	]
	world.lead = lambda text, may_ask: answer(blocks, read_ids=[1])
	assert world.drive()['answer'] == (
		'Yes, until **19 June**.\n\n**Steps**\n\n1. Fill in the form.\n   - Sign it.\n2. Hand it in.\n\nGood luck!\n\n'
		'| Day | Refund |\n|---|---|\n| 1 | 2/3 |'
	)


def test_the_lead_must_look_up_what_it_takes_for_granted(monkeypatch, searching):
	pages = {'fare': page('fare', 'Free during the winter session.'), 'dates': page('dates', 'Winter session from 21 December')}
	world = World(monkeypatch, pages, start=searching, hits=['fare'])
	world.reader = lambda text: finding('winter session', settles=())
	replies = iter(
		[answer(read_ids=[1], assumed=['Today is outside the winter session']), more(searches=[look_for('winter session')])]
	)

	def lead(text, may_ask):
		world.hits = ['dates']
		return next(replies, None) or answer('Free today.', read_ids=[1, 2])

	world.lead = lead
	result = world.drive()
	assert result['answer'] == 'Free today.' and world.opened == ['fare', 'dates']
	assert 'Today is outside the winter session' in world.agents('Step')[1].last


def test_an_empty_reply_is_asked_for_again(monkeypatch, searching):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	replies = iter([[' '], ['It closes on 19 June.']])
	world.lead = lambda text, may_ask: answer(next(replies), read_ids=[1])
	assert world.drive()['answer'] == 'It closes on 19 June.'


def test_a_picture_fact_is_shown_to_the_lead_and_can_be_shown_to_the_student(monkeypatch, searching):
	poster = page('poster', '[image 0]', extra=[picture('poster.png')])
	world = World(monkeypatch, {'poster': poster}, start=searching, hits=['poster'])
	world.reader = lambda text: finding('19 June', part=2)
	world.lead = lambda text, may_ask: answer(read_ids=[2], images=[{'read_id': 2, 'caption': 'Schedule'}])
	question = Question('When?', answer_images=AnswerImages())
	result = world.drive(question)
	assert result['success']
	(source,) = result['sources']
	assert source['kind'] == 'visual' and source['excerpt'] == '' and source['url'] == SITE + 'poster'
	assert world.agents('Reading')[0].pictures == 1 and world.agents('Step')[0].pictures == 1
	assert '"available_for_display":true' in world.agents('Step')[0].text
	assert [image.source_url for image in question.answer_images.selected] == [SITE + 'poster.png']


@pytest.mark.parametrize('failed', [False, True])
def test_the_browser_agent_takes_over_with_what_the_team_knows(monkeypatch, searching, failed):
	world = World(monkeypatch, {'apply': page('apply', 'until 19 June')}, start=searching, hits=['apply'])
	world.reader = lambda text: finding(settles=(), browser='Press the schedule tab.')
	seen = []

	async def browse(question, intake, max_steps, on_step, model, memory, meter, handover):
		seen.append((max_steps, handover))
		delivered = ResearchAnswer(
			answer='19 June.', evidence=[CheckAssessment(check_id=1, verdict='supported', read_ids=[1], basis='19 June')]
		)
		usage = {'input': 50, 'cache_read': 0, 'output': 5}
		return SimpleNamespace(status='completed', structured_output=delivered, success=True, steps=3, usage=usage), {}

	errand = more(browser={'link': 1, 'need': 'Press the schedule tab.'})
	world.lead = lambda text, may_ask: 'not json' if failed else errand
	monkeypatch.setattr(research_run, '_browse', browse)
	result = world.drive()
	steps, handover = seen[0]
	assert ' may need the browser. Press the schedule tab.' in world.agents('Step')[0].text
	assert steps == 7 and 'Applications close on 19 June.' in handover and '"read_id":1' in handover
	assert ('Press the schedule tab.' in handover.split('\n\n')[-1]) is not failed
	assert result['success'] and result['steps'] == 4 and result['tokens']['input'] == (400 if failed else 300) + 50


def test_a_page_that_chrome_may_not_open_goes_to_a_reader_and_then_to_nobody(monkeypatch, searching):
	"""The student would wait for the browser agent, and Chrome would refuse the address."""
	closed = next(link for link in LinkBook(Question('?')).links if not for_browser(link.url))
	pages = {'apply': page('apply', 'until 19 June'), closed.url.removeprefix(SITE): page('library', 'Bring your card.')}
	world = World(monkeypatch, pages, start=searching, hits=['apply'])
	errand = more(browser={'link': closed.number, 'need': 'Look there.'})
	world.reader = lambda text: finding('Bring your card.' if 'Bring' in text else 'until 19 June', settles=())
	world.lead = lambda text, may_ask: errand if may_ask else answer(read_ids=[1])
	monkeypatch.setattr(research_run, '_browse', lambda *args, **kwargs: pytest.fail('the browser agent was started'))
	result = world.drive()
	assert result['success'] and result['answer'] == 'It closes on 19 June.'
	first, second = (seen.text for seen in world.agents('Step'))  # the second errand ends the search
	assert 'Bring your card.' not in first and 'Bring your card.' in second, 'a reader opens it at the first errand'
	assert len(world.agents('Reading')) == 2


def test_stop_cancels_every_agent(monkeypatch, searching):
	world = World(monkeypatch, {name: page(name, name) for name in 'abc'}, start=searching, hits='abc')
	world.delays = dict.fromkeys('abc', 30)

	async def run():
		job = asyncio.create_task(research_run.drive(Question('When?'), 8, world.events.append, scope_check=False))
		async with asyncio.timeout(5):
			await world.three_at_once.wait()
		job.cancel()
		await asyncio.gather(job, return_exceptions=True)
		return [task for task in asyncio.all_tasks() if task is not asyncio.current_task()]

	with override_allow_model_requests(False):
		assert asyncio.run(run()) == [] and world.active == 0


@pytest.mark.parametrize(
	('quote', 'text', 'stands'),
	[
		('신청기간: 3. 2.(월) ~ 3. 6.(금)', '| 신청기간 | 3.2.(월)~3.6.(금) |', True),
		('Fee … 50,000 won', 'Fee for residents: **50,000** won', True),
		('Fee: 50,000 won\nDue 19 June', 'Fee: 50,000 won (residents)\nDue 19 June', True),
		('until 19 June', 'until 9 June', False),
		('until 1 June', 'until 1 June 2026', True),
		('due 2026.1.1', 'due 2026. 1. 12', False),
		('3.5학점', '35학점 이상', False),
		('신청 … 가능', '신청 기간이 지나면 환불 불가능', False),
		('051-509-5146', '문의처051-509-5146', True),
		('12원', '12,000원', False),
		('000원 환불', '50,000원 환불', False),
		('5%', '2.5%', False),
		('30까지', '10:30까지', False),
		('12.21', '2026.12.21.(월)', True),
		('3학년', '1,2,3학년', True),
		('50,000원', '수업료 50,000원(학점당)', True),
		('5차 모집 안내 | 2026. 12. 21', '[5차 모집 안내](https://www.example.org/?id=832) | 2026. 12. 21', True),
		('50,000 won … Fee and more', 'Fee 50,000 won', False),
		('…', 'anything', False),
		('', 'anything', False),
	],
)
def test_a_quote_matches_its_words_not_its_layout(quote, text, stands):
	assert quoted(quote, text) is stands


def test_a_file_name_is_evidence_of_which_file_it_is(monkeypatch, searching):
	form = Part('document', '[Form 4] Withdrawal.hwp', SITE + 'form4', 'hwp', text='Name, student number')
	world = World(monkeypatch, {'notice': page('notice', 'Use form 3.', extra=[form])}, start=searching, hits=['notice'])
	world.reader = lambda text: finding('[Form 4] Withdrawal.hwp', part=2, fact='Form 4 is the withdrawal form.')
	world.lead = lambda text, may_ask: answer('Use form 4.', read_ids=[2])
	assert world.drive()['success']


def test_a_forced_stop_gives_every_confirmed_fact_of_a_check():
	memory = ResearchMemory(['How and when?'])
	for i in (1, 2):
		memory.reads.append(
			SourceRead(id=i, kind='page', outcome='read', source_url=f'{SITE}{i}', detail='http')  # type: ignore[arg-type]
		)
	notes = [
		Note(check_id=1, kind='finding', content=text, read_id=read, coverage=coverage)
		for text, read, coverage in [('Apply online.', 1, 'supported'), ('By 19 June.', 2, 'supported'), ('An aside.', 2, None)]
	]
	memory.public_facts.update(memory.record(notes, lambda _: None)['ids'])
	reply = limited_delivery(memory, 'time', 'en')
	assert reply['check_states'] == ['supported'] and 'Apply online.' in reply['answer'] and 'By 19 June.' in reply['answer']
	assert 'An aside.' not in reply['answer']


@pytest.mark.parametrize('source', ['words', 'picture'])
def test_a_fact_only_one_reader_vouches_for_is_told_as_unchecked(monkeypatch, searching, source):
	poster = page('poster', 'until 19 June', extra=[picture('poster.png')])
	world = World(monkeypatch, {'poster': poster}, start=searching, hits=['poster'])
	world.reader = lambda text: finding(part=2) if source == 'picture' else finding(settles=())
	world.lead = lambda text, may_ask: 'not json'
	result = world.drive(limits=RunLimits(max_tokens=330))
	assert result['check_states'] == ['open'] and LIMIT_NOTICE['en']['unchecked'] in result['answer']
	assert f'Applications close on 19 June.\n{SITE}poster' in result['answer']


RESULTS = 'https://library.bufs.ac.kr/search/i-discovery?all=TOPIK'
BOOK = 'https://library.bufs.ac.kr/search/detail/1479345'
OTHER = 'https://library.bufs.ac.kr/search/detail/2000001'
BOOKS = (
	library.Entry('TOPIK I 완벽 대비', '3층 · 418.24 김12 · 대출중', OTHER),
	library.Entry('TOPIK II 쓰기', '4층 · 418.24 박34 · 대출가능', BOOK),
)


def shelves(monkeypatch, result=None, *, hits=()):
	"""A world whose first search is the library's, read by the real page reader from a faked library."""
	found = result or library.LibraryPage(RESULTS, '중앙도서관 검색', BOOKS)

	async def read(get, url):
		if isinstance(found, Exception):
			raise found
		return found

	searches = [look_for('TOPIK', library.SOURCE), *([look_for()] if hits else [])]
	world = World(monkeypatch, {}, start={'open': [], 'searches': searches}, hits=hits)
	monkeypatch.setattr(library, 'reads', lambda url: url == RESULTS)
	monkeypatch.setattr(library, 'read', read)
	monkeypatch.setattr(library, 'results_url', lambda query: RESULTS)
	opened = world.opened

	class Desk(Library):
		async def open(self, url, label='', private=False):
			if url != RESULTS:
				return await world.open(url, label, private)
			opened.append(url)
			return await super().open(url, label, private=private)

	monkeypatch.setattr(research_run, 'Library', Desk)
	return world


def test_a_library_search_is_answered_with_the_books_own_link(monkeypatch):
	world = shelves(monkeypatch)
	world.reader = lambda text: finding('4층 · 418.24 박34 · 대출가능', part=2, fact='TOPIK II 쓰기 can be borrowed.')
	world.lead = lambda text, may_ask: answer(f'[TOPIK II 쓰기]({BOOK}) is on floor 4.', read_ids=[2])
	result = world.drive('Is there a TOPIK book I can borrow today?')
	assert result['success'] and result['answer'] == f'[TOPIK II 쓰기]({BOOK}) is on floor 4.'
	assert [(str(read.source_url), read.title) for read in world.reads()] == [(OTHER, BOOKS[0].label), (BOOK, BOOKS[1].label)]
	assert f'"url":"{BOOK}"' in world.agents('Step')[0].text
	assert world.opened == [RESULTS] and not world.agents('Moves')


def test_a_quote_cannot_join_two_books(monkeypatch):
	world = shelves(monkeypatch)
	world.reader = lambda text: finding('TOPIK I 완벽 대비 … 대출가능', part=1)
	world.lead = lambda text, may_ask: answer('TOPIK I can be borrowed.', read_ids=[1])
	result = world.drive()
	assert result['check_states'] == ['open'] and 'can be borrowed' not in result['answer']


def test_a_book_link_that_was_never_listed_is_removed(monkeypatch):
	world = shelves(monkeypatch)
	short = BOOK[:-2]
	world.reader = lambda text: finding('대출가능', part=2)
	world.lead = lambda text, may_ask: answer(f'[one]({BOOK}) and [two]({short}) at https://library.bufs.ac.kr', read_ids=[2])
	assert world.drive()['answer'] == f'[one]({BOOK}) and two at '


@pytest.mark.parametrize(
	('written', 'unlisted'),
	[
		(f'{BOOK}에서 확인해요.', []),
		(f'**{BOOK}**.', []),
		('https://www.bufs.ac.kr', []),
		(BOOK[:-2], [BOOK[:-2]]),
		('https://library.bufs.ac.kr/search', ['https://library.bufs.ac.kr/search']),
		('https://a.test/board.php', ['https://a.test/board.php']),
	],
)
def test_an_address_is_listed_only_as_a_whole(written, unlisted):
	listed = f'{{"url":"{BOOK}"}} https://www.bufs.ac.kr/ https://a.test/board.php?wr_id=1'
	assert team._unlisted(written, listed) == unlisted


def test_removing_a_short_address_leaves_the_longer_ones_whole():
	written = 'Home https://a.test. Book [here](https://a.test/book?id=1) https://a.test/book'
	assert team._without(written, ['https://a.test']) == ('Home . Book [here](https://a.test/book?id=1) https://a.test/book')


def test_a_library_page_that_cannot_be_read_is_a_gap_not_an_empty_search(monkeypatch):
	world = shelves(monkeypatch, library.Unreadable('not the page'))
	world.lead = lambda text, may_ask: answer('I could not read the library.', verdict='open')
	result = world.drive()
	lead = world.agents('Step')[0].text
	assert result['completion'] == 'partial' and 'could not be opened (unreadable)' in lead
	assert [e.outcome for e in world.events if isinstance(e, SearchAttempt)] == ['results']
	assert [read.outcome for read in world.reads()] == ['failed'] and not world.agents('Reading')


def test_the_librarys_page_is_read_though_the_scout_passes_over_it(monkeypatch):
	world = shelves(monkeypatch, hits=['old', 'club', 'menu', 'apply'])
	world.reader = lambda text: finding('대출가능', part=2)
	world.lead = lambda text, may_ask: answer(read_ids=[2])
	assert world.drive()['success'] and world.opened == [RESULTS]
	scout = world.agents('Moves')[0].text
	offered = scout.split('New results (JSON)\n')[1]
	assert RESULTS not in offered and SITE + 'apply' in offered and '중앙도서관 검색' not in offered


SEA, HILL = (scholarships.results_url(name) for name in ('바다장학회', '산장학회'))
OVERVIEW = scholarships.ScholarshipPage(
	scholarships.results_url(),
	'교외 장학금 목록 (2031-03-05 기준)',
	'오늘의 2건',
	(
		scholarships.Listed('바다장학회', '바다장학회 · 새싹장학금', '지원: 300만원 | 자격제한: 외국인', SEA),
		scholarships.Listed('산장학회', '산장학회 · 나무장학금', '지원: 50만원', HILL),
	),
)


def foundation(monkeypatch, reader):
	"""A world whose first search is the list of scholarships from outside, read by the real page reader from a faked file."""
	whole = library.Entry('바다장학회 · 새싹장학금', '지원내역: 300만원\n자격제한: 휴학생\n제출서류: 신청서와 성적증명서', SEA)
	pages = {OVERVIEW.url: OVERVIEW, SEA: scholarships.ScholarshipPage(SEA, '바다장학회 장학금', entries=(whole,))}

	async def read(get, url):
		return pages[url]

	world = World(monkeypatch, {}, start={'open': [], 'searches': [look_for('장학금', scholarships.SOURCE)]})
	monkeypatch.setattr(scholarships, 'read', read)
	monkeypatch.setattr(research_run, 'Library', Library)
	world.reader = reader
	return world


def test_a_scholarship_from_outside_is_chosen_from_the_list_and_answered_from_everything_the_file_says(monkeypatch):
	def reader(text):
		if '오늘의 2건' in text:
			return finding('지원: 300만원', part=2, follow=(1,), browser='Open the search for newer ones.')
		return finding('자격제한: 휴학생', fact='Students on leave are excluded.')

	world = foundation(monkeypatch, reader)
	replies = iter([more(searches=[look_for('생활비', scholarships.SOURCE)]), answer('Not for students on leave.', read_ids=[3])])
	world.lead = lambda text, may_ask: next(replies)
	result = world.drive('Is there a scholarship from outside?')
	assert result['success'] and result['answer'] == 'Not for students on leave.'
	assert [(str(read.source_url), read.title) for read in world.reads()] == [
		(OVERVIEW.url, OVERVIEW.title),
		(SEA, '바다장학회 · 새싹장학금'),
		(SEA, '바다장학회 장학금'),
	], 'one share of a list does not settle the question, so the page behind the choice is read too'
	(source,) = result['sources']
	assert (source['url'], source['location'], source['excerpt']) == (SEA, '바다장학회 · 새싹장학금', '자격제한: 휴학생')
	assert [LIST_INSTRUCTIONS in seen.instructions for seen in world.agents('Reading')] == [True, False]
	assert [e.query for e in world.events if isinstance(e, SearchAttempt)] == ['장학금'], 'the list is not searched twice'
	assert not world.agents('Moves'), 'one list leaves the scout nothing to choose'
	assert all('may need the browser' not in seen.text for seen in world.seen), 'Chrome is kept from that search'


@pytest.mark.parametrize(
	'picks, recorded, without_findings',
	[
		([('지원: 50만원', 3)], [OVERVIEW.title, '산장학회 · 나무장학금'], []),
		([('오늘의 2건', 1)], [OVERVIEW.title], []),
		([('오늘의 2건', 1), ('지원: 50만원', 3)], [OVERVIEW.title, '산장학회 · 나무장학금'], []),
		([('지원: 50만원', 9)], [OVERVIEW.title], [OVERVIEW.title]),
		([], [OVERVIEW.title], [OVERVIEW.title]),
	],
)
def test_only_what_a_reader_picks_from_a_list_gets_into_the_record(monkeypatch, picks, recorded, without_findings):
	"""A list can have a hundred entries."""
	found = [finding(quote, part=part)['findings'][0] for quote, part in picks]
	world = foundation(monkeypatch, lambda text: NOTHING | {'findings': found})
	world.drive()
	assert [read.title for read in world.reads()] == recorded
	told = world.agents('Step')[0].text
	assert json.loads(told.partition('Read without findings\n')[2].partition('\n')[0]) == without_findings
	assert [row['quote'] for row in json.loads(told.partition('Findings (JSON)\n')[2].partition('\n')[0])] == [
		quote for quote, part in picks if part < 9
	]


def test_a_quote_cannot_join_two_scholarships(monkeypatch):
	world = foundation(monkeypatch, lambda text: finding('바다장학회 · 새싹장학금 … 지원: 50만원', part=2))
	world.lead = lambda text, may_ask: answer('It pays 500,000 won.', read_ids=[2])
	result = world.drive()
	assert result['check_states'] == ['open'] and '500,000' not in result['answer']


def test_an_ordinary_page_still_links_its_files_and_pictures_by_the_page(monkeypatch, searching):
	form = Part('document', 'form.hwp', SITE + 'download?file=1', 'hwp', text='until 19 June')
	world = World(monkeypatch, {'apply': page('apply', 'See the form.', extra=[form])}, start=searching, hits=['apply'])
	world.reader = lambda text: finding(part=2)
	world.lead = lambda text, may_ask: answer(read_ids=[2])
	assert world.drive()['success']
	assert f'"read_id":2,"kind":"document","title":"form.hwp","url":"{SITE}apply"' in world.agents('Step')[0].text


def test_the_scout_is_not_asked_when_every_search_had_one_result(monkeypatch):
	world = shelves(monkeypatch)
	orders = [look_for(f'TOPIK {i}', library.SOURCE) for i in range(4)]
	world.start = {'open': [], 'searches': orders}
	pages = {f'{RESULTS}&n={i}' for i in range(4)}
	monkeypatch.setattr(library, 'reads', lambda url: url in pages)
	monkeypatch.setattr(library, 'results_url', lambda query: f'{RESULTS}&n={query[-1]}')
	world.lead = lambda text, may_ask: answer(verdict='open')
	world.drive()
	assert not world.agents('Moves')
