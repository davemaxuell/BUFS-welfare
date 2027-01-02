"""The privacy page says only what is true on this server. No Chrome."""

import re

import pytest
from starlette.testclient import TestClient

from app.core.developer import DeveloperLogin
from app.features.account.privacy import PAGE, PART
from app.main import build_app
from tests.support.chat_page import idle_driver
from tests.support.google import MadeUpGoogle
from web_tools.searxng import ENGINES

KOREAN = re.compile(r'<article id="ko" lang="ko">(.*?)</article>', re.S)
ENGLISH = re.compile(r'<article id="en" lang="en">(.*?)</article>', re.S)


def page(folder, **options):
	app = build_app(database=folder / 'chats.sqlite3', driver=idle_driver, **options)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		answer = client.get('/privacy')
	assert answer.status_code == 200
	return answer


def test_it_can_be_read_without_a_cookie_and_leaves_none(tmp_path):
	answer = page(tmp_path)
	assert '개인정보 안내' in answer.text
	assert 'set-cookie' not in answer.headers and "default-src 'none'" in answer.headers['content-security-policy']


def test_it_names_the_other_companies_only_when_they_get_something(tmp_path, monkeypatch):
	monkeypatch.setenv('ANONYMIZED_TELEMETRY', 'false')
	plain = page(tmp_path).text
	assert 'DeepSeek' not in plain
	assert 'Tavily' not in plain and 'browser-use' not in plain
	monkeypatch.setenv('DEEPSEEK_API_KEY', 'made-up')
	monkeypatch.setenv('TAVILY_API_KEY', 'made-up')
	monkeypatch.setenv('ANONYMIZED_TELEMETRY', 'true')
	both = page(tmp_path).text
	assert both.count('<dt>DeepSeek</dt>') == 2 and 'made-up' not in both
	assert both.count('<dt>Tavily</dt>') == 2 and both.count('<dt>browser-use</dt>') == 2


def test_it_names_who_our_own_search_server_asks_only_where_it_can_step_in(tmp_path, monkeypatch):
	for key, address in (('', ''), ('made-up', ''), ('', 'http://made-up:8080'), ('made-up', 'http://made-up:8080')):
		monkeypatch.setenv('TAVILY_API_KEY', key)
		monkeypatch.setenv('SEARXNG_URL', address)
		text = page(tmp_path).text
		named = re.findall(r'<dt>([^<]*)\((?:검색|web search)\)</dt>', text)
		assert len(named) == (2 if key and address else 0) and 'made-up' not in text
	for names in named:
		asked = [engine.split()[0] for engine in ENGINES]
		assert [name.lower() for name in re.findall('[A-Z][A-Za-z]+', names)] == asked, 'the page and the code name others'


def test_it_says_what_is_noted_about_a_roadmap_only_where_one_can_be_made(tmp_path, monkeypatch):
	for key, times in (('', 0), ('made-up', 2)):
		monkeypatch.setenv('TAVILY_API_KEY', key)
		text = page(tmp_path).text
		assert text.count('로드맵') == text.count('roadmap') == times


def test_the_contact_is_shown_as_text_and_a_missing_one_is_admitted(tmp_path):
	assert '아직 등록된 연락처가 없어요' in page(tmp_path).text
	text = page(tmp_path, contact='Ms. <b>Kim</b> & co, help@example.edu').text
	assert text.count('Ms. &lt;b&gt;Kim&lt;/b&gt; &amp; co, help@example.edu') == 2
	assert '아직 등록된 연락처가 없어요' not in text and '{contact}' not in text


def test_it_says_that_deleting_lifts_no_block_only_where_that_is_true(tmp_path):
	"""Without accounts the browser is a new student after deleting everything."""
	for google in (None, MadeUpGoogle().client()):
		text = page(tmp_path, google=google).text
		assert ('제한이 풀리지 않게' in text) == ('deleting does not end the 24 hours' in text) == bool(google)


def test_it_speaks_of_developer_mode_only_where_somebody_can_turn_it_on(tmp_path):
	for login in (None, DeveloperLogin('tester', 'made-up')):
		text = page(tmp_path, developer=login).text
		assert ('<dt>개발자 모드</dt>' in text) == ('<dt>Developer mode</dt>' in text) == bool(login)
		assert ('개발자 모드도 꺼져요' in text) == ('Developer mode is turned off' in text) == bool(login)


def test_it_names_the_extension_only_where_students_sign_in_with_it(tmp_path):
	for own_chrome in (False, True):
		text = page(tmp_path, own_chrome=own_chrome).text
		assert ('Chrome 확장 프로그램이 내 로그인으로' in text) == ('Our Chrome extension reads it' in text) == own_chrome
		assert ('그 창 하나만 서버에 빌려줘요' in text) == ('lends the server this one window' in text) == own_chrome
		assert ('전용 브라우저에서 열려요' in text) == ('It opens in a private browser' in text) == (not own_chrome)


@pytest.mark.parametrize(
	('language', 'watch', 'sentences'),
	[
		('ko', '관심 공지', ('서버를 운영하는 사람은', '서버의 대화와 프로필')),
		('en', 'topic', ('Whoever runs the server', 'This deletes your chats')),
	],
)
def test_it_says_that_topic_watches_can_be_seen_by_the_operator_and_go_with_everything(tmp_path, language, watch, sentences):
	text = page(tmp_path).text
	for sentence in sentences:
		(line,) = [line for line in text.splitlines() if f'<p>{sentence}' in line]
		assert watch in line, language


def test_no_mark_of_an_optional_part_reaches_the_student(tmp_path):
	text = page(tmp_path).text
	assert '<!--if' not in text and '<!--end' not in text


def test_both_languages_say_the_same_things():
	text = PAGE.read_text('utf-8')
	korean, english = KOREAN.search(text)[1], ENGLISH.search(text)[1]
	# The order of the elements, the optional parts and the links are the same, so nothing stands in one language only.
	outline = re.compile(r'<(?!span|/span)(/?\w+)|<!--(if|end) ([\w-]+)-->')
	assert [m[0] for m in outline.finditer(korean)] == [m[0] for m in outline.finditer(english)]
	assert re.findall(r'href="(https:[^"]+)"', korean) == re.findall(r'href="(https:[^"]+)"', english)
	assert [part[1] for part in PART.finditer(korean)] == [part[1] for part in PART.finditer(english)]
