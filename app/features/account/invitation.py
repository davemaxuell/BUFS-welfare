"""The door of a server that is not open to everybody yet. With an invitation code on the server, a student gives it once.

Everybody gets the same code. What is saved is only which code a student gave. So a new code on the server closes the door
for all who came in with the old one.
"""

import hashlib
import sqlite3
import time
from collections import deque
from collections.abc import Callable
from hmac import compare_digest

from starlette.requests import HTTPConnection, Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app import config
from app.core.web_policy import COOKIE, NO_STORE, owner, page

SHORTEST = 8
# Everybody shares this count, because behind a proxy all requests come from one address.
WRONG_TRIES, SECONDS = 20, 60
# Reading about privacy and deleting stay open, so that a new code locks nobody out of their own data.
OPEN = ('/privacy', '/api/invitation', '/api/me')
PAGE = config.FRONTEND / 'features' / 'account' / 'door.html'


class TooManyTries(Exception):
	"""So many wrong codes came in that even the right one has to wait."""


def _digest(code: str) -> str:
	# People type the code on a phone, so spaces around it and capitals do not count.
	return hashlib.sha256(code.strip().casefold().encode()).hexdigest()


def check_code(code: str) -> None:
	if len(code.strip()) < SHORTEST:
		raise ValueError(f'The invitation code needs at least {SHORTEST} characters. Without the setting, everybody may come in.')


class Invitations:
	def __init__(self, db: sqlite3.Connection, code: str | None, clock: Callable[[], float] = time.monotonic):
		self.db, self.clock = db, clock
		self.code = None if code is None else _digest(code)
		self.wrong: deque[float] = deque(maxlen=WRONG_TRIES)
		self.db.execute("""
			CREATE TABLE IF NOT EXISTS invitations (
				owner TEXT PRIMARY KEY,
				code TEXT NOT NULL
			)
		""")

	def admits(self, owner: str | None) -> bool:
		if self.code is None:
			return True
		row = self.db.execute('SELECT code FROM invitations WHERE owner = ?', (owner,)).fetchone()
		return row is not None and row['code'] == self.code

	def accept(self, owner: str, code: str) -> bool:
		"""Lets the student in if the code is right."""
		if self.code is None:
			return True
		if len(self.wrong) == WRONG_TRIES and self.clock() - self.wrong[0] < SECONDS:
			raise TooManyTries
		if not compare_digest(_digest(code), self.code):
			self.wrong.append(self.clock())
			return False
		with self.db:
			self.db.execute('INSERT OR REPLACE INTO invitations VALUES (?, ?)', (owner, self.code))
		return True

	def forget(self, owner: str) -> None:
		with self.db:
			self.db.execute('DELETE FROM invitations WHERE owner = ?', (owner,))


class Door:
	"""Stands before every address. Who is not invited gets the page that asks for the code, and nothing else."""

	def __init__(self, app: ASGIApp):
		self.app = app

	async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
		if scope['type'] == 'lifespan' or scope['path'] in OPEN or scope['path'].startswith('/static/') or self._invited(scope):
			await self.app(scope, receive, send)
		elif scope['type'] == 'websocket':
			await send({'type': 'websocket.close', 'code': 1008})
		elif scope['method'] in ('GET', 'HEAD') and (scope['path'] == '/' or scope['path'].startswith('/t/')):
			await page(Request(scope), PAGE)(scope, receive, send)
		else:
			# The page already knows this status from a browser without a cookie.
			await JSONResponse({'message': 'Enter the invitation code first.'}, 401, NO_STORE)(scope, receive, send)

	@staticmethod
	def _invited(scope: Scope) -> bool:
		connection = HTTPConnection(scope)
		who = owner(connection) if connection.cookies.get(COOKIE) else None
		return scope['app'].state.invitations.admits(who)
