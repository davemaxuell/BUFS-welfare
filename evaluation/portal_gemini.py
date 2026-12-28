"""Metered Gemini evaluations over bundled fictional inputs. Never opt into spending by default."""

import argparse
import math

from app.core.ai.model import MODEL, estimate_cost
from app.features.timetable.language import GeminiInterpreter


class EvaluationStopped(Exception):
	pass


class MeteredGemini(GeminiInterpreter):
	def __init__(self, *, threshold_usd: float, max_requests: int, **kwargs):
		if not math.isfinite(threshold_usd) or threshold_usd <= 0 or type(max_requests) is not int or max_requests < 1:
			raise ValueError('Set positive, finite spending and request limits.')
		super().__init__(**kwargs)
		if not self._key:
			raise ValueError('Configure a Gemini API key before running the evaluation.')
		self.threshold = threshold_usd
		self.max_requests = max_requests
		self.calls = 0
		self.cost = 0.0
		self.stop_reason = ''
		self.usage = {'input': 0, 'output': 0, 'cache_read': 0}

	def report(self):
		return {
			'model': MODEL,
			'cloud_calls': self.calls,
			'usage': dict(self.usage),
			'estimated_usd': round(self.cost, 8),
			'threshold_usd': self.threshold,
			'max_requests': self.max_requests,
			'stopped': self.stop_reason or None,
		}

	def stop(self, reason):
		self.stop_reason = reason
		raise EvaluationStopped(reason)

	async def generate(self, body):
		# Evaluators are sequential. No request can follow an unpriced or failed response.
		if self.stop_reason:
			self.stop(self.stop_reason)
		if self.calls >= self.max_requests or self.cost >= self.threshold:
			self.stop('limit')
		self.calls += 1
		self.stop_reason = 'unpriced'
		try:
			result = await super().generate(body)
			usage = result['usageMetadata']
			prompt = usage['promptTokenCount']
			cached = usage.get('cachedContentTokenCount', 0)
			total = usage['totalTokenCount']
			if not all(type(n) is int for n in (prompt, cached, total)) or not 0 <= cached <= prompt < total:
				self.stop('unpriced')
			self.usage['input'] += prompt
			self.usage['cache_read'] += cached
			self.usage['output'] += total - prompt  # Includes reasoning tokens.
			self.cost = estimate_cost(self.usage)
		except Exception:
			self.stop('unpriced')
		self.stop_reason = ''
		return result

	async def structured(self, messages, schema):
		result = await super().structured(messages, schema)
		if result is None:
			self.stop(self.stop_reason or 'invalid_response')
		return result


def spending_options(parser: argparse.ArgumentParser):
	parser.add_argument(
		'--threshold-usd', type=float, required=True, help='Paid Gemini spending threshold, checked between calls.'
	)
	parser.add_argument('--max-requests', type=int, required=True, help='Hard limit on the number of paid requests.')


def evaluator(parser, args, model_type=MeteredGemini):
	try:
		return model_type(threshold_usd=args.threshold_usd, max_requests=args.max_requests)
	except ValueError as error:
		parser.error(str(error))
