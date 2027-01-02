"""How often a student was refused what the assistant is not for, and who can ask nothing new for a day because of it.

Only a number and two times are saved, and only while they count. What somebody asked for is not.
"""

import logging
import sqlite3
import time
from collections.abc import Callable, Container

# So many refusals within a day block a student for a day.
REFUSALS = 3
DAY = 86400.0


class Misuse:
	"""One row for each student with a refusal that still counts."""

	def __init__(
		self,
		db: sqlite3.Connection,
		clock: Callable[[], float] = time.time,
		*,
		blocks: bool = True,
		developers: Container[str] = (),
	):
		"""`blocks` is off on a server without the scope check. It refuses nobody, and an owner who tried the block can go on there.
		For `developers` nothing counts and no block holds, not even one from before."""
		self.db = db
		self.clock = clock
		self.blocks = blocks
		self.developers = developers
		self.db.execute("""
			CREATE TABLE IF NOT EXISTS misuse (
				owner TEXT PRIMARY KEY,
				refusals INTEGER NOT NULL,
				ends_at REAL NOT NULL,
				warned_at REAL
			)
		""")
		with self.db:
			self._remove_ended()

	def until(self, owner: str) -> float | None:
		"""When this student can ask something new again. None for a student who can."""
		if not self.blocks or owner in self.developers:
			return None
		row = self.db.execute(
			'SELECT ends_at FROM misuse WHERE owner = ? AND refusals >= ? AND ends_at > ?', (owner, REFUSALS, self.clock())
		).fetchone()
		return row['ends_at'] if row else None

	def refused(self, owner: str, sent_at: float, reason: str) -> dict:
		"""Count one refusal. Returns what the answer says about it, which is how many count now and when this count ends. After the
		last one it is until when the student can ask nothing new.

		It counts only if the student had got the warning before it when they sent this message. Otherwise the answer has the same
		warning once more. So nobody is blocked who has not got both."""
		if owner in self.developers:
			return {}
		now = self.clock()
		with self.db:
			self._remove_ended()
			row = self.db.execute('SELECT refusals, ends_at, warned_at FROM misuse WHERE owner = ?', (owner,)).fetchone()
			# There is no warning before the first one.
			refusals, ends_at, warned_at = row or (0, now + DAY, sent_at)
			if refusals < REFUSALS and warned_at is not None and warned_at <= sent_at:
				refusals += 1
				if refusals == REFUSALS:
					ends_at = now + DAY
					logging.getLogger('misuse').warning('A student can ask nothing new for a day. The last refusal: %s', reason)
				self.db.execute('INSERT OR REPLACE INTO misuse VALUES (?, ?, ?, NULL)', (owner, refusals, ends_at))
		return {'refusals': refusals, 'until' if refusals == REFUSALS else 'count_ends_at': ends_at}

	def warned(self, owner: str, answer: dict):
		"""This answer goes to a page of the student now. If it has the newest warning, what they send from now on can be the next
		refusal. An old chat has a lower number, or the same number from a count of another day."""
		if 'count_ends_at' in answer:
			with self.db:
				self.db.execute(
					'UPDATE misuse SET warned_at = ? WHERE owner = ? AND refusals = ? AND ends_at = ? AND warned_at IS NULL',
					(self.clock(), owner, answer['refusals'], answer['count_ends_at']),
				)

	def hand_over(self, owner: str, to: str):
		"""These refusals belong to another owner from now on. If that one has some already, those stay and these go."""
		with self.db:
			self.db.execute('UPDATE OR IGNORE misuse SET owner = ? WHERE owner = ?', (to, owner))
			self.db.execute('DELETE FROM misuse WHERE owner = ?', (owner,))

	def _remove_ended(self):
		"""A count ends a day after its first refusal, and a block a day after the last one."""
		self.db.execute('DELETE FROM misuse WHERE ends_at <= ?', (self.clock(),))
