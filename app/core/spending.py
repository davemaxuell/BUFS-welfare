"""What questions to Gemini cost today, for each student and for everybody together, and the amounts where new ones end.

Something new starts only while both amounts last. What has started is finished, so a day can end a little above them. A question
also needs a student who is not blocked for misuse, so this is where every new question asks. A large job costs several times as much
as a question. It counts toward the same amounts and has limits of its own, so that a few of them cannot use up the day.

None of this holds for a student with developer mode on.
"""

import logging
import math
import sqlite3
from collections.abc import Container, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, NonNegativeFloat, NonNegativeInt

from .clock import seoul_now
from .misuse import Misuse

# What counts where the cost is not known. Everything new counts it at once, so that many questions sent together cannot all
# start before the first of them has cost something. A request that was cut off counts it, because Gemini never reports its cost.
UNKNOWN_USD = 0.01
# What a public question costs on average. Six measured ones cost between 0.10 and 0.24 dollars. It only turns what is left of a day
# into a number of questions that a student understands. What stops a question is the amount.
USUAL_USD = 0.16
# A private card can go on for an hour after its question. It stops when this many times the amount is spent.
OPEN_CARD_TIMES = 2
# What is asked in developer mode stands under this name. So it takes nothing from the amount of a student or of everybody.
DEVELOPERS = 'developers'

Whose = Literal['student', 'everyone', 'large_student', 'large_everyone']


class DailyLimits(BaseModel):
	"""US dollars for one day in Korea, estimated from the tokens. None is no limit, and 0 stops every new question."""

	model_config = ConfigDict(frozen=True, strict=True, extra='forbid', allow_inf_nan=False)
	student: NonNegativeFloat | None = None
	everyone: NonNegativeFloat | None = None
	large_each: NonNegativeInt | None = None  # how many large jobs one student can have
	large_usd: NonNegativeFloat | None = None  # for the large jobs of everybody together


# When others can reach the app and the owner has not chosen.
HOSTED_LIMITS = DailyLimits(student=1, everyone=5, large_each=1, large_usd=2.5)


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


@dataclass(frozen=True, slots=True)
class Left:
	"""What a student can still ask today."""

	whose: Whose  # the amount that ends first, the student's own or the one of everybody together
	share: float  # of a whole day, from 1 down to 0
	questions: int  # about so many of the usual cost. It is 0 only when nothing new can start.
	ends_in: int  # seconds until midnight in Korea, when everything starts again


class Spending:
	"""The amounts of today. Those of an earlier day go when the next one is written."""

	def __init__(
		self,
		db: sqlite3.Connection,
		limits: DailyLimits = DailyLimits(),
		misuse: Misuse | None = None,
		developers: Container[str] = (),
	):
		self.db = db
		self.limits = limits
		self.misuse = misuse or Misuse(db)
		self.developers = developers
		self.db.execute("""
			CREATE TABLE IF NOT EXISTS spending (
				day TEXT NOT NULL,
				owner TEXT NOT NULL,
				usd REAL NOT NULL,
				PRIMARY KEY (day, owner)
			)
		""")
		self.db.execute("""
			CREATE TABLE IF NOT EXISTS large_jobs (
				day TEXT NOT NULL,
				owner TEXT NOT NULL,
				done INTEGER NOT NULL,
				usd REAL NOT NULL
			)
		""")

	def today(self, owner: str) -> tuple[float, float]:
		"""What this student has spent, and what everybody has together."""
		row = self.db.execute(
			"""SELECT TOTAL(usd) FILTER (WHERE owner = ?) AS student, TOTAL(usd) AS everyone FROM spending
			WHERE day = ? AND owner <> ?""",
			(owner, str(seoul_now().date()), DEVELOPERS),
		).fetchone()
		return row['student'], row['everyone']

	def reached(self, owner: str, *, times: float = 1) -> Whose | None:
		if owner in self.developers:
			return None
		student, everyone = self.today(owner)
		if self.limits.student is not None and student >= times * self.limits.student:
			return 'student'
		if self.limits.everyone is not None and everyone >= times * self.limits.everyone:
			return 'everyone'
		return None

	def left(self, owner: str) -> Left | None:
		"""What this student can still ask, for the bar at the chat box. None if there is no amount, as in developer mode.

		The amount that ends first decides, and its rest is compared with the smaller amount. So the bar is full on a new day, and it
		does not jump when the other amount becomes the one that ends first."""
		amounts: dict[Whose, float | None] = {'student': self.limits.student, 'everyone': self.limits.everyone}
		limits = {whose: limit for whose, limit in amounts.items() if limit is not None}
		if not limits or owner in self.developers:
			return None
		spent = dict(zip(amounts, self.today(owner), strict=True))
		rest = {whose: max(0.0, limit - spent[whose]) for whose, limit in limits.items()}
		whose = min(rest, key=rest.__getitem__)  # the student first if both are used up, as in `reached`
		usd, now = rest[whose], seoul_now()
		midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
		return Left(
			whose=whose,
			share=round(usd / min(limits.values()), 3) if usd else 0.0,
			questions=max(1, int(usd / USUAL_USD)) if usd else 0,
			ends_in=math.ceil((midnight - now).total_seconds()),
		)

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

	def may_begin_large(self, owner: str):
		"""Ask this before a large job, besides what a question has to ask."""
		if owner in self.developers:
			return
		row = self.db.execute(
			'SELECT TOTAL(done) FILTER (WHERE owner = ?) AS own, TOTAL(usd) AS usd FROM large_jobs WHERE day = ?',
			(owner, str(seoul_now().date())),
		).fetchone()
		if self.limits.large_each is not None and row['own'] >= self.limits.large_each:
			raise DailyLimitReached('large_student')
		if self.limits.large_usd is not None and row['usd'] >= self.limits.large_usd:
			raise DailyLimitReached('large_everyone')

	def large(self, owner: str, usd: float, *, began: date, done: bool):
		"""What a large job has cost, which `add` has counted too. One that led to nothing does not use up the student's own, and one
		that ends after midnight does not use up that of the next day."""
		if owner in self.developers:
			return
		with self.db:
			self.db.execute('INSERT INTO large_jobs VALUES (?, ?, ?, ?)', (str(began), owner, done, usd))

	def add(self, owner: str, usd: float):
		day = str(seoul_now().date())
		owner = DEVELOPERS if owner in self.developers else owner
		with self.db:
			self.db.execute('DELETE FROM spending WHERE day <> ?', (day,))
			self.db.execute('DELETE FROM large_jobs WHERE day <> ?', (day,))
			self.db.execute(
				'INSERT INTO spending VALUES (?, ?, ?) ON CONFLICT(day, owner) DO UPDATE SET usd = usd + excluded.usd',
				(day, owner, usd),
			)
		limit, (_, spent) = self.limits.everyone, self.today(owner)
		if owner != DEVELOPERS and limit is not None and spent - usd < limit <= spent:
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

	def may_begin_large(self):
		self.spending.may_begin_large(self.owner)

	def large(self, usd: float, *, began: date, done: bool):
		self.spending.large(self.owner, usd, began=began, done=done)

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
