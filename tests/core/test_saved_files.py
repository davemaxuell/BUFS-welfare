"""app/core/saved_files.py, and the server that keeps the public lists in such files."""

import csv
import io
import time
from dataclasses import dataclass
from datetime import date

import pytest
from pydantic import BaseModel, ValidationError
from starlette.testclient import TestClient

from app import config
from app.core import saved_files
from app.core.saved_files import read_file, replace_file, retrying
from app.main import build_app
from app.tools.public_sites import offices, scholarships, sources


class Model(BaseModel):
	day: date
	names: list[str] = []


@dataclass(frozen=True)
class Record:
	day: date
	names: tuple[str, ...]


@pytest.mark.parametrize('saved', [Model(day=date(2031, 1, 5), names=['바다']), Record(date(2031, 1, 5), ('바다',))])
def test_a_model_and_a_dataclass_come_back_as_they_were(tmp_path, saved):
	file = tmp_path / 'a folder' / 'saved.json'
	assert read_file(file, type(saved)) is None
	replace_file(file, saved)
	assert read_file(file, type(saved)) == saved
	assert [path.name for path in file.parent.iterdir()] == ['saved.json'], 'the draft is gone'


def test_a_broken_file_is_told_apart_from_a_missing_one(tmp_path):
	(tmp_path / 'saved.json').write_text('{"day": "2031-', encoding='utf-8')
	with pytest.raises(ValidationError):
		read_file(tmp_path / 'saved.json', Model)


def test_a_save_that_fails_halfway_leaves_the_older_file_whole(tmp_path, monkeypatch):
	file, older = tmp_path / 'saved.json', Model(day=date(2031, 1, 5))
	replace_file(file, older)

	def fail(draft, target):
		raise OSError('the disk is full')

	monkeypatch.setattr(saved_files.os, 'replace', fail)
	with pytest.raises(OSError, match='full'):
		replace_file(file, Model(day=date(2031, 1, 6)))
	assert read_file(file, Model) == older


def test_what_windows_refuses_for_a_moment_is_tried_again_but_not_forever():
	answers = iter([PermissionError, PermissionError, 'done'])

	def busy():
		answer = next(answers)
		if answer is PermissionError:
			raise answer
		return answer

	assert retrying(busy) == 'done'
	answers = iter([PermissionError] * 20)
	with pytest.raises(PermissionError):
		retrying(busy)
	assert len(list(answers)) == 15


class Outside:
	"""A made-up guide of the university and a made-up data portal, until they fail."""

	def __init__(self):
		self.fails = False

	async def get(self, client, url, cap, *args, **kwargs):
		if self.fails:
			raise sources.SourceError('http', 'HTTP 503')
		if url == offices.GUIDE:
			body = '<a href="/bbs/board.php?bo_table=tmp_info_webzine&sca=office">학생처</a>'.encode()
		elif url.startswith(offices.GUIDE):
			body = '<div id="wr_7" data-subject="x"><p class="textSubject">장학팀</p><li>Tel. 051.000.1000</li></div>'.encode()
		elif url == scholarships.NEWEST:
			body = '{"atchFileId": "FILE_1", "fileDataRegistVO": {"dataNm": "지어낸 목록_20310105"}}'.encode()
		else:
			row = dict.fromkeys((*scholarships.ON_THE_LIST, *scholarships.ONLY_BY_NAME), '해당없음')
			row |= {'운영기관명': '바다장학회', '상품명': '장학생', '모집시작일': '2031-01-01', '모집종료일': '9999-12-31'}
			table = csv.DictWriter(out := io.StringIO(), row)
			table.writeheader(), table.writerow(row)
			body = out.getvalue().encode('cp949')
		assert len(body) <= cap
		return url, body


def test_a_server_has_both_public_lists_after_a_restart_even_if_their_sites_fail(tmp_path, monkeypatch):
	outside = Outside()
	monkeypatch.setattr(sources, '_get', outside.get)
	monkeypatch.setattr(config, 'DATA', tmp_path / 'data')

	def start(ready):
		monkeypatch.setattr(offices, '_guide', None)
		monkeypatch.setattr(scholarships, '_kept', None)
		app = build_app(database=tmp_path / 'chat.sqlite3')
		lists = [keep for keep in app.state.keepers if getattr(keep, 'func', None) in (offices.keep, scholarships.keep)]
		assert len(lists) == 2
		app.state.keepers = lists  # the others ask a model
		with TestClient(app, base_url='http://127.0.0.1'):
			end = time.monotonic() + 10
			while not ready():
				assert time.monotonic() < end
				time.sleep(0.01)
		return offices.current(), scholarships._kept.rows

	folder = tmp_path / 'data' / 'public_sites'
	before = start(lambda: {path.name for path in folder.glob('*.json')} == {'offices.json', 'scholarships.json'})
	assert before[0].contacts[0].phone == '051-000-1000' and before[1][0].organisation == '바다장학회'
	outside.fails = True
	assert start(lambda: offices.current() and scholarships._kept) == before
