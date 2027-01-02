"""Developer mode: who uses it, and the login that turns it on where others can reach the app.

Nothing limits how much can be asked there, so the login is the owner's and no student's. On the owner's own computer there is none,
and the page only changes what it shows.
"""

import hashlib
import logging
import secrets
import sqlite3
import time
from collections import deque
from collections.abc import Callable

from .database import for_good

# Then the login is asked for again, so that a browser which somebody forgot does not ask without a limit for ever.
DEVELOPER_SECONDS = 30 * 86400
# So many wrong logins within this time close the login for as long. They count together, because a new browser costs nothing.
WRONG_LOGINS = 30
WRONG_SECONDS = 600

logger = logging.getLogger('developer')


class WrongLogin(Exception):
	"""Not the login of this server. Nobody is told which of the two is wrong."""


class TooManyTries(Exception):
	"""Too many wrong logins came in a short time. Until it is over the right one is refused too, or guessing could go on."""


class DeveloperLogin:
	"""The username and the password of the owner. Neither is kept as it is."""

	def __init__(self, username: str, password: str):
		# Plain letters, which every keyboard has. The colon stands between the two.
		if not username.strip() or not username.isascii() or not username.isprintable() or ':' in username:
			raise ValueError('Developer mode needs a printable ASCII username without a colon.')
		if not password.strip() or not password.isascii() or not password.isprintable():
			raise ValueError('Developer mode needs a printable ASCII password.')
		self._expected = self._scrambled(username, password)
		# The database keeps this one. It is slow to make, so that nobody finds the password in a copy of the file by trying.
		secret = f'{username}:{password}'.encode()
		self.mark = hashlib.scrypt(secret, salt=b'bufs developer mode', n=2**14, r=8, p=1).hex()

	def fits(self, username: str, password: str) -> bool:
		return secrets.compare_digest(self._scrambled(username, password), self._expected)

	@staticmethod
	def _scrambled(username: str, password: str) -> bytes:
		return hashlib.sha256(f'{username}:{password}'.encode()).digest()


def developer_login(username: str, password: str) -> DeveloperLogin | None:
	"""None if the owner has set neither. Nobody can turn developer mode on from outside then."""
	return DeveloperLogin(username or 'tester', password) if username or password else None


class Developers:
	"""One row for each student with developer mode on. `owner in developers` asks for it."""

	def __init__(self, db: sqlite3.Connection, login: DeveloperLogin | None = None, clock: Callable[[], float] = time.time):
		self.db = db
		self.login = login
		self.clock = clock
		self.wrong: deque[float] = deque(maxlen=WRONG_LOGINS)
		self.closed_until = 0.0
		self.db.execute("""
			CREATE TABLE IF NOT EXISTS developers (
				owner TEXT PRIMARY KEY,
				login TEXT NOT NULL,
				until REAL NOT NULL
			)
		""")
		with self.db:
			# A new password ends it for everybody who came in with the old one.
			self.db.execute('DELETE FROM developers WHERE login <> ?', (login.mark if login else '',))
			self._remove_ended()

	def __contains__(self, owner: object) -> bool:
		row = self.db.execute('SELECT 1 FROM developers WHERE owner = ? AND until > ?', (owner, self.clock())).fetchone()
		return row is not None

	def turn_on(self, owner: str, username: str, password: str):
		now = self.clock()
		if now < self.closed_until:
			raise TooManyTries
		if self.login is None or not self.login.fits(username, password):
			self.wrong.append(now)
			if len(self.wrong) == WRONG_LOGINS and self.wrong[0] > now - WRONG_SECONDS:
				self.closed_until = now + WRONG_SECONDS
				self.wrong.clear()
				logger.warning('%d wrong logins for developer mode. Nobody can turn it on for a while.', WRONG_LOGINS)
			raise WrongLogin
		with self.db:
			self._remove_ended()
			self.db.execute(
				'INSERT OR REPLACE INTO developers VALUES (?, ?, ?)', (owner, self.login.mark, now + DEVELOPER_SECONDS)
			)
		# The owner sees here if the login has gone round.
		logger.warning('Developer mode was turned on. It is on for %d now.', self._count())

	def turn_off(self, owner: str):
		with for_good(self.db):
			self.db.execute('DELETE FROM developers WHERE owner = ?', (owner,))

	def hand_over(self, owner: str, to: str):
		"""Developer mode belongs to another owner from now on. If that one has it already, theirs stays."""
		with self.db:
			self.db.execute('UPDATE OR IGNORE developers SET owner = ? WHERE owner = ?', (to, owner))
			self.db.execute('DELETE FROM developers WHERE owner = ?', (owner,))

	def _count(self) -> int:
		return self.db.execute('SELECT COUNT(*) FROM developers').fetchone()[0]

	def _remove_ended(self):
		self.db.execute('DELETE FROM developers WHERE until <= ?', (self.clock(),))
