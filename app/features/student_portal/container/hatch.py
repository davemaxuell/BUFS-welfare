"""A second line into the private browser, only for the student's own files. Theirs go in, and their papers come out.

It ends at a socket in the memory of the container, which only `docker exec` can reach. Commands and page text never travel
here, files never travel on the command line, and nothing that passes is read, logged or kept by the server.
"""

import asyncio
import contextlib
import json
import shutil
import tempfile
import unicodedata
from pathlib import Path

SOCKET = '/tmp/hatch'
# The memory-only folder of the container. It is gone with the container.
GIVEN = '/tmp/given'
CHUNK = 2**16
MAX_FILES = 10
# Together, for one press of a file button. Everything given to one opened page may take twice as much.
MAX_BYTES = 50 * 2**20
MAX_PAPER = 40 * 2**20
MAX_NAME = 255


def _name(value) -> bool:
	"""A name for a file, never a way to another folder."""
	return (
		isinstance(value, str)
		and 1 <= len(value) <= MAX_NAME
		and bool(value.strip(' .'))
		and not any(char in '/\\' or unicodedata.category(char) in ('Cc', 'Cs') for char in value)
	)


def _count(value, most: int) -> bool:
	return type(value) is int and 0 <= value <= most


def from_student(message) -> dict | None:
	"""What the student's page may say: here are my files, I have none, or I want the document on the open page."""
	if message == {'want': 'paper'}:
		return message
	if not isinstance(message, dict) or message.keys() != {'give', 'files'} or not _count(message['give'], 2**31):
		return None
	files = message['files']
	if not isinstance(files, list) or len(files) > MAX_FILES:
		return None
	if not all(
		isinstance(file, dict) and file.keys() == {'name', 'size'} and _name(file['name']) and _count(file['size'], MAX_BYTES)
		for file in files
	):
		return None
	return message if sum(file['size'] for file in files) <= MAX_BYTES else None


def from_browser(message) -> dict | None:
	"""What the private browser may say. ask 0 takes a request back, and a paper of 0 bytes could not be made."""
	match message:
		case {'ask': 0} | {'paper': None} if len(message) == 1:
			return message
		case {'ask': number, 'many': bool(), 'kinds': str(kinds)} if len(message) == 3:
			return message if _count(number, 2**31) and len(kinds) <= 300 and kinds.isprintable() else None
		case {'given': number, 'ok': bool()} if len(message) == 2:
			return message if _count(number, 2**31) else None
		case {'paper': size, 'name': name} if len(message) == 2:
			return message if _count(size, MAX_PAPER) and _name(name) else None
	return None


def following(message: dict) -> int:
	"""How many bytes come right after this message."""
	return sum(file['size'] for file in message.get('files', ())) + (message.get('paper') or 0)


def pack(part: bytes | dict) -> bytes:
	"""One piece on the way through Docker: its length, whether it is a message or a part of a file, and the piece."""
	kind, data = (b'=', part) if isinstance(part, bytes) else (b'{', json.dumps(part, ensure_ascii=False).encode())
	return len(data).to_bytes(4) + kind + data


async def unpack(stream: asyncio.StreamReader) -> bytes | dict:
	head = await stream.readexactly(5)
	size, kind = int.from_bytes(head[:4]), head[4:]
	if size > CHUNK or kind not in (b'=', b'{'):
		raise ValueError('Not a piece of this line.')
	data = await stream.readexactly(size)
	return data if kind == b'=' else json.loads(data)


def _stored_as(name: str) -> str:
	"""The student's name for the file. Macs take Korean letters apart, and a folder here allows 255 bytes."""
	name = ' '.join(unicodedata.normalize('NFC', name).split())
	stem, dot, kind = name.rpartition('.')
	if not stem or len(kind) > 10:
		stem, dot, kind = name, '', ''
	room = MAX_NAME - len((dot + kind).encode())
	return stem.encode()[:room].decode(errors='ignore') + dot + kind


class Hatch:
	"""The end in the container. The window decides what may pass, so an open line alone allows nothing."""

	def __init__(self, window):
		self.window, self.out, self.server = window, None, None
		self.turn = asyncio.Lock()
		window.tell = self.tell

	async def open(self):
		self.server = await asyncio.start_unix_server(self._serve, SOCKET)

	async def tell(self, message: dict | None, data: bytes = b''):
		"""Nobody listens while the student's page is closed. None hangs up."""
		async with self.turn:
			if not (out := self.out):
				return
			with contextlib.suppress(OSError):
				if message is None:
					out.close()
					return
				out.write(pack(message))
				for start in range(0, len(data), CHUNK):
					out.write(pack(data[start : start + CHUNK]))
					await out.drain()

	async def _serve(self, stream, out):
		if self.out:
			return out.close()
		self.out = out
		try:
			await self.window.repeat_wish()
			while True:
				message = from_student(await unpack(stream))
				if message is None:
					return
				if 'want' in message:
					self.window.want_paper()
				else:
					await self._take(stream, message)
		except (EOFError, ValueError, OSError):
			pass
		finally:
			self.out = None
			out.close()

	async def _take(self, stream, message):
		number, files = message['give'], message['files']
		Path(GIVEN).mkdir(mode=0o700, exist_ok=True)
		folder, given = Path(tempfile.mkdtemp(dir=GIVEN)), []
		try:
			for index, file in enumerate(files):
				path = folder / str(index) / _stored_as(file['name'])
				path.parent.mkdir(mode=0o700)
				left = file['size']
				with path.open('wb') as target:
					while left:
						part = await unpack(stream)
						if not isinstance(part, bytes) or not 0 < len(part) <= left:
							raise ValueError('Not the file that was announced.')
						left -= len(part)
						# What nobody asked for is not even kept until it has arrived.
						if self.window.wants(number):
							target.write(part)
				given.append(path)
			held = await self.window.attach(number, folder, given)
		except BaseException:
			shutil.rmtree(folder, ignore_errors=True)
			raise
		if not held:
			shutil.rmtree(folder, ignore_errors=True)
		if files:
			await self.tell({'given': number, 'ok': held})
