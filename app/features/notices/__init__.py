"""Keeps the notices that matter most to BUFS students, judged and ranked by Gemini.

	from app.features import notices
	notices.view()           # what GET /api/notices returns; reads one file, writes nothing
	await notices.tick()     # does what is due, once; costs one file read when nothing is
	await notices.keep()     # ticks every 10 minutes, forever (the server's lifespan, or a worker)
	await matcher.labels(facts)  # the open notices meant for this student or close to their interests; asks Gemini about new ones

By hand: `uv run python -m app.features.notices` (what is due), `... -m app.features.notices --now` (everything now), `... -m app.features.notices keep`
(a worker). Any mix of these is safe: one writer at a time, enforced by an OS lock.
Where the state lives: NOTICES_HOME, else data/notices.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

import httpx

from app.core.clock import KST

from . import _sources
from ._keeper import Report, keep, tick
from ._match import Matcher
from ._sources import BOARDS, SITE, Gnuboard
from ._state import GONE, HOME, BoardId, Digest, Pick, StateUnreadable, load

__all__ = [
	'BOARDS',
	'HOME',
	'SITE',
	'Gnuboard',
	'Matcher',
	'Report',
	'StateUnreadable',
	'Unreachable',
	'background',
	'keep',
	'tick',
	'view',
]


def view(home: Path = HOME, now: datetime | None = None) -> dict:
	"""The panel, as GET /api/notices sends it. Reads state.json and nothing else; writes nothing.

	Labels and URLs come from the board registry at read time. Raises StateUnreadable on a broken file: the route answers
	500 and the panel shows its error.
	"""
	now = now or datetime.now(KST)
	state = load(home)
	boards = _sources.BY_ID
	checked_at = state.checked_at(list(boards))
	shown, standby = state.panel(now.astimezone(KST).date(), boards)

	def item(pick: Pick) -> dict:
		return {
			'key': pick.post.key,
			'url': boards[pick.post.board].url(pick.post),
			'board': boards[pick.post.board].label._asdict(),
			'title': {'ko': pick.post.title, 'en': pick.digest.title_en},
			'posted': pick.post.posted.isoformat(),
			**_dates(pick.digest),
		}

	return {
		'checked_at': checked_at and checked_at.isoformat(),
		'checking': state.busy(now),
		'items': [item(pick) for pick in shown],
		# not on the panel, but still watched, so a notice saved from it gets a moved deadline
		'standby': [item(pick) for pick in standby],
	}


def _dates(digest: Digest | None) -> dict:
	"""When a notice closes and what comes after, as the page gets it. All empty without a verdict."""
	deadline = digest and digest.deadline
	return {
		'deadline': deadline and deadline.isoformat(),
		'closes_at': digest and digest.closes_at,
		'next_steps': [
			{'day': step.day.isoformat(), 'closes_at': step.closes_at, 'what': {'ko': step.what_ko, 'en': step.what_en}}
			for step in (digest.next_steps if digest else [])
		],
	}


async def background(key: str, home: Path = HOME) -> dict | None:
	"""A notice and its page as background for a student's question; None for a key that names no notice, or one whose page
	is gone. Raises Unreachable when the site does not answer for a notice only its page can describe.

	Searches the whole lineup, so a notice that left the panel after the student clicked still works. A page that will
	not open gives text None and no files, never an error. A key the lineup does not hold is a notice the student saved
	earlier: see `_saved`.
	"""
	pick = next((pick for pick in load(home).lineup if pick.post.key == key), None)
	if not pick:
		return await _saved(key)
	board = _sources.BY_ID.get(pick.post.board)
	if not board:
		return None
	title, text, files = pick.post.title, None, []
	try:
		async with _sources.web() as web:
			page = await board.open(web, pick.post)
	except (_sources.Unreadable, httpx.HTTPError):
		page = GONE
	if page != GONE:
		title, text, files = page.title, page.text, page.files
	return {
		'key': key,
		'title': title,
		'title_en': pick.digest.title_en,
		'url': board.url(pick.post),
		'board': board.label.ko,
		'board_en': board.label.en,
		'posted': pick.post.posted.isoformat(),
		**_dates(pick.digest),
		'text': text,
		'files': files,
	}


class Unreachable(Exception):
	"""The BUFS site did not answer for a saved notice the lineup does not hold, so nothing is known about it but its key."""


async def _saved(key: str) -> dict | None:
	"""A notice by its key alone, for one the student saved and the lineup no longer holds (or never did).

	Only its page can say what it is, so there is no English title, posted date, deadline or later step. A page that is gone is
	None; a site that does not answer raises Unreachable, so the student hears to try again rather than that the notice was
	removed. The id in the key is text from a client: it reaches the board's address only once the board's reader accepts
	its shape, and the address is always the reader's own."""
	board_id, _, native_id = key.partition(':')
	board = _sources.BY_ID.get(BoardId(board_id))
	if not board or not board.reader.well_formed(native_id):
		return None
	try:
		async with _sources.web() as web:
			page = await board.reader.open(web, native_id)
	except (_sources.Unreadable, httpx.HTTPError) as error:
		raise Unreachable(key) from error
	if page == GONE:
		return None
	return {
		'key': key,
		'title': page.title,
		'title_en': None,
		'url': board.reader.url(native_id),
		'board': board.label.ko,
		'board_en': board.label.en,
		'posted': None,
		**_dates(None),
		'text': page.text,
		'files': page.files,
	}
