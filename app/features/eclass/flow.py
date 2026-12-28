"""The e-Class card, step by step: agree, sign in, see the overview, ask."""

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Annotated, Literal

from pydantic import UUID4, StringConstraints, model_validator

from student_portal.access import Input
from student_portal.records.workflow import SIGN_IN_SECONDS
from student_portal.sessions import Conflict, Expired
from student_portal.visit import Visit

from .assistant import Inquiry, PlannedFor, Reply, Verdict, judge_plans, notes, plan_days
from .board import Board, letters, page
from .bridge import EclassBrowser
from .hiding import Names
from .papers import Papers
from .rooms import Library, Place, Stock
from .shapes import Snapshot

# How much of the talk a follow-up can refer to.
REMEMBERED = 3
# A question after this long reads e-Class again first. Deadlines pass and professors write while the card stays open.
FRESH_SECONDS = 5 * 60


class StartEclass(Input):
	op: Literal['start_eclass']
	language: Literal['en', 'ko']


class EclassCommand(Input):
	op: Literal['eclass']
	message_id: UUID4
	step: UUID4
	action: Literal['connect', 'resume', 'ask', 'refresh']
	text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)] | None = None

	@model_validator(mode='after')
	def question(self):
		if (self.action == 'ask') != bool(self.text):
			raise ValueError('Only a question has text.')
		return self


class EclassNotes(Input):
	"""Wait for the notice summaries. Kept apart from the steps, so a question does not have to wait for them."""

	op: Literal['eclass_notes']


# Everything that asks the container to read. A public file is fetched by the server and needs no turn.
READS = ('overview', 'details', 'inbox', 'thread', 'replies', 'page', 'file', 'hide')
# Reads whose answer is worth keeping when the question that asked has run out of time. The next one that asks gets it.
KEPT = ('details', 'inbox', 'thread', 'replies', 'page', 'file')


class Calm:
	"""The bridge with one read at a time, each to its end.

	Stopping a read closes the container, and so does a command that waits inside the bridge for another one until its own time
	is up. So a read waits here for its turn, and once it has begun it ends by itself, whoever stopped waiting for it.
	"""

	def __init__(self, bridge: EclassBrowser, turn: asyncio.Lock, running: set[asyncio.Task], left: dict[tuple, asyncio.Task]):
		self.bridge, self.turn, self.running, self.left = bridge, turn, running, left

	def __getattr__(self, name: str):
		call = getattr(self.bridge, name)
		if name not in READS:
			return call

		async def read(*given):
			reading = self.left.pop((name, *given), None) if name in KEPT else None
			# One that ended without an answer is asked for again.
			if reading is None or (reading.done() and (reading.cancelled() or reading.exception() or reading.result() is None)):
				await self.turn.acquire()
				reading = asyncio.create_task(call(*given))
				self.running.add(reading)
				reading.add_done_callback(self._ended)
			try:
				return await asyncio.shield(reading)
			except asyncio.CancelledError:
				if name in KEPT and not reading.cancelled():
					self.left[name, *given] = reading
				raise

		return read

	def _ended(self, reading: asyncio.Task):
		self.running.discard(reading)
		self.turn.release()
		# Nobody may be left to hear about a failure.
		reading.cancelled() or reading.exception()


@dataclass(repr=False)
class Eclass(Visit):
	"""The e-Class card. The notices and the questions are the parts of it that need Gemini."""

	factory: Callable[[], EclassBrowser]
	bridge: EclassBrowser | None = None
	snapshot: Snapshot | None = None
	read_at: float = 0
	stock: Stock = field(default_factory=Stock)
	names: Names = field(default_factory=Names)
	talk: list[dict] = field(default_factory=list)
	verdicts: dict[int, Verdict] = field(default_factory=dict)
	# The days that course plans name, by the text that names them.
	days: dict[str, PlannedFor] = field(default_factory=dict)
	judging: asyncio.Task | None = None
	turn: asyncio.Lock = field(default_factory=asyncio.Lock)
	running: set[asyncio.Task] = field(default_factory=set)
	# Reads that nobody waits for any more, by what they read.
	left: dict[tuple, asyncio.Task] = field(default_factory=dict)

	def revoke(self):
		self.snapshot, self.stock, self.names, self.verdicts, self.days = None, Stock(), Names(), {}, {}
		self.talk.clear()
		self.left.clear()
		# The container is closed with the visit, so its reads may stop.
		for task in (self.judging, *self.running):
			if task:
				task.cancel()
		return super().revoke()

	def _calm(self) -> Calm:
		return Calm(self.bridge, self.turn, self.running, self.left)

	async def advance(self, command: EclassCommand, model) -> dict:
		if self.step != command.step:
			raise Conflict
		await self.check()
		match self.stage, command.action:
			case 'consent', 'connect':
				return await self.connect(SIGN_IN_SECONDS)
			case 'waiting', 'resume':
				return await self.resume() or await self.look(model)
			case 'ready', 'refresh':
				return await self.look(model)
			case 'ready', 'ask' if self.snapshot:
				return await self.ask(command.text, model)
		raise Conflict

	async def look(self, model) -> dict:
		"""Read every class and show what the dates say."""
		return self.view('ready', **await self._read(model))

	async def _read(self, model) -> dict:
		"""A new reading for the page. When e-Class does not answer, the earlier one stays, because it is the best there is."""
		self.progress = 'reading'
		snapshot = await self._calm().overview()
		await self.check()
		if snapshot is None:
			return {'issue': 'unread'}
		before = {notice.id: (notice.title, notice.text) for notice in self.snapshot.notices} if self.snapshot else {}
		for notice in snapshot.notices:
			if before.get(notice.id) != (notice.title, notice.text):
				self.verdicts.pop(notice.id, None)
		# A course plan hardly changes within a visit, and it is read again when the class links to another one.
		self.snapshot, self.read_at, self.stock = snapshot, time.monotonic(), Stock(plans=self.stock.plans)
		self.left.clear()
		# Whoever was met before stays hidden, because the earlier replies of this visit can name them.
		self.names.open(teacher for course in snapshot.courses for teacher in course.teachers)
		if self.judging:
			self.judging.cancel()
		library = self._library()
		# Gemini starts on the notices now, and nobody waits for it.
		self.judging = asyncio.create_task(self._judge(library, self._papers(library, model), model))
		return {'board': page(library.board)}

	async def _judge(self, library: Library, papers: Papers, model) -> dict:
		"""What the page gets a moment later: what the notices ask, the messages that wait, and what the course plans say."""

		async def plans():
			await papers.supply([Place(number=0, room='syllabus')])
			await judge_plans(model, library, self.days, papers)

		found, *_ = await asyncio.gather(notes(model, library, self.verdicts, papers), papers.recent(), plans())
		return found

	def _library(self) -> Library:
		return Library(Board(self.snapshot, datetime.now(timezone.utc)), self.language, self.stock)

	def _papers(self, library: Library, model) -> Papers:
		return Papers(self._calm(), library, self.names, model)

	async def notes(self) -> dict:
		"""The summaries belong to one reading. A newer reading or a disconnect ends the wait."""
		await self.check()
		judging = self.judging
		if judging is None:
			raise Conflict
		try:
			found = await asyncio.shield(judging)
		except asyncio.CancelledError:
			if judging.cancelled():
				raise Conflict from None
			raise
		except Exception:
			found = {}
		await self.check()
		library = self._library()
		return {
			'notes': {str(key): verdict for key, verdict in found.items()},
			'messages': letters(library.board, self.stock.letters),
			'plans': {**library.outlook(), **plan_days(library, self.days)},
		}

	async def ask(self, question: str, model) -> dict:
		fresh = await self._read(model) if time.monotonic() - self.read_at > FRESH_SECONDS else {}
		library = self._library()
		inquiry = Inquiry(
			model=model,
			library=library,
			reader=self._papers(library, model),
			check=self.check,
			progress=self._moved,
			question=question,
			previous=self.talk[-REMEMBERED:],
		)
		reply = await inquiry.run()
		await self.check()
		if reply.kind != 'offline':
			self.talk.append({'question': question, 'reply': reply.text or reply.kind})
		return self.view('ready', question=question, reply=self._reply(reply, library), **fresh)

	def _moved(self, progress: str):
		if self.revoked:
			raise Expired
		self.progress = progress

	@staticmethod
	def _reply(reply: Reply, library: Library) -> dict:
		return {
			'kind': reply.kind,
			'text': reply.text,
			'sources': [{'text': row.text, 'source': row.source, 'link': row.link} for row in reply.rows],
			'looked': [{'label': library.label(place), 'link': library.link(place)} for place in reply.places],
			'unread': list(reply.unread),
		}
