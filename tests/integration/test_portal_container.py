"""One form from the first question to the student's own press, in the real container: its Chromium, display and keyboard.

The agent fills the form in, and only the press of the student sends it. The practice portal runs inside the container, so
nothing real is asked.
"""

import base64
import json
import shutil
import subprocess
import zlib
from pathlib import Path

import pytest

from app import main
from app.features.notices import routes as notices_routes
from app.features.student_portal.bridge import LivePortalBridge
from app.features.student_portal.reasoning import Reading
from tests.support.chat_page import assert_absent_from_disk, serve_app, visit_chat
from tests.support.portal_forms import Helper, entry
from tests.support.practice import portal as practice

pytestmark = [pytest.mark.browser, pytest.mark.docker]

PHONE, HOLDER = '010-1234-5678', '김예금'
AT = 'el => { const at = el.getBoundingClientRect(); return [at.x, at.y, at.width / el.width]; }'


@pytest.fixture
def offline():
	"""The real container with the practice portal inside it instead of a network."""
	code = Path(practice.__file__).read_text(encoding='utf-8') + '\nasyncio.run(run())\n'
	packed = base64.b85encode(zlib.compress(code.encode('utf-8'), 9)).decode()
	opened = []

	class Offline(LivePortalBridge):
		def container_args(self):
			opened.append(self.name)
			unpack = f'import base64, zlib; exec(zlib.decompress(base64.b85decode({packed!r})).decode("utf-8"))'
			return [*super().container_args()[:-1], '--network=none', self.image, 'python', '-u', '-c', unpack]

	return Offline, opened


class Student:
	"""Someone at a computer or with a phone who sees only the picture of the page."""

	def __init__(self, page, opened, phone):
		self.page, self.opened, self.phone = page, opened, phone
		self.view = page.frame_locator('#record-display')
		self.touch = page.context.new_cdp_session(page)

	def told(self, path):
		return json.loads(subprocess.run(['docker', 'exec', self.opened[0], 'cat', path], capture_output=True, timeout=20).stdout)

	def look(self):
		self.view.locator('#display canvas').wait_for()
		self.view.locator('#status').wait_for(state='hidden')
		self.page.wait_for_timeout(1500)

	def scroll(self, x, y):
		if not self.phone:
			self.page.mouse.move(x, y)
			return self.page.mouse.wheel(0, 200)
		for i in range(9):
			points = [{'x': x, 'y': y - 25 * i}]
			self.touch.send('Input.dispatchTouchEvent', {'type': 'touchMove' if i else 'touchStart', 'touchPoints': points})
			self.page.wait_for_timeout(20)
		self.touch.send('Input.dispatchTouchEvent', {'type': 'touchEnd', 'touchPoints': []})

	def press(self, name):
		box = self.page.locator('#record-display').bounding_box()
		left, top, scale = self.view.locator('#display canvas').evaluate(AT)
		for _ in range(8):
			x, y, width, height = self.told(practice.PLACES)[name]
			across, down = box['x'] + left + (x + width / 2) * scale, top + (y + height / 2) * scale
			if down < box['height'] - 20:
				break
			self.scroll(box['x'] + box['width'] / 2, box['y'] + box['height'] * 0.7)
			self.page.wait_for_timeout(1400)
		(self.page.touchscreen.tap if self.phone else self.page.mouse.click)(across, box['y'] + down)
		self.page.wait_for_timeout(700)

	def write(self, name, text):
		"""Only a keyboard with plain letters sends keys. A phone and a Korean keyboard hand over finished text."""
		self.press(name)
		if self.phone or not text.isascii():
			self.page.keyboard.insert_text(text)
		else:
			self.page.keyboard.type(text, delay=40)
		self.page.wait_for_timeout(500)

	def agree(self):
		"""The box of the browser itself stands at the top of the picture."""
		self.page.touchscreen.tap(329, 133) if self.phone else self.page.keyboard.press('Enter')
		self.page.wait_for_timeout(1500)


@pytest.mark.parametrize('phone', [False, True], ids=['computer', 'phone'])
def test_only_the_press_of_the_student_sends_the_form(tmp_path, monkeypatch, offline, phone):
	sync_playwright = pytest.importorskip('playwright.sync_api').sync_playwright
	if (
		not shutil.which('docker')
		or subprocess.run(['docker', 'image', 'inspect', LivePortalBridge.image], capture_output=True, timeout=20).returncode
	):
		pytest.skip(f'Build {LivePortalBridge.image} to run this offline check.')
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})

	async def driver(question, steps, emit):
		return {'type': 'done', 'success': True, 'offer': 'student_records', 'portal_only': True, 'answer': 'Portal.'}

	model = Helper(
		{'move': 'use', 'press': 'link 휴학신청'},
		{'move': 'ask', 'text': '어떤 휴학인지와 사유를 알려 주세요.', 'fields': ['휴학구분', '휴학사유']},
		{'move': 'fill', 'entries': [entry('휴학구분', 2), entry('휴학사유', text='개인 사정')]},
		{'move': 'hand', 'text': '나머지를 직접 입력하고 신청 버튼을 눌러 주세요.'},
		origins=[['Said', 'Said']],
	)
	model.intent, model.source = 'Fill', 'leave'
	model.reading = Reading(evidence=[1], reply='휴학 신청이 접수되었어요.', result='Direct')
	factory, opened = offline
	app = main.build_app(database=tmp_path / 'web.db', driver=driver, private_interpreter=model)
	app.state.keepers, app.state.portal_factory = (), factory
	size = {'width': 390, 'height': 844} if phone else {'width': 1440, 'height': 900}
	with serve_app(app) as base, sync_playwright() as pw:
		browser = pw.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True)
		page = browser.new_context(viewport=size, has_touch=phone, is_mobile=phone).new_page()
		page.set_default_timeout(45000)
		student, sent = Student(page, opened, phone), lambda: student.told(practice.SENT)

		def say(text):
			page.locator('#ask-text').fill(text)
			page.locator('#ask').evaluate('el => el.requestSubmit()')

		try:
			visit_chat(page, base)
			page.locator('[data-lang=ko]').evaluate('el => el.click()')
			say('다음 학기 휴학 신청서 같이 써 줘')
			page.locator('#record-connect').click()
			student.look()
			student.write('number', '20990001')
			student.write('secret', practice.PASSWORD)
			page.keyboard.press('Enter')
			page.locator('#record-ask').wait_for()
			say('일반휴학이고 사유는 개인 사정이에요')
			window = page.locator('dialog.form-window[open]')
			window.wait_for()
			student.look()
			assert '일반휴학' in window.inner_text() and '개인 사정' in window.inner_text()
			window.locator('#record-done').click()
			window.locator('.form-window-unsent').wait_for()
			student.look()
			student.write('phone', PHONE)
			student.write('holder', HOLDER)
			student.press('agree')
			assert sent() == []
			student.press('send')
			assert sent() == []
			student.agree()
			answers = {'kind': '일반휴학', 'why': '개인 사정', 'phone': PHONE, 'holder': HOLDER, 'agree': '1', 'send': '1'}
			assert sent() == [['POST', practice.FORM, answers]]
			student.agree()
			window.locator('#record-done').click()
			page.locator('#record-answer').filter(has_text='접수되었어요').wait_for()
			assert len(sent()) == 1
			page.locator('#my-close').click()
			page.locator('#portal-session').wait_for(state='hidden')
		finally:
			browser.close()
			for name in opened:
				subprocess.run(['docker', 'rm', '-f', name], capture_output=True, timeout=30)
	# Gemini and the database never get what the student typed on the page.
	private = (PHONE, HOLDER, practice.STUDENT, practice.PASSWORD)
	assert '접수되었습니다' in str(model.inputs) and not [words for words in private if words in str(model.inputs)]
	assert_absent_from_disk(tmp_path, *(words.encode() for words in private))
