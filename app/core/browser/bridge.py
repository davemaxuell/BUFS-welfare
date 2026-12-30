"""The server's side of a private browser: one process per connection and one narrow channel to it. No browser debugging endpoint."""

import asyncio
import contextlib
import json
import shutil
import subprocess
from abc import ABC, abstractmethod
from collections.abc import Awaitable
from uuid import uuid4

from app import config
from app.core.browser.container.reads import SignedOut, Unreadable
from app.core.sessions.failures import FAILURES

# One page of Korean text and its controls on a single line.
REPLY_BYTES = 2**21


class Direct:
	"""The reader of a card runs in the server itself, and no container stands behind it."""

	failure = ''
	# There is no picture of a sign-in page to send.
	view_finished = True

	async def found[T](self, read: Awaitable[T]) -> T | None:
		"""None when the site did not answer this time. A student who is not signed in any more ends the visit."""
		try:
			return await read
		except Unreadable:
			return None
		except SignedOut:
			self.failure = 'signed_out'
			return None


class RemoteBrowser(ABC):
	"""No credentials, browser handles or arbitrary URLs cross this interface."""

	failure = ''
	# The language of the browser itself: its message boxes, its calendar and the order of a date.
	language = 'ko'
	# The commands that can lead to a page the student may not open.
	moves: tuple[str, ...] = ()

	@abstractmethod
	async def open(self): ...

	@abstractmethod
	async def close(self): ...

	@abstractmethod
	async def _run(self, op: str, key: str = '', **params) -> dict: ...

	async def _command(self, op: str, key: str = '', **params) -> dict:
		if self.failure:
			return {'state': 'expired'}
		reply = await self._run(op, key, **params)
		state = reply['state']
		if state in FAILURES:
			self.failure = state
			return {'state': 'expired'}
		if state == 'expired' and not self.failure:
			self.failure = 'restricted' if op in self.moves else 'unconfirmed'
		return reply

	async def verify(self, *, refresh=False):
		state = (await self._command('recheck' if refresh else 'verify'))['state']
		if state not in ('verified', 'waiting'):
			raise RuntimeError('Portal unavailable.')
		return state == 'verified'


class Channel(RemoteBrowser):
	"""A subprocess with a narrow, validated command channel."""

	reply_bytes = REPLY_BYTES
	# Seconds that a command may take, by its name. `_run` has the default.
	seconds: dict[str, int] = {}
	# How long the browser inside may take to leave.
	exit_seconds = 68

	def __init__(self):
		self.process = None
		self.lock = asyncio.Lock()
		self.closed = False

	@abstractmethod
	async def _spawn(self) -> asyncio.subprocess.Process: ...

	@abstractmethod
	def checked(self, op: str, reply, key: str, filling: bool = False) -> dict:
		"""The reply if it has a known shape, and {'state': 'expired'} for everything else."""

	async def open(self):
		launch = asyncio.create_task(self._spawn())
		try:
			self.process = await asyncio.shield(launch)
		except asyncio.CancelledError:
			self.process = await launch
			await self.close()
			raise
		if self.closed:
			await self.close()
			raise RuntimeError('Connection closed.')
		if (await self._run('open'))['state'] != 'waiting':
			await self.close()
			raise RuntimeError('Portal unavailable.')

	async def _run(self, op: str, key: str = '', **params) -> dict:
		try:
			async with asyncio.timeout(self.seconds.get(op, 25)), self.lock:
				process = self.process
				if self.closed:
					return {'state': 'expired'}
				if not process or process.returncode is not None:
					return {'state': 'browser_error'}
				request = json.dumps({'op': op, 'report': key, **params}).encode('ascii') + b'\n'
				process.stdin.write(request)
				await process.stdin.drain()
				reply = json.loads(await process.stdout.readline())
				if not self.closed:
					return self.checked(op, reply, key, params.get('filling', False))
		except asyncio.CancelledError:
			await self.close()
			raise
		except (TimeoutError, OSError, ValueError, RuntimeError):
			pass
		# A timed out command must never become the result of a later command.
		await self.close()
		return {'state': 'browser_error'}

	async def close(self):
		self.closed = True
		process, self.process = self.process, None
		if process and process.returncode is None:
			with contextlib.suppress(BrokenPipeError, ConnectionError):
				process.stdin.close()
			try:
				await asyncio.wait_for(process.wait(), self.exit_seconds)
			except TimeoutError:
				with contextlib.suppress(ProcessLookupError):
					process.terminate()
				await process.wait()


class Container(Channel):
	"""One disposable Chromium display. There are no published ports or host mounts."""

	live = True
	image: str

	def __init__(self):
		super().__init__()
		self.name = 'bufs-signin-' + uuid4().hex
		# The student's line for the picture, while there is one.
		self.viewing = None
		self.view_finished = False
		self.docker = shutil.which('docker')

	def container_args(self):
		return [
			self.docker,
			'run',
			'--name',
			self.name,
			'--rm',
			'--pull=never',
			'--interactive',
			'--init',
			'--read-only',
			'--tmpfs',
			'/tmp:rw,noexec,nosuid,nodev,size=320m,mode=1777',
			'--shm-size=256m',
			'--memory=1g',
			# No more than that in all, so nothing of the student is ever swapped out to a disk.
			'--memory-swap=1g',
			# Every thread counts. With a form on show there are about 190, and connecting its display starts some more.
			'--pids-limit=400',
			'--cap-drop=ALL',
			# The Playwright seccomp profile permits chroot in Chromium's
			# user namespace. The worker itself runs as the unprivileged portal user.
			'--cap-add=SYS_CHROOT',
			'--security-opt=no-new-privileges',
			'--security-opt',
			'seccomp=' + str(config.SECCOMP),
			'--log-driver=none',
			'--ulimit',
			'core=0',
			'--env',
			'LANGUAGE=' + self.language,
			self.image,
		]

	async def _spawn(self):
		if not self.docker or self.process or self.closed:
			raise RuntimeError('Browser service unavailable')
		return await asyncio.create_subprocess_exec(
			*self.container_args(),
			stdin=subprocess.PIPE,
			stdout=subprocess.PIPE,
			stderr=subprocess.DEVNULL,
			limit=self.reply_bytes,
			creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
		)

	async def verify(self, *, refresh=False):
		verified = await super().verify(refresh=refresh)
		if verified:
			self.view_finished = True
		return verified

	async def display(self):
		if self.closed or not self.process or self.view_finished or not self.docker:
			raise RuntimeError('Sign-in ended')
		return await self._reach('TCP4:127.0.0.1:5900')

	async def _reach(self, place):
		return await asyncio.create_subprocess_exec(
			self.docker,
			'exec',
			'-i',
			self.name,
			'socat',
			'STDIO',
			place,
			stdin=subprocess.PIPE,
			stdout=subprocess.PIPE,
			stderr=subprocess.DEVNULL,
			creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
		)

	async def close(self):
		self.view_finished = True
		await super().close()
