"""Run-local reader metadata. The Python worker writes structured events, never page bodies or console output."""

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
	from answer_images import AnswerImages
	from research_memory import ResearchMemory, SourceRead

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


class ReaderLog:
	"""Merge worker events and server-side vision results on the run's event loop."""

	def __init__(
		self,
		workspace: Path,
		memory: 'ResearchMemory',
		save: Callable[['SourceRead'], None],
		images: 'AnswerImages | None' = None,
	):
		self.memory, self.save = memory, save
		self.images = images
		self._documents: set[str] = set()
		path = workspace / '.browser-use' / JOURNAL
		path.parent.mkdir(parents=True, exist_ok=True)
		self.stream = path.open('x+b')
		self.remaining = MAX_EVENTS

	def _record(self, data: dict) -> int | None:
		from research_memory import SourceRead

		# Treat worker data as untrusted. Only the server can assign IDs or record a finding.
		try:
			check = data.get('check_id')
			if type(check) is not int or not 1 <= check <= len(self.memory.checks):
				data['check_id'] = 1 if len(self.memory.checks) == 1 else None
			event = SourceRead.model_validate({**data, 'id': len(self.memory.reads) + 1})
		except ValueError:
			return None
		self.memory.save_read(event, self.save)
		if event.kind == 'document' and event.outcome in ('read', 'partial') and event.source_url:
			self._documents.add(str(event.source_url))
		return event.id

	def drain(self) -> None:
		if self.stream.closed:
			return
		while self.remaining > 0:
			pos = self.stream.tell()
			line = self.stream.readline(MAX_LINE + 1)
			if not line:
				break
			if len(line) > MAX_LINE:
				self.remaining = 0
				break
			if not line.endswith(b'\n'):
				self.stream.seek(pos)
				break
			self.remaining -= 1
			try:
				data = json.loads(line)
			except (ValueError, RecursionError):
				continue
			if not isinstance(data, dict):
				continue
			if data.get('kind') in ('page', 'document'):
				self._record(data)
			elif self.images and data.get('kind') == 'visual':
				# An export is a file handoff, never a source read, a finding or a new ID.
				from pydantic import HttpUrl

				url, digest = data.get('source_url'), data.get('detail')
				if isinstance(url, str) and isinstance(digest, str):
					try:
						source = str(HttpUrl(url))
					except ValueError:
						continue
					if source in self._documents:
						self.images.exported(source, digest)

	def image(
		self, check_id: int | None, url: str, label: str, outcome: str, detail: str, limitation: str | None = None
	) -> int | None:
		self.drain()
		return self._record(
			dict(
				kind='image',
				check_id=check_id,
				source_url=url,
				title=label,
				outcome=outcome,
				detail=detail,
				limitation=limitation,
			)
		)

	def close(self) -> None:
		try:
			self.drain()
		finally:
			self.stream.close()
