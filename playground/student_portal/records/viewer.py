"""Two lines from the student's page to their private browser: its picture, and their own files. Neither shares anything with chat."""

import asyncio
import contextlib
import json
from pathlib import Path

from starlette.responses import FileResponse
from starlette.websockets import WebSocket, WebSocketDisconnect

from ..sessions import Expired
from .hatch import CHUNK, following, from_browser, from_student, pack, unpack
from .workflow import THEIRS, Records

VIEW = Path(__file__).with_name('display') / 'index.html'


async def viewer_page(request):
	return FileResponse(
		VIEW,
		headers={
			'Cache-Control': 'no-store, private',
			'Referrer-Policy': 'no-referrer',
			# The paste button of a phone reads the clipboard once per press. Nothing is ever written to it.
			'Permissions-Policy': 'camera=(), microphone=(), clipboard-read=(self), clipboard-write=()',
			'Content-Security-Policy': (
				"default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
				"connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'"
			),
		},
	)


# The first byte of a key press and of a pointer event in the display protocol.
TOUCHED = (4, 5)


class Line:
	"""One connection of the student's page. When their network changes, the page comes back on a new one, often before anybody
	knows that the old one is dead. Then the new one takes over."""

	def __init__(self):
		self.replaced, self.ended = asyncio.Event(), asyncio.Event()

	async def take_over(self, before: 'Line | None'):
		if before:
			before.replaced.set()
			await before.ended.wait()


async def _both_ways(*ways):
	"""Until one side hangs up."""
	tasks = [asyncio.create_task(way()) for way in ways]
	try:
		await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
	finally:
		for task in tasks:
			task.cancel()
		await asyncio.gather(*tasks, return_exceptions=True)


async def _relay(socket, process, line, current, touched, resize):
	# Treat VNC as an opaque binary stream. Only the disposable sign-in
	# display interprets it. Never dump frame contents, even on errors.
	async def to_screen():
		while current():
			message = await socket.receive()
			packet = message.get('bytes')
			if packet is None and len(text := message.get('text') or '') <= 64 and text and current():
				# The display protocol is binary. Text only says that the student's window has another size now.
				await resize(json.loads(text)['room'])
				continue
			if packet is None or not current() or len(packet) > 65536:
				return
			if packet and packet[0] in TOUCHED:
				touched()
			process.stdin.write(packet)
			await process.stdin.drain()

	async def from_screen():
		while current():
			packet = await process.stdout.read(65536)
			if not packet or not current():
				return
			await socket.send_bytes(packet)

	await _both_ways(to_screen, from_screen, line.replaced.wait)


async def _pass_files(socket, process, line, current, touched, _resize):
	"""Only announced files pass, piece by piece. Nothing is kept here, looked into or written down."""

	async def into_browser():
		due = 0
		while current():
			packet = await socket.receive()
			data, text = packet.get('bytes'), packet.get('text')
			if not current() or (data is None and text is None):
				return
			if data is not None:
				if not 0 < len(data) <= min(due, CHUNK):
					return
				due -= len(data)
			else:
				data = from_student(json.loads(text)) if len(text) <= CHUNK else None
				# A file goes in only while the student has the page, and a paper is asked for only when they do not.
				if data is None or due or not current(giving='give' in data):
					return
				due = following(data)
			touched()
			process.stdin.write(pack(data))
			await process.stdin.drain()

	async def out_of_browser():
		due = 0
		while current():
			data = await unpack(process.stdout)
			if not current():
				return
			if isinstance(data, bytes):
				if not 0 < len(data) <= due:
					return
				due -= len(data)
				await socket.send_bytes(data)
			else:
				data = from_browser(data)
				if data is None or due:
					return
				due = following(data)
				await socket.send_json(data)

	await _both_ways(into_browser, out_of_browser, line.replaced.wait)


def on_show(flow) -> bool:
	"""The student sees the private browser only to sign in, or while they have a page of the portal to themselves."""
	if flow.stage in THEIRS:
		return flow.verified
	return flow.stage == 'waiting' and not flow.verified and not flow.login_expired()


def on_file(flow, giving=None) -> bool:
	"""Files pass while the student has a page, and a paper leaves when a lookup ended on a printed document."""
	if not isinstance(flow, Records) or not flow.verified:
		return False
	# The stage changes only after the agent has read the page again. The student's turn ends as soon as it starts to.
	theirs = flow.stage in THEIRS and not flow.bridge.view_finished
	return (theirs and giving is not False) or (flow.paper and not giving)


async def display(socket: WebSocket, owner: str):
	def shown(flow):
		return on_show(flow) and not flow.bridge.view_finished

	await _connect(socket, owner, shown, 'viewing', lambda bridge: bridge.display(), _relay)


async def files(socket: WebSocket, owner: str):
	await _connect(socket, owner, on_file, 'passing', lambda bridge: bridge.files(), _pass_files)


async def _connect(socket: WebSocket, owner: str, allowed, kind: str, reach, relay):
	"""One line at a time of each kind, for the tab that owns this step of this session, as long as it may be open."""
	origin = socket.app.state.public_origin or f'http://{socket.url.netloc}'
	if socket.headers.get('origin') != origin or socket.headers.get('sec-fetch-site', 'same-origin') != 'same-origin':
		await socket.close(code=1008)
		return

	await socket.accept()
	bridge = process = None
	line = Line()
	try:
		# First message only, never in a URL or subprotocol header.
		async with asyncio.timeout(6):
			auth = await socket.receive_json()
		if not isinstance(auth, dict) or auth.keys() - {'room'} != {'proof', 'step'}:
			return
		proof = auth['proof']
		if not isinstance(proof, str) or not proof.isascii() or len(proof) > 64:
			return
		sessions = socket.app.state.private_sessions
		flow = sessions.check(owner, proof).records
		if not flow or not flow.live or not flow.bridge:
			return

		def current(**what):
			return (
				sessions.check(owner, proof).records is flow
				and not flow.revoked
				and flow.bridge is bridge
				and allowed(flow, **what)
				and str(flow.step) == auth['step']
				and not bridge.closed
			)

		bridge = flow.bridge
		if not current():
			bridge = None
			return
		before = getattr(bridge, kind, None)
		setattr(bridge, kind, line)
		await line.take_over(before)
		if not current():
			return
		connection = sessions.check(owner, proof)
		async with asyncio.timeout_at(flow.login_deadline or connection.deadline) as limit:

			def touched():
				# Filling in a form by hand can take longer than a pause in the chat. Signing in keeps its own limit.
				if flow.stage in THEIRS:
					limit.reschedule(sessions.keep(connection))

			async def resize(room):
				if flow.stage in THEIRS:
					await bridge.fit(room)

			if 'room' in auth:
				await resize(auth['room'])
			process = await reach(bridge)
			if current():
				await relay(socket, process, line, current, touched, resize)
	except (Expired, OSError, ValueError, TypeError, KeyError, TimeoutError, RuntimeError, WebSocketDisconnect):
		pass
	finally:
		if process:
			process.stdin.close()
			with contextlib.suppress(ProcessLookupError, TimeoutError):
				if process.returncode is None:
					process.terminate()
				await asyncio.wait_for(process.wait(), 3)
		if bridge and getattr(bridge, kind) is line:
			setattr(bridge, kind, None)
		line.ended.set()
		with contextlib.suppress(RuntimeError, OSError, WebSocketDisconnect):
			await socket.close()
