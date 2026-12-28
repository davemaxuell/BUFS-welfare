"""A practice library: a proxy that plays library.bufs.ac.kr over real HTTPS, and connects to nothing.

It writes down everything that reaches it, so a test can say what left the browser. Only the standard library is used,
because the same file also runs inside the sign-in container, where there is no network.
"""

import gzip
import json
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

HOST = 'library.bufs.ac.kr'
STUDENT, NUMBER = '가상학생', '20990000'
PASSWORD, CODE, TOKEN = 'Fictional7!', '4821', 'fictional-token-5f3a'
API = '/pyxis-api/'

# Like the real site: one page for every address, drawn by script, with the cookie written by script.
PAGE = """<!DOCTYPE html><meta charset="utf-8"><title>Practice library</title>
<style>body{margin:0;font:20px sans-serif} form{padding:16px} input,button{display:block;width:90%;height:60px;margin:12px 0;font-size:24px}</style>
<div id="root"></div><script>
const root = document.getElementById('root'), API = 'https://library.bufs.ac.kr/pyxis-api';
let second = false;
function draw() {
  const kept = document.cookie.match(/PUFS_PYXIS3=([^;]*)/);
  if (location.pathname === '/login') {
    root.innerHTML = `<form><input name="id" placeholder="ID"><input name="pw" type="password">
      <input name="code" placeholder="2차인증" ${second ? '' : 'hidden'}><button>로그인</button><p id="says"></p></form>`;
    root.querySelector('form').onsubmit = (event) => { event.preventDefault(); signIn(event.target); };
    root.querySelector('[name=id]').focus();
  } else if (location.pathname === '/') {
    root.innerHTML = `<h1 id="who">${kept ? JSON.parse(decodeURIComponent(kept[1])).name : 'home'}</h1>`;
    fetch(API + '/1/api/my-activity-count?activity=');
  } else root.innerHTML = '<h1 id="other">Another page</h1>';
}
function go(path) { history.pushState({}, '', path); draw(); }
async function signIn(form) {
  const body = { loginId: form.id.value, password: form.pw.value, isFamilyLogin: false, isMobile: false };
  if (second) body.authNo = form.code.value;
  const reply = await fetch(API + '/api/login', {
    method: 'POST', headers: { 'Content-Type': 'application/json;charset=UTF-8' }, body: JSON.stringify(body) });
  const { code, message, data } = await reply.json();
  if (code === 'warning.secondary.need.authentication') {
    second = true;
    form.code.hidden = false;
    form.code.focus();
    form.querySelector('p').textContent = message;
    return;
  }
  if (code !== 'success.loggedIn') { form.querySelector('p').textContent = message; return; }
  // The first moment at which the page knows and shows who signed in, before it leaves the form.
  form.querySelector('p').textContent = data.name;
  await fetch(API + '/1/api/greeted');
  if (!data.isPrivacyPolicyAgree) return go('/privacy-policy-agreement');
  document.cookie = 'PUFS_PYXIS3=' + encodeURIComponent(JSON.stringify({ ...data, checkSum: 1 })) + ';path=/;sameSite=Lax';
  if (data.isPasswordExpired) return go('/password-expired');
  fetch(API + '/1/homepage-access-log', { method: 'POST' }).catch(() => {});
  go('/');
}
window.go = go;
draw();
</script>"""


def refused(code: str) -> dict:
	return {'success': False, 'code': code, 'message': '확인해 주세요.'}


class Practice:
	def __init__(self, certificate: str, answers: dict):
		"""answers holds the JSON behind each address that needs a sign-in."""
		self.answers = answers
		self.agreed, self.second, self.expired, self.honours = True, False, False, True
		# What arrived, and whether the picture was on at that moment. A request to another site is here with its full address.
		self.seen, self.watched = [], []
		self.watch = lambda: None
		self.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
		self.tls.load_cert_chain(certificate)
		self.server = ThreadingHTTPServer(('127.0.0.1', 0), type('Handler', (Handler,), {'practice': self}))
		self.server.daemon_threads = True
		self.proxy = {'server': f'http://127.0.0.1:{self.server.server_port}'}
		threading.Thread(target=self.server.serve_forever, daemon=True).start()

	def close(self):
		self.server.shutdown()
		self.server.server_close()

	def answer(self, method: str, address: str, headers, body: bytes) -> tuple[int, str, bytes]:
		path = urlsplit(address).path
		if not path.startswith(API):
			return 200, 'text/html; charset=utf-8', PAGE.encode()
		return 200, 'application/json', json.dumps(self.data(method, address, headers, body), ensure_ascii=False).encode()

	def data(self, method: str, address: str, headers, body: bytes) -> dict:
		if (method, address) == ('POST', API + 'api/login'):
			given = json.loads(body)
			if given['password'] != PASSWORD:
				return refused('error.authentication.invalid')
			if self.second and given.get('authNo') != CODE:
				return {**refused('warning.secondary.need.authentication'), 'data': {'id': 7}}
			data = {
				'id': 7,
				'accessToken': TOKEN,
				'name': STUDENT,
				'memberNo': NUMBER,
				'isPrivacyPolicyAgree': self.agreed,
				'isPasswordExpired': self.expired,
			}
			return {'success': True, 'code': 'success.loggedIn', 'data': data}
		if headers.get('Pyxis-Auth-Token') != TOKEN or not self.honours:
			return refused('error.authentication.needLogin')
		return self.answers.get(address, {'success': True, 'code': 'success.noRecord'})


class Handler(BaseHTTPRequestHandler):
	practice: Practice
	protocol_version = 'HTTP/1.1'
	site = ''

	def do_CONNECT(self):
		self.site = '' if self.path == f'{HOST}:443' else f'https://{self.path}'
		self.send_response(200)
		self.end_headers()
		try:
			self.connection = self.practice.tls.wrap_socket(self.connection, server_side=True)
		except OSError:
			self.close_connection = True
			return None
		self.rfile, self.wfile = self.connection.makefile('rb'), self.connection.makefile('wb', 0)
		self.close_connection = False

	def answer(self):
		body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
		self.practice.seen.append((self.command, self.site + self.path))
		self.practice.watched.append((self.command, self.path, self.practice.watch()))
		status, kind, content = self.practice.answer(self.command, self.path, self.headers, body)
		moved = self.path.partition('/moved?to=')[2]
		self.send_response(302 if moved else status)
		if moved:
			self.send_header('Location', moved)
		self.send_header('Content-Type', kind)
		if 'gzip' in (self.headers.get('Accept-Encoding') or ''):
			content = gzip.compress(content)
			self.send_header('Content-Encoding', 'gzip')
		self.send_header('Content-Length', str(len(content)))
		self.end_headers()
		if self.command != 'HEAD':
			self.wfile.write(content)

	do_GET = do_HEAD = do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = answer

	def log_message(self, *_):
		pass


def through(practice: Practice):
	"""What sends a browser context, and the requests that outlive it, to the practice library."""
	return {'proxy': practice.proxy, 'ignore_https_errors': True}


def led(browser, practice: Practice):
	"""The same browser, whose pages can reach nothing but the practice library."""
	create = browser.new_context

	async def new_context(**options):
		return await create(**options, **through(practice))

	browser.new_context = new_context
	return browser
