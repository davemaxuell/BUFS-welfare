"""Automated portal tests can use an in-memory Gemini transport, never a paid request. No test sees the saved calendar."""

import os
import tempfile

import httpx
import pytest
from pydantic_ai import models

from student_portal.language import GeminiInterpreter

os.environ['CALENDAR_HOME'] = os.path.join(
	tempfile.gettempdir(), 'bufs-tests-have-no-calendar'
)  # read when academic_calendar loads

models.ALLOW_MODEL_REQUESTS = False  # opening the page with a saved profile asks Gemini which notices fit it


@pytest.fixture(autouse=True)
def offline_portal_inference(monkeypatch):
	generate = GeminiInterpreter.generate

	async def checked(model, body):
		if not isinstance(model._transport, httpx.MockTransport):
			pytest.fail('Use a fake interpreter or httpx.MockTransport in an automated portal test.')
		return await generate(model, body)

	monkeypatch.setattr(GeminiInterpreter, 'generate', checked)
