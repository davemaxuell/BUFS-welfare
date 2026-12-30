"""One run of the research for every accepted question. HTTP clients observe runs and may reconnect independently."""

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from functools import partial

from app.core.queue import Queue
from app.core.spending import UNKNOWN_USD, NothingNew, Spending
from app.research.agents.goals import Goal
from app.research.agents.scope_replies import is_misuse
from app.research.events import Progress, Update
from app.research.limits import UsageUpdate
from app.research.memory.notes import ResearchBatch, SearchAttempt, SourceRead
from app.research.question import Language, Question

from .conversations import Conversations, NotFound, Receipt

Driver = Callable[[Question, int, Progress], Awaitable[dict]]
DEFAULT_WORKERS = 2
DEFAULT_QUEUE_SIZE = 8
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

	def _notify(self):
		self.changed.set()
		self.changed = asyncio.Event()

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
		public_only: bool = False,
		can_count: bool = True,
	) -> Receipt:
		"""`can_count` says whether a refusal of this question can bring the student closer to a block."""

		def admit(replaced: str | None):
			self.spending.may_ask(owner)
			self.queue.admit(owner, replaced)

		receipt = self.store.submit(
			owner, message_id, parent_id, task, max_steps, notices=notices, retry=retry, public_only=public_only, admit=admit
		)
		if not receipt.created:
			return receipt
		self.spending.add(owner, UNKNOWN_USD)
		if receipt.replaced_run:
			self.queue.cancel(receipt.replaced_run)
		self.queue.put(receipt.run_id, owner, partial(self._execute, owner, receipt, task, max_steps, language, can_count))
		return receipt

	async def _execute(
		self, owner: str, receipt: Receipt, task: str, max_steps: int, language: Language, can_count: bool, ready: asyncio.Event
	):
		run_id = receipt.run_id
		seq = 0
		images = None

		def on_step(update: Update):
			nonlocal seq
			if not self.queue.working(run_id):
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
			question = self.store.question(owner, receipt, task, language)
			try:
				with self.spending.by(owner):
					result = await self.drive(question, max_steps, on_step)
			finally:
				if question.answer_images:
					images = question.answer_images.take_selected()
			if can_count and is_misuse(result.get('decision'), result.get('reason')):
				sent_at = self.store.run(owner, run_id)['created_at']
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
			self.queue.cancel(run_id)

	async def delete(self, owner: str, conversation_id: str):
		"""Remove a whole conversation, stopping any run of it that is still queued or working.

		The rows go before the first await, so no follow-up can slip in between, and a job's late writes find no run to attach to."""
		await self._stop_all(self.store.delete(owner, conversation_id))

	async def delete_all(self, owner: str):
		"""Remove every conversation of this owner, the same way."""
		await self._stop_all(self.store.delete_all(owner))

	async def _stop_all(self, run_ids: list[str]):
		jobs = [job for run_id in run_ids if (job := self.queue.jobs.get(run_id))]
		for run_id in run_ids:
			self.queue.cancel(run_id)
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
			position = self.queue.position(run_id)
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
				self.delivered(owner, result)
				yield json.dumps(result, ensure_ascii=False) + '\n'
				return
			await changed.wait()

	def delivered(self, owner: str, result: dict):
		"""This answer goes to a page of the student now. If it has a warning, only what they send from now on can be the next
		refusal."""
		if 'refusals' in result:
			self.spending.misuse.warned(owner, result['refusals'])

	async def close(self):
		self.queue.closing = True
		jobs = list(self.queue.jobs.items())
		for run_id, _ in jobs:
			self.store.finish(run_id, {'type': 'interrupted'})
			self.queue.cancel(run_id)
		await asyncio.gather(*(job for _, job in jobs), return_exceptions=True)
