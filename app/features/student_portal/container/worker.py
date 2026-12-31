"""Private browser worker. The parent sends operation names, report IDs, and what the student chose or typed for a form."""

import asyncio
import json
import sys

from .boundary import NAVIGATION, valid_action, valid_room
from .catalog import REPORTS

STEP = ('cursor', 'choice', 'option', 'text', 'filling', 'lookup')
# A command is one line. The longest text for a form takes up to twelve bytes for each of its letters.
LINE_BYTES = 2**16


def usual_window():
	if sys.argv[1:] == ['--live']:
		from .live import UniversityPortal

		return UniversityPortal()
	from app.features.student_portal.demo.simulation import FictionalPortal

	return FictionalPortal()


async def run(window=None):
	window = window or usual_window()
	try:
		while line := await asyncio.to_thread(sys.stdin.buffer.readline, LINE_BYTES):
			try:
				command = json.loads(line)
				op = command['op']
				if op not in ('valid', 'sent', 'fit'):
					await window.stop_paper()
					window.acting = True
				if op == 'open' and not window.page:
					await window.open()
					reply = {'state': 'waiting'}
				elif window.ended or (window.page and window.page.is_closed()):
					reply = {'state': window.failure or 'unconfirmed'}
				elif op in ('verify', 'recheck'):
					reply = {'state': 'verified' if await window.verify(refresh=op == 'recheck') else 'waiting'}
				elif op == 'valid':
					reply = {'state': await window.probe()}
				elif op in NAVIGATION and valid_action(op, command['report'], *(step := [command.get(name) for name in STEP])):
					reply = await window.navigate(op, command['report'], *step)
				elif op == 'assist' and command['report'] in REPORTS:
					reply = await window.assist(command['report'])
				elif op in ('present', 'show') and command['report'] in REPORTS:
					reply = await getattr(window, op)(command['report'])
				elif op == 'sent':
					reply = {'state': 'unsent' if window.presenting and not window.sent else 'sent'}
				elif op == 'hide':
					reply = await window.hide()
				elif op == 'paper' and command['report'] in REPORTS:
					held = command['report'] == window.current_report and await window.has_paper()
					reply = {'state': 'paper' if held else 'manual'}
				elif op == 'fit' and valid_room(room := command.get('room')):
					await window.fit(*room)
					reply = {'state': 'fitted'}
				elif op in ('visit', 'read') and command['report'] in REPORTS:
					reply = await window.read(command['report'], navigate=op == 'visit')
				else:
					break
				if window.failure:
					reply = {'state': window.failure}
			except Exception:
				# Driver exceptions can contain sign-in URLs. Never return or log them.
				reply = {'state': 'browser_error'}
			window.acting = False
			sys.stdout.buffer.write(json.dumps(reply, ensure_ascii=False).encode('utf-8') + b'\n')
			sys.stdout.buffer.flush()
	finally:
		await window.close()


if __name__ == '__main__':
	asyncio.run(run())
