"""Which AI model the app asks, what it costs, and the object that public questions and notices go through."""

import os
from typing import TYPE_CHECKING

from dotenv import load_dotenv

from app import config

if TYPE_CHECKING:
	from pydantic_ai.models import Model

load_dotenv(config.KEYS)
# Without this, the package browser-use tells its makers after every run of its agent which pages it opened and what it found.
os.environ.setdefault('ANONYMIZED_TELEMETRY', 'false')

MODEL = 'gemini-helium'
# USD per 1M tokens, Gemini API pricing page as of 2026-12-19; browser-use has no price table for this model
PRICE_PER_M = {'input': 1.50, 'cache_read': 0.075, 'output': 7.50}


def chat_model() -> 'Model':
	"""The model as pydantic-ai takes it. private_gemini.py asks the same model about a student's own records."""
	from browser_use import ChatGoogle

	return ChatGoogle(MODEL).pydantic_model()


def estimate_cost(usage: dict) -> float:
	uncached = usage.get('input', 0) - usage.get('cache_read', 0)
	return (
		uncached * PRICE_PER_M['input']
		+ usage.get('cache_read', 0) * PRICE_PER_M['cache_read']
		+ usage.get('output', 0) * PRICE_PER_M['output']
	) / 1_000_000
