"""One short-lived connection per browser, with an additional secret held only by its tab."""

import asyncio
import secrets
import time
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any, Protocol
from uuid import UUID, uuid4

from app.core.spending import DailyLimitReached

from .failures import FAILURES


class Expired(Exception):
	pass


class PortalFailure(Expired):
	"""An invalidated private connection with a safe, fixed reason."""

	def __init__(self, code):
		self.code = code if code in FAILURES else 'expired'
		super().__init__(self.code)


PENDING_SECONDS = 180
IDLE_SECONDS = 15 * 60
MAX_SECONDS = 60 * 60
MAX_CONNECTIONS = 128
MAX_TURNS = 60
# With records there can be an unfinished form, which ends with the session. There the hour is the limit, and this only stops a script.
MAX_RECORD_TURNS = 200


class Conflict(Exception):
	pass


class Busy(Exception):
	pass


class Unavailable(Exception):
	pass


class Flow(Protocol):
	"""What a sign-in card gives its session. `Visit` is the ready-made base for one."""

	step: UUID
	verified: bool
	revoked: bool
	login_deadline: float
	bridge: Any

	@property
	def stage(self) -> str: ...

	@property
	def live(self) -> bool: ...

	def revoke(self) -> Coroutine | None:
		"""Forget everything at once. What is returned closes the browser and is awaited later."""

	def login_expired(self) -> bool: ...

	def current_progress(self) -> str: ...

	def request_recheck(self, step: UUID): ...

	async def check(self):
		"""Raises Expired once the sign-in is gone."""


@dataclass(slots=True, repr=False)
class Job:
	digest: bytes
	task: asyncio.Task[dict]
	superseded: bool = False


@dataclass(slots=True, repr=False)
class Connection:
	# 'records' for a card with a sign-in of its own. Otherwise what the timetable card reads from.
	source: str
	started: float
	deadline: float
	proof: str = field(default_factory=lambda: secrets.token_urlsafe(32))
	conversation_id: str = field(default_factory=lambda: str(uuid4()))
	reader: Any = None
	records: Flow | None = None
	jobs: dict[str, Job] = field(default_factory=dict)
	retired: set[str] = field(default_factory=set)
	context: str | None = None
	last_answer: dict | None = None

	def revoke(self):
		self.reader = None
		self.proof = ''
		self.context = None
		self.last_answer = None
		for job in self.jobs.values():
			if not job.task.done():
				job.task.cancel()
		self.jobs.clear()
		self.retired.clear()
		if self.records:
			closing = self.records.revoke()
			self.records = None
			return closing


@dataclass(frozen=True, slots=True, repr=False)
class Lookup:
	"""A delayed operation must recheck the original connection before using it."""

	current: Callable[[], Connection]


Operation = Callable[[Lookup], Awaitable[tuple[dict, str | None]]]


class Sessions:
	def __init__(self, clock: Callable[[], float] = time.monotonic):
		self.clock = clock
		self.active: dict[str, Connection] = {}
		self.closing: set[asyncio.Task] = set()

	def clear(self, browser: str):
		old = self.active.pop(browser, None)
		if old and (closing := old.revoke()):
			task = asyncio.create_task(closing)
			self.closing.add(task)
			task.add_done_callback(self.closing.discard)

	def reap(self):
		for browser, connection in list(self.active.items()):
			# The page may have disappeared after opening sign-in, before sending
			# its resume command. That window still has a five-minute limit.
			if connection.deadline <= self.clock() or (connection.records and connection.records.login_expired()):
				self.clear(browser)

	async def maintain(self):
		try:
			while True:
				await asyncio.sleep(10)
				self.reap()
		finally:
			for browser in list(self.active):
				self.clear(browser)
			if self.closing:
				await asyncio.gather(*self.closing, return_exceptions=True)

	def start(self, browser: str, source: str) -> Connection:
		self.reap()
		self.clear(browser)
		if len(self.active) >= MAX_CONNECTIONS:
			raise Busy
		now = self.clock()
		self.active[browser] = connection = Connection(source, now, now + PENDING_SECONDS)
		return connection

	def check(self, browser: str, proof: str) -> Connection:
		connection = self.active.get(browser)
		if not connection or not proof or not secrets.compare_digest(proof, connection.proof):
			raise Expired
		if connection.deadline <= self.clock():
			self.clear(browser)
			raise Expired
		return connection

	def keep(self, session: Connection) -> float:
		"""The student is still there. Even so, no session outlives the full hour."""
		session.deadline = min(self.clock() + IDLE_SECONDS, session.started + MAX_SECONDS)
		return session.deadline

	def confirm(self, browser: str, proof: str, authorize: Callable[[Any], Any]) -> Connection:
		"""authorize gives the reader for the source that this session was started with, or raises ValueError."""
		connection = self.check(browser, proof)
		if connection.reader is not None or connection.source == 'records':
			raise Conflict
		connection.reader = authorize(connection.source)
		# A pending connection cannot be reused as an active session or replayed to confirm again.
		connection.proof = secrets.token_urlsafe(32)
		connection.deadline = self.clock() + IDLE_SECONDS
		return connection

	async def execute(
		self, browser: str, proof: str, message_id: str, digest: bytes, operation: Operation, *, replaces: str | None = None
	) -> dict:
		def current():
			session = self.check(browser, proof)
			if session.reader is None and session.records is None:
				raise Expired
			if (job := session.jobs.get(message_id)) and job.superseded:
				raise Conflict
			return session

		session = current()
		if message_id in session.retired:
			raise Conflict
		job = session.jobs.get(message_id)
		if job is not None and job.digest != digest:
			raise Conflict
		if job is None:
			# A student can switch to a direct timetable view during a cold model start.
			if replaces and (old := session.jobs.get(replaces)) and not old.task.done():
				old.superseded = True
				old.task.cancel()
			if any(not entry.superseded and not entry.task.done() for entry in session.jobs.values()):
				raise Busy
			if len(session.jobs) + len(session.retired) >= (MAX_RECORD_TURNS if session.records else MAX_TURNS):
				self.clear(browser)
				raise Expired
			self.keep(session)

			async def run():
				try:
					body, context = await operation(Lookup(current))
				except (Expired, Conflict, Unavailable, DailyLimitReached):
					raise
				except Exception:
					# Discard provider details before the exception can reach the app logger.
					raise Unavailable from None
				current().context = context
				if session.records:
					# Only the current step is retryable. Drop previous previews even if
					# the student continues the conversation for the full hour.
					for old_id in tuple(session.jobs):
						if old_id != message_id:
							session.retired.add(old_id)
							del session.jobs[old_id]
				if 'action' in body:
					session.last_answer = body
				return {
					'conversation_id': session.conversation_id,
					'message_id': message_id,
					'run_id': str(uuid4()),
					'result': body,
				}

			job = session.jobs[message_id] = Job(digest, asyncio.create_task(run()))
		try:
			result = await asyncio.shield(job.task)
		except asyncio.CancelledError:
			if job.superseded:
				raise Conflict from None
			if job.task.cancelled():
				raise Expired from None
			raise
		except Exception:
			if not job.superseded and session.jobs.get(message_id) is job:
				del session.jobs[message_id]
			raise
		current()  # Includes replays and results produced concurrently with a disconnect.
		return result
