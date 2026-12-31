"""Use the actual chat and private UI. No network services, student data or paid calls."""

import asyncio
import json
import threading

import pytest
from starlette.responses import Response
from starlette.routing import Route

from app import main
from app.core.sessions.connections import Conflict
from app.features.notices import routes as notices_routes
from app.features.student_portal.container.catalog import public_question
from app.features.student_portal.reasoning import MenuChoice, Reading, Selection
from tests.support.chat_page import assert_absent_from_disk, click, serve_app, submit, tap, visible, wait_for
from tests.support.chrome import another_tab
from tests.support.portal import CREDITS, Local, Window

pytestmark = pytest.mark.browser


def field(tab, selector, text):
	tab.js(f'document.querySelector({json.dumps(selector)}).value = {json.dumps(text)}')


def draft(tab, text):
	"""Written in the chat box, and not sent."""
	tab.js('document.querySelector("#ask-text").focus()')
	tab.send('Input.insertText', text=text)


def ready(tab, selector):
	wait_for(tab, f'!!document.querySelector("#portal-session .my-records:not([inert]) {selector}")?.checkVisibility()')


def test_a_trial_offers_example_rows_without_a_login_or_an_excerpt(chrome, web_records):
	tab, _ = chrome
	web_records.state.sample_records = True
	web_records.state.portal_factory = None
	with serve_app(web_records) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		click(tab, '[data-lang=en]')
		wait_for(tab, 'document.documentElement.lang === "en"')
		submit(tab, CREDITS)
		ready(tab, '#record-sample')
		visible(tab, 'Fictional example')
		assert not tab.js('!!document.querySelector("#record-site, #record-connect, #record-share")')
		click(tab, '#record-sample')
		visible(tab, 'Choose what to share')
		visible(tab, '전체 부족학점 · 22')


def test_web_card_tracks_research_without_collecting_credentials(chrome, web_records):
	tab, _ = chrome
	app = web_records

	class PausedWindow(Window):
		release = threading.Event()
		refreshes = 0

		async def verify(self, *, refresh=False):
			# Simulate a stale automatic return notification.
			if refresh:
				self.refreshes += 1
			return refresh and self.signed_in

		async def read(self, *args, **kwargs):
			assert await asyncio.to_thread(self.release.wait, 15)
			return {'state': 'menu', 'options': ['Degree progress']}

		async def explore(self, key, choice):
			assert choice == 1
			return await super().read(key, navigate=True)

	class PausedModel(Local):
		plan = threading.Event()
		release = threading.Event()
		menu = threading.Event()

		async def structured(self, messages, schema, **kwargs):
			if schema is Selection:
				assert await asyncio.to_thread(self.plan.wait, 15)
			if schema is MenuChoice:
				assert await asyncio.to_thread(self.menu.wait, 15)
				return MenuChoice(index=1)
			if schema is Reading:
				assert await asyncio.to_thread(self.release.wait, 15)
			return await super().structured(messages, schema, **kwargs)

	model = app.state.private_interpreter = PausedModel()
	window = PausedWindow()
	app.state.portal_factory = lambda: window
	with serve_app(app) as base:
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			click(tab, '[data-lang=en]')
			wait_for(tab, 'document.documentElement.lang === "en"')
			submit(tab, CREDITS)
			visible(tab, 'Finding the right report')
			assert not tab.js('!!document.querySelector("#record-site, #record-connect, #portal-session h3")')
			tab.js('document.querySelector("#ask-text").focus()')
			submit(tab, 'draft-canary')
			assert tab.js('document.querySelector("#ask[data-private] button[type=submit]").disabled')
			assert not window.opened
			model.plan.set()
			ready(tab, '#record-connect')
			assert tab.js('document.activeElement.id === "ask-text" && document.activeElement.value === "draft-canary"')
			visible(tab, 'Fictional student')
			visible(tab, 'Graduation credits')
			visible(tab, 'Signing in sends fictional data')
			assert not window.opened and not window.visits
			assert not tab.js('!!document.querySelector("#portal-session :is(input[type=password], iframe)")')
			tab.send('Emulation.setDeviceMetricsOverride', width=768, height=680, deviceScaleFactor=1, mobile=False)
			click(tab, '#record-connect')
			ready(tab, '#record-continue')
			visible(tab, 'Waiting for the demo portal')
			click(tab, '#record-continue')
			visible(tab, 'The demo portal hasn’t confirmed sign-in yet')
			assert 'Signed in to the demo portal' not in tab.js('document.body.innerText')
			assert not window.visits and window.refreshes == 1
			window.signed_in = True
			click(tab, '#record-continue')
			tab.send('Emulation.clearDeviceMetricsOverride')
			visible(tab, 'Checking your academic record')
			visible(tab, 'Signed in to the demo portal')
			assert not tab.js('!!document.querySelector("#record-continue, #record-site")')
			assert window.refreshes == 2
			window.release.set()
			visible(tab, 'Looking for the report in the portal menus')
			model.menu.set()
			visible(tab, 'Gemini is reviewing the report')
			tab.js('document.querySelector("#ask-text").focus()')
			tab.send('Input.insertText', text=' 더 알려주세요')
			assert tab.js('document.querySelector("#ask button[type=submit]").disabled')
			model.release.set()
			ready(tab, '#record-answer')
			assert tab.js(
				'document.activeElement.id === "ask-text" && document.activeElement.value === "draft-canary 더 알려주세요"'
			)
			assert not tab.js('document.querySelector("#ask button[type=submit]").disabled')
			assert 'draft-canary' not in str(model.inputs)
			assert window.visits == [('credit_audit', True)]
			assert 'Gemini is reviewing the report' not in tab.js('document.body.innerText')
			click(tab, '#my-close')
			wait_for(tab, 'document.querySelector("#portal-session").hidden')
		finally:
			model.plan.set()
			window.release.set()
			model.menu.set()
			model.release.set()
			tab.send('Emulation.clearDeviceMetricsOverride')
			tab.goto('about:blank')
	assert window.closed


def test_web_demo_runs_a_headless_graduation_lookup_and_clears_the_session(chrome, web_records):
	from app.features.student_portal.bridge import PortalBridge
	from tests.support.portal import Planner

	app = web_records
	tab, _ = chrome
	model = app.state.private_interpreter = Planner(menus=[2])
	app.state.portal_factory = PortalBridge
	with serve_app(app) as base:
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			click(tab, '[data-lang=en]')
			wait_for(tab, 'document.documentElement.lang === "en"')
			submit(tab, CREDITS)
			ready(tab, '#record-connect')
			visible(tab, 'Fictional student')
			assert not tab.js('!!document.querySelector("#portal-session :is(iframe, input[type=password])")')
			click(tab, '#record-connect')
			# The second browser starts with a fresh profile. Check its handoff
			# separately from the menu navigation, without a second click.
			wait_for(tab, '!!document.querySelector("#portal-session :is(.record-signin, .record-progress, #record-answer)")')
			ready(tab, '#record-answer')
			visible(tab, 'Demo · Fictional records only')
			visible(tab, '22 credits')
			assert 'canary' not in json.dumps(model.inputs)
			assert [name for name, _ in model.inputs].count('MenuChoice') == 1
			assert '전체 부족학점' not in tab.js('JSON.stringify([localStorage,sessionStorage])')
			click(tab, '#my-close')
			wait_for(tab, 'document.querySelector("#portal-session").hidden')
		finally:
			tab.goto('about:blank')
	assert not app.state.private_sessions.active


def test_rechecking_the_connection_then_continuing_the_original_question(chrome, web_records):
	class Recovering(Window):
		rechecking = False
		recovered = False
		release = threading.Event()

		async def valid(self):
			if not self.recovered:
				self.rechecking = True
				assert await asyncio.to_thread(self.release.wait, 15)
				self.rechecking = False
				self.recovered = True
			return await super().valid()

	tab, _ = chrome
	app = web_records
	app.state.private_interpreter = Local()
	window = Recovering()
	app.state.portal_factory = lambda: window
	with serve_app(app) as base:
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			click(tab, '[data-lang=ko]')
			wait_for(tab, 'document.documentElement.lang === "ko"')
			submit(tab, CREDITS)
			ready(tab, '#record-connect')
			click(tab, '#record-connect')
			ready(tab, '#record-continue')
			window.signed_in = True
			visible(tab, '학생포털 연결 상태를 다시 확인하고 있어요')
			assert not window.visits and not tab.js('!!document.querySelector("#record-site")')
			window.release.set()
			ready(tab, '#record-answer')
			visible(tab, '22 credits')
			assert window.opened == 1 and window.visits == [('credit_audit', True)]
			click(tab, '#my-close')
		finally:
			window.release.set()
			tab.goto('about:blank')


def test_lost_response_reuses_one_receipt_and_never_repeats_research(chrome, web_records):
	tab, _ = chrome
	app = web_records
	model = app.state.private_interpreter = Local()
	window = Window()
	app.state.portal_factory = lambda: window
	with serve_app(app) as base:
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			tab.js("""(() => {
				const request = window.fetch;
				window.readAttempts = 0;
				window.fetch = async (url, init) => {
					const response = await request(url, init);
					if (url === '/api/portal' && JSON.parse(init.body).action === 'research' &&
						++window.readAttempts === 1) throw new TypeError('lost reply');
					return response;
				};
			})()""")
			submit(tab, CREDITS)
			ready(tab, '#record-connect')
			click(tab, '#record-connect')
			ready(tab, '#record-continue')
			window.signed_in = True
			ready(tab, '#record-answer')
			assert tab.js('window.readAttempts') == 2
			assert window.opened == 1 and window.visits == [('credit_audit', True)]
			assert [name for name, data in model.inputs].count('Reading') == 1
			click(tab, '#my-close')
		finally:
			tab.goto('about:blank')


def test_reconnect_messages_distinguish_login_browser_and_stale_requests(chrome, web_records):
	class Interrupted(Window):
		async def valid(self):
			if self.failure == 'conflict':
				raise Conflict
			if self.failure == 'unavailable':
				raise RuntimeError('private-canary')
			return False

	tab, _ = chrome
	app = web_records
	app.state.private_interpreter = Local()
	app.state.portal_factory = lambda: window
	with serve_app(app) as base:
		for reason, expected in [
			('unconfirmed', '연결 상태를 확인하지 못했어요'),
			('signed_out', '학생포털에 다시 로그인해 주세요'),
			('browser_error', '브라우저 연결에 문제가 발생했어요'),
			('restricted', '학생포털 탐색을 중단했어요'),
			('unavailable', '조회 중 문제가 발생했어요'),
			('conflict', '이미 지난 단계예요'),
		]:
			window = Interrupted()
			window.failure = reason
			try:
				tab.goto(base, '!!document.querySelector("#ask-text")')
				click(tab, '[data-lang=ko]')
				wait_for(tab, 'document.documentElement.lang === "ko"')
				submit(tab, CREDITS)
				ready(tab, '#record-connect')
				click(tab, '#record-connect')
				ready(tab, '#record-continue')
				window.signed_in = True
				visible(tab, expected)
				assert not window.visits
				assert not tab.js('!!document.querySelector("#record-site,#record-answer")')
				assert 'private-canary' not in tab.js('document.body.innerText')
				click(tab, '#my-close')
			finally:
				tab.goto('about:blank')


def test_korean_manual_check_can_be_cancelled_before_sign_in(chrome, web_records):
	tab, _ = chrome
	app = web_records
	app.state.private_interpreter = Local()
	window = Window()
	app.state.portal_factory = lambda: window
	with serve_app(app) as base:
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			click(tab, '[data-lang=ko]')
			wait_for(tab, 'document.documentElement.lang === "ko"')
			submit(tab, CREDITS)
			ready(tab, '#record-connect')
			click(tab, '#record-connect')
			ready(tab, '#record-continue')
			visible(tab, '가상 학생 계정으로 체험하기')
			assert not tab.js('!!document.querySelector(".portal-finding, #record-connect")')
			tab.send('Emulation.setDeviceMetricsOverride', width=670, height=750, deviceScaleFactor=1, mobile=False)
			visible(tab, '로그인 상태 다시 확인')
			click(tab, '#record-continue')
			visible(tab, '아직 로그인이 확인되지 않았어요')
			wait_for(tab, 'document.querySelector(".record-busy").getBoundingClientRect().bottom <= innerHeight')
			click(tab, '#my-close')
			wait_for(tab, 'document.querySelector("#portal-session").hidden')
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')
			tab.goto('about:blank')
	assert window.closed and not window.visits


def test_fresh_question_to_automatic_answer_then_restore_with_no_login(chrome, tmp_path, monkeypatch):
	tab, _ = chrome
	model = Local()
	window = Window()
	window.rows = ['private-evidence-canary · 22']
	calls = []

	async def driver(question, steps, emit):
		calls.append(question.text)
		return {
			'type': 'done',
			'status': 'completed',
			'success': True,
			'answer': 'Check your record.',
			'offer': 'student_records',
			'portal_only': True,
		}

	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	app = main.build_app(database=tmp_path / 'inline.db', driver=driver, private_interpreter=model)
	app.state.keepers = ()
	app.state.portal_factory = lambda: window
	with serve_app(app) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		click(tab, '[data-lang=en]')
		wait_for(tab, 'document.documentElement.lang === "en"')
		submit(tab, CREDITS)
		ready(tab, '#record-connect')
		assert not window.opened and 'My BUFS' not in tab.js('document.body.innerText')
		click(tab, '#record-connect')
		visible(tab, 'Waiting for the demo portal')
		assert not window.visits and window.opened == 1
		click(tab, '#developer-switch')
		wait_for(tab, 'document.documentElement.dataset.mode === "developer"')
		assert tab.js('document.querySelectorAll(".turn #portal-session").length') == 1
		window.signed_in = True
		ready(tab, '#record-answer')
		click(tab, '.record-sources summary')
		visible(tab, 'private-evidence-canary')
		assert window.visits == [('credit_audit', True)] and calls == [CREDITS]
		assert not tab.js('!!document.querySelector("#record-approve, #record-verify")')
		assert 'canary' not in tab.js('JSON.stringify([sessionStorage, localStorage, history.state])')
		previous = len(model.inputs)
		url = tab.js('location.href')
		tab.goto('about:blank')
		tab.goto(url, '!!document.querySelector(".portal-reopen")')
		assert tab.js('document.querySelector("#portal-session").hidden')
		assert 'canary' not in tab.js('document.body.innerText')
		assert len(model.inputs) == previous and window.opened == 1
		tab.js('document.querySelector("#ask-text").focus()')
		tab.send('Input.insertText', text='Public draft')
		click(tab, '.portal-reopen')
		ready(tab, '#record-connect')
		assert tab.js('document.querySelector("#ask-text").value') == ''
		draft(tab, 'private-draft-canary')
		click(tab, '#my-close')
		assert tab.js('document.querySelector("#ask-text").value') == 'Public draft'
		assert tab.js('document.querySelector("#ask-text").maxLength') == 2000
		assert not tab.js('document.querySelector("#ask button[type=submit]").disabled')
		assert 'private-draft-canary' not in str(model.inputs) and calls == [CREDITS]
		tab.goto('about:blank')
	assert window.closed
	assert_absent_from_disk(tmp_path, b'private-evidence-canary', b'private-draft-canary')


def test_web_sign_in_only_pauses_without_reading(chrome, web_records):
	tab, _ = chrome
	app = web_records
	app.state.private_interpreter = Local()
	window = Window()
	app.state.portal_factory = lambda: window
	with serve_app(app) as base:
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			submit(tab, CREDITS)
			ready(tab, '#record-connect')
			click(tab, '#record-signin-only')
			assert tab.js('document.querySelector("#record-review-first").disabled')
			assert not window.opened
			click(tab, '#record-connect')
			ready(tab, '#record-continue')
			window.signed_in = True
			ready(tab, '#record-connect')
			assert window.opened == 1 and not window.visits
			assert not tab.js('!!document.querySelector("#record-signin-only, #record-answer, #record-site")')
			click(tab, '#record-connect')
			ready(tab, '#record-answer')
			assert window.visits == [('credit_audit', True)] and window.opened == 1
			click(tab, '#my-close')
			wait_for(tab, 'document.querySelector("#portal-session").hidden')
		finally:
			tab.goto('about:blank')
	assert window.closed


@pytest.mark.parametrize(
	'offer,button,shown',
	[
		('portal_guide', 'Look in the student portal too', 'Signing in sends fictional data from the listed reports'),
		('portal_form', 'Fill in the form together', 'You check it and press the final button yourself'),
	],
)
def test_a_web_answer_stays_in_view_and_the_student_opens_the_portal(chrome, tmp_path, monkeypatch, offer, button, shown):
	tab, _ = chrome
	model = Local()
	model.intent, model.source = 'General', 'excused_absence'

	async def driver(question, steps, emit):
		return {
			'type': 'done',
			'status': 'completed',
			'success': False,
			'completion': 'partial',
			'answer': 'I could not confirm the form.',
			'offer': offer,
		}

	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	app = main.build_app(database=tmp_path / 'web.db', driver=driver, scope_check=False, private_interpreter=model)
	app.state.keepers = ()
	app.state.portal_factory = Window
	with serve_app(app) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		click(tab, '[data-lang=en]')
		wait_for(tab, 'document.documentElement.lang === "en"')
		submit(tab, 'How do I request an excused absence?')
		wait_for(tab, '!!document.querySelector(".portal-reopen")')
		assert tab.js('document.querySelector(".portal-reopen").innerText') == button
		assert not tab.js('!!document.querySelector(".turn #portal-session")') and not model.inputs
		wait_for(tab, 'document.body.innerText.includes("I could not confirm the form.")')
		click(tab, '.portal-reopen')
		visible(tab, '수업 → 공인결석계 신청')
		visible(tab, shown)
		tab.goto('about:blank')


def test_saved_chat_offer_to_portal_and_back(chrome, tmp_path, monkeypatch):
	tab, _ = chrome
	calls = []
	model = Local()
	window = Window()
	window.rows = ['record-canary · 22 <img src=x>', 'unapproved-canary · 44']

	async def driver(question, steps, emit):
		calls.append(question)
		if len(calls) == 1:
			return {
				'type': 'done',
				'status': 'completed',
				'success': True,
				'answer': 'This needs your portal record.',
				'offer': 'student_records',
			}
		return {
			'type': 'done',
			'status': 'completed',
			'success': True,
			'completion': 'complete',
			'answer': 'Approved public research.',
			'evidence': [{'verdict': 'supported', 'read_ids': [1]}],
		}

	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	app = main.build_app(database=tmp_path / 'web.db', driver=driver, scope_check=False, private_interpreter=model)
	app.state.keepers = ()
	app.state.portal_factory = lambda: window
	with serve_app(app) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		click(tab, '[data-lang=en]')
		wait_for(tab, 'document.documentElement.lang === "en"')
		submit(tab, CREDITS)
		ready(tab, '#record-connect')
		assert len(calls) == 1 and not window.opened and model.inputs
		assert not tab.js('!!document.querySelector("#my-open, dialog#portal-session, input[type=password]")')
		assert tab.js('!!document.querySelector(".turn #portal-session")')
		assert tab.js('document.querySelector("#ask-text").checkVisibility()')
		draft(tab, 'followup-canary')
		assert 'followup-canary' not in str(model.inputs)
		visible(tab, '졸업 → 학업성적사정표')
		assert CREDITS in tab.js('document.body.innerText')
		click(tab, '.my-calendar summary')
		click(tab, '.my-calendar button')
		ready(tab, '#record-attach')
		click(tab, '#record-attach')
		visible(tab, 'Public answer and sources')
		assert len(calls) == 2 and calls[1].text == public_question('credit_audit', 'en')
		assert not calls[1].history and not calls[1].notices
		click(tab, '#record-review-first')
		visible(tab, 'You choose which lines to send after previewing them.')
		click(tab, '#record-signin-only')
		visible(tab, 'I’ll wait for your permission')
		assert tab.js('document.querySelector("#record-review-first").disabled')
		click(tab, '#record-signin-only')
		visible(tab, 'You choose which lines to send after previewing them.')
		assert tab.js('document.querySelector("#record-review-first:checked:enabled") !== null')
		click(tab, '#record-connect')
		visible(tab, 'Waiting for the demo portal')
		assert window.opened == 1 and not window.visits
		assert not tab.js('!!document.querySelector("#portal-session input, #portal-session textarea, #record-verify")')
		window.signed_in = True
		ready(tab, '#record-approve')
		assert tab.js('document.querySelector("#record-approve").disabled')
		assert tab.js('document.querySelectorAll("#portal-session img").length') == 0
		assert 'record-canary' not in str(model.inputs)
		click(tab, '.record-rows input')
		click(tab, '#record-approve')
		ready(tab, '#record-answer')
		click(tab, '.record-sources summary')
		visible(tab, 'record-canary')
		assert 'unapproved-canary' not in str(model.inputs) and 'Approved public research.' in str(model.inputs)
		assert not tab.js('!!document.querySelector("#portal-session img")')
		assert tab.js('document.querySelector("#ask-text").value') == 'followup-canary'
		assert 'followup-canary' not in str(model.inputs)
		click(tab, '#ask button[type=submit]')
		ready(tab, '#record-answer')
		visible(tab, 'followup-canary')
		assert tab.js('document.querySelector("#ask-text").value') == ''
		assert '22 credits' in tab.js('document.querySelector(".portal-history").innerText')
		assert len(window.visits) == 1 and len(calls) == 2
		assert 'canary' not in tab.js('JSON.stringify([localStorage,sessionStorage,history.state,location.href])')
		click(tab, '#my-close')
		wait_for(tab, 'document.querySelector("#portal-session").hidden')
		assert 'canary' not in tab.js('document.body.innerText')
		assert 'canary' not in tab.js("fetch('/api/conversations').then(r=>r.text())")
		tab.goto('about:blank')
	assert window.closed
	assert_absent_from_disk(tmp_path, b'record-canary', b'unapproved-canary', b'followup-canary')


@pytest.mark.parametrize('width,language', [(320, 'ko'), (395, 'en'), (1080, 'en')])
def test_web_record_sharing_as_an_alternative_in_both_languages(chrome, width, language, web_records):
	tab, _ = chrome
	app = web_records
	assert app.state.portal_factory is main.LivePortalBridge
	with serve_app(app) as base:
		tab.send('Emulation.setDeviceMetricsOverride', width=width, height=740, deviceScaleFactor=1, mobile=False)
		tab.goto(base, '!!document.querySelector("#ask-text")')
		click(tab, '[data-lang=' + language + ']')
		wait_for(tab, f'document.documentElement.lang === "{language}"')
		submit(tab, CREDITS)
		ready(tab, '#record-connect')
		visible(tab, '로그인하고 내 기록 확인하기' if language == 'ko' else 'Sign in and check my records')
		assert tab.js("""(() => {
			const box = document.querySelector('#ask-text');
			const rect = box.getBoundingClientRect();
			return box.checkVisibility() && !box.readOnly && !box.disabled && rect.width >= 120 &&
				rect.left >= 0 && rect.right <= innerWidth && rect.top >= 0 && rect.bottom <= innerHeight;
		})()""")
		assert not tab.js(
			'!!document.querySelector("#record-display, #record-sample, #record-portal-link, #portal-session input[type=password]")'
		)
		assert not tab.js('document.querySelector(".record-settings").open')
		click(tab, '.record-settings summary')
		click(tab, '#record-signin-only')
		assert tab.js('document.querySelector("#record-review-first").disabled')
		click(tab, '.record-alternatives > summary')
		click(tab, '.record-extra summary')
		field(tab, '#record-excerpt', '전체 부족학점 · 22\n전공 부족학점 · 6')
		click(tab, '#record-share')
		ready(tab, '#record-approve')
		visible(tab, '선택한 항목만 Google Gemini' if language == 'ko' else 'Only selected rows go to Google Gemini')
		click(tab, '.record-rows label:first-child input')
		click(tab, '#record-approve')
		ready(tab, '#record-answer')
		click(tab, '.record-sources summary')
		visible(tab, '직접 입력' if language == 'ko' else 'Your excerpt')
		assert tab.js('(()=>{const p=document.querySelector("#portal-session"); return p.scrollWidth<=p.clientWidth})()')
		assert app.state.portal_factory is main.LivePortalBridge
		tab.send('Input.dispatchKeyEvent', type='keyDown', key='Escape', code='Escape', windowsVirtualKeyCode=27)
		wait_for(tab, 'document.querySelector("#portal-session").hidden')
		assert not tab.js('document.body.innerText.includes("전공 부족학점")')
		tab.send('Emulation.clearDeviceMetricsOverride')
		tab.goto('about:blank')


def test_student_can_correct_an_intent_and_narrow_shared_rows_without_reopening(chrome, web_records):
	tab, _ = chrome
	app = web_records
	model = app.state.private_interpreter = Local()
	model.intent = 'General'
	window = Window()
	app.state.portal_factory = lambda: window
	with serve_app(app) as base:
		tab.goto(base, '!!document.querySelector("#ask-text")')
		click(tab, '[data-lang=en]')
		wait_for(tab, 'document.documentElement.lang === "en"')
		submit(tab, CREDITS)
		ready(tab, '#record-personal')
		assert not window.opened
		model.intent = 'Own'
		click(tab, '#record-personal')
		ready(tab, '#record-connect')
		assert CREDITS in tab.js('document.body.innerText')
		click(tab, '#record-connect')
		visible(tab, 'Waiting for the demo portal')
		click(tab, '#my-close')
		wait_for(tab, 'document.querySelector("#portal-session").hidden')
		submit(tab, CREDITS)
		ready(tab, '#record-connect')
		assert window.closed and not window.visits
		click(tab, '.record-extra summary')
		ready(tab, '#record-share')
		field(tab, 'textarea#record-excerpt', '전체 부족학점 22\n전공 부족학점 6')
		click(tab, '#record-share')
		ready(tab, '#record-approve')
		click(tab, '.record-rows label:first-child input')
		click(tab, '.record-rows label:last-child input')
		model.reading = Reading(evidence=[], reply='', result='Missing')
		model.source = 'Unknown'
		click(tab, '#record-approve')
		ready(tab, '#record-again')
		visible(tab, '전공 부족학점 6')
		click(tab, '#record-again')
		ready(tab, '#record-approve')
		click(tab, '.record-rows input')
		model.reading = Reading(evidence=[1], reply='22 credits remaining.', result='Direct')
		click(tab, '#record-approve')
		ready(tab, '#record-answer')
		click(tab, '.record-sources summary')
		visible(tab, 'Your excerpt')
		assert '전공 부족학점 6' not in tab.js('document.querySelector("#portal-session").innerText')
		click(tab, '#my-close')
		tab.goto('about:blank')


PROFESSOR = "What's Professor Michael's English speaking class like?"
TUESDAY = 'College English: Speaking A2 · 01분반 · 화1,2 · 마이클'
MONDAY = 'College English: Speaking A2 · 02분반 · 월1,2 · 마이클'
FAKE_RECORDS = """(replies => {
	const request = window.fetch;
	window.sent = [];
	window.replies = replies;
	window.fetch = async (url, init) => {
		const body = url === '/api/portal' ? JSON.parse(init.body) : null;
		if (body?.op !== 'records') return request(url, init);
		window.sent.push(body);
		const reply = window.replies.shift();
		if (reply.fail) return new Response('{}', {status: reply.fail});
		if (reply.hold) await new Promise(resolve => window.release = resolve);
		return new Response(JSON.stringify({result: reply, expires_in: 900}), {status: 200});
	};
})"""


def stage(name, question=PROFESSOR, **more):
	return {
		'stage': name,
		'step': '00000000-0000-4000-8000-000000000000',
		'connected': True,
		'mode': 'portal',
		'live': False,
		'demo': True,
		'question': question,
		# Whatever is asked next is about something else, and the talk before it moves up.
		'topic': question,
		'report': {'id': 'credit_audit', 'path': '졸업 → 학업성적사정표', 'en': 'Degree progress', 'automatic': True},
		'guides': [],
		**more,
	}


def choose(ask='Which class do you mean?', choices=(MONDAY, TUESDAY), **more):
	return stage('choose', ask=ask, choices=list(choices), **more)


def answered(text, question=PROFESSOR):
	return stage('answered', question, answer=text, evidence=[])


@pytest.fixture
def chooser(chrome, web_records):
	tab, _ = chrome
	web_records.state.private_interpreter = Local()
	web_records.state.portal_factory = Window
	with serve_app(web_records) as base:

		def start(*replies, language='en', width=1280):
			tab.send('Emulation.setDeviceMetricsOverride', width=width, height=800, deviceScaleFactor=1, mobile=False)
			tab.goto(base, '!!document.querySelector("#ask-text")')
			click(tab, f'[data-lang={language}]')
			wait_for(tab, f'document.documentElement.lang === "{language}"')
			tab.js(f'{FAKE_RECORDS}({json.dumps(replies)})')
			submit(tab, PROFESSOR)
			ready(tab, '#record-ask')
			return tab

		try:
			yield start
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')
			tab.goto('about:blank')


def conversation(tab):
	"""What the student reads in the panel, top to bottom."""
	return tab.js("""[...document.querySelectorAll('#portal-session :is(.my-question, .answer-body > p, .portal-previous)')]
		.filter(el => el.checkVisibility()).map(el => el.innerText)""")


def sent(tab):
	return tab.js('window.sent.map(({action, text, selected}) => ({action, text, selected}))')[1:]


def test_tapping_a_class_shows_it_as_the_students_answer(chooser):
	tab = chooser(choose(), {**answered('It meets twice a week.'), 'hold': True})
	assert not tab.js('!!document.querySelector("#portal-session h3")')
	assert tab.js('document.activeElement.id') in ('record-ask', 'ask-text')
	assert tab.js('[...document.querySelectorAll(".record-choices button")].map(el => el.innerText)') == [
		MONDAY,
		TUESDAY,
		'None of these',
	]
	visible(tab, 'Start over')
	click(tab, '#record-choice-1')
	visible(tab, 'Looking into that one…')
	assert conversation(tab) == ['Which class do you mean?', TUESDAY]
	assert not tab.js('document.querySelector(".record-choices").checkVisibility()')
	assert tab.js('document.querySelector("#ask button[type=submit]").disabled')
	tab.js('window.release()')
	ready(tab, '#record-answer')
	assert conversation(tab) == ['Which class do you mean?', TUESDAY, 'It meets twice a week.']
	assert sent(tab) == [{'action': 'pick', 'selected': [1]}]


def test_two_rounds_of_typed_and_tapped_answers_then_a_follow_up(chooser):
	follow = 'And who grades it?'
	tab = chooser(
		choose(),
		choose('Which section?', ['01분반', '02분반']),
		answered('It is graded on speaking.'),
		choose('Which term?', [], question=follow),
		answered('The professor does.', follow),
		answered('Attendance counts.', 'Attendance?'),
	)
	submit(tab, 'the Tuesday one')
	visible(tab, 'Which section?')
	ready(tab, '#record-choice-0')
	click(tab, '#record-choice-0')
	ready(tab, '#record-answer')
	first = ['Which class do you mean?', 'the Tuesday one', 'Which section?', '01분반', 'It is graded on speaking.']
	assert conversation(tab) == first
	submit(tab, follow)
	visible(tab, 'Which term?')
	ready(tab, '#record-ask')
	assert conversation(tab) == [*first, follow, 'Which term?']
	assert not tab.js('!!document.querySelector(".record-choices, #record-choice-none")')
	submit(tab, 'this one')
	visible(tab, 'The professor does.')
	ready(tab, '#record-answer')
	second = [*first, follow, 'Which term?', 'this one', 'The professor does.']
	assert conversation(tab) == second
	submit(tab, 'Attendance?')
	visible(tab, 'Attendance counts.')
	assert conversation(tab) == [*second, 'Attendance?', 'Attendance counts.']
	assert sent(tab) == [
		{'action': 'reply', 'text': 'the Tuesday one'},
		{'action': 'pick', 'selected': [0]},
		{'action': 'plan', 'text': follow},
		{'action': 'reply', 'text': 'this one'},
		{'action': 'plan', 'text': 'Attendance?'},
	]


def test_none_of_these_in_korean_sends_its_own_label(chooser):
	tab = chooser(choose('어떤 수업을 말씀하시는 거예요?'), choose('요일이나 시간을 알려 주실래요?', []), language='ko')
	click(tab, '#record-choice-none')
	visible(tab, '요일이나 시간을')
	ready(tab, '#record-ask')
	assert conversation(tab) == ['어떤 수업을 말씀하시는 거예요?', '이 중에 없어요', '요일이나 시간을 알려 주실래요?']
	assert sent(tab) == [{'action': 'reply', 'text': '이 중에 없어요'}]
	assert tab.js('document.querySelector("#ask-text").value') == ''


def test_a_typed_new_question_appears_once(chooser):
	other = 'How many credits do I still need?'
	tab = chooser(choose(), stage('consent', other), answered('22 credits.', other))
	submit(tab, other)
	ready(tab, '#record-connect')
	assert conversation(tab)[:2] == ['Which class do you mean?', other]
	assert tab.js(f'document.querySelector("#portal-session").innerText.split({json.dumps(other)}).length') == 2
	click(tab, '#record-connect')
	ready(tab, '#record-answer')
	assert conversation(tab) == ['Which class do you mean?', other, '22 credits.']


@pytest.mark.parametrize('typed', [True, False])
def test_a_failed_answer_is_retried_without_doubling(chooser, typed):
	tab = chooser(choose(), {'fail': 500}, answered('Found it.'))
	if typed:
		submit(tab, 'the Tuesday one')
	else:
		click(tab, '#record-choice-1')
	visible(tab, 'No response yet')
	said = 'the Tuesday one' if typed else TUESDAY
	assert conversation(tab) == ['Which class do you mean?']
	assert tab.js('document.querySelector(".record-choices").checkVisibility()')
	assert tab.js('document.querySelector("#ask-text").value') == (said if typed else '')
	click(tab, '#record-retry')
	ready(tab, '#record-answer')
	assert conversation(tab) == ['Which class do you mean?', said, 'Found it.']
	assert tab.js('document.querySelector("#ask-text").value') == ''
	assert tab.js('new Set(window.sent.slice(1).map(body => body.message_id)).size') == 1


def test_a_reply_over_2000_characters_is_not_sent(chooser):
	tab = chooser(choose())
	long = 'a' * 2001
	submit(tab, long)
	visible(tab, 'Use a short question')
	assert sent(tab) == []
	assert tab.js('document.querySelector("#ask-text").value') == long


def test_server_labels_are_plain_text_and_fit_a_narrow_phone(chooser):
	markup = '<img src=x onerror="window.pwned=1">'
	long = 'CollegeEnglishSpeaking' * 8
	tab = chooser(choose(markup, [markup, long]), answered(markup), width=360)
	assert conversation(tab) == [markup]
	assert tab.js('document.querySelector("#record-choice-0").innerText') == markup
	assert tab.js("""(() => {
		const panel = document.querySelector('#portal-session');
		return document.documentElement.scrollWidth <= innerWidth && panel.scrollWidth <= panel.clientWidth &&
			[...panel.querySelectorAll('.record-choices button')].every(el => {
				const box = el.getBoundingClientRect();
				return box.height >= 44 && box.right <= innerWidth && el.scrollWidth <= el.clientWidth;
			});
	})()""")
	click(tab, '#record-choice-0')
	ready(tab, '#record-answer')
	assert conversation(tab) == [markup, markup, markup]
	assert not tab.js('!!document.querySelector("#portal-session img") || !!window.pwned')


def test_a_vague_class_question_is_asked_back_and_answered_by_the_real_server(chrome, web_records, tmp_path):
	from tests.support.portal import ScriptedBrowser, link
	from tests.support.portal_classes import ASK, KEY, LABELS, LINES, PLAN, VAGUE, WHICH, Talker, syllabus_page

	app = web_records
	tab, _ = chrome
	model = app.state.private_interpreter = Talker(ASK, ASK, {'move': 'answer', 'keep': [1]}, kinds=['Answer'])
	model.reading = Reading(result='Direct', evidence=[1, 2], reply='Section 02 holds weekly debates.')
	window = ScriptedBrowser(link(KEY), syllabus_page(*LINES), syllabus_page(*LINES), syllabus_page(PLAN))
	window.signed_in = True
	app.state.portal_factory = lambda: window
	with serve_app(app) as base:
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			click(tab, '[data-lang=en]')
			wait_for(tab, 'document.documentElement.lang === "en"')
			submit(tab, VAGUE)
			ready(tab, '#record-connect')
			click(tab, '#record-connect')
			ready(tab, '#record-choice-1')
			assert tab.js('document.querySelector("#record-ask").textContent') == WHICH
			submit(tab, 'the one with debates')
			wait_for(tab, 'document.querySelectorAll(".record-thread .my-question").length === 1')
			ready(tab, '#record-choice-1')
			assert tab.js('document.querySelector("#record-choice-1").textContent') == LABELS[1]
			click(tab, '#record-choice-1')
			ready(tab, '#record-answer')
			assert tab.js('document.querySelector("#record-answer").textContent') == model.reading.reply
			assert [item['student'] for item in model.given('Reading')[-1]['asked_back']] == ['the one with debates', LINES[1]]
			assert tab.js('[...document.querySelectorAll(".record-thread .my-question")].map(e => e.textContent)') == [
				'the one with debates',
				LABELS[1],
			]
			assert_absent_from_disk(tmp_path, b'the one with debates', b'weekly debates')
		finally:
			tab.goto('about:blank')


def test_portal_permissions_follow_the_students_choice_before_any_connection(chrome, web_records):
	tab, _ = chrome
	window = Window()
	web_records.state.private_interpreter = Local()
	web_records.state.portal_factory = lambda: window
	with serve_app(web_records) as base:
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			click(tab, '[data-lang=en]')
			wait_for(tab, "document.documentElement.lang === 'en'")
			submit(tab, CREDITS)
			ready(tab, '#record-connect')
			if not tab.js("document.querySelector('.record-settings').open"):
				click(tab, '.record-settings summary')
			ready(tab, '#record-review-first')
			click(tab, '#record-review-first')
			visible(tab, 'You choose which lines to send after previewing them.')
			assert tab.js("document.querySelector('#record-connect').textContent") == 'Sign in and review rows'
			click(tab, '#record-signin-only')
			visible(tab, 'I’ll wait for your permission')
			assert tab.js("document.querySelector('#record-connect').textContent") == 'Sign in only'
			assert tab.js("document.querySelector('#record-review-first').disabled")
			click(tab, 'bufs-permission [data-action=deny]')
			wait_for(tab, "document.querySelector('#portal-session').hidden")
			assert not window.opened and not window.visits
		finally:
			tab.goto('about:blank')


def test_deny_after_sign_in_disconnects_without_reading_a_report(chrome, web_records):
	tab, _ = chrome
	window = Window()
	web_records.state.portal_factory = lambda: window
	with serve_app(web_records) as base:
		try:
			tab.send('Emulation.setDeviceMetricsOverride', width=320, height=640, deviceScaleFactor=1, mobile=True)
			tab.goto(base, '!!document.querySelector("#ask-text")')
			click(tab, '[data-lang=ko]')
			wait_for(tab, "document.documentElement.lang === 'ko'")
			submit(tab, CREDITS)
			ready(tab, '#record-signin-only')
			click(tab, '#record-signin-only')
			visible(tab, '기록을 Gemini로 보내지 않아요.')
			click(tab, '#record-connect')
			ready(tab, '#record-continue')
			window.signed_in = True
			ready(tab, '#record-connect')
			visible(tab, '거절하고 연결 해제')
			assert window.opened == 1 and not window.visits
			assert tab.js("((card) => card.scrollWidth <= card.clientWidth)(document.querySelector('bufs-permission'))")
			tab.js("document.querySelector('bufs-permission [data-action=deny]').scrollIntoView({block:'center'})")
			tap(tab, 'bufs-permission [data-action=deny]')
			wait_for(tab, "document.querySelector('#portal-session').hidden")
		finally:
			tab.send('Emulation.clearDeviceMetricsOverride')
			tab.goto('about:blank')
	assert window.closed and not window.visits


def test_a_form_opened_while_permission_files_load_is_protected(chrome, web_records):
	tab, _ = chrome
	release = threading.Event()
	window = Window()
	web_records.state.portal_factory = lambda: window

	async def delayed_style(request):
		assert await asyncio.to_thread(release.wait, 15)
		return Response('', media_type='text/css')

	web_records.router.routes.insert(0, Route('/static/components/sign_in/permission-grant.css', delayed_style))
	with serve_app(web_records) as base:
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			click(tab, '[data-lang=en]')
			wait_for(tab, "document.documentElement.lang === 'en'")
			submit(tab, CREDITS)
			visible(tab, 'Loading permission details…')
			# The other window now has an unfinished form. Starting here would discard it.
			with another_tab(tab, base) as other:
				other.js("""window.formCheck = new BroadcastChannel('portal-reset');
					window.formCheck.onmessage = event => { if (event.data === 'form?') window.formCheck.postMessage('form-open'); };
					true""")
				release.set()
				wait_for(tab, "!!document.querySelector('#my-take-over, #record-connect')")
				assert tab.js("document.querySelector('#my-take-over')?.checkVisibility()")
				assert tab.js("document.querySelector('#record-connect') === null")
				assert not window.opened
				click(tab, '#my-close')
		finally:
			release.set()
			tab.goto('about:blank')


def test_nothing_written_while_the_permission_files_load_ends_up_in_the_public_chat(chrome, web_records):
	tab, _ = chrome
	release = threading.Event()

	async def delayed_style(request):
		assert await asyncio.to_thread(release.wait, 15)
		return Response('', media_type='text/css')

	web_records.router.routes.insert(0, Route('/static/components/sign_in/permission-grant.css', delayed_style))
	with serve_app(web_records) as base:
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			click(tab, '[data-lang=en]')
			wait_for(tab, "document.documentElement.lang === 'en'")
			submit(tab, CREDITS)
			visible(tab, 'Loading permission details…')
			draft(tab, 'early-canary')
			assert tab.js('document.querySelector("#ask-text").value') == ''
			release.set()
			ready(tab, '#record-connect')
			draft(tab, 'private-canary')
			assert tab.js('document.querySelector("#ask-text").value') == 'private-canary'
			click(tab, '#my-close')
			wait_for(tab, "document.querySelector('#portal-session').hidden")
			assert tab.js('document.querySelector("#ask-text").value') == ''
			draft(tab, 'a public question')
			assert tab.js('document.querySelector("#ask-text").value') == 'a public question'
		finally:
			release.set()
			tab.goto('about:blank')


def test_a_slow_script_that_does_not_define_the_card_never_opens_a_sign_in(chrome, web_records):
	tab, _ = chrome
	window = Window()
	web_records.state.portal_factory = lambda: window
	release = threading.Event()

	async def incomplete_script(request):
		assert await asyncio.to_thread(release.wait, 15)
		return Response('', media_type='text/javascript')

	web_records.router.routes.insert(0, Route('/static/components/sign_in/permission-grant.js', incomplete_script))
	with serve_app(web_records) as base:
		try:
			tab.goto(base, '!!document.querySelector("#ask-text")')
			click(tab, '[data-lang=ko]')
			wait_for(tab, "document.documentElement.lang === 'ko'")
			submit(tab, CREDITS)
			visible(tab, '접근 권한 안내를 불러오고 있어요…')
			release.set()
			visible(tab, '접근 권한 안내를 불러오지 못했어요.')
			assert tab.js("document.querySelector('#record-connect') === null")
			click(tab, '#my-close')
			wait_for(tab, "document.querySelector('#portal-session').hidden")
			assert not window.opened
		finally:
			release.set()
			tab.goto('about:blank')


@pytest.mark.parametrize('blocked', ['js', 'css'])
def test_public_chat_skips_permission_files_and_a_failed_load_can_be_retried(chrome, web_records, blocked):
	tab, _ = chrome
	window = Window()
	web_records.state.portal_factory = lambda: window
	with serve_app(web_records) as base:
		tab.send('Network.enable')
		tab.send('Network.setCacheDisabled', cacheDisabled=True)
		try:
			tab.goto(base, 'document.readyState === "complete" && !!document.querySelector("#ask-text")')
			click(tab, '[data-lang=en]')
			wait_for(tab, "document.documentElement.lang === 'en'")
			assert not tab.js("performance.getEntriesByType('resource').some(item => item.name.includes('permission-grant.'))")
			tab.send('Network.setBlockedURLs', urls=[f'*/static/components/sign_in/permission-grant.{blocked}*'])
			submit(tab, CREDITS)
			visible(tab, 'Couldn’t load the permission card.')
			assert tab.js("document.querySelector('#record-connect') === null")
			assert not window.opened
			tab.send('Network.setBlockedURLs', urls=[])
			click(tab, '#my-retry')
			ready(tab, '#record-connect')
			visible(tab, 'Allow access to your student records?')
			assert tab.js("document.querySelectorAll('head script[src*=permission-grant]').length") == 1
			assert tab.js("document.querySelectorAll('head link[href*=permission-grant]').length") == 1
			click(tab, 'bufs-permission [data-action=deny]')
			wait_for(tab, "document.querySelector('#portal-session').hidden")
			assert not window.opened and not window.visits
		finally:
			tab.send('Network.setBlockedURLs', urls=[])
			tab.send('Network.setCacheDisabled', cacheDisabled=False)
			tab.send('Network.disable')
			tab.goto('about:blank')
