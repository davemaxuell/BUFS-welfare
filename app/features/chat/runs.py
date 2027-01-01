"""One run of the research for every accepted question. HTTP clients observe runs and may reconnect independently."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import replace
from functools import partial

from app.core.queue import Queue
from app.core.spending import UNKNOWN_USD, NothingNew, Spending
from app.research.agents.goals import Goal
from app.research.agents.scope_replies import is_misuse
from app.research.events import Progress, Update
from app.research.limits import UsageUpdate
from app.research.memory.notes import ResearchBatch, SearchAttempt, SourceRead
from app.research.question import Language, Question, wants_roadmap

from .conversations import Conversations, NotFound, Receipt

Driver = Callable[[Question, int, Progress], Awaitable[dict]]
DEFAULT_WORKERS = 2
DEFAULT_QUEUE_SIZE = 8
ROADMAPS_WAITING = 4
SETTLE_SECONDS = 5.0


class Runs:
	def __init__(
		self,
		store: Conversations,
		drive: Driver,
		*,
		spending: Spending | None = None,
		workers: int = DEFAULT_WORKERS,
		queue_size: int = DEFAULT_QUEUE_SIZE,
	):
		self.store = store
		self.drive = drive
		self.spending = spending or Spending(store.db)
		self.changed = asyncio.Event()
		self.queue = Queue(workers, queue_size, self._notify)
		# A roadmap takes minutes. In a queue of their own, no other question waits for one, not even one of the same student.
		self.roadmaps = Queue(1, ROADMAPS_WAITING, self._notify)

	def _notify(self):
		self.changed.set()
		self.changed = asyncio.Event()

	def _cancel(self, run_id: str):
		for queue in (self.queue, self.roadmaps):
			queue.cancel(run_id)

	def position(self, run_id: str) -> int | None:
		"""Its place among those that wait, counted from 1. None if it does not wait."""
		return self.queue.position(run_id) or self.roadmaps.position(run_id)

	def submit(
		self,
		owner: str,
		message_id: str,
		parent_id: str | None,
		task: str,
		max_steps: int,
		language: Language = 'en',
		notices: list[dict] | tuple[dict, ...] = (),
		*,
		retry: bool = False,
		thorough: bool = False,
		sent_at: float | None = None,
	) -> Receipt:
		"""`sent_at` is when the student sent what they had just written. Without it a refusal brings them no closer to a block."""

		queue = self.queue

		def admit(replaced: str | None, messages: list[str]):
			nonlocal queue
			self.spending.may_ask(owner)
			if wants_roadmap(messages):
				queue = self.roadmaps
				if parent_id is None or not self.store.has_roadmap(owner, parent_id):
					self.spending.may_begin_large(owner)  # otherwise it may be a change, which only the intake can tell
			queue.admit(owner, replaced)

		receipt = self.store.submit(owner, message_id, parent_id, task, max_steps, notices=notices, retry=retry, admit=admit)
		if not receipt.created:
			return receipt
		self.spending.add(owner, UNKNOWN_USD)
		if receipt.replaced_run:
			self._cancel(receipt.replaced_run)
		queue.put(
			receipt.run_id, owner, partial(self._execute, queue, owner, receipt, task, max_steps, language, thorough, sent_at)
		)
		return receipt

	async def _execute(
		self,
		queue: Queue,
		owner: str,
		receipt: Receipt,
		task: str,
		max_steps: int,
		language: Language,
		thorough: bool,
		sent_at: float | None,
		ready: asyncio.Event,
	):
		run_id = receipt.run_id
		seq = 0
		images = None

		def on_step(update: Update):
			nonlocal seq
			if not queue.working(run_id):
				return
			if isinstance(update, SourceRead):
				self.store.save_read(run_id, update)
				return
			if isinstance(update, SearchAttempt):
				self.store.save_search(run_id, update)
				return
			if isinstance(update, ResearchBatch):
				self.store.save_research(run_id, update)
				return
			if isinstance(update, UsageUpdate):
				self.store.save_usage(run_id, update.data)
			elif isinstance(update, Goal):
				self.store.save_goal(run_id, json.dumps(update.brief(question.profile), ensure_ascii=False))
			else:
				seq += 1
				self.store.step(run_id, seq, update)
			self._notify()

		try:
			if not ready.is_set():
				await ready.wait()
				# The questions before it in the queue may have used up the amount of the day, or were refused.
				self.spending.may_ask(owner)
			self.store.start(run_id)
			self._notify()
			question = replace(self.store.question(owner, receipt, task, language), thorough=thorough)
			try:
				with self.spending.by(owner):
					result = await self.drive(question, max_steps, on_step)
			finally:
				if question.answer_images:
					images = question.answer_images.take_selected()
			if sent_at is not None and is_misuse(result.get('decision'), result.get('reason')):
				result = result | self.spending.misuse.refused(owner, sent_at, result['reason'])
		except asyncio.CancelledError:
			result = {'type': 'interrupted'}
		except NothingNew as error:
			result = {'type': 'error', 'message': error.message, **error.why}
		except Exception as error:
			logging.getLogger('runs').error('Run %s failed (%s)', run_id, type(error).__name__)
			result = {'type': 'error', 'message': 'The browser agent could not complete this request.'}
		self.store.finish(run_id, result, images)
		self._notify()

	def stop(self, owner: str, run_id: str):
		self.store.run(owner, run_id)
		if self.store.finish(run_id, {'type': 'stopped'}):
			self._cancel(run_id)

	async def delete(self, owner: str, conversation_id: str):
		"""Remove a whole conversation, stopping any run of it that is still queued or working.

		The rows go before the first await, so no follow-up can slip in between, and a job's late writes find no run to attach to."""
		await self._stop_all(self.store.delete(owner, conversation_id))

	async def delete_all(self, owner: str):
		"""Remove every conversation of this owner, the same way."""
		await self._stop_all(self.store.delete_all(owner))

	async def _stop_all(self, run_ids: list[str]):
		jobs = [job for run_id in run_ids for queue in (self.queue, self.roadmaps) if (job := queue.jobs.get(run_id))]
		for run_id in run_ids:
			self._cancel(run_id)
		if jobs:
			# Bounded so a browser that will not close cannot hang the request. Its slot frees when it does.
			await asyncio.wait(jobs, timeout=SETTLE_SECONDS)

	async def events(self, owner: str, run_id: str, after: int):
		# Take a reference before the DB read so a change during an HTTP write is never missed.
		last_status = None
		last_usage = None
		goal_sent = False
		opened = False
		while True:
			changed = self.changed
			try:
				run = self.store.run(owner, run_id)
			except NotFound:
				if not opened:
					raise
				# The student deleted the chat while this stream was open.
				return
			opened = True
			# Snapshot both before yielding. A slow reader may otherwise receive a later step before its goal.
			steps = self.store.steps(run_id, after)
			position = self.position(run_id)
			if run['result'] is None and (run['status'], position) != last_status:
				last_status = (run['status'], position)
				event = {'type': run['status'], 'started_at': run['started_at']}
				if position is not None:
					event['queue_position'] = position
				yield json.dumps(event) + '\n'
			if run['result'] is None and run['usage'] and last_usage != run['usage']:
				last_usage = run['usage']
				yield json.dumps({'type': 'usage', **json.loads(last_usage)}) + '\n'
			# Replay the brief once per connection, independently of the step cursor.
			if run['goal'] and not goal_sent:
				goal_sent = True
				yield json.dumps({'type': 'goal', 'goal': json.loads(run['goal'])}, ensure_ascii=False) + '\n'
			for step in steps:
				after = step['seq']
				yield json.dumps({'type': 'step', **step}, ensure_ascii=False) + '\n'
			if run['result'] is not None:
				result = self.store.chat_result(run_id, run['result'])
				self.spending.misuse.warned(owner, result)
				yield json.dumps(result, ensure_ascii=False) + '\n'
				return
			await changed.wait()

	async def close(self):
		self.queue.closing = self.roadmaps.closing = True
		jobs = [*self.queue.jobs.items(), *self.roadmaps.jobs.items()]
		for run_id, _ in jobs:
			self.store.finish(run_id, {'type': 'interrupted'})
			self._cancel(run_id)
		await asyncio.gather(*(job for _, job in jobs), return_exceptions=True)
