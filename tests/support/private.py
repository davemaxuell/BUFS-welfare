"""The sign-in address as a card uses it."""

from hashlib import sha256

import pytest
from starlette.testclient import TestClient

from app.core.spending import DailyLimits
from app.core.web_policy import COOKIE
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


def use_up(client):
	"""From now on this student has spent the amount of the day."""
	day = client.app.state.spending
	day.limits = DailyLimits(student=1)
	client.portal.call(day.add, sha256(client.cookies[COOKIE].encode()).hexdigest(), 1.0)


def block(client):
	"""From now on this student can ask nothing new, because of three refusals."""
	misuse, student = client.app.state.misuse, sha256(client.cookies[COOKIE].encode()).hexdigest()
	for number in (1, 2, 3):
		client.portal.call(misuse.refused, student, misuse.clock(), 'code')
		client.portal.call(misuse.warned, student, number)


def refused(response, whose='student'):
	return (response.status_code, response.json()) == (429, {'error': 'limit', 'limit': whose})


class Decisions:
	def __init__(self, *labels):
		self.labels = iter(labels)
		self.calls = []

	async def decide(self, text, previous):
		self.calls.append((text, previous))
		return next(self.labels)
