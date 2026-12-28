"""The saved profiles, one for each browser."""

import sqlite3

from .profiles import Profile


class Profiles:
	def __init__(self, db: sqlite3.Connection):
		self.db = db
		self.db.execute("""
			CREATE TABLE IF NOT EXISTS profiles (
				owner TEXT PRIMARY KEY,
				profile TEXT NOT NULL
			)
		""")

	def get(self, owner: str) -> Profile:
		row = self.db.execute('SELECT profile FROM profiles WHERE owner = ?', (owner,)).fetchone()
		return Profile.model_validate_json(row['profile']) if row else Profile()

	def save(self, owner: str, profile: Profile):
		with self.db:
			if profile == Profile():
				self.db.execute('DELETE FROM profiles WHERE owner = ?', (owner,))
			else:
				self.db.execute(
					'INSERT INTO profiles VALUES (?, ?) ON CONFLICT(owner) DO UPDATE SET profile = excluded.profile',
					(owner, profile.model_dump_json(exclude_none=True)),
				)
