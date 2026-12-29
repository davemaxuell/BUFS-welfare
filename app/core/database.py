"""The app's one SQLite file. Each part that saves something there creates and owns its tables."""

import sqlite3
from pathlib import Path


def connect(path: Path) -> sqlite3.Connection:
	"""The connection of the whole process, used on the server's event loop."""
	path.parent.mkdir(parents=True, exist_ok=True)
	db = sqlite3.connect(path, timeout=1)
	db.row_factory = sqlite3.Row
	# A second local server must not mark this worker's active jobs interrupted.
	db.executescript("""
		PRAGMA locking_mode = EXCLUSIVE;
		PRAGMA journal_mode = WAL;
		PRAGMA foreign_keys = ON;
	""")
	# Otherwise the text of a deleted row stays readable in the file until something else needs its place.
	db.execute('PRAGMA secure_delete = ON')
	return db


def write_back(db: sqlite3.Connection) -> None:
	"""Bring every change into the file now and empty the log beside it. After a deletion the text is then gone from the disk."""
	db.execute('PRAGMA wal_checkpoint(TRUNCATE)')
