"""What is deleted leaves the file, too."""

import shutil
import sqlite3
from contextlib import closing

from app.core.database import connect, for_good, write_back
from tests.support.chat_page import assert_absent_from_disk

LETTER = '지울 편지 ' * 2000  # longer than one page of the file


def left_by_a_power_cut(path, copy):
	"""The letters in the file alone. The newest changes are in the log beside it, and the disk may not have that yet."""
	shutil.copyfile(path, copy)
	with closing(sqlite3.connect(copy)) as db:
		return [text for (text,) in db.execute('SELECT text FROM letters ORDER BY text')]


def test_no_save_waits_for_the_disk(tmp_path):
	with closing(connect(tmp_path / 'some.sqlite3')) as db:
		assert db.execute('PRAGMA synchronous').fetchone()[0] == 1  # NORMAL. With FULL each save stops the whole server


def test_a_power_cut_can_undo_the_newest_save_but_never_a_deletion(tmp_path):
	path = tmp_path / 'some.sqlite3'
	with closing(connect(path)) as db:
		with db:
			db.execute('CREATE TABLE letters (text TEXT)')
			db.execute("INSERT INTO letters VALUES ('old')")
		write_back(db)
		with db:
			db.execute("INSERT INTO letters VALUES ('new')")
		assert left_by_a_power_cut(path, tmp_path / 'after-a-save') == ['old']
		with for_good(db):
			db.execute("DELETE FROM letters WHERE text = 'old'")
		assert left_by_a_power_cut(path, tmp_path / 'after-a-deletion') == ['new']


def test_the_text_of_a_deleted_row_cannot_be_read_in_the_file_any_more(tmp_path):
	path = tmp_path / 'some.sqlite3'
	with closing(connect(path)) as db:
		with db:
			db.execute('CREATE TABLE letters (text TEXT)')
			db.execute('INSERT INTO letters VALUES (?)', (LETTER,))
		write_back(db)
		assert '지울 편지'.encode() in path.read_bytes()
		with db:
			db.execute('DELETE FROM letters')
		write_back(db)
		assert_absent_from_disk(tmp_path, '지울 편지'.encode())


def test_without_writing_back_it_is_gone_when_the_server_stops(tmp_path):
	path = tmp_path / 'some.sqlite3'
	with closing(connect(path)) as db:
		with db:
			db.execute('CREATE TABLE letters (text TEXT)')
			db.execute('INSERT INTO letters VALUES (?)', (LETTER,))
		write_back(db)
		with db:
			db.execute('DELETE FROM letters')
	assert_absent_from_disk(tmp_path, '지울 편지'.encode())
