"""Writes the addresses that the Chrome extension may read, from the lists of the e-Class card and the library card.

By hand, after a change in one of the two lists: `uv run python -m scripts.extension_addresses`. A test compares the file with them.
"""

import json
import re

from app import config
from app.features.eclass.container.site import ADDRESSES as ECLASS
from app.features.library.container.site import ADDRESSES as LIBRARY

FILE = config.ROOT / 'app/extension/addresses.js'
# What may stand in a gap of an address. A gap that is not named here takes a number.
GAPS = {'slug': r'[\w.~%-]+', 'page': r'[\w.~%-]+', 'day': r'\d{4}-\d\d-\d\d'}
# e-Class gives a file only with the key from the link to it.
KEY = r'(?:[?&]verifier=[\w-]+)?'
KEYED = ('file', 'bytes')


def pattern(address: str) -> str:
	parts = re.split(r'\{(\w+)\}', address)
	return ''.join(
		GAPS.get(part, r'\d+') if at % 2 else re.sub(r'([.?*+^$()\[\]{}|\\])', r'\\\1', part) for at, part in enumerate(parts)
	)


def script() -> str:
	lists = {
		'eclass': [pattern(address) + (KEY if name in KEYED else '') for name, address in ECLASS.items()],
		'library': [pattern(address) for address in LIBRARY.values()],
	}
	return (
		"'use strict';\n\n"
		'// Made by `uv run python -m scripts.extension_addresses` from the lists of the two cards. Never edit it by hand.\n'
		f'const ADDRESSES = {json.dumps(lists, indent=2)};\n'
	)


if __name__ == '__main__':
	FILE.write_text(script(), encoding='utf-8', newline='\n')
	print(f'{FILE.relative_to(config.ROOT)} is up to date.')
