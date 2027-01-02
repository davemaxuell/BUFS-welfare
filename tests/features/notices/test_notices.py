"""Tests for the notice service. Boards are in-memory readers and the judge is a fake that records its calls; no test opens a
socket or calls Gemini, and every test works in its own temporary home."""

from __future__ import annotations

import asyncio
import functools
import json
import logging
import os
import subprocess
import sys
import threading
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import httpx2
import pytest

from app.core.ai.model import FLASH
from app.features import notices
from app.features.notices import _judge, _keeper, _sources, _state
from app.features.notices._judge import JudgeDown, NoVerdict
from app.features.notices._sources import Board, Gnuboard, Label, Listed, Pyxis, Unreadable, Web
from app.features.notices._state import GONE, KST, BoardId, Digest, NoticeKey, Page, Post, State, StateUnreadable, load, writing

NOW = datetime(2026, 12, 19, 10, 0, tzinfo=KST)
TODAY = NOW.date()
A1, A2, A3, A4 = (NoticeKey(f'fake.a:{i}') for i in range(1, 5))


def at(**delta: float) -> datetime:
	return NOW + timedelta(**delta)


def run(coro: Any) -> Any:
	return asyncio.run(coro)


class Crash(Exception):
	"""Stands for the process dying between two commits."""


class Site:
	"""A board's reader and its content, in memory. `pages[id]` is a Page, GONE, or an exception to raise."""

	def __init__(self, table: str, ko: str, en: str, size: int = 5) -> None:
		self.rows: list[Listed] = []
		self.pages: dict[str, Any] = {}
		self.size = size
		self.listed: list[int] = []
		self.opened: list[str] = []
		self.down: Exception | None = None  # the list will not load
		self.board = Board(BoardId(table), Label(ko, en), self)

	def post(self, native_id: str, title: str, days_ago: int = 1, pinned: bool = False) -> NoticeKey:
		self.rows.append(Listed(native_id, title, TODAY - timedelta(days=days_ago), pinned))
		self.pages[native_id] = Page(title=title, text=f'text of {title}', files=[], images=[])
		return NoticeKey(f'{self.board.id}:{native_id}')

	def edit(self, native_id: str, **changes: Any) -> None:
		self.pages[native_id] = self.pages[native_id].model_copy(update=changes)

	async def listing(self, web: Web, page: int, today: date) -> list[Listed]:
		self.listed.append(page)
		if self.down:
			raise self.down
		ordered = sorted(self.rows, key=lambda row: (not row.pinned, -row.posted.toordinal(), -int(row.native_id)))
		return ordered[(page - 1) * self.size : page * self.size]

	async def open(self, web: Web, native_id: str) -> Any:
		self.opened.append(native_id)
		page = self.pages[native_id]
		if isinstance(page, Exception):
			raise page
		return page

	def url(self, native_id: str) -> str:
		return f'https://{self.board.id}/{native_id}'

	def well_formed(self, native_id: str) -> bool:
		return native_id.isascii() and native_id.isdigit()


class Script:
	"""What the fake judge answers, and what it was asked."""

	def __init__(self) -> None:
		self.calls: list[tuple[str, Any]] = []
		self.limits: list[int] = []
		self.down: set[str] = set()  # methods that raise JudgeDown
		self.crash: set[str] = set()  # methods that raise Crash
		self.unusable: set[NoticeKey] = set()  # posts whose verdict is NoVerdict
		self.declined: set[NoticeKey] = set()  # posts the screen turns down
		self.ignore_limit = False
		self.importance: dict[NoticeKey, int] = {}
		self.verdicts: dict[NoticeKey, dict[str, Any]] = {}  # per post: Digest fields that replace the defaults
		self.ranking: Any = None  # a function of the picks, else most important first
		self.cost = 0.0  # what each answered call costs
		self.paid = 0.0

	def names(self) -> list[str]:
		return [name for name, _ in self.calls]

	def asked(self, name: str) -> list[Any]:
		return [detail for call, detail in self.calls if call == name]


class FakeJudge:
	def __init__(self, script: Script) -> None:
		self.script = script
		self.cost_usd = 0.0

	def _call(self, name: str, detail: Any) -> None:
		script = self.script
		script.calls.append((name, detail))
		if name in script.crash:
			raise Crash(name)
		if name in script.down:
			raise JudgeDown(name)
		self.cost_usd += script.cost
		script.paid += script.cost

	async def screen(self, new: list[Post], shown: Any, today: date, limit: int) -> list[NoticeKey]:
		self._call('screen', sorted(post.key for post in new))
		self.script.limits.append(limit)
		keys = [post.key for post in new if post.key not in self.script.declined]
		return keys if self.script.ignore_limit else keys[:limit]

	async def judge(self, post: Post, page: Page, images: list[Any], today: date) -> Digest:
		script = self.script
		self._call('judge', post.key)
		if post.key in script.unusable:
			raise NoVerdict(post.key)
		fields = {
			'for_students': True,
			'importance': script.importance.get(post.key, 5),
			'audience': 'all',
			'title_en': f'EN {page.title}',
			'deadline': None,
			**script.verdicts.get(post.key, {}),
		}
		return Digest(**fields)

	async def rank(self, picks: list[Any], today: date) -> list[NoticeKey]:
		self._call('rank', [pick.post.key for pick in picks])
		if self.script.ranking:
			return self.script.ranking(picks)
		return [pick.post.key for pick in sorted(picks, key=lambda pick: -pick.digest.importance)]


class World:
	def __init__(self, home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
		self.home, self.script, self._patch = home, Script(), monkeypatch
		self.a = Site('fake.a', '가', 'A')
		self.sites: list[Site] = []
		monkeypatch.setattr(_keeper, 'Judge', lambda: FakeJudge(self.script))
		self.use(self.a)

	def use(self, *sites: Site) -> None:
		"""The boards the service knows from now on."""
		self.sites = list(sites)
		self._patch.setattr(_keeper, 'BOARDS', tuple(site.board for site in sites))
		self._patch.setattr(_sources, 'BY_ID', {site.board.id: site.board for site in sites})

	def tick(self, **kwargs: Any) -> notices.Report:
		return run(notices.tick(self.home, **kwargs))

	def keys(self, now: datetime) -> list[str]:
		return [item['key'] for item in notices.view(self.home, now)['items']]

	def state(self) -> State:
		return load(self.home)


@pytest.fixture
def w(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> World:
	return World(tmp_path / 'home', monkeypatch)


def settled(w: World) -> None:
	"""Two notices judged and ranked, the more important one (A2) first. The fake judge's call log is then empty."""
	w.script.importance = {A1: 6, A2: 9}
	w.a.post('1', 'Scholarship', days_ago=1)
	w.a.post('2', 'Bus', days_ago=2)
	assert w.tick(now=NOW).outcome == 'worked'
	assert w.keys(NOW) == [A2, A1]
	w.script.calls.clear()
	w.a.opened.clear()
	w.a.listed.clear()


# ───────────────────────────────────────────── 1-3: the ordinary ticks


def test_first_tick_screens_judges_ranks_and_the_panel_follows_the_ranking(w: World) -> None:
	w.script.importance = {A1: 6, A2: 9}
	w.script.declined = {NoticeKey('fake.a:3')}
	w.a.post('1', 'Scholarship', days_ago=1)
	w.a.post('2', 'Bus', days_ago=2)
	w.a.post('3', 'Lunch menu', days_ago=3)
	w.script.verdicts = {A1: {'deadline': TODAY + timedelta(days=5)}}

	report = w.tick(now=NOW)

	assert (report.outcome, report.found, report.judged) == ('worked', 3, 2)
	assert w.script.asked('screen') == [[A1, A2, NoticeKey('fake.a:3')]]
	assert sorted(w.script.asked('judge')) == [A1, A2]
	assert [sorted(keys) for keys in w.script.asked('rank')] == [[A1, A2]]
	assert w.script.names().count('screen') == 1 and w.script.names().count('rank') == 1
	assert notices.view(w.home, NOW) == {
		'checked_at': NOW.isoformat(),
		'checking': False,
		'items': [
			{
				'key': A2,
				'url': 'https://fake.a/2',
				'board': {'ko': '가', 'en': 'A'},
				'title': {'ko': 'Bus', 'en': 'EN Bus'},
				'posted': (TODAY - timedelta(days=2)).isoformat(),
				'deadline': None,
				'closes_at': None,
				'next_steps': [],
			},
			{
				'key': A1,
				'url': 'https://fake.a/1',
				'board': {'ko': '가', 'en': 'A'},
				'title': {'ko': 'Scholarship', 'en': 'EN Scholarship'},
				'posted': (TODAY - timedelta(days=1)).isoformat(),
				'deadline': (TODAY + timedelta(days=5)).isoformat(),
				'closes_at': None,
				'next_steps': [],
			},
		],
		'standby': [],
	}


def test_the_screen_is_asked_for_more_when_a_backlog_arrives(w: World) -> None:
	for i in range(3):
		w.a.post(str(i), f'recent {i}', days_ago=1)
	w.tick(now=NOW)
	assert w.script.limits == [8]

	w.script.limits.clear()
	big = Site('fake.b', '나', 'B', size=100)
	for i in range(31):
		big.post(str(i), f'backlog {i}', days_ago=1)
	w.use(w.a, big)
	w.tick(now=at(hours=2))
	assert w.script.limits == [12]


def test_a_second_tick_with_nothing_changed_is_idle_and_touches_nothing(w: World) -> None:
	settled(w)
	before = (w.home / 'state.json').read_bytes()

	report = w.tick(now=at(minutes=5))

	assert report == notices.Report(outcome='idle')
	assert w.script.calls == [] and w.a.listed == [] and w.a.opened == []
	assert (w.home / 'state.json').read_bytes() == before


def test_now_reopens_every_page_and_reads_every_list_but_asks_the_judge_nothing(w: World) -> None:
	settled(w)
	shown = w.keys(NOW)

	report = w.tick(now=at(minutes=5), force=True)

	assert report.outcome == 'worked' and (report.found, report.edited, report.removed, report.judged) == (0, 0, 0, 0)
	assert sorted(w.a.opened) == ['1', '2']
	assert w.a.listed == [1, 2]  # page 2 is empty, which is what ends the paging
	assert w.script.calls == []
	assert w.keys(at(minutes=5)) == shown


def test_boards_shown_notices_and_standbys_are_each_looked_at_at_their_own_pace(w: World) -> None:
	w.script.ignore_limit = True
	for i in range(1, 13):
		w.script.importance[w.a.post(str(i), f'post {i}', days_ago=i)] = max(1, 11 - i)
	w.tick(now=NOW)
	shown, standby = [str(i) for i in range(1, 11)], ['11', '12']

	def looks(now: datetime) -> tuple[bool, list[str]]:
		"""Whether the tick read the board's list, and which notices it opened."""
		w.a.listed.clear()
		w.a.opened.clear()
		w.tick(now=now)
		return bool(w.a.listed), sorted(w.a.opened, key=int)

	assert looks(at(hours=2, minutes=59)) == (False, [])
	assert looks(at(hours=3)) == (True, [])
	assert looks(at(hours=3, minutes=59)) == (False, [])
	assert looks(at(hours=4)) == (False, shown)
	assert looks(at(hours=11, minutes=59)) == (True, shown)
	assert looks(at(hours=12)) == (False, standby)


# ───────────────────────────────────────────── 4-8: kept notices and failing pages


def test_an_edit_that_leaves_the_standing_alone_is_judged_again_without_a_ranking(w: World) -> None:
	settled(w)
	w.a.edit('1', title='Scholarship (updated)', text='new rules')

	report = w.tick(now=at(hours=5))

	assert report.edited == 1
	assert w.script.calls == [('judge', A1)]
	items = notices.view(w.home, at(hours=5))['items']
	assert [item['key'] for item in items] == [A2, A1]
	assert items[1]['title'] == {'ko': 'Scholarship (updated)', 'en': 'EN Scholarship (updated)'}

	w.script.calls.clear()
	assert w.tick(now=at(hours=5, minutes=5)).outcome == 'idle'
	assert w.script.calls == []


def test_an_edit_that_moves_the_deadline_asks_for_a_new_ranking(w: World) -> None:
	settled(w)
	w.a.edit('1', text='the deadline moved')
	w.script.verdicts = {A1: {'deadline': TODAY + timedelta(days=9)}}

	w.tick(now=at(hours=5))

	assert [name for name, _ in w.script.calls] == ['judge', 'rank']
	assert sorted(w.script.asked('rank')[0]) == [A1, A2]
	assert notices.view(w.home, at(hours=5))['items'][1]['deadline'] == (TODAY + timedelta(days=9)).isoformat()


def test_the_new_title_shows_before_its_verdict_and_the_edit_survives_a_judge_outage(w: World) -> None:
	settled(w)
	w.a.edit('1', title='Scholarship (updated)')
	w.script.down = {'judge'}

	w.tick(now=at(hours=5))

	item = notices.view(w.home, at(hours=5))['items'][1]
	assert item['key'] == A1
	assert item['title'] == {'ko': 'Scholarship (updated)', 'en': 'EN Scholarship'}

	w.script.down = set()
	w.script.calls.clear()
	w.tick(now=at(hours=5, minutes=11))

	assert w.script.calls == [('judge', A1)]
	assert notices.view(w.home, at(hours=5, minutes=11))['items'][1]['title']['en'] == 'EN Scholarship (updated)'


def test_an_edit_judged_not_for_students_takes_the_notice_off_the_panel(w: World) -> None:
	settled(w)
	w.a.edit('1', text='now only for staff')
	w.script.verdicts = {A1: {'for_students': False}}

	w.tick(now=at(hours=5))

	assert w.keys(at(hours=5)) == [A2]
	assert w.script.calls == [('judge', A1)]


def test_a_removed_notice_leaves_without_a_judge_call(w: World) -> None:
	settled(w)
	w.a.pages['1'] = GONE
	w.a.rows = [row for row in w.a.rows if row.native_id != '1']

	report = w.tick(now=at(hours=5))

	assert report.removed == 1
	assert w.keys(at(hours=5)) == [A2]
	assert w.script.calls == []
	assert w.tick(now=at(hours=10)).removed == 0 and w.keys(at(hours=10)) == [A2]


def test_a_kept_notice_whose_page_will_not_open_stays(w: World) -> None:
	settled(w)
	w.a.pages['1'] = Unreadable('boom')

	report = w.tick(now=at(hours=5))

	assert len(report.trouble) == 1 and A1 in report.trouble[0]
	assert w.keys(at(hours=5)) == [A2, A1]
	assert w.script.calls == []


def test_a_new_post_whose_page_will_not_open_waits_in_the_inbox_and_is_judged_when_it_opens(w: World) -> None:
	settled(w)
	w.a.post('4', 'Exam schedule', days_ago=0)
	w.a.pages['4'] = Unreadable('boom')
	first = at(hours=3, minutes=10)

	w.tick(now=first)

	assert w.script.calls == [('screen', [A4])]
	(lead,) = w.state().inbox
	assert lead.post.key == A4 and lead.retry_at is not None and lead.retry_at > first
	assert w.keys(first) == [A2, A1]

	assert w.tick(now=first + timedelta(minutes=10)).outcome == 'idle'
	assert w.a.opened.count('4') == 1

	w.a.pages['4'] = Page(title='Exam schedule', text='dates', files=[], images=[])
	w.tick(now=first + timedelta(minutes=31))

	assert [name for name, _ in w.script.calls] == ['screen', 'judge', 'rank']
	assert w.script.asked('judge') == [A4]
	assert A4 in w.keys(first + timedelta(minutes=31))
	assert w.state().inbox == []


# ───────────────────────────────────────────── 9-10: the judge


def test_when_gemini_is_down_nothing_is_charged_the_leads_wait_and_the_judge_rests(w: World) -> None:
	settled(w)
	w.script.cost = 0.01
	w.a.post('4', 'Exam schedule', days_ago=0)
	w.script.down = {'judge'}
	first = at(hours=3, minutes=10)

	w.tick(now=first)

	state = w.state()
	(lead,) = state.inbox
	assert (lead.post.key, lead.shortlisted, lead.tries) == (A4, True, 0)
	assert state.judge.failures == 1 and state.judge.rest_until == first + timedelta(minutes=10)
	assert state.judge.total_usd == pytest.approx(0.01)  # the screen was answered; the failed judge call cost nothing
	assert w.keys(first) == [A2, A1]

	w.script.down = set()
	w.script.calls.clear()
	assert w.tick(now=first + timedelta(minutes=5)).outcome == 'idle'
	assert w.script.calls == []

	w.tick(now=first + timedelta(minutes=11))
	assert [name for name, _ in w.script.calls] == ['judge', 'rank']
	assert A4 in w.keys(first + timedelta(minutes=11))
	assert w.state().judge.failures == 0 and w.state().judge.rest_until is None


def test_a_post_the_model_cannot_judge_is_charged_and_given_up_after_two_tries(w: World) -> None:
	settled(w)
	w.a.post('4', 'Scan only', days_ago=0)
	w.script.unusable = {A4}
	first = at(hours=3, minutes=10)

	w.tick(now=first)
	assert w.state().inbox[0].tries == 1 and w.state().judge.failures == 0

	w.tick(now=first + timedelta(minutes=1))
	assert w.state().inbox == []
	assert w.script.asked('judge') == [A4, A4]
	assert w.keys(first) == [A2, A1]


def test_each_failure_in_a_row_doubles_the_rest_up_to_six_hours(w: World) -> None:
	settled(w)
	w.a.post('4', 'Exam schedule', days_ago=0)
	w.script.down = {'judge'}
	when = at(hours=3, minutes=10)
	waits = []
	for _ in range(7):
		w.tick(now=when)
		rest_until = w.state().judge.rest_until
		assert rest_until is not None
		waits.append(rest_until - when)
		when = rest_until

	assert waits == [timedelta(minutes=m) for m in (10, 20, 40, 80, 160, 320)] + [timedelta(hours=6)]


def test_a_lead_for_a_post_older_than_30_days_is_dropped_however_it_got_stuck(w: World) -> None:
	w.a.post('1', 'Old news', days_ago=25)
	w.script.down = {'judge'}
	w.tick(now=NOW)
	assert [lead.post.key for lead in w.state().inbox] == [A1]

	w.script.down = set()
	w.script.calls.clear()
	w.tick(now=at(days=10))

	assert w.state().inbox == [] and w.keys(at(days=10)) == []
	assert w.script.calls == []


def test_an_edit_to_a_kept_notice_is_still_judged_when_the_post_is_older_than_30_days(w: World) -> None:
	w.a.post('1', 'Long scholarship', days_ago=29)
	w.script.verdicts = {A1: {'deadline': TODAY + timedelta(days=60)}}
	w.tick(now=NOW)
	assert w.keys(NOW) == [A1]
	w.a.edit('1', text='new terms')
	w.script.down = {'judge'}
	w.tick(now=at(days=3))
	w.script.down = set()
	w.script.calls.clear()

	w.tick(now=at(days=3, minutes=11))

	assert w.script.calls == [('judge', A1)]


@pytest.mark.parametrize(
	('answer', 'expected'),
	[
		pytest.param([], [A2, A1, A4], id='names-nothing'),
		pytest.param([NoticeKey('nobody:9')], [A2, A1, A4], id='unknown-keys'),
		pytest.param([A4], [A4, A2, A1], id='names-only-the-new-one'),
	],
)
def test_a_ranking_that_names_too_little_reorders_what_it_names_and_loses_nothing(
	w: World, answer: list[str], expected: list[str]
) -> None:
	settled(w)
	w.a.post('4', 'Exam schedule', days_ago=0)
	w.script.ranking = lambda picks: answer
	first = at(hours=3, minutes=10)

	w.tick(now=first)

	assert w.keys(first) == expected
	w.script.calls.clear()
	assert w.tick(now=first + timedelta(minutes=10)).outcome == 'idle'
	assert w.script.calls == []


# ───────────────────────────────────────────── 11: one writer


def test_a_tick_that_finds_the_writer_taken_changes_nothing_and_says_busy(w: World) -> None:
	w.a.post('1', 'Scholarship')
	with writing(w.home) as writer:
		assert writer is not None
		report = w.tick(now=NOW)
		assert report == notices.Report(outcome='busy')
	assert not (w.home / 'state.json').exists()
	assert w.a.listed == [] and w.script.calls == []

	assert w.tick(now=NOW).outcome == 'worked'
	assert w.keys(NOW) == [A1]


def test_a_second_writer_in_one_process_is_refused_and_the_lock_is_released_after(tmp_path: Path) -> None:
	with writing(tmp_path) as first:
		assert first is not None
		with writing(tmp_path) as second:
			assert second is None
	with writing(tmp_path) as third:
		assert third is not None


def test_a_process_holding_the_writer_makes_ticks_here_busy_until_it_dies(w: World) -> None:
	code = 'import sys\nfrom pathlib import Path\nfrom app.features.notices._state import writing\nwith writing(Path(sys.argv[1])) as w:\n\tprint(w is not None, flush=True)\n\tsys.stdin.readline()\n'
	env = {**os.environ, 'PYTHONPATH': os.pathsep.join(path for path in sys.path if path)}
	holder = subprocess.Popen(
		[sys.executable, '-c', code, str(w.home)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, env=env
	)
	try:
		assert holder.stdout is not None and holder.stdout.readline().strip() == 'True'
		w.a.post('1', 'Scholarship')
		assert w.tick(now=NOW).outcome == 'busy'
		assert w.a.listed == []
		holder.kill()
		holder.wait(timeout=10)
		# Windows frees a dead process's locks soon, not at once.
		deadline = time.monotonic() + 5
		while (outcome := w.tick(now=NOW).outcome) == 'busy' and time.monotonic() < deadline:
			time.sleep(0.1)
		assert outcome == 'worked'
	finally:
		holder.kill()
		holder.wait(timeout=10)


def test_a_working_mark_left_by_a_dead_tick_stops_showing_as_checking(w: World) -> None:
	with writing(w.home) as writer:
		assert writer is not None
		run(writer.apply(State.working, NOW))

	assert notices.view(w.home, NOW + timedelta(minutes=5))['checking'] is True
	assert notices.view(w.home, NOW + timedelta(minutes=16))['checking'] is False


class SlowDisk:
	"""A disk that keeps every save waiting until `go` is set."""

	def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
		self.asked, self.go = threading.Event(), threading.Event()
		fsync = os.fsync

		def wait(handle: int) -> None:
			self.asked.set()
			assert self.go.wait(5), 'nothing else ran while the disk was busy'
			fsync(handle)

		monkeypatch.setattr(os, 'fsync', wait)

	async def reached(self) -> None:
		assert await asyncio.to_thread(self.asked.wait, 5)


def test_the_server_goes_on_while_the_disk_saves(w: World, monkeypatch: pytest.MonkeyPatch) -> None:
	disk = SlowDisk(monkeypatch)
	key = w.a.post('1', 'Scholarship')

	async def work() -> str:
		ticking = asyncio.create_task(notices.tick(w.home, now=NOW))
		await disk.reached()
		disk.go.set()
		return (await ticking).outcome

	assert run(work()) == 'worked'
	assert key in w.state().seen


@pytest.mark.parametrize('stops', [1, 2])
def test_a_tick_that_is_stopped_while_the_disk_saves_still_ends_its_file_before_another_may_write(
	w: World, monkeypatch: pytest.MonkeyPatch, stops: int
) -> None:
	"""A server that stops can cancel a tick twice: once itself, and once more when Python ends the program."""
	disk = SlowDisk(monkeypatch)

	async def work() -> None:
		ticking = asyncio.create_task(notices.tick(w.home, now=NOW))
		await disk.reached()
		threading.Timer(0.3, disk.go.set).start()
		for _ in range(stops):
			ticking.cancel()
			await asyncio.sleep(0.01)
			if not disk.go.is_set():
				with writing(w.home) as other:
					assert other is None
		with pytest.raises(asyncio.CancelledError):
			await ticking

	run(work())
	assert w.state().working_since is None
	assert {path.name for path in w.home.iterdir()} == {'state.json', 'writer.lock'}
	assert w.tick(now=NOW).outcome == 'worked'


# ───────────────────────────────────────────── 12: the cursor


def test_a_post_listed_again_is_not_new_and_a_post_the_screen_declined_stays_declined(w: World) -> None:
	w.script.declined = {A3}
	w.a.post('1', 'Scholarship')
	w.a.post('3', 'Lunch menu')
	w.tick(now=NOW)
	w.script.calls.clear()

	report = w.tick(now=at(hours=2), force=True)

	assert report.found == 0
	assert w.script.calls == []
	assert w.state().inbox == []


@pytest.mark.parametrize(('days_ago', 'offered'), [(30, True), (31, False)])
def test_only_posts_from_the_last_30_days_are_ever_new(w: World, days_ago: int, offered: bool) -> None:
	w.a.post('1', 'Fresh', days_ago=1)
	old = w.a.post('2', 'Old', days_ago=days_ago)
	w.a.post('9', 'Pinned since last year', days_ago=300, pinned=True)

	w.tick(now=NOW)

	screened = w.script.asked('screen')[0]
	assert (old in screened) is offered
	assert NoticeKey('fake.a:9') not in screened and A1 in screened


def test_the_same_rows_taken_twice_change_nothing_but_the_board_mark() -> None:
	board = BoardId('fake.a')
	posts = [
		Post(key=NoticeKey('fake.a:1'), board=board, native_id='1', title='x', posted=TODAY - timedelta(days=2)),
		Post(key=NoticeKey('fake.a:2'), board=board, native_id='2', title='y', posted=TODAY - timedelta(days=60)),
	]
	once = State().took(board, posts, NOW)
	twice = once.took(board, posts, at(hours=1))

	assert [lead.post.key for lead in once.inbox] == ['fake.a:1']
	assert twice.model_copy(update={'boards': once.boards}) == once
	assert twice.boards[board].read_at == at(hours=1)


def test_paging_goes_back_to_30_days_and_not_past_it(w: World) -> None:
	w.a.size = 2
	w.a.post('1', 'a', days_ago=1)
	w.a.post('2', 'b', days_ago=2)
	w.a.post('3', 'c', days_ago=3)
	w.a.post('4', 'd', days_ago=40)
	w.a.post('5', 'e', days_ago=41)

	report = w.tick(now=NOW)

	assert report.found == 3
	assert w.a.listed == [1, 2]


def test_a_pinned_old_row_does_not_end_the_paging_and_is_not_offered(w: World) -> None:
	w.a.size = 2
	w.a.post('9', 'Pinned guide', days_ago=100, pinned=True)
	for i in (1, 2, 3):
		w.a.post(str(i), f'post {i}', days_ago=i)

	report = w.tick(now=NOW)

	assert report.found == 3
	assert w.a.listed == [1, 2, 3]


def test_paging_stops_at_three_pages(w: World) -> None:
	w.a.size = 2
	for i in range(1, 8):
		w.a.post(str(i), f'post {i}', days_ago=1)

	report = w.tick(now=NOW)

	assert w.a.listed == [1, 2, 3]
	assert report.found == 6


def test_a_board_that_listed_posts_and_now_lists_none_is_a_failure_not_quiet(w: World) -> None:
	w.a.post('1', 'Scholarship')
	w.tick(now=NOW)
	w.a.rows.clear()

	report = w.tick(now=at(hours=2), force=True)

	mark = w.state().boards[BoardId('fake.a')]
	assert mark.failures == 1 and mark.read_at == NOW and mark.tried_at == at(hours=2)
	assert len(report.trouble) == 1 and 'fake.a' in report.trouble[0]
	assert notices.view(w.home, at(hours=2))['checked_at'] == NOW.isoformat()  # an outage does not move checked_at
	assert w.keys(at(hours=2)) == [A1]


def test_an_empty_board_is_quiet_the_first_time_it_is_read(w: World) -> None:
	w.a.post('1', 'Scholarship')
	empty = Site('fake.b', '나', 'B')
	w.use(w.a, empty)

	report = w.tick(now=NOW)

	assert report.trouble == []
	assert w.state().boards[BoardId('fake.b')].failures == 0
	assert notices.view(w.home, NOW)['checked_at'] == NOW.isoformat()


def test_a_board_that_will_not_load_waits_longer_each_time_and_does_not_hold_back_the_others(w: World) -> None:
	other = Site('fake.b', '나', 'B')
	other.post('7', 'Dorm notice')
	w.use(w.a, other)
	w.a.down = Unreadable('site down')

	w.tick(now=NOW)

	assert w.keys(NOW) == [NoticeKey('fake.b:7')]
	assert w.state().boards[BoardId('fake.a')].failures == 1
	assert notices.view(w.home, NOW)['checked_at'] is None  # not every board has been read

	w.tick(now=at(hours=3, minutes=30))  # fake.b is due again; fake.a, after one failure, waits 6 h and not 3 h
	assert w.a.listed == [1]
	w.tick(now=at(hours=6, minutes=1))
	assert w.a.listed == [1, 1]
	assert w.state().boards[BoardId('fake.a')].failures == 2

	w.a.down = None
	w.a.post('1', 'Scholarship')
	w.tick(now=at(hours=12, minutes=2))  # two failures: 6 h after 6:01, the longest wait
	assert w.state().boards[BoardId('fake.a')].failures == 0
	assert A1 in w.keys(at(hours=12, minutes=2))


# ───────────────────────────────────────────── 13: crashes


def test_a_crash_between_commits_resumes_from_the_committed_inbox_without_screening_again(w: World) -> None:
	w.a.post('1', 'Scholarship', days_ago=1)
	w.a.post('2', 'Bus', days_ago=2)
	w.script.crash = {'judge'}

	with pytest.raises((Crash, ExceptionGroup)):
		w.tick(now=NOW)

	state = w.state()
	assert sorted(lead.post.key for lead in state.inbox) == [A1, A2] and all(lead.shortlisted for lead in state.inbox)
	assert state.working_since is None
	assert w.script.names().count('screen') == 1

	w.script.crash = set()
	w.script.calls.clear()
	w.tick(now=at(minutes=1))

	assert 'screen' not in w.script.names()
	assert sorted(w.script.asked('judge')) == [A1, A2]
	assert sorted(w.keys(at(minutes=1))) == [A1, A2]
	assert w.state().inbox == []


def test_a_crash_while_ranking_keeps_the_verdicts_and_asks_for_the_ranking_again(w: World) -> None:
	w.a.post('1', 'Scholarship', days_ago=1)
	w.script.crash = {'rank'}
	w.a.post('2', 'Bus', days_ago=2)

	with pytest.raises(Crash):
		w.tick(now=NOW)

	assert sorted(key for key in w.keys(NOW)) == [A1, A2]
	w.script.crash = set()
	w.script.calls.clear()
	w.tick(now=at(minutes=1))
	assert w.script.names() == ['rank']


# ───────────────────────────────────────────── 14: a broken state file


@pytest.mark.parametrize('text', ['{"version": 2, "inbox": [', '{"ranked": [], "last_id": {}}', '[]'])
def test_a_state_file_that_does_not_validate_is_refused_everywhere_and_left_alone(w: World, text: str) -> None:
	w.home.mkdir(parents=True)
	path = w.home / 'state.json'
	path.write_text(text, encoding='utf-8')
	w.a.post('1', 'Scholarship')

	with pytest.raises(StateUnreadable):
		load(w.home)
	with pytest.raises(StateUnreadable):
		notices.view(w.home, NOW)
	with pytest.raises(StateUnreadable):
		w.tick(now=NOW)
	with pytest.raises(StateUnreadable):
		w.tick(now=NOW, force=True)

	with pytest.raises(StateUnreadable):  # and the lock was let go, or this would say busy
		w.tick(now=NOW, force=True)
	assert path.read_text(encoding='utf-8') == text
	assert w.a.listed == [] and w.script.calls == []


def test_a_server_that_was_off_or_asleep_reads_the_overdue_boards_as_soon_as_it_starts(
	w: World, monkeypatch: pytest.MonkeyPatch
) -> None:
	settled(w)

	async def start() -> None:
		looked = asyncio.Event()

		async def listing(web: Web, page: int, today: date) -> list[Listed]:
			looked.set()
			return []

		monkeypatch.setattr(w.a, 'listing', listing)
		keeping = asyncio.create_task(notices.keep(w.home))
		await asyncio.wait_for(looked.wait(), 5)  # far less than the 10 minutes between two looks
		keeping.cancel()

	run(start())


def test_keep_goes_on_ticking_when_the_state_file_is_broken(
	w: World, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
	w.home.mkdir(parents=True)
	(w.home / 'state.json').write_text('nonsense', encoding='utf-8')
	monkeypatch.setattr(_keeper, 'TICK_EVERY', timedelta(milliseconds=20))

	with caplog.at_level(logging.ERROR, logger='notices'), pytest.raises(asyncio.TimeoutError):
		run(asyncio.wait_for(notices.keep(w.home), 0.3))

	assert len([record for record in caplog.records if 'does not validate' in record.getMessage()]) >= 2


class Enough(BaseException):
	"""Ends keep(), which goes on after every Exception."""


def test_keep_goes_on_after_the_model_failed_on_one_notice(w: World, monkeypatch: pytest.MonkeyPatch) -> None:
	"""With the real judge. Its library stops a task that something has marked as cancelled, and a fake judge does not."""
	from pydantic_ai.exceptions import ModelHTTPError
	from pydantic_ai.messages import ModelResponse, TextPart
	from pydantic_ai.models.function import FunctionModel

	w.a.post('1', 'Scholarship', days_ago=1)
	w.a.post('2', 'Bus', days_ago=2)
	verdict = Digest(for_students=True, importance=7, audience='all', title_en='EN', deadline=None)
	replies = {
		'Shortlist': {'keys': [A1, A2]},
		'Digest': verdict.model_dump(mode='json'),
		'Ranking': {'keys': [A2, A1], 'notes': ''},
	}
	busy = [ModelHTTPError(503, 'm', 'busy')]

	async def answer(messages: Any, info: Any) -> Any:
		asked = info.model_request_parameters.output_object.name
		if asked == 'Digest' and busy:
			raise busy.pop()
		return ModelResponse(parts=[TextPart(json.dumps(replies[asked]))])

	times = iter((NOW, at(minutes=11)))  # the second look comes after the judge's rest of 10 minutes
	tick = _keeper.tick

	async def timed(home: Path) -> notices.Report:
		if (now := next(times, None)) is None:
			raise Enough
		return await tick(home, now=now)

	monkeypatch.setattr(_judge, 'public_model', lambda: FunctionModel(answer, model_name=FLASH))
	monkeypatch.setattr(_keeper, 'Judge', _judge.Judge)
	monkeypatch.setattr(_keeper, 'tick', timed)
	monkeypatch.setattr(_keeper, 'TICK_EVERY', timedelta(0))

	with pytest.raises(Enough):
		run(notices.keep(w.home))

	assert not busy and w.keys(at(minutes=11)) == [A2, A1]
	assert w.state().judge.failures == 0


def test_the_command_line_reports_a_broken_state_file_and_exits_1(tmp_path: Path) -> None:
	(tmp_path / 'state.json').write_text('nonsense', encoding='utf-8')
	env = {**os.environ, 'PYTHONPATH': os.pathsep.join(path for path in sys.path if path), 'NOTICES_HOME': str(tmp_path)}

	done = subprocess.run([sys.executable, '-m', 'app.features.notices'], env=env, capture_output=True, text=True, timeout=60)

	assert done.returncode == 1 and 'does not validate' in done.stderr


# ───────────────────────────────────────────── 15: the daily budget


def test_no_paid_call_is_made_once_the_day_has_spent_its_budget_and_the_next_day_starts_clean(w: World) -> None:
	w.script.cost = 0.35
	for i in (1, 2, 3):
		w.a.post(str(i), f'post {i}', days_ago=i)

	w.tick(now=NOW)

	assert w.state().judge.today_usd >= 1.0
	assert w.script.names().count('screen') == 1 and w.script.names().count('judge') == 2
	assert 'rank' not in w.script.names()
	paid = len(w.script.calls)

	assert w.tick(now=at(minutes=30)).outcome == 'idle'
	w.tick(now=at(hours=3), force=True)  # a check by hand skips the rest, never the budget
	assert len(w.script.calls) == paid

	tomorrow = at(days=1, hours=1)
	w.tick(now=tomorrow)

	assert len(w.script.calls) > paid
	assert w.state().judge.day == tomorrow.date()
	assert w.state().judge.today_usd < w.state().judge.total_usd


# ───────────────────────────────────────────── the panel over time and over registry changes


def test_a_closed_notice_leaves_the_panel_at_midnight_and_the_next_standby_moves_up(w: World) -> None:
	w.script.ignore_limit = True
	for i in range(1, 13):
		key = w.a.post(str(i), f'post {i}', days_ago=i)
		w.script.importance[key] = max(1, 11 - i)
	w.script.verdicts = {A2: {'deadline': TODAY + timedelta(days=1)}}
	w.tick(now=NOW)
	before = (w.home / 'state.json').read_bytes()

	assert w.keys(NOW) == [NoticeKey(f'fake.a:{i}') for i in range(1, 11)]
	assert w.keys(at(days=1)) == [NoticeKey(f'fake.a:{i}') for i in range(1, 11)]
	assert w.keys(at(days=2)) == [NoticeKey(f'fake.a:{i}') for i in (1, 3, 4, 5, 6, 7, 8, 9, 10, 11)]
	assert [item['key'] for item in notices.view(w.home, NOW)['standby']] == ['fake.a:11', 'fake.a:12']
	assert [item['key'] for item in notices.view(w.home, at(days=2))['standby']] == ['fake.a:12']
	assert (w.home / 'state.json').read_bytes() == before


def test_a_board_taken_out_of_the_registry_takes_its_notices_with_it(w: World) -> None:
	other = Site('fake.b', '나', 'B')
	other.post('7', 'Dorm notice', days_ago=1)
	w.a.post('1', 'Scholarship', days_ago=2)
	w.use(w.a, other)
	w.tick(now=NOW)
	assert sorted(w.keys(NOW)) == sorted([A1, NoticeKey('fake.b:7')])
	w.a.listed.clear()
	w.a.opened.clear()

	w.use(other)

	assert w.keys(NOW) == [NoticeKey('fake.b:7')]
	w.tick(now=at(hours=5))
	assert w.keys(at(hours=5)) == [NoticeKey('fake.b:7')]
	assert [pick.post.key for pick in w.state().lineup] == [NoticeKey('fake.b:7')]
	assert w.a.listed == [] and w.a.opened == []


# ───────────────────────────────────────────── the sources (no network)


GNU_LIST = """<table>
<tr class="bo_notice"><td><a href="/bbs/board.php?bo_table=notice_uni&amp;wr_id=10&amp;page=2" class="view-link"> Pinned &amp; guide </a>
<span class="date">2026.12.01</span></td></tr>
<tr class=""><td><a href="/bbs/board.php?bo_table=notice_uni&amp;wr_id=11&amp;page=2" class="view-link">Today post</a>
<span class="date">10:20</span></td></tr>
<tr class=""><td><a href="/bbs/board.php?bo_table=notice_uni&amp;wr_id=7" class="view-link">Older post</a>
<span class="date">2026. 12. 3</span></td></tr>
<tr class=""><td>no link here</td></tr>
</table>"""
GNU_POST = """<html><div id="bo_v_title"><h1>Hello &amp; welcome</h1></div>
<section class="fileDownload"><a href="/f">form.hwp</a></section>
<div id="bo_v_con"><p>Body text</p><img src="/data/a.png"><img src="https://elsewhere.example/b.png"></div>
<section id="bo_v_info">views 12</section></html>"""


def mock_web(handler: Any) -> Any:
	return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_a_gnuboard_reader_turns_markup_into_posts_pages_and_gone() -> None:
	pages = {'/bbs/board.php': GNU_LIST}
	seen: list[httpx.URL] = []

	def handler(request: httpx.Request) -> httpx.Response:
		seen.append(request.url)
		if request.url.params.get('wr_id') == '5':
			return httpx.Response(200, text='<script>alert("글이 존재하지 않습니다")</script>')
		if request.url.params.get('wr_id') == '6':
			return httpx.Response(200, text='<html>maintenance</html>')
		return httpx.Response(200, text=GNU_POST if 'wr_id' in request.url.params else pages[request.url.path])

	reader = Gnuboard('https://www.example.test', 'notice_uni')

	async def go() -> None:
		async with mock_web(handler) as http:
			web = Web(http)
			assert await reader.listing(web, 2, date(2026, 12, 19)) == [
				Listed('10', 'Pinned & guide', date(2026, 12, 1), True),
				Listed('11', 'Today post', date(2026, 12, 19), False),
				Listed('7', 'Older post', date(2026, 12, 3), False),
			]
			assert dict(seen[0].params) == {'bo_table': 'notice_uni', 'page': '2'}
			page = await reader.open(web, '11')
			assert page == Page(
				title='Hello & welcome',
				text='Body text',
				files=['form.hwp'],
				images=['https://www.example.test/data/a.png'],
			)
			assert await reader.open(web, '5') == GONE
			with pytest.raises(Unreadable):
				await reader.open(web, '6')

	run(go())
	assert reader.url('11') == 'https://www.example.test/bbs/board.php?bo_table=notice_uni&wr_id=11'


def test_the_web_client_turns_every_failure_into_unreadable_and_spaces_requests_to_a_host(
	monkeypatch: pytest.MonkeyPatch,
) -> None:
	monkeypatch.setattr(_sources, 'GAP', 0.2)

	def handler(request: httpx.Request) -> httpx.Response:
		if request.url.path == '/boom':
			raise httpx.ConnectError('refused')
		return httpx.Response(404 if request.url.path == '/missing' else 200, text='ok')

	async def go() -> float:
		async with mock_web(handler) as http:
			web = Web(http)
			for path in ('/missing', '/boom'):
				with pytest.raises(Unreadable):
					await web.get(f'https://one.test{path}')
			start = time.monotonic()
			await asyncio.gather(*(web.get('https://one.test/a') for _ in range(3)))
			return time.monotonic() - start

	assert run(go()) >= 0.4 - 0.05  # three requests, two gaps


def test_images_are_kept_only_when_they_are_a_known_type_and_small_and_a_failed_one_is_skipped(
	monkeypatch: pytest.MonkeyPatch,
) -> None:
	monkeypatch.setattr(_sources, 'GAP', 0)

	def handler(request: httpx.Request) -> httpx.Response:
		kinds = {'/ok.png': 'image/png', '/page.html': 'text/html', '/big.png': 'image/png'}
		if request.url.path == '/gone.png':
			return httpx.Response(404)
		body = b'x' * (_sources.MAX_IMAGE_BYTES + 1 if request.url.path == '/big.png' else 10)
		return httpx.Response(200, content=body, headers={'content-type': kinds[request.url.path] + '; charset=x'})

	page = Page(
		title='t', text='', files=[], images=[f'https://one.test{p}' for p in ('/ok.png', '/page.html', '/big.png', '/gone.png')]
	)

	async def go() -> list[Any]:
		async with mock_web(handler) as http:
			return await Web(http).images(page)

	images = run(go())
	assert [(image.media_type, len(image.data)) for image in images] == [('image/png', 10)]


# ───────────────────────────────────────────── the judge's failure mapping (pydantic_ai test models, no Gemini)


def judge_over(monkeypatch: pytest.MonkeyPatch, model: Any) -> _judge.Judge:
	import browser_use

	class Chat:
		def __init__(self, name: str) -> None:
			pass

		def pydantic_model(self) -> Any:
			return model

	monkeypatch.setattr(browser_use, 'ChatGoogle', Chat, raising=False)
	return _judge.Judge()


def failing(error: Exception) -> Any:
	from pydantic_ai.models.function import FunctionModel

	def raise_it(messages: Any, info: Any) -> Any:
		raise error

	return FunctionModel(raise_it)


def new_post() -> Post:
	return Post(key=A1, board=BoardId('fake.a'), native_id='1', title='Scholarship', posted=TODAY, pinned=False)


PAGE = Page(title='Scholarship', text='apply by Friday', files=[], images=[])


@pytest.mark.parametrize(
	('error', 'expected'),
	[
		pytest.param(httpx.ConnectError('no route'), JudgeDown, id='network'),
		pytest.param(TimeoutError(), JudgeDown, id='timeout'),
	],
)
def test_the_judge_reports_an_unreachable_model_as_down(
	monkeypatch: pytest.MonkeyPatch, w: World, error: Exception, expected: type
) -> None:
	judge = judge_over(monkeypatch, failing(error))
	with pytest.raises(expected):
		run(judge.judge(new_post(), PAGE, [], TODAY))


@pytest.mark.parametrize('key', [pytest.param('', id='gemini'), pytest.param('fake-public', id='deepseek')])
@pytest.mark.parametrize('error', [httpx2.ConnectError('no route'), httpx2.ReadTimeout('too slow')], ids=['network', 'timeout'])
def test_a_provider_that_its_real_client_cannot_reach_is_down(
	monkeypatch: pytest.MonkeyPatch, w: World, error: Exception, key: str
) -> None:
	"""The real clients turn an error of the network into one of their own library, so a fake model cannot show it."""
	from pydantic_ai.models import override_allow_model_requests
	from pydantic_ai.providers.deepseek import DeepSeekProvider
	from pydantic_ai.providers.google import GoogleProvider

	def no_answer(request: Any) -> Any:
		raise error

	async def ask() -> None:
		async with httpx2.AsyncClient(transport=httpx2.MockTransport(no_answer), timeout=60) as http:
			for name, provider in (('deepseek.DeepSeekProvider', DeepSeekProvider), ('google.GoogleProvider', GoogleProvider)):
				monkeypatch.setattr(f'pydantic_ai.providers.{name}', functools.partial(provider, http_client=http))
			with override_allow_model_requests(True):
				await _judge.Judge().judge(new_post(), PAGE, [], TODAY)

	monkeypatch.setenv('DEEPSEEK_API_KEY', key)
	with pytest.raises(JudgeDown):
		run(ask())


def test_the_judge_tells_a_server_error_from_a_rejected_request(monkeypatch: pytest.MonkeyPatch, w: World) -> None:
	from pydantic_ai.exceptions import ModelHTTPError, UnexpectedModelBehavior

	with pytest.raises(JudgeDown):
		run(judge_over(monkeypatch, failing(ModelHTTPError(503, 'm', 'busy'))).judge(new_post(), PAGE, [], TODAY))
	with pytest.raises(NoVerdict):
		run(judge_over(monkeypatch, failing(ModelHTTPError(400, 'm', 'bad image'))).judge(new_post(), PAGE, [], TODAY))
	with pytest.raises(NoVerdict):
		run(judge_over(monkeypatch, failing(UnexpectedModelBehavior('garbled'))).judge(new_post(), PAGE, [], TODAY))


def test_a_screen_or_ranking_that_cannot_be_used_is_down_not_a_bad_post(monkeypatch: pytest.MonkeyPatch, w: World) -> None:
	from pydantic_ai.exceptions import UnexpectedModelBehavior

	judge = judge_over(monkeypatch, failing(UnexpectedModelBehavior('garbled')))
	with pytest.raises(JudgeDown):
		run(judge.screen([new_post()], [], TODAY, 8))
	with pytest.raises(JudgeDown):
		run(judge.rank([_pick()], TODAY))


def _pick() -> Any:
	return _state.Pick(
		post=new_post(),
		digest=Digest(for_students=True, importance=7, audience='all', title_en='Scholarship', deadline=None),
		fingerprint=PAGE.fingerprint,
		seen_at=NOW,
	)


def test_the_judge_answers_with_known_keys_in_the_models_order_and_prices_its_usage(
	monkeypatch: pytest.MonkeyPatch, w: World
) -> None:
	from pydantic_ai.models.test import TestModel

	picks = [_pick()]
	judge = judge_over(monkeypatch, TestModel(custom_output_args={'keys': ['nobody:1', A1, A1], 'notes': 'because'}))
	assert run(judge.rank(picks, TODAY)) == [A1]
	assert judge.cost_usd > 0

	judge = judge_over(monkeypatch, TestModel(custom_output_args={'keys': ['nobody:1'], 'notes': ''}))
	with pytest.raises(JudgeDown):
		run(judge.rank(picks, TODAY))

	judge = judge_over(monkeypatch, TestModel(custom_output_args={'keys': [A1, 'nobody:1', 'fake.a:2'], 'notes': ''}))
	post, other = new_post(), new_post().model_copy(update={'key': A2, 'native_id': '2'})
	assert run(judge.screen([post, other], [], TODAY, 1)) == [A1]


def test_the_prompts_name_the_board_in_korean_and_carry_the_background(monkeypatch: pytest.MonkeyPatch, w: World) -> None:
	from pydantic_ai.messages import ModelResponse, ToolCallPart
	from pydantic_ai.models.function import FunctionModel

	seen: list[Any] = []

	def spy(messages: Any, info: Any) -> Any:
		seen.append(messages)
		tool = info.output_tools[0]
		return ModelResponse(parts=[ToolCallPart(tool.name, {'keys': [A1]})])

	judge = judge_over(monkeypatch, FunctionModel(spy))
	run(judge.screen([new_post()], [_pick()], TODAY, 8))

	text = repr(seen[0])
	assert '가' in text and A1 in text and 'Scholarship' in text and 'Busan University of Foreign Studies' in text


def test_background_gives_a_kept_notice_with_its_page_and_never_fails_on_the_network(w: World) -> None:
	w.script.verdicts = {A1: {'deadline': TODAY + timedelta(days=5)}}
	w.a.post('1', 'Scholarship', days_ago=1)
	w.a.post('2', 'Bus', days_ago=2)
	w.tick(now=NOW)
	w.a.edit('1', title='Scholarship (page)', files=['form.hwp'])

	assert run(notices.background(A1, w.home)) == {
		'key': A1,
		'title': 'Scholarship (page)',
		'title_en': 'EN Scholarship',
		'url': 'https://fake.a/1',
		'board': '가',
		'board_en': 'A',
		'posted': (TODAY - timedelta(days=1)).isoformat(),
		'deadline': (TODAY + timedelta(days=5)).isoformat(),
		'closes_at': None,
		'next_steps': [],
		'text': 'text of Scholarship',
		'files': ['form.hwp'],
	}
	w.a.pages['99'] = GONE
	assert run(notices.background('fake.a:99', w.home)) is None
	assert run(notices.background('nobody:1', w.home)) is None

	for failure in (Unreadable('down'), GONE):
		w.a.pages['2'] = failure
		assert run(notices.background(A2, w.home)) == {
			'key': A2,
			'title': 'Bus',
			'title_en': 'EN Bus',
			'url': 'https://fake.a/2',
			'board': '가',
			'board_en': 'A',
			'posted': (TODAY - timedelta(days=2)).isoformat(),
			'deadline': None,
			'closes_at': None,
			'next_steps': [],
			'text': None,
			'files': [],
		}


def test_background_opens_a_saved_notice_the_lineup_does_not_hold_through_its_board(w: World) -> None:
	w.a.post('1', 'Scholarship', days_ago=1)
	w.a.pages['7'] = Page(title='Saved notice', text='saved text', files=['form.hwp'], images=[])

	assert run(notices.background('fake.a:7', w.home)) == {
		'key': 'fake.a:7',
		'title': 'Saved notice',
		'title_en': None,
		'url': 'https://fake.a/7',
		'board': '가',
		'board_en': 'A',
		'posted': None,
		'deadline': None,
		'closes_at': None,
		'next_steps': [],
		'text': 'saved text',
		'files': ['form.hwp'],
	}
	assert w.a.opened == ['7']

	w.a.opened.clear()
	not_notices = ['fake.a:', 'fake.a:abc', 'fake.a:7&x=1', 'fake.a:../7', 'fake.a:٧', 'fake.a:7:8', 'fake.b:7', ':7', '7', '']
	assert [run(notices.background(key, w.home)) for key in not_notices] == [None] * len(not_notices)
	assert w.a.opened == []

	w.a.pages['8'] = GONE
	assert run(notices.background('fake.a:8', w.home)) is None
	w.a.pages['8'] = Unreadable('down')
	with pytest.raises(notices.Unreachable):
		run(notices.background('fake.a:8', w.home))


def test_a_saved_gnuboard_notice_is_fetched_only_from_the_boards_own_address(
	monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
	requested: list[str] = []

	def handler(request: httpx.Request) -> httpx.Response:
		requested.append(str(request.url))
		wr_id = request.url.params.get('wr_id')
		if wr_id == '5':
			return httpx.Response(200, text='<script>alert("글이 존재하지 않습니다")</script>')
		if wr_id == '6':
			return httpx.Response(500)
		if wr_id == '8':
			return httpx.Response(200, text='<html>maintenance</html>')
		return httpx.Response(200, text=GNU_POST)

	@asynccontextmanager
	async def offline() -> Any:
		async with mock_web(handler) as http:
			yield Web(http)

	monkeypatch.setattr(_sources, 'web', offline)
	got = run(notices.background('www.notice_uni:11', tmp_path))
	assert got is not None
	assert (got['title'], got['text'], got['files'], got['board'], got['board_en']) == (
		'Hello & welcome',
		'Body text',
		['form.hwp'],
		'일반공지',
		'General',
	)
	assert got['url'] == 'https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_uni&wr_id=11'
	assert requested == [got['url']]

	requested.clear()
	assert run(notices.background('www.notice_uni:5', tmp_path)) is None, 'the board says the post is gone'
	for down in ('www.notice_uni:6', 'www.notice_uni:8'):
		with pytest.raises(notices.Unreachable):
			run(notices.background(down, tmp_path))
	assert len(requested) == 3

	requested.clear()
	refused = [
		'www.notice_uni:11&bo_table=notice_rec',
		'www.notice_uni:11#x',
		'www.notice_uni:1/../../x',
		'www.notice_uni:011',
		'www.notice_uni:12345678901',
		'www.notice_uni:١١',
		'www.notice_uni:',
		'www.notice_rec:11',
		'https://evil.example/x:11',
		'11',
	]
	assert [run(notices.background(key, tmp_path)) for key in refused] == [None] * len(refused)
	assert requested == []


# ───────────────────────────────────────────── the library reader (no network)


def library_row(number: int, title: str, when: str, private: bool = False) -> dict:
	return {'id': number, 'title': title, 'dateCreated': when, 'isPrivate': private, 'writer': 'staff name'}


def library_post(**changes: Any) -> dict:
	data = {
		'title': 'Carrel  draw',
		'content': (
			'<p>Apply &amp; win</p><img alt="" src="https://library.test/pyxis-api/attachments/BULLETIN/a">'
			'<img src="/pyxis-api/attachments/BULLETIN/b"><img src="https://elsewhere.test/c.png">'
		),
		'attachments': [{'logicalName': 'form.hwp'}],
		'patron': None,
		'worker': {'name': 'WRITER'},
		'comments': None,
	}
	return {'success': True, 'code': 'success.retrieved', 'data': {**data, **changes}}


@pytest.fixture
def library(monkeypatch: pytest.MonkeyPatch) -> Any:
	"""library(answers, use) runs use(reader, web) against a site where `answers(request)` is what each request gets."""
	monkeypatch.setattr(_sources, 'GAP', 0)
	reader = Pyxis('https://library.test', 23, 'library-guide/bulletins/notice')

	def against(answers: Any, use: Any) -> Any:
		def handler(request: httpx.Request) -> httpx.Response:
			answer = answers(request)
			return httpx.Response(200, text=answer) if isinstance(answer, str) else httpx.Response(200, json=answer)

		async def go() -> Any:
			async with mock_web(handler) as http:
				return await use(reader, Web(http))

		return run(go())

	return against


def test_the_library_list_marks_pinned_rows_and_leaves_private_ones_out(library: Any) -> None:
	rows = [
		library_row(30, 'Newest', '2026-12-18 16:38:39'),
		library_row(29, 'Hidden', '2026-12-17 10:00:00', private=True),
		library_row(28, 'Pinned  guide', '2026-12-01 09:00:00'),
	]
	asked: list[dict] = []

	def answers(request: httpx.Request) -> Any:
		assert request.url.path == '/pyxis-api/1/bulletin-boards/23/bulletins'
		asked.append(dict(request.url.params))
		pinned = 'onlyNoticableBulletin' in request.url.params
		found = [rows[2], library_row(3, 'Pinned long ago', '2025-01-01 09:00:00')] if pinned else rows
		found = found if request.url.params.get('offset', '0') == '0' else []
		return {'success': True, 'code': 'success.retrieved', 'data': {'list': found}}

	async def use(reader: Pyxis, web: Web) -> None:
		assert await reader.listing(web, 1, TODAY) == [
			Listed('30', 'Newest', date(2026, 12, 18), False),
			Listed('28', 'Pinned guide', date(2026, 12, 1), True),
		]
		assert asked == [{'offset': '0', 'max': '20'}, {'onlyNoticableBulletin': 'true', 'max': '20'}]
		assert await reader.listing(web, 2, TODAY) == []
		assert asked[2:] == [{'offset': '20', 'max': '20'}]

	library(answers, use)


def test_an_empty_library_board_is_an_empty_list(library: Any) -> None:
	async def use(reader: Pyxis, web: Web) -> list[Listed]:
		return await reader.listing(web, 1, TODAY)

	assert library(lambda request: {'success': True, 'code': 'success.noRecord'}, use) == []


@pytest.mark.parametrize(
	'answer',
	[
		pytest.param('<html>maintenance</html>', id='not-json'),
		pytest.param({'success': False, 'code': 'error.authentication.needLogin'}, id='refused'),
		pytest.param({'success': True, 'code': 'success.retrieved'}, id='no-data'),
		pytest.param({'success': True, 'data': {'list': [{'id': 1}]}}, id='row-without-fields'),
		pytest.param([], id='not-an-object'),
	],
)
def test_a_library_list_that_cannot_be_read_is_unreadable(library: Any, answer: Any) -> None:
	async def use(reader: Pyxis, web: Web) -> None:
		with pytest.raises(Unreadable):
			await reader.listing(web, 1, TODAY)

	library(lambda request: answer, use)


def test_a_library_post_gives_its_text_files_and_only_the_sites_own_pictures(library: Any) -> None:
	def answers(request: httpx.Request) -> Any:
		assert str(request.url) == 'https://library.test/pyxis-api/1/bulletins/5506'
		return library_post()

	async def use(reader: Pyxis, web: Web) -> None:
		assert await reader.open(web, '5506') == Page(
			title='Carrel draw',
			text='Apply & win',
			files=['form.hwp'],
			images=[f'https://library.test/pyxis-api/attachments/BULLETIN/{name}' for name in 'ab'],
		)
		assert reader.url('5506') == 'https://library.test/library-guide/bulletins/notice/5506'

	library(answers, use)


@pytest.mark.parametrize(
	'answer',
	[
		pytest.param({'success': False, 'code': 'error.idNotFound'}, id='removed'),
		pytest.param({'success': False, 'code': 'warning.bulletin.privateBulletin'}, id='private'),
		pytest.param(library_post(patron={'name': 'STUDENT'}), id='written-by-a-student'),
	],
)
def test_a_library_post_that_is_not_a_notice_for_all_is_gone(library: Any, answer: dict) -> None:
	async def use(reader: Pyxis, web: Web) -> Any:
		return await reader.open(web, '1')

	assert library(lambda request: answer, use) == GONE


@pytest.mark.parametrize(
	'answer',
	[
		pytest.param('<html>maintenance</html>', id='not-json'),
		pytest.param({'success': False, 'code': 'error.authentication.needLogin'}, id='needs-login'),
		pytest.param({'success': True, 'data': None}, id='no-data'),
		pytest.param({'success': True, 'data': {'title': 't', 'worker': {'name': 'WRITER'}}}, id='missing-fields'),
		pytest.param(library_post(attachments=[{'name': 'WRITER'}]), id='unnamed-file'),
	],
)
def test_a_library_post_that_cannot_be_read_is_unreadable_and_the_error_names_nobody(library: Any, answer: Any) -> None:
	async def use(reader: Pyxis, web: Web) -> str:
		with pytest.raises(Unreadable) as failure:
			await reader.open(web, '1')
		return str(failure.value)

	assert 'WRITER' not in library(lambda request: answer, use)


# ───────────────────────────────────────────── places per site, hours and later steps


def test_the_library_keeps_its_own_places_below_the_universitys_and_www_loses_none(w: World) -> None:
	www = Site('www.notice_uni', '일반공지', 'General', size=100)
	lib = Site('library.notice', '도서관', 'Library', size=100)
	for i in range(1, 17):
		w.script.importance[www.post(str(i), f'university {i}', days_ago=i)] = 10
	for i in range(1, 10):
		w.script.importance[lib.post(str(i), f'library {i}', days_ago=i)] = 2
	w.script.ignore_limit = True
	w.use(www, lib)

	w.tick(now=NOW)

	seen = notices.view(w.home, NOW)
	shown, standby = ([item['key'].partition(':')[0] for item in seen[part]] for part in ('items', 'standby'))
	assert shown == ['www.notice_uni'] * 10 + ['library.notice'] * 5
	assert standby == ['www.notice_uni'] * 5 + ['library.notice'] * 3

	www.opened.clear()
	lib.opened.clear()
	w.tick(now=at(hours=5))  # the panel's pages are due again, the standbys' are not
	assert (len(www.opened), len(lib.opened)) == (10, 5)


def test_the_hour_and_the_next_step_reach_the_panel_and_the_chat(w: World) -> None:
	step = {'what_ko': '등록', 'what_en': 'Register', 'day': TODAY + timedelta(days=7), 'closes_at': '13:00'}
	w.script.verdicts = {A1: {'deadline': TODAY + timedelta(days=5), 'closes_at': '10:00', 'next_steps': [step]}}
	w.a.post('1', 'Carrel')

	w.tick(now=NOW)

	expected = {
		'deadline': (TODAY + timedelta(days=5)).isoformat(),
		'closes_at': '10:00',
		'next_steps': [
			{'day': (TODAY + timedelta(days=7)).isoformat(), 'closes_at': '13:00', 'what': {'ko': '등록', 'en': 'Register'}}
		],
	}
	for got in (notices.view(w.home, NOW)['items'][0], run(notices.background(A1, w.home))):
		assert {name: got[name] for name in expected} == expected


def test_a_verdict_stored_without_hours_or_steps_still_loads(w: World) -> None:
	settled(w)
	path = w.home / 'state.json'
	stored = json.loads(path.read_text(encoding='utf-8'))
	for pick in stored['lineup']:
		del pick['digest']['closes_at'], pick['digest']['next_steps']
	path.write_text(json.dumps(stored), encoding='utf-8')

	items = notices.view(w.home, NOW)['items']

	assert [(item['key'], item['closes_at'], item['next_steps']) for item in items] == [(A2, None, []), (A1, None, [])]


@pytest.mark.parametrize(
	('hour', 'kept'),
	[('00:00', '00:00'), ('23:59', '23:59'), ('24:00', None), ('9:00', None), ('10:60', None), ('noon', None), (10, None)],
)
def test_an_hour_that_is_not_a_time_of_day_is_dropped_and_the_verdict_stands(hour: Any, kept: str | None) -> None:
	step = {'what_ko': '납부', 'what_en': 'Pay', 'day': '2026-12-30', 'closes_at': hour}
	digest = Digest.model_validate(
		{
			'for_students': True,
			'importance': 5,
			'audience': 'all',
			'title_en': 't',
			'deadline': None,
			'closes_at': hour,
			'next_steps': [step] * 4,
		}
	)

	assert (digest.closes_at, [s.closes_at for s in digest.next_steps]) == (kept, [kept] * 3)
