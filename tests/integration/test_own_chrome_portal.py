"""The student portal in the student's own Chrome, the whole way: the app at the address of the trial on Railway, its reader, our extension
as it is in the installed Chrome, and a made-up portal under the real names. Nothing leaves this computer."""

import pytest
from playwright.sync_api import BrowserContext, Page, sync_playwright

from app import main
from app.features.notices import routes as notices_routes
from app.features.student_portal.reasoning import Reading
from tests.support.chat_page import visit_chat
from tests.support.own_chrome import PASSWORD, TESTER, TRIAL, own_chrome
from tests.support.portal_forms import Helper, entry

pytestmark = pytest.mark.browser

PHONE, HOLDER = '010-1234-5678', '김예금'
# Somebody in the place of our page, or of the server behind it. `visit.ask` says a message of the protocol and gives the answer.
VISIT = """number => {
	const port = chrome.runtime.connect(number), waiting = new Map(), visit = window.visit = { events: [], over: false };
	let id = 0, told;
	port.onMessage.addListener(({ say, state }) => {
		if (state) return told(state);
		const heard = JSON.parse(say);
		if (heard.id) waiting.get(heard.id)(heard);
		else visit.events.push(heard);
	});
	port.onDisconnect.addListener(() => { visit.over = true; });
	visit.look = show => new Promise(done => { told = done; port.postMessage({ look: { show } }); });
	visit.ask = (method, params, sessionId) => new Promise(done => {
		waiting.set(++id, done);
		port.postMessage({ say: JSON.stringify({ id, method, params, sessionId }) });
	});
	visit.end = () => port.disconnect();
}"""
# Every page of the portal wants to print as soon as it is there.
PRINTS = "window.printed = 0; window.print = () => { window.printed += 1; }; addEventListener('load', () => window.print());"
PRINT = '() => { window.print(); return window.printed; }'


def leave() -> Helper:
	"""Plays Gemini, which fills in a leave form with the student."""
	model = Helper(
		{'move': 'use', 'press': 'link 휴학신청'},
		{'move': 'ask', 'text': '어떤 휴학인지와 사유를 알려 주세요.', 'fields': ['휴학구분', '휴학사유']},
		{'move': 'fill', 'entries': [entry('휴학구분', 2), entry('휴학사유', text='개인 사정')]},
		{'move': 'hand', 'text': '나머지를 직접 입력하고 신청 버튼을 눌러 주세요.'},
		origins=[['Said', 'Said']],
	)
	model.intent, model.source = 'Fill', 'leave'
	model.reading = Reading(evidence=[1], reply='휴학 신청이 접수되었어요.', result='Direct')
	return model


class Student:
	def __init__(self, app, chrome, number, bufs):
		self.app, self.chrome, self.number, self.bufs = app, chrome, number, bufs

	def card(self, model: Helper, chrome: BrowserContext | None = None) -> Page:
		self.app.state.private_interpreter = model
		page = (chrome or self.chrome).new_page()
		visit_chat(page, TRIAL)
		page.locator('[data-lang=ko]').evaluate('el => el.click()')
		self.say(page, '다음 학기 휴학 신청서 같이 써 줘')
		page.wait_for_selector('#record-connect')
		return page

	def say(self, page: Page, text: str):
		page.fill('#ask-text', text)
		page.locator('#ask').evaluate('el => el.requestSubmit()')

	def window(self, page: Page, button: str) -> Page:
		"""The window that opens after a press on the button. It shows the sign-in page by itself."""
		with self.chrome.expect_page() as opened:
			page.click(button)
		opened.value.wait_for_selector('input[name=pw]')
		return opened.value

	def sign_in(self, window: Page):
		window.fill('input[name=pw]', PASSWORD)
		window.click('button')
		window.get_by_text('로그아웃').wait_for()

	def form(self, model: Helper) -> tuple[Page, Page, Page]:
		"""The card, the window with the portal, and the form that waits for the student in it."""
		page = self.card(model)
		window = self.window(page, '#record-connect')
		page.get_by_text('새로 열린 창에서 로그인해 주세요').wait_for()
		self.sign_in(window)
		page.locator('#record-ask').wait_for(timeout=30000)
		self.say(page, '일반휴학이고 사유는 개인 사정이에요')
		page.locator('.form-card').wait_for(timeout=30000)
		return page, window, next(tab for tab in self.chrome.pages if tab.url.endswith('/SAHJ1021.ASPX'))


@pytest.fixture(scope='module')
def running(tmp_path_factory):
	folder = tmp_path_factory.mktemp('own-chrome')

	async def driver(question, steps, emit):
		return {'type': 'done', 'success': True, 'offer': 'student_records', 'portal_only': True, 'answer': 'Portal.'}

	app = main.build_app(
		database=folder / 'web.db',
		driver=driver,
		own_chrome=True,
		sample_records=True,
		public_origin=TRIAL,
		staging_username=TESTER['username'],
		staging_password=TESTER['password'],
	)
	app.state.keepers = ()
	with pytest.MonkeyPatch.context() as patch, sync_playwright() as playwright:
		patch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
		with own_chrome(playwright, folder, app) as (chrome, number, bufs):
			chrome.add_init_script(PRINTS)
			yield Student(app, chrome, number, bufs)


@pytest.fixture
def student(running):
	"""Signed in nowhere."""
	running.chrome.clear_cookies()
	running.bufs.asked.clear()
	running.bufs.forms.clear()
	yield running
	for page in running.chrome.pages[1:]:
		page.close()


def test_only_the_press_of_the_student_sends_the_form(student):
	page, window, form = student.form(model := leave())
	assert form.locator('[name=why]').input_value() == '개인 사정' and student.bufs.forms == []
	# It could not print while the assistant had it.
	assert form.evaluate(PRINT) == 1
	form.on('dialog', lambda box: box.accept())
	form.fill('[name=holder]', HOLDER)
	form.check('[name=agree]')
	# The page has a window of its own for a part of the form, as portals do for a postal code.
	with form.expect_popup() as opened:
		form.evaluate("() => { window.open('/SAHJ/SAHJ1020.ASPX?find=1'); }")
	assert '휴학신청' in opened.value.inner_text('body')
	opened.value.close()
	# Another one belongs to a company that checks a number. It is not lent, and it hands its answer to the form.
	form.evaluate(
		"() => { addEventListener('message', event => { document.querySelector('[name=phone]').value = event.data; }); }"
	)
	with form.expect_popup() as opened:
		form.evaluate("() => { window.open('https://checker.example/'); }")
	opened.value.wait_for_url('https://checker.example/')
	opened.value.evaluate('number => { opener.postMessage(number, "*"); close(); }', PHONE)
	form.wait_for_function('number => document.querySelector("[name=phone]").value === number', arg=PHONE)
	assert student.bufs.forms == []
	form.click('[name=send]')
	form.get_by_text('휴학 신청이 접수되었습니다.').wait_for()
	answers = {'kind': '일반휴학', 'why': '개인 사정', 'phone': PHONE, 'holder': HOLDER, 'agree': '1', 'send': '1'}
	assert student.bufs.forms == [answers]
	page.click('#record-sent')
	page.locator('#record-answer').filter(has_text='접수되었어요').wait_for(timeout=30000)
	with window.expect_event('close'):
		page.click('#my-close')
	assert student.bufs.forms == [answers] and form.is_closed()
	private = (PHONE, HOLDER, PASSWORD, '홍길동')
	assert '접수되었습니다' in str(model.inputs) and not [words for words in private if words in str(model.inputs)]


def test_a_form_that_the_student_has_stays_open_without_us(student):
	page, _, form = student.form(leave())
	page.click('#my-close')
	page.wait_for_timeout(1000)
	assert form.evaluate(PRINT) == 1
	form.on('dialog', lambda box: box.accept())
	form.click('[name=send]')
	form.get_by_text('휴학 신청이 접수되었습니다.').wait_for()
	assert student.bufs.forms == [{'kind': '일반휴학', 'why': '개인 사정', 'send': '1'}]


def test_a_form_that_leads_to_the_sign_in_page_is_told(student):
	page, _, form = student.form(leave())
	student.chrome.clear_cookies(name='portal')
	form.evaluate("() => { location.href = '/logout'; }")
	form.wait_for_selector('input[name=pw]')
	form.fill('input[name=pw]', PASSWORD)
	page.click('#record-sent')
	page.get_by_text('화면만으로는 저장됐는지 확인할 수 없었어요').wait_for(timeout=30000)
	page.click('#my-close')
	page.wait_for_timeout(500)
	# It belongs to the student alone, and nobody has touched it.
	assert form.input_value('input[name=pw]') == PASSWORD and student.bufs.forms == []


def test_a_window_that_the_student_closes_is_told(student):
	page, window, form = student.form(leave())
	form.close()
	window.close()
	page.click('#record-sent')
	page.get_by_text('학생포털 창과 연결이 끊겼어요').wait_for(timeout=30000)
	assert student.bufs.forms == []


def test_a_window_that_the_student_closes_before_the_sign_in_comes_back_and_goes_with_the_card(student):
	page = student.card(leave())
	student.window(page, '#record-connect').close()
	window = student.window(page, '#record-continue')
	with window.expect_event('close'):
		page.click('#my-close')


def test_a_student_without_the_right_extension_learns_what_is_missing(student):
	# A private window has no extensions.
	private = student.chrome.browser.new_context(http_credentials=TESTER)
	page = student.card(leave(), private)
	page.click('#record-connect')
	page.get_by_text('Chrome 확장 프로그램이 필요해요').wait_for()
	assert page.is_enabled('#record-connect')
	private.close()
	# As the first version of it answers, which reads only e-Class and the library.
	page = student.card(leave())
	page.evaluate('() => { chrome.runtime.sendMessage = (number, message, done) => done({ status: 200 }); }')
	page.click('#record-connect')
	page.get_by_text('확장 프로그램의 새 버전이 필요해요').wait_for()
	assert page.is_enabled('#record-connect') and not student.bufs.asked


def test_the_extension_lends_only_the_portal_and_only_after_the_sign_in(student):
	"""Whatever the server asks for."""
	page = student.chrome.new_page()
	page.goto(TRIAL)
	page.evaluate(VISIT, student.number)
	refused = {'message': 'Not lent'}

	def ask(method, session=None, **params):
		answer = page.evaluate('asked => visit.ask(...asked)', [method, params, session])
		return answer.get('error') or answer['result']

	with student.chrome.expect_page() as opened:
		assert page.evaluate('() => visit.look(true)') == 'out'
	window = opened.value
	window.wait_for_selector('input[name=pw]')
	assert ask('Target.setAutoAttach') == refused and page.evaluate('() => visit.events') == []

	student.sign_in(window)
	assert page.evaluate('() => visit.look(false)') == 'in' and ask('Target.setAutoAttach') == {}
	(tab,) = [
		event['params']['sessionId']
		for event in page.evaluate('() => visit.events')
		if event['method'] == 'Target.attachedToTarget'
	]
	assert ask('Runtime.evaluate', tab, expression='1 + 1')['result']['value'] == 2
	for method, params in (
		('Network.getCookies', {}),
		('Network.getAllCookies', {}),
		('Network.getResponseBody', {'requestId': '1'}),
		('Storage.getCookies', {}),
		('Fetch.disable', {}),
		('Fetch.fulfillRequest', {'requestId': '1', 'responseCode': 200}),
		('Fetch.continueRequest', {'requestId': '1', 'url': 'https://stranger.example/'}),
		('Page.disable', {}),
		('Page.navigate', {'url': 'https://login.bufs.ac.kr/'}),
		('DOM.setFileInputFiles', {'files': ['C:/private.txt']}),
		('constructor', {}),
	):
		assert ask(method, tab, **params) == refused, method
	for method, params in (
		('Target.getTargets', {}),
		('Target.createTarget', {'url': 'https://canvas.bufs.ac.kr/'}),
		('Storage.getCookies', {}),
		('Browser.close', {}),
	):
		assert ask(method, **params) == refused, method

	# While the server reads, nothing leaves the window that could change something, nothing goes to another site, and no file is saved.
	files = []
	window.on('download', lambda file: files.append(file))
	before = len(student.bufs.asked)
	sends = """fetch('/save', { method: 'POST', body: 'x' }); navigator.sendBeacon('/save', 'x'); window.open('/save?window');
		Object.assign(document.createElement('a'), { href: '/save?file', download: 'x' }).click();
		for (const site of ['canvas.bufs.ac.kr', 'stranger.example']) fetch(`https://${site}/x`, { mode: 'no-cors' });
		new Image().src = 'https://stranger.example/x'; 1"""
	ask('Runtime.evaluate', tab, expression=sends, userGesture=True)
	page.wait_for_timeout(1500)
	assert student.bufs.asked[before:] == []
	ask('Runtime.evaluate', tab, expression="location.href = '/file'")
	page.wait_for_timeout(1500)
	assert student.bufs.asked[before:] == [('GET', 'https://m.bufs.ac.kr/file')]
	assert [file.suggested_filename for file in files if not file.failure()] == []

	# Then the student has the page. Everything works there as in any other window.
	ask('Page.addScriptToEvaluateOnNewDocument', tab, source='window.ours = true')
	assert ask('Lend.turn', 'visit', theirs=True) == {}
	with window.expect_download() as saved:
		window.evaluate("() => { location.href = '/file'; }")
	assert saved.value.suggested_filename == 'records.txt'
	# They go to the sign-in page. That one is theirs alone, and it stays open when the visit ends.
	window.evaluate("() => { location.href = '/logout'; }")
	window.wait_for_selector('input[name=pw]')
	assert window.evaluate('() => window.ours') is None
	assert ask('Runtime.evaluate', tab, expression='1') == refused
	page.evaluate('() => visit.end()')
	page.wait_for_timeout(500)
	assert not window.is_closed()
