"""How the server reaches e-Class as the student, in a container of its own or through their own Chrome.

Only checked facts come out of a container, never a login, a page or an address.
"""

import contextlib
from collections.abc import Awaitable, Iterator, Sequence
from datetime import datetime, timezone
from typing import Protocol

from pydantic import BaseModel, ValidationError

from app.core.browser.bridge import Container, Direct
from app.core.browser.container.reads import SignedOut, Unreadable
from app.core.browser.own_chrome import REPLY_CHARS, OwnChrome
from app.features.eclass.container.inside import Inside
from app.features.eclass.container.shapes import Details, Download, Lines, Posts, Snapshot
from app.features.eclass.container.site import Answer, following, unguarded
from app.tools.public_sites import sources

# An open sign-in ends for these reasons only. The card explains each of them.
FATAL = ('unconfirmed', 'signed_out', 'browser_error')
PLAIN = {'open': ('waiting',), 'verify': ('waiting', 'verified'), 'recheck': ('waiting', 'verified')}
# What each read answers with.
SHAPES: dict[str, type[BaseModel]] = {
	'overview': Snapshot,
	'details': Details,
	'inbox': Posts,
	'thread': Posts,
	'replies': Posts,
	'page': Posts,
	'file': Download,
	'hide': Lines,
}
# Characters in one command to hide a name. Its line stays well below what the worker reads, however it is written.
HIDE_AT_ONCE = 200_000


class EclassBrowser(Protocol):
	"""None from a read means that e-Class did not answer this time. The sign-in still holds."""

	failure: str

	async def open(self): ...

	async def verify(self, *, refresh: bool = False) -> bool: ...

	async def overview(self) -> Snapshot | None: ...

	async def details(self, course: int) -> Details | None: ...

	async def inbox(self, page: int) -> Posts | None: ...

	async def thread(self, number: int) -> Posts | None: ...

	async def replies(self, course: int, topic: int) -> Posts | None: ...

	async def page(self, course: int, number: int) -> Posts | None: ...

	async def file(self, number: int) -> bytes | None: ...

	async def hide(self, lines: Sequence[str]) -> list[str] | None: ...

	async def public(self, url: str) -> bytes:
		"""An address of the school that needs no sign-in. Raises sources.SourceError."""

	async def close(self): ...


def _batches(lines: Sequence[str]) -> Iterator[list[str]]:
	held, size = [], 0
	for line in lines:
		if held and size + len(line) > HIDE_AT_ONCE:
			yield held
			held, size = [], 0
		held.append(line)
		# An empty line takes room too.
		size += len(line) + 4
	if held:
		yield held


class LiveEclass(Container):
	"""A disposable container as for the other cards, with the e-Class reader inside."""

	image = 'bufs-eclass:4'
	# One line holds the largest file as text, or every class with a few hundred lessons and the full text of the notices.
	reply_bytes = 2**25
	# A command that runs out of time closes the container. So each is longer than the slowest reading that still ends by
	# itself.
	seconds = {'overview': 120, 'details': 75, 'inbox': 75, 'thread': 60, 'replies': 60, 'page': 60, 'file': 90, 'hide': 45}

	def checked(self, op: str, reply, key: str = '', filling: bool = False) -> dict:
		if isinstance(reply, dict):
			state = reply.get('state')
			if reply.keys() == {'state'} and (state in FATAL or state in PLAIN.get(op, ('unread',))):
				return {'state': state}
			if op == state and op in SHAPES and reply.keys() == {'state', 'found'}:
				with contextlib.suppress(ValidationError):
					return {'state': state, 'found': SHAPES[op].model_validate(reply['found'])}
		return {'state': 'expired'}

	async def _found(self, op: str, **params):
		return (await self._command(op, **params)).get('found')

	async def overview(self) -> Snapshot | None:
		snapshot = await self._found('overview')
		# The clock of a container can be off after the computer has slept, so the time of a reading is the server's.
		return snapshot and snapshot.model_copy(update={'taken': datetime.now(timezone.utc)})

	async def details(self, course: int) -> Details | None:
		found = await self._found('details', course=course)
		return found if found and found.course == course else None

	async def inbox(self, page: int) -> Posts | None:
		return await self._found('inbox', page=page)

	async def thread(self, number: int) -> Posts | None:
		return await self._found('thread', number=number)

	async def replies(self, course: int, topic: int) -> Posts | None:
		return await self._found('replies', course=course, topic=topic)

	async def page(self, course: int, number: int) -> Posts | None:
		return await self._found('page', course=course, number=number)

	async def file(self, number: int) -> bytes | None:
		found = await self._found('file', number=number)
		return None if found is None else found.data

	async def hide(self, lines: Sequence[str]) -> list[str] | None:
		hidden: list[str] = []
		for batch in _batches(lines):
			found = await self._found('hide', lines=batch)
			# A missing line would put the rest beside the wrong ones.
			if found is None or len(found.lines) != len(batch):
				return None
			hidden += found.lines
		return hidden

	async def public(self, url: str) -> bytes:
		return await sources.public_bytes(url)


class Reads(Direct):
	"""Every read of the card, made by the server itself. A subclass says where the answers come from."""

	site: Inside

	async def overview(self) -> Snapshot | None:
		return await self.found(self.site.overview())

	async def details(self, course: int) -> Details | None:
		return await self.found(self.site.details(course))

	async def inbox(self, page: int) -> Posts | None:
		return await self.found(self.site.inbox(page))

	async def thread(self, number: int) -> Posts | None:
		return await self.found(self.site.thread(number))

	async def replies(self, course: int, topic: int) -> Posts | None:
		return await self.found(self.site.replies(course, topic))

	async def page(self, course: int, number: int) -> Posts | None:
		return await self.found(self.site.page(course, number))

	async def file(self, number: int) -> bytes | None:
		found = await self.found(self.site.file(number))
		return None if found is None else found.data

	async def hide(self, lines: Sequence[str]) -> list[str] | None:
		return self.site.hidden(lines)


class OwnChromeEclass(OwnChrome, Reads):
	"""e-Class as the student sees it in their own Chrome."""

	def __init__(self):
		super().__init__()
		self.site = Inside(self._get, self._fetch)

	async def signed_in(self) -> bool:
		return await self.site.signed_in()

	async def found[T](self, read: Awaitable[T]) -> T | None:
		"""The sign-in belongs to this Chrome and not to the visit, so another student can sign in there while the card is open.
		Only the name of the first one is hidden. What was read of anybody else is dropped here, and the visit ends."""

		async def theirs() -> T:
			result = await read
			try:
				same = await self.site.signed_in()
			except OSError:
				raise Unreadable from None
			if not same:
				raise SignedOut
			return result

		return await super().found(theirs())

	async def _get(self, path: str) -> Answer:
		status, body, link = await self.read(path)
		return Answer(status, unguarded(body), following(link))

	async def _fetch(self, path: str) -> tuple[int, bytes]:
		return (await self.read(path, REPLY_CHARS))[:2]

	async def public(self, url: str) -> bytes:
		return await sources.public_bytes(url)


class DemoEclass(Reads):
	"""A fictional student for trying the card without a container, an account or the network."""

	live = False

	def __init__(self):
		from . import demo

		self.site = Inside(demo.get, demo.fetch)
		self._public = demo.public

	async def open(self):
		pass

	async def verify(self, *, refresh: bool = False) -> bool:
		return await self.site.signed_in()

	async def public(self, url: str) -> bytes:
		return await self._public(url)

	async def close(self):
		pass
