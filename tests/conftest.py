"""Every automated test runs without a key, a paid request or the saved data of the app."""

import os
import tempfile

# The app reads these while it loads, so they come before every import of it.
os.environ |= {
	'GOOGLE_API_KEY': 'offline-test',
	'GEMINI_API_KEY': 'offline-test',
	'DEEPSEEK_API_KEY': '',
	'BUFS_MENU_PLAN': '',
	'TAVILY_API_KEY': '',
	'SEARXNG_URL': '',
	'GOOGLE_CLIENT_ID': '',
	'GOOGLE_CLIENT_SECRET': '',
	'ANONYMIZED_TELEMETRY': 'false',
	'CALENDAR_HOME': os.path.join(tempfile.gettempdir(), 'bufs-tests-have-no-calendar'),
	'NOTICES_HOME': os.path.join(tempfile.gettempdir(), 'bufs-tests-have-no-notices'),
}

import httpx
import pytest
from pydantic_ai import models

pytest.register_assert_rewrite('tests.support')

from app import config

config.KEYS = config.ROOT / 'tests' / 'no-provider-keys.env'

from app.core.ai.private_gemini import PrivateGemini
from tests.support.chrome import chrome, fresh_chrome  # noqa: F401  (fixtures)

models.ALLOW_MODEL_REQUESTS = False  # opening the page with a saved profile asks Gemini which notices fit it


@pytest.fixture(autouse=True)
def offline_portal_inference(monkeypatch):
	generate = PrivateGemini.generate

	async def checked(model, body):
		if not isinstance(model._transport, httpx.MockTransport):
			pytest.fail('Use a fake interpreter or httpx.MockTransport in an automated portal test.')
		return await generate(model, body)

	monkeypatch.setattr(PrivateGemini, 'generate', checked)
