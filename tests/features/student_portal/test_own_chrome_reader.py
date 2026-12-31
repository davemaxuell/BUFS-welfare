"""The reader of the portal for a window of the student's own Chrome: when it starts, and how many of them."""

import asyncio
import json

import pytest
import pytest_asyncio

from app.features.student_portal import bridge
from app.features.student_portal.bridge import OwnChromePortal

pytestmark = pytest.mark.asyncio


class Reader:
	"""Stands for the program beside the server. It finds the student signed in."""

	def __init__(self, command, environment):
		self.command, self.environment = command, environment
		self.returncode, self.stdin, self.stdout = None, self, asyncio.StreamReader()

	def write(self, line):
		state = 'waiting' if json.loads(line)['op'] == 'open' else 'verified'
		self.stdout.feed_data(json.dumps({'state': state}).encode() + b'\n')

	async def drain(self):
		pass

	def close(self):
		self.returncode = 0

	async def wait(self):
		return self.returncode


@pytest_asyncio.fixture
async def visits(monkeypatch):
	"""Makes visits. The student's page answers with these states, one after the other."""
	made = []

	async def start(*command, env, **_):
		made[-1].started = Reader(command, env)
		return made[-1].started

	monkeypatch.setattr(asyncio, 'create_subprocess_exec', start)
	monkeypatch.setattr(OwnChromePortal, 'readers', set())

	def visit(*states):
		portal, states = OwnChromePortal(), list(states)
		portal.shown, portal.started = [], None

		async def look(show):
			portal.shown.append(show)
			return states.pop(0)

		portal.window.look = look
		made.append(portal)
		return portal

	yield visit
	for portal in made:
		await portal.close()


async def test_nothing_reads_the_window_before_the_student_has_signed_in(visits, monkeypatch):
	monkeypatch.setenv('GOOGLE_API_KEY', 'made-up')
	portal = visits('out', 'out', 'gone', 'in')
	await portal.open()
	assert [await portal.verify(refresh=again) for again in (False, False, True)] == [False] * 3 and not portal.started
	assert await portal.verify() and await portal.verify()
	# The window comes to the front at first, and after a press on the button.
	assert portal.shown == [True, False, True, False]
	assert portal.started.command[-1].startswith('ws://127.0.0.1:') and 'GOOGLE_API_KEY' not in portal.started.environment
	await portal.close()
	assert portal.started.returncode == 0


async def test_only_so_many_readers_run_at_once(visits, monkeypatch):
	monkeypatch.setattr(bridge, 'MOST_READERS', 1)
	first = visits('in')
	assert await first.verify()
	second = visits('in')
	with pytest.raises(RuntimeError):
		await second.verify()
	assert not second.started and second.failure == 'browser_error'
	await first.close()
	assert await visits('in').verify()
