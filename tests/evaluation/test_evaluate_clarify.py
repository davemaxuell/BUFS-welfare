"""The measurement of the question for a missing detail, with a made-up model. Nothing is paid."""

import json
from collections import Counter

import pytest
from browser_use import ChatGoogle
from pydantic_ai.models.function import FunctionModel

from app.core.ai.model import estimate_cost
from evaluation import clarify, search
from tests.support.research import SHUTTLE, approved, reply

ONE_REPLY = estimate_cost({'input': 100, 'cache_read': 5, 'output': 30})
ASKING = json.loads(approved(SHUTTLE))
ASKING['goal'].update(unknowns=['Route'], clarification={'question': 'Which route?', 'choices': ['Campus', 'Station']})


@pytest.fixture
def model(monkeypatch):
	"""A model that gives these replies one after the other, and the prompts that it got."""
	replies, prompts = [], []

	async def respond(messages, info):
		prompts.append(json.loads(messages[0].parts[0].content))
		return reply(replies.pop(0))

	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda self: FunctionModel(respond))
	return replies, prompts


def test_the_cases_are_different_and_the_student_dataset_has_the_saved_ones():
	messages, dialogs = clarify.load()
	assert Counter(message.group for message in messages) == {'unclear': 6, 'clear': 6, 'saved': 14}
	assert len({message.text for message in messages}) == len(messages)
	assert [dialog.reply is None for dialog in dialogs] == [True, True, False, False]


@pytest.mark.asyncio
async def test_it_tells_a_question_from_a_search_without_searching(model):
	replies, prompts = model
	replies += [json.dumps(ASKING), approved(SHUTTLE)]
	messages = clarify.load()[0]
	cases = [messages[0], next(message for message in messages if message.history)]
	report = await clarify.measure(cases, clarify.first_step, threshold_usd=1, max_requests=9)
	asked, searched = report['cases']
	assert asked['asked'] and asked['question'] == 'Which route?' and asked['choices'] == ['Campus', 'Station']
	assert not searched['asked'] and searched['goal']['checks'] == SHUTTLE.checks
	assert [prompt['history'] for prompt in prompts] == [[], cases[1].history]
	assert report['stopped'] is None and report['estimated_usd'] == pytest.approx(2 * ONE_REPLY, abs=1e-5)


@pytest.mark.asyncio
@pytest.mark.parametrize('limits, stopped', [({'threshold_usd': ONE_REPLY}, 'cost'), ({'max_requests': 1}, 'requests')])
async def test_it_asks_nothing_more_at_a_limit_and_keeps_what_it_has(model, limits, stopped):
	replies, prompts = model
	replies += [approved(SHUTTLE)] * 3
	report = await clarify.measure(clarify.load()[0][:3], clarify.first_step, **{'threshold_usd': 1, 'max_requests': 9} | limits)
	assert len(prompts) == len(report['cases']) == 1 and report['stopped'] == stopped


@pytest.mark.asyncio
async def test_a_dialog_goes_on_as_the_chat_would(monkeypatch):
	notice = {'key': 'www.notice_aca:1178', 'title': 'Leave', 'url': 'https://example.org/1178', 'board': 'Academic'}
	asked = []

	async def background(key):
		return notice

	async def evaluate(name, *, question, **options):
		asked.append(question)
		return {'result': {'cost_usd': 0.1}}

	monkeypatch.setattr(clarify.notices, 'background', background)
	monkeypatch.setattr(search, 'evaluate', evaluate)
	dialogs = clarify.load()[1]
	await clarify.measure(dialogs, clarify.whole_answer, threshold_usd=1, max_requests=9)
	assert [question.skipped for question in asked] == [True, True, False, False]
	assert [question.text for question in asked] == [dialog.reply or dialog.text for dialog in dialogs]
	assert [question.history[-1]['suggested_replies'] for question in asked] == [dialog.choices for dialog in dialogs]
	assert [question.notices for question in asked] == [(), (), (), (notice,)]


def test_nothing_is_sent_without_the_word_live(monkeypatch, capsys):
	monkeypatch.setattr(clarify, 'measure', lambda *_, **__: pytest.fail('It asked a model.'))
	clarify.main(['messages', '--group', 'unclear', '--threshold-usd', '1', '--max-requests', '9'])
	assert len(json.loads(capsys.readouterr().out)['cases']) == 6
