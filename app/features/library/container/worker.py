"""Private library worker. The parent sends operation names, and the day for the study rooms."""

import asyncio
import json
import sys
from datetime import date

from .site import SignedOut, Unreadable
from .window import SignIn


async def run():
	window = SignIn()
	try:
		while line := await asyncio.to_thread(sys.stdin.buffer.readline, 2048):
			try:
				command = json.loads(line)
				op = command['op']
				if op == 'open' and not window.driver:
					await window.open()
					reply = {'state': 'waiting'}
				elif op in ('verify', 'recheck'):
					reply = {'state': 'verified' if await window.verify(refresh=op == 'recheck') else 'waiting'}
				elif op == 'shelf' and window.site:
					shelf = await window.site.shelf()
					reply = {'state': 'shelf', 'shelf': shelf.model_dump(mode='json')}
				elif op == 'rooms' and window.site:
					rooms = await window.site.rooms(date.fromisoformat(command['day']))
					reply = {'state': 'rooms', 'rooms': rooms.model_dump(mode='json')}
				else:
					break
				if window.failure:
					reply = {'state': window.failure}
			except Unreadable:
				reply = {'state': 'unread'}
			except SignedOut:
				reply = {'state': 'signed_out'}
			except Exception:
				# Driver exceptions can contain addresses and headers. Never return or log them.
				reply = {'state': window.failure or 'browser_error'}
			sys.stdout.buffer.write(json.dumps(reply, ensure_ascii=False).encode('utf-8') + b'\n')
			sys.stdout.buffer.flush()
	finally:
		await window.close()


if __name__ == '__main__':
	asyncio.run(run())
