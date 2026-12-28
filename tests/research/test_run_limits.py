"""Run accounting and safe delivery with provider requests disabled."""

import asyncio
import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from pydantic_ai.messages import ModelRequest, ModelResponse, ToolCallPart, UserPromptPart
from pydantic_ai.models import ModelRequestParameters, override_allow_model_requests
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.tools import ToolDefinition
from pydantic_ai.usage import RequestUsage

from app.core.ai.model import estimate_cost
from app.research import run as research_run
from app.research.agents.goals import Assessment
from app.research.agents.progress import LIMIT_NOTICE, ResearchModel, limited_delivery
from app.research.agents.scope_replies import EXCLUSIONS
from app.research.limits import LimitReached, MeteredModel, RunLimits, RunMeter, UsageUpdate
from app.research.memory.notes import Note, ResearchMemory
from app.research.memory.updates import ResearchUpdates
from app.research.question import Question
from app.tools.vision_reader import VisionReader
from tests.support.pictures import SOURCE, Gemini, block, encode, one_block_per_part, page, poster
from tests.support.research import SHUTTLE, action, fake_browser, read, reply, update


@pytest.fixture(autouse=True)
def offline():
	with override_allow_model_requests(False):
		yield


def prompt():
	return [ModelRequest(parts=[UserPromptPart('How much does it cost?')])]


def tools():
	return ModelRequestParameters(
		output_mode='tool', function_tools=[ToolDefinition(name='python')], output_tools=[ToolDefinition(name='finish')]
	)


@pytest.mark.parametrize(
	'bad',
	[
		{'max_tokens': 0},
		{'max_tokens': False},
		{'max_tokens': 0.2},
		{'max_usd': float('nan')},
		{'max_seconds': 0},
		{'max_usd': -0.1},
		{'max_seconds': float('inf')},
		{'other': 1},
	],
)
def test_limits_are_positive_finite_and_server_owned(bad):
	with pytest.raises(ValidationError):
		RunLimits(**bad)


@pytest.mark.asyncio
async def test_shared_meter_counts_cache_once_and_emits_independent_receipts():
	events = []
	meter = RunMeter(RunLimits(max_seconds=None, max_tokens=390), 10, events.append)

	async def respond(messages, info):
		assert info.model_settings['max_retries'] == 0
		return reply('sensitive provider content')

	for stage in ('goal', 'research', 'vision'):
		model = MeteredModel(FunctionModel(respond), meter, stage)
		await model.request(prompt(), None, ModelRequestParameters())
	assert len(events) == 6 and [e.data['in_flight'] for e in events] == [1, 0] * 3
	assert events[0].data['stages']['vision']['requests'] == 0
	assert all(isinstance(e, UsageUpdate) for e in events)
	assert not any(text in json.dumps([e.data for e in events]) for text in ('sensitive', 'How much'))
	assert meter.reached() == 'tokens'
	assert meter.remaining() == {'tokens': 0}
	with pytest.raises(LimitReached, match='tokens'):
		await model.request(prompt(), None, ModelRequestParameters())
	assert len(events) == 6
	per_stage = {'input': 100, 'cache_read': 5, 'output': 30}
	totals = meter.totals(per_stage, per_stage)
	assert totals['vision_tokens'] == per_stage
	assert totals['tokens'] == {'input': 300, 'cache_read': 15, 'output': 90}
	assert totals['cost_usd'] == estimate_cost(totals['tokens'])
	assert totals['cost_usd'] == pytest.approx((285 * 1.5 + 15 * 0.075 + 90 * 7.5) / 1_000_000)


@pytest.mark.asyncio
@pytest.mark.parametrize('capped', [True, False])
async def test_concurrent_image_requests_share_the_gate_only_with_a_spend_threshold(capped):
	active = calls = 0
	busy = asyncio.Event()

	async def respond(messages, info):
		nonlocal calls, active
		calls += 1
		active += 1
		if active == (1 if capped else 3):
			busy.set()
		await asyncio.wait_for(busy.wait(), 2)
		active -= 1
		return reply('image')

	meter = RunMeter(RunLimits(max_usd=0.0001 if capped else None), 3, lambda e: None)
	model = MeteredModel(FunctionModel(respond), meter, 'vision')
	results = await asyncio.gather(
		*(model.request(prompt(), None, ModelRequestParameters()) for _ in range(3)), return_exceptions=True
	)
	assert calls == (1 if capped else 3)
	assert sum(isinstance(r, LimitReached) for r in results) == (2 if capped else 0)
	assert sum(isinstance(r, ModelResponse) for r in results) == calls
	assert meter.reached() == ('cost' if capped else None)
	assert meter.pending == 0 and not meter.incomplete


@pytest.mark.asyncio
async def test_image_retry_is_counted_and_cached_transcript_is_free(tmp_path):
	meter = RunMeter(RunLimits(max_usd=5), 8, lambda e: None)
	gemini = Gemini(lambda call: page(block(99, 'invalid')) if len(gemini.calls) == 1 else one_block_per_part(call))
	reader = VisionReader(tmp_path / 'cache', MeteredModel(gemini.model, meter, 'vision'))
	image = encode(poster(500, [('text', 240)]))
	first = await reader.read(image, SOURCE)
	assert len(gemini.calls) == 2 and first.blocks
	assert meter.stages['vision']['requests'] == 2
	assert meter.totals()['vision_tokens'] == reader.usage
	assert (await reader.read(image, SOURCE)).blocks == first.blocks
	assert meter.snapshot()['requests'] == 2 and len(gemini.calls) == 2


@pytest.mark.asyncio
async def test_unreported_spend_halts_retries_and_retains_the_last_known_total():
	calls = 0

	async def respond(messages, info):
		nonlocal calls
		calls += 1
		if calls == 1:
			return reply('counted')
		raise ConnectionError('private provider text')

	meter = RunMeter(RunLimits(max_usd=1), 8, lambda e: None)
	model = MeteredModel(FunctionModel(respond), meter, 'goal')
	await model.request(prompt(), None, ModelRequestParameters())
	with pytest.raises(ConnectionError):
		await model.request(prompt(), None, ModelRequestParameters())
	with pytest.raises(LimitReached, match='usage_unknown'):
		await model.request(prompt(), None, ModelRequestParameters())
	assert calls == 2 and meter.pending == 0 and meter.totals()['usage_incomplete']
	assert meter.tokens['input'] == 100


@pytest.mark.asyncio
@pytest.mark.parametrize('reason', ['time', 'tokens', 'cost', 'steps'])
async def test_delivery_reservation_uses_the_next_existing_turn_and_no_extra_request(reason):
	now = 0.0
	limits = {'time': RunLimits(max_seconds=100), 'tokens': RunLimits(max_tokens=350), 'cost': RunLimits(max_usd=0.001)}
	meter = RunMeter(limits.get(reason, RunLimits()), 2 if reason == 'steps' else 10, lambda e: None, clock=lambda: now)
	calls = []

	async def respond(messages, info):
		calls.append(messages)
		if len(calls) == 1:
			assert [tool.name for tool in info.function_tools] == ['python']
			part = action()
		else:
			assert not info.function_tools and [tool.name for tool in info.output_tools] == ['finish']
			assert 'Deliver now' in str(messages[-1].parts)
			part = ToolCallPart('finish', {'answer': 'done'})
		return ModelResponse(parts=[part], usage=RequestUsage(input_tokens=100, output_tokens=30))

	history = prompt()
	model = ResearchModel(FunctionModel(respond), ResearchMemory(['A']), lambda: None, meter.max_steps, meter=meter)
	await model.request(history, None, tools())
	now = 71
	await model.request(history, None, tools())
	with pytest.raises(LimitReached, match=reason):
		await model.request(history, None, tools())
	assert len(calls) == meter.steps == 2
	assert len(history[0].parts) == 1 and 'Remaining' in str(calls[0])
	assert meter.final_reason == reason and not meter.reached()


def test_fallback_only_uses_current_public_supported_facts():
	memory = ResearchMemory(['A', 'B', 'C', 'D'])
	memory.reads = [read(), read(2, outcome='failed')]
	updates = ResearchUpdates(memory, lambda e: None)
	updates.accept(
		ModelResponse(
			parts=[
				action(
					update(1, fact='The fare is free.'),
					update(2, fact='Superseded claim.'),
					update(3, source=2, fact='Failed read.'),
					update(4, source=300, fact='Made up.'),
				)
			]
		),
		delivery_only=False,
	)
	updates.accept(ModelResponse(parts=[action(update(2, coverage='conflict', fact='Disputed.'))]), delivery_only=False)
	memory.record([Note(check_id=3, kind='finding', read_id=1, coverage='supported', content='Private notes.')], lambda e: None)
	result = limited_delivery(memory, 'time', 'en')
	assert result['completion'] == 'partial' and not result['success']
	assert result['check_states'] == ['supported', 'open', 'open', 'open']
	assert result['evidence'][0]['read_ids'] == [1]
	assert 'The fare is free.' in result['answer'] and 'https://example.org/notice' in result['answer']
	assert all(word not in str(result) for word in ['Superseded', 'Disputed', 'Private', 'Failed read', 'Made up'])
	memory.reads[0] = read(outcome='failed')
	assert 'The fare is free.' not in limited_delivery(memory, 'time', 'en')['answer']


@pytest.mark.asyncio
@pytest.mark.parametrize('limits,reason', [(RunLimits(max_tokens=130), 'tokens'), (RunLimits(max_usd=0.00001), 'cost')])
async def test_intake_exhausts_the_budget_before_chrome(monkeypatch, limits, reason):
	calls = []
	events = []

	async def respond(messages, info):
		calls.append(messages)
		return reply(SHUTTLE.model_dump_json())

	fake_browser(monkeypatch, respond, allow_chrome=False)
	result = await research_run.drive(Question('요금?', language='ko'), 7, events.append, limits=limits, scope_check=False)
	assert len(calls) == 1 and result['limit_reason'] == reason
	assert result['type'] == 'done' and result['completion'] == 'partial' and not result['success']
	assert result['steps'] == 0 and result['check_states'] == ['open', 'open']
	assert result['tokens']['input'] == 100 and result['scope_checked'] is False
	assert LIMIT_NOTICE['ko'][reason] in result['answer']
	assert sum(isinstance(e, UsageUpdate) for e in events) == 2


@pytest.mark.asyncio
async def test_fixed_greeting_still_finishes_at_threshold(monkeypatch):
	async def respond(messages, info):
		return reply(Assessment(decision='greeting', reason='in_scope', dropped=[], goal=None).model_dump_json())

	fake_browser(monkeypatch, respond, allow_chrome=False)
	result = await research_run.drive(Question('Hi'), 3, lambda _: None, limits=RunLimits(max_tokens=130))
	assert result['decision'] == 'greeting' and result['success'] and 'limit_reason' not in result


@pytest.mark.asyncio
async def test_mixed_scope_keeps_its_exclusions_on_a_budget_stop(monkeypatch):
	async def respond(messages, info):
		return reply(Assessment(decision='answer_part', reason='code', dropped=['code'], goal=SHUTTLE).model_dump_json())

	fake_browser(monkeypatch, respond, allow_chrome=False)
	result = await research_run.drive(Question('Fare and code?'), 4, lambda _: None, limits=RunLimits(max_tokens=130))
	assert result['limit_reason'] == 'tokens' and result['decision'] == 'answer_part'
	assert result['dropped'] == ['code'] and EXCLUSIONS['code']['en'] in result['answer']


@pytest.mark.asyncio
async def test_a_checked_answer_returned_on_the_crossing_call_is_delivered(monkeypatch):
	async def respond(messages, info):
		if info.model_request_parameters.output_mode == 'native':
			return reply(SHUTTLE.model_dump_json())
		return ModelResponse(parts=[ToolCallPart('finish', {})], usage=RequestUsage(input_tokens=70, output_tokens=10))

	browsed = fake_browser(monkeypatch, respond)
	original = research_run.Agent.run

	async def run(self, max_steps):
		await browsed[0]['llm'].request(prompt(), None, tools())
		return await original(self, max_steps)

	monkeypatch.setattr(research_run.Agent, 'run', run)
	result = await research_run.drive(Question('Fee?'), 4, lambda _: None, scope_check=False, limits=RunLimits(max_tokens=200))
	assert result['completion'] == 'complete' and result['answer'] == 'Previous answer.'
	assert result['tokens'] == {'input': 170, 'cache_read': 5, 'output': 40}
	assert 'limit_reason' not in result


@pytest.mark.asyncio
async def test_active_deadline_includes_a_stalled_goal_and_blocks_retries(monkeypatch):
	calls = []

	async def respond(messages, info):
		calls.append(messages)
		await asyncio.Event().wait()

	fake_browser(monkeypatch, respond, allow_chrome=False)
	result = await asyncio.wait_for(
		research_run.drive(Question('Fare?'), 8, lambda _: None, limits=RunLimits(max_seconds=0.1)), 2
	)
	assert len(calls) == 1 and result['limit_reason'] == 'time'
	assert result['usage_incomplete'] and not result['success'] and result['steps'] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('stop', ['tokens', 'steps', 'time'])
async def test_server_recovers_inline_facts_without_showing_draft_or_starting_another_call(monkeypatch, stop):
	calls = []
	if stop == 'time':
		# Expire the real turn timeout after the first finding, independently of CPU load during tool registration.
		timeout = asyncio.timeout
		deadline = timeout(15)
		monkeypatch.setattr(asyncio, 'timeout', lambda seconds: deadline if seconds == 15 else timeout(seconds))

	async def respond(messages, info):
		calls.append(messages)
		if len(calls) == 1:
			return reply(SHUTTLE.model_dump_json())
		return ModelResponse(
			parts=[action(update(fact='Confirmed fare.'))], usage=RequestUsage(input_tokens=100, output_tokens=50)
		)

	browsed = fake_browser(monkeypatch, respond)

	async def run(self, max_steps):
		model = browsed[0]['llm']
		model.memory.reads = [read()]
		try:
			await model.request(prompt(), None, tools())
		except LimitReached:
			return SimpleNamespace(status='error', error='Private error', structured_output=None, usage={})
		if stop == 'time':
			deadline.reschedule(asyncio.get_running_loop().time())
			await asyncio.Event().wait()
		assert stop == 'steps'
		return SimpleNamespace(status='max_steps', steps=max_steps, structured_output='Private draft', usage={})

	monkeypatch.setattr(research_run.Agent, 'run', run)
	limits = RunLimits(max_tokens=250 if stop == 'tokens' else None, max_seconds=15)
	result = await research_run.drive(Question('Fee?'), 4, lambda _: None, scope_check=False, limits=limits)
	assert len(calls) == 2 and len(browsed) == 1
	assert result['limit_reason'] == stop and result['steps'] == 1
	assert result['completion'] == 'partial' and result['check_states'] == ['supported', 'open']
	assert 'Confirmed fare.' in result['answer'] and 'Private' not in str(result)
	assert result['tokens'] == {'input': 200, 'cache_read': 5, 'output': 80}
