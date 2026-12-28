"""A file that a public portal page links to, read as one more page of the portal.

It is downloaded without the student's sign-in. So nothing is read here that is not open to everyone.
"""

import asyncio
import re
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from itertools import groupby
from urllib.parse import quote
from uuid import uuid4

from app.core.personal_data import LINE_CHARS
from app.features.student_portal.container.view import (
	BACK,
	FIND,
	FIND_IN_FILE,
	GO_BACK,
	GOTO,
	MORE,
	NEAREST_PAGE,
	NO_SUCH_PAGE,
	NOT_FOUND,
	PART_CHARS,
	PART_LINES,
	PORTAL,
	READ_ON,
	SEE_ALL,
	WHOLE,
	matching,
)
from app.tools.document_lines import IN_PICTURE, NAMING, Text, read_lines
from app.tools.public_sites.sources import Library, SourceError

KEPT_FILES = 24
KEPT_SECONDS = 6 * 3600

ROOM = PART_LINES - NAMING - 1


class Shelf:
	"""Files that were read lately. They are the same for everyone, and a long one takes a while to read."""

	def __init__(self, library=Library):
		self.library = library
		self.kept: OrderedDict[str, tuple[float, asyncio.Task[Text]]] = OrderedDict()

	async def read(self, address: str) -> Text:
		"""The text of one file on the portal, or SourceError when it cannot be opened without a sign-in or read.

		Whoever asks for the same file shares one reading. It goes on when they stop waiting, so the next question finds it.
		"""
		since, reading = self.kept.get(address, (0, None))
		if not reading or time.monotonic() - since > KEPT_SECONDS or (reading.done() and reading.exception()):
			reading = asyncio.create_task(self._load(address))
			# Nobody may be left to hear about a failure.
			reading.add_done_callback(lambda task: task.cancelled() or task.exception())
			self.kept[address] = time.monotonic(), reading
		self.kept.move_to_end(address)
		while len(self.kept) > KEPT_FILES:
			self.kept.popitem(last=False)
		return await asyncio.shield(reading)

	async def _load(self, address: str) -> Text:
		documents = await self.library().read_file(PORTAL + quote(address), address.rsplit('/', 1)[-1])
		text = await asyncio.to_thread(read_lines, documents[0])
		if all(line.text.startswith('# ') or line.text == IN_PICTURE for line in text.lines):
			raise SourceError('unreadable', 'the file has no text')
		return text


SHELF = Shelf()


@dataclass(repr=False)
class OpenFile:
	"""One file laid over the page that links to it. The page itself stays open below and is not touched."""

	text: Text
	# The page it was opened from, as the explorer knows it.
	page: str
	entry: int
	turn: int
	part: int = 0
	words: str = ''
	notices: list[str] = field(default_factory=list)

	def parts(self) -> list[list[int]]:
		"""The lines of each part, by number. A page starts a new part when it does not fit whole."""
		lines = self.text.lines
		wanted = range(len(lines))
		if self.words:
			hits = matching([line.text for line in lines], self.words)
			wanted = sorted({*hits, *(n for hit in hits for n in lines[hit].above)})
		found, now, size = [], [], 0
		for _, group in groupby(wanted, key=lambda n: lines[n].page):
			group = list(group)
			length = sum(len(lines[n].text) for n in group)
			if now and (len(now) + len(group) > ROOM or size + length > PART_CHARS):
				found.append(now)
				now, size = [], 0
			for n in group:
				if now and (len(now) >= ROOM or size + len(lines[n].text) > PART_CHARS):
					found.append(now)
					now = list(lines[n].above)
					size = sum(len(lines[i].text) for i in now)
				now.append(n)
				size += len(lines[n].text)
		return [*found, now]

	def use(self, kind: str, text: str | None) -> None:
		"""Move within the file."""
		if kind == MORE:
			self.part += 1
		elif kind == WHOLE:
			self.words, self.part = '', 0
		elif kind == FIND:
			before = self.words
			self.words, self.part = text or '', 0
			if not any(self.parts()):
				self.words = before
				self.notices.append(NOT_FOUND)
		elif kind == GOTO:
			number = int(text) if re.fullmatch(r'\d{1,4}', text or '') else 0
			if not 1 <= number <= (self.text.pages or 0):
				self.notices.append(NO_SUCH_PAGE)
				return
			self.words = ''
			# A table that began earlier is kept whole on its first page.
			nearest = max((line.page for line in self.text.lines if line.page and line.page <= number), default=None)
			shown = nearest or min(line.page for line in self.text.lines if line.page)
			self.part = next(i for i, part in enumerate(self.parts()) if any(self.text.lines[n].page == shown for n in part))
			if shown != number:
				self.notices.append(NEAREST_PAGE)

	def view(self) -> dict:
		"""The part that is open now, in the same form as any page of the portal."""
		parts = self.parts()
		self.part = min(self.part, len(parts) - 1)
		lines = [self.text.lines[n].text for n in parts[self.part]]
		pages, total = self.text.pages, self.text.total
		offered = {
			MORE: self.part + 1 < len(parts) and READ_ON,
			FIND: (self.words or len(parts) > 1) and FIND_IN_FILE,
			WHOLE: self.words and SEE_ALL,
			GOTO: pages and pages > 1 and f'파일의 쪽 번호로 이동 (1-{pages})',
			BACK: GO_BACK,
		}
		notices, self.notices = self.notices, []
		if pages and total and total > pages and self.part == 0:
			notices.append(f'이 파일은 {total}쪽 중 {pages}쪽까지만 읽었어요.')
		if self.text.limits and self.part == 0:
			notices.append(f'파일을 읽은 프로그램의 메모: {" ".join(self.text.limits)}'[:LINE_CHARS])
		return {
			'state': 'page',
			'cursor': uuid4().hex,
			'page': self.page,
			'inner': False,
			'entry': self.entry,
			'turn': self.turn,
			'lines': [line[:LINE_CHARS] for line in lines],
			'born': [-1] * len(lines),
			'controls': [{'kind': kind, 'label': label, 'usable': True} for kind, label in offered.items() if label],
			'part': [self.part + 1, len(parts)],
			'sought': self.words,
			'notices': notices,
		}
