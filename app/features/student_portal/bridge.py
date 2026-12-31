"""What the portal's private browser can be asked to do, in its container or as the made-up demo."""

import asyncio
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import ClassVar

from app import config
from app.core.browser.bridge import Channel, Container, RemoteBrowser
from app.core.browser.lent_window import LentWindow
from app.features.student_portal.container.boundary import NAVIGATION, checked_reply, valid_action, valid_room
from app.features.student_portal.container.catalog import REPORTS
from app.features.student_portal.container.hatch import SOCKET
from app.features.student_portal.container.window import WORKER_EXIT_SECONDS, confirm_marker

HERE = Path(__file__).resolve().parent
# Opening a page can include reading every sheet of a printed document.
# A new size can arrive just as the form is given back. It waits for that, because a command that runs out of time ends the session.
COMMAND_SECONDS = {'open': 75, 'follow': 100, 'look': 100, 'use': 100, 'reclaim': 100, 'show': 60, 'fit': 130}
# Readers for the students' own Chrome that may run at once. Each one takes about 140 MB of the server.
MOST_READERS = 12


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


class PrivateBrowser(RemoteBrowser):
	"""Every operation of the portal's browser. The base class says what may never cross it."""

	moves = NAVIGATION
	seconds = COMMAND_SECONDS
	exit_seconds = WORKER_EXIT_SECONDS
	rechecking = False

	def checked(self, op: str, reply, key: str, filling: bool = False) -> dict:
		return checked_reply(op, reply, key, filling)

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


class PortalBridge(PrivateBrowser, Channel):
	"""The made-up portal in a browser of this computer. It never leaves its bundled pages."""

	live = False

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
			str(HERE / 'container/requirements.txt'),
			'python',
			'-E',
			'-s',
			'-u',
			'-X',
			'utf8',
			'-m',
			'app.features.student_portal.container.worker',
			cwd=str(config.ROOT),
			env=environment(),
			stdin=subprocess.PIPE,
			stdout=subprocess.PIPE,
			stderr=subprocess.DEVNULL,
			limit=self.reply_bytes,
			creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
		)


class LivePortalBridge(PrivateBrowser, Container):
	image = 'bufs-portal:13'

	def __init__(self):
		super().__init__()
		# The student's line for their files, while there is one.
		self.passing = None
		self.fitting = None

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

	async def files(self):
		"""The line for the student's own files. What may pass on it, the window in the container decides."""
		if self.closed or not self.process or not self.docker:
			raise RuntimeError('Session ended')
		return await self._reach('UNIX-CONNECT:' + SOCKET)


class OwnChromePortal(PrivateBrowser, Channel):
	"""The portal in a window of the student's own Chrome. Its reader is a program beside the server, see `own_chrome.py`."""

	live = True
	# The student looks at the window itself. There is no picture to send and no file to pass on.
	view_finished = True
	# Of all visits.
	readers: ClassVar[set[asyncio.subprocess.Process]] = set()

	def __init__(self):
		super().__init__()
		self.window = LentWindow()
		self.serve = self.window.serve
		self.window_shown = False

	async def open(self):
		"""Nothing starts here before the student has signed in. `verify` opens their window."""

	async def verify(self, *, refresh=False):
		"""True once the student is signed in. A press on the button in the card shows the window again."""
		if not self.process:
			signed_in = await self.window.look(show=refresh or not self.window_shown) == 'in'
			self.window_shown = True
			if not signed_in:
				return False
			try:
				await super().open()
			except (OSError, RuntimeError):
				# Not because of their sign-in.
				self.failure = 'browser_error'
				raise RuntimeError('No reader.') from None
		return await super().verify()

	async def _spawn(self):
		self.readers.difference_update([reader for reader in self.readers if reader.returncode is not None])
		if self.process or self.closed or len(self.readers) >= MOST_READERS:
			raise RuntimeError('Cannot start the reader.')
		reader = await asyncio.create_subprocess_exec(
			*(sys.executable, '-u', '-X', 'utf8', '-m', 'app.features.student_portal.own_chrome', await self.window.address()),
			cwd=str(config.ROOT),
			# The driver of the reader keeps what a page tells it. Megabytes, so that no page can take the memory of the server.
			env=environment() | {'NODE_OPTIONS': '--max-old-space-size=512'},
			stdin=subprocess.PIPE,
			stdout=subprocess.PIPE,
			stderr=subprocess.DEVNULL,
			limit=self.reply_bytes,
			creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
		)
		self.readers.add(reader)
		return reader

	async def has_paper(self, key) -> bool:
		"""The student has the document in front of them and can save it there."""
		return False

	async def close(self):
		await self.window.close()
		await super().close()
