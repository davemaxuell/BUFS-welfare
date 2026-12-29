"""Questions to Gemini about private text. Stateless and structured, with no access to a browser or a chat."""

import asyncio
import base64
import json
import os
from collections.abc import Sequence
from typing import TypeVar

import httpx
from pydantic import BaseModel, ConfigDict

from app.core.spending import payer

TURN_SECONDS = 30


class Choice(BaseModel):
	model_config = ConfigDict(extra='forbid')


Output = TypeVar('Output', bound=BaseModel)


async def infer(model, instructions: str, data: dict, schema: type[Output], **options) -> Output | None:
	"""options go to the model as they are, such as pictures or a larger reply. Without them the request is what it always was."""
	if not hasattr(model, 'structured'):
		return None
	messages = [
		{'role': 'system', 'content': instructions},
		{'role': 'user', 'content': json.dumps(data, ensure_ascii=False, separators=(',', ':'))},
	]
	return await model.structured(messages, schema, **options)


def _picture(picture: tuple[bytes, str]) -> dict:
	data, kind = picture
	# Small print in a class file is lost at the default resolution.
	return {
		'inlineData': {'mimeType': kind, 'data': base64.b64encode(data).decode('ascii')},
		'mediaResolution': {'level': 'MEDIA_RESOLUTION_HIGH'},
	}


class PrivateGemini:
	"""One text-only Google request per decision. No tools, prior chat, redirects or automatic retries."""

	def __init__(self, *, api_key: str | None = None, transport: httpx.AsyncBaseTransport | None = None):
		from .model import MODEL

		self.url = f'https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent'
		self._key = (os.getenv('GOOGLE_API_KEY') or os.getenv('GEMINI_API_KEY')) if api_key is None else api_key
		self._transport = transport

	async def generate(self, body: dict) -> dict:
		from .model import estimate_cost

		student = payer()
		try:
			# A fresh client avoids sharing cookies, connection state or proxy configuration across students.
			async with httpx.AsyncClient(
				trust_env=False, follow_redirects=False, transport=self._transport, timeout=TURN_SECONDS
			) as client:
				response = await client.post(self.url, headers={'x-goog-api-key': self._key}, json=body)
				response.raise_for_status()
				result = response.json()
		except (asyncio.CancelledError, httpx.ReadTimeout):
			if student:
				student.cut_off()
			raise
		if student and (usage := result.get('usageMetadata')):
			asked = usage.get('promptTokenCount', 0)
			student.pay(
				estimate_cost(
					{
						'input': asked,
						'cache_read': usage.get('cachedContentTokenCount', 0),
						# The rest is the reply and the thinking before it.
						'output': usage.get('totalTokenCount', asked) - asked,
					}
				)
			)
		return result

	async def structured(
		self,
		messages: list[dict[str, str]],
		schema: type[Output],
		*,
		pictures: Sequence[tuple[bytes, str]] = (),
		tokens: int = 1024,
	) -> Output | None:
		"""pictures are (bytes, media type), sent as they are after the text. tokens caps the reply."""
		if not self._key or [m.get('role') for m in messages] != ['system', 'user']:
			return None
		if (student := payer()) and student.must_stop():
			return None
		try:
			body = {
				'systemInstruction': {'parts': [{'text': messages[0]['content']}]},
				'contents': [{'role': 'user', 'parts': [{'text': messages[1]['content']}, *map(_picture, pictures)]}],
				'generationConfig': {
					'responseMimeType': 'application/json',
					'responseJsonSchema': schema.model_json_schema(),
					'thinkingConfig': {'thinkingLevel': 'MINIMAL'},
					'maxOutputTokens': tokens,
				},
			}
			async with asyncio.timeout(TURN_SECONDS):
				result = await self.generate(body)
			(candidate,) = result['candidates']
			if candidate.get('finishReason') != 'STOP':
				return None
			parts = candidate['content']['parts']
			text = ''.join(part['text'] for part in parts if not part.get('thought'))
			return schema.model_validate_json(text, strict=True)
		except (httpx.HTTPError, TimeoutError, OSError, KeyError, ValueError, TypeError, AttributeError):
			# Never echo a provider error, response or model input into a log or the chat.
			return None
