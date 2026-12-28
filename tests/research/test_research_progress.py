"""Exercise the single-agent decision and evidence handoff using no provider requests."""

import json

import pytest
from pydantic import ValidationError
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, ToolCallPart, UserPromptPart
from pydantic_ai.models import ModelRequestParameters, override_allow_model_requests
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.settings import ToolOrOutput
from pydantic_ai.tools import ToolDefinition

from research_memory import Note, ResearchMemory
from research_progress import ResearchModel, checkpoint, next_step
from research_updates import ResearchUpdates
from test_evidence import entry, read


def update(check=1, source=1, coverage='supported', fact='Current fare in table 1'):
	return dict(check_id=check, read_id=source, coverage=coverage, content=fact)


def action(*updates):
	return ToolCallPart('python', {'code': 'print(p)', 'check_updates': list(updates)})


@pytest.mark.asyncio
async def test_same_turn_assessments_go_to_memory_and_keep_the_signed_provider_history():
	memory = ResearchMemory(['Fare?', 'ID?'])
	memory.reads = [read(1), read(2, kind='image'), read(3, kind='document', limitation='visual_only')]
	saved = []
	calls = []
	first = ToolCallPart(
		'search_public',
		json.dumps({'query': 'ID', 'check_id': 2, 'check_updates': [update(), update(source=2)]}),
		provider_name='google',
		provider_details={'thought_signature': 'original'},
	)
	second = action()
	params = ModelRequestParameters(
		function_tools=[
			ToolDefinition(name=n) for n in ('search_public', 'python', 'read_image', 'bufs_sources', 'record_research')
		],
		output_tools=[ToolDefinition(name='finish')],
	)

	async def respond(messages, info):
		calls.append(1)
		for tool in info.function_tools:
			keys = tool.parameters_json_schema.get('required', [])
			assert keys == ([] if tool.name == 'record_research' else ['check_updates'])
		assert 'check_updates' not in str(info.output_tools)
		if len(calls) == 1:
			return ModelResponse(parts=[first, second])
		assert messages[-2].parts == [first, second]
		assert 'Assess required checks [2]' in str(messages[-1].parts)
		rows = json.loads(messages[-1].parts[-1].content.split('\n', 1)[1])
		assert rows[0]['supporting_read_ids'] == [1, 2] and rows[0]['read_id'] == 3
		assert rows[1]['state'] == 'open'
		return ModelResponse(parts=[action(update(2, 2))])

	model = ResearchModel(FunctionModel(respond), memory, lambda: None, 4, save=saved.append)
	history = [ModelRequest(parts=[UserPromptPart('Shuttle?')])]
	with override_allow_model_requests(False):
		reply = await model.request(history, None, params)
		assert reply.parts[0].args == {'query': 'ID', 'check_id': 2}
		assert reply.parts[1].args == {'code': 'print(p)'}
		assert reply.parts[0].tool_call_id == first.tool_call_id
		assert 'check_updates' not in str(params)
		history.extend([reply, ModelRequest(parts=[UserPromptPart('Result')])])
		await model.request(history, None, params)
	assert len(calls) == 2 and len(saved) == 2
	assert 'check_updates' not in str(reply.parts)
	assert [n.read_id for n in memory.notes] == [1, 2, 2]
	assert memory.notes[0].source_url == memory.reads[0].source_url
	result = model.answer_schema()(answer='Confirmed', evidence=[entry(ids=[]), entry(2, ids=[])]).delivery(memory, True, 'en')
	assert result['completion'] == 'complete'
	assert [row['read_ids'] for row in result['evidence']] == [[1, 2], [2]]


def test_an_update_cannot_claim_a_future_failed_or_unread_source_or_prevent_the_lookup():
	memory = ResearchMemory(['Fare?', 'ID?'])
	memory.reads = [read(1), read(2, outcome='failed'), read(3, limitation='visual_only')]
	saved = []
	updates = ResearchUpdates(memory, saved.append)
	bad = [update(2, 2), update(2, 3), update(2, 4), update(3), update(2, True), {'check_id': 1}]
	reply = updates.accept(ModelResponse(parts=[action(*bad, update()), action(update())]), delivery_only=False)
	assert all(part.args == {'code': 'print(p)'} for part in reply.parts)
	assert updates.rejected
	memory.reads.append(read(4, check_id=2))
	assert [row['state'] for row in memory.progress()] == ['supported', 'open']
	assert len(saved) == len(memory.notes) == 1
	assert 'invalid' in str(checkpoint(memory, 3, rejected=updates.rejected, delivery_only=False))
	updates.accept(ModelResponse(parts=[action(update(2, 4))]), delivery_only=True)
	assert not updates.rejected and len(saved) == 1


def test_a_new_assessment_reopens_a_check_and_persists_only_after_a_successful_save():
	memory = ResearchMemory(['Fare?'])
	memory.reads = [read(1), read(2)]
	updates = ResearchUpdates(memory, lambda _: None)
	updates.accept(ModelResponse(parts=[action(update())]), delivery_only=False)
	assert memory.progress()[0]['supporting_read_ids'] == [1]
	updates.accept(ModelResponse(parts=[action(update(1, 2, 'conflict', 'New notice differs'))]), delivery_only=False)
	row = memory.progress()[0]
	assert row['state'] == 'open' and row['issue'] == 'conflict' and 'supporting_read_ids' not in row

	def fail(_):
		raise RuntimeError('Write failed')

	with pytest.raises(RuntimeError, match='Write failed'):
		ResearchUpdates(memory, fail).accept(ModelResponse(parts=[action(update())]), delivery_only=False)
	assert memory.progress()[0] == row


def test_review_ids_keep_visible_sources_separate_from_open_files_and_confirmed_facts():
	memory = ResearchMemory(['How much?', 'Which ID?'])
	memory.reads = [
		read(1, check_id=None),
		read(2, kind='image'),
		read(3, kind='image', check_id=2),
		read(4, kind='document', check_id=2, limitation='visual_only'),
		read(5, kind='page', outcome='failed'),
	]
	fare, card = memory.progress(live=True)
	assert fare['read_id'] == 5 and fare['review_read_ids'] == [2] and fare['state'] == 'open'
	assert card['read_id'] == 4 and card['review_read_ids'] == [3]
	assert not memory.notes
	updates = ResearchUpdates(memory, lambda _: None)
	updates.accept(ModelResponse(parts=[action(update(1, 2), update(2, 3, 'mismatch'))]), delivery_only=False)
	fare, card = memory.progress(live=True)
	assert fare['supporting_read_ids'] == [2] and 'review_read_ids' not in fare
	assert card['issue'] == 'mismatch' and 'review_read_ids' not in card
	memory.reads.extend(read(i, check_id=2) for i in range(6, 20))
	assert memory.progress(live=True)[1]['review_read_ids'] == [19, 18, 17]
	assert 'review_read_ids' not in memory.progress(['supported', 'open'])[1]
	updates.accept(ModelResponse(parts=[action(update(2, 19))]), delivery_only=False, read_count=18)
	assert updates.rejected and memory.progress()[1]['state'] == 'open'


def test_research_budget_excludes_delivery_and_never_overrides_a_finished_checklist():
	rows = [{'id': 1, 'state': 'supported'}, {'id': 2, 'state': 'open'}]
	early = next_step(rows, delivery_only=False, research_turns=3)
	assert '[2]' in early and '3 research turns' in early
	last = next_step(rows, delivery_only=False, research_turns=1)
	assert '[2]' in last and 'Last research turn' in last
	assert 'research turn' not in next_step(rows, delivery_only=True, research_turns=3)
	assert next_step(rows[:1], delivery_only=False, research_turns=1).startswith('All required checks have support')


def test_directions_use_required_outcomes_not_search_counts_or_extra_leads():
	memory = ResearchMemory(['Fare?', 'ID?'])
	memory.reads = [read()]
	# A source can answer both parts. The agent must decide which facts it actually contains.
	assert '[1, 2]' in next_step(memory.progress(), delivery_only=False)
	fare = Note(check_id=1, kind='finding', content='Free', read_id=1, coverage='supported')
	lead = Note(check_id=1, kind='lead', content='Extra background')
	memory.record([fare, lead], lambda _: None)
	assert '[2]' in next_step(memory.progress(), delivery_only=False)
	memory.record([Note(check_id=2, kind='failed', content='Which campus?', coverage='needs_input')], lambda _: None)
	assert 'ask one question' in next_step(memory.progress(), delivery_only=False)
	memory.record([Note(check_id=2, kind='finding', content='Mobile', read_id=1, coverage='supported')], lambda _: None)
	assert 'Finish now' in next_step(memory.progress(), delivery_only=False)
	memory.record([fare.model_copy(update={'coverage': 'conflict'})], lambda _: None)
	assert '[1]' in next_step(memory.progress(), delivery_only=False)
	assert next_step(memory.progress(), delivery_only=True).startswith('Deliver now')


def test_recent_read_index_includes_earlier_results_without_bodies_or_guessed_ids():
	memory = ResearchMemory(['Which notice?'])
	memory.reads = [
		read(1, title='Schedule', detail='Body is private'),
		read(2, kind='document', title='Form'),
		read(3, kind='document', outcome='partial', limitation='visual_only', title='Scan'),
		read(4, outcome='failed', title='Failed'),
	]
	parts = checkpoint(memory, 0, delivery_only=False)
	index = str(parts[0].content)
	assert json.loads(index.split('\n', 1)[1]) == [[1, 'page', 'Schedule'], [2, 'document', 'Form']]
	assert 'Body is private' not in str(parts)
	assert 'Recent reads' not in str(checkpoint(memory, 4, delivery_only=False))


@pytest.mark.asyncio
@pytest.mark.parametrize('choice', [None, ['finish', 'finish_from_repl'], ToolOrOutput(function_tools=[])])
async def test_drift_repair_is_bounded_and_never_requests_an_extra_final_turn(choice):
	memory = ResearchMemory(['How much?'])
	memory.reads = [read(1), read(2, source_url='https://example.org/unrelated')]
	memory.record([Note(check_id=1, kind='finding', content='Free', read_id=1, coverage='supported')], lambda _: None)
	observed = []

	async def respond(messages, info):
		observed.append(str(messages[-1].parts))
		return ModelResponse(parts=[TextPart('OK')])

	model = ResearchModel(FunctionModel(respond), memory, lambda: None, 5)
	schema = model.answer_schema()
	history = [
		ModelRequest(parts=[UserPromptPart('Fare?')]),
		ModelResponse(parts=[TextPart('Read the notices')]),
		ModelRequest(parts=[UserPromptPart('Result')]),
	]
	params = ModelRequestParameters(output_tools=[ToolDefinition(name='finish')])
	with override_allow_model_requests(False):
		await model.request(history, {'tool_choice': choice}, params)
	assert len(history[-1].parts) == 1
	assert len(observed) == 1 and 'supporting_read_ids' in observed[0]
	bad = dict(answer='Unverified assertion', evidence=[entry(ids=[2])])
	if choice is None:
		assert 'Finish now' in observed[0]
		with pytest.raises(ValidationError, match='changed_source'):
			schema.model_validate(bad)
		safe = schema(answer='Free', evidence=[entry(ids=[])]).delivery(memory, True, 'en')
		assert safe['completion'] == 'complete' and safe['evidence'][0]['read_ids'] == [1]
	else:
		assert 'Deliver now' in observed[0] and not model.corrected
	rejected = schema.model_validate(bad).delivery(memory, True, 'en')
	assert rejected['completion'] == 'partial' and 'Unverified assertion' not in str(rejected)
