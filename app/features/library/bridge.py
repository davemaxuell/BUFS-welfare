"""How the server reaches the library as the student, in a container of its own or through their own Chrome.

Only checked facts come out of a container, never a login, a page or an address.
"""

import contextlib
import json
from datetime import date, datetime, timezone
from typing import Protocol

from pydantic import ValidationError

from app.core.browser.bridge import Container
from app.core.browser.container.reads import SignedOut
from app.core.browser.own_chrome import OwnChrome
from app.features.library.container.shapes import Rooms, Shelf
from app.features.library.container.site import Site

# An open sign-in ends for these reasons only. The card explains each of them.
FATAL = ('unconfirmed', 'unfinished', 'signed_out', 'browser_error')
PLAIN = {
	'open': ('waiting',),
	'verify': ('waiting', 'verified'),
	'recheck': ('waiting', 'verified'),
	'shelf': ('unread',),
	'rooms': ('unread',),
}
FACTS = {'shelf': Shelf, 'rooms': Rooms}


class LibraryBrowser(Protocol):
	failure: str

	async def open(self): ...

	async def verify(self, *, refresh: bool = False) -> bool: ...

	async def shelf(self) -> Shelf | None:
		"""None means that the library did not answer this time. The sign-in still holds."""

	async def rooms(self, day: date) -> Rooms | None: ...

	async def close(self): ...


def _timed(reading):
	"""The clock of a container can be off after the computer has slept, so the time of a reading is the server's."""
	return reading and reading.model_copy(update={'taken': datetime.now(timezone.utc)})


class LiveLibrary(Container):
	"""The same disposable container as for e-Class, with the library reader inside."""

	image = 'bufs-library:3'
	# Opening starts a display and a browser and waits for a page that draws itself by script.
	seconds = {'open': 75, 'verify': 40, 'recheck': 40, 'shelf': 40, 'rooms': 40}

	def checked(self, op: str, reply, key: str = '', filling: bool = False) -> dict:
		if isinstance(reply, dict):
			state = reply.get('state')
			if reply.keys() == {'state'} and (state in FATAL or state in PLAIN.get(op, ())):
				return {'state': state}
			if op == state and state in FACTS and reply.keys() == {'state', state}:
				try:
					return {'state': state, state: FACTS[state].model_validate_json(json.dumps(reply[state]))}
				except ValidationError:
					pass
		return {'state': 'expired'}

	async def shelf(self) -> Shelf | None:
		return _timed((await self._command('shelf')).get('shelf'))

	async def rooms(self, day: date) -> Rooms | None:
		return _timed((await self._command('rooms', day=day.isoformat())).get('rooms'))


class OwnChromeLibrary(OwnChrome):
	"""The library as the student sees it in their own Chrome."""

	def __init__(self):
		super().__init__()
		self.site = Site(self._get)

	async def signed_in(self) -> bool:
		return await self.site.signed_in()

	async def _get(self, path: str) -> tuple[int, object]:
		status, body, _ = await self.read(path)
		# The library never sends this. The extension does when this Chrome has no sign-in to send along.
		if status == 401:
			raise SignedOut
		with contextlib.suppress(ValueError):
			return status, json.loads(body)
		return status, None

	async def shelf(self) -> Shelf | None:
		return await self.found(self.site.shelf())

	async def rooms(self, day: date) -> Rooms | None:
		return await self.found(self.site.rooms(day))


class DemoLibrary:
	"""A fictional student for trying the card without a container, an account or the network."""

	live = False
	failure = ''

	def __init__(self):
		from .demo import get

		self.site = Site(get)

	async def open(self):
		pass

	async def verify(self, *, refresh: bool = False) -> bool:
		return await self.site.signed_in()

	async def shelf(self) -> Shelf | None:
		return await self.site.shelf()

	async def rooms(self, day: date) -> Rooms | None:
		return await self.site.rooms(day)

	async def close(self):
		pass
