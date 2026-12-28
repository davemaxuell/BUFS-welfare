"""python -m scripts.research_inspector [--port 7862] [--chat http://127.0.0.1:7861] [--root DIR ...]"""

import argparse
from pathlib import Path

import uvicorn

from .app import DEFAULT_CHAT, DEFAULT_ROOTS, build_app


def main() -> None:
	parser = argparse.ArgumentParser(description='Developer inspector for BUFS Student Assistant research runs.')
	parser.add_argument('--port', type=int, default=7862)
	parser.add_argument('--chat', default=DEFAULT_CHAT, help='The chat server to read live runs from (loopback only).')
	parser.add_argument(
		'--root', type=Path, action='append', help='A folder of evaluation JSON files. Repeatable. Replaces the defaults.'
	)
	args = parser.parse_args()
	app = build_app(chat=args.chat, roots=args.root or DEFAULT_ROOTS)
	print(f'Research inspector: open http://127.0.0.1:{args.port} in the browser you use for the assistant.', flush=True)
	uvicorn.run(app, host='127.0.0.1', port=args.port, access_log=False, log_level='warning')


if __name__ == '__main__':
	main()
