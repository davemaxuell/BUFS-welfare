"""Shared Gemini configuration for public research, student records and notices."""

from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / 'browser-use' / '.env')

MODEL = 'gemini-helium'
# USD per 1M tokens, Gemini API pricing page as of 2026-12-19; browser-use has no price table for this model
PRICE_PER_M = {'input': 1.50, 'cache_read': 0.075, 'output': 7.50}


def estimate_cost(usage: dict) -> float:
	uncached = usage.get('input', 0) - usage.get('cache_read', 0)
	return (
		uncached * PRICE_PER_M['input']
		+ usage.get('cache_read', 0) * PRICE_PER_M['cache_read']
		+ usage.get('output', 0) * PRICE_PER_M['output']
	) / 1_000_000
