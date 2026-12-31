"""The other way to read as the student: through our extension in their own Chrome, without a container.

The server asks for one address at a time. The student's page passes that on to the extension in `app/extension/`, which sends the
request with the sign-in of this Chrome and brings the reply. Only the extension touches the sign-in, so no password, no cookie and no
token of it comes here. The replies do, as a whole, and stay in memory. No address goes out that the extension does not know.
"""

import asyncio
import base64
import contextlib
import itertools
import threading
from collections.abc import Awaitable, Coroutine
from dataclasses import dataclass, field
from functools import cache
from typing import Any, Literal, NamedTuple, Protocol, runtime_checkable

from pydantic import BaseModel, ConfigDict
from starlette.websockets import WebSocket, WebSocketDisconnect

from app.core.sessions.connections import Expired
from app.core.sessions.visit import THEIRS
from app.core.web_policy import browser, known

from .bridge import Direct
from .viewer import accepted, first_message, hang_up

# How often a session is kept open while the student has a page of their own Chrome to themselves.
KEEP_SECONDS = 60
# For one reply, however large. The extension gives up on the site a little earlier.
REPLY_SECONDS = 40
# Characters of all open replies of a visit. The largest file that a card reads fits in, written as base64.
REPLY_CHARS = 2**25
# Bytes of one page of text. To take it apart needs far longer than to pass on a file, and no list of a card comes near.
TEXT_BYTES = 2**22


class Piece(BaseModel):
	"""A part of a reply, because a file is larger than one message may be. The last part has the status, and 0 is no reply at all."""

	model_config = ConfigDict(extra='forbid', strict=True, frozen=True)

	id: int
	body: str = ''
	status: int | None = None
	link: str = ''


class Reply(NamedTuple):
	status: int
	body: bytes
	# The Link header. It names the next page of a list.
	link: str


@dataclass(eq=False, repr=False)
class Asked:
	message: dict
	reply: asyncio.Future[Reply]
	pieces: list[str] = field(default_factory=list)
	size: int = 0


@cache
def _readers() -> asyncio.AbstractEventLoop:
	"""A loop in a thread of its own, where the replies of all visits are taken apart.

	Anybody can send whatever they like instead of what a site says, and a large text takes seconds. The loop of the server would
	serve nobody in that time.
	"""
	loop = asyncio.new_event_loop()
	threading.Thread(target=loop.run_forever, name='own-chrome-readers', daemon=True).start()
	return loop


async def _within[T](loop: asyncio.AbstractEventLoop, work: Coroutine[Any, Any, T]) -> T:
	return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(work, loop))


class OwnChrome(Direct):
	"""One visit. A card adds what it reads, and its reader calls `read`.

	Everything asked stays open until its reply is here, and each new line of the page gets what is still open. So nothing is lost
	when the student's network changes in the middle of a reading.
	"""

	live = True

	def __init__(self):
		self.server = asyncio.get_running_loop()
		self.line: WebSocket | None = None
		self.asked: dict[int, Asked] = {}
		self.number = itertools.count(1)
		self.window_shown = False
		self.over = False

	async def signed_in(self) -> bool:
		"""Runs with the reader of the card."""
		raise NotImplementedError

	async def open(self):
		"""Nothing starts on the server. `verify` opens the window, once it is clear that this Chrome is not signed in yet."""

	async def verify(self, *, refresh: bool = False) -> bool:
		"""True once this Chrome is signed in. A press on the button in the card shows the window again."""
		signed_in = False
		with contextlib.suppress(OSError):
			signed_in = await _within(_readers(), self.signed_in())
		with contextlib.suppress(OSError):
			if signed_in:
				await self.ask('close')
			elif refresh or not self.window_shown:
				await self.ask('open')
				self.window_shown = True
		return signed_in

	async def found[T](self, read: Awaitable[T]) -> T | None:
		return await _within(_readers(), super().found(read))

	async def read(self, path: str, most: int = TEXT_BYTES) -> Reply:
		"""For the reader of a card, which runs beside the server. A file may be as large as a whole reply."""
		reply = await _within(self.server, self.ask('read', path))
		if len(reply.body) > most:
			raise OSError('The page is too large.')
		return reply

	async def ask(self, op: Literal['open', 'close', 'read'], path: str = '') -> Reply:
		"""Raises OSError when no reply comes, and at once when the visit is over, so that a reading ends with it."""
		if self.over:
			raise OSError('The visit is over.')
		number = next(self.number)
		asked = self.asked[number] = Asked({'id': number, 'op': op, 'path': path}, asyncio.get_running_loop().create_future())
		try:
			async with asyncio.timeout(REPLY_SECONDS):
				await self._send(asked)
				reply = await asked.reply
		finally:
			del self.asked[number]
		if not reply.status:
			raise OSError('The site did not answer.')
		return reply

	async def _send(self, asked: Asked):
		# Another line may have brought a part of the reply already. This one brings all of it.
		asked.pieces.clear()
		asked.size = 0
		if self.line:
			# A line that has just broken is about to be replaced, and the next one gets this too.
			with contextlib.suppress(RuntimeError, OSError, WebSocketDisconnect):
				await self.line.send_json(asked.message)

	def _take(self, piece: Piece):
		asked = self.asked.get(piece.id)
		# Nobody waits any more for a reply that came too late.
		if not asked or asked.reply.done():
			return
		asked.pieces.append(piece.body)
		asked.size += len(piece.body)
		if sum(each.size for each in self.asked.values()) > REPLY_CHARS:
			asked.reply.set_exception(OSError('The reply is too large.'))
		elif piece.status is not None:
			asked.reply.set_result(Reply(piece.status, base64.b64decode(''.join(asked.pieces), validate=True), piece.link))

	async def serve(self, line: WebSocket, _seen: int = 0):
		"""Until this line ends, or a newer one takes over."""
		before, self.line = self.line, line
		if before:
			await hang_up(before)
		for asked in list(self.asked.values()):
			await self._send(asked)
		try:
			while True:
				piece = Piece.model_validate_json(await line.receive_text())
				if self.line is not line:
					return
				self._take(piece)
		finally:
			if self.line is line:
				self.line = None

	async def close(self):
		self.over = True
		line, self.line = self.line, None
		for asked in self.asked.values():
			if not asked.reply.done():
				asked.reply.set_exception(OSError('The visit is over.'))
		if line:
			await hang_up(line)


@runtime_checkable
class Carried(Protocol):
	"""A bridge whose words go through the student's page to our extension. `seen` is what the page has of an earlier line."""

	async def serve(self, line: WebSocket, seen: int): ...


async def _still_there(sessions, session):
	"""Filling in a form by hand can take longer than a pause in the chat, and nobody here sees the student do it."""
	while True:
		await asyncio.sleep(KEEP_SECONDS)
		if session.records and session.records.stage in THEIRS:
			sessions.keep(session)


async def own_chrome_line(socket: WebSocket):
	"""The line of the page to our extension, for the tab that owns the session. It lasts as long as the visit."""
	if not known(socket):
		await socket.close(code=1008)
		return
	if not await accepted(socket):
		return
	# The page opens a lost line again, but not one that the server has refused.
	code, keeping = 1008, None
	try:
		first = await first_message(socket, {'proof'}, 'seen')
		seen = first.get('seen', 0)
		sessions = socket.app.state.private_sessions
		session = sessions.check(browser(socket), first['proof'])
		if session.records and isinstance(session.records.bridge, Carried) and type(seen) is int:
			keeping = asyncio.create_task(_still_there(sessions, session))
			await session.records.bridge.serve(socket, seen)
			code = 1000
	except (Expired, OSError, ValueError, KeyError, RuntimeError, WebSocketDisconnect):
		pass
	finally:
		if keeping:
			keeping.cancel()
		await hang_up(socket, code)
