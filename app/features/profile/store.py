"""The saved profiles, one for each student."""

import sqlite3

from app.core.database import for_good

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
		if profile == Profile():
			with for_good(self.db):
				self.db.execute('DELETE FROM profiles WHERE owner = ?', (owner,))
			return
		with self.db:
			self.db.execute(
				'INSERT INTO profiles VALUES (?, ?) ON CONFLICT(owner) DO UPDATE SET profile = excluded.profile',
				(owner, profile.model_dump_json(exclude_none=True)),
			)

	def hand_over(self, owner: str, to: str):
		"""This profile belongs to another owner from now on. If that one has a profile already, it stays and this one goes."""
		with self.db:
			self.db.execute('UPDATE OR IGNORE profiles SET owner = ? WHERE owner = ?', (to, owner))
			self.db.execute('DELETE FROM profiles WHERE owner = ?', (owner,))
