"""Count every public notice attempt at its own price, with a fake provider."""

from datetime import date

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import RequestUsage

from app.core.ai import usage
from app.core.ai.model import FLASH, estimate_cost
from app.features.notices import _judge
from app.features.notices._sources import BOARDS, Listed


@pytest.mark.asyncio
async def test_screen_retries_on_the_public_model_and_accounts_for_the_change_of_price(monkeypatch):
	today = date(2026, 12, 30)
	post = BOARDS[0].post(Listed('7', '학사 일정', today, False))
	prices = iter(['deepseek-peak', 'deepseek-off-peak'])
	replies = iter(['{}', '{"keys":["unknown","' + post.key + '"]}'])

	async def respond(messages, info):
		assert info.model_request_parameters.output_object.name == 'Shortlist'
		return ModelResponse(parts=[TextPart(next(replies))], usage=RequestUsage(input_tokens=300, output_tokens=50))

	monkeypatch.setattr(usage, 'price_band', lambda name: next(prices))
	monkeypatch.setattr(_judge, 'public_model', lambda: FunctionModel(respond, model_name=FLASH))
	judge = _judge.Judge()
	assert await judge.screen([post], [], today, 3) == [post.key]
	assert judge.cost_usd == pytest.approx(1.5 * estimate_cost({'input': 300, 'output': 50}, 'deepseek-peak'))
