"""The server's side of the reading log that the browser agent's Python writes."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING

from reader_events import JOURNAL, MAX_EVENTS, MAX_LINE

if TYPE_CHECKING:
	from app.research.memory.notes import ResearchMemory, SourceRead

	from .answer_images import AnswerImages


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
		from app.research.memory.notes import SourceRead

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
