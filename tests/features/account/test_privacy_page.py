"""The privacy page says only what is true on this server. No Chrome."""

import re

import pytest
from starlette.testclient import TestClient

from app.features.account.privacy import PAGE, PART
from app.main import build_app
from tests.support.chat_page import idle_driver

KOREAN = re.compile(r'<article id="ko" lang="ko">(.*?)</article>', re.S)
ENGLISH = re.compile(r'<article id="en" lang="en">(.*?)</article>', re.S)


def page(folder, **options):
	app = build_app(database=folder / 'chats.sqlite3', driver=idle_driver, **options)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		answer = client.get('/privacy')
	assert answer.status_code == 200
	return answer


def test_it_can_be_read_without_an_invitation_and_leaves_no_cookie(tmp_path):
	answer = page(tmp_path, invitation_code='Spring-2027')
	assert '개인정보 안내' in answer.text
	assert 'set-cookie' not in answer.headers and "default-src 'none'" in answer.headers['content-security-policy']


def test_it_names_the_other_companies_only_when_they_get_something(tmp_path, monkeypatch):
	monkeypatch.setenv('ANONYMIZED_TELEMETRY', 'false')
	plain = page(tmp_path).text
	assert '네이버' not in plain and 'Naver' not in plain and 'browser-use' not in plain
	monkeypatch.setenv('NAVER_CLIENT_ID', 'made-up')
	monkeypatch.setenv('NAVER_CLIENT_SECRET', 'made-up')
	monkeypatch.delenv('ANONYMIZED_TELEMETRY')
	both = page(tmp_path).text
	assert '<dt>네이버</dt>' in both and '<dt>Naver</dt>' in both and both.count('<dt>browser-use</dt>') == 2


def test_it_speaks_of_the_invitation_code_only_when_there_is_one(tmp_path):
	assert '초대 코드' not in page(tmp_path).text
	text = page(tmp_path, invitation_code='Spring-2027').text
	assert text.count('초대 코드') == 2 and text.count('invitation code') == 2


def test_the_contact_is_shown_as_text_and_a_missing_one_is_admitted(tmp_path):
	assert '아직 등록된 연락처가 없어요' in page(tmp_path).text
	text = page(tmp_path, contact='Ms. <b>Kim</b> & co, help@example.edu').text
	assert text.count('Ms. &lt;b&gt;Kim&lt;/b&gt; &amp; co, help@example.edu') == 2
	assert '아직 등록된 연락처가 없어요' not in text and '{contact}' not in text


@pytest.mark.parametrize('code', [None, 'Spring-2027'])
def test_no_mark_of_an_optional_part_reaches_the_student(tmp_path, code):
	assert '<!--if' not in page(tmp_path, invitation_code=code).text
	assert '<!--end' not in page(tmp_path, invitation_code=code).text


def test_both_languages_say_the_same_things():
	text = PAGE.read_text('utf-8')
	korean, english = KOREAN.search(text)[1], ENGLISH.search(text)[1]
	# The order of the elements, the optional parts and the links are the same, so nothing stands in one language only.
	outline = re.compile(r'<(?!span|/span)(/?\w+)|<!--(if|end) ([\w-]+)-->')
	assert [m[0] for m in outline.finditer(korean)] == [m[0] for m in outline.finditer(english)]
	assert re.findall(r'href="(https:[^"]+)"', korean) == re.findall(r'href="(https:[^"]+)"', english)
	assert [part[1] for part in PART.finditer(korean)] == [part[1] for part in PART.finditer(english)]
