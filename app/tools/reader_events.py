"""Run-local reader metadata. The Python worker writes structured events, never page bodies or console output."""

import json
import os
from pathlib import Path
from urllib.parse import urlsplit

JOURNAL = 'bufs-reads.jsonl'
MAX_LINE = 16_384
MAX_EVENTS = 500


def in_worker() -> bool:
	return os.environ.get('BU_MODEL_CODE') == '1'


def worker_event(
	kind: str,
	check_id: int | None,
	url: str,
	title: str,
	outcome: str,
	detail: str,
	*,
	limitation: str | None = None,
	panel_count: int | None = None,
) -> None:
	"""Opt in only in a worker launched with an existing journal. Never interrupt a read for telemetry."""
	if not in_worker():
		return
	try:
		# BU_STATE_DIR is absolute, even if a Python cell has changed the working directory.
		path = Path(os.environ.get('BU_STATE_DIR', '.browser-use')) / JOURNAL
		if not path.is_file() or path.stat().st_size >= MAX_EVENTS * MAX_LINE:
			return
		parts = urlsplit(url)
		source = url if parts.scheme in ('https', 'http') and not (parts.username or parts.password) else None
		event = dict(
			kind=kind,
			check_id=check_id,
			source_url=source,
			title=' '.join(title.split())[:200] or None,
			outcome=outcome,
			detail=detail[:240],
			limitation=limitation,
		)
		if panel_count:
			event['panel_count'] = panel_count
		line = json.dumps(event, ensure_ascii=False).encode('utf-8') + b'\n'
		if len(line) <= MAX_LINE:
			with path.open('ab') as stream:
				stream.write(line)
	except (ValueError, TypeError, OSError):
		pass
