"""Readiness must not give a second hostname access to students' pages or records."""

import pytest
from starlette.testclient import TestClient

from app.main import build_app

PROBE = 'healthcheck.railway.app'


@pytest.fixture
def hosted(tmp_path):
	origin = 'https://assistant.example.edu'
	app = build_app(public_origin=origin, portal_demo=True, database=tmp_path / 'staging.sqlite3')
	app.state.keepers = ()
	with TestClient(app, base_url=origin) as client:
		yield client


@pytest.mark.parametrize('host', ['assistant.example.edu', PROBE, f'{PROBE}:8080'])
def test_health_is_cookie_free_and_contains_no_student_data(hosted, host):
	response = hosted.get('/healthz', headers={'host': host})
	assert response.status_code == 200
	assert response.text == 'ok'
	assert response.headers['cache-control'] == 'no-store'
	assert 'set-cookie' not in response.headers


def test_only_a_read_of_health_accepts_the_platform_host(hosted):
	for path in ('/', '/healthz/', '/api/conversations', '/static/index.html'):
		assert hosted.get(path, headers={'host': PROBE}).status_code == 400
	assert hosted.post('/healthz', headers={'host': PROBE}).status_code == 400
	assert hosted.get('/healthz', headers={'host': PROBE + '.example.org'}).status_code == 400


def test_a_local_server_keeps_its_own_hosts(tmp_path):
	app = build_app(database=tmp_path / 'local.sqlite3')
	app.state.keepers = ()
	with TestClient(app, base_url='http://localhost') as client:
		assert client.get('/healthz', headers={'host': PROBE}).status_code == 400
