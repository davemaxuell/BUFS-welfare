"""The profile window of the page."""

import json
from contextlib import contextmanager

from starlette.testclient import TestClient

from app import main

from .chat_page import idle_driver, tap, wait_for


@contextmanager
def assistant(database, driver=None):
	app = main.build_app(database=database, driver=driver or idle_driver)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		assert client.get('/').status_code == 200
		yield client


FIELDS = '#profile-fields'


def find(selector):
	return f'document.querySelector({json.dumps(selector)})'


def box(name):
	return f'#profile [data-pick="{name}"] input'


def press(tab, key, code):
	for kind in ('keyDown', 'keyUp'):
		tab.send('Input.dispatchKeyEvent', type=kind, key=key, code=key, windowsVirtualKeyCode=code)


def choose(tab, selector, text):
	"""Searches in a picker and takes the first match."""
	tab.js(f'{find(selector)}.focus(), {find(selector)}.select()')
	tab.send('Input.insertText', text=text)
	press(tab, 'Enter', 13)


def chip(name, value):
	return f'[data-chip="{name}"][value="{value}"]'


def stored(tab):
	return tab.js("fetch('/api/profile', {cache: 'no-store'}).then((r) => r.json())")


def settle(tab):
	wait_for(
		tab,
		"document.getAnimations().every((a) => a.playState !== 'running' || a.effect.getComputedTiming().iterations === Infinity)",
	)


def tap_profile(tab):
	"""In the side menu on a wide screen, in the bar on a narrow one."""
	tap(tab, '#menu-profile' if tab.js('innerWidth >= 768') else '#profile-toggle')


def open_profile(tab):
	tap_profile(tab)
	wait_for(tab, f'{find("#profile")}.open && !{find(FIELDS)}.disabled')
	settle(tab)


def load(tab, base):
	tab.goto(base, '!!document.querySelector("#ask-text")')
	tab.js("document.querySelector('[data-lang=en]').click()")
	wait_for(tab, "document.documentElement.lang === 'en'")
	settle(tab)
