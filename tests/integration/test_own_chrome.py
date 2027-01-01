"""The whole way with the installed Chrome: the app at the address of the trial on Railway, our extension as it is, and a made-up
e-Class and library under their real names. Nothing leaves this computer."""

from typing import NamedTuple

import pytest
from playwright.sync_api import BrowserContext, Page, sync_playwright

from app import main
from app.features.notices import routes as notices_routes
from tests.support.chat_page import visit_chat
from tests.support.eclass import Model
from tests.support.own_chrome import PASSWORD, TESTER, TOKEN, TRIAL, Bufs, own_chrome, token

pytestmark = pytest.mark.browser

ASK = """([number, message]) => new Promise(done => window.chrome?.runtime?.sendMessage
	? chrome.runtime.sendMessage(number, message, reply => done(chrome.runtime.lastError ? null : reply)) : done(null))"""
RESULT = {'eclass': 'e-Class 한눈에 보기', 'library': '항구 도시를 걷는 법'}


class Student(NamedTuple):
	chrome: BrowserContext
	number: str
	bufs: Bufs

	def card(self, site: str, chrome: BrowserContext | None = None) -> Page:
		"""The card as it stands before the sign-in."""
		page = (chrome or self.chrome).new_page()
		visit_chat(page, TRIAL)
		page.fill('#ask-text', site)
		page.keyboard.press('Enter')
		page.wait_for_selector('#record-connect')
		return page

	def window(self, page: Page, button: str) -> Page:
		"""The window that opens after a press on the button."""
		with self.chrome.expect_page() as opened:
			page.click(button)
		opened.value.wait_for_selector('input[name=pw]')
		return opened.value

	def holds(self, **cookies: str):
		"""What e-Class has left in this Chrome before."""
		self.chrome.add_cookies(
			[{'name': name, 'value': held, 'url': 'https://canvas.bufs.ac.kr'} for name, held in cookies.items()]
		)

	def sign_in(self, page: Page, window: Page, site: str):
		window.fill('input[name=pw]', PASSWORD)
		with window.expect_event('close'):
			window.click('button')
		page.get_by_text(RESULT[site]).first.wait_for()


@pytest.fixture(scope='module')
def running(tmp_path_factory):
	"""One Chrome for all tests here, because it takes long to start and to close."""
	folder = tmp_path_factory.mktemp('own-chrome')

	async def driver(question, steps, emit):
		return {'type': 'done', 'success': True, 'offer': question.text, 'portal_only': True, 'answer': '...'}

	app = main.build_app(
		database=folder / 'web.db',
		driver=driver,
		private_interpreter=Model(),
		own_chrome=True,
		sample_records=True,
		public_origin=TRIAL,
		staging_username=TESTER['username'],
		staging_password=TESTER['password'],
	)
	app.state.keepers = ()
	with pytest.MonkeyPatch.context() as patch, sync_playwright() as playwright:
		patch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
		with own_chrome(playwright, folder, app) as given:
			yield Student(*given)


@pytest.fixture
def student(running):
	"""Signed in nowhere."""
	running.chrome.clear_cookies()
	running.bufs.asked.clear()
	yield running
	for page in running.chrome.pages[1:]:
		page.close()


@pytest.mark.parametrize('site', RESULT)
def test_a_student_signs_in_in_a_window_that_closes_by_itself(student, site):
	page = student.card(site)
	assert '내 Chrome에 새로 열리는' in page.inner_text('.private-terms')
	window = student.window(page, '#record-connect')
	page.get_by_text('새로 열린 창에서 로그인해 주세요').wait_for()
	window.fill('input[name=pw]', 'wrong')
	window.click('button')
	window.wait_for_load_state()
	page.wait_for_timeout(1500)
	assert not window.is_closed() and page.is_visible('#record-continue')
	student.sign_in(page, window, site)
	assert {method for method, _ in student.bufs.reads()} == {'GET'}

	# This Chrome is signed in now, so the next card needs no window.
	again, tabs = student.card(site), len(student.chrome.pages)
	again.click('#record-connect')
	again.get_by_text(RESULT[site]).first.wait_for()
	assert len(student.chrome.pages) == tabs


def test_the_library_card_does_not_speak_of_a_second_sign_in(student):
	page = student.card('library')
	student.sign_in(page, student.window(page, '#record-connect'), 'library')
	extending = page.inner_text('.lib-loans .lib-how')
	page.click('[data-tab=rooms]')
	assert '다시 로그인' not in extending + page.inner_text('.lib-rooms .lib-how')


@pytest.mark.parametrize('held', [None, -1])
def test_a_student_with_a_session_but_no_good_token_gets_the_form_and_then_everything(student, held):
	student.holds(_normandy_session=TOKEN, **({'xn_api_token': token(hours=held)} if held else {}))
	page = student.card('eclass')
	student.sign_in(page, student.window(page, '#record-connect'), 'eclass')
	assert any('/learningx/' in address for _, address in student.bufs.reads())
	assert page.locator('.eclass-gaps').count() == 0


def test_a_window_that_the_student_has_closed_comes_back_and_goes_with_the_card(student):
	page = student.card('library')
	student.window(page, '#record-connect').close()
	window = student.window(page, '#record-continue')
	with window.expect_event('close'):
		page.click('#my-close')


def test_the_window_goes_when_the_student_leaves_our_page(student):
	page = student.card('library')
	window = student.window(page, '#record-connect')
	with window.expect_event('close'):
		page.goto('about:blank')
	page.goto(TRIAL)
	tabs = len(student.chrome.pages)
	page.evaluate(ASK, [student.number, {'op': 'hello'}])
	page.evaluate(
		f'number => Promise.all(["open", "close"].map(op => ({ASK})([number, {{op, site: "library"}}])))', student.number
	)
	assert len(student.chrome.pages) == tabs, 'a window that was just opening stays'


def test_only_our_page_can_ask_and_only_for_the_listed_addresses(student):
	student.holds(_normandy_session=TOKEN, xn_api_token=token(hours=1))
	page = student.card('eclass')

	def ask(**message):
		return page.evaluate(ASK, [student.number, message])

	profile = '/api/v1/users/self/profile'
	assert ask(op='read', site='eclass', path=profile)['status'] == 200
	for path in (
		'/api/v1/courses/1/enrollments',
		'/api/v1/courses/1/pages/../revisions/latest',
		'/api/v1/courses/1/pages/%2e%2e/revisions/latest',
		f'{profile}?x=1',
		f'{profile}#x',
		'@stranger.example/',
		'/logout',
	):
		assert ask(op='read', site='eclass', path=path) == {'status': 0}, path
	for wrong in (
		{},
		{'op': 'delete', 'site': 'eclass'},
		{'op': 'constructor', 'site': 'eclass'},
		{'op': 'open', 'site': 'toString'},
	):
		assert ask(**wrong) == {'status': 0}, wrong
	assert student.bufs.reads() == [('GET', f'https://canvas.bufs.ac.kr{profile}')]

	stranger = student.chrome.new_page()
	stranger.goto('https://stranger.example/')
	assert stranger.evaluate(ASK, [student.number, {'op': 'hello'}]) is None


def test_a_student_without_the_extension_learns_what_is_missing(student):
	# A private window has no extensions either.
	private = student.chrome.browser.new_context(http_credentials=TESTER)
	page = student.card('eclass', private)
	page.click('#record-connect')
	page.get_by_text('Chrome 확장 프로그램이 필요해요').wait_for()
	assert page.is_enabled('#record-connect') and not student.bufs.asked
	private.close()
