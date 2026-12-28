from app import config


def test_a_name_comes_from_the_environment_or_else_from_the_key_file(tmp_path, monkeypatch):
	(tmp_path / '.env').write_text('NOTICES_HOME=from the file\n', encoding='utf-8')
	monkeypatch.setattr(config, 'KEYS', tmp_path / '.env')
	monkeypatch.delenv('NOTICES_HOME', raising=False)
	assert config.env('NOTICES_HOME') == 'from the file'
	monkeypatch.setenv('NOTICES_HOME', 'from the environment')
	assert config.env('NOTICES_HOME') == 'from the environment'
	assert config.env('NO_SUCH_NAME') is None
