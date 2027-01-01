"""Every address that a page names is one the app answers, every script of app/frontend/ belongs to one page, and the scripts
of a page never declare the same name twice.

The addresses are read from the files, so that moving a file changes nothing here.
"""

import re
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urljoin

from starlette.testclient import TestClient

from app.core.web_policy import file_now
from app.main import build_app
from scripts.research_inspector.app import build_app as build_inspector
from tests.architecture import project
from tests.architecture.project import tree

# What each app's pages are made of: the chat page with the sign-in display, and the research inspector.
PAGES = {'chat': ('app/frontend', 'app/core/browser/display'), 'inspector': ('scripts/research_inspector/static',)}
SERVED = 'app/frontend'  # the folder that the app serves as /static
ADDRESS = re.compile(r'(?<![\w./-])/(?:static|shared)/[\w./-]*\w\.\w+')
IN_STYLE = re.compile(r"""url\(\s*(['"]?)(.*?)\1\s*\)""")  # a style sheet may name a neighbour without the folder
SCRIPT = re.compile(r"""<script\b[^>]*?\bsrc=["']([^"']+)["']""")
DECLARED = re.compile(r'^(?:async )?(?:function\*?|const|let|var|class) ([\w$]+)', re.M)  # at the top level nothing is indented

Get = Callable[[str], tuple[int, str]]  # an address -> the status the app answers with, and the text


def page_problems(folder: Path, apps: dict[str, Get]) -> list[str]:
	problems, loaded, declared = [], {}, {}
	for app, places in PAGES.items():
		asked = {}  # address -> the first file that names it
		sources = [
			p for place in places for kind in ('html', 'css', 'js', 'mjs') for p in project.files(folder / place, f'*.{kind}')
		]
		for path in sources:
			file, text = path.relative_to(folder).as_posix(), path.read_text(encoding='utf-8')
			for address in ADDRESS.findall(text):
				asked.setdefault(address, file)
			if app == 'chat' and path.suffix == '.html':
				for address in SCRIPT.findall(re.sub(r'<!--.*?-->', '', text, flags=re.S)):
					loaded.setdefault(address, []).append(file)
		waiting = list(asked)
		for address in waiting:  # grows while it runs: a style sheet names more
			status, text = apps[app](address)
			if status != 200:
				problems.append(
					f'{asked[address]} asks for {address} and the app answers {status}. Fix the address or add the file.'
				)
			elif address.endswith('.css'):
				for _, named in IN_STYLE.findall(text):
					other = urljoin(address, named).partition('#')[0].partition('?')[0]
					if other.startswith('/') and other not in asked:
						asked[other] = address
						waiting.append(other)
	for path in project.files(folder / SERVED, '*.js') + project.files(folder / SERVED, '*.mjs'):
		file = path.relative_to(folder).as_posix()
		by = loaded.get(f'/static/{path.relative_to(folder / SERVED).as_posix()}', [])
		if len(by) != 1:
			pages = ', '.join(by) or 'no page'
			problems.append(
				f'{file} is loaded by {pages}. A script of {SERVED}/ belongs to exactly one: add or remove its <script> tag.'
			)
			continue
		for name in set(DECLARED.findall(path.read_text(encoding='utf-8'))):
			declared.setdefault((by[0], name), []).append(file)
	for (_, name), files in declared.items():
		if len(files) > 1:
			problems.append(f'{" and ".join(files)} declare {name}. The scripts of a page share all names: rename one.')
	return sorted(problems)


def answers(app) -> Get:
	client = TestClient(app, base_url='http://127.0.0.1')

	def get(address):
		response = client.get(address)
		return response.status_code, response.content.decode('utf-8', 'replace')

	return get


def real_apps(tmp_path: Path) -> dict[str, Get]:
	return {'chat': answers(build_app(database=tmp_path / 'chats.sqlite3')), 'inspector': answers(build_inspector())}


def test_every_address_of_the_pages_is_answered_and_every_script_has_one_page(tmp_path):
	problems = page_problems(project.ROOT, real_apps(tmp_path))
	assert not problems, '\n' + '\n'.join(problems)


def test_a_style_sheet_names_each_file_with_its_fingerprint():
	"""The server adds it only to the addresses in the pages. With a wrong one a browser asks for the font on every visit."""
	frontend, wrong = project.ROOT / SERVED, []
	for sheet in project.files(frontend, '*.css'):
		address = f'/static/{sheet.relative_to(frontend).as_posix()}'
		for _, named in IN_STYLE.findall(sheet.read_text(encoding='utf-8')):
			if named.startswith(('#', 'data:')):
				continue
			fingerprint, _ = file_now(frontend / urljoin(address, named.partition('?')[0]).removeprefix('/static/'))
			right = f'{named.partition("?")[0]}?v={fingerprint}'
			if named != right:
				wrong.append(f'{address} names {named}. It must be {right}')
	assert not wrong, '\n' + '\n'.join(wrong)


def test_every_script_of_the_chat_page_is_fetched_at_once():
	"""A browser takes scripts at the end of a page for unimportant and fetches only a few of them at a time."""
	page = (project.ROOT / SERVED / 'index.html').read_text(encoding='utf-8').partition('<body')[2]
	scripts = re.findall(r'<script\b[^>]*>', re.sub(r'<template\b.*?</template>|<!--.*?-->', '', page, flags=re.S))
	assert len(scripts) > 30
	assert [script for script in scripts if 'fetchpriority="high"' not in script] == []


def test_a_missing_file_and_a_stray_script_are_named(tmp_path):
	folder = tree(
		tmp_path / 'broken',
		{
			'app/frontend/index.html': '<script src="/static/gone.js"></script><!-- <script src="/static/start.js"></script> -->',
			'app/frontend/start.js': '',
			'scripts/research_inspector/static/index.html': '<link href="/shared/not-shared.css">',
		},
	)
	# The real apps, so that the answer for a missing file is theirs.
	problems = page_problems(folder, real_apps(tmp_path))
	assert [problem.partition('. ')[0] for problem in problems] == [
		'app/frontend/index.html asks for /static/gone.js and the app answers 404',
		'app/frontend/start.js is loaded by no page',
		'scripts/research_inspector/static/index.html asks for /shared/not-shared.css and the app answers 404',
	]


def test_a_name_that_two_scripts_of_one_page_declare_is_named(tmp_path):
	scripts = {
		'app/frontend/a.js': 'function draw() {}\nconst own = () => {\n  const inner = 1;\n};',
		'app/frontend/b.js': 'async function draw() {}\nlet inner;',
		'app/frontend/other.js': 'const draw = 1;',
	}
	pages = {
		'app/frontend/index.html': '<script src="/static/a.js"></script><script src="/static/b.js"></script>',
		'app/core/browser/display/index.html': '<script src="/static/other.js"></script>',
	}
	found = page_problems(tree(tmp_path, scripts | pages), dict.fromkeys(('chat', 'inspector'), lambda address: (200, '')))
	assert found == ['app/frontend/a.js and app/frontend/b.js declare draw. The scripts of a page share all names: rename one.']


def test_a_script_of_two_pages_and_a_missing_neighbour_of_a_style_sheet_are_named(tmp_path):
	folder = tree(
		tmp_path,
		{
			'app/frontend/index.html': '<link href="/static/fonts/a.css"><script src="/static/a.js"></script>',
			'app/frontend/a.js': '',
			'app/core/browser/display/index.html': '<script src="/static/a.js"></script>',
		},
	)
	served = {'/static/fonts/a.css': "src: url('gone.woff2')", '/static/a.js': ''}
	get = lambda address: (200, served[address]) if address in served else (404, '')
	assert [problem.partition('. ')[0] for problem in page_problems(folder, {'chat': get, 'inspector': get})] == [
		'/static/fonts/a.css asks for /static/fonts/gone.woff2 and the app answers 404',
		'app/frontend/a.js is loaded by app/frontend/index.html, app/core/browser/display/index.html',
	]
