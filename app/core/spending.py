"""What questions to Gemini cost today, for each student and for everybody together, and the amounts where new ones end.

Something new starts only while both amounts last. What has started is finished, so a day can end a little above them. A question
also needs a student who is not blocked for misuse, so this is where every new question asks.
"""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, NonNegativeFloat

from .clock import seoul_now
from .misuse import Misuse

# What counts where the cost is not known. Everything new counts it at once, so that many questions sent together cannot all
# start before the first of them has cost something. A request that was cut off counts it, because Gemini never reports its cost.
UNKNOWN_USD = 0.01
# A private card can go on for an hour after its question. It stops when this many times the amount is spent.
OPEN_CARD_TIMES = 2

Whose = Literal['student', 'everyone']


class DailyLimits(BaseModel):
	"""US dollars for one day in Korea, estimated from the tokens. None is no limit, and 0 stops every new question."""

	model_config = ConfigDict(frozen=True, strict=True, extra='forbid', allow_inf_nan=False)
	student: NonNegativeFloat | None = None
	everyone: NonNegativeFloat | None = None


# When others can reach the app and the owner has not chosen. A public question costs about 0.16 dollars on average.
HOSTED_LIMITS = DailyLimits(student=1, everyone=5)


class NothingNew(Exception):
	"""A student can start nothing new now. `why` goes to the page, which has the words for it."""

	message: str

	def __init__(self, **why: str | float):
		super().__init__(why)
		self.why = why


class DailyLimitReached(NothingNew):
	"""Nothing new can start before midnight in Korea."""

	message = 'The daily amount for new questions is used up.'

	def __init__(self, whose: Whose):
		super().__init__(limit=whose)


class Blocked(NothingNew):
	"""This student can ask nothing new before that time, because of what they asked for."""

	message = 'New questions are blocked for a day after three refusals.'

	def __init__(self, until: float):
		super().__init__(limit='misuse', until=until)


class Spending:
	"""The amounts of today. Those of an earlier day go when the next one is written."""

	def __init__(self, db: sqlite3.Connection, limits: DailyLimits = DailyLimits(), misuse: Misuse | None = None):
		self.db = db
		self.limits = limits
		self.misuse = misuse or Misuse(db)
		self.db.execute("""
			CREATE TABLE IF NOT EXISTS spending (
				day TEXT NOT NULL,
				owner TEXT NOT NULL,
				usd REAL NOT NULL,
				PRIMARY KEY (day, owner)
			)
		""")

	def today(self, owner: str) -> tuple[float, float]:
		"""What this student has spent, and what everybody has together."""
		row = self.db.execute(
			'SELECT TOTAL(usd) FILTER (WHERE owner = ?) AS student, TOTAL(usd) AS everyone FROM spending WHERE day = ?',
			(owner, str(seoul_now().date())),
		).fetchone()
		return row['student'], row['everyone']

	def reached(self, owner: str, *, times: float = 1) -> Whose | None:
		student, everyone = self.today(owner)
		if self.limits.student is not None and student >= times * self.limits.student:
			return 'student'
		if self.limits.everyone is not None and everyone >= times * self.limits.everyone:
			return 'everyone'
		return None

	def check(self, owner: str):
		if whose := self.reached(owner):
			raise DailyLimitReached(whose)

	def begin(self, owner: str):
		"""Ask this before anything new that needs Gemini and is no question, such as the labels of the notices."""
		self.check(owner)
		self.add(owner, UNKNOWN_USD)

	def may_ask(self, owner: str):
		"""Whether this student can ask a new question. A block ends questions only, so it stands here and not in `check`."""
		if until := self.misuse.until(owner):
			raise Blocked(until)
		self.check(owner)

	def ask(self, owner: str):
		"""Ask this before every new question."""
		self.may_ask(owner)
		self.add(owner, UNKNOWN_USD)

	def add(self, owner: str, usd: float):
		day = str(seoul_now().date())
		with self.db:
			self.db.execute('DELETE FROM spending WHERE day <> ?', (day,))
			self.db.execute(
				'INSERT INTO spending VALUES (?, ?, ?) ON CONFLICT(day, owner) DO UPDATE SET usd = usd + excluded.usd',
				(day, owner, usd),
			)
		limit, (_, spent) = self.limits.everyone, self.today(owner)
		if limit is not None and spent - usd < limit <= spent:
			logging.getLogger('spending').warning('Today has cost $%.2f. Nobody can ask anything new before midnight.', spent)

	@contextmanager
	def by(self, owner: str) -> Iterator[None]:
		"""This student pays for what is asked inside, also by the tasks that start there."""
		token = _payer.set(Payer(self, owner))
		try:
			yield
		finally:
			_payer.reset(token)


@dataclass(frozen=True, slots=True)
class Payer:
	"""The student for whom Gemini is asked."""

	spending: Spending
	owner: str

	def begin(self):
		self.spending.begin(self.owner)

	def ask(self):
		self.spending.ask(self.owner)

	def pay(self, usd: float):
		self.spending.add(self.owner, usd)

	def cut_off(self):
		"""A request was stopped on its way. Gemini may have worked on it all the same."""
		self.pay(UNKNOWN_USD)

	def must_stop(self) -> bool:
		"""Whether even a card that is open has gone on for long enough."""
		return self.spending.reached(self.owner, times=OPEN_CARD_TIMES) is not None


_payer: ContextVar[Payer | None] = ContextVar('payer', default=None)


def payer() -> Payer | None:
	"""None where no student asks. The notice reader has a limit of its own, and the calendar asks once a month."""
	return _payer.get()
