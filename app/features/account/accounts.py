"""Which browser is signed in to which account. An account has no name and no email here. All that is saved is a scrambled form
of the number that Google gives it."""

import hashlib
import sqlite3
import time
from collections.abc import Callable

from app.core.database import for_good

# Then the student signs in again, so a sign-in that somebody forgot on a shared computer does not stay for ever.
SIGNED_IN_SECONDS = 90 * 86400


def account_of(google_number: str) -> str:
	"""The owner of what this Google account saves. It is the same after everything was deleted, so nobody gets a new amount for
	the day by deleting.

	The word in front matters. A cookie can hold anything, and its plain hash names a browser. Without the word somebody could
	send the number of another person as a cookie and would count as them."""
	return 'google:' + hashlib.sha256(google_number.encode()).hexdigest()


class Accounts:
	def __init__(self, db: sqlite3.Connection, endless: bool = False, clock: Callable[[], float] = time.time):
		"""`endless` is for a server on which nobody can sign in, because the owner has taken Google away again. Whoever is signed in
		by then stays it, or they could never reach their chats once more. Their row then has no end."""
		self.db = db
		self.clock = clock
		self.db.execute("""
			CREATE TABLE IF NOT EXISTS sign_ins (
				browser TEXT PRIMARY KEY,
				account TEXT NOT NULL,
				until REAL
			)
		""")
		with self.db:
			self._remove_ended()
			if endless:
				self.db.execute('UPDATE sign_ins SET until = NULL')
			else:
				self.db.execute('UPDATE sign_ins SET until = ? WHERE until IS NULL', (self.clock() + SIGNED_IN_SECONDS,))

	def of(self, browser: str) -> str | None:
		"""None for a browser that has not signed in, or did so too long ago."""
		row = self.db.execute(
			'SELECT account FROM sign_ins WHERE browser = ? AND (until IS NULL OR until > ?)', (browser, self.clock())
		).fetchone()
		return row['account'] if row else None

	def browsers(self, account: str) -> list[str]:
		"""Every browser in which this account is signed in."""
		return [row['browser'] for row in self.db.execute('SELECT browser FROM sign_ins WHERE account = ?', (account,))]

	def sign_in(self, browser: str, account: str):
		with self.db:
			self._remove_ended()
			self.db.execute('INSERT INTO sign_ins VALUES (?, ?, ?)', (browser, account, self.clock() + SIGNED_IN_SECONDS))

	def sign_out(self, *browsers: str):
		with for_good(self.db):
			self.db.executemany('DELETE FROM sign_ins WHERE browser = ?', [(browser,) for browser in browsers])

	def _remove_ended(self):
		self.db.execute('DELETE FROM sign_ins WHERE until <= ?', (self.clock(),))
