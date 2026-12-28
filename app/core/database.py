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
	return db
