"""The public provider, its wire format and its tariff, without any network access."""

import base64
import json
from datetime import datetime

import httpx2 as httpx
import pytest
from pydantic_ai import Agent, NativeOutput
from pydantic_ai.direct import model_request
from pydantic_ai.messages import BinaryContent, ModelRequest, ToolReturnPart, UserPromptPart
from pydantic_ai.models import ModelRequestParameters, override_allow_model_requests
from pydantic_ai.models.openai import OpenAIResponsesModelSettings
from pydantic_ai.output import OutputObjectDefinition
from pydantic_ai.providers.deepseek import DeepSeekProvider
from pydantic_ai.providers.google import GoogleProvider
from pydantic_ai.tools import ToolDefinition

from app.core.ai import model
from app.core.ai.private_gemini import PrivateGemini
from app.core.ai.usage import ChargedModel
from app.core.clock import KST
from app.features.student_portal.reasoning import MenuChoice
from app.research.agents.progress import ResearchModel
from app.research.limits import MeteredModel, RunLimits, RunMeter
from app.research.memory.notes import ResearchMemory


@pytest.mark.parametrize(
	'day,hour,peak',
	[
		(4, 9, False),
		(4, 10, True),
		(4, 12, True),
		(4, 13, False),
		(4, 15, True),
		(4, 18, True),
		(4, 19, False),
		(1, 11, False),
		(9, 12, False),
	],
)
def test_flash_billing_follows_korean_time_including_weekends_and_public_holidays(day, hour, peak):
	at = datetime(2027, 1, day, hour, tzinfo=KST)
	band = model.price_band(model.FLASH, at)
	assert band == ('deepseek-peak' if peak else 'deepseek-off-peak')
	usage = {'input': 1000, 'cache_read': 300, 'output': 100}
	assert model.estimate_cost(usage, band) == pytest.approx(0.0003318 * (1 if peak else 0.5))
	assert model.estimate_cost(usage) == pytest.approx(0.0018225)


def test_no_extra_key_retains_google_and_a_deepseek_key_never_changes_the_private_endpoint(monkeypatch):
	monkeypatch.setenv('DEEPSEEK_API_KEY', '   ')
	assert model.public_model().model_name == model.MODEL
	assert model.research_route() == model.MODEL
	monkeypatch.setenv('DEEPSEEK_API_KEY', 'fake-public')
	assert model.public_model().model_name == model.FLASH
	assert model.research_route() == f'{model.MODEL}+{model.FLASH}-readers'
	assert model.chat_model().model_name == model.MODEL
	assert model.MODEL in PrivateGemini().url


@pytest.mark.asyncio
async def test_real_responses_adapter_serializes_high_detail_and_explicit_effort_to_a_fake_transport(monkeypatch):
	bodies = []

	async def local(request):
		assert str(request.url) == 'https://api.deepseek.com/responses'
		assert request.headers['authorization'] == 'Bearer fake-public'
		bodies.append(json.loads(request.content))
		return httpx.Response(
			200,
			json={
				'id': 'resp_test',
				'object': 'response',
				'model': model.FLASH,
				'created_at': 1800000000,
				'status': 'completed',
				'output': [
					{
						'id': 'msg_test',
						'type': 'message',
						'role': 'assistant',
						'status': 'completed',
						'content': [{'type': 'output_text', 'text': '{"index":1}', 'annotations': []}],
					}
				],
				'usage': {
					'input_tokens': 100,
					'output_tokens': 30,
					'total_tokens': 130,
					'input_tokens_details': {'cached_tokens': 5},
					'output_tokens_details': {'reasoning_tokens': 12},
				},
			},
		)

	monkeypatch.setenv('DEEPSEEK_API_KEY', 'fake-public')
	async with httpx.AsyncClient(transport=httpx.MockTransport(local)) as http:
		monkeypatch.setattr(
			'pydantic_ai.providers.deepseek.DeepSeekProvider', lambda **kw: DeepSeekProvider(http_client=http, **kw)
		)
		client = ChargedModel(model.public_model())
		photo = BinaryContent(b'fake-picture', media_type='image/png', vendor_metadata={'detail': 'high'})
		request = ModelRequest(parts=[UserPromptPart(['Pick a number.', photo])])
		out = OutputObjectDefinition(name='MenuChoice', json_schema=MenuChoice.model_json_schema())
		params = ModelRequestParameters(output_mode='native', output_object=out)
		with override_allow_model_requests(True):
			for effort in ('none', 'low', 'high', 'max'):
				result = await model_request(
					client,
					[request],
					model_request_parameters=params,
					model_settings=OpenAIResponsesModelSettings(openai_reasoning_effort=effort),
				)
				assert result.text == '{"index":1}'
				assert result.usage.output_tokens == 30 and result.usage.cache_read_tokens == 5
			# Agents used for public background work must inherit the chosen effort.
			for effort in ('low', 'high'):
				agent = Agent(ChargedModel(model.public_model(effort=effort)), output_type=NativeOutput(MenuChoice))
				answer = await agent.run('Pick a number.')
				assert answer.output.index == 1
	assert [b['reasoning']['effort'] for b in bodies] == ['none', 'low', 'high', 'max', 'low', 'high']
	for body in bodies:
		assert body['store'] is False and body['model'] == model.FLASH
		assert body['text']['format']['type'] == 'json_schema'
	for body in bodies[:4]:
		assert body['input'][0]['content'][1]['detail'] == 'high'
	assert client.charges.usd > 0


@pytest.mark.parametrize(
	'settings, level',
	[
		({'detail': 'high', 'media_resolution': {'level': 'MEDIA_RESOLUTION_HIGH'}}, {'level': 'MEDIA_RESOLUTION_HIGH'}),
		({'detail': 'high'}, None),
		(None, None),
	],
)
@pytest.mark.parametrize('paid', [ChargedModel, lambda gemini: MeteredModel(gemini, None, 'research')])
@pytest.mark.asyncio
async def test_a_picture_reaches_gemini_although_it_also_carries_the_setting_for_deepseek(monkeypatch, paid, settings, level):
	bodies = []

	async def local(request):
		assert request.url.host == 'generativelanguage.googleapis.com'
		bodies.append(json.loads(request.content))
		said = {'content': {'role': 'model', 'parts': [{'text': 'A menu.'}]}, 'finishReason': 'STOP'}
		tokens = {'promptTokenCount': 100, 'candidatesTokenCount': 3, 'totalTokenCount': 103}
		return httpx.Response(200, json={'candidates': [said], 'usageMetadata': tokens, 'modelVersion': model.MODEL})

	async with httpx.AsyncClient(transport=httpx.MockTransport(local), timeout=60) as http:
		monkeypatch.setattr('pydantic_ai.providers.google.GoogleProvider', lambda **kw: GoogleProvider(http_client=http, **kw))
		photo = BinaryContent(b'fake-picture', media_type='image/png', vendor_metadata=settings)
		asked = [ModelRequest(instructions='Look.', parts=[UserPromptPart(['What is this?', photo, 'Be brief.'])])]
		with override_allow_model_requests(True):
			reply = await model_request(paid(model.chat_model()), asked)
	assert reply.text == 'A menu.'
	(sent,) = bodies[0]['contents']
	question, picture, rest = sent['parts']
	assert (question, rest) == ({'text': 'What is this?'}, {'text': 'Be brief.'})
	assert base64.b64decode(picture['inlineData']['data']) == b'fake-picture' and picture.get('mediaResolution') == level
	assert photo.vendor_metadata == settings, 'DeepSeek may get the same picture afterwards'


@pytest.mark.asyncio
async def test_public_browser_calls_a_tool_returns_the_result_and_finishes_on_the_same_provider(monkeypatch):
	requests = []

	async def local(request):
		assert request.url.host == 'api.deepseek.com'
		body = json.loads(request.content)
		requests.append(body)
		n = len(requests)
		if n < 3:
			name = 'search_public' if n == 1 else 'finish'
			args = {'query': 'bus', 'check_updates': []} if n == 1 else {'answer': 'Ten'}
			output = {
				'id': f'fc_{n}',
				'type': 'function_call',
				'name': name,
				'call_id': f'call_{n}',
				'arguments': json.dumps(args),
				'status': 'completed',
			}
		else:
			output = {
				'id': 'msg_3',
				'type': 'message',
				'role': 'assistant',
				'status': 'completed',
				'content': [{'type': 'output_text', 'text': 'Summary', 'annotations': []}],
			}
		return httpx.Response(
			200,
			json={
				'id': f'resp_{n}',
				'object': 'response',
				'model': model.FLASH,
				'created_at': 1800000000,
				'status': 'completed',
				'output': [output],
				'usage': {
					'input_tokens': 70,
					'output_tokens': 20,
					'total_tokens': 90,
					'input_tokens_details': {'cached_tokens': 10},
					'output_tokens_details': {'reasoning_tokens': 5},
				},
			},
		)

	monkeypatch.setenv('DEEPSEEK_API_KEY', 'fake-public')
	meter = RunMeter(RunLimits(max_usd=0.05), 5, lambda _: None)
	params = ModelRequestParameters(
		output_mode='tool',
		function_tools=[ToolDefinition(name='search_public')],
		output_tools=[ToolDefinition(name='finish')],
		allow_text_output=False,
	)
	screen = BinaryContent(b'screenshot', media_type='image/png')
	history = [ModelRequest(parts=[UserPromptPart(['Question', screen])])]
	async with httpx.AsyncClient(transport=httpx.MockTransport(local)) as http:
		monkeypatch.setattr(
			'pydantic_ai.providers.deepseek.DeepSeekProvider', lambda **kw: DeepSeekProvider(http_client=http, **kw)
		)
		client = ResearchModel(model.public_model(), ResearchMemory(['Time?']), lambda: None, 5, meter=meter)
		with override_allow_model_requests(True):
			first = await model_request(client, history, model_settings={'thinking': 'medium'}, model_request_parameters=params)
			assert first.tool_calls[0].args_as_dict() == {'query': 'bus'}
			history.extend([first, ModelRequest(parts=[ToolReturnPart('search_public', 'Ten', 'call_1')])])
			last = await model_request(client, history, model_request_parameters=params)
			assert last.tool_calls[0].tool_name == 'finish'
			summary = await model_request(client, [ModelRequest(parts=[UserPromptPart('Summarize')])])
			assert summary.text == 'Summary'
	assert all(body['reasoning']['effort'] == 'low' and not body['store'] for body in requests)
	assert requests[0]['input'][0]['content'][1]['type'] == 'input_image'
	assert any(part.get('type') == 'function_call_output' and part['call_id'] == 'call_1' for part in requests[1]['input'])
	assert {name.partition('/')[0]: row['requests'] for name, row in meter.jobs.items()} == {'browser': 2, 'summary': 1}
	assert meter.tokens == {'input': 210, 'cache_read': 30, 'output': 60}
