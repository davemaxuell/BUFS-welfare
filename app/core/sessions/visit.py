"""One visit to a site with a sign-in of its own: agree, sign in on the real page, then read. A card adds what it reads."""

import asyncio
import contextlib
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal, Protocol
from uuid import UUID, uuid4

from .connections import Conflict, Expired, PortalFailure

SIGN_IN_SECONDS = 300

# The student has a page of the portal to themselves here, a filled-in form or another one.
THEIRS = ('submit', 'page')


async def close_window(bridge):
	with contextlib.suppress(Exception):
		await bridge.close()


class Browser(Protocol):
	failure: str

	async def open(self): ...

	async def verify(self, *, refresh: bool = False) -> bool: ...

	async def close(self): ...


@dataclass(repr=False)
class Visit:
	"""One student's visit. Everything read lives here only and is dropped when the visit ends."""

	language: str
	factory: Callable[[], Browser]
	step: UUID = field(default_factory=uuid4)
	stage: Literal['consent', 'waiting', 'ready'] = 'consent'
	bridge: Browser | None = None
	verified: bool = False
	revoked: bool = False
	progress: str = ''
	login_deadline: float = 0
	recheck: asyncio.Event = field(default_factory=asyncio.Event)

	@property
	def live(self) -> bool:
		return getattr(self.factory, 'live', False) is True

	def revoke(self):
		self.revoked, self.verified, self.login_deadline, self.progress = True, False, 0, ''
		self.recheck.clear()
		if self.bridge:
			bridge, self.bridge = self.bridge, None
			return close_window(bridge)

	def login_expired(self) -> bool:
		return bool(self.login_deadline and time.monotonic() >= self.login_deadline)

	def current_progress(self) -> str:
		return self.progress

	async def check(self):
		if self.revoked:
			raise Expired
		if self.verified and self.bridge.failure:
			raise PortalFailure(self.bridge.failure)

	def view(self, stage, **extra) -> dict:
		if self.revoked:
			raise Expired
		self.step, self.stage = uuid4(), stage
		self.progress = 'waiting' if stage == 'waiting' else ''
		return {'stage': stage, 'step': str(self.step), 'connected': self.verified, 'live': self.live, **extra}

	async def connect(self, seconds: float) -> dict:
		"""Open the sign-in page. The student has this long to sign in, however often they retry."""
		self.bridge = self.factory()
		try:
			await self.bridge.open()
		except Exception:
			return await self._closed('browser')
		await self.check()
		self.recheck.clear()
		self.login_deadline = time.monotonic() + seconds
		return self.view('waiting')

	async def _closed(self, issue: str) -> dict:
		self.login_deadline = 0
		bridge, self.bridge = self.bridge, None
		if bridge:
			await close_window(bridge)
		return self.view('consent', issue=issue)

	def request_recheck(self, step: UUID):
		if self.revoked or self.login_expired():
			raise Expired
		if self.stage != 'waiting' or self.verified or self.step != step or not self.bridge:
			raise Conflict
		# A button press only wakes the waiting job. The site alone confirms a sign-in.
		if self.progress != 'checking_login':
			self.progress = 'checking_login'
			self.recheck.set()

	async def resume(self) -> dict | None:
		"""Wait until the student has signed in. A view says why that ended without a sign-in, and None that it worked."""
		try:
			async with asyncio.timeout(max(0, self.login_deadline - time.monotonic())):
				while True:
					refresh = self.recheck.is_set()
					self.recheck.clear()
					confirmed = await self.bridge.verify(refresh=refresh)
					await self.check()
					if confirmed:
						break
					if refresh:
						self.progress = 'login_pending'
					with contextlib.suppress(TimeoutError):
						await asyncio.wait_for(self.recheck.wait(), timeout=0.85)
					await self.check()
		except (TimeoutError, RuntimeError):
			return await self._closed(self.bridge.failure if self.bridge and self.bridge.failure else 'login')
		self.login_deadline = 0
		self.verified = True
		return None
