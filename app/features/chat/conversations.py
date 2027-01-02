"""Private question links and the durable state behind them. Used on the server's event loop."""

import json
import logging
import sqlite3
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any, TypedDict
from uuid import uuid4

from app.core.database import for_good
from app.features.profile.store import Profiles
from app.research.agents.scope_replies import PRIVATE_OFFERS
from app.research.evidence.answer_images import MAX_IMAGES, AnswerImage, AnswerImages
from app.research.memory.notes import Note, ResearchBatch, ResearchMemory, SearchAttempt, SourceRead
from app.research.question import Language, Question

from . import plan_dates

IMAGE_STORE_BYTES = 128 * 1024 * 1024
LATEST = 2**63 - 1  # the position of a turn that is not saved yet, after all others
CHATS_SHOWN = 50


class Conflict(Exception):
	"""The same message ID was reused or a different tab continued the conversation."""


class NotFound(Exception):
	"""The browser does not own a matching message or run."""


def stored_notices(row: sqlite3.Row) -> list[dict]:
	"""Rows saved while only one notice could be attached hold that notice as a single JSON object, not a list."""
	stored = json.loads(row['notice']) if row['notice'] else []
	return [stored] if isinstance(stored, dict) else stored


def notice_label(notice: dict) -> dict:
	"""What the chat shows above a question: the notice in both languages, like the panel. Older rows hold only Korean."""
	return {
		'url': notice['url'],
		'title': {'ko': notice['title'], 'en': notice.get('title_en') or notice['title']},
		'board': {'ko': notice['board'], 'en': notice.get('board_en') or notice['board']},
	}


@dataclass(frozen=True)
class Receipt:
	conversation_id: str
	message_id: str
	run_id: str
	created: bool
	replaced_run: str | None = None


class ChatChanges(TypedDict, total=False):
	"""What a student changed about a chat. A key that is absent is left alone."""

	title: str | None  # None goes back to the first question
	pinned: bool


class Conversations:
	def __init__(self, db: sqlite3.Connection):
		# Per store, scoped by the owner and server-generated conversation ID. No transcripts in SQLite.
		self._transcripts = lru_cache(maxsize=8)(lambda owner, conversation_id: OrderedDict())
		self.db = db
		self.profiles = Profiles(db)
		# One accepted prompt starts one run. A transport retry reuses that run.
		# The owner is a digest of the browser credential, never part of a link.
		self.db.executescript("""
			CREATE TABLE IF NOT EXISTS turns (
				position INTEGER PRIMARY KEY,
				owner TEXT NOT NULL,
				conversation_id TEXT NOT NULL,
				message_id TEXT NOT NULL,
				parent_id TEXT,
				task TEXT NOT NULL,
				max_steps INTEGER NOT NULL,
				run_id TEXT UNIQUE NOT NULL,
				created_at REAL NOT NULL,
				started_at REAL,
				status TEXT NOT NULL,
				goal TEXT,
				notice TEXT,
				usage TEXT,
				plan_progress TEXT,
				plan_dates TEXT,
				result TEXT,
				retry INTEGER,
				public_only INTEGER,
				UNIQUE(owner, message_id),
				UNIQUE(owner, parent_id)
			);
			CREATE INDEX IF NOT EXISTS by_conversation ON turns(owner, conversation_id, position);
			CREATE TABLE IF NOT EXISTS steps (
				run_id TEXT NOT NULL REFERENCES turns(run_id),
				seq INTEGER NOT NULL,
				text TEXT NOT NULL,
				PRIMARY KEY(run_id, seq)
			);
			CREATE TABLE IF NOT EXISTS research_notes (
				run_id TEXT NOT NULL REFERENCES turns(run_id),
				note_id INTEGER NOT NULL,
				recorded_at REAL NOT NULL,
				note TEXT NOT NULL,
				PRIMARY KEY(run_id, note_id)
			);
			CREATE TABLE IF NOT EXISTS research_searches (
				run_id TEXT NOT NULL REFERENCES turns(run_id),
				search_id INTEGER NOT NULL,
				recorded_at REAL NOT NULL,
				attempt TEXT NOT NULL,
				PRIMARY KEY(run_id, search_id)
			);
			CREATE TABLE IF NOT EXISTS research_reads (
				run_id TEXT NOT NULL REFERENCES turns(run_id),
				read_id INTEGER NOT NULL,
				recorded_at REAL NOT NULL,
				event TEXT NOT NULL,
				PRIMARY KEY(run_id, read_id)
			);
			CREATE TABLE IF NOT EXISTS answer_images (
				run_id TEXT NOT NULL REFERENCES turns(run_id) ON DELETE CASCADE,
				slot INTEGER NOT NULL,
				caption TEXT NOT NULL,
				after_block INTEGER NOT NULL,
				source_url TEXT NOT NULL,
				width INTEGER NOT NULL,
				height INTEGER NOT NULL,
				preview BLOB NOT NULL,
				full BLOB NOT NULL,
				PRIMARY KEY(run_id, slot)
			);
			CREATE TABLE IF NOT EXISTS chats (
				owner TEXT NOT NULL,
				conversation_id TEXT NOT NULL,
				title TEXT,
				pinned_at REAL,
				PRIMARY KEY(owner, conversation_id)
			);
		""")
		# Leave earlier turns without fields that weren't collected at the time.
		columns = {column['name'] for column in self.db.execute('PRAGMA table_info(turns)')}
		for field_name in ('goal', 'notice', 'usage', 'plan_progress', 'plan_dates'):
			if field_name not in columns:
				self.db.execute(f'ALTER TABLE turns ADD COLUMN {field_name} TEXT')
		for field_name in ('retry', 'public_only'):
			if field_name not in columns:
				self.db.execute(f'ALTER TABLE turns ADD COLUMN {field_name} INTEGER')
		# SQLite folds only ASCII case, so a search for 'é' would miss 'É'.
		self.db.create_function('fold', 1, lambda text: text and text.casefold(), deterministic=True)
		# The local server cannot recover an in-flight browser after a process exit.
		# Never silently repeat model calls when the server starts again.
		with self.db:
			for row in self.db.execute('SELECT run_id FROM turns WHERE result IS NULL').fetchall():
				self._finish(row['run_id'], {'type': 'interrupted'}, recovered=True)
			# Older plans already have ticks. Remember the matching notice before its deadline moves.
			legacy = self.db.execute('SELECT * FROM turns WHERE plan_progress IS NOT NULL AND plan_dates IS NULL').fetchall()
			if legacy:
				current = plan_dates.lineup()
				for row in legacy:
					dates = plan_dates.bind(json.loads(row['result']), self._context(row)[0], current)
					self.db.execute('UPDATE turns SET plan_dates = ? WHERE run_id = ?', (json.dumps(dates), row['run_id']))

	def close(self):
		self._transcripts.cache_clear()
		self.db.close()

	def _message(self, owner: str, message_id: str) -> sqlite3.Row:
		row = self.db.execute('SELECT * FROM turns WHERE owner = ? AND message_id = ?', (owner, message_id)).fetchone()
		if row is None:
			raise NotFound
		return row

	def run(self, owner: str, run_id: str) -> sqlite3.Row:
		row = self.db.execute('SELECT * FROM turns WHERE owner = ? AND run_id = ?', (owner, run_id)).fetchone()
		if row is None:
			raise NotFound
		return row

	def plans(self, owner: str) -> list[dict]:
		"""Only tracked checklists. The answer owns the proposed steps, the student owns the ticks."""
		rows = self.db.execute(
			'SELECT * FROM turns WHERE owner = ? AND plan_progress IS NOT NULL ORDER BY position DESC',
			(owner,),
		).fetchall()
		current = plan_dates.lineup() if rows else {}
		plans = []
		with self.db:
			for row in rows:
				result = json.loads(row['result'])
				linked = json.loads(row['plan_dates'])
				# A notice can be listed after tracking began. Link it now, while its date still matches.
				dates = plan_dates.bind(result, self._context(row)[0], current) | linked
				if dates != linked:
					self.db.execute('UPDATE turns SET plan_dates = ? WHERE run_id = ?', (json.dumps(dates), row['run_id']))
				plans.append(
					{
						'message_id': row['message_id'],
						'run_id': row['run_id'],
						'application': plan_dates.checklist(result, dates, current),
						'done': json.loads(row['plan_progress']),
					}
				)
		return plans

	def change_plan(
		self,
		owner: str,
		run_id: str,
		*,
		tracking: bool = True,
		step: int | None = None,
		done: bool = False,
		accept: str | None = None,
	):
		with self.db:
			row = self.run(owner, run_id)
			result = row['result'] and json.loads(row['result'])
			if not result or not result.get('application'):
				raise NotFound
			progress = set(json.loads(row['plan_progress'] or '[]'))
			dates = json.loads(row['plan_dates'] or '{}')
			if tracking and step is None and row['plan_progress'] is None:
				dates = plan_dates.bind(result, self._context(row)[0], plan_dates.lineup())
			if step is not None:
				if row['plan_progress'] is None or not 0 <= step < len(result['application']['steps']):
					raise NotFound
				if accept is not None:
					proposal = plan_dates.checklist(result, dates, plan_dates.lineup())['steps'][step].get('proposal')
					if not proposal or proposal['version'] != accept:
						raise Conflict('The proposed date changed. Review the latest notice.')
					dates[str(step)].update(due=proposal['due'], time=proposal['time'])
				elif done:
					progress.add(step)
				else:
					progress.discard(step)
			self.db.execute(
				'UPDATE turns SET plan_progress = ?, plan_dates = ? WHERE owner = ? AND run_id = ?',
				(json.dumps(sorted(progress)) if tracking else None, json.dumps(dates) if tracking else None, owner, run_id),
			)

	def submit(
		self,
		owner: str,
		message_id: str,
		parent_id: str | None,
		task: str,
		max_steps: int,
		notices: list[dict] | tuple[dict, ...] = (),
		*,
		retry: bool = False,
		admit: Callable[[str | None, list[str]], None] | None = None,
	) -> Receipt:
		"""`admit` can refuse the message. It gets the run that this one replaces, and the message with those that it goes on with."""
		with self.db:
			self.db.execute('BEGIN IMMEDIATE')
			old = self.db.execute('SELECT * FROM turns WHERE owner = ? AND message_id = ?', (owner, message_id)).fetchone()
			if old:
				if (
					old['parent_id'],
					old['task'],
					old['max_steps'],
					[n['key'] for n in stored_notices(old)],
					bool(old['retry']),
				) != (
					parent_id,
					task,
					max_steps,
					[n['key'] for n in notices],
					retry,
				):
					raise Conflict('That message ID has already been used for a different request.')
				return Receipt(old['conversation_id'], message_id, old['run_id'], False)

			replaced = None
			if parent_id is None:
				conversation_id = str(uuid4())
			else:
				parent = self._message(owner, parent_id)
				if self.db.execute('SELECT 1 FROM turns WHERE owner = ? AND parent_id = ?', (owner, parent_id)).fetchone():
					raise Conflict('This conversation has a newer message. Reopen it before sending.')
				conversation_id = parent['conversation_id']
				if parent['result'] is None:
					replaced = parent['run_id']

			# A retry always gets its receipt. A rejected follow-up must leave the original search intact.
			if admit:
				asked = {'owner': owner, 'task': task, 'notice': None, 'retry': retry}
				asked |= {'conversation_id': conversation_id, 'position': LATEST}
				admit(replaced, self._context(asked)[2])
			if replaced:
				self._finish(replaced, {'type': 'superseded'})

			run_id = str(uuid4())
			self.db.execute(
				"""INSERT INTO turns(owner, conversation_id, message_id, parent_id, task, max_steps, run_id,
				created_at, status, notice, retry)
				VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)""",
				(
					owner,
					conversation_id,
					message_id,
					parent_id,
					task,
					max_steps,
					run_id,
					time.time(),
					json.dumps(list(notices), ensure_ascii=False) if notices else None,
					int(retry),
				),
			)
			return Receipt(conversation_id, message_id, run_id, True, replaced)

	def start(self, run_id: str):
		with self.db:
			self.db.execute(
				"UPDATE turns SET status = 'running', started_at = ? WHERE run_id = ? AND result IS NULL", (time.time(), run_id)
			)

	def _finish(self, run_id: str, result: dict, *, recovered: bool = False) -> bool:
		# An agent that finishes during cancellation cannot overwrite Stop or an update.
		row = self.db.execute(
			'SELECT created_at, started_at, usage FROM turns WHERE run_id = ? AND result IS NULL', (run_id,)
		).fetchone()
		if row is None:
			return False
		now = time.time()
		seconds = max(0, now - row['started_at']) if row['started_at'] is not None and not recovered else 0
		if row['started_at'] is None and not recovered:
			result = {'queue_seconds': round(max(0, now - row['created_at']), 1), **result}
		usage = json.loads(row['usage']) if row['usage'] else None
		if usage:
			if recovered:
				# Time spent offline is not research time. Retain the last observation.
				seconds = usage['seconds']
			result = {
				'queue_seconds': round(max(0, row['started_at'] - row['created_at']), 1),
				**{k: usage[k] for k in ('steps', 'tokens', 'cost_usd')},
				**result,
			}
			if usage['usage_incomplete'] or usage['in_flight']:
				result['usage_incomplete'] = True
			images = {k: usage['stages']['vision'][k] for k in usage['tokens']}
			if any(images.values()):
				result.setdefault('vision_tokens', images)
			usage.update({k: result[k] for k in ('steps', 'tokens', 'cost_usd', 'queue_seconds')})
			usage.update(
				seconds=result.get('seconds', round(seconds, 1)),
				in_flight=0,
				usage_incomplete=result.get('usage_incomplete', False),
				limit_reason=result.get('limit_reason'),
			)
		result = {'seconds': round(seconds, 1), **result}
		self.db.execute(
			'UPDATE turns SET status = ?, result = ?, usage = ? WHERE run_id = ?',
			(result['type'], json.dumps(result), json.dumps(usage) if usage else None, run_id),
		)
		return True

	def finish(self, run_id: str, result: dict, images: list[AnswerImage] | None = None) -> bool:
		with self.db:
			if not self._finish(run_id, result):
				return False
			if images and result.get('type') == 'done' and result.get('status') == 'completed':
				self.db.execute('SAVEPOINT visuals')
				try:
					self._save_images(run_id, images)
				except sqlite3.Error:
					self.db.execute('ROLLBACK TO visuals')
					logging.getLogger(__name__).warning('Could not store answer images. Keeping the text.')
				self.db.execute('RELEASE visuals')
			return True

	def _save_images(self, run_id: str, images: list[AnswerImage]):
		self.db.executemany(
			'INSERT INTO answer_images VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)',
			[
				(run_id, n, im.caption, im.after_block, im.source_url, im.width, im.height, im.preview, im.full)
				for n, im in enumerate(images[:MAX_IMAGES], 1)
			],
		)
		# Evict whole galleries, oldest first. SQLite can measure BLOBs without loading them.
		self.db.execute(
			"""DELETE FROM answer_images WHERE run_id IN (
				SELECT run_id FROM (
					SELECT run_id, SUM(SUM(length(preview) + length(full))) OVER (ORDER BY MAX(rowid) DESC) AS total
					FROM answer_images GROUP BY run_id
				) WHERE total > ?
			)""",
			(IMAGE_STORE_BYTES,),
		)

	def chat_result(self, run_id: str, raw: str) -> dict:
		"""Expose only metadata of retained images. Never stream blobs or private evidence to the chat."""
		result = json.loads(raw)
		result.pop('evidence', None)
		result.pop('images', None)
		rows = self.db.execute(
			'SELECT slot, caption, after_block, source_url, width, height FROM answer_images WHERE run_id = ? ORDER BY slot',
			(run_id,),
		).fetchall()
		if rows:
			result['images'] = [dict(row) for row in rows]
		return result

	def image(self, owner: str, run_id: str, slot: int, *, preview: bool) -> bytes:
		if not 1 <= slot <= MAX_IMAGES:
			raise NotFound
		row = self.db.execute(
			"""SELECT CASE WHEN ? THEN preview ELSE full END
			FROM answer_images JOIN turns USING (run_id) WHERE owner = ? AND run_id = ? AND slot = ?""",
			(preview, owner, run_id, slot),
		).fetchone()
		if row is None:
			raise NotFound
		return row[0]

	def save_usage(self, run_id: str, usage: dict):
		with self.db:
			self.db.execute(
				"UPDATE turns SET usage = ? WHERE run_id = ? AND status = 'running' AND result IS NULL",
				(json.dumps(usage), run_id),
			)

	def save_goal(self, run_id: str, goal: str):
		with self.db:
			self.db.execute(
				'UPDATE turns SET goal = ? WHERE run_id = ? AND result IS NULL AND goal IS NULL',
				(goal, run_id),
			)

	def save_research(self, run_id: str, batch: ResearchBatch):
		now = time.time()
		with self.db:
			self.db.executemany(
				"""INSERT INTO research_notes (run_id, note_id, recorded_at, note)
				SELECT run_id, ?, ?, ? FROM turns
				WHERE run_id = ? AND status = 'running' AND result IS NULL AND goal IS NOT NULL""",
				[(i, now, note.model_dump_json(exclude_none=True), run_id) for i, note in enumerate(batch.notes, batch.first_id)],
			)

	def save_search(self, run_id: str, attempt: SearchAttempt):
		with self.db:
			self.db.execute(
				"""INSERT INTO research_searches (run_id, search_id, recorded_at, attempt)
				SELECT run_id, ?, ?, ? FROM turns
				WHERE run_id = ? AND status = 'running' AND result IS NULL AND goal IS NOT NULL
				ON CONFLICT(run_id, search_id) DO UPDATE SET attempt = excluded.attempt""",
				(attempt.id, time.time(), attempt.model_dump_json(exclude_none=True), run_id),
			)

	def save_read(self, run_id: str, event: SourceRead):
		with self.db:
			self.db.execute(
				"""INSERT INTO research_reads (run_id, read_id, recorded_at, event)
				SELECT run_id, ?, ?, ? FROM turns
				WHERE run_id = ? AND status = 'running' AND result IS NULL AND goal IS NOT NULL""",
				(event.id, time.time(), event.model_dump_json(exclude_none=True), run_id),
			)

	def research(self, owner: str, run_id: str) -> dict:
		"""Read on demand. Notes stay out of the conversation prompt and the progress stream."""
		run = self.run(owner, run_id)
		goal = json.loads(run['goal']) if run['goal'] else None
		result = json.loads(run['result']) if run['result'] else {}
		usage = json.loads(run['usage']) if run['usage'] else {}
		rows = self.db.execute(
			'SELECT note_id, recorded_at, note FROM research_notes WHERE run_id = ? ORDER BY note_id', (run_id,)
		).fetchall()
		memory = ResearchMemory(goal['checks'] if goal else [], [Note.model_validate_json(row['note']) for row in rows])
		searches = self.db.execute(
			'SELECT recorded_at, attempt FROM research_searches WHERE run_id = ? ORDER BY search_id', (run_id,)
		).fetchall()
		reads = self.db.execute(
			'SELECT recorded_at, event FROM research_reads WHERE run_id = ? ORDER BY read_id', (run_id,)
		).fetchall()
		memory.searches = [SearchAttempt.model_validate_json(row['attempt']) for row in searches]
		memory.reads = [SourceRead.model_validate_json(row['event']) for row in reads]
		return {
			'run_id': run_id,
			'status': run['status'],
			'goal': goal,
			'max_steps': run['max_steps'],
			'steps_used': result.get('steps', usage.get('steps')),
			**({'usage': usage} if usage else {}),
			'completion': result.get('completion'),
			'evidence': result.get('evidence', []),
			'progress': memory.progress(result.get('check_states'), result.get('evidence'), live=run['status'] == 'running'),
			**memory.summary(),
			'reads': [
				{'recorded_at': row['recorded_at'], **event.model_dump(mode='json', exclude_none=True)}
				for row, event in zip(reads, memory.reads, strict=True)
			],
			'searches': [
				{'recorded_at': row['recorded_at'], **attempt.model_dump(exclude_none=True)}
				for row, attempt in zip(searches, memory.searches, strict=True)
			],
			'notes': [
				{'id': row['note_id'], 'recorded_at': row['recorded_at'], **note.model_dump(mode='json', exclude_none=True)}
				for row, note in zip(rows, memory.notes, strict=True)
			],
		}

	def step(self, run_id: str, seq: int, text: str):
		with self.db:
			self.db.execute(
				'INSERT INTO steps SELECT run_id, ?, ? FROM turns WHERE run_id = ? AND result IS NULL',
				(seq, text, run_id),
			)

	def steps(self, run_id: str, after: int = 0):
		return self.db.execute(
			'SELECT seq, text FROM steps WHERE run_id = ? AND seq > ? ORDER BY seq', (run_id, after)
		).fetchall()

	def recent(self, owner: str, query: str | None = None) -> list[dict]:
		"""Every pinned chat and the latest unpinned ones, pinned first. A query lists up to CHATS_SHOWN chats instead:
		those whose own title or any question contains it, in the same order."""
		return self._chats(owner, query=query)

	def chat(self, owner: str, conversation_id: str) -> dict:
		items = self._chats(owner, conversation_id=conversation_id)
		if not items:
			raise NotFound
		return items[0]

	def _chats(self, owner: str, *, conversation_id: str | None = None, query: str | None = None) -> list[dict]:
		filters, args = '', [owner]
		if conversation_id is not None:
			filters += ' AND head.conversation_id = ?'
			args.append(conversation_id)
		if query:
			# instr on folded text, not LIKE, so % and _ in the query are only themselves.
			filters += """ AND (instr(fold(chats.title), ?) > 0 OR EXISTS (
				SELECT 1 FROM turns AS asked WHERE asked.owner = head.owner AND asked.conversation_id = head.conversation_id
				AND instr(fold(asked.task), ?) > 0
			))"""
			args += [query.casefold()] * 2
		# A search shows its best CHATS_SHOWN. Otherwise every pinned chat shows, with that many of the rest.
		shown = f'LIMIT {CHATS_SHOWN}' if query else ''
		unpinned = '' if query else f'WHERE pinned OR place <= {CHATS_SHOWN}'
		rows = self.db.execute(
			f"""SELECT conversation_id, message_id, status, title, renamed, pinned, updated_at FROM (
				SELECT head.conversation_id, head.message_id, head.status, head.position, head.created_at AS updated_at,
					COALESCE(chats.title, substr(first.task, 1, 120)) AS title,
					chats.title IS NOT NULL AS renamed,
					chats.pinned_at IS NOT NULL AS pinned,
					chats.pinned_at,
					ROW_NUMBER() OVER (
						PARTITION BY chats.pinned_at IS NOT NULL ORDER BY head.created_at DESC, head.position DESC
					) AS place
				FROM turns AS head
				JOIN turns AS first
				ON first.owner = head.owner AND first.conversation_id = head.conversation_id AND first.parent_id IS NULL
				LEFT JOIN chats ON chats.owner = head.owner AND chats.conversation_id = head.conversation_id
				WHERE head.owner = ?{filters} AND NOT EXISTS (
					SELECT 1 FROM turns AS child WHERE child.owner = head.owner AND child.parent_id = head.message_id
				)
			) {unpinned}
			ORDER BY pinned DESC, pinned_at DESC, updated_at DESC, position DESC {shown}""",
			args,
		)
		return [{**dict(row), 'renamed': bool(row['renamed']), 'pinned': bool(row['pinned'])} for row in rows]

	def edit_chat(self, owner: str, conversation_id: str, changes: ChatChanges) -> dict:
		"""Rename or pin a chat. The turns stay as they were: the title and the pin live beside them."""
		with self.db:
			if not self.db.execute(
				'SELECT 1 FROM turns WHERE owner = ? AND conversation_id = ?', (owner, conversation_id)
			).fetchone():
				raise NotFound
			row = self.db.execute(
				'SELECT title, pinned_at FROM chats WHERE owner = ? AND conversation_id = ?', (owner, conversation_id)
			).fetchone()
			title, pinned_at = (row['title'], row['pinned_at']) if row else (None, None)
			if 'title' in changes:
				title = changes['title']
			if 'pinned' in changes:
				if not changes['pinned']:
					pinned_at = None
				elif pinned_at is None:
					# Strictly later than every pin, so the newest pin is first even within one clock tick.
					latest = self.db.execute('SELECT MAX(pinned_at) FROM chats WHERE owner = ?', (owner,)).fetchone()[0]
					pinned_at = max(time.time(), (latest or 0) + 0.001)
			if title is None and pinned_at is None:
				self.db.execute('DELETE FROM chats WHERE owner = ? AND conversation_id = ?', (owner, conversation_id))
			else:
				self.db.execute(
					"""INSERT INTO chats(owner, conversation_id, title, pinned_at) VALUES (?, ?, ?, ?)
					ON CONFLICT(owner, conversation_id) DO UPDATE SET title = excluded.title, pinned_at = excluded.pinned_at""",
					(owner, conversation_id, title, pinned_at),
				)
		return self.chat(owner, conversation_id)

	def delete(self, owner: str, conversation_id: str) -> list[str]:
		"""Remove every turn of one conversation and all that was saved for them. Returns the removed run IDs.

		Another owner's or an unknown ID matches nothing, so a repeat or a probe changes and reveals nothing."""
		return self._remove(owner, ' AND conversation_id = ?', (conversation_id,))

	def delete_all(self, owner: str) -> list[str]:
		"""Remove every conversation of this owner. Returns the removed run IDs."""
		return self._remove(owner, '', ())

	def hand_over(self, owner: str, to: str):
		"""Every conversation of this owner belongs to another one from now on. None of them may still be running."""
		with self.db:
			for table in ('turns', 'chats'):
				self.db.execute(f'UPDATE {table} SET owner = ? WHERE owner = ?', (to, owner))

	def _remove(self, owner: str, scope: str, args: tuple[str, ...]) -> list[str]:
		# `scope` is a fragment written in this class. Nothing a client sent is ever part of the SQL text.
		where = f'WHERE owner = ?{scope}'
		doomed = f'SELECT run_id FROM turns {where}'
		with for_good(self.db):
			run_ids = [row['run_id'] for row in self.db.execute(doomed, (owner, *args))]
			conversation_ids = [
				row[0] for row in self.db.execute(f'SELECT DISTINCT conversation_id FROM turns {where}', (owner, *args))
			]
			# Foreign keys are on and only answer_images cascades, so every child goes before its turn.
			for table in ('answer_images', 'research_reads', 'research_searches', 'research_notes', 'steps'):
				self.db.execute(f'DELETE FROM {table} WHERE run_id IN ({doomed})', (owner, *args))
			self.db.execute(f'DELETE FROM turns {where}', (owner, *args))
			self.db.execute(f'DELETE FROM chats {where}', (owner, *args))
		for conversation_id in conversation_ids:
			self._transcripts(owner, conversation_id).clear()
		return run_ids

	def retry_source(self, owner: str, message_id: str) -> tuple[str, list[dict]]:
		"""What asking this turn again sends: its question and the notice snapshots that rode with it, not fetched again.

		A turn the owner does not have is NotFound. One still being researched is a Conflict."""
		row = self._message(owner, message_id)
		if row['status'] in ('queued', 'running'):
			raise Conflict('That answer is still being researched.')
		return row['task'], stored_notices(row)

	def said_before(self, owner: str, message_id: str) -> dict | None:
		"""The student's own words up to a message, and what the chat understood by it. Answers are left out.

		None for a message that this student does not have.
		"""
		try:
			turn = self._message(owner, message_id)
		except NotFound:
			return None
		earlier = self.db.execute(
			'SELECT task FROM turns WHERE owner = ? AND conversation_id = ? AND position < ? ORDER BY position DESC LIMIT 6',
			(owner, turn['conversation_id'], turn['position']),
		).fetchall()
		result, goal = (json.loads(turn[name]) if turn[name] else {} for name in ('result', 'goal'))
		return {
			'task': turn['task'],
			'said': [row['task'] for row in reversed(earlier)],
			'meaning': result.get('wish') or goal.get('objective') or '',
		}

	def record_guidance(self, owner: str, message_id: str, question: str) -> str:
		"""One-way import of a cited, standalone public search on a published report label."""
		row = self.db.execute(
			"""SELECT notice, result FROM turns WHERE owner = ? AND message_id = ? AND task = ?
			AND parent_id IS NULL AND status = 'done'""",
			(owner, message_id, question),
		).fetchone()
		if not row or stored_notices(row):
			return ''
		result = json.loads(row['result'])
		if result.get('status') != 'completed' or not result.get('success') or result.get('offer') not in (None, 'portal_form'):
			return ''
		evidence = result.get('evidence')
		if not evidence or not all(item.get('verdict') == 'supported' and item.get('read_ids') for item in evidence):
			return ''
		return result.get('answer', '')[:1200]

	def snapshot(self, owner: str, message_id: str) -> dict:
		conversation_id = self._message(owner, message_id)['conversation_id']
		rows = self.db.execute(
			"""SELECT message_id, run_id, task, created_at, started_at, status, goal, notice, usage, result, retry
			FROM turns WHERE owner = ? AND conversation_id = ? ORDER BY position""",
			(owner, conversation_id),
		)
		turns = [
			{
				**{name: row[name] for name in row.keys() if name != 'notice'},
				'retry': bool(row['retry']),
				'goal': json.loads(row['goal']) if row['goal'] else None,
				'usage': json.loads(row['usage']) if row['usage'] else None,
				'notices': [notice_label(notice) for notice in stored_notices(row)],
				'result': self.chat_result(row['run_id'], row['result']) if row['result'] else None,
				'steps': [step['text'] for step in self.steps(row['run_id'])],
			}
			for row in rows
		]
		return {'conversation_id': conversation_id, 'message_id': message_id, 'turns': turns}

	def _context(self, turn: Mapping[str, Any] | sqlite3.Row) -> tuple[list[dict], sqlite3.Row | None, list[str]]:
		"""The notices a turn is about, our question that it replies to, and its message with those that it goes on with.

		A reply to our question and a retry go on with the turn before, and are still about its notices."""
		rows = self.db.execute(
			"""SELECT task, notice, result, retry FROM turns
			WHERE owner = ? AND conversation_id = ? AND position < ? ORDER BY position""",
			(turn['owner'], turn['conversation_id'], turn['position']),
		).fetchall()
		about: dict[str, dict] = {}
		# A question for a missing detail stays open until an answer comes. A reply that was replaced or stopped is not one.
		paused: sqlite3.Row | None = None
		messages: list[str] = []
		for row in [*rows, turn]:
			goes_on = paused or row['retry']
			own = {notice['key']: notice for notice in stored_notices(row)}
			about = about | own if goes_on else own
			messages = [row['task'], *(messages if goes_on else [])]
			if row is turn:
				break
			result = json.loads(row['result'] or '{}')  # a message that comes now can replace one that still waits for its answer
			if result.get('type') == 'done':
				paused = row if 'clarification' in result else None
		return list(about.values()), paused, messages

	def question(self, owner: str, receipt: Receipt, task: str, language: Language) -> Question:
		"""Intake can resolve references across turns. Only fully approved turns are shown to the research again."""
		rows = self.db.execute(
			"""SELECT task, notice, goal, result FROM turns WHERE owner = ? AND conversation_id = ? AND position < (
				SELECT position FROM turns WHERE run_id = ?
			) ORDER BY position""",
			(owner, receipt.conversation_id, receipt.run_id),
		)
		asked = self.run(owner, receipt.run_id)
		about, paused, messages = self._context(asked)
		history, approved, roadmap = [], [], None
		for row in rows:
			result = json.loads(row['result'])
			if 'roadmap' in result:
				roadmap = {name: result[name] for name in ('roadmap', 'sources')}
			goal = json.loads(row['goal']) if row['goal'] else {}
			personal = goal.get('records') or goal.get('timetable')
			if personal == 'also' and goal.get('objective'):
				# Resolve follow-ups against the same public goal sent to research.
				turn = [{'role': 'user', 'text': goal['objective']}]
			elif result.get('offer') in PRIVATE_OFFERS or personal:
				continue
			else:
				turn = [
					{'role': 'user', 'text': row['task'], **({'notices': notices} if (notices := stored_notices(row)) else {})}
				]
			if answer := result.get('answer'):
				choices = result.get('clarification', {}).get('choices')
				turn.append({'role': 'assistant', 'text': answer, **({'suggested_replies': choices} if choices else {})})
			history.extend(turn)
			if result.get('type') == 'done' and result.get('decision') == 'answer':
				approved.extend(turn)
		return Question(
			task,
			language,
			history,
			approved,
			self._transcripts(owner, receipt.conversation_id),
			notices=tuple(about),
			retry=bool(asked['retry']),
			# A retry repeats a message word for word. Repeating the paused one means going on without the detail.
			skipped=bool(asked['retry'] and paused and paused['task'] == asked['task']),
			answer_images=AnswerImages(),
			profile=self.profiles.get(owner),
			after_clarification=paused is not None,
			goes_on_with=tuple(messages[1:]),
			roadmap=roadmap,
		)

	def has_roadmap(self, owner: str, message_id: str) -> bool:
		"""Whether the chat of this message holds a roadmap that the next message can change."""
		found = self.db.execute(
			"""SELECT 1 FROM turns WHERE owner = ? AND json_type(result, '$.roadmap') = 'object'
			AND conversation_id = (SELECT conversation_id FROM turns WHERE owner = ? AND message_id = ?)""",
			(owner, owner, message_id),
		)
		return found.fetchone() is not None
