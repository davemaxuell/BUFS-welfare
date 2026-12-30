"""How often a student was refused what the assistant is not for, and who can ask nothing new for a day because of it.

Only a number and two times are saved, and only while they count. What somebody asked for is not.
"""

import logging
import sqlite3
import time
from collections.abc import Callable

# So many refusals within a day block a student for a day.
REFUSALS = 3
DAY = 86400.0


class Misuse:
	"""One row for each student with a refusal that still counts."""

	def __init__(self, db: sqlite3.Connection, clock: Callable[[], float] = time.time, *, blocks: bool = True):
		"""`blocks` is off on a server without the scope check. It refuses nobody, and an owner who tried the block can go on there."""
		self.db = db
		self.clock = clock
		self.blocks = blocks
		self.db.execute("""
			CREATE TABLE IF NOT EXISTS misuse (
				owner TEXT PRIMARY KEY,
				refusals INTEGER NOT NULL,
				first_at REAL NOT NULL,
				last_at REAL NOT NULL
			)
		""")
		with self.db:
			self._remove_ended()

	def until(self, owner: str) -> float | None:
		"""When this student can ask something new again. None for a student who can."""
		if not self.blocks:
			return None
		row = self.db.execute(
			'SELECT last_at FROM misuse WHERE owner = ? AND refusals >= ? AND last_at > ?',
			(owner, REFUSALS, self.clock() - DAY),
		).fetchone()
		return row['last_at'] + DAY if row else None

	def refused(self, owner: str, sent_at: float, reason: str) -> dict:
		"""Count one refusal. Returns what the student is told below it, which is which refusal it was, and after the last one until
		when they can ask nothing new.

		A message that was sent before the refusal before it does not count, and the answer is empty. Otherwise several messages
		sent together could block a student who has not read a single warning."""
		now = self.clock()
		with self.db:
			self._remove_ended()
			row = self.db.execute('SELECT refusals, first_at, last_at FROM misuse WHERE owner = ?', (owner,)).fetchone()
			if row and (row['refusals'] >= REFUSALS or sent_at < row['last_at']):
				return {}
			refusals = row['refusals'] + 1 if row else 1
			self.db.execute(
				'INSERT OR REPLACE INTO misuse VALUES (?, ?, ?, ?)', (owner, refusals, row['first_at'] if row else now, now)
			)
		if refusals < REFUSALS:
			return {'refusals': refusals}
		logging.getLogger('misuse').warning('A student can ask nothing new for a day. The last refusal: %s', reason)
		return {'refusals': refusals, 'until': now + DAY}

	def _remove_ended(self):
		"""A count ends a day after its first refusal, and a block a day after the last one."""
		self.db.execute(
			'DELETE FROM misuse WHERE CASE WHEN refusals < ? THEN first_at ELSE last_at END <= ?', (REFUSALS, self.clock() - DAY)
		)
