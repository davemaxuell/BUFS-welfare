"""Who works now and who waits, for jobs that need more than this computer has to give to everybody at once."""

import asyncio
from collections.abc import Callable, Coroutine


class QueueFull(Exception):
	pass


def validate_capacity(workers: int, queue_size: int):
	if type(workers) is not int or workers < 1 or type(queue_size) is not int or queue_size < 0:
		raise ValueError('workers must be a positive integer and queue_size a non-negative integer')


class Queue:
	"""Every job has a key and an owner. `on_change` is called when a job starts, ends or moves up."""

	def __init__(self, workers: int, size: int, on_change: Callable[[], None]):
		validate_capacity(workers, size)
		self.workers = workers
		self.size = size
		self.on_change = on_change
		self.waiting: dict[str, tuple[str, asyncio.Event]] = {}
		self.active: dict[str, str] = {}
		self.jobs: dict[str, asyncio.Task] = {}
		self.closing = False

	def _available(self, owner: str) -> bool:
		return len(self.active) < self.workers and owner not in self.active.values()

	def _dispatch(self):
		# Oldest eligible first. One owner can occupy at most one active worker.
		for key, (owner, ready) in list(self.waiting.items()):
			if self.closing or len(self.active) == self.workers:
				break
			if self._available(owner):
				del self.waiting[key]
				self.active[key] = owner
				ready.set()
		self.on_change()

	def _released(self, key: str):
		# A done callback also handles cancellation before the first await. Keep the slot through the job's own cleanup.
		self.jobs.pop(key, None)
		self.waiting.pop(key, None)
		self.active.pop(key, None)
		self._dispatch()

	def position(self, key: str) -> int | None:
		if key in self.waiting:
			return list(self.waiting).index(key) + 1
		return None

	def admit(self, owner: str, replaced: str | None):
		"""Raise QueueFull if a job of this owner has no place now. It may take the place of a waiting job that it replaces."""
		if self.closing or (not self._available(owner) and replaced not in self.waiting and len(self.waiting) >= self.size):
			raise QueueFull

	def put(self, key: str, owner: str, job: Callable[[asyncio.Event], Coroutine]):
		"""The job waits for the event before it works, so that cancelling a waiting job runs its cleanup too."""
		ready = asyncio.Event()
		self.waiting[key] = (owner, ready)
		task = self.jobs[key] = asyncio.create_task(job(ready))
		task.add_done_callback(lambda _: self._released(key))
		self._dispatch()

	def cancel(self, key: str):
		self.waiting.pop(key, None)
		if self.working(key):
			self.jobs[key].cancel()
		self.on_change()

	def working(self, key: str) -> bool:
		"""False once the job has ended or was told to stop."""
		task = self.jobs.get(key)
		return task is not None and not task.cancelling()
