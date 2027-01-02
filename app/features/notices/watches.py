"""Opt-in topic watches over the public lineup, including notices waiting for a panel place."""

import asyncio
import hashlib
import json
import logging
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field

from app.core.clock import seoul_now
from app.core.database import for_good
from app.core.spending import UNKNOWN_USD, Spending

from ._match import Ask, ask_gemini
from ._sources import BY_ID
from ._state import HOME, Pick, backoff, load

MAX_WATCHES = 5
INTERVAL = 600
# After a failed check a topic rests this long, doubling, up to the cap. Every try can cost something.
REST = (timedelta(minutes=10), timedelta(hours=6))
# Checks stop at this part of each daily amount. Nobody waits for one, and questions need the rest.
SHARE = 0.5
logger = logging.getLogger('notices')


class Topic(BaseModel, strict=True, extra='forbid', str_strip_whitespace=True):
	topic: str = Field(min_length=1, max_length=240)
	days: Literal[7, 30, 90]


def _version(pick: Pick) -> str:
	# Only a change to what the matcher sees merits paying for another comparison.
	return hashlib.sha256(json.dumps([pick.post.key, pick.post.title, pick.digest.audience]).encode()).hexdigest()


class Watches:
	def __init__(self, db: sqlite3.Connection, spending: Spending, home: Path = HOME, ask: Ask = ask_gemini):
		self.db, self.spending, self.home, self.ask = db, spending, home, ask
		self.wake = asyncio.Event()
		db.executescript("""
			CREATE TABLE IF NOT EXISTS notice_watches (
				id TEXT PRIMARY KEY, owner TEXT NOT NULL, topic TEXT NOT NULL, until TEXT NOT NULL,
				reviewed TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL DEFAULT 'pending'
			);
			CREATE INDEX IF NOT EXISTS watches_by_owner ON notice_watches(owner);
		""")
		# The rest is saved, because a server that sleeps between visits starts again many times a day.
		columns = {column['name'] for column in db.execute('PRAGMA table_info(notice_watches)')}
		for name, kind in (('failures', 'INTEGER'), ('rest_until', 'REAL')):
			if name not in columns:
				db.execute(f'ALTER TABLE notice_watches ADD COLUMN {name} {kind} NOT NULL DEFAULT 0')

	def list_for(self, owner: str) -> list[dict]:
		rows = self.db.execute(
			'SELECT * FROM notice_watches WHERE owner = ? AND until >= ? ORDER BY rowid DESC',
			(owner, str(seoul_now().date())),
		)
		return [
			{
				'id': row['id'],
				'topic': row['topic'],
				'until': row['until'],
				'status': row['status'],
				'matches': [
					{'key': key, 'version': item['version'], 'unread': item['unread']}
					for key, item in json.loads(row['reviewed']).items()
					if item['match']
				],
			}
			for row in rows
		]

	def add(self, owner: str, topic: Topic):
		active = self.list_for(owner)
		if any(row['topic'] == topic.topic for row in active) or len(active) >= MAX_WATCHES:
			raise ValueError
		until = seoul_now().date() + timedelta(days=topic.days - 1)
		with self.db:
			self.db.execute(
				'INSERT INTO notice_watches (id, owner, topic, until) VALUES (?, ?, ?, ?)',
				(str(uuid4()), owner, topic.topic, str(until)),
			)
		self.wake.set()

	def read(self, owner: str, watch_id: str, versions: set[str]) -> bool:
		with self.db:
			row = self._current(owner, watch_id)
			if not row:
				return False
			reviewed = json.loads(row['reviewed'])
			for item in reviewed.values():
				if item['version'] in versions:
					item['unread'] = False
			self.db.execute('UPDATE notice_watches SET reviewed = ? WHERE id = ?', (json.dumps(reviewed), watch_id))
			return True

	def remove(self, owner: str, watch_id: str) -> bool:
		with for_good(self.db):
			return bool(self.db.execute('DELETE FROM notice_watches WHERE owner = ? AND id = ?', (owner, watch_id)).rowcount)

	def forget(self, owner: str):
		with for_good(self.db):
			self.db.execute('DELETE FROM notice_watches WHERE owner = ?', (owner,))

	def hand_over(self, before: str, account: str):
		with self.db:
			self.db.execute('UPDATE notice_watches SET owner = ? WHERE owner = ?', (account, before))

	def _current(self, owner: str, watch_id: str) -> sqlite3.Row | None:
		return self.db.execute(
			'SELECT * FROM notice_watches WHERE owner = ? AND id = ? AND until >= ?',
			(owner, watch_id, str(seoul_now().date())),
		).fetchone()

	async def _matches(self, who: str, topic: str, picks: list[Pick], today: date) -> set[str]:
		"""The keys of the notices that suit a topic. The student pays for it, and a guess when Gemini reported no cost."""
		with self.spending.by(who):
			try:
				return set((await self.ask({'note': topic}, picks, today)).suits)
			except BaseException:
				self.spending.add(who, UNKNOWN_USD)
				raise

	async def _compare(self, row: sqlite3.Row, lineup: dict[str, Pick], today: date):
		who, watch_id = row['owner'], row['id']
		previous = json.loads(row['reviewed'])
		new = {v: p for v, p in lineup.items() if previous.get(p.post.key, {}).get('version') != v}
		matches = set()
		status, failures, rest_until = 'ready', 0, 0.0
		if new and self.spending.reached(who, times=SHARE):
			status, failures = 'limit', row['failures']
		elif new:
			try:
				matches = await self._matches(who, row['topic'], list(new.values()), today)
			except Exception as error:
				logger.warning('notice watch delayed (%s)', type(error).__name__)
				status, failures = 'delayed', row['failures'] + 1
				rest_until = (seoul_now() + backoff(REST, failures - 1)).timestamp()
		# While Gemini worked, the student could have read a match, stopped, switched accounts or deleted everything.
		current = self._current(who, watch_id)
		if current is None or seoul_now().date() != today:
			return
		reviewed = json.loads(current['reviewed'])
		result = {}
		for version, pick in lineup.items():
			key = pick.post.key
			if version in new and status == 'ready':
				result[key] = {'version': version, 'match': key in matches, 'unread': key in matches}
			elif key in reviewed:
				# Also a corrected notice that still waits for its check. What was found before stays listed until then.
				result[key] = reviewed[key]
		if new or result != reviewed or status != current['status']:
			with self.db:
				self.db.execute(
					'UPDATE notice_watches SET reviewed = ?, status = ?, failures = ?, rest_until = ? WHERE id = ? AND owner = ?',
					(json.dumps(result), status, failures, rest_until, watch_id, who),
				)

	async def tick(self, *, pending_only: bool = False):
		now = seoul_now()
		today = now.date()
		with self.db:
			self.db.execute('DELETE FROM notice_watches WHERE until < ?', (str(today),))
		due = "status = 'pending'" if pending_only else 'rest_until <= :now'
		ids = self.db.execute(f'SELECT owner, id FROM notice_watches WHERE {due}', {'now': now.timestamp()}).fetchall()
		if ids:
			picks = load(self.home).open_lineup(today)
			lineup = {_version(p): p for p in picks if p.post.board in BY_ID}
			for who, watch_id in ids:
				if (row := self._current(who, watch_id)) and seoul_now().date() == today:
					await self._compare(row, lineup, today)

	async def keep(self):
		loop = asyncio.get_running_loop()
		deadline = loop.time()
		while True:
			self.wake.clear()
			pending_only = loop.time() < deadline
			if not pending_only:
				deadline = loop.time() + INTERVAL
			try:
				await self.tick(pending_only=pending_only)
			except Exception as error:
				logger.warning('notice watches delayed (%s)', type(error).__name__)
			try:
				await asyncio.wait_for(self.wake.wait(), timeout=deadline - loop.time())
			except TimeoutError:
				pass
