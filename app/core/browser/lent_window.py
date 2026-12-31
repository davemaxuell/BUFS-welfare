"""A window of the student's own Chrome, for a reader that needs the page itself and not only an address of it.

The reader is a program of its own on this computer and speaks the protocol of the browser. Everything it says goes from here to the
student's page, from there to our extension, and back. Nothing is kept on the way. What the reader may do in the window, the extension
decides, see `app/extension/lend.js`. What the window may say to the reader is decided here, because anybody can send whatever they like
instead of what our extension says.
"""

import asyncio
import contextlib
import json
import secrets
from collections import deque
from typing import Literal

from pydantic import BaseModel, ConfigDict
from starlette.websockets import WebSocket, WebSocketDisconnect
from websockets.asyncio.server import Server, ServerConnection, serve
from websockets.exceptions import ConnectionClosed

from .viewer import hang_up

# Characters that may wait for the page.
MOST_CHARS = 2**25
# And of one message that comes from it. It is taken apart in the server, which serves nobody in that time.
MOST_SAID = 2**22
# The page may first have to find its way back to us.
LOOK_SECONDS = 20


# What the reader needs to hear of a window. Never add a word about a file. The driver of the reader takes the name of a download as a
# place on this computer, reads what is there and deletes it in the end.
EVENTS = frozenset(
	{
		'Fetch.requestPaused',
		'Inspector.targetCrashed',
		'Lend.sent',
		'Network.loadingFailed',
		'Network.loadingFinished',
		'Network.requestServedFromCache',
		'Network.requestWillBeSent',
		'Network.responseReceived',
		'Page.frameAttached',
		'Page.frameDetached',
		'Page.frameNavigated',
		'Page.frameRequestedNavigation',
		'Page.javascriptDialogOpening',
		'Page.lifecycleEvent',
		'Page.navigatedWithinDocument',
		'Page.windowOpen',
		'Runtime.bindingCalled',
		'Runtime.executionContextCreated',
		'Runtime.executionContextDestroyed',
		'Runtime.executionContextsCleared',
		'Target.attachedToTarget',
		'Target.detachedFromTarget',
	}
)


class Said(BaseModel):
	"""A message of the browser: the answer to `id`, or the event `method`."""

	model_config = ConfigDict(extra='forbid', strict=True, frozen=True)

	id: int = 0
	sessionId: str = ''
	method: str = ''
	params: dict = {}
	result: dict = {}
	error: dict = {}


class Part(BaseModel):
	"""What the page sends. A long message comes in parts, and each one but the last says that there is more."""

	model_config = ConfigDict(extra='forbid', strict=True, frozen=True)

	n: int
	# The number of the last message that has arrived there.
	seen: int
	say: str = ''
	more: bool = False
	state: Literal['in', 'out', 'gone'] | None = None


class LentWindow:
	"""One visit. A line that breaks takes nothing with it: each side counts what it sends and keeps it until the other one has it."""

	def __init__(self):
		self.line: WebSocket | None = None
		self.order = asyncio.Lock()
		self.sent = self.seen = 0
		self.waiting: deque[tuple[int, str]] = deque()
		self.parts: list[str] = []
		self.looked: asyncio.Future[str] | None = None
		self.server: Server | None = None
		self.reader: ServerConnection | None = None
		self.path = '/' + secrets.token_urlsafe(32)
		self.over = False

	async def look(self, show: bool) -> str:
		"""Whether the student is signed in there. `show` opens the window, or brings it to the front again."""
		self.looked = asyncio.get_running_loop().create_future()
		await self._send(look={'show': show})
		try:
			async with asyncio.timeout(LOOK_SECONDS):
				return await self.looked
		except TimeoutError:
			raise RuntimeError('Nobody answered.') from None

	async def address(self) -> str:
		"""Where the reader finds the window. Only a program on this computer that knows all of it gets in."""
		server = await serve(self._read, '127.0.0.1', 0, max_size=None, compression=None, ping_interval=None)
		if self.over:
			server.close()
			raise RuntimeError('The visit is over.')
		self.server = server
		return f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}{self.path}'

	async def _read(self, reader: ServerConnection):
		if self.over or self.reader or reader.request is None or reader.request.path != self.path:
			return
		self.reader = reader
		with contextlib.suppress(ConnectionClosed, RuntimeError):
			async for message in reader:
				await self._send(say=message)

	async def _send(self, **message):
		async with self.order:
			if self.over:
				raise RuntimeError('The visit is over.')
			self.sent += 1
			self.waiting.append((self.sent, json.dumps({'n': self.sent, 'seen': self.seen, **message}, ensure_ascii=False)))
			if sum(len(text) for _, text in self.waiting) > MOST_CHARS:
				raise RuntimeError('The page takes nothing any more.')
			if self.line:
				# A line that has just broken is about to be replaced, and the next one gets this too.
				with contextlib.suppress(RuntimeError, OSError, WebSocketDisconnect):
					await self.line.send_text(self.waiting[-1][1])

	def _arrived(self, seen: int):
		while self.waiting and self.waiting[0][0] <= seen:
			self.waiting.popleft()

	async def serve(self, line: WebSocket, seen: int):
		"""Until this line ends, or a newer one takes over. The page says first what it has, and hears what has come here."""
		if self.over:
			return
		before, self.line = self.line, None
		if before:
			await hang_up(before)
		async with self.order:
			self._arrived(seen)
			await line.send_json({'seen': self.seen})
			for _, text in self.waiting:
				await line.send_text(text)
			self.line = line
		try:
			while True:
				part = Part.model_validate_json(await line.receive_text())
				if self.line is not line:
					return
				self._arrived(part.seen)
				# A part that came twice is here already, and one that came too early comes again.
				if part.n == self.seen + 1:
					self.seen = part.n
					await self._take(part)
		finally:
			if self.line is line:
				self.line = None

	async def _take(self, part: Part):
		if part.state:
			if self.looked and not self.looked.done():
				self.looked.set_result(part.state)
			elif part.state == 'gone' and self.reader:
				# Our extension has gone, for example because the student has switched it off.
				await self.reader.close()
			return
		self.parts.append(part.say)
		if sum(map(len, self.parts)) > MOST_SAID:
			raise ValueError('The message is too long.')
		if not part.more:
			message, self.parts = json.loads(''.join(self.parts)), []
			event = Said.model_validate(message).method
			if self.reader and (not event or event in EVENTS):
				with contextlib.suppress(ConnectionClosed):
					await self.reader.send(json.dumps(message))

	async def close(self):
		"""The page hears it from the end of its line, and then our extension closes the window."""
		if self.over:
			return
		self.over = True
		self.waiting.clear()
		if self.looked and not self.looked.done():
			self.looked.set_exception(RuntimeError('The visit is over.'))
		line, self.line = self.line, None
		if line:
			await hang_up(line)
		if self.server:
			self.server.close()
