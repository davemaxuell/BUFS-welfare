"""The line between a reader on the server and a window of the student's own Chrome. The test plays the page and the reader."""

import asyncio
import contextlib
import json

import pytest
import pytest_asyncio
from websockets.asyncio.client import connect
from websockets.exceptions import ConnectionClosed

from app.core.browser import lent_window
from app.core.browser.lent_window import LentWindow

pytestmark = pytest.mark.asyncio
ASKED = {'id': 1, 'method': 'Page.enable', 'sessionId': 'tab-1'}
ANSWER = {'id': 1, 'sessionId': 'tab-1', 'result': {}}


class Line:
	"""One line of the page. It ends when the test breaks it, or when the server hangs up."""

	def __init__(self):
		self.came, self.goes, self.ended = asyncio.Queue(), asyncio.Queue(), False
		self.serving: asyncio.Task | None = None

	async def send_text(self, text):
		if self.ended:
			raise RuntimeError('The line is broken.')
		self.came.put_nowait(json.loads(text))

	async def send_json(self, message):
		await self.send_text(json.dumps(message))

	async def receive_text(self):
		text = await self.goes.get()
		if text is None:
			raise RuntimeError('The line is broken.')
		return text

	async def close(self, code=1000):
		self.ended = True
		self.goes.put_nowait(None)

	def say(self, n, message=None, *, seen=0, **more):
		self.goes.put_nowait(json.dumps({'n': n, 'seen': seen, **({'say': json.dumps(message)} if message else {}), **more}))


@contextlib.asynccontextmanager
async def served(window, line, seen=0):
	"""Gives the first words of the server."""
	line.serving = asyncio.create_task(window.serve(line, seen))
	try:
		yield await asyncio.wait_for(line.came.get(), 5)
	finally:
		await line.close()
		await ended(line)


async def ended(line):
	"""Why the server has left the line."""
	await asyncio.wait([line.serving], timeout=5)
	return line.serving.exception()


async def next_of(source):
	return await asyncio.wait_for(source.get() if isinstance(source, asyncio.Queue) else source.recv(), 5)


@pytest_asyncio.fixture
async def window():
	window = LentWindow()
	yield window
	await window.close()


async def test_a_line_that_breaks_takes_nothing_with_it(window):
	async with connect(await window.address()) as reader:
		first = Line()
		async with served(window, first) as told:
			assert told == {'seen': 0}
			for number in (1, 2, 3):
				await reader.send(json.dumps(ASKED | {'id': number}))
			assert [(await next_of(first.came))['n'] for _ in range(3)] == [1, 2, 3]
			first.say(1, ANSWER, seen=1)
			assert json.loads(await next_of(reader)) == ANSWER
		# The page has only the first one. It says its own second message on the next line, and repeats the first.
		second = Line()
		async with served(window, second, seen=1) as told:
			assert told == {'seen': 1}
			again = [await next_of(second.came) for _ in range(2)]
			assert [(part['n'], json.loads(part['say'])['id']) for part in again] == [(2, 2), (3, 3)]
			second.say(1, ANSWER, seen=3)
			second.say(2, ANSWER | {'id': 2}, seen=3)
			assert json.loads(await next_of(reader)) == ANSWER | {'id': 2}
			assert not window.waiting


async def test_a_long_message_comes_in_pieces_and_one_that_is_too_long_ends_the_line(window, monkeypatch):
	monkeypatch.setattr(lent_window, 'MOST_SAID', 400)
	line, text = Line(), json.dumps(ANSWER | {'result': {'value': '가' * 100}}, ensure_ascii=False)
	async with connect(await window.address()) as reader, served(window, line):
		for number, piece in enumerate((text[:100], text[100:]), 1):
			line.say(number, say=piece, more=number == 1)
		assert json.loads(await next_of(reader))['result'] == {'value': '가' * 100}
		for number in (3, 4):
			line.say(number, say='x' * 300, more=True)
		assert isinstance(await ended(line), ValueError)


@pytest.mark.parametrize(
	'method', ['Browser.downloadWillBegin', 'Page.downloadWillBegin', 'Page.fileChooserOpened', 'Page.screencastFrame']
)
async def test_a_page_cannot_speak_to_the_reader_about_a_file(window, method):
	"""The driver of the reader would look for it on the server."""
	line = Line()
	async with connect(await window.address()) as reader, served(window, line):
		line.say(
			1, {'method': method, 'params': {'guid': '../../data/web.db', 'frameId': '1', 'url': 'x', 'suggestedFilename': 'x'}}
		)
		line.say(2, ANSWER | {'id': 7, 'method': method, 'params': {'guid': '../../data/web.db'}})
		line.say(3, {'sessionId': 'tab-1', 'method': 'Page.frameNavigated', 'params': {'frame': {}}})
		assert json.loads(await next_of(reader))['method'] == 'Page.frameNavigated'


@pytest.mark.parametrize('said', [[], {'method': ['Browser.downloadWillBegin']}, {'id': 1, 'result': 'x'}, {'id': 1, 'other': 1}])
async def test_what_is_no_message_of_a_browser_ends_the_line(window, said):
	line = Line()
	async with connect(await window.address()) as reader, served(window, line):
		line.say(1, say=json.dumps(said))
		assert isinstance(await ended(line), ValueError)
		with pytest.raises(TimeoutError):
			await asyncio.wait_for(reader.recv(), 0.1)


async def test_only_the_reader_gets_in_and_only_one(window):
	address = await window.address()
	stranger = address.rpartition('/')[0]
	for place in (stranger, stranger + '/other'):
		async with connect(place) as line:
			with pytest.raises(ConnectionClosed):
				await next_of(line)
	async with connect(address) as reader, connect(address) as second:
		with pytest.raises(ConnectionClosed):
			await next_of(second)
		assert reader.close_code is None


async def test_the_server_asks_whether_the_student_is_signed_in_and_does_not_wait_forever(window, monkeypatch):
	line = Line()
	async with served(window, line):
		asking = asyncio.create_task(window.look(show=True))
		assert (await next_of(line.came))['look'] == {'show': True}
		line.say(1, state='out')
		assert await asking == 'out'
		monkeypatch.setattr(lent_window, 'LOOK_SECONDS', 0.05)
		with pytest.raises(RuntimeError):
			await window.look(show=False)


async def test_the_reader_ends_when_the_extension_has_gone_and_everything_ends_with_the_visit(window):
	line = Line()
	async with connect(await window.address()) as reader, served(window, line):
		line.say(1, state='gone')
		with pytest.raises(ConnectionClosed):
			await next_of(reader)
	last = Line()
	async with served(window, last, seen=0):
		asking = asyncio.create_task(window.look(show=True))
		await next_of(last.came)
		await window.close()
		assert last.ended
		with pytest.raises(RuntimeError):
			await asking
		for late in (window.look(show=True), window.address()):
			with pytest.raises(RuntimeError):
				await late
