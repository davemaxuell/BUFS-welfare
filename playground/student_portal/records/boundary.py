"""Data allowed to leave a private browser. No model decisions or topic matching."""

import re
from urllib.parse import quote

from .catalog import REPORTS
from .view import (
	ADDED,
	MAX_CONTROLS,
	MAX_LONG,
	MAX_OPTIONS,
	MAX_TYPED,
	PORTAL,
	as_form,
	checked_entries,
	checked_view,
	file_at,
	writable,
)

NAVIGATION = ('survey', 'follow', 'back', 'look', 'use', 'reclaim')

# These codes are the entire diagnostic channel. Never forward page text,
# exception strings, identities, URLs or a browser's idea of a session ID.
# unfinished comes from the library only: a step that the student has to finish on the library's own site.
FAILURES = ('unconfirmed', 'signed_out', 'browser_error', 'restricted', 'unfinished')

# A sign-in response may carry a fixed status only. No free text, URL, or metadata.
STATUS = {
	'open': ('waiting',),
	'verify': ('waiting', 'verified'),
	'recheck': ('waiting', 'verified'),
	'valid': ('verified', 'uncertain'),
	'close': ('closed',),
	'visit': ('manual',),
	'explore': ('manual',),
	'read': ('manual',),
	'assist': ('manual',),
	'present': ('changed',),
	'sent': ('sent', 'unsent'),
	'show': ('shown', 'manual'),
	'hide': ('manual',),
	'paper': ('paper', 'manual'),
	'fit': ('fitted',),
	**{op: ('changed', 'temporary') for op in NAVIGATION},
}


def excerpts(text: str) -> list[str]:
	lines = [' '.join(line.split()) for line in text.splitlines() if line.strip()]
	if not 1 <= len(lines) <= 32 or any(
		len(line) > 240 or re.search(r'[\x00-\x1f@]|://|\d{7,}|\d{2,3}[- ]\d{3,4}[- ]\d{4}', line) for line in lines
	):
		return []
	return lines


def valid_rows(rows) -> bool:
	return (
		isinstance(rows, list)
		and 1 <= len(rows) <= 32
		and all(isinstance(row, str) and 1 <= len(row) <= 240 for row in rows)
		and excerpts('\n'.join(rows)) == rows
	)


def valid_menu(options) -> bool:
	return (
		valid_rows(options)
		and len(options) <= 24
		and len(set(options)) == len(options)
		and all(len(name) <= 48 and name.isprintable() and not re.search(r'[:\d]', name) for name in options)
	)


def valid_cursor(cursor) -> bool:
	return isinstance(cursor, str) and re.fullmatch('[0-9a-f]{32}', cursor) is not None


# How wide and how high the picture of a form may be asked for. A phone is the narrowest, a large computer window the widest.
ROOM = ((320, 1280), (240, 1000))


def valid_room(room) -> bool:
	return (
		isinstance(room, list)
		and len(room) == 2
		and all(type(size) is int and least <= size <= most for size, (least, most) in zip(room, ROOM, strict=True))
	)


def valid_action(op, key, cursor=None, choice=None, option=None, text=None, filling=False, lookup=False):
	"""Only the browser can issue a choice. The model never gets a URL or a script.

	filling opens a page as a form, with a gate in front of whatever it sends. lookup says that a press only loads a
	list. A form that is opened with it is only searched, so nothing but such a press can ever send anything.
	"""
	if not isinstance(key, str) or key not in REPORTS or not REPORTS[key].readable:
		return False
	if type(filling) is not bool or type(lookup) is not bool or (lookup and not (op in ('survey', 'use') and filling)):
		return False
	if op != 'use' and (option is not None or text is not None):
		return False
	form = as_form(REPORTS[key], filling)
	if filling and not form:
		return False
	if op in ('survey', 'look') or (op == 'reclaim' and form):
		return cursor is None and choice is None
	if not valid_cursor(cursor):
		return False
	if op == 'use':
		return (
			type(choice) is int
			and 1 <= choice <= MAX_CONTROLS + len(ADDED)
			and (option is None or (type(option) is int and 0 <= option < MAX_OPTIONS))
			and (text is None or (isinstance(text, str) and writable(text, MAX_LONG if form else MAX_TYPED, form)))
			and (option is None or text is None)
		)
	return (op == 'back' and choice is None) or (op == 'follow' and type(choice) is int and 1 <= choice <= 24)


def valid_observation(reply, key):
	if not isinstance(key, str) or key not in REPORTS or not REPORTS[key].readable or not valid_cursor(reply.get('cursor')):
		return False
	if reply.keys() != {'state', 'cursor', 'options'}:
		return False
	options = reply['options']
	if reply['state'] == 'branches':
		return options == [] or valid_menu(options)
	return reply['state'] == 'link' and options == [REPORTS[key].title]


def checked_reply(op: str, reply, key: str = '', filling: bool = False) -> dict:
	if isinstance(reply, dict):
		state = reply.get('state')
		if reply.keys() == {'state'} and op in STATUS and (state in STATUS[op] or state in FAILURES):
			return {'state': state}
		if op == 'present' and state == 'shown' and reply.keys() == {'state', 'filled'}:
			filled = checked_entries(reply['filled'])
			if filled is not None:
				return {'state': 'shown', 'filled': filled}
		if op in NAVIGATION and state == 'page' and isinstance(key, str) and key in REPORTS and REPORTS[key].readable:
			view = checked_view({name: value for name, value in reply.items() if name not in ('state', 'cursor')}, key, filling)
			if view and valid_cursor(reply.get('cursor')):
				return {'state': 'page', 'cursor': reply['cursor'], **view}
		if op == 'use' and state == 'file' and reply.keys() == {'state', 'address'}:
			# Where a file lies is all that is told. It is read elsewhere, without the student's sign-in.
			address = reply['address']
			if isinstance(address, str) and address.isprintable() and file_at(PORTAL + quote(address)) == address:
				return reply
		if op in NAVIGATION and valid_observation(reply, key):
			return reply
		if op == 'visit' and state == 'menu' and reply.keys() == {'state', 'options'} and valid_menu(reply['options']):
			return reply
		if (
			op in ('visit', 'explore', 'read')
			and state == 'review'
			and reply.keys() <= {'state', 'rows', 'targeted'}
			and isinstance(reply.get('targeted', False), bool)
			and not (op == 'read' and reply.get('targeted'))
			and valid_rows(reply.get('rows'))
		):
			return reply
	return {'state': 'expired'}
