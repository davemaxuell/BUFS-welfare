"""Private e-Class worker. The parent sends operation names, numbers and the lines to hide a name in."""

import asyncio
import json
import sys

from app.core.browser.container.reads import SignedOut, Unreadable

from .shapes import Lines
from .window import SignIn


async def hide(site, command: dict) -> Lines:
	return Lines(lines=tuple(site.hidden(command['lines'])))


# What can be read after the sign-in. Each answers with a checked shape.
READS = {
	'overview': lambda site, command: site.overview(),
	'details': lambda site, command: site.details(command['course']),
	'inbox': lambda site, command: site.inbox(command['page']),
	'thread': lambda site, command: site.thread(command['number']),
	'replies': lambda site, command: site.replies(command['course'], command['topic']),
	'page': lambda site, command: site.page(command['course'], command['number']),
	'file': lambda site, command: site.file(command['number']),
	'hide': hide,
}
# A command to hide a name carries whole texts.
LINE_BYTES = 2**22


async def run():
	window = SignIn()
	try:
		while line := await asyncio.to_thread(sys.stdin.buffer.readline, LINE_BYTES):
			try:
				command = json.loads(line)
				op = command['op']
				if op == 'open' and not window.driver:
					await window.open()
					reply = {'state': 'waiting'}
				elif op in ('verify', 'recheck'):
					reply = {'state': 'verified' if await window.verify(refresh=op == 'recheck') else 'waiting'}
				elif op in READS and window.site:
					found = await READS[op](window.site, command)
					reply = {'state': op, 'found': found.model_dump(mode='json')}
				else:
					break
				if window.failure:
					reply = {'state': window.failure}
			except Unreadable:
				reply = {'state': 'unread'}
			except SignedOut:
				reply = {'state': 'signed_out'}
			except Exception:
				# Driver exceptions can contain sign-in addresses. Never return or log them.
				reply = {'state': window.failure or 'browser_error'}
			sys.stdout.buffer.write(json.dumps(reply, ensure_ascii=False).encode('utf-8') + b'\n')
			sys.stdout.buffer.flush()
	finally:
		await window.close()


if __name__ == '__main__':
	asyncio.run(run())
