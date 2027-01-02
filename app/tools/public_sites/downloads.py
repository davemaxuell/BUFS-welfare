"""What questions share when they read public pages: what was downloaded in the last minutes, and connections that stay open.

It is only in memory and says nothing about who asked. `sources.py` keeps out what a student pasted and what was found from there.
"""

import time
from collections.abc import Callable
from dataclasses import dataclass

import httpx

from .sources import PublicTransport

KEPT_SECONDS = 900.0  # a page can change, so nobody gets an older copy
KEPT_BYTES = 64_000_000  # of memory for all copies together. The oldest make room.


@dataclass(frozen=True)
class _Copy:
	since: float
	url: str  # after every redirect
	data: bytes


class _Lent(httpx.AsyncBaseTransport):
	"""The shared connections for one client. A client closes what it was given when it is done, and this has nothing to close."""

	def __init__(self, connections: httpx.AsyncBaseTransport) -> None:
		self._connections = connections

	async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
		return await self._connections.handle_async_request(request)


class Downloads:
	"""One for the whole server, used on its event loop."""

	def __init__(self, *, transport: httpx.AsyncBaseTransport | None = None, clock: Callable[[], float] = time.monotonic) -> None:
		self._connections = PublicTransport(transport)
		self._clock = clock
		self._copies: dict[tuple[str, str], _Copy] = {}  # the oldest first
		self._bytes = 0

	def get(self, url: str, referer: str = '') -> tuple[str, bytes] | None:
		"""The final address and the body, if somebody downloaded it a short time ago.

		`referer` is the page that was open before. Some sites give a file only to a visitor of its notice. Everybody else gets an
		error page under the same address, and that must not stand in for the file.
		"""
		too_old = self._clock() - KEPT_SECONDS
		while self._copies and self._copies[oldest := next(iter(self._copies))].since <= too_old:
			self._drop(oldest)
		copy = self._copies.get((url, referer))
		return (copy.url, copy.data) if copy else None

	def put(self, url: str, referer: str, final: str, data: bytes) -> None:
		if (url, referer) in self._copies:
			self._drop((url, referer))
		self._copies[url, referer] = _Copy(self._clock(), final, data)
		self._bytes += len(data)
		while self._bytes > KEPT_BYTES:
			self._drop(next(iter(self._copies)))

	def connections(self) -> httpx.AsyncBaseTransport:
		return _Lent(self._connections)

	async def close(self) -> None:
		self._copies.clear()
		self._bytes = 0
		await self._connections.aclose()

	def _drop(self, key: tuple[str, str]) -> None:
		self._bytes -= len(self._copies.pop(key).data)
