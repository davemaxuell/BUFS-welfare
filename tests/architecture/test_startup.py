"""Importing the app opens no browser and no saved data, so a test or a tool that only imports it changes nothing."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.architecture import project
from tests.architecture.project import tree

# Runs in a process of its own, where nothing is imported yet. The traceback of a failure names the line.
WATCH = """
import os, sys

sys.modules['playwright'] = None
saved = os.path.normcase(os.path.abspath('data'))


def audit(event, args):
	if event in ('open', 'sqlite3.connect') and isinstance(args[0], (str, os.PathLike)):
		if os.path.normcase(os.path.abspath(args[0])).startswith(saved):
			raise RuntimeError(f'{args[0]} is opened while the app is only imported')


sys.addaudithook(audit)
import app.main
"""


def import_the_app(folder: Path) -> str:
	"""What went wrong, or nothing."""
	# The tests point these two at an empty folder. Here the app must look where it looks when it is started.
	env = {name: value for name, value in os.environ.items() if name not in ('NOTICES_HOME', 'CALENDAR_HOME')}
	env['PYTHONPATH'] = os.pathsep.join([str(folder), str(folder / 'app' / 'tools')])
	command = [sys.executable, '-B', '-c', WATCH]
	done = subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True, encoding='utf-8', timeout=120)
	return done.stderr if done.returncode else ''


def test_importing_the_app_opens_no_browser_and_no_saved_data():
	assert import_the_app(project.ROOT) == ''


@pytest.mark.parametrize(
	'line',
	[
		'import playwright',
		'open("data/notices.json")',
		'open(os.environ.get("NOTICES_HOME", "data") + "/notices.json")',
		'sqlite3.connect("data/chats.sqlite3")',
	],
)
def test_doing_so_is_noticed(tmp_path, line):
	content = {
		'app/main.py': 'from . import early',
		'app/early.py': f'import os, sqlite3\n{line}\n',
		'data/notices.json': '{}',
	}
	told = import_the_app(tree(tmp_path, content))
	assert 'early.py", line 2' in told, told
