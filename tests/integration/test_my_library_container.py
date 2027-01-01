"""The library card with the real sign-in container: its Chromium, its display and its policy, without a network.

Two earlier mistakes showed only in a real image. The practice library runs inside the container, so nothing real is asked.
"""

import base64
import json
import shutil
import subprocess
import zlib
from datetime import datetime
from pathlib import Path

import pytest

from app import main
from app.features.library import demo
from app.features.library.bridge import LiveLibrary
from app.features.library.container.site import ADDRESSES
from app.features.notices import routes as notices_routes
from tests.support.chat_page import assert_absent_from_disk, serve_app, visit_chat
from tests.support.library import CHANGES, NEARLY, RISKY, SEND, tries, write_certificate
from tests.support.practice import library as fiction

pytestmark = [pytest.mark.browser, pytest.mark.docker]

REPORT = '/tmp/practice.json'
# What the practice page asks for right after it has drawn the student's name.
DRAWN = ('/greeted', '?activity=')
SCRIPT = """
import asyncio
from pathlib import Path
from app.features.library.container import window, worker
Path('/tmp/practice.pem').write_text(CERTIFICATE)
practice = Practice('/tmp/practice.pem', ANSWERS)
practice.second = True
stopped = []
def report():
    Path(REPORT).write_text(json.dumps({'seen': practice.seen, 'watched': practice.watched, 'stopped': stopped}))
class Window(window.SignIn):
    async def launch(self, driver):
        practice.watch = lambda: self.display.alive
        return led(await super().launch(driver), practice)
    async def connect(self, state):
        return await self.driver.request.new_context(storage_state=state, **through(practice))
    async def open(self):
        await super().open()
        stopped.extend(await self.page.evaluate(SEND, [[method, window.HOME + address] for method, address in ATTEMPTS]))
        report()
    async def get(self, path):
        found = await super().get(path)
        report()
        return found
worker.SignIn = Window
asyncio.run(worker.run())
"""


@pytest.fixture
def offline(tmp_path):
	"""The real container, with a practice library inside it instead of a network."""
	attempts = [request for address in CHANGES for request in tries(address) if request[0] in ('POST', 'DELETE')]
	attempts += NEARLY + [('GET', address) for address in RISKY]
	held = {
		'CERTIFICATE': write_certificate(tmp_path / 'practice.pem').read_text(),
		'ANSWERS': demo.answers(),
		'ATTEMPTS': attempts,
		'SEND': SEND,
		'REPORT': REPORT,
	}
	code = Path(fiction.__file__).read_text(encoding='utf-8') + ''.join(f'{name} = {value!r}\n' for name, value in held.items())
	# Packed, because eight days of rooms are far longer than Windows lets a command line be.
	packed = base64.b85encode(zlib.compress((code + SCRIPT).encode('utf-8'), 9)).decode()
	unpack = f'import base64, zlib; exec(zlib.decompress(base64.b85decode({packed!r})).decode("utf-8"))'
	opened = []

	class Offline(LiveLibrary):
		def container_args(self):
			opened.append(self.name)
			arguments = super().container_args()
			return [*arguments[:-1], '--network=none', self.image, 'python', '-u', '-c', unpack]

	return Offline, opened, len(attempts)


def test_a_student_signs_in_and_sees_their_loans(tmp_path, monkeypatch, offline):
	sync_playwright = pytest.importorskip('playwright.sync_api').sync_playwright
	if (
		not shutil.which('docker')
		or subprocess.run(['docker', 'image', 'inspect', LiveLibrary.image], capture_output=True, timeout=20).returncode
	):
		pytest.skip(f'Build {LiveLibrary.image} to run this offline check.')
	monkeypatch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})

	async def driver(question, steps, emit):
		return {'type': 'done', 'success': True, 'offer': 'library', 'portal_only': True, 'answer': 'Library.'}

	factory, opened, attempts = offline
	app = main.build_app(database=tmp_path / 'web.db', driver=driver)
	app.state.keepers, app.state.library_factory = (), factory
	with serve_app(app) as base, sync_playwright() as pw:
		browser = pw.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True)
		page = browser.new_page(viewport={'width': 1200, 'height': 1000})
		page.set_default_timeout(60000)
		try:
			visit_chat(page, base)
			page.locator('[data-lang=ko]').evaluate('(el)=>el.click()')
			page.locator('#ask-text').fill('빌린 책 언제까지 반납해야 해?')
			page.locator('#ask').evaluate('(el)=>el.requestSubmit()')
			page.locator('#record-connect').click()
			view = page.frame_locator('#record-display')
			view.locator('canvas').wait_for()
			view.locator('#status').wait_for(state='hidden')
			assert not page.locator('input[type=password]').count()

			def enter(*fields):
				for i, text in enumerate(fields):
					if i:
						page.keyboard.press('Tab')
					page.keyboard.type(text, delay=60)
				page.keyboard.press('Enter')
				page.wait_for_timeout(1500)

			view.locator('canvas').click(position={'x': 700, 'y': 8})
			page.keyboard.press('Tab')
			page.screenshot(path=tmp_path / 'form.png')
			enter('fictional-id', fiction.PASSWORD)
			page.screenshot(path=tmp_path / 'second.png')
			# The second check opened, so the picture is still there and nothing was read.
			assert view.locator('canvas').is_visible()
			enter(fiction.CODE)
			page.get_by_text('등대지기의 한국어 수업').wait_for()
			page.screenshot(path=tmp_path / 'loans.png')
			assert not page.locator('#record-display').count()
			page.locator('.lib-tabs [data-tab=rooms]').click()
			page.get_by_text('스터디룸 12 (PC)').first.wait_for()
			page.screenshot(path=tmp_path / 'rooms.png')
			assert len(opened) == 1
			told = subprocess.run(['docker', 'exec', opened[0], 'cat', REPORT], capture_output=True, timeout=20, check=True)
			report = json.loads(told.stdout)
			left = subprocess.run(
				['docker', 'exec', opened[0], 'sh', '-c', 'cat /proc/[0-9]*/comm'], capture_output=True, timeout=20
			)
			assert fiction.STUDENT not in page.content() and fiction.TOKEN not in page.content()
			page.locator('#my-close').click()
			page.locator('#portal-session').wait_for(state='hidden')
		finally:
			browser.close()
	assert len(report['stopped']) == attempts and all(report['stopped'])
	changes = [request for request in report['seen'] if request[0] != 'GET']
	assert changes == [['POST', '/pyxis-api/api/login']] * 2
	reads = [
		address
		for method, address in report['seen']
		if method == 'GET'
		and address.startswith('/pyxis-api/')
		and '/api/' in address
		and not address.endswith(DRAWN)
		# The addresses that the guard check inside the window tries.
		and address not in {risky for _, risky in NEARLY} | set(RISKY)
	]
	today = datetime.now(demo.KST).date().isoformat()
	assert set(reads) == {address.format(day=today) for address in ADDRESSES.values()}
	drawn = [shown for _, address, shown in report['watched'] if address.endswith(DRAWN)]
	assert drawn and not any(drawn)
	assert b'python' in left.stdout and b'chrom' not in left.stdout and b'x11vnc' not in left.stdout
	assert_absent_from_disk(tmp_path, *(text.encode() for text in (fiction.PASSWORD, fiction.TOKEN, fiction.STUDENT, '등대지기')))
	assert not app.state.private_sessions.active
