"""python -m app.features.notices [keep] [--now]

	(no command)   one tick: what is due. Prints the report and the lineup (shown first, then the ones standing by).
	--now          one tick with every board and kept notice due now.
	keep           tick every 10 minutes until stopped: a worker process.

Logging at INFO to stderr in the format 'HH:MM notices: message'; httpx at WARNING.
"""

import argparse
import asyncio
import logging
import sys
from datetime import datetime

from app.core.clock import KST

from ._keeper import keep, tick
from ._sources import BY_ID
from ._state import HOME, StateUnreadable, load


def main() -> int:
	parser = argparse.ArgumentParser(
		prog='python -m app.features.notices', description=__doc__, formatter_class=argparse.RawTextHelpFormatter
	)
	parser.add_argument('command', nargs='?', choices=['keep'])
	parser.add_argument('--now', action='store_true')
	args = parser.parse_args()
	logging.basicConfig(level=logging.INFO, format='%(asctime)s notices: %(message)s', datefmt='%H:%M')
	logging.getLogger('httpx').setLevel(logging.WARNING)
	try:
		if args.command == 'keep':
			asyncio.run(keep())
			return 0
		report = asyncio.run(tick(force=args.now))
		state = load(HOME)
	except StateUnreadable as e:
		print(e, file=sys.stderr)
		return 1
	except KeyboardInterrupt:
		return 130
	print(report.model_dump_json())
	shown, standby = state.panel(datetime.now(KST).date(), BY_ID)
	for rank, pick in enumerate([*shown, *standby], 1):
		mark = '  ' if rank <= len(shown) else '· '
		board = BY_ID[pick.post.board].label.ko
		deadline = f' ~{pick.digest.deadline} {pick.digest.closes_at or ""}'.rstrip() if pick.digest.deadline else ''
		print(f'{mark}{rank:>2}. [{board}] {pick.digest.importance}/10 {pick.post.title}{deadline}')
	return 0


if __name__ == '__main__':
	sys.exit(main())
