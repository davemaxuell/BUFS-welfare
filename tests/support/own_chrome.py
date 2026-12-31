"""A student's own Chrome with our extension, and made-up sites under the real names of BUFS. Nothing leaves this computer."""

import base64
import contextlib
import json
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import uvicorn
from playwright.sync_api import BrowserContext, Playwright
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from app import config
from app.features.eclass import demo as eclass
from app.features.library import demo as library
from tests.support.library import write_certificate
from tests.support.practice import portal

EXTENSION = config.ROOT / 'app/extension'
TOKEN = 'fictional-token'
TRIAL = 'https://bufs-welfare-staging.up.railway.app'
TESTER = {'username': 'made-up', 'password': 'made-up-word'}
PASSWORD = 'fictional-password'
FORM = '<meta charset="utf-8"><title>로그인</title><h1>{site}</h1><form method="post"><input name="pw" type="password"><button>로그인</button></form>'
HOME = 'https://m.bufs.ac.kr/Default.aspx'
# The portal leads to its sign-in page only after a press.
ENTRY = '<meta charset="utf-8"><button onclick="location.href = \'https://login.bufs.ac.kr/\'">통합로그인</button>'
# The library writes its cookie by script, with the name of the student in it.
WRITE = '<script>document.cookie = "PUFS_PYXIS3=" + encodeURIComponent({held}) + "; path=/"; location.replace("/")</script>'


def token(hours: float) -> str:
	"""As e-Class gives one. It says itself how long it is good."""
	says = json.dumps({'exp': int(time.time() + hours * 3600)}).encode()
	return f'made-up.{base64.urlsafe_b64encode(says).decode().rstrip("=")}.made-up'


class Bufs:
	"""e-Class, the library, the student portal and their sign-in pages. It keeps every request, so a test can say what the student's
	Chrome has asked for, and what was in each form that the portal got."""

	def __init__(self):
		self.asked: list[tuple[str, str]] = []
		self.forms: list[dict[str, str]] = []

	async def __call__(self, scope, receive, send):
		if scope['type'] == 'http':
			request = Request(scope, receive)
			await (await self._answer(request))(scope, receive, send)

	async def _answer(self, request: Request) -> Response:
		host, path = request.url.hostname, request.url.path + (f'?{request.url.query}' if request.url.query else '')
		self.asked.append((request.method, f'https://{host}{path}'))
		body = (await request.body()).decode()
		right = f'pw={PASSWORD}' in body
		if host == 'login.bufs.ac.kr':
			if not right:
				return HTMLResponse(FORM.format(site='통합로그인'))
			home = RedirectResponse(HOME, 303)
			home.set_cookie('portal', TOKEN, domain='bufs.ac.kr', secure=True, httponly=True)
			return home
		if host == 'm.bufs.ac.kr':
			if request.url.path == '/logout':
				return RedirectResponse('https://login.bufs.ac.kr/')
			if request.cookies.get('portal') != TOKEN:
				return HTMLResponse(ENTRY)
			if request.method == 'POST':
				self.forms.append({name: value for name, (value, *_) in parse_qs(body).items()})
				return HTMLResponse(portal.HEAD + portal.ACCEPTED)
			if request.url.path == '/file':
				return Response('made-up records', headers={'content-disposition': 'attachment; filename="records.txt"'})
			page = portal.PAGES.get(request.url.path)
			return HTMLResponse(portal.HEAD + page) if page else Response(status_code=404)
		if host == 'eclass.bufs.ac.kr':
			return (
				RedirectResponse('https://canvas.bufs.ac.kr/learningx/login', 303)
				if right
				else HTMLResponse(FORM.format(site='e-Class'))
			)
		if host == 'canvas.bufs.ac.kr':
			signed_in = request.cookies.get('_normandy_session') == TOKEN
			if path == '/learningx/login':
				# The session is there first and the token a moment later, so the sign-in is not complete in between.
				going = HTMLResponse('<meta http-equiv="refresh" content="2; url=/learningx/done">')
				going.set_cookie('_normandy_session', TOKEN, secure=True, httponly=True, samesite='none')
				return going
			if path == '/learningx/done':
				home = RedirectResponse('/')
				home.set_cookie('xn_api_token', token(hours=1), secure=True)
				return home
			if path == '/':
				return HTMLResponse('e-Class') if signed_in else RedirectResponse('https://eclass.bufs.ac.kr/xn-sso/login.php')
			held = request.headers.get('authorization', '').removeprefix('Bearer ')
			if not signed_in or (path.startswith('/learningx/') and held != request.cookies.get('xn_api_token')):
				return JSONResponse({'errors': []}, 401)
			if path.startswith('/files/'):
				status, data = await eclass.fetch(path)
				return Response(data, status)
			status, held, *after = await eclass.get(path)
			links = {'link': f'<https://canvas.bufs.ac.kr/x?page={after[0]}>; rel="next"'} if after and after[0] else {}
			return Response('while(1);' + json.dumps(held), status, links, 'application/json')
		if not path.startswith('/pyxis-api/'):
			held = json.dumps(json.dumps({'accessToken': TOKEN, 'name': '가상학생'}))
			return HTMLResponse(
				WRITE.format(held=held) if right else FORM.format(site='도서관') if path == '/login' else '도서관'
			)
		if request.headers.get('pyxis-auth-token') != TOKEN:
			return JSONResponse({'success': False, 'code': 'error.authentication.needLogin'})
		status, held = await library.get(path)
		return JSONResponse(held, status)

	def reads(self) -> list[tuple[str, str]]:
		"""What was asked for besides the pages that the student saw."""
		return [(method, address) for method, address in self.asked if any(part in address for part in ('/api/', '/files/'))]


@contextlib.contextmanager
def _served(app, certificate: str, lifespan: str) -> Iterator[int]:
	"""Over HTTPS, at the port that it gives."""
	server = uvicorn.Server(
		uvicorn.Config(
			app,
			host='127.0.0.1',
			port=0,
			ssl_certfile=certificate,
			log_level='critical',
			lifespan=lifespan,
			timeout_graceful_shutdown=1,
		)
	)
	thread = threading.Thread(target=server.run, daemon=True)
	thread.start()
	while not server.started:
		time.sleep(0.02)
	try:
		yield server.servers[0].sockets[0].getsockname()[1]
	finally:
		server.should_exit = True
		thread.join(10)


@contextlib.contextmanager
def own_chrome(driver: Playwright, folder: Path, app: Starlette) -> Iterator[tuple[BrowserContext, str, Bufs]]:
	"""The installed Chrome with a new profile, our extension as it is, and the number that Chrome gives it. No window shows.

	It finds the app at the address of the trial on Railway and behind its password, and the made-up sites at the names of BUFS.
	"""
	bufs, certificate = Bufs(), str(write_certificate(folder / 'made-up.pem'))
	with _served(bufs, certificate, 'off') as theirs, _served(app, certificate, 'on') as ours:
		rules = {'*.bufs.ac.kr': theirs, '*.example': theirs, urlsplit(TRIAL).hostname: ours}
		context = driver.chromium.launch_persistent_context(
			folder / 'profile',
			channel='chrome',
			headless=True,
			chromium_sandbox=True,
			http_credentials=TESTER,
			ignore_default_args=['--disable-extensions'],
			args=[
				'--host-resolver-rules=' + ', '.join(f'MAP {name} 127.0.0.1:{port}' for name, port in rules.items()),
				'--ignore-certificate-errors',
				'--enable-unsafe-extension-debugging',
			],
		)
		try:
			number = context.browser.new_browser_cdp_session().send('Extensions.loadUnpacked', {'path': str(EXTENSION)})['id']
			context.set_default_timeout(8000)
			yield context, number, bufs
		finally:
			context.close()
