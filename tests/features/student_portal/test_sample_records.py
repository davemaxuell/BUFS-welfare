"""A hosted trial needs no private browser or student login, even after a second question."""

from uuid import uuid4

import pytest
from starlette.testclient import TestClient

from app.features.eclass.bridge import DemoEclass
from app.features.library.bridge import DemoLibrary
from app.features.student_portal.demo.examples import SAMPLES
from app.main import build_app
from tests.support.portal import CREDITS, Local
from tests.support.private import request_private


@pytest.mark.parametrize('portal_demo', [False, True])
def test_sample_records_never_connect_or_take_real_excerpts(tmp_path, portal_demo):
	origin = 'https://assistant.example.edu'
	app = build_app(
		public_origin=origin,
		portal_demo=portal_demo,
		sample_records=True,
		private_interpreter=Local(),
		database=tmp_path / 'trial.sqlite3',
	)
	app.state.keepers = ()
	assert app.state.portal_factory is None
	assert app.state.eclass_factory is DemoEclass
	assert app.state.library_factory is DemoLibrary
	with TestClient(app, base_url=origin, headers={'Origin': origin}) as client:
		assert client.get('/').status_code == 200
		start = request_private(client, 'start_records', language='en').json()
		step = start['step']

		def act(action, status=200, **fields):
			nonlocal step
			response = request_private(
				client, 'records', start['proof'], action=action, step=step, message_id=str(uuid4()), **fields
			)
			assert response.status_code == status
			if status == 200:
				result = response.json()['result']
				step = result['step']
				return result

		for _ in range(2):
			offer = act('plan', text=CREDITS)
			assert offer['mode'] == 'sample' and offer['sample_available']
			assert 'live' not in offer and 'demo' not in offer
			for action in ('connect', 'lookup', 'research'):
				act(action, 409)
			act('share', 409, text='전체 부족학점 · 22')
			review = act('sample')
			assert review['stage'] == 'review' and review['origin'] == 'sample'
			assert review['rows'] == list(SAMPLES['credit_audit'])
			assert act('fresh')['stage'] == 'question'
		assert client.get('/api/conversations').json() == []
