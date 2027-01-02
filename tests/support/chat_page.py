"""The real page in a headless Chrome, with a scripted answer."""

import json
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import uvicorn

from app import main


@contextmanager
def local_chat(database, driver, **options):
	app = main.build_app(database=database, driver=driver, scope_check=False, **options)
	app.state.keepers = ()
	with serve_app(app) as base:
		yield base


@contextmanager
def serve_app(app):
	with socket.socket() as sock:
		sock.bind(('127.0.0.1', 0))
		sock.listen()
		instance = uvicorn.Server(uvicorn.Config(app, log_level='error', log_config=None))
		thread = threading.Thread(target=instance.run, kwargs={'sockets': [sock]}, daemon=True)
		thread.start()
		try:
			yield f'http://127.0.0.1:{sock.getsockname()[1]}/'
		finally:
			instance.should_exit = True
			thread.join(10)


def visit_chat(page, base, **options):
	"""Open the chat in Playwright and hide the tour for the rest of today."""
	page.goto(base, **options)
	if page.locator('#welcome').is_visible():
		page.locator('#welcome-today').click()


def submit(tab, text):
	tab.js(f"""(() => {{
		const input = document.querySelector('#ask-text');
		input.value = {json.dumps(text)};
		input.dispatchEvent(new Event('input', {{bubbles: true}}));
		document.querySelector('#ask').requestSubmit();
	}})()""")


def wait_for(tab, condition):
	deadline = time.monotonic() + 10
	while not tab.js(condition):
		assert time.monotonic() < deadline, (condition, tab.js('document.body.innerText.slice(-500)'))
		time.sleep(0.05)


def tap(tab, selector):
	"""A real pointer tap in the middle of the element, once the element is what sits there: a running view transition would take the tap."""
	point = f"""(() => {{
		const el = document.querySelector({json.dumps(selector)});
		const r = el.getBoundingClientRect();
		const x = r.left + r.width / 2, y = r.top + r.height / 2;
		return el.contains(document.elementFromPoint(x, y)) ? [x, y] : null;
	}})()"""
	wait_for(tab, f'{point} !== null')
	x, y = tab.js(point)
	tab.send('Input.dispatchMouseEvent', type='mouseMoved', x=x, y=y)
	for kind in ('mousePressed', 'mouseReleased'):
		tab.send('Input.dispatchMouseEvent', type=kind, x=x, y=y, button='left', clickCount=1)


def press_escape(tab):
	for kind in ('keyDown', 'keyUp'):
		tab.send('Input.dispatchKeyEvent', type=kind, key='Escape', code='Escape', windowsVirtualKeyCode=27)


def paint(name):
	"""JavaScript for the colour that a name of tokens.css has in the theme of the page, as a browser writes it."""
	return f"""(() => {{
		const drop = document.body.appendChild(document.createElement('i'));
		drop.style.color = 'var({name})';
		const {{ color }} = getComputedStyle(drop);
		drop.remove();
		return color;
	}})()"""


async def idle_driver(question, steps, emit):
	return {'type': 'done', 'answer': 'Done.'}


def open_home(tab, base, saved=()):
	"""The home screen in English for a student who saved these notices."""
	kept = [{**item, 'saved_at': 1_700_000_000_000 + i} for i, item in enumerate(saved)]
	tab.goto(base, '!!document.querySelector("#ask-text")')
	tab.js(
		f"window.old = true; localStorage.clear(); localStorage.setItem('playground.saved', {json.dumps(json.dumps(kept))}); true"
	)
	tab.goto(
		base, '!window.old && !!document.querySelector("#ask-text")'
	)  # same address, so the old page would pass for the new one
	tab.js("document.querySelector('[data-lang=en]').click()")
	wait_for(tab, "document.documentElement.lang === 'en'")


def answers(tab, count):
	wait_for(
		tab,
		f"document.querySelectorAll('.feed > .answer').length === {count} && !document.querySelector('.answer[aria-busy]') && !document.querySelector('#wait:not([hidden])')",
	)


def assert_absent_from_disk(folder: Path, *signals: bytes):
	for path in folder.rglob('*'):
		if path.is_file():
			data = path.read_bytes()
			assert all(value not in data for value in signals), path.name


def click(tab, selector):
	tab.js(f'document.querySelector({json.dumps(selector)}).click()')


def visible(tab, text):
	wait_for(
		tab,
		f'document.querySelector("#portal-session").checkVisibility() && document.querySelector("#portal-session").innerText.includes({json.dumps(text)})',
	)


def language(tab, name):
	click(tab, f'[data-lang={name}]')
	wait_for(tab, f'document.documentElement.lang === "{name}"')


def in_the_chat(tab, text):
	wait_for(tab, f'[...document.querySelectorAll(".answer .run-note")].some((note) => note.innerText === "{text}")')


def draft(tab):
	return tab.js('document.querySelector("#ask-text").value')


MENU_OPEN = "document.querySelector('#recent-menu').matches(':popover-open')"


def seed(tab, task, parent=None):
	"""Asks through the API as the page does, and waits for the answer."""
	receipt = tab.js(f"""fetch('/api/messages', {{
		method: 'POST', headers: {{'content-type': 'application/json'}},
		body: JSON.stringify({{message_id: crypto.randomUUID(), parent_id: {json.dumps(parent)}, task: {json.dumps(task)}, max_steps: 30}}),
	}}).then((response) => response.json())""")
	all_ended(tab)
	return receipt


def all_ended(tab):
	"""Waits until the server works on no question of this student any more."""
	wait_for(
		tab,
		"fetch('/api/conversations').then((r) => r.json()).then((items) => items.every((item) => !['queued', 'running'].includes(item.status)))",
	)
