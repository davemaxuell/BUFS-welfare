"""What is deleted leaves the file, too."""

from contextlib import closing

from app.core.database import connect, write_back
from tests.support.chat_page import assert_absent_from_disk

LETTER = '지울 편지 ' * 2000  # longer than one page of the file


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
