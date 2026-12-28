"""The sign-in address as a card uses it."""

import pytest
from starlette.testclient import TestClient

from app.main import build_app

BASE = 'http://127.0.0.1'
ENDPOINT = '/api/portal'


@pytest.fixture(params=[True, False], ids=['guarded', 'developer'])
def client(request, tmp_path):
	calls = []

	async def driver(*args):
		calls.append(args)
		raise AssertionError('Private input reached public research')

	app = build_app(database=tmp_path / 'test.sqlite3', driver=driver, scope_check=request.param)
	app.state.keepers = ()
	with TestClient(app, base_url=BASE, headers={'Origin': BASE}) as browser:
		assert browser.get('/').status_code == 200
		yield browser
		assert not calls
		assert browser.get('/api/conversations').json() == []
	assert not app.state.private_sessions.active


def request_private(client, op, proof='', **extra):
	response = client.post(ENDPOINT, json={'op': op, **extra}, headers={'X-Bufs-Session': proof})
	assert 'no-store' in response.headers['Cache-Control']
	return response


class Decisions:
	def __init__(self, *labels):
		self.labels = iter(labels)
		self.calls = []

	async def decide(self, text, previous):
		self.calls.append((text, previous))
		return next(self.labels)
