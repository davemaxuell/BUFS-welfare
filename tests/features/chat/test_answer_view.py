"""Answer presentation: runs the Node tests and the local-browser check. Each is skipped when Node or Chrome is missing."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).parent
CHROME = Path(os.environ.get('CHROME', 'C:/Program Files/Google/Chrome/Application/chrome.exe'))
NODE = shutil.which('node')

needs_node = pytest.mark.skipif(NODE is None, reason='node is not installed')


def run_node(*args: str, timeout: int) -> None:
	done = subprocess.run([NODE, *args], cwd=HERE, capture_output=True, text=True, encoding='utf-8', timeout=timeout)
	assert done.returncode == 0, done.stdout[-4000:] + done.stderr[-2000:]


@needs_node
def test_answer_view_node_tests():
	run_node('--test', 'answer_view/answer-view.test.cjs', timeout=120)


@needs_node
def test_wait_progress_node_tests():
	run_node('--test', 'answer_view/wait-progress.test.cjs', timeout=120)


@pytest.mark.browser
@needs_node
@pytest.mark.skipif(not CHROME.exists(), reason='Chrome is not installed')
def test_answer_view_in_local_chrome(tmp_path):
	run_node('answer_view/browser-check.mjs', '--shots', str(tmp_path), timeout=300)
