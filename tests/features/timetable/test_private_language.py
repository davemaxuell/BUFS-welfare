"""Network-free checks of the actual Gemini request contract and the evaluation limits."""

import asyncio
import json
from typing import get_args

import httpx
import pytest
from pydantic import ValidationError

from app.core.ai import private_gemini
from app.core.ai.model import MODEL, estimate_cost
from app.core.ai.private_gemini import infer
from app.features.student_portal.reasoning import Reading, Row, analyze, select
from app.features.timetable import language
from app.features.timetable.language import Decision, GeminiInterpreter, Intent
from evaluation.portal_gemini import EvaluationStopped, MeteredGemini

pytestmark = pytest.mark.asyncio
TEST_KEY = 'fictional-test-key'


def response(value, reason='STOP'):
	return httpx.Response(
		200,
		json={
			'candidates': [
				{
					'finishReason': reason,
					'content': {
						'parts': [{'text': 'internal', 'thought': True}, {'text': json.dumps(value, ensure_ascii=False)}]
					},
				}
			],
			'usageMetadata': {
				'promptTokenCount': 250,
				'cachedContentTokenCount': 25,
				'candidatesTokenCount': 20,
				'thoughtsTokenCount': 30,
				'totalTokenCount': 300,
			},
		},
	)


def client(handler):
	return GeminiInterpreter(api_key=TEST_KEY, transport=httpx.MockTransport(handler))


async def test_only_explicit_timetable_actions_are_allowed():
	for label in get_args(Intent):
		assert Decision.model_validate({'action': label.title()}).action == label
	assert Decision.model_json_schema()['additionalProperties'] is False
	with pytest.raises(ValidationError):
		Decision.model_validate({'action': 'OpenPortal'})


async def test_one_google_endpoint_with_system_instruction_and_no_shared_history(monkeypatch, caplog):
	monkeypatch.setenv('HTTPS_PROXY', 'https://invalid.invalid')
	monkeypatch.setenv('GOOGLE_GEMINI_BASE_URL', 'https://invalid.invalid')
	received = []

	def handler(request):
		assert request.method == 'POST'
		assert str(request.url) == f'https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent'
		assert request.headers['x-goog-api-key'] == TEST_KEY and 'cookie' not in request.headers
		body = json.loads(request.content)
		assert set(body) == {'contents', 'systemInstruction', 'generationConfig'}
		assert body['systemInstruction']['parts'] == [{'text': language.INSTRUCTIONS}]
		assert body['generationConfig']['responseJsonSchema'] == Decision.model_json_schema()
		assert body['generationConfig']['responseMimeType'] == 'application/json'
		assert len(body['contents']) == 1 and body['contents'][0]['role'] == 'user'
		received.append(json.loads(body['contents'][0]['parts'][0]['text']))
		reply = response({'action': 'Tomorrow'})
		reply.headers['set-cookie'] = 'secret=never'
		return reply

	model = client(handler)
	assert await model.decide('first-canary', 'week') == 'tomorrow'
	assert await model.decide('두 번째', 'future-canary') == 'tomorrow'
	assert received == [{'question': 'first-canary', 'previous_view': 'week'}, {'question': '두 번째'}]
	assert 'canary' not in caplog.text and TEST_KEY not in caplog.text


async def test_application_shares_the_public_gemini_key_precedence(monkeypatch):
	monkeypatch.setenv('GEMINI_API_KEY', 'secondary-canary')
	monkeypatch.setenv('GOOGLE_API_KEY', TEST_KEY)
	seen = []

	def handler(request):
		seen.append(request.headers.get('x-goog-api-key'))
		return response({'action': 'Today'})

	for key in ('GOOGLE_API_KEY', 'GEMINI_API_KEY'):
		model = GeminiInterpreter(transport=httpx.MockTransport(handler))
		assert await model.decide('today', None) == 'today'
		monkeypatch.delenv(key)
	assert await GeminiInterpreter(transport=httpx.MockTransport(handler)).decide('today', None) is None
	assert seen == [TEST_KEY, 'secondary-canary']


@pytest.mark.parametrize(
	'answer',
	[
		{'action': 'VisitPage'},
		{'action': 'Week', 'text': 'canary'},
		None,
		'not a decision',
		{'action': 1},
		{'action': 'Next', 'functionCall': 'canary'},
	],
)
async def test_malformed_decisions_are_unavailable(answer):
	assert await client(lambda _: response(answer)).decide('My timetable', None) is None


@pytest.mark.parametrize(
	'invalid',
	[
		httpx.Response(200, json={'candidates': []}),
		httpx.Response(429, text='server-canary'),
		httpx.Response(307, headers={'location': 'https://invalid.invalid'}),
		httpx.Response(200, text='invalid'),
		response({'action': 'Week'}, 'MAX_TOKENS'),
		response({'action': 'Week'}, 'SAFETY'),
	],
)
async def test_provider_errors_do_not_retry_redirect_or_print_inputs(invalid, caplog):
	calls = []

	def handler(request):
		calls.append(str(request.url))
		return invalid

	assert await client(handler).decide('private-canary', None) is None
	assert len(calls) == 1 and 'canary' not in caplog.text and TEST_KEY not in caplog.text


async def test_unexpected_history_never_sent_to_gemini():
	model = client(lambda _: pytest.fail('sent an invalid request'))
	assert await model.structured([{'role': 'user', 'content': 'incomplete'}], Reading) is None
	assert await model.structured([{'role': 'system'}, {'role': 'assistant'}, {'role': 'user'}], Reading) is None


async def test_a_request_without_options_is_what_it_always_was_and_pictures_follow_the_text():
	sent = []

	def handler(request):
		sent.append(request.content)
		return response({'evidence': [], 'reply': '', 'result': 'Missing'})

	model = client(handler)
	messages = [{'role': 'system', 'content': '지시'}, {'role': 'user', 'content': '{"question":"질문"}'}]
	await infer(model, '지시', {'question': '질문'}, Reading)
	await model.structured(messages, Reading, pictures=[(b'\x89PNG', 'image/png')], tokens=4096)
	plain = {
		'systemInstruction': {'parts': [{'text': '지시'}]},
		'contents': [{'role': 'user', 'parts': [{'text': '{"question":"질문"}'}]}],
		'generationConfig': {
			'responseMimeType': 'application/json',
			'responseJsonSchema': Reading.model_json_schema(),
			'thinkingConfig': {'thinkingLevel': 'MINIMAL'},
			'maxOutputTokens': 1024,
		},
	}
	assert sent[0] == httpx.Request('POST', 'https://example.invalid', json=plain).content
	seen = json.loads(sent[1])
	assert seen['generationConfig']['maxOutputTokens'] == 4096
	assert seen['contents'][0]['parts'] == [
		{'text': '{"question":"질문"}'},
		{'inlineData': {'mimeType': 'image/png', 'data': 'iVBORw=='}, 'mediaResolution': {'level': 'MEDIA_RESOLUTION_HIGH'}},
	]


async def test_timeouts_and_cancellation_propagate_correctly(monkeypatch):
	started = asyncio.Event()

	async def handler(request):
		started.set()
		await asyncio.Event().wait()

	model = client(handler)
	task = asyncio.create_task(model.decide('student', None))
	await asyncio.wait_for(started.wait(), 2)
	task.cancel()
	with pytest.raises(asyncio.CancelledError):
		await task
	monkeypatch.setattr(private_gemini, 'TURN_SECONDS', 0.02)
	assert await model.decide('student', None) is None


async def test_selection_then_exactly_one_draft_and_one_check_over_approved_rows():
	requests = []
	replies = iter(
		[
			{'source': 'credit_audit', 'related': []},
			{'evidence': [1], 'result': 'Direct', 'reply': 'You still need 9 credits.'},
			{'result': 'Supported'},
		]
	)

	def handler(request):
		data = json.loads(request.content)
		requests.append(json.loads(data['contents'][0]['parts'][0]['text']))
		return response(next(replies))

	model = client(handler)
	q = 'How many credits do I still need?'
	rows = [Row('credit_audit', '전체 부족학점 · 9', 'portal'), Row('credit_audit', '전공 부족학점 · 4', 'portal')]
	assert (await select(model, q)).source == 'credit_audit'
	result = await analyze(model, q, rows, 'English')
	assert result['evidence'] == [rows[0].display()]
	assert len(requests) == 3 and 'rows' not in requests[0]
	assert requests[1]['rows'] == requests[2]['rows'] == {'1': rows[0].text, '2': rows[1].text}
	assert requests[2]['cited'] == [1] and requests[2]['answer'] == result['answer']


@pytest.mark.parametrize('threshold,cap', [(0.00001, 60), (10, 1)])
async def test_synthetic_evaluator_limits_and_metering_include_thinking(threshold, cap):
	calls = []

	def handler(request):
		calls.append(request.url)
		return response({'action': 'Week'})

	model = MeteredGemini(threshold_usd=threshold, max_requests=cap, api_key=TEST_KEY, transport=httpx.MockTransport(handler))
	assert await model.decide('Schedule?', None) == 'week'
	with pytest.raises(EvaluationStopped, match='limit'):
		await model.decide('Schedule?', None)
	assert model.report()['cloud_calls'] == len(calls) == 1
	assert model.cost == estimate_cost({'input': 250, 'output': 50, 'cache_read': 25})


async def test_evaluation_never_continues_after_missing_usage():
	reply = response({'action': 'Week'}).json()
	del reply['usageMetadata']
	model = MeteredGemini(
		threshold_usd=1,
		max_requests=5,
		api_key=TEST_KEY,
		transport=httpx.MockTransport(lambda _: httpx.Response(200, json=reply)),
	)
	for _ in range(2):
		with pytest.raises(EvaluationStopped, match='unpriced'):
			await model.decide('Schedule?', None)
	assert model.calls == 1
