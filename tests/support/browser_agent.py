"""The browser agent's own Chrome for tests, away from any real settings."""

from collections.abc import Callable
from uuid import uuid4

import pytest
from browser_use import Browser, Tools
from browser_use.browser.local import find_binary

from app.research import run as research_run
from app.research.search import public_search


def plain_action(tools: Tools, name: str) -> Callable:
	tool = next(t for t in tools.functions if t.name == name)
	assert not tool.takes_ctx
	return tool.function


@pytest.fixture
def local_chrome(tmp_path, monkeypatch):
	try:
		find_binary()
	except RuntimeError as exc:
		pytest.skip(str(exc))
	for key in ('BH_CONFIG_DIR', 'BROWSER_USE_CONFIG_DIR'):
		monkeypatch.setenv(key, str(tmp_path / 'local'))
	monkeypatch.setenv('BH_AUTH_PATH', str(tmp_path / 'no-auth.json'))
	monkeypatch.setenv('BROWSER_USE_AUTO_LOGIN', '0')
	monkeypatch.setenv('ANONYMIZED_TELEMETRY', 'false')
	monkeypatch.setenv('BH_TAB_MARKER', '0')
	monkeypatch.setenv('BU_NAME', f'bufs-test-{uuid4().hex[:8]}')
	monkeypatch.delenv('PYTHONPATH', raising=False)
	monkeypatch.setattr(public_search, 'credentials', lambda: None)

	# Exercise the production browser configuration, including its window visibility.
	def background(engine, **options):
		assert options.get('headless') is True
		return Browser(engine, **options)

	monkeypatch.setattr(research_run, 'Browser', background)
	# These local sites are private addresses, which only the browser agent may open.
	monkeypatch.setattr(research_run, '_research', research_run._browse)
