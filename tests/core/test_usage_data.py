"""The package browser-use tells its makers nothing about the runs of the app unless the owner allows it."""

import runpy

import pytest
from browser_use.config import CONFIG

from app import config
from app.core.ai import model


@pytest.mark.parametrize(
	'line, sent',
	[('', False), ('ANONYMIZED_TELEMETRY=false', False), ('ANONYMIZED_TELEMETRY=true', True)],
	ids=['nothing chosen', 'refused', 'allowed'],
)
def test_usage_data_is_sent_only_if_the_owner_allows_it(tmp_path, monkeypatch, line, sent):
	(tmp_path / '.env').write_text(line, encoding='utf-8')
	monkeypatch.setattr(config, 'KEYS', tmp_path / '.env')
	monkeypatch.delenv('ANONYMIZED_TELEMETRY')
	runpy.run_path(model.__file__)  # as at the start of the server
	assert CONFIG.ANONYMIZED_TELEMETRY is sent
