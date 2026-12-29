"""The line that carries files between the student and the open portal form."""

import json

from starlette.websockets import WebSocket

from app.core.browser.viewer import both_ways, connect
from app.core.sessions.visit import THEIRS
from app.core.web_policy import COOKIE, browser
from app.features.student_portal.container.hatch import CHUNK, following, from_browser, from_student, pack, unpack

from .workflow import Records


async def private_files(socket):
	if not socket.cookies.get(COOKIE):
		await socket.close(code=1008)
		return
	await files(socket, browser(socket))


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

	await both_ways(into_browser, out_of_browser, line.replaced.wait)


def on_file(flow, giving=None) -> bool:
	"""Files pass while the student has a page, and a paper leaves when a lookup ended on a printed document."""
	if not isinstance(flow, Records) or not flow.verified:
		return False
	# The stage changes only after the agent has read the page again. The student's turn ends as soon as it starts to.
	theirs = flow.stage in THEIRS and not flow.bridge.view_finished
	return (theirs and giving is not False) or (flow.paper and not giving)


async def files(socket: WebSocket, browser: str):
	await connect(socket, browser, on_file, 'passing', lambda bridge: bridge.files(), _pass_files)
