"""A hosted trial can ask for a shared password before anything reaches the app."""

import sys

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app import main
from app.main import build_app

ORIGIN = 'https://trial.example.edu'
LOGIN = ('tester', 'only-a-made-up-password')


@pytest.fixture
def trial(tmp_path):
	app = build_app(public_origin=ORIGIN, sample_records=True, staging_password=LOGIN[1], database=tmp_path / 'trial.sqlite3')
	app.state.keepers = ()
	with TestClient(app, base_url=ORIGIN) as client:
		yield client


def test_only_the_probe_is_open_without_the_trial_password(trial):
	for host in ('trial.example.edu', 'healthcheck.railway.app'):
		response = trial.get('/healthz', headers={'host': host})
		assert response.text == 'ok' and 'set-cookie' not in response.headers
	assert trial.get('/healthz', headers={'host': 'wrong.example.edu'}).status_code == 400
	for path in ('/', '/static/index.html', '/api/conversations', '/api/profile', '/api/calendar', '/healthz/'):
		response = trial.get(path)
		assert response.status_code == 401
		assert response.headers['www-authenticate'].startswith('Basic ')
		assert response.headers['cache-control'] == 'no-store'
		assert 'set-cookie' not in response.headers
	for path in ('/api/portal', '/api/messages'):
		assert trial.post(path, json={}, headers={'origin': ORIGIN}).status_code == 401
	with pytest.raises(WebSocketDisconnect) as denied, trial.websocket_connect('wss://trial.example.edu/api/portal/display'):
		pytest.fail('A connection opened without the staging password.')
	assert denied.value.code == 1008


def test_a_tester_still_needs_their_own_cookie_and_the_correct_origin(trial):
	assert trial.get('/', auth=('tester', 'wrong')).status_code == 401
	assert trial.get('/', auth=('other', LOGIN[1])).status_code == 401
	assert trial.get('/', headers={'authorization': 'Basic ???'}).status_code == 401
	assert trial.get('/api/profile', auth=LOGIN).status_code == 401
	assert 'Secure' in trial.get('/', auth=LOGIN).headers['set-cookie']
	assert trial.get('/api/conversations', auth=LOGIN).json() == []
	assert trial.get('/api/conversations').status_code == 401
	assert trial.patch('/api/profile', auth=LOGIN, json={}).status_code == 403
	assert trial.get('/', auth=LOGIN, headers={'host': 'healthcheck.railway.app'}).status_code == 400


def test_staging_password_requires_a_hosted_origin_and_cannot_be_blank(tmp_path):
	with pytest.raises(ValueError):
		build_app(staging_password=LOGIN[1], database=tmp_path / 'local.sqlite3')
	with pytest.raises(ValueError):
		build_app(public_origin=ORIGIN, staging_password='', database=tmp_path / 'trial.sqlite3')


def test_configured_trial_login_replaces_the_default_username(tmp_path, monkeypatch):
	login = ('reviewer', 'fictional-%-value@only')
	monkeypatch.setenv('BUFS_STAGING_USERNAME', login[0])
	monkeypatch.setenv('BUFS_STAGING_PASSWORD', login[1])
	monkeypatch.setattr(sys, 'argv', ['app.main', '--public-origin', ORIGIN, '--sample-records'])
	servers = []
	monkeypatch.setattr(main.uvicorn, 'run', lambda app, **options: servers.append(app))
	main.main()
	(app,) = servers
	app.state.database = tmp_path / 'configured.sqlite3'
	app.state.keepers = ()
	with TestClient(app, base_url=ORIGIN) as client:
		assert client.get('/', auth=login).status_code == 200
		assert client.get('/', auth=('tester', login[1])).status_code == 401
		assert client.get('/', auth=(login[0], 'wrong')).status_code == 401
		assert client.get('/healthz').text == 'ok'


@pytest.mark.parametrize('username', ['', '   ', 'trial:user', 'trial\n', '사용자'])
def test_invalid_trial_username_stops_startup(username):
	with pytest.raises(ValueError):
		build_app(public_origin=ORIGIN, staging_username=username, staging_password=LOGIN[1])


def test_a_configured_trial_username_alone_cannot_leave_the_site_open():
	with pytest.raises(ValueError):
		build_app(public_origin=ORIGIN, staging_username='reviewer')
