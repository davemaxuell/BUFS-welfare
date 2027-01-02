"""The notice state: its shape, every legal change to it, and the only way to write it.

One JSON file, `<home>/state.json`. `load()` reads it and has no side effects. Changing it takes a `Writer`, and
`writing()` hands out at most one Writer at a time across every process that shares the home, so "who writes the
state" has one answer in any deployment: the code inside `with writing(home)`.

Each change is a pure method on State that returns a new State. The rules (what is new, what an edit does, what a ranking
may do) are tested without a site, a model or a file.

The cursor that decides "new" is `seen`: every post listed in the last LOOKBACK days, by key. A post is new when its key
is not in `seen` and it was posted within LOOKBACK. A key enters `seen` in the same commit that puts the post in the
inbox, so after a crash the file holds both or neither: no post is skipped and none is offered twice. A key is
forgotten only once its post is older than LOOKBACK, when it could never be new again. No source has to number its posts
in order.
"""

from __future__ import annotations

import asyncio
import hashlib
import os
import re
import sys
import time
from collections import Counter
from collections.abc import Callable, Collection, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import IO, Annotated, Concatenate, Literal, NamedTuple, NewType, ParamSpec, TypeVar

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, field_validator

from app import config
from app.core.clock import KST

P = ParamSpec('P')
T = TypeVar('T')


HOME = Path(config.env('NOTICES_HOME') or config.DATA / 'notices')
"""The folder that holds state.json and writer.lock. On a cloud host, point NOTICES_HOME at a disk that outlives a deploy."""


class Places(NamedTuple):
	shown: int  # on the panel
	kept: int  # what a ranking keeps; the ones after `shown` stand by to fill a slot that closes


# A site is the part of a board id before its first '.'. Each has its own places, so a small site's notices are not
# crowded out by the university's.
PLACES = {'www': Places(10, 15), 'library': Places(5, 8)}
OTHER_SITE = Places(10, 15)
LOOKBACK = timedelta(days=30)  # a post first listed now is new only if it was posted this recently
UNDATED_DAYS = 45  # a notice without a deadline closes this long after it was posted
MAX_VERDICT_TRIES = 2  # paid calls on one lead that gave no usable verdict before it is given up
OPEN_RETRY = (
	timedelta(minutes=30),
	timedelta(hours=6),
)  # a lead whose page would not open waits this long, doubling, up to the cap
JUDGE_REST = (timedelta(minutes=10), timedelta(hours=6))  # after a failed call the judge rests this long, doubling, up to the cap
DAILY_BUDGET_USD = 1.00  # no paid call once a KST day has spent this
RUN_LIMIT = timedelta(minutes=15)  # no tick works longer; a working mark older than this was left by a process that died

NoticeKey = NewType('NoticeKey', str)  # '{board id}:{native id}', for example 'www.notice_uni:2735'; made only by Board.post
BoardId = NewType('BoardId', str)  # 'www.notice_uni'; unique in BOARDS, never contains ':'
GONE: Literal['gone'] = 'gone'  # what a board returns for a post the site says was removed


class StateUnreadable(Exception):
	"""state.json exists and does not validate. Nothing guesses: a silent restart would pay for a 30-day backlog again."""


# ───────────────────────────────────────────── what a board tells us


class Post(BaseModel, frozen=True):
	"""One post as its board lists it."""

	key: NoticeKey
	board: BoardId
	native_id: str  # the site's own id; only the board's reader interprets it
	title: str  # as last seen, on the list or on the post's own page
	posted: date
	pinned: bool = False


class Page(BaseModel, frozen=True):
	"""A post's own page: the parts an edit changes, and nothing that changes on its own, such as the view count."""

	title: str
	text: str
	files: list[str]
	images: list[str]  # absolute URLs on the board's own site, at most MAX_IMAGES; the reader filters them

	@property
	def fingerprint(self) -> str:
		return hashlib.sha256(self.model_dump_json().encode()).hexdigest()[:16]


CLOCK = re.compile(r'([01][0-9]|2[0-3]):[0-5][0-9]')


def _clock(value: object) -> str | None:
	return value if isinstance(value, str) and CLOCK.fullmatch(value) else None


Clock = Annotated[str | None, BeforeValidator(_clock)]  # a bad hour is dropped: a paid verdict must not fail over it


class Step(BaseModel):
	what_ko: str = Field(description='What must be done, in a few words of Korean')
	what_en: str = Field(description='The same in concise English')
	day: date = Field(description='The last day to do it')
	closes_at: Clock = Field(
		default=None, description='The hour it closes that day, as HH:MM in 24-hour Korean time, if given; otherwise null'
	)


class Digest(BaseModel):
	"""The judge's verdict on one post. The Field descriptions are the judge's schema."""

	for_students: bool = Field(description='True if undergraduate students benefit from it or must act on it')
	importance: int = Field(
		ge=1, le=10, description='How much it matters to BUFS undergraduates as a whole, from 1 (barely) to 10 (all must act)'
	)
	audience: str = Field(description='Who it is for, in Korean, for example 전체 재학생, 4학년, 외국인 유학생')
	title_en: str = Field(description='The title in natural, concise English')
	deadline: date | None = Field(
		description='The last day to apply or act, if the notice gives one; otherwise null. A later duty of those who applied '
		'belongs in next_steps, not here'
	)
	closes_at: Clock = Field(
		default=None,
		description='The hour it closes on the deadline day, as HH:MM in 24-hour Korean time, if the notice gives one; '
		'otherwise null',
	)
	next_steps: list[Step] = Field(
		default=[],
		description='What someone who applied, or was chosen, must still do by a later date, such as registering or paying; '
		'empty when there is nothing',
	)

	@field_validator('next_steps')
	@classmethod
	def _at_most_three(cls, steps: list[Step]) -> list[Step]:
		return steps[:3]


# ───────────────────────────────────────────── what the state keeps


class Lead(BaseModel, frozen=True):
	"""A post waiting for the judge: new on a board, or a kept notice whose page changed."""

	post: Post
	found_at: datetime
	shortlisted: bool = False  # a new post is screened by its title first; an edited kept notice comes shortlisted
	tries: int = 0  # paid calls on it that gave no usable verdict
	open_failures: int = 0  # consecutive failed opens of its page; retrying is free, so it never gives up for this
	retry_at: datetime | None = None  # after a failed open: not before this


class Pick(BaseModel, frozen=True):
	"""A judged notice in the lineup."""

	post: Post
	digest: Digest
	fingerprint: str  # of the page the digest was judged from; an edit is a page whose fingerprint differs
	seen_at: datetime  # when its page was last opened, by the judge or by a watch
	placed: bool = False  # the last ranking saw this verdict; False asks for a ranking

	def open_on(self, today: date) -> bool:
		if self.digest.deadline is not None:
			return self.digest.deadline >= today
		return self.post.posted >= today - timedelta(days=UNDATED_DAYS)

	def same_standing(self, digest: Digest) -> bool:
		"""A new verdict that would not move it: same for_students, importance, audience and deadline. No ranking needed."""
		old = self.digest
		return (old.for_students, old.importance, old.audience, old.deadline) == (
			digest.for_students,
			digest.importance,
			digest.audience,
			digest.deadline,
		)


class BoardMark(BaseModel, frozen=True):
	read_at: datetime | None = None  # the last read of its list without error
	tried_at: datetime
	failures: int = 0  # in a row; the next read waits longer (see _keeper.due)
	error: str = ''


class JudgeMark(BaseModel, frozen=True):
	rest_until: datetime | None = None  # after a failed call, no paid call before this
	failures: int = 0  # failed calls in a row; any usable answer resets it
	day: date | None = None  # the KST day today_usd counts
	today_usd: float = 0.0
	total_usd: float = 0.0


class State(BaseModel, frozen=True):
	"""The whole of state.json."""

	# Unknown keys are an error, not ignored, so an older or foreign file can never read as an empty State.
	model_config = ConfigDict(extra='forbid', frozen=True)

	version: Literal[2] = 2
	boards: dict[BoardId, BoardMark] = {}
	seen: dict[NoticeKey, date] = {}  # the cursor: every key listed within LOOKBACK, with its posted date
	inbox: list[Lead] = []  # oldest first; the free work adds to it and the judge takes from it
	lineup: list[Pick] = []  # most important first; each site's first `shown` open ones are the panel, the rest stand by
	working_since: datetime | None = None  # a tick is working; the panel reports it as `checking`
	judge: JudgeMark = JudgeMark()

	# ── questions

	def open_lineup(self, today: date) -> list[Pick]:
		"""The lineup without the notices that have closed."""
		return [pick for pick in self.lineup if pick.open_on(today)]

	def panel(self, today: date, boards: Collection[BoardId]) -> tuple[list[Pick], list[Pick]]:
		"""The open notices of `boards` as (on the panel, standing by), each in lineup order."""
		picks = [pick for pick in self.open_lineup(today) if pick.post.board in boards]
		return first_of_each_site(picks, lambda places: places.shown)

	def checked_at(self, boards: Collection[BoardId]) -> datetime | None:
		"""The oldest last good read among `boards`: every one was read at least this recently. None until all were read."""
		reads = [mark.read_at for board in boards if (mark := self.boards.get(board)) and mark.read_at]
		return min(reads) if reads and len(reads) == len(boards) else None

	def busy(self, now: datetime) -> bool:
		"""A tick is working. A working mark older than RUN_LIMIT cannot belong to a live tick."""
		return self.working_since is not None and now - self.working_since < RUN_LIMIT

	def judge_ready(self, now: datetime, force: bool = False) -> bool:
		"""A paid call may start: today's spend is under DAILY_BUDGET_USD, and the judge is not resting (force skips the
		rest, never the budget)."""
		mark = self.judge
		if mark.day == now.astimezone(KST).date() and mark.today_usd >= DAILY_BUDGET_USD:
			return False
		return force or mark.rest_until is None or now >= mark.rest_until

	def judge_work(self, now: datetime) -> bool:
		"""There is something to pay for: a lead not yet screened, a shortlisted lead whose retry_at is None or passed, or an
		open pick that is not placed."""
		today = now.astimezone(KST).date()
		return any(not lead.shortlisted or lead.retry_at is None or lead.retry_at <= now for lead in self.inbox) or any(
			not pick.placed for pick in self.open_lineup(today)
		)

	# ── changes from the free work (HTTP only)

	def swept(self, today: date, boards: Collection[BoardId]) -> State:
		"""Housekeeping at the start of a working tick.

		Drops: picks that are closed; picks, leads and marks of a board no longer in `boards`; leads whose post is older than
		LOOKBACK (old news, however long the judge was down); `seen` keys whose post is older than LOOKBACK.

		A lead for a notice still in the lineup is an edit, not old news, so it stays.
		"""
		cutoff = today - LOOKBACK
		lineup = [pick for pick in self.lineup if pick.post.board in boards and pick.open_on(today)]
		kept = {pick.post.key for pick in lineup}
		return self.model_copy(
			update={
				'boards': {board: mark for board, mark in self.boards.items() if board in boards},
				'seen': {key: posted for key, posted in self.seen.items() if posted >= cutoff},
				'inbox': [
					lead
					for lead in self.inbox
					if lead.post.board in boards and (lead.post.posted >= cutoff or lead.post.key in kept)
				],
				'lineup': lineup,
			}
		)

	def took(self, board: BoardId, posts: list[Post], now: datetime) -> State:
		"""A board's list was read without error. `posts` is every row read from it in this tick, pinned ones included.

		new = posts not in `seen`, posted within LOOKBACK of today (KST), one per key, in list order.
		Returns a copy where `seen` holds every post read that is within LOOKBACK, the inbox ends with a Lead for each new
		post, and boards[board] = BoardMark(read_at=now, tried_at=now). Applying the same posts again changes only the mark.
		"""
		cutoff = now.astimezone(KST).date() - LOOKBACK
		seen = dict(self.seen)
		leads = []
		for post in posts:
			if post.posted < cutoff or post.key in seen:
				continue
			seen[post.key] = post.posted
			leads.append(Lead(post=post, found_at=now))
		return self.model_copy(
			update={
				'seen': seen,
				'inbox': [*self.inbox, *leads],
				'boards': {**self.boards, board: BoardMark(read_at=now, tried_at=now)},
			}
		)

	def board_failed(self, board: BoardId, error: str, now: datetime) -> State:
		"""The list could not be read. read_at stays; tried_at = now; failures += 1."""
		before = self.boards.get(board)
		mark = BoardMark(
			read_at=before.read_at if before else None, tried_at=now, failures=(before.failures if before else 0) + 1, error=error
		)
		return self.model_copy(update={'boards': {**self.boards, board: mark}})

	def watched(self, key: NoticeKey, page: Page, now: datetime) -> State:
		"""A kept notice's page was opened again.

		Same fingerprint: only seen_at moves. Different: seen_at moves and the pick's title becomes page.title at once, but
		its fingerprint and verdict stay until the judge has given a new one; a shortlisted Lead for it (found_at=now) joins
		the inbox unless one is already there. So a failed re-judge never loses the edit: the next watch sees it again.
		"""
		old = self._pick(key)
		if old is None:
			return self
		pick = old.model_copy(update={'seen_at': now})
		inbox = self.inbox
		if page.fingerprint != old.fingerprint:
			pick = pick.model_copy(update={'post': old.post.model_copy(update={'title': page.title})})
			if self._lead(key) is None:
				inbox = [*inbox, Lead(post=pick.post, found_at=now, shortlisted=True)]
		return self.model_copy(update={'lineup': self._with(pick), 'inbox': inbox})

	def removed(self, key: NoticeKey) -> State:
		"""The site says the post is gone: it leaves the lineup and the inbox. Its key stays in `seen`."""
		return self.model_copy(
			update={
				'lineup': [pick for pick in self.lineup if pick.post.key != key],
				'inbox': [lead for lead in self.inbox if lead.post.key != key],
			}
		)

	def watch_failed(self, key: NoticeKey, now: datetime) -> State:
		"""A kept notice's page would not open. The notice stays as it was; seen_at = now, so it is tried at its next turn."""
		old = self._pick(key)
		return self if old is None else self.model_copy(update={'lineup': self._with(old.model_copy(update={'seen_at': now}))})

	def open_failed(self, key: NoticeKey, now: datetime) -> State:
		"""A lead's page would not open. open_failures += 1; retry_at = now + OPEN_RETRY[0] * 2 ** (open_failures - 1), at
		most OPEN_RETRY[1]. It is never given up for this; swept drops it once its post is older than LOOKBACK."""
		lead = self._lead(key)
		if lead is None:
			return self
		failures = lead.open_failures + 1
		moved = lead.model_copy(update={'open_failures': failures, 'retry_at': now + backoff(OPEN_RETRY, failures - 1)})
		return self.model_copy(update={'inbox': [moved if item.post.key == key else item for item in self.inbox]})

	# ── changes from the paid work (the judge)

	def screened(self, asked: list[NoticeKey], chosen: list[NoticeKey]) -> State:
		"""The title screen answered. Of the leads in `asked`, the chosen become shortlisted and the rest leave the inbox
		(their keys stay in `seen`). A usable answer resets judge.failures and rest_until."""
		inbox = []
		for lead in self.inbox:
			if lead.post.key not in asked:
				inbox.append(lead)
			elif lead.post.key in chosen:
				inbox.append(lead.model_copy(update={'shortlisted': True}))
		return self.model_copy(update={'inbox': inbox, 'judge': self._answered()})

	def judged(self, key: NoticeKey, page: Page, digest: Digest, now: datetime) -> State:
		"""A lead has its verdict. The lead leaves the inbox. A usable answer resets judge.failures and rest_until.

		pick = Pick(post=lead's post with title=page.title, digest, fingerprint=page.fingerprint, seen_at=now)
		old = the lineup's pick with this key, if any
		- not digest.for_students, or pick not open today: not kept; `old` leaves the lineup
		- old and old.same_standing(digest): pick takes old's place with old.placed (no ranking needed)
		- old: pick takes old's place, placed=False (the new deadline shows at once; the ranking follows)
		- otherwise: pick joins the end of the lineup, placed=False
		"""
		lead, old = self._lead(key), self._pick(key)
		source = lead or old
		if source is None:
			return self
		pick = Pick(
			post=source.post.model_copy(update={'title': page.title}), digest=digest, fingerprint=page.fingerprint, seen_at=now
		)
		if not digest.for_students or not pick.open_on(now.astimezone(KST).date()):
			lineup = [item for item in self.lineup if item.post.key != key]
		elif old is None:
			lineup = [*self.lineup, pick]
		else:
			pick = pick.model_copy(update={'placed': old.placed and old.same_standing(digest)})
			lineup = self._with(pick)
		inbox = [item for item in self.inbox if item.post.key != key]
		return self.model_copy(update={'inbox': inbox, 'lineup': lineup, 'judge': self._answered()})

	def no_verdict(self, key: NoticeKey, page: Page) -> State:
		"""A paid call on this lead gave no usable verdict. tries += 1. At MAX_VERDICT_TRIES the lead leaves; if it was an
		edit of a kept notice, the pick takes page.fingerprint and keeps its old verdict, so a page the model cannot judge is
		not paid for again at every watch."""
		lead = self._lead(key)
		if lead is None:
			return self
		tries = lead.tries + 1
		if tries < MAX_VERDICT_TRIES:
			moved = lead.model_copy(update={'tries': tries})
			return self.model_copy(update={'inbox': [moved if item.post.key == key else item for item in self.inbox]})
		update: dict = {'inbox': [item for item in self.inbox if item.post.key != key]}
		if (old := self._pick(key)) is not None:
			update['lineup'] = self._with(old.model_copy(update={'fingerprint': page.fingerprint}))
		return self.model_copy(update=update)

	def reordered(self, order: list[NoticeKey], today: date) -> State:
		"""The ranking answered. It orders the lineup and cannot delete from it.

		open = open_lineup(today); named = the open picks in `order`, first mention wins, unknown keys ignored;
		lineup = the first `kept` of each site in [*named, *(the other open picks, in their old order)], every one
		placed=True.
		A notice leaves the lineup only by closing, by its removal from the site, by a verdict that it is not for students,
		or by falling past its site's `kept`, so a short, empty or garbled ranking loses nothing. Resets judge.failures and
		rest_until.
		"""
		open_picks = {pick.post.key: pick for pick in self.open_lineup(today)}
		named = [open_picks[key] for key in dict.fromkeys(order) if key in open_picks]
		rest = [pick for key, pick in open_picks.items() if key not in order]
		kept, _ = first_of_each_site([*named, *rest], lambda places: places.kept)
		lineup = [pick.model_copy(update={'placed': True}) for pick in kept]
		return self.model_copy(update={'lineup': lineup, 'judge': self._answered()})

	def judge_failed(self, now: datetime) -> State:
		"""The model could not be reached, or a screen or ranking was unusable: nothing in the inbox is charged a try.
		failures += 1; rest_until = now + JUDGE_REST[0] * 2 ** (failures - 1), at most JUDGE_REST[1]."""
		failures = self.judge.failures + 1
		mark = self.judge.model_copy(update={'failures': failures, 'rest_until': now + backoff(JUDGE_REST, failures - 1)})
		return self.model_copy(update={'judge': mark})

	def spent(self, usd: float, now: datetime) -> State:
		"""Adds `usd` to today's spend (starting a new KST day at 0) and to the running total."""
		if usd <= 0:
			return self
		day = now.astimezone(KST).date()
		today = self.judge.today_usd if self.judge.day == day else 0.0
		mark = self.judge.model_copy(update={'day': day, 'today_usd': today + usd, 'total_usd': self.judge.total_usd + usd})
		return self.model_copy(update={'judge': mark})

	# ── the `checking` mark

	def working(self, now: datetime) -> State:
		return self.model_copy(update={'working_since': now})

	def rested(self) -> State:
		return self.model_copy(update={'working_since': None})

	# ── lookups

	def _pick(self, key: NoticeKey) -> Pick | None:
		return next((pick for pick in self.lineup if pick.post.key == key), None)

	def _lead(self, key: NoticeKey) -> Lead | None:
		return next((lead for lead in self.inbox if lead.post.key == key), None)

	def _with(self, pick: Pick) -> list[Pick]:
		"""The lineup with `pick` in the place of the one that has its key."""
		return [pick if item.post.key == pick.post.key else item for item in self.lineup]

	def _answered(self) -> JudgeMark:
		return self.judge.model_copy(update={'failures': 0, 'rest_until': None})


def site_of(board: BoardId) -> str:
	return board.partition('.')[0]


def places_of(site: str) -> Places:
	return PLACES.get(site, OTHER_SITE)


def first_of_each_site(picks: list[Pick], count: Callable[[Places], int]) -> tuple[list[Pick], list[Pick]]:
	"""(the first `count` picks of each site, the others), both in the given order."""
	taken: Counter[str] = Counter()
	first: list[Pick] = []
	others: list[Pick] = []
	for pick in picks:
		site = site_of(pick.post.board)
		(first if taken[site] < count(places_of(site)) else others).append(pick)
		taken[site] += 1
	return first, others


def backoff(schedule: tuple[timedelta, timedelta], misses: int) -> timedelta:
	"""`schedule[0]` doubled once per earlier miss, at most `schedule[1]`."""
	return min(schedule[0] * 2 ** min(misses, 20), schedule[1])


# ───────────────────────────────────────────── the file


def load(home: Path) -> State:
	"""The state as last committed. No file: an empty State (the first tick). A file that does not validate: raises
	StateUnreadable. Reads only, so it is safe from any process at any time. Retries a PermissionError a few times, 50 ms
	apart: on Windows a read can meet the writer's replace."""
	path = home / 'state.json'
	try:
		return State.model_validate_json(_retrying(path.read_bytes))
	except FileNotFoundError:
		return State()
	except (ValidationError, UnicodeDecodeError) as e:
		raise StateUnreadable(f'{path} does not validate: {e}') from e


def _retrying(action: Callable[[], T]) -> T:
	"""`action`, trying again a few times when Windows refuses it because another process has the file open."""
	for _ in range(4):
		try:
			return action()
		except PermissionError:
			time.sleep(0.05)
	return action()


class Writer:
	"""The right to change the state. Only `writing()` makes one."""

	def __init__(self, home: Path, state: State) -> None:
		self._home = home
		self._disk = ThreadPoolExecutor(1)  # one thread, so the commits reach the file in the order of their steps
		self.state = state  # after every step so far

	async def apply(self, step: Callable[Concatenate[State, P], State], *args: P.args, **kwargs: P.kwargs) -> State:
		"""Commits `step(self.state, *args, **kwargs)`, for example `await writer.apply(State.took, board, posts, now)`.
		Returns the new state once it is in the file.

		There is no way to hand the writer a finished State: each step starts from the one before it, so a task that
		awaited something in between cannot write a stale copy back. Unchanged state is not written.
		"""
		state = step(self.state, *args, **kwargs)
		if state != self.state:
			self.state = state
			# The disk can take most of a second. A thread waits for it, so that the server goes on. The shield is for a tick that is
			# stopped meanwhile. It waits no longer, but its save stays in line.
			await asyncio.shield(asyncio.get_running_loop().run_in_executor(self._disk, self._save, state))
		return state

	def _save(self, state: State) -> None:
		"""One whole file: write state.tmp, then os.replace it onto state.json, retrying a PermissionError a few times 50 ms
		apart (on Windows the replace fails while a reader has the file open). A crash leaves the last commit, never a mix."""
		draft, path = self._home / 'state.tmp', self._home / 'state.json'
		with open(draft, 'wb') as out:
			out.write(state.model_dump_json(indent=1).encode())
			out.flush()
			os.fsync(out.fileno())
		_retrying(lambda: os.replace(draft, path))

	def finish(self) -> None:
		"""Returns once nothing is on its way to the file. A tick that was stopped can leave a commit behind that still is."""
		self._disk.shutdown()


@contextmanager
def writing(home: Path) -> Iterator[Writer | None]:
	"""Yields the Writer for `home`, or None while another tick, in this process or another, holds it.

	The lock is an operating-system lock on `<home>/writer.lock`, taken without waiting: msvcrt.locking(LK_NBLCK, 1 byte)
	on Windows, fcntl.flock(LOCK_EX | LOCK_NB) elsewhere (flock, not lockf: lockf belongs to the process, so two ticks in
	one process would both get it). The system releases it when the handle closes or the process dies, however it dies, so
	there is no stale lock to detect and no timeout to tune. The state is loaded after the lock is held.
	"""
	handle = _lock(home)
	if handle is None:
		yield None
		return
	try:
		writer = Writer(home, load(home))
		try:
			yield writer
		finally:
			writer.finish()
	finally:
		_unlock(handle)


def _lock(home: Path) -> IO[bytes] | None:
	"""The open, locked lock file, or None when the lock is held elsewhere. Creates home if needed."""
	home.mkdir(parents=True, exist_ok=True)
	handle = open(home / 'writer.lock', 'a+b')
	try:
		if sys.platform == 'win32':
			import msvcrt

			handle.seek(0)
			msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
		else:
			import fcntl

			fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
	except OSError:
		handle.close()
		return None
	return handle


def _unlock(handle: IO[bytes]) -> None:
	"""Unlocks before closing: Windows frees a lock it finds on a closed handle only when it gets to it."""
	try:
		if sys.platform == 'win32':
			import msvcrt

			handle.seek(0)
			msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
		else:
			import fcntl

			fcntl.flock(handle, fcntl.LOCK_UN)
	finally:
		handle.close()
