"""Bounded local browser workers. HTTP clients observe runs and may reconnect independently."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable

from conversations import Conversations, Language, NotFound, Question, Receipt
from goals import Goal
from research_memory import ResearchBatch, SearchAttempt, SourceRead
from resources import UsageUpdate

Update = str | Goal | ResearchBatch | SearchAttempt | SourceRead | UsageUpdate
Progress = Callable[[Update], None]
Driver = Callable[[Question, int, Progress], Awaitable[dict]]
DEFAULT_WORKERS = 2
DEFAULT_QUEUE_SIZE = 8
SETTLE_SECONDS = 5.0


class QueueFull(Exception):
	pass


def validate_capacity(workers: int, queue_size: int):
	if type(workers) is not int or workers < 1 or type(queue_size) is not int or queue_size < 0:
		raise ValueError('workers must be a positive integer and queue_size a non-negative integer')


class Runs:
	def __init__(
		self, store: Conversations, drive: Driver, *, workers: int = DEFAULT_WORKERS, queue_size: int = DEFAULT_QUEUE_SIZE
	):
		validate_capacity(workers, queue_size)
		self.store = store
		self.drive = drive
		self.workers = workers
		self.queue_size = queue_size
		self.waiting: dict[str, tuple[str, asyncio.Event]] = {}
		self.active: dict[str, str] = {}
		self.closing = False
		self.jobs: dict[str, asyncio.Task] = {}
		self.changed = asyncio.Event()

	def _notify(self):
		self.changed.set()
		self.changed = asyncio.Event()

	def _available(self, owner: str) -> bool:
		return len(self.active) < self.workers and owner not in self.active.values()

	def _dispatch(self):
		# Oldest eligible first. One browser credential can occupy at most one active worker.
		for run_id, (owner, ready) in list(self.waiting.items()):
			if self.closing or len(self.active) == self.workers:
				break
			if self._available(owner):
				del self.waiting[run_id]
				self.active[run_id] = owner
				ready.set()
		self._notify()

	def _released(self, run_id: str):
		# A done callback also handles cancellation before the first await. Keep the slot through browser cleanup.
		self.jobs.pop(run_id, None)
		self.waiting.pop(run_id, None)
		self.active.pop(run_id, None)
		self._dispatch()

	def position(self, run_id: str) -> int | None:
		if run_id in self.waiting:
			return list(self.waiting).index(run_id) + 1
		return None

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
	) -> Receipt:
		def admit(replaced: str | None):
			if self.closing or (
				not self._available(owner) and replaced not in self.waiting and len(self.waiting) >= self.queue_size
			):
				raise QueueFull

		receipt = self.store.submit(owner, message_id, parent_id, task, max_steps, notices=notices, retry=retry, admit=admit)
		if not receipt.created:
			return receipt
		if receipt.replaced_run:
			self._cancel(receipt.replaced_run)
		ready = asyncio.Event()
		self.waiting[receipt.run_id] = (owner, ready)
		job = asyncio.create_task(self._execute(owner, receipt, task, max_steps, language, ready))
		self.jobs[receipt.run_id] = job
		job.add_done_callback(lambda _: self._released(receipt.run_id))
		self._dispatch()
		return receipt

	async def _execute(self, owner: str, receipt: Receipt, task: str, max_steps: int, language: Language, ready: asyncio.Event):
		run_id = receipt.run_id
		seq = 0
		images = None

		def on_step(update: Update):
			nonlocal seq
			if self.jobs.get(run_id) is None or self.jobs[run_id].cancelling():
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
			await ready.wait()
			self.store.start(run_id)
			self._notify()
			question = self.store.question(owner, receipt, task, language)
			try:
				result = await self.drive(question, max_steps, on_step)
			finally:
				if question.answer_images:
					images = question.answer_images.take_selected()
		except asyncio.CancelledError:
			result = {'type': 'interrupted'}
		except Exception as error:
			logging.getLogger('runs').error('Run %s failed (%s)', run_id, type(error).__name__)
			result = {'type': 'error', 'message': 'The browser agent could not complete this request.'}
		self.store.finish(run_id, result, images)
		self._notify()

	def _cancel(self, run_id: str):
		self.waiting.pop(run_id, None)
		job = self.jobs.get(run_id)
		if job and not job.cancelling():
			job.cancel()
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
		jobs = [job for run_id in run_ids if (job := self.jobs.get(run_id))]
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
				yield json.dumps(self.store.chat_result(run_id, run['result']), ensure_ascii=False) + '\n'
				return
			await changed.wait()

	async def close(self):
		self.closing = True
		jobs = list(self.jobs.items())
		for run_id, _ in jobs:
			self.store.finish(run_id, {'type': 'interrupted'})
			self._cancel(run_id)
		await asyncio.gather(*(job for _, job in jobs), return_exceptions=True)
		self.store.close()
