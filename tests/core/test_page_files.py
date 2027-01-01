"""What a browser may keep of the page, and how it learns that a file has changed."""

import re

import pytest
from starlette.applications import Starlette
from starlette.routing import Mount
from starlette.testclient import TestClient

from app import config
from app.core.web_policy import FreshStatic, with_fingerprints
from app.main import build_app

NAMED = re.compile(r'"(/static/[^"#]+)"')
KEPT = 'private, max-age=31536000, immutable'


@pytest.fixture
def client(tmp_path):
	return TestClient(build_app(database=tmp_path / 'chats.sqlite3'), base_url='http://127.0.0.1')


@pytest.mark.parametrize('page', ['/', '/privacy'])
def test_a_browser_keeps_every_file_that_a_page_names(client, page):
	answer = client.get(page)
	assert answer.headers['cache-control'] == 'no-store', 'the page itself is new each time and names the files of today'
	files = {address: client.get(address) for address in NAMED.findall(answer.text)}
	assert files and {file.status_code for file in files.values()} == {200}
	assert [address for address, file in files.items() if file.headers['cache-control'] != KEPT] == []


@pytest.mark.parametrize('address', ['/static/start.js', '/static/start.js?v=', '/static/start.js?v=0123456789ab'])
def test_a_file_without_its_right_fingerprint_is_checked_on_every_use(client, address):
	first = client.get(address)
	again = client.get(address, headers={'If-None-Match': first.headers['etag']})
	assert (first.status_code, again.status_code) == (200, 304)
	assert first.headers['cache-control'] == again.headers['cache-control'] == 'no-cache'


def test_a_changed_file_gets_another_address_and_a_missing_one_does_not_cost_the_page(tmp_path, monkeypatch):
	monkeypatch.setattr(config, 'FRONTEND', tmp_path)
	(tmp_path / 'a.js').write_text('one', 'utf-8')
	page = '<script src="/static/a.js"></script><script src="/static/gone.js"></script>'
	before = with_fingerprints(page)
	assert before == with_fingerprints(page) != page
	(tmp_path / 'a.js').write_text('another one', 'utf-8')
	after = with_fingerprints(page)
	assert after != before
	assert all('<script src="/static/gone.js"></script>' in text for text in (before, after))


def test_a_changed_file_is_handed_out_as_it_is_now(tmp_path, monkeypatch):
	"""The server keeps the files in its memory. An update on the disk must still reach every browser."""
	monkeypatch.setattr(config, 'FRONTEND', tmp_path)
	browser = TestClient(Starlette(routes=[Mount('/static', FreshStatic(directory=tmp_path))]))

	def address():
		return NAMED.search(with_fingerprints('<script src="/static/a.js"></script>'))[1]

	(tmp_path / 'a.js').write_text('one', 'utf-8')
	old = address()
	assert [browser.get(old).text for _ in range(2)] == ['one', 'one']
	(tmp_path / 'a.js').write_text('another one', 'utf-8')
	files = [browser.get(one) for one in (old, address())]
	assert [file.text for file in files] == ['another one', 'another one']
	assert [file.headers['cache-control'] for file in files] == ['no-cache', KEPT]
	assert len({file.headers['content-type'] for file in files}) == 1
