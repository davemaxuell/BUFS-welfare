"""The picture of a form that is handed over: its size comes from the student's window. Every page is fictional."""

import asyncio
import inspect
import json
import shutil
import subprocess
from types import SimpleNamespace

import pytest

from app.core.browser import viewer
from app.core.sessions.connections import Expired
from app.features.student_portal.bridge import LivePortalBridge
from app.features.student_portal.container import live
from app.features.student_portal.container.boundary import ROOM, valid_room
from app.features.student_portal.container.screen import LARGEST
from app.features.student_portal.container.window import BrowserPortal
from tests.support.portal_pages import PRACTICE


@pytest.mark.parametrize(
	'room',
	[
		None,
		'wide',
		[],
		[390],
		[390, 700, 1],
		(390, 700),
		[390.5, 700],
		['390', '700'],
		[True, 700],
		[0, 0],
		[319, 700],
		[1281, 800],
		[1200, 1001],
	],
)
def test_only_whole_numbers_within_the_limits_are_a_size(room):
	assert valid_room([1200, 800]) and valid_room([390, 700])
	assert not valid_room(room)


def test_a_phone_gets_a_page_of_its_own_width_and_no_picture_exceeds_the_screen():
	assert live.picture(1200, 800) == (1200, 800, 0)
	assert live.picture(844, 330) == (844, 330, 0)
	# 500 wide at a quarter larger is a page of 400. The shape is that of the phone, so it fills its window.
	assert live.picture(390, 700) == (500, 897, 2)
	for width in ROOM[0]:
		for height in ROOM[1]:
			wide, high, _ = live.picture(width, height)
			assert live.NARROWEST <= wide <= LARGEST[0] and high <= LARGEST[1]


def test_the_display_takes_the_place_of_no_step_of_the_agent_by_accident():
	# A new method of the display once had the name of the step that opens a link, and no form could be reached any more.
	for name, own in vars(live.UniversityPortal).items():
		if name != '__init__' and inspect.isfunction(own) and (step := getattr(BrowserPortal, name, None)):
			assert list(inspect.signature(own).parameters) == list(inspect.signature(step).parameters), name


class Process:
	"""A worker that answers when it is told to."""

	returncode = None

	def __init__(self):
		self.asked, self.answer = [], asyncio.Event()
		self.stdin = self.stdout = self

	def write(self, line):
		self.asked.append(json.loads(line))

	async def drain(self):
		pass

	async def readline(self):
		await self.answer.wait()
		return b'{"state": "fitted"}\n'

	def close(self):
		self.returncode = 0

	async def wait(self):
		return 0


@pytest.mark.asyncio
async def test_a_student_who_leaves_while_the_size_changes_keeps_the_form():
	bridge = LivePortalBridge()
	bridge.process = process = Process()
	fit = asyncio.create_task(bridge.fit([390, 700]))
	await asyncio.sleep(0.05)
	assert process.asked == [{'op': 'fit', 'report': '', 'room': [390, 700]}]
	# The connection of the display ends, for example because the phone was turned and the page loaded again.
	fit.cancel()
	await asyncio.sleep(0.05)
	assert not bridge.closed
	process.answer.set()
	await bridge.fitting
	assert not bridge.closed and not bridge.failure
	# The next command gets its own answer, not a late one.
	await bridge.fit([1200, 800])
	assert process.asked[-1]['room'] == [1200, 800] and not bridge.closed

	await bridge.fit([9999, 800])
	bridge.view_finished = True
	await bridge.fit([844, 330])
	assert len(process.asked) == 2


class Socket:
	"""The student's end of the display."""

	headers = {'origin': 'http://test', 'sec-fetch-site': 'same-origin'}
	url = SimpleNamespace(netloc='test')

	def __init__(self, flow, first, *messages):
		self.first, self.messages, self.shown = first, list(messages), []

		def check(owner, proof):
			if proof != 'proof':
				raise Expired
			return SimpleNamespace(records=flow, deadline=asyncio.get_running_loop().time() + 20)

		sessions = SimpleNamespace(check=check, keep=lambda _: asyncio.get_running_loop().time() + 20)
		self.app = SimpleNamespace(state=SimpleNamespace(public_origin=None, private_sessions=sessions))

	async def accept(self):
		pass

	async def close(self, code=1000):
		pass

	async def receive_json(self):
		return self.first

	async def receive(self):
		await asyncio.sleep(0.01)
		return self.messages.pop(0) if self.messages else {'type': 'websocket.disconnect'}

	async def send_bytes(self, data):
		self.shown.append(data)


class Bridge:
	view_finished = closed = False

	def __init__(self):
		self.did, self.viewing = [], None

	async def fit(self, room):
		self.did.append(('fit', room))

	async def display(self):
		self.did.append(('display',))
		sink = SimpleNamespace(
			write=lambda data: self.did.append(('typed', data)), drain=lambda: asyncio.sleep(0), close=lambda: None
		)
		return SimpleNamespace(stdin=sink, stdout=asyncio.StreamReader(), returncode=0, wait=lambda: asyncio.sleep(0))


def shown(stage, first, *messages):
	bridge = Bridge()
	flow = SimpleNamespace(
		live=True,
		bridge=bridge,
		stage=stage,
		verified=stage == 'submit',
		revoked=False,
		step='step',
		login_deadline=0,
		login_expired=lambda: False,
	)
	asyncio.run(viewer.display(Socket(flow, {'proof': 'proof', 'step': 'step', **first}, *messages), 'owner'))
	assert not bridge.viewing
	return bridge.did


def words(value):
	return {'type': 'websocket.receive', 'text': json.dumps(value)}


KEY = b'\x04\x01\x00\x00\x00\x00\x00a'
PRESS = {'type': 'websocket.receive', 'bytes': KEY}


def test_the_form_takes_the_size_of_the_window_before_it_is_shown_and_whenever_that_changes():
	assert shown('submit', {'room': [1200, 800]}, PRESS, words({'room': [844, 330]}), PRESS) == [
		('fit', [1200, 800]),
		('display',),
		('typed', KEY),
		('fit', [844, 330]),
		('typed', KEY),
	]
	# A page from before this change says no size and still sees the form.
	assert shown('submit', {}, PRESS) == [('display',), ('typed', KEY)]


def test_sign_in_keeps_its_own_size_and_other_words_end_the_connection():
	assert shown('waiting', {'room': [1200, 800]}, words({'room': [844, 330]}), PRESS) == [('display',), ('typed', KEY)]
	assert shown('submit', {}, words({'url': 'https://m.bufs.ac.kr'}), PRESS) == [('display',)]
	assert shown('submit', {}, words({'room': [1200, 800], 'more': 'x' * 80}), PRESS) == [('display',)]
	assert shown('submit', {'size': [1200, 800]}, PRESS) == []


# Runs in the real container without a network. Only the pages are made up.
INSIDE = """
import asyncio, json
from app.features.student_portal.container import live, screen
from app.features.student_portal.container.catalog import HOME, REPORTS
KEY = 'course_evaluation'
FORM = 'https://m.bufs.ac.kr' + REPORTS[KEY].address
LOGIN = 'https://login.bufs.ac.kr/fixture'
SEARCH = 'https://m.bufs.ac.kr/search'
EXTRA = f'''<select id="long">{"<option>x</option>" * 60}</select>
<button id="find" onclick="window.open('{SEARCH}','s','width=400,height=300')">find</button>'''
class Campus(live.UniversityPortal):
    async def prepare_context(self):
        self.signed = False
        async def fixture(route):
            url = route.request.url
            if url == LOGIN:
                self.signed, body = True, 'sign in'
            elif url == HOME:
                body = MENU if self.signed else f'<button onclick="location.href={LOGIN!r}">통합로그인</button>'
            elif url == FORM:
                body = EVALUATION.replace('</body>', EXTRA + '</body>') if '</body>' in EVALUATION else EVALUATION + EXTRA
            elif url == SEARCH:
                body = '<button onclick="window.close()">ok</button>'
            else:
                return await route.abort()
            await route.fulfill(content_type='text/html; charset=utf-8', body=body)
        await self.context.route('**/*', fixture)
        await super().prepare_context()
seen = {}
async def run():
    portal = Campus()
    async def note(name):
        with screen.Display() as display:
            size = list(display.size())
        inner, above = await portal.report.evaluate('[[innerWidth, innerHeight], screenY + outerHeight - innerHeight * devicePixelRatio]')
        kept = await portal.report.evaluate('[window.kept, document.querySelector("[name=note]").value]')
        seen[name] = {'screen': size, 'page': inner, 'kept': kept, 'bar': round(above)}
    try:
        await portal.open()
        with screen.Display() as display:
            seen['sign-in'] = list(display.size())
        await portal.page.goto(HOME)
        while not await portal.verify():
            await asyncio.sleep(.2)
        link = await portal.navigate('survey', KEY, filling=True)
        await portal.navigate('follow', KEY, link['cursor'], 1, filling=True)
        await portal.report.evaluate('window.kept = 1; document.querySelector("[name=note]").value = "typed"')
        assert (await portal.present(KEY))['state'] == 'shown'
        await note('handed over')
        # What the browser itself says to the student, such as in its message boxes and for the order of a date.
        seen['words'] = await portal.report.evaluate(
            '(() => { const place = document.createElement("input"); place.required = true; return place.validationMessage; })()')
        await portal.fit(390, 700); await asyncio.sleep(.5); await note('phone')
        await portal.fit(844, 330); await asyncio.sleep(.5); await note('turned')
        # A message box holds the size back until the student has answered it.
        box = asyncio.create_task(portal.report.evaluate('confirm("really")'))
        await asyncio.sleep(.5)
        await portal.fit(1200, 800)
        with screen.Display() as display:
            seen['while asked'] = list(display.size())
        await portal.boxes[-1].dismiss(); await box; await asyncio.sleep(1); await note('answered')
        await portal.report.evaluate('document.querySelector("#find").click()')
        await asyncio.sleep(1.5)
        window = portal.popups[-1]
        seen['window'] = await window.evaluate('[screenX, screenY, outerWidth, outerHeight]')
        # A press beside the window goes back to the form and presses nothing on it.
        await portal.report.mouse.click(5, 790)
        await asyncio.sleep(1)
        seen['closed'] = [window.is_closed(), await portal.report.evaluate('document.querySelectorAll("#bufs-cover").length')]
        await portal.fit(390, 700)
        view = await portal.navigate('reclaim', KEY, filling=True)
        seen['state'] = view['state']
        await note('given back')
    except Exception as error:
        seen['error'] = repr(error)[:300]
    finally:
        await portal.close()
    print(json.dumps(seen))
asyncio.run(run())
"""


@pytest.mark.docker
@pytest.mark.parametrize('language,words', [('ko', '이 입력란을 작성하세요.'), ('en', 'Please fill out this field.')])
def test_a_form_changes_its_size_in_the_real_container_and_loses_nothing(language, words):
	image = LivePortalBridge.image
	if (
		not shutil.which('docker')
		or subprocess.run(['docker', 'image', 'inspect', image], capture_output=True, timeout=20).returncode
	):
		pytest.skip('Build the isolated display image to run this offline acceptance check.')
	bridge = LivePortalBridge()
	bridge.language = language
	menu = '<button>로그아웃</button><div class="navbar-nav"><a href="{0.address}">{0.title}</a></div>'
	from app.features.student_portal.container.catalog import REPORTS

	evaluation = (PRACTICE / 'evaluation.html').read_text(encoding='utf-8')
	data = f'MENU = {menu.format(REPORTS["course_evaluation"])!r}\nEVALUATION = {evaluation!r}\n'
	args = [*bridge.container_args()[:-1], '--network=none', image, 'python', '-u', '-c', data + INSIDE]
	try:
		run = subprocess.run(args, capture_output=True, timeout=85, encoding='utf-8')
	finally:
		subprocess.run(['docker', 'rm', '-f', bridge.name], capture_output=True, timeout=30)
	seen = json.loads(run.stdout or '{}')
	assert 'error' not in seen and seen, (seen, run.stderr[-600:])
	assert seen['sign-in'] == [758, 608] and seen['words'] == words
	kept = {'kept': [1, 'typed'], 'bar': 0}
	assert seen['handed over'] == {'screen': [1200, 800], 'page': [1200, 800], **kept}
	assert seen['phone'] == {'screen': [500, 897], 'page': [400, 718], **kept}
	assert seen['turned'] == {'screen': [844, 330], 'page': [844, 330], **kept}
	assert seen['while asked'] == [844, 330]
	assert seen['answered'] == {'screen': [1200, 800], 'page': [1200, 800], **kept}
	# The bar of the opened window lies above the picture, and a strip of the form stays in sight below it.
	assert seen['window'] == [220, -35, 760, 779]
	assert seen['closed'] == [True, 0]
	assert seen['state'] == 'page' and seen['given back']['page'] == [1460, 990] and seen['given back']['kept'] == [1, 'typed']
