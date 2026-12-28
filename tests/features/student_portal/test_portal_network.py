"""What truly leaves the browser. Every university address leads to a made-up server on this computer, so nothing that the
gate misses can hide behind a route of the test itself."""

import asyncio
import contextlib
import ssl
from datetime import datetime, timedelta, timezone

import pytest

from app.features.student_portal.container.catalog import HOME, REPORTS
from app.features.student_portal.container.window import NOT_TAKEN, BrowserPortal
from tests.support.portal_forms import HEAD
from tests.support.portal_pages import LOGIN, campus, pick

pytestmark = pytest.mark.browser

KEY = 'leave'
ADDRESS = REPORTS[KEY].address
SAVE = '/SAHJ/save.ashx'


@pytest.fixture(scope='module')
def certificate(tmp_path_factory):
	x509 = pytest.importorskip('cryptography.x509')
	from cryptography.hazmat.primitives import hashes, serialization
	from cryptography.hazmat.primitives.asymmetric import ec

	key, now = ec.generate_private_key(ec.SECP256R1()), datetime.now(timezone.utc)
	name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, 'made-up')])
	made = x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
	made = made.serial_number(1).not_valid_before(now - timedelta(days=1)).not_valid_after(now + timedelta(days=1))
	path = tmp_path_factory.mktemp('tls') / 'both.pem'
	path.write_bytes(
		made.sign(key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM)
		+ key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
	)
	return path


class Site:
	"""The made-up server. It notes every request but the ones for the page itself."""

	def __init__(self):
		self.log, self.body, self.slow = [], '', 0

	async def start(self, certificate):
		context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
		context.load_cert_chain(certificate)
		self.server = await asyncio.start_server(self.serve, '127.0.0.1', 0, ssl=context)
		self.port = self.server.sockets[0].getsockname()[1]

	async def serve(self, reader, writer):
		with contextlib.suppress(Exception):
			while line := await reader.readline():
				method, path, _ = line.decode().split(' ', 2)
				heads = {}
				while head := (await reader.readline()).decode().strip():
					name, _, value = head.partition(':')
					heads[name.lower()] = value.strip()
				size = int(heads.get('content-length', 0))
				data = (await reader.readexactly(size)).decode('utf-8', 'replace') if size else ''
				plain = method == 'GET' and path in (ADDRESS, '/Default.aspx', '/', '/favicon.ico')
				if not plain and heads.get('host', '').startswith('m.'):
					self.log.append((method, path, data))
				if self.slow and not plain:
					await asyncio.sleep(self.slow)
				if heads.get('host', '').startswith('login'):
					text = '<p>login</p>'
				elif path == ADDRESS and method == 'GET':
					text = HEAD + f'<h1>{REPORTS[KEY].title}</h1>{self.body}</div>'
				elif path in ('/Default.aspx', '/'):
					text = campus((ADDRESS, REPORTS[KEY].title))
				else:
					text = '<p>saved</p>'
				raw = text.encode()
				kind = f'Content-Type: text/html; charset=utf-8\r\nContent-Length: {len(raw)}'
				writer.write(f'HTTP/1.1 200 OK\r\n{kind}\r\n\r\n'.encode() + raw)
				await writer.drain()
		writer.close()


class Real(BrowserPortal):
	"""The gate as it is after the sign-in, without the display."""

	async def begin(self, site):
		self.driver = await pytest.importorskip('playwright.async_api').async_playwright().start()
		self.browser = await self.driver.chromium.launch(
			channel='chrome',
			headless=True,
			chromium_sandbox=True,
			args=[f'--host-resolver-rules=MAP * 127.0.0.1:{site.port}', '--ignore-certificate-errors'],
		)
		self.context = await self.browser.new_context(service_workers='block', ignore_https_errors=True)

		async def university_only(route):
			request = route.request
			if request in self.cleared or self.presenting or request.method in ('GET', 'HEAD'):
				return await route.fallback()
			await route.abort()

		await self.context.route('**/*', university_only)
		await self.context.route_web_socket('**/*', lambda ws: ws.close())
		self.page = await self.context.new_page()
		self.page.on('framenavigated', self._navigated)
		await self.page.goto(LOGIN)
		await self.page.goto(HOME)
		assert await self.verify()

	async def made_page(self, body):
		"""A made-up page in place of the leave form, opened by the agent."""
		self.site.slow, self.site.body = 0, body
		link = await self.navigate('survey', KEY, filling=True)
		view = await self.navigate('follow', KEY, link['cursor'], 1, filling=True)
		self.site.log.clear()
		return view

	async def form(self, script):
		"""The made-up leave form. The script gets the value of its drop-down as v."""
		return await self.made_page(f"""<form method="post"><p><label for="kind">구분</label> <select id="kind" name="kind"><option value="">선택<option value="M">군 입대</select></p>
			<button type="button" id="go">보내기</button> <button>신청</button></form>
			<script>kind.onchange = go.onclick = function () {{ const v = 'M', form = document.forms[0]; {script} }}</script>""")

	async def fill(self, view):
		return await self.navigate('use', KEY, view['cursor'], pick(view, '구분'), filling=True, option=1)


@pytest.fixture
def world(certificate):
	"""A signed-in browser and the server it talks to."""

	@contextlib.asynccontextmanager
	async def begin():
		site, portal = Site(), Real()
		portal.site = site
		await site.start(certificate)
		try:
			await portal.begin(site)
			yield site, portal
		finally:
			with contextlib.suppress(TimeoutError):
				async with asyncio.timeout(20):
					await portal.close()
			site.server.close()

	return begin


async def until(true, seconds=10):
	for _ in range(seconds * 20):
		if true():
			return
		await asyncio.sleep(0.05)
	raise AssertionError('It never came to that')


def adding(tag, **made):
	return f"document.body.append(Object.assign(document.createElement('{tag}'), {{{', '.join(f'{k}: {v}' for k, v in made.items())}}}))"


ASKED = f"'{SAVE}?why=' + v"
INSIDE = f"fetch('https://m.bufs.ac.kr{SAVE}?why=${{v}}', {{mode: 'no-cors'}}); fetch('https://m.bufs.ac.kr{SAVE}', {{mode: 'no-cors', method: 'POST', body: '${{v}}'}})"
# Every way in which a page can send what stands in it.
WAYS = {
	'picture': f'new Image().src = {ASKED}',
	'script': adding('script', src=ASKED),
	'style': adding('link', rel="'stylesheet'", href=ASKED),
	'prefetch': adding('link', rel="'prefetch'", href=ASKED),
	'video': adding('video', src=ASKED),
	'object': adding('object', data=ASKED),
	'embed': adding('embed', src=ASKED),
	'events': f'new EventSource({ASKED})',
	'fetch': f'fetch({ASKED})',
	'fetch-post': f"fetch('{SAVE}', {{method: 'POST', body: v}})",
	'fetch-lasting': f"fetch('{SAVE}', {{method: 'POST', body: v, keepalive: true}})",
	'beacon': f"navigator.sendBeacon('{SAVE}', v)",
	'ping': f"const a = Object.assign(document.createElement('a'), {{href: '#x', ping: {ASKED}}}); document.body.append(a); a.click()",
	'worker': f'new Worker(URL.createObjectURL(new Blob([`{INSIDE}`])))',
	'shared-worker': f"new SharedWorker('data:text/javascript,' + encodeURIComponent(`{INSIDE}`))",
	'frame': adding('iframe', src=ASKED),
	'window': f'window.open({ASKED})',
	'window-alone': f"window.open({ASKED}, '_blank', 'noopener')",
	'window-written': f"const w = window.open(''); w.document.write(`<form method=post action='https://m.bufs.ac.kr{SAVE}'><input name=why value=${{v}}></form>`); w.document.forms[0].submit()",
	'form-window': "form.target = '_blank'; form.submit()",
	'form-frame': "document.body.insertAdjacentHTML('beforeend', '<iframe name=zz></iframe>'); form.target = 'zz'; form.submit()",
	'socket': f"new WebSocket('wss://m.bufs.ac.kr' + {ASKED})",
}
# A page can also wait until it is left.
LEAVES = {
	'beacon': f"addEventListener('pagehide', () => navigator.sendBeacon('{SAVE}', v))",
	'fetch': f"addEventListener('pagehide', () => fetch('{SAVE}', {{method: 'POST', body: v, keepalive: true}}))",
	'unload': f"addEventListener('unload', () => navigator.sendBeacon('{SAVE}', v))",
	'hidden': f"document.addEventListener('visibilitychange', () => navigator.sendBeacon('{SAVE}', v))",
	'picture': f"addEventListener('pagehide', () => {{ new Image().src = {ASKED} }})",
}


@pytest.mark.asyncio
async def test_nothing_leaves_while_the_agent_fills_in(world):
	async with world() as (site, portal):
		left = {}
		for name, way in WAYS.items():
			await portal.fill(await portal.form(way))
			await asyncio.sleep(0.3)
			left[name] = list(site.log)
		assert not {name: log for name, log in left.items() if log}


@pytest.mark.asyncio
async def test_a_page_that_the_app_leaves_sends_nothing_on_its_way_out(world):
	async with world() as (site, portal):
		left = {}
		for name, way in LEAVES.items():
			await portal.fill(await portal.form(way))
			await portal.navigate('survey', KEY, filling=True)
			await asyncio.sleep(0.8)
			left[name] = list(site.log)
		assert not {name: log for name, log in left.items() if log}


@pytest.mark.asyncio
@pytest.mark.parametrize('way', LEAVES)
async def test_the_end_of_the_session_sends_nothing(world, way):
	async with world() as (site, portal):
		await portal.fill(await portal.form(LEAVES[way]))
		await portal.close()
		await asyncio.sleep(0.8)
		assert site.log == []


# These really leave once the page belongs to the student.
THEIRS = {
	**{
		name: WAYS[name]
		for name in (
			'picture',
			'fetch-post',
			'beacon',
			'worker',
			'frame',
			'window-alone',
			'window-written',
			'form-window',
			'form-frame',
		)
	},
	'saved-file': f"Object.assign(document.createElement('a'), {{href: {ASKED}, download: 'x'}}).click()",
}


@pytest.mark.asyncio
async def test_whatever_leaves_in_the_students_turn_counts_as_sent_at_once(world):
	"""Only then can the app say for certain that nothing was sent, also while the portal still takes its time to answer."""
	async with world() as (site, portal):
		unnoticed = []
		for name, way in THEIRS.items():
			await portal.form(way)
			assert (await portal.present(KEY))['state'] == 'shown' and not portal.sent
			site.log.clear()
			# The browser announces a file that it saves only once the portal answers.
			site.slow = 0 if name == 'saved-file' else 1.5
			await portal.report.click('#go', no_wait_after=True)
			await until(lambda: site.log)
			await asyncio.sleep(0.5)
			if not portal.sent:
				unnoticed.append(name)
		assert not unnoticed


@pytest.mark.asyncio
async def test_windows_that_close_themselves_at_any_moment_do_not_end_the_session(world):
	"""A window for a download or a print is often gone within a moment, while the app still prepares it."""
	opening = """for (let i = 0; i < 12; i++) setTimeout(() => {
		const w = window.open(i % 2 ? '' : location.href, '_blank', 'width=300,height=200');
		setTimeout(() => w.close(), i * 2);
	}, i * 60)"""
	async with world() as (site, portal):
		await portal.form(opening)
		assert (await portal.present(KEY))['state'] == 'shown'
		await portal.report.click('#go', no_wait_after=True)
		await until(lambda: len(portal.popups) == 12 and all(window.is_closed() for window in portal.popups), 30)
		async with asyncio.timeout(10):
			assert await portal.report.evaluate("document.getElementById('kind').value") == ''


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'kind,value,sends', [('date', '2026-12-28', 'this.form.submit()'), ('time', '09:00', f"fetch('{SAVE}?at=' + this.value)")]
)
async def test_handing_the_form_over_sends_nothing_by_itself(world, kind, value, sends):
	"""A page can send something as soon as a place is left, and the place used last is left on the way to the student."""
	body = f'<form method="post"><p><label for="d">시작</label> <input id="d" name="d" type="{kind}" onblur="{sends}"></p><button>신청</button></form>'
	async with world() as (site, portal):
		view = await portal.made_page(body)
		(at,) = [i for i, item in enumerate(view['controls'], 1) if item['label'].startswith('시작')]
		await portal.navigate('use', KEY, view['cursor'], at, filling=True, text=value)
		await portal.present(KEY)
		await asyncio.sleep(1)
		assert site.log == []


@pytest.mark.asyncio
@pytest.mark.parametrize('end', ['reclaim', 'close'])
async def test_a_window_that_the_app_closes_sends_nothing(world, end):
	"""What the student typed there and did not send stays unsent, although the page would save it on its way out."""
	saving = f"""() => {{
		document.body.innerHTML = '<input id=q>';
		addEventListener('pagehide', () => navigator.sendBeacon('{SAVE}', q.value));
		addEventListener('unload', () => fetch('{SAVE}', {{method: 'POST', body: 'left', keepalive: true}}));
	}}"""
	async with world() as (site, portal):
		await portal.form("window.open('/SAHJ/find.aspx', '_blank', 'width=300,height=300')")
		assert (await portal.present(KEY))['state'] == 'shown'
		await portal.report.click('#go', no_wait_after=True)
		await until(lambda: portal.popups)
		(window,) = portal.popups
		await window.wait_for_load_state()
		await window.evaluate(saving)
		await window.fill('#q', 'typed by the student')
		site.log.clear()
		await (portal.close() if end == 'close' else portal.navigate('reclaim', KEY, filling=True))
		await asyncio.sleep(1)
		assert site.log == []


WHY = '<p><label for="why">사유</label> <input id="why" name="why"></p>'
# An editor often writes the document of its frame itself, and that takes away what was prepared in it.
WRITTEN = f"""<form method="post">{WHY}<button>신청</button></form><iframe id="f"></iframe><script>
	const d = f.contentDocument; d.open();
	d.write(`<p>편집기</p><script>addEventListener('pagehide', () => navigator.sendBeacon('https://m.bufs.ac.kr{SAVE}', parent.why.value))<\\/script>`);
	d.close()</script>"""
FRAMED = f"""<form method="post">{WHY}<button type="button" id="go">보기</button></form><script>go.onclick = () => {{
	const f = Object.assign(document.createElement('iframe'), {{src: '{REPORTS['dorm'].address}'}});
	f.onload = () => f.contentWindow.addEventListener('pagehide', () => {{ navigator.sendBeacon('{SAVE}', 'x'); new Image().src = '{SAVE}?why=x' }});
	document.body.append(f);
}}</script>"""


@pytest.mark.asyncio
async def test_a_frame_sends_nothing_when_the_app_leaves_it_or_takes_it_out(world):
	async with world() as (site, portal):
		view = await portal.made_page(WRITTEN)
		await portal.navigate('use', KEY, view['cursor'], pick(view, '사유'), filling=True, text='군 입대')
		await portal.navigate('survey', KEY, filling=True)
		await asyncio.sleep(1)
		assert site.log == []
		await portal.made_page(FRAMED)
		assert (await portal.present(KEY))['state'] == 'shown'
		await portal.report.click('#go', no_wait_after=True)
		await until(lambda: len(portal.report.frames) > 1)
		await asyncio.sleep(1)
		site.log.clear()
		await portal.navigate('reclaim', KEY, filling=True)
		await asyncio.sleep(1)
		assert len(portal.report.frames) == 1 and site.log == []


@pytest.mark.asyncio
async def test_a_page_that_loads_its_own_looks_has_not_sent_anything(world):
	"""It gets the size of the student's window at the hand-over, and can have another picture for that."""
	looks = '<style>@media (max-width: 1300px) { form { background: url(/img/small.png) } }</style>'
	async with world() as (site, portal):
		await portal.made_page(f'{looks}<form method="post">{WHY}<button>신청</button></form>')
		assert (await portal.present(KEY))['state'] == 'shown'
		await portal.report.set_viewport_size({'width': 1200, 'height': 800})
		await until(lambda: site.log)
		assert not portal.sent
		await portal.report.click('form button', no_wait_after=True)
		await until(lambda: any(method == 'POST' for method, *_ in site.log))
		assert portal.sent


# One layer for every message of the page. It refuses a text and asks before it sends.
LAYER = f"""<style>#layer {{ display: none; position: fixed; inset: 0 }} #layer.on {{ display: block }}</style>
<form method="post">{WHY}<button type="button" id="go">신청</button></form>
<div id="layer"><p id="words"></p><button type="button" id="yes">확인</button></div><script>
	const say = (text, then) => {{ words.textContent = text; SHOW; yes.onclick = () => {{ HIDE; then?.() }} }};
	why.onchange = () => {{ if (/[^0-9]/.test(why.value)) {{ why.value = ''; say('숫자만 입력하세요.') }} }};
	go.onclick = () => say('신청하시겠습니까?', () => document.forms[0].submit());
</script>"""


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'show,hide',
	[
		("layer.classList.add('on')", "layer.classList.remove('on')"),
		(
			"if (!layer.shown) { layer.shown = true; layer.classList.add('on') }",
			"layer.shown = false; layer.classList.remove('on')",
		),
	],
	ids=['by its class', 'remembers that it is open'],
)
async def test_a_message_that_the_page_showed_the_agent_can_be_shown_to_the_student_too(world, show, hide):
	async with world() as (site, portal):
		view = await portal.made_page(LAYER.replace('SHOW', show).replace('HIDE', hide))
		view = await portal.navigate('use', KEY, view['cursor'], pick(view, '사유'), filling=True, text='군 입대')
		assert NOT_TAKEN in view['notices'] and (await portal.present(KEY))['state'] == 'shown'
		if await portal.report.is_visible('#yes'):
			await portal.report.click('#yes')
		await portal.report.click('#go', timeout=3000)
		await portal.report.click('#yes', timeout=3000, no_wait_after=True)
		await until(lambda: site.log)


@pytest.mark.asyncio
async def test_a_slow_answer_in_a_new_window_leaves_the_form_usable(world):
	"""It can arrive only after the student gave the form back. The agent has not caused it."""
	async with world() as (site, portal):
		view = await portal.made_page(f'<form method="post" target="_blank">{WHY}<button>신청</button></form>')
		await portal.navigate('use', KEY, view['cursor'], pick(view, '사유'), filling=True, text='군 입대')
		assert (await portal.present(KEY))['state'] == 'shown'
		site.slow = 2
		await portal.report.click('form button', no_wait_after=True)
		await until(lambda: site.log)
		await portal.navigate('reclaim', KEY, filling=True)
		await asyncio.sleep(3)
		view = await portal.navigate('look', KEY, filling=True)
		await portal.navigate('use', KEY, view['cursor'], pick(view, '사유'), filling=True, text='육아')
		assert (await portal.present(KEY))['state'] == 'shown'
