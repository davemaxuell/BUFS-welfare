"""Choose a client for a public or private job and price each request in its own time band."""

import os
from datetime import datetime
from typing import TYPE_CHECKING, Literal

from dotenv import load_dotenv

from app import config
from app.core.clock import KST, seoul_now

if TYPE_CHECKING:
	from pydantic_ai.models import Model

load_dotenv(config.KEYS)
# Without this, the package browser-use tells its makers after every run of its agent which pages it opened and what it found.
os.environ.setdefault('ANONYMIZED_TELEMETRY', 'false')

MODEL = 'gemini-helium'
FLASH = 'deepseek-flash'
# USD per 1M tokens, Gemini API pricing page as of 2026-12-19; browser-use has no price table for this model
PRICE_PER_M = {'input': 1.50, 'cache_read': 0.075, 'output': 7.50}
Band = Literal['gemini-helium', 'deepseek-peak', 'deepseek-off-peak']
PRICES = {
	MODEL: PRICE_PER_M,
	'deepseek-peak': {'input': 0.30, 'cache_read': 0.006, 'output': 1.20},
	'deepseek-off-peak': {'input': 0.15, 'cache_read': 0.003, 'output': 0.60},
}

# Published State Council breaks (month/day). The two peak windows fall on the same date in China and Korea.
HOLIDAYS = {
	2026: ((101, 103), (215, 223), (404, 406), (501, 505), (619, 621), (925, 927), (1001, 1007)),
	2027: ((101, 103), (205, 213), (403, 405), (501, 505), (609, 609), (915, 915), (1001, 1007)),
}


def price_band(model_name: str, at: datetime | None = None) -> Band:
	if model_name != FLASH:
		return 'gemini-helium'
	now = (at or seoul_now()).astimezone(KST)
	day = 100 * now.month + now.day
	peak = now.weekday() < 5 and (10 <= now.hour < 13 or 15 <= now.hour < 19)
	if peak and not any(start <= day <= end for start, end in HOLIDAYS.get(now.year, ())):
		return 'deepseek-peak'
	return 'deepseek-off-peak'


def deepseek_enabled() -> bool:
	return bool(os.getenv('DEEPSEEK_API_KEY', '').strip())


def lead_effort() -> Literal['high', 'max']:
	return 'max' if os.getenv('BUFS_DEEPSEEK_LEAD_EFFORT') == 'max' else 'high'


def research_route() -> str:
	"""Keep evaluations with different providers or lead effort in separate batches."""
	return f'{FLASH}-{lead_effort()}+{MODEL}' if deepseek_enabled() else MODEL


def chat_model() -> 'Model':
	"""Personal requests and the fallback always use the Google client."""
	from browser_use import ChatGoogle

	return ChatGoogle(MODEL).pydantic_model()


def public_model(*, effort: Literal['none', 'low', 'high'] = 'low') -> 'Model':
	"""Call only after separating public input from student context."""
	if not deepseek_enabled():
		return chat_model()
	from pydantic_ai.models.openai import OpenAIResponsesModel, OpenAIResponsesModelSettings
	from pydantic_ai.providers.deepseek import DeepSeekProvider

	return OpenAIResponsesModel(
		FLASH,
		provider=DeepSeekProvider(api_key=os.environ['DEEPSEEK_API_KEY'].strip()),
		settings=OpenAIResponsesModelSettings(openai_reasoning_effort=effort, openai_store=False, max_retries=0),
	)


def estimate_cost(usage: dict, band: Band = 'gemini-helium') -> float:
	prices = PRICES[band]
	uncached = usage.get('input', 0) - usage.get('cache_read', 0)
	return (
		uncached * prices['input'] + usage.get('cache_read', 0) * prices['cache_read'] + usage.get('output', 0) * prices['output']
	) / 1_000_000
