"""One web portal worker per connection. No browser debugging endpoint."""

import asyncio
import contextlib
import json
import os
import shutil
import subprocess
from abc import ABC, abstractmethod
from pathlib import Path
from uuid import uuid4

from .boundary import FAILURES, NAVIGATION, checked_reply, valid_action, valid_room
from .catalog import REPORTS
from .hatch import SOCKET
from .window import WORKER_EXIT_SECONDS, confirm_marker

HERE = Path(__file__).resolve().parent
# One page of Korean text and its controls on a single line.
REPLY_BYTES = 2**21
# Opening a page can include reading every sheet of a printed document.
# A new size can arrive just as the form is given back. It waits for that, because a command that runs out of time ends the session.
COMMAND_SECONDS = {'open': 75, 'follow': 100, 'look': 100, 'use': 100, 'reclaim': 100, 'show': 60, 'fit': 130}


def environment():
	return {
		key: value
		for key, value in os.environ.items()
		if key.upper()
		in {
			'PATH',
			'PATHEXT',
			'SYSTEMROOT',
			'WINDIR',
			'COMSPEC',
			'PROGRAMDATA',
			'PROGRAMFILES',
			'PROGRAMFILES(X86)',
			'LOCALAPPDATA',
			'APPDATA',
			'USERPROFILE',
			'HOME',
			'TMP',
			'TEMP',
			'TMPDIR',
			'UV_CACHE_DIR',
			'XDG_CACHE_HOME',
			'XDG_RUNTIME_DIR',
			'PLAYWRIGHT_BROWSERS_PATH',
			'LANG',
			'LC_ALL',
		}
	}


class PrivateBrowser(ABC):
	"""No credentials, browser handles or arbitrary URLs cross this interface."""

	failure = ''
	rechecking = False
	# The language of the browser itself: its message boxes, its calendar and the order of a date.
	language = 'ko'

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
			self.failure = 'restricted' if op in NAVIGATION else 'unconfirmed'
		return reply

	async def verify(self, *, refresh=False):
		state = (await self._command('recheck' if refresh else 'verify'))['state']
		if state not in ('verified', 'waiting'):
			raise RuntimeError('Portal unavailable.')
		return state == 'verified'

	async def valid(self):
		async def probe():
			state = (await self._command('valid'))['state']
			self.rechecking = state == 'uncertain'
			return state

		try:
			state = await confirm_marker(probe)
			if state == 'unconfirmed':
				self.failure = state
			return state == 'verified'
		finally:
			self.rechecking = False

	async def read(self, key: str, navigate: bool = False):
		if key not in REPORTS:
			raise ValueError('Unknown report.')
		return await self._command('visit' if navigate else 'read', key)

	async def navigate(self, op, key, *, cursor=None, choice=None, option=None, text=None, filling=False, lookup=False):
		if not valid_action(op, key, cursor, choice, option, text, filling, lookup):
			return {'state': 'expired'}
		step = {'cursor': cursor, 'choice': choice, 'option': option, 'text': text, 'filling': filling, 'lookup': lookup}
		return await self._command(op, key, **step)

	async def assist(self, key):
		if key not in REPORTS:
			return {'state': 'expired'}
		return await self._command('assist', key)

	async def present(self, key):
		"""Show the open form to the student, who checks it and sends it."""
		return await self._command('present', key) if key in REPORTS else {'state': 'expired'}

	async def unsent(self) -> bool:
		"""Whether the student still has the form and nothing at all has left it since they got it. This looks at nothing on it."""
		return (await self._command('sent'))['state'] == 'unsent'

	async def show(self, key) -> bool:
		"""Open any page of the portal for the student alone, also one that the assistant never reads."""
		return key in REPORTS and (await self._command('show', key))['state'] == 'shown'

	async def hide(self):
		"""Close the page that the student had to themselves."""
		await self._command('hide')

	async def has_paper(self, key) -> bool:
		"""Whether the open page shows a printed document that the student could take home."""
		return key in REPORTS and (await self._command('paper', key))['state'] == 'paper'

	async def explore(self, key: str, choice: int):
		# Only an isolated reader with a live menu snapshot can resolve an index.
		return {'state': 'expired'}


class PortalBridge(PrivateBrowser):
	"""A subprocess with a narrow, validated command channel. The base worker runs bundled fixtures."""

	live = False
	reply_bytes = REPLY_BYTES
	seconds = COMMAND_SECONDS

	def __init__(self):
		self.process = None
		self.lock = asyncio.Lock()
		self.closed = False

	async def _spawn(self):
		binary = shutil.which('uv')
		if not binary or self.process or self.closed:
			raise RuntimeError('Cannot start a portal window.')
		return await asyncio.create_subprocess_exec(
			binary,
			'run',
			'--no-project',
			'--offline',
			'--with-requirements',
			str(HERE / 'requirements.txt'),
			'python',
			'-E',
			'-s',
			'-u',
			'-X',
			'utf8',
			'-m',
			'student_portal.records.worker',
			cwd=str(HERE.parents[1]),
			env=environment(),
			stdin=subprocess.PIPE,
			stdout=subprocess.PIPE,
			stderr=subprocess.DEVNULL,
			limit=self.reply_bytes,
			creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
		)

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

	def checked(self, op: str, reply, key: str, filling: bool = False) -> dict:
		return checked_reply(op, reply, key, filling)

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
				await asyncio.wait_for(process.wait(), WORKER_EXIT_SECONDS)
			except TimeoutError:
				with contextlib.suppress(ProcessLookupError):
					process.terminate()
				await process.wait()


class LivePortalBridge(PortalBridge):
	"""One disposable Chromium display. There are no published ports or host mounts."""

	live = True
	image = 'bufs-portal:11'

	def __init__(self):
		super().__init__()
		self.name = 'bufs-signin-' + uuid4().hex
		# The student's line for the picture and the one for their files, while there is one.
		self.viewing = self.passing = None
		self.view_finished = False
		self.fitting = None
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
			'seccomp=' + str(HERE / 'display/seccomp.json'),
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

	async def present(self, key):
		reply = await super().present(key)
		self.view_finished = reply['state'] != 'shown'
		return reply

	async def show(self, key):
		shown = await super().show(key)
		self.view_finished = not shown
		return shown

	async def hide(self):
		self.view_finished = True
		await super().hide()

	async def fit(self, room):
		"""Tell the browser how much room the student's window has for the form."""
		if self.view_finished or not valid_room(room):
			return
		# Whoever asks can be gone any moment, such as a phone that is turned again. A command that is
		# broken off closes the browser with the form in it, so this one always runs to its end.
		self.fitting = asyncio.create_task(self._command('fit', room=room))
		await asyncio.shield(self.fitting)

	async def navigate(self, op, key, **step):
		self.view_finished = True
		return await super().navigate(op, key, **step)

	async def display(self):
		if self.closed or not self.process or self.view_finished or not self.docker:
			raise RuntimeError('Sign-in ended')
		return await self._reach('TCP4:127.0.0.1:5900')

	async def files(self):
		"""The line for the student's own files. What may pass on it, the window in the container decides."""
		if self.closed or not self.process or not self.docker:
			raise RuntimeError('Session ended')
		return await self._reach('UNIX-CONNECT:' + SOCKET)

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
