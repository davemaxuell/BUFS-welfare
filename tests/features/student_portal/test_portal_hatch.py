"""The student's own files: only they send one in, only while the page is theirs, and papers go to nobody else."""

import asyncio
import io
import json
import sys
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import pytest
from starlette.websockets import WebSocketDisconnect

from app.features.student_portal.container import worker
from app.features.student_portal.container.catalog import REPORTS
from app.features.student_portal.container.hatch import MAX_BYTES, Hatch, from_browser, from_student, pack, unpack
from app.features.student_portal.container.view import concealed
from app.features.student_portal.container.window import HELD as HOLDS
from app.features.student_portal.container.window import BrowserPortal, Wish
from app.features.student_portal.demo import simulation
from tests.support.portal import Browser, press
from tests.support.portal_forms import CHECK, FORM, HERE, WHY, FormWindow, Helper, api_of, drawn, helping, served
from tests.support.portal_pages import PRACTICE, pick
from tests.support.private import BASE, request_private

PLACE = '<p><label for="proof">증빙서류</label> <input type="file" id="proof" name="proof"{}></p>'
STOPS = ({'move': 'stop'}, {'move': 'stop'})


class Told:
	"""The student's page, as far as the private browser can tell."""

	def __init__(self, portal):
		self.messages, self.files = [], []
		portal.tell = self

	async def __call__(self, message, data=b''):
		self.messages.append(message)
		if data:
			self.files.append(data)

	async def of(self, *names):
		"""The next message that holds one of these."""
		async with asyncio.timeout(15):
			while True:
				for message in self.messages:
					if message and set(names) & message.keys() and message != {'paper': None}:
						self.messages.remove(message)
						return message
				await asyncio.sleep(0.05)


def stored(folder: Path, name='진단서 홍길동.jpg', data=b'\xff\xd8 made up') -> tuple[Path, list[Path]]:
	folder = folder / 'given'
	folder.mkdir(exist_ok=True)
	(folder / name).write_bytes(data)
	return folder, [folder / name]


HELD = "[...document.querySelector('#proof').files].map(file => [file.name, file.size])"


@pytest.mark.browser
@pytest.mark.asyncio
async def test_a_file_goes_in_only_while_the_student_has_the_page_and_its_name_stays_theirs(tmp_path):
	shown = f'<p>접수된 파일 진단서 홍길동.jpg</p>{WHY}'
	body = f'<form method="post">{WHY}{PLACE.format(" accept=.jpg")}<button>신청</button></form>'
	portal = await drawn(api_of(), body, sent := [], {'POST': shown}, 'leave')
	told, model = Told(portal), Helper(CHECK, *STOPS)
	agent = helping(portal, model, 'leave')
	try:
		start = asyncio.create_task(agent.run())
		while not portal.report:
			await asyncio.sleep(0.05)
		assert (await start).handover and not portal.wants(1)
		await portal.report.click('#proof')
		asked = await told.of('ask')
		assert asked == {'ask': 1, 'many': False, 'kinds': '.jpg'} and from_browser(asked)
		folder, paths = stored(tmp_path)
		assert not await portal.attach(2, folder, paths)
		assert await portal.attach(1, folder, paths) and not await portal.attach(1, folder, paths)
		assert await portal.report.evaluate(HELD) == [[paths[0].name, paths[0].stat().st_size]]
		# Choosing alone sent nothing, and only the student's press does.
		assert not sent
		await portal.report.click('form button')
		await portal.report.wait_for_selector('text=접수된 파일')
		assert len(sent) == 1
		await agent.give_back()
		assert '진단서 홍길동' not in str(model.inputs) and '접수된 파일' in str(model.inputs)
		await portal._close_report()
		assert not folder.exists()
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_file_named_after_the_document_does_not_hide_the_words_of_the_page(tmp_path):
	class Chooser:
		async def set_files(self, paths, timeout):
			self.held = paths

	portal = BrowserPortal()
	portal.presenting, portal.readable = True, '복학은 전역증명서를 첨부합니다.\njpg 파일만 올릴 수 있습니다.'
	portal.wish = Wish(1, chooser := Chooser(), {})
	paths = [tmp_path / name for name in ('전역증명서.pdf', '김하늘 병적기록.jpg')]
	for path in paths:
		path.write_bytes(b'made up')
	assert await portal.attach(1, tmp_path, paths) and chooser.held == paths
	for line in portal.readable.splitlines():
		assert concealed(line, portal.own) == line
	assert '병적기록' not in concealed('올린 파일: 전역증명서.pdf, 김하늘 병적기록.jpg', portal.own)


@pytest.mark.browser
@pytest.mark.asyncio
async def test_a_page_that_asks_for_a_file_while_the_agent_works_gets_none(tmp_path):
	body = f"""{PLACE.format('')}<button type="button" onclick="proof.click()">안내 보기</button>
		<a download="성적.pdf" href="data:application/pdf,x" id="save"></a><button type="button" onclick="save.click()">서식 보기</button>
		<button type="button" onclick="window.print()">인쇄 보기</button>"""
	portal = await drawn(api_of(), body, sent := [], key='surveys')
	told, model = (
		Told(portal),
		Helper(*map(press, ('button 안내 보기', 'button 서식 보기', 'button 인쇄 보기')), CHECK, effects=['Shows'] * 3),
	)
	try:
		assert (await helping(portal, model, 'surveys').run()).handover
		await asyncio.sleep(0.5)
		assert told.messages == [] and portal.wish is None and not sent
		folder, paths = stored(tmp_path)
		assert not await portal.attach(0, folder, paths) and not await portal.attach(1, folder, paths)
	finally:
		await portal.close()


@pytest.mark.browser
@pytest.mark.asyncio
async def test_a_request_ends_with_the_students_turn(tmp_path):
	body = f'<form method="post">{PLACE.format(" onchange=this.form.submit()")}<button>신청</button></form>'
	portal = await drawn(api_of(), body, sent := [], key='leave')
	told, agent = Told(portal), helping(portal, Helper(CHECK, *STOPS), 'leave')
	try:
		assert (await agent.run()).handover
		await portal.report.click('#proof')
		number = (await told.of('ask'))['ask']
		await agent.give_back()
		# The line is hung up, and the late file reaches nothing, not even a page that would send it at once.
		assert None in told.messages and not portal.wants(number)
		assert not await portal.attach(number, *stored(tmp_path)) and not sent
	finally:
		await portal.close()


@pytest.mark.browser
@pytest.mark.asyncio
async def test_an_attached_file_is_not_lost_when_the_agent_presses_a_held_button(tmp_path):
	body = f'<form method="post">{WHY}{PLACE.format("")}<button type="button">미리보기</button><button>신청</button></form>'
	portal = await drawn(api_of(), body, sent := [], key='leave')
	told = Told(portal)
	try:
		assert (await helping(portal, Helper(CHECK), 'leave').run()).handover
		await portal.report.click('#proof')
		assert await portal.attach((await told.of('ask'))['ask'], *stored(tmp_path))
		view = await portal.navigate('reclaim', 'leave', filling=True)
		assert '[파일 첨부됨]' in str(view['lines']) and '진단서' not in str(view)
		view = await portal.navigate('use', 'leave', view['cursor'], pick(view, '미리보기'), filling=True)
		assert HOLDS in view['notices'] and await portal.report.evaluate(HELD) and not sent
	finally:
		await portal.close()


@pytest.mark.browser
@pytest.mark.asyncio
async def test_what_the_page_saves_or_prints_in_the_students_turn_goes_to_them_alone():
	pytest.importorskip('pypdf')
	paper = "const w = window.open('', '_blank'); w.document.write('<h1>신청서</h1>'); w.document.close(); w.print(); w.close()"

	async def answer(request):
		return (
			f"""{WHY}<button type="button" id="save" onclick="const a = document.createElement('a'); a.download = '신청서.pdf';
			a.href = window.URL.createObjectURL(new Blob(['%PDF- from the page'])); a.click()">저장</button>
			<button type="button" id="print" onclick="{paper}">출력</button><iframe id="v" srcdoc="<p>확인서</p>"></iframe>
			<button type="button" id="frame" onclick="v.contentWindow.print()">인쇄</button>"""
			if request.url == HERE
			else None
		)

	portal = await served(answer)
	told, model = Told(portal), Helper(CHECK, *STOPS)
	agent = helping(portal, model, 'leave')
	try:
		assert (await agent.run()).handover
		await portal.report.click('#save')
		assert await told.of('paper') == {'paper': 19, 'name': '신청서.pdf'} and told.files == [b'%PDF- from the page']
		for button in ('#print', '#frame'):
			await portal.report.click(button)
			made = await told.of('paper')
			assert from_browser(made) and made['paper'] == len(told.files[-1]) and told.files[-1].startswith(b'%PDF-')
		assert len(portal.context.pages) == 2
		await agent.give_back()
		assert '%PDF' not in str(model.inputs)
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_print_that_never_ends_is_given_up_and_the_student_hears_it(monkeypatch):
	monkeypatch.setattr('app.features.student_portal.container.window.PAPER_SECONDS', 0.05)
	portal = BrowserPortal()
	portal.page_key, told = 'transcript', Told(portal)
	portal._start_paper(asyncio.Event().wait())
	assert (await told.of('paper'))['paper'] == 0 and not told.files


@pytest.mark.browser
@pytest.mark.asyncio
async def test_a_printed_document_is_taken_home_whole_and_only_when_nothing_else_runs():
	pypdf = pytest.importorskip('pypdf')
	body = (PRACTICE / 'printed.html').read_text(encoding='utf-8')
	portal = await drawn(api_of(), body, [], key='credit_audit')
	told = Told(portal)
	try:
		link = await portal.navigate('survey', 'credit_audit')
		assert not await portal.has_paper()
		view = await portal.navigate('follow', 'credit_audit', link['cursor'], 1)
		assert await portal.has_paper() and any('영어회화' in line for line in view['lines'])
		before = await portal.report.content()
		portal.acting = True
		portal.want_paper()
		assert (await told.of('paper'))['paper'] == 0 and not told.files
		portal.acting = False
		portal.want_paper()
		assert (await told.of('paper')) == {'paper': len(told.files[0]), 'name': REPORTS['credit_audit'].title + '.pdf'}
		import io

		pages = [page.extract_text() for page in pypdf.PdfReader(io.BytesIO(told.files[0])).pages]
		assert len(pages) == 2 and '영어회화' in pages[0] and '한국사' in pages[1]
		assert '학업성적사정표' not in ''.join(pages) and 'Print' not in ''.join(pages)
		assert await portal.report.content() == before
		# The next command comes first, and the student hears that nothing came of it.
		portal.want_paper()
		await asyncio.sleep(0.1)
		await portal.stop_paper()
		assert (await told.of('paper'))['paper'] == 0 and len(told.files) == 1
		await portal.navigate('survey', 'transcript')
		assert not await portal.has_paper()
	finally:
		await portal.close()


@pytest.mark.parametrize(
	'message',
	[
		{'give': 1, 'files': [{'name': name, 'size': 1}]}
		for name in ('../a.pdf', 'a/b', 'a\\b', '..', ' ', '', 'a\0b', 'a\nb', 'a' * 256, 7)
	]
	+ [{'give': 1, 'files': [{'name': 'a', 'size': size}]} for size in (-1, True, '1', MAX_BYTES + 1)]
	+ [
		{'give': 1, 'files': [{'name': 'a', 'size': 1}] * 11},
		{'give': 1, 'files': [{'name': 'a', 'size': MAX_BYTES}] * 2},
		{'give': 1, 'files': [{'name': 'a', 'size': 1, 'path': '/etc'}]},
		{'give': True, 'files': []},
		{'give': 1},
		{'want': 'page'},
		{'want': 'paper', 'report': 'contact_details'},
		['want'],
		None,
	],
)
def test_the_students_page_can_only_offer_files_or_ask_for_the_open_document(message):
	assert from_student(message) is None


@pytest.mark.parametrize(
	'message',
	[
		{'ask': 1, 'many': 1, 'kinds': ''},
		{'ask': 1, 'many': True, 'kinds': 'x' * 301},
		{'ask': 0, 'why': '홍길동'},
		{'paper': 5, 'name': '../a'},
		{'paper': 2**30, 'name': 'a.pdf'},
		{'given': 1, 'ok': True, 'text': '성적'},
		{'lines': ['성적']},
		'성적',
	],
)
def test_the_private_browser_cannot_tell_anything_else_on_this_line(message):
	assert from_browser(message) is None


class Out:
	def __init__(self):
		self.pieces, self.closed = asyncio.StreamReader(), False

	def write(self, data):
		self.pieces.feed_data(data)

	async def drain(self):
		pass

	def close(self):
		self.closed = True


@pytest.mark.asyncio
@pytest.mark.parametrize('wanted', [True, False])
async def test_a_file_is_put_together_in_the_container_under_its_own_name(tmp_path, monkeypatch, wanted):
	monkeypatch.setattr('app.features.student_portal.container.hatch.GIVEN', str(tmp_path / 'given'))
	got = []

	class Window:
		async def repeat_wish(self):
			pass

		def wants(self, number):
			return wanted

		async def attach(self, number, folder, paths):
			got.extend((path.name, path.read_bytes()) for path in paths)
			return wanted

	hatch, stream, out = Hatch(Window()), asyncio.StreamReader(), Out()
	long = unicodedata.normalize('NFD', '진단서' * 30) + '.jpg'
	stream.feed_data(
		pack({'give': 1, 'files': [{'name': long, 'size': 5}, {'name': '빈 파일', 'size': 0}]}) + pack(b'abc') + pack(b'de')
	)
	# More than was announced ends the line.
	stream.feed_data(pack(b'more'))
	stream.feed_eof()
	await hatch._serve(stream, out)
	(name, data), empty = got
	assert name.startswith('진단서진단서') and name.endswith('.jpg') and len(name.encode()) <= 255
	assert data == (b'abcde' if wanted else b'') and empty == ('빈 파일', b'')
	assert await unpack(out.pieces) == {'given': 1, 'ok': wanted} and out.closed and hatch.out is None
	assert len(list((tmp_path / 'given').iterdir())) == int(wanted)


class Line:
	"""Stands in for `docker exec`: what the server writes to the container, and what comes back."""

	def __init__(self):
		self.heard, self.stdout, self.returncode, self.stdin = [], asyncio.StreamReader(), 0, self

	def write(self, data):
		self.heard.append(data)

	async def drain(self):
		pass

	def close(self):
		pass

	async def wait(self):
		return 0


class Shown(FormWindow):
	live, view_finished, closed, paper = True, False, False, False

	def __init__(self):
		super().__init__()
		self.lines = []

	async def files(self):
		self.lines.append(Line())
		self.lines[-1].stdout.feed_data(pack({'ask': 1, 'many': False, 'kinds': ''}))
		return self.lines[-1]

	async def has_paper(self, key):
		return self.paper


def at_the_form(client):
	b = Browser(client)
	b.window = Shown()
	client.app.state.portal_factory = type('Live', (), {'live': True, '__new__': lambda cls: b.window})
	start = request_private(client, 'start_records', language='ko').json()
	b.proof, b.step = start['proof'], start['step']
	b.model = client.app.state.private_interpreter = Helper(CHECK, {'move': 'answer', 'keep': [1]})
	b.model.intent, b.model.source = 'Fill', FORM
	b.act('plan', 'consent', text='수업평가 같이 써 줘')
	b.act('research', 'waiting')
	b.act('resume', 'submit')
	return b


def test_files_pass_only_for_the_tab_that_has_the_form_and_only_as_announced(client):
	b = at_the_form(client)
	url, auth = 'ws://127.0.0.1/api/portal/files', {'proof': b.proof, 'step': b.step}

	def refused(payload, *messages, origin=BASE, opens=False):
		"""How many pieces reached the container before the line was cut."""
		before = len(b.window.lines)
		with pytest.raises(WebSocketDisconnect), client.websocket_connect(url, headers={'Origin': origin}) as sock:
			sock.send_json(payload)
			for message in messages:
				sock.send_bytes(message) if isinstance(message, bytes) else sock.send_text(json.dumps(message))
			# It hears the open request of the page at most, and then the line is cut.
			for _ in range(2):
				if sock.receive()['type'] == 'websocket.close':
					raise WebSocketDisconnect
		assert len(b.window.lines) - before == int(opens)
		return len(b.window.lines[-1].heard) if opens else 0

	give = {'give': 1, 'files': [{'name': '진단서.jpg', 'size': 5}]}
	refused(auth, origin='https://evil.example')
	refused({**auth, 'proof': 'another-session'})
	refused({**auth, 'step': '0' * 8})
	assert refused(auth, {'want': 'paper'}, opens=True) == 0
	assert refused(auth, b'abc', opens=True) == 0
	assert refused(auth, give, b'abc', b'defg', opens=True) == 2
	assert refused(auth, give, give, opens=True) == 1
	with client.websocket_connect(url, headers={'Origin': BASE}) as old:
		old.send_json(auth)
		assert old.receive_json() == {'ask': 1, 'many': False, 'kinds': ''}
		# The same tab comes back on another network, before anyone knows that its first line is dead.
		with client.websocket_connect(url, headers={'Origin': BASE}) as sock:
			sock.send_json(auth)
			assert sock.receive_json() == {'ask': 1, 'many': False, 'kinds': ''}
			assert old.receive()['type'] == 'websocket.close'
			sock.send_text(json.dumps(give))
			sock.send_bytes(b'abcde')
			line = b.window.lines[-1]
			client.portal.call(line.stdout.feed_data, pack({'given': 1, 'ok': True}))
			assert sock.receive_json() == {'given': 1, 'ok': True} and line.heard == [pack(give), pack(b'abcde')]
			# Whatever else a page could make the container say is not passed on.
			client.portal.call(line.stdout.feed_data, pack({'lines': ['성적 A+']}))
			assert sock.receive()['type'] == 'websocket.close'


@pytest.mark.parametrize('paper', [True, False])
def test_a_paper_is_offered_only_after_a_lookup_that_ended_on_one(client, paper):
	b = at_the_form(client)
	old, b.window.paper = {'proof': b.proof, 'step': b.step}, paper
	assert b.act('done', 'blocked').get('paper', False) is paper
	with client.websocket_connect('ws://127.0.0.1/api/portal/files', headers={'Origin': BASE}) as sock:
		sock.send_json(old)
		assert sock.receive()['type'] == 'websocket.close' and not b.window.lines
	with client.websocket_connect('ws://127.0.0.1/api/portal/files', headers={'Origin': BASE}) as sock:
		sock.send_json({'proof': b.proof, 'step': b.step})
		if not paper:
			assert sock.receive()['type'] == 'websocket.close' and not b.window.lines
			return
		assert 'ask' in sock.receive_json()
		sock.send_text(json.dumps({'want': 'paper'}))
		line = b.window.lines[0]
		data = b'%PDF-' + b'x' * 70000
		for piece in ({'paper': None}, {'paper': len(data), 'name': '확인서.pdf'}, data[:65536], data[65536:]):
			client.portal.call(line.stdout.feed_data, pack(piece))
		assert sock.receive_json() == {'paper': None} and sock.receive_json()['paper'] == len(data)
		assert sock.receive_bytes() + sock.receive_bytes() == data and line.heard == [pack({'want': 'paper'})]
		# A file has no way in when the student does not have the page.
		sock.send_text(json.dumps({'give': 1, 'files': []}))
		assert sock.receive()['type'] == 'websocket.close' and len(line.heard) == 1


def test_a_new_size_of_the_window_does_not_break_off_a_document(monkeypatch):
	"""The keyboard of a phone can open while the document is still being made."""
	made = []

	class Page(BrowserPortal):
		def __init__(self):
			super().__init__()
			self.making = asyncio.create_task(self.printing())

		async def printing(self):
			await asyncio.sleep(0.5)
			made.append('document')

		async def close(self):
			await asyncio.gather(self.making, return_exceptions=True)

	command, said = json.dumps({'op': 'fit', 'report': '', 'room': [390, 700]}), io.BytesIO()
	monkeypatch.setattr(simulation, 'FictionalPortal', Page)
	monkeypatch.setattr(sys, 'argv', ['worker'])
	monkeypatch.setattr(sys, 'stdin', SimpleNamespace(buffer=io.BytesIO(command.encode() + b'\n')))
	monkeypatch.setattr(sys, 'stdout', SimpleNamespace(buffer=said))
	asyncio.run(worker.run())
	assert json.loads(said.getvalue()) == {'state': 'fitted'} and made == ['document']
