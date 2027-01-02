"""The keeper: does what is due. The only code that changes the notice state.

There is no timetable to miss. A tick compares the state with the cadences below and does what is overdue, so whoever
calls `tick()` (the web server's loop, a worker's loop, cron, a person) only has to call it now and then. After a night
with the laptop asleep, a crash or a deploy, the first tick finds everything overdue and does it once.

The triggers, in the order a working tick runs them:

	new posts      each board's list, every READ_BOARD_EVERY (longer after failures)    free: HTTP only
	kept notices   each shown notice's page every WATCH_SHOWN_EVERY, each standby's every WATCH_STANDBY_EVERY   free
	judge          whenever the inbox holds work or a pick is unplaced; no clock           paid: Gemini
	deadline       not here: view() leaves out closed notices on every read                free, exact at 00:00 KST

The free triggers only record what they saw. The judge works from the inbox on disk, so a failed or interrupted judge
loses nothing they found. Every change is one commit, so a crash re-pays at most the calls in flight.
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.core.clock import KST

from . import _sources
from ._judge import Judge, JudgeDown, NoVerdict
from ._sources import BOARDS, Board, Unreadable, Web, web
from ._state import GONE, HOME, LOOKBACK, RUN_LIMIT, Lead, Pick, Post, State, StateUnreadable, Writer, backoff, load, writing

logger = logging.getLogger('notices')

TICK_EVERY = timedelta(minutes=10)  # how often keep() ticks; a cron line may call tick() at any other rate
READ_BOARD_EVERY = timedelta(hours=3)
READ_BOARD_MAX = timedelta(hours=6)  # after failures in a row the wait doubles, up to this
WATCH_SHOWN_EVERY = timedelta(hours=4)
WATCH_STANDBY_EVERY = timedelta(hours=12)
MAX_PAGES = 3  # list pages read per board in one tick; enough for LOOKBACK on every board surveyed
SHORTLIST = 8
FIRST_SHORTLIST = 12  # the screen's limit when the inbox holds a backlog
BACKLOG = 30  # more unscreened leads than this is a backlog: a first tick, a new board, or a long time off
JUDGES_AT_ONCE = 4


class Report(BaseModel):
	"""What one tick did."""

	outcome: Literal['idle', 'busy', 'worked']  # idle: nothing was due. busy: another tick holds the writer lock.
	found: int = 0  # new posts taken from the boards into the inbox
	edited: int = 0
	removed: int = 0
	judged: int = 0
	cost_usd: float = 0.0
	trouble: list[str] = []  # one line per board or post that failed in this tick


@dataclass(frozen=True)
class Due:
	boards: list[Board]  # lists to read
	picks: list[Pick]  # kept notices to open again
	judge: bool

	def __bool__(self) -> bool:
		return bool(self.boards or self.picks or self.judge)


def due(state: State, now: datetime, force: bool = False) -> Due:
	"""What is overdue. Pure: the whole schedule is this function and the constants above.

	A board is due when it has no mark, or when READ_BOARD_EVERY doubled once per failure in a row (at most READ_BOARD_MAX)
	has passed since it was last tried. A kept notice is due when WATCH_SHOWN_EVERY (on the panel) or
	WATCH_STANDBY_EVERY (standing by) has passed since its page was last opened. The judge is due when there is work and it
	may start.
	`force` makes every board and open pick due, and skips the judge's rest.
	"""
	today = now.astimezone(KST).date()
	boards = []
	for board in BOARDS:
		mark = state.boards.get(board.id)
		if force or mark is None or now >= mark.tried_at + backoff((READ_BOARD_EVERY, READ_BOARD_MAX), mark.failures):
			boards.append(board)
	known = {board.id for board in BOARDS}
	shown, standby = state.panel(today, known)
	picks = [
		pick
		for group, every in ((shown, WATCH_SHOWN_EVERY), (standby, WATCH_STANDBY_EVERY))
		for pick in group
		if force or now >= pick.seen_at + every
	]
	return Due(boards, picks, state.judge_work(now) and state.judge_ready(now, force))


async def tick(home: Path = HOME, *, force: bool = False, now: datetime | None = None) -> Report:
	"""Does what is due, once, and says what it did.

	Safe to call from any process at any time. When nothing is due it costs one read of state.json: no lock, no request,
	no model call. When another tick holds the writer, here or in another process, it returns 'busy' and changes nothing.
	`force` treats every board and kept notice as due now (a check by hand). `now` is for tests and replays.
	"""
	now = now or datetime.now(KST)
	if not force and not due(load(home), now):
		return Report(outcome='idle')
	with writing(home) as writer:
		if writer is None:
			return Report(outcome='busy')
		try:
			async with asyncio.timeout(RUN_LIMIT.total_seconds()):
				return await _work(writer, now, force)
		finally:
			await writer.apply(State.rested)


async def keep(home: Path = HOME) -> None:
	"""Ticks every TICK_EVERY for the life of the process. No failure ends it, an unreadable state file included: it is
	logged at every tick until someone fixes it."""
	while True:
		try:
			await tick(home)
		except StateUnreadable as e:
			logger.error('%s', e)
		except Exception:
			logger.exception('tick failed')
		await asyncio.sleep(TICK_EVERY.total_seconds())


async def _work(writer: Writer, now: datetime, force: bool) -> Report:
	"""One working tick. The triggers run one after another under the writer lock, so no two ever overlap."""
	today = now.astimezone(KST).date()
	await writer.apply(State.swept, today, [board.id for board in BOARDS])
	todo = due(writer.state, now, force)  # again, now that the lock is held and the sweep ran
	if not todo:
		return Report(outcome='idle')
	await writer.apply(State.working, now)
	report = Report(outcome='worked')
	async with web() as w:
		report.found = await _discover(writer, w, todo.boards, now, report)
		report.edited, report.removed = await _watch(writer, w, todo.picks, now, report)
		if due(writer.state, now, force).judge:  # the free work may have made judge work
			report.judged, report.cost_usd = await _settle(writer, w, now, force, report)
	return report


async def _discover(writer: Writer, w: Web, boards: list[Board], now: datetime, report: Report) -> int:
	"""The new-post trigger: one commit per board. Returns how many posts it took into the inbox."""
	found = 0
	for board in boards:
		try:
			posts = await _posts(w, board, writer.state, now)
		except Unreadable as e:
			await writer.apply(State.board_failed, board.id, str(e), now)
			report.trouble.append(f'{board.id}: {e}')
			logger.warning('could not read %s: %s', board.id, e)
			continue
		before = len(writer.state.inbox)
		await writer.apply(State.took, board.id, posts, now)
		found += len(writer.state.inbox) - before
	return found


async def _posts(w: Web, board: Board, state: State, now: datetime) -> list[Post]:
	"""Every row from list page 1 back to LOOKBACK, so a tick after a long time off still sees every post."""
	today = now.astimezone(KST).date()
	posts: list[Post] = []
	for page in range(1, MAX_PAGES + 1):
		batch = await board.listing(w, page, today)
		posts += batch
		plain = [post for post in batch if not post.pinned]  # pinned rows sit on top, out of date order
		if not batch or (plain and min(post.posted for post in plain) < today - LOOKBACK):
			break
	else:
		logger.warning(
			'%s lists more than %d pages inside %s; older posts on it are not seen this tick', board.id, MAX_PAGES, LOOKBACK
		)
	mark = state.boards.get(board.id)
	if not posts and mark and mark.read_at:
		raise Unreadable('the list came back empty')  # a board that had posts and lists none has most likely changed markup
	return posts


async def _watch(writer: Writer, w: Web, picks: list[Pick], now: datetime, report: Report) -> tuple[int, int]:
	"""The kept-notice trigger: one commit per notice, one at a time. Returns (edited, removed)."""
	edited = removed = 0
	for pick in picks:
		key = pick.post.key
		board = _sources.BY_ID.get(pick.post.board)
		if board is None:
			continue
		try:
			page = await board.open(w, pick.post)
		except Unreadable as e:
			await writer.apply(State.watch_failed, key, now)
			report.trouble.append(f'{key}: {e}')
			logger.warning('could not open %s: %s', key, e)
			continue
		if page == GONE:
			await writer.apply(State.removed, key)
			removed += 1
			logger.info('removed: %s', pick.post.title)
		else:
			if page.fingerprint != pick.fingerprint and not any(lead.post.key == key for lead in writer.state.inbox):
				edited += 1
				logger.info('edited: %s', page.title)
			await writer.apply(State.watched, key, page, now)
	return edited, removed


async def _settle(writer: Writer, w: Web, now: datetime, force: bool, report: Report) -> tuple[int, float]:
	"""The judge trigger: screens new leads, judges the shortlisted, ranks if a pick is unplaced. Returns (judged, cost).

	Each paid answer is committed, with its cost, before the next paid call starts, so a crash or a failure never pays twice
	for an answer and the daily budget sees the spend as it happens.
	  JudgeDown    stop: State.judge_failed; everything waits, uncharged
	  NoVerdict    from judging one lead: State.no_verdict; the other leads go on
	  Unreadable   a lead's page would not open: State.open_failed; it waits (retrying is free)
	  GONE         a lead's page is gone: State.removed
	"""
	judge = Judge()
	today = now.astimezone(KST).date()
	judged = 0
	charged = 0.0

	async def charge() -> None:
		nonlocal charged
		fresh, charged = judge.cost_usd - charged, judge.cost_usd  # before the wait, or another task would charge it again
		await writer.apply(State.spent, fresh, now)

	async def one(lead: Lead, gate: asyncio.Semaphore) -> None:
		nonlocal judged
		key = lead.post.key
		async with gate:
			if not writer.state.judge_ready(now, force):  # the budget can run out mid-batch
				return
			try:
				page = await _sources.BY_ID[lead.post.board].open(w, lead.post)
			except Unreadable as e:
				await writer.apply(State.open_failed, key, now)
				report.trouble.append(f'{key}: {e}')
				logger.warning('could not open %s: %s', key, e)
				return
			if page == GONE:
				await writer.apply(State.removed, key)
				return
			try:
				digest = await judge.judge(lead.post, page, await w.images(page), today)
			except NoVerdict as e:
				await writer.apply(State.no_verdict, key, page)
				report.trouble.append(f'{key}: no usable verdict: {e}')
				logger.warning('no usable verdict for %s: %s', key, e)
				return
			finally:
				await charge()
			await writer.apply(State.judged, key, page, digest, now)
			judged += 1

	try:
		found = [lead for lead in writer.state.inbox if not lead.shortlisted]
		if found and writer.state.judge_ready(now, force):
			limit = FIRST_SHORTLIST if len(found) > BACKLOG else SHORTLIST
			shown, _ = writer.state.panel(today, _sources.BY_ID)
			chosen = await judge.screen([lead.post for lead in found], shown, today, limit)
			await writer.apply(State.screened, [lead.post.key for lead in found], chosen)
			await charge()
		ready = [lead for lead in writer.state.inbox if lead.shortlisted and (lead.retry_at is None or lead.retry_at <= now)]
		gate = asyncio.Semaphore(JUDGES_AT_ONCE)

		async def judge_all() -> None:
			async with asyncio.TaskGroup() as group:
				for lead in ready:
					group.create_task(one(lead, gate))

		# In a task of its own. In Python 3.12 a group that fails leaves the task it ran in marked as cancelled, and the AI library
		# then stops that task at its next request. That task is the loop of keep(), so one busy answer would end it for good.
		await asyncio.create_task(judge_all())
		candidates = writer.state.open_lineup(today)
		if any(not pick.placed for pick in candidates) and writer.state.judge_ready(now, force):
			order = await judge.rank(candidates, today) if len(candidates) > 1 else [pick.post.key for pick in candidates]
			await writer.apply(State.reordered, order, today)
			await charge()
	except* JudgeDown as down:
		logger.warning('the judge is down: %s', '; '.join(str(e) for e in down.exceptions))
		await writer.apply(State.judge_failed, now)
	finally:
		await charge()
	return judged, judge.cost_usd
