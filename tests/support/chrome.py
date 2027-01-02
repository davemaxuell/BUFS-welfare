"""A headless Chrome and the local pages it opens."""

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.error
import urllib.request
from contextlib import contextmanager
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

FIXTURES = Path(__file__).parents[1] / 'tools/fixtures/web'


def fixture(name: str) -> str:
	return (FIXTURES / name).read_text(encoding='utf-8')


def cp949_notice() -> bytes:
	return fixture('notice_view.html').encode('cp949')


# Local pages in headless Chrome (no network: every page comes from a server on this machine)


class Fixtures(SimpleHTTPRequestHandler):
	def __init__(self, *args, **kwargs):
		super().__init__(*args, directory=str(FIXTURES), **kwargs)

	def do_GET(self):
		if self.path == '/poster?id=4':
			return self.reply(b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="80"></svg>', 'image/svg+xml')
		if self.path == '/notice_cp949.html':
			return self.reply(cp949_notice(), 'text/html; charset=euc-kr')
		if self.path == '/frames.html':
			other = f'http://localhost:{self.server.server_address[1]}'
			return self.reply(fixture('frames.html').replace('{{OTHER_ORIGIN}}', other).encode(), 'text/html; charset=utf-8')
		return super().do_GET()

	def reply(self, body: bytes, content_type: str):
		self.send_response(200)
		self.send_header('Content-Type', content_type)
		self.send_header('Content-Length', str(len(body)))
		self.end_headers()
		self.wfile.write(body)

	def log_message(self, *args):
		pass


class Tab:
	"""The smallest CDP client: Runtime.evaluate the way browser-harness's js() calls it."""

	def __init__(self, ws_url: str):
		from websockets.sync.client import connect

		self.ws = connect(ws_url, max_size=None)
		self.sent = 0

	def send(self, method: str, **params):
		self.sent += 1
		self.ws.send(json.dumps({'id': self.sent, 'method': method, 'params': params}))
		while True:
			message = json.loads(self.ws.recv(timeout=30))
			if message.get('id') == self.sent:
				if 'error' in message:
					raise RuntimeError(message['error'])
				return message['result']

	def js(self, expression: str):
		result = self.send('Runtime.evaluate', expression=expression, returnByValue=True, awaitPromise=True)
		if 'exceptionDetails' in result:
			raise RuntimeError(result['exceptionDetails'])
		return result['result'].get('value')

	def goto(self, url: str, ready: str = 'true', *, final_url: str | None = None):
		self.send('Page.navigate', url=url)
		deadline = time.monotonic() + 30  # a fresh profile's first load can be slow under virus scanning
		check = f'location.href === {json.dumps(final_url or url)} && document.readyState === "complete" && ({ready})'
		while not self.js(check):
			assert time.monotonic() < deadline, f'{url} did not finish loading'
			time.sleep(0.05)


@contextmanager
def another_tab(tab: Tab, url: str):
	"""A second tab of the same browser. It shares the cookies and the storage with the first."""
	target = tab.send('Target.createTarget', url='about:blank')['targetId']
	host, port = tab.ws.remote_address[:2]
	other = Tab(f'ws://{host}:{port}/devtools/page/{target}')
	try:
		other.goto(url)
		yield other
	finally:
		other.ws.close()
		tab.send('Target.closeTarget', targetId=target)


@contextmanager
def slow_motion(tab: Tab):
	"""The page moves at a quarter of its speed. A test that follows a movement then gets enough pictures of it, also on a busy computer."""
	tab.send('Animation.enable')
	tab.send('Animation.setPlaybackRate', playbackRate=0.25)
	try:
		yield
	finally:
		tab.send('Animation.setPlaybackRate', playbackRate=1)
		tab.send('Animation.disable')


@pytest.fixture(scope='module')
def chrome(fresh_chrome):
	"""Other browser tests begin after the student chose Hide for today."""
	tab, _ = fresh_chrome
	tab.send('Page.enable')
	tab.send(
		'Page.addScriptToEvaluateOnNewDocument',
		source="""if (window === top && location.hostname === '127.0.0.1' &&
				(location.pathname === '/' || location.pathname.startsWith('/t/'))) {
			localStorage.setItem('playground.welcomeSeen', new Date().toLocaleDateString('sv-SE', {timeZone:'Asia/Seoul'}));
		}""",
	)
	return fresh_chrome


@pytest.fixture(scope='module')
def fresh_chrome():
	from browser_use.browser.local import find_binary

	try:
		binary = find_binary()
	except Exception as e:
		pytest.skip(f'no Chrome to run local pages in: {e}')
	server = ThreadingHTTPServer(('127.0.0.1', 0), Fixtures)
	threading.Thread(target=server.serve_forever, daemon=True).start()
	profile = tempfile.mkdtemp(prefix='web-tools-chrome-')
	flags = ['--headless=new', '--remote-debugging-port=0', f'--user-data-dir={profile}', '--window-size=1280,800']
	flags += ['--no-first-run', '--no-default-browser-check', '--disable-background-networking', '--disable-component-update']
	process = subprocess.Popen([binary, *flags, 'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
	try:
		port_file = Path(profile) / 'DevToolsActivePort'
		deadline = time.monotonic() + 20
		while True:
			try:
				lines = port_file.read_text().splitlines()
			except (FileNotFoundError, PermissionError):
				# Chrome can briefly hold an exclusive lock while publishing the port on Windows.
				lines = []
			if len(lines) >= 2 and lines[0].isdigit() and lines[1].strip():
				port = lines[0]
				break
			assert time.monotonic() < deadline, 'Chrome did not open its DevTools port'
			time.sleep(0.1)
		with urllib.request.urlopen(f'http://127.0.0.1:{port}/json/list', timeout=5) as listing:
			target = next(t for t in json.load(listing) if t['type'] == 'page')
		tab = Tab(target['webSocketDebuggerUrl'])
		yield tab, f'http://127.0.0.1:{server.server_address[1]}'
		tab.ws.close()
	finally:
		# Only this Chrome's tree. On Windows its main process reports its exit about 10 s after it is killed (even after
		# Browser.close), so the wait runs in the background instead of holding up the tests.
		if os.name == 'nt':
			subprocess.run(['taskkill', '/PID', str(process.pid), '/T', '/F'], capture_output=True)
		else:
			process.kill()
		threading.Thread(target=process.wait, daemon=True).start()
		server.shutdown()
		shutil.rmtree(profile, ignore_errors=True)
