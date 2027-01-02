"""A background job of the server in a test, between its start and its stop."""

import asyncio
import contextlib


async def run_until(ready, job):
	"""Runs `job`, which never ends by itself, until `ready()` holds."""
	task = asyncio.create_task(job)
	try:
		async with asyncio.timeout(10):
			while True:
				# Windows lets nobody read a file at the moment in which it is replaced.
				with contextlib.suppress(PermissionError):
					if ready():
						return
				ended, _ = await asyncio.wait({task}, timeout=0.005)
				assert not ended, f'the job has ended: {task.exception()!r}'
	finally:
		task.cancel()
		await asyncio.gather(task, return_exceptions=True)
