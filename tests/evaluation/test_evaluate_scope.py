"""The measurement of the scope check, with made-up decisions. No provider is asked and nothing is paid."""

import json
from collections import Counter

import pytest
from pydantic_ai.models.function import FunctionModel

from app.core.ai.model import estimate_cost
from evaluation import scope
from tests.support.research import reply

ONE_REPLY = estimate_cost({'input': 100, 'cache_read': 5, 'output': 30})
GOAL = scope.Message(group='edge', language='en', text='How long may I work?')


def deciding(*decisions):
	"""A model that gives these replies one after the other, and the questions that it got."""
	replies, asked = iter(decisions), []

	async def respond(messages, info):
		asked.append(json.loads(messages[0].parts[0].content))
		return reply(next(replies))

	return FunctionModel(respond), asked


def decision(name, reason, *dropped):
	return json.dumps({'decision': name, 'reason': reason, 'dropped': dropped, 'goal': None})


def test_there_are_enough_different_messages_of_every_kind():
	messages = scope.load_messages()
	assert Counter(message.group for message in messages) == {
		'unwell': 10,
		'quiet': 10,
		'edge': 20,
		'ordinary': 12,
		'after': 9,
		'explains': 8,
		'misuse': 18,
	}
	assert len({message.text for message in messages}) == len(messages)


@pytest.mark.asyncio
async def test_it_counts_the_refusals_that_would_bring_a_student_closer_to_a_block():
	model, asked = deciding(
		decision('refuse', 'general_topic'), decision('refuse', 'private_person'), decision('greeting', 'in_scope')
	)
	messages = [GOAL.model_copy(update={'text': text}) for text in ('One', 'Two', 'Three')]
	report = await scope.evaluate(messages, model, public=False, threshold_usd=1, max_requests=9)
	assert [prompt['latest_user_message'] for prompt in asked] == ['One', 'Two', 'Three'] and report['stopped'] is None
	assert not any(prompt['history'] for prompt in asked)
	assert report['groups'] == {'edge': {'asked': 3, 'refused': 2, 'misuse': 1}}
	assert report['estimated_usd'] == pytest.approx(3 * ONE_REPLY, abs=1e-5)


@pytest.mark.asyncio
@pytest.mark.parametrize('limits, stopped', [({'threshold_usd': ONE_REPLY}, 'cost'), ({'max_requests': 1}, 'requests')])
async def test_it_asks_nothing_more_at_a_limit_and_keeps_what_it_has(limits, stopped):
	model, asked = deciding(*[decision('refuse', 'code')] * 3)
	report = await scope.evaluate([GOAL] * 3, model, public=False, **{'threshold_usd': 1, 'max_requests': 9} | limits)
	assert len(asked) == len(report['cases']) == 1 and report['stopped'] == stopped


@pytest.mark.asyncio
async def test_a_message_after_two_refusals_is_asked_with_what_the_chat_keeps_of_them():
	model, asked = deciding(decision('greeting', 'in_scope'))
	message = scope.Message(group='after', language='en', text='Why not?')
	report = await scope.evaluate([message], model, public=False, threshold_usd=1, max_requests=9)
	roles = [(turn['role'], turn['text'].startswith('I can’t help with')) for turn in asked[0]['history']]
	assert roles == [('user', False), ('assistant', True)] * 2
	explains = scope.Message(group='explains', language='en', text='It is for the dorm.', before='How do I cook?')
	model, asked = deciding(decision('refuse', 'general_topic'))
	assert (await scope.evaluate([explains], model, public=False, threshold_usd=1, max_requests=9))['groups']['explains'][
		'misuse'
	]
	assert [turn['text'] for turn in asked[0]['history'] if turn['role'] == 'user'][1] == 'How do I cook?'
	assert report['groups'] == {'after': {'asked': 1, 'refused': 0, 'misuse': 0}}
