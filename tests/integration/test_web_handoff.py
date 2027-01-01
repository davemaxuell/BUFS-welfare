"""Offline end-to-end check of the sign-in display and browser worker. No student login."""

import shutil
import subprocess
import time

import pytest

from app.features.student_portal.bridge import LivePortalBridge
from app.features.student_portal.container.catalog import REPORTS
from app.features.student_portal.reasoning import Reading
from tests.support.chat_page import serve_app, visit_chat
from tests.support.portal import CREDITS, Planner, press
from tests.support.portal_forms import GOAL, OPEN_FORM, WORK, Helper, entry
from tests.support.portal_pages import PAGES, PRACTICE

pytestmark = [pytest.mark.browser, pytest.mark.docker]

# No real website is reachable in this test container. Neither the two-step
# challenge nor the retry form uses credentials.
SCRIPT = """
import asyncio
from app.features.student_portal.container import live,worker
from app.features.student_portal.container.catalog import HOME
LOGIN = 'https://login.bufs.ac.kr/fixture'
class Campus(live.UniversityPortal):
    async def prepare_context(self):
        self.returned_from_test = False
        async def fixture(route):
            url = route.request.url
            if url == HOME and not self.returned_from_test:
                body = f'<button onclick="location.href={LOGIN!r}">통합로그인</button>'
            elif url == LOGIN and RETRY:
                body = '''<form action="/retry" method="post">
                  <input required pattern="Demo7!WESTsouth8560" autocomplete="off"
                    style="position:fixed;inset:0;width:100%;height:100%">
                </form>'''
            elif url == 'https://login.bufs.ac.kr/retry' and RETRY and route.request.method == 'POST':
                self.returned_from_test = True
                body = f'''<button style="position:fixed;inset:0"
                    onclick="if(confirm('Fictional confirmation')) location.href={HOME!r};
                             else this.disabled=true">Continue</button>
                    <script>alert('Fictional retry notice')</script>'''
            elif url == LOGIN:
                self.returned_from_test = True
                body = f'''<button style="position:fixed;inset:0;background:#cceeff"
                    onclick="if (this.dataset.ok) location.href={HOME!r}; else {{
                        this.dataset.ok=1; this.innerText='Continue after challenge'; this.style.background='#eeccaa'
                    }}">Fictional step</button>'''
            elif url == HOME:
                body = FIRST
            elif url == FORM:
                body = EVALUATION
                if route.request.method == 'POST':
                    body = body.replace('미완료', '완료') + "<script>alert('저장되었습니다.')</script>"
            elif url == 'https://m.bufs.ac.kr/GRAD/GRAD4010.ASPX?mc=1036':
                body = REPORT if route.request.method == 'POST' else INQUIRY
            else:
                return await route.abort()
            await route.fulfill(content_type='text/html; charset=utf-8',body=body)
        await self.context.route('**/*',fixture)
        await super().prepare_context()
live.UniversityPortal = Campus
asyncio.run(worker.run())
"""


class OfflineBrowser(LivePortalBridge):
	retry = False

	def container_args(self):
		body = (PAGES / 'home.html').read_text(encoding='utf-8')
		body = body.replace('/report.html', '/GRAD/GRAD4010.ASPX?mc=1036')
		inquiry = (PRACTICE / 'inquiry.html').read_text(encoding='utf-8')
		report = (PRACTICE / 'sheets.html').read_text(encoding='utf-8')
		evaluation = (PRACTICE / 'evaluation.html').read_text(encoding='utf-8')
		form = REPORTS['course_evaluation']
		body += f'<div class="navbar-nav"><a href="{form.address}">{form.title}</a></div>'
		data = f'EVALUATION = {evaluation!r}\nFORM = {"https://m.bufs.ac.kr" + form.address!r}\n'
		data += f'FIRST = {body!r}\nINQUIRY = {inquiry!r}\nREPORT = {report!r}\nRETRY = {self.retry!r}\n'
		return [*super().container_args()[:-1], '--network=none', self.image, 'python', '-u', '-c', data + SCRIPT, '--live']


def type_fixture_label(page, canvas):
	# The offline form advances only if Chromium received the exact label.
	# Playwright doesn't toggle the OS lock keys, so supply the same resolved
	# key, physical code and lock state that the viewer receives on Windows.
	def stroke(code, key, **state):
		for event in ('keydown', 'keyup'):
			canvas.dispatch_event(event, {'code': code, 'key': key, **state})

	for key in ['Shift+KeyD', 'e', 'm', 'o', '7', 'Shift+Digit1']:
		page.keyboard.press(key)
	stroke('CapsLock', 'CapsLock', modifierCapsLock=True)
	for letter in 'WEST':
		stroke('Key' + letter, letter, modifierCapsLock=True)
	stroke('CapsLock', 'CapsLock', modifierCapsLock=False)
	for letter in 'south':
		page.keyboard.press(letter)
	for digit in '8560':
		stroke('Numpad' + digit, digit, location=3, modifierNumLock=True)


@pytest.mark.parametrize('retry', [False, True], ids=['challenge', 'retry-page-alert-and-confirmation'])
def test_interactive_confirmation_automatically_returns_to_the_original_question(web_records, retry, monkeypatch):
	sync_playwright = pytest.importorskip('playwright.sync_api').sync_playwright
	if (
		not shutil.which('docker')
		or subprocess.run(['docker', 'image', 'inspect', LivePortalBridge.image], capture_output=True, timeout=20).returncode
	):
		pytest.skip('Build the isolated display image to run this offline acceptance check.')
	app = web_records
	assert app.state.portal_factory is LivePortalBridge
	monkeypatch.setattr(OfflineBrowser, 'retry', retry)
	app.state.portal_factory = OfflineBrowser
	model = app.state.private_interpreter = Planner(
		press('button 조회'), {**press('button 다음 페이지'), 'keep': [2, 3]}, {'move': 'answer', 'keep': [2, 3]}
	)
	with serve_app(app) as base, sync_playwright() as pw:
		browser = pw.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True)
		page = browser.new_page(viewport={'width': 1200, 'height': 980})
		try:
			visit_chat(page, base)
			page.locator('[data-lang=en]').evaluate('(el)=>el.click()')
			page.locator('#ask-text').fill(CREDITS)
			page.locator('#ask').evaluate('(el)=>el.requestSubmit()')
			page.locator('#record-connect').click()
			view = page.frame_locator('#record-display')
			view.locator('canvas').wait_for()
			view.locator('#status').wait_for(state='hidden')
			assert len(browser.contexts[0].pages) == 1
			assert not page.locator('input[type=password]').count()
			# Drafting in the parent page must not type into Chromium, submit a
			# second turn, or remount the browser that is waiting for the student.
			box = page.locator('#ask-text')
			assert box.is_visible() and box.is_editable()
			awaiting = page.locator('#ask button[type=submit]')
			awaiting_draft = 'private-draft-canary'
			box.fill(awaiting_draft)
			box.press('Enter')
			assert awaiting.is_disabled() and box.input_value() == awaiting_draft
			assert view.locator('canvas').is_visible()
			page.locator('#record-continue').click()
			page.get_by_text('Check the BUFS window for a message or verification step.', exact=False).wait_for()
			# The remote display must actually deliver each click to Chromium.
			canvas = view.locator('canvas')
			canvas.click()
			if retry:
				type_fixture_label(page, canvas)
				page.keyboard.press('Enter')
				page.wait_for_timeout(850)
				page.keyboard.press('Enter')
				page.wait_for_timeout(400)
				# Clicking opens a native confirmation. Automatically declining
				# it permanently disables the fixture's only continuation.
				canvas.click()
			page.wait_for_timeout(850)
			assert not [name for name, _ in model.inputs if name in ('MenuChoice', 'Reading')]
			# The student confirms in the remote view, without another chat step.
			page.keyboard.press('Enter')
			page.locator('#record-answer').wait_for()
			assert not page.locator('#record-display').count()
			assert '22 credits' in page.locator('#record-answer').inner_text()
			assert box.input_value() == awaiting_draft and awaiting.is_enabled()
			assert page.locator('.answer-body > #record-answer').is_visible()
			assert not page.locator('.record-fact').first.is_visible()
			page.locator('.record-sources summary').click()
			page.locator('.record-sources').get_by_text('BUFS student portal').first.wait_for()
			assert page.locator('#portal-session').inner_text().find('BUFS student portal') != -1
			assert 'canary' not in str(model.inputs)
			assert not any('부족학점' in line for line in model.given('Offered')[0]['lines'].values())
			assert [data['rows'] for data in model.given('Reading')] == [
				{'1': '전체 부족학점 · 22', '2': '전공 부족학점 · 5', '3': '신청학점 · 12'}
			]
			assert not model.given('MenuChoice')
			storage = page.evaluate('JSON.stringify([localStorage,sessionStorage])')
			assert '전체 부족학점' not in storage and awaiting_draft not in storage
			page.locator('#my-close').click()
			page.locator('#portal-session').wait_for(state='hidden')
			assert box.is_editable() and box.input_value() == ''
		finally:
			browser.close()
	assert not app.state.private_sessions.active


def test_the_student_sends_the_filled_form_on_the_real_page(web_records):
	sync_playwright = pytest.importorskip('playwright.sync_api').sync_playwright
	if (
		not shutil.which('docker')
		or subprocess.run(['docker', 'image', 'inspect', LivePortalBridge.image], capture_output=True, timeout=20).returncode
	):
		pytest.skip('Build the isolated display image to run this offline acceptance check.')
	app = web_records
	app.state.portal_factory = OfflineBrowser
	model = app.state.private_interpreter = Helper(
		OPEN_FORM,
		{'move': 'ask', 'text': 'How was each point for you?', 'fields': [GOAL, WORK]},
		{'move': 'fill', 'entries': [entry(GOAL, 1), entry(WORK, 2)]},
		{'move': 'hand', 'text': 'Check your answers, then press 저장.'},
		{'move': 'answer', 'keep': []},
		effects=['Shows'],
		origins=[['Said', 'Said']],
		readings=[Reading(result='Direct', evidence=[2], reply='The portal says it was saved.')],
	)
	model.intent, model.source = 'Fill', 'course_evaluation'
	with serve_app(app) as base, sync_playwright() as pw:
		browser = pw.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True)
		page = browser.new_page(viewport={'width': 1200, 'height': 1100})
		page.set_default_timeout(15000)
		try:
			visit_chat(page, base)
			page.locator('[data-lang=en]').evaluate('(el)=>el.click()')
			page.locator('#ask-text').fill(CREDITS)
			page.locator('#ask').evaluate('(el)=>el.requestSubmit()')
			page.locator('#record-connect').click()
			canvas = page.frame_locator('#record-display').locator('canvas')
			canvas.wait_for()
			page.frame_locator('#record-display').locator('#status').wait_for(state='hidden')
			canvas.click()
			page.wait_for_timeout(850)
			page.keyboard.press('Enter')
			page.locator('.record-places').wait_for()
			page.locator('#ask-text').fill('Very clear, and the assignments were average')
			page.locator('#ask').evaluate('(el)=>el.requestSubmit()')
			page.locator('#record-done').wait_for()
			canvas.wait_for()
			page.frame_locator('#record-display').locator('#status').wait_for(state='hidden')
			assert [item.strip() for item in page.locator('.form-window .record-form strong').all_text_contents()] == [
				'매우 그렇다',
				'보통이다',
			]
			# The student's own click on 저장, then their answers to the two message boxes of the page.
			canvas.click(position={'x': 28, 'y': 622})
			page.wait_for_timeout(600)
			page.keyboard.press('Enter')
			page.wait_for_timeout(900)
			page.keyboard.press('Enter')
			page.wait_for_timeout(300)
			page.locator('#record-done').click()
			# The window leaves first, and the page once it is known that something was sent.
			page.locator('#record-display').wait_for(state='detached')
			page.locator('#record-answer').wait_for()
			assert page.locator('#record-answer').inner_text() == 'The portal says it was saved.'
			told = model.given('Offered')[-1]
			assert '저장되었습니다.' in told['messages'] and any('평가여부 완료' in line for line in told['lines'].values())
			# Closed together with its browser, the page can lose the goodbye that ends the session.
			page.close()
			deadline = time.monotonic() + 10
			while app.state.private_sessions.active and time.monotonic() < deadline:
				time.sleep(0.05)
		finally:
			browser.close()
	assert not app.state.private_sessions.active
