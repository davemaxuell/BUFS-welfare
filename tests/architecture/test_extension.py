"""The Chrome extension stands apart from the app, so nothing else notices when the two no longer fit together."""

import base64
import hashlib
import json
import re

from app import config
from app.features.eclass import demo as eclass
from app.features.library import demo as library
from scripts import extension_addresses

FOLDER = config.ROOT / 'app/extension'
MANIFEST = json.loads((FOLDER / 'manifest.json').read_text('utf-8'))


def test_the_extension_knows_the_addresses_of_the_cards_and_no_others():
	assert extension_addresses.FILE.read_text('utf-8') == extension_addresses.script(), (
		'Run `uv run python -m scripts.extension_addresses`, and give the extension a new version.'
	)


def test_the_extension_lets_every_address_through_that_the_cards_ask_for():
	known = json.loads(extension_addresses.script().partition('ADDRESSES = ')[2].rstrip(';\n'))
	files = [f'/files/{number}/download?download_frd=1&preview=1&verifier=Ab-_9' for number in (1, 20)]
	for card, asked in (('eclass', [*eclass.answers(), *files]), ('library', library.answers())):
		assert not [path for path in asked if not any(re.fullmatch(address, path, re.ASCII) for address in known[card])]


def test_the_page_calls_the_extension_by_the_number_that_chrome_gives_it():
	number = hashlib.sha256(base64.b64decode(MANIFEST['key'])).hexdigest()[:32]
	page = (config.FRONTEND / 'components/sign_in/own-chrome.js').read_text('utf-8')
	assert re.findall(r"EXTENSION = '(\w+)'", page) == [''.join(chr(ord('a') + int(digit, 16)) for digit in number)]


def test_the_extension_reaches_only_the_sites_that_it_reads():
	read = re.findall(r"home: '([^']+)'", (FOLDER / 'worker.js').read_text('utf-8'))
	lent = re.findall(r"^const PORTAL = '([^']+)';", (FOLDER / 'lend.js').read_text('utf-8'), re.M)
	assert MANIFEST['host_permissions'] == [f'{home}/*' for home in (*read, *lent)] and len(lent) == 1
	assert MANIFEST['permissions'] == ['cookies', 'debugger', 'declarativeNetRequest', 'scripting', 'storage']
	assert 'content_scripts' not in MANIFEST


def test_only_the_app_can_ask_the_extension_and_no_other_program_on_the_computer():
	assert MANIFEST['externally_connectable'] == {
		'matches': ['https://bufs-welfare-staging.up.railway.app/*', 'http://127.0.0.1:7861/*']
	}
