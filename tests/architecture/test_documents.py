"""Every link in the documents leads somewhere, every path that they name exists, and every feature has its page."""

import os
import re
from pathlib import Path, PurePosixPath
from urllib.parse import unquote

from tests.architecture.project import MADE_BY_PROGRAMS, ROOT, tree

# Private, made while the app is used, or another project. They stand in the project folder and never enter Git, so a
# document may name them and never link to them.
NOT_OURS = {'data', 'output', 'third_party/browser-use', 'docs/research/private'}
# A record of an earlier day may name the files of that day. Its links must still work.
HISTORY = 'docs/archive/'
# Some how-to pages carry a made-up feature through every step. Its files are not in the project.
MADE_UP = {'docs/how-to/add-a-feature.md': 'shuttle', 'docs/how-to/add-a-sign-in-card.md': 'clinic'}

GLANCE = (
	'Purpose',
	'Entry points',
	'Source files',
	'Frontend files',
	'Dependencies',
	'Configuration',
	'Tests',
	'Extension points',
)

FENCE = re.compile(r'^( *)(```+|~~~+).*?^ *\2 *$', re.M | re.S)
CODE = re.compile(r'(`+)(.+?)\1')
LINK = re.compile(r'\]\(\s*<?([^)\s>]+)>?(?:\s+"[^"]*")?\s*\)')
ADDRESS = re.compile(r'\b(?:href|src)\s*=\s*"([^"]*)"')
IDENTITY = re.compile(r'\b(?:id|name)\s*=\s*"([^"]*)"')
ROW = re.compile(r'^\| ([A-Z][^|]*) \|(.*)\|$', re.M)
HEADING = re.compile(r'^#{1,6} +(.+?) *#* *$', re.M)
ELSEWHERE = re.compile(r'[a-z][a-z0-9+.-]*:|/', re.I)  # another site, or an address of the server


def names(root: Path) -> set[str]:
	"""Every file and folder of the project. Windows would accept the wrong case, so the names are compared here."""
	found = {''}
	for folder, folders, files in os.walk(root):
		inside = Path(folder).relative_to(root)
		folders[:] = [
			name
			for name in folders
			if name not in MADE_BY_PROGRAMS and (inside / name).as_posix() not in NOT_OURS and not name.startswith('.')
		]
		found |= {(inside / name).as_posix() for name in (*folders, *files)}
	return found


def anchors(document: str, text: str) -> set[str]:
	if document.endswith('.html'):
		return set(IDENTITY.findall(text))
	found = set(IDENTITY.findall(text))
	for heading in HEADING.findall(FENCE.sub('', text)):
		words = re.sub(r'\[([^]]*)\]\([^)]*\)', r'\1', heading).lower()
		slug = re.sub(r'[^\w\- ]', '', words).replace(' ', '-')
		count, name = 0, slug
		while name in found:
			count += 1
			name = f'{slug}-{count}'
		found.add(name)
	return found


def problems(root: Path) -> list[str]:
	paths = names(root)
	tops = {path for path in paths if path and '/' not in path and (root / path).is_dir()}
	texts = {
		path: (root / path).read_text(encoding='utf-8')
		for path in sorted(paths)
		if path.endswith('.md') or (path.startswith('docs/') and path.endswith('.html'))
	}
	found = []
	for document, text in texts.items():
		prose = FENCE.sub('', text)
		links = (
			ADDRESS.findall(text) if document.endswith('.html') else LINK.findall(CODE.sub('', prose)) + ADDRESS.findall(prose)
		)
		for link in links:
			if ELSEWHERE.match(link):
				continue
			address, _, anchor = unquote(link).partition('#')
			target = os.path.normpath(PurePosixPath(document).parent / address.partition('?')[0]) if address else document
			target = '' if target == '.' else target.replace(os.sep, '/')
			if target not in paths:
				found.append(f'{document}: the link {link} leads to {target}, which does not exist. Correct the link.')
			elif anchor and target in texts and anchor not in anchors(target, texts[target]):
				found.append(
					f'{document}: the link {link} names a heading that {target} does not have. Correct the part after #.'
				)
		if document.startswith(HISTORY) or document.endswith('.html'):
			continue
		for word in (word for _, code in CODE.findall(prose) for word in code.split()):
			path = word.rstrip('/.,')
			if path.partition('/')[0] not in tops or '/' not in word or re.search(r'[<>*{}…]', word) or path in paths:
				continue
			if (made_up := MADE_UP.get(document)) and made_up in path:
				continue
			if any(f'{path}/'.startswith(f'{place}/') for place in NOT_OURS):
				continue
			found.append(f'{document}: `{word}` does not exist. Write the new place of the file, or take it out.')
	return found


def feature_page_problems(root: Path) -> list[str]:
	"""A developer looks at the page of a feature before the code, and finds the same eight answers on each of them."""
	features = [path.name for path in sorted((root / 'app' / 'features').iterdir()) if (path / '__init__.py').exists()]
	found = []
	for name in (*features, 'research'):
		page = root / 'docs' / 'features' / f'{name.replace("_", "-")}.md'
		where = page.relative_to(root).as_posix()
		if not page.exists():
			found.append(f'{where} does not exist. Write it, with the table "At a glance".')
			continue
		_, _, rest = page.read_text(encoding='utf-8').partition('\n## At a glance\n')
		answers = [(row[1].strip(), row[2].strip()) for row in ROW.finditer(rest.partition('\n## ')[0])]
		if tuple(question for question, _ in answers) != GLANCE:
			found.append(f'{where}: the table "At a glance" needs these rows in this order: {", ".join(GLANCE)}.')
		found += [
			f'{where}: "{question}" has no answer. Write "None" if there is none.' for question, answer in answers if not answer
		]
	return found


def test_every_link_and_every_named_path_exists():
	assert not (found := problems(ROOT)), '\n'.join(['', *found])


def test_every_feature_has_a_page_with_the_same_table():
	assert not (found := feature_page_problems(ROOT)), '\n'.join(['', *found])


def test_a_missing_or_incomplete_page_is_found(tmp_path):
	rows = [f'| {question} | An answer. |' for question in GLANCE]
	table = '\n'.join(
		['# Page', '', '## At a glance', '', '| | |', '| --- | --- |', *rows, '', '## More', '', '| Purpose | |', '']
	)
	content = {
		**{f'app/features/{name}/__init__.py': '' for name in ('good_one', 'gone', 'short', 'silent')},
		'app/features/__pycache__/x.pyc': '',
		'docs/features/good-one.md': table,
		'docs/features/research.md': table,
		'docs/features/short.md': table.replace(rows[2] + '\n', ''),
		'docs/features/silent.md': table.replace(rows[3], '| Frontend files | |'),
	}
	assert [found.split('. ')[0] for found in feature_page_problems(tree(tmp_path, content))] == [
		'docs/features/gone.md does not exist',
		f'docs/features/short.md: the table "At a glance" needs these rows in this order: {", ".join(GLANCE)}.',
		'docs/features/silent.md: "Frontend files" has no answer',
	]


def test_each_kind_of_mistake_is_found(tmp_path):
	content = {
		'app/chat/runs.py': '',
		'data/private.md': '[not read](gone.md)',
		'docs/good.md': (
			'# A page: with `code`\n\n[here](#a-page-with-code) [file](../app/chat/runs.py) [folder](../app/) [web](https://a.test/x)\n'
			'`app/chat/runs.py` `uv run pytest app/chat/` `app/<feature>/` `chat/gone.py` `[code](gone.md)`\n'
			'`docs/research/private/` `data/private.md`\n\n'
			'```sh\ncat app/made/in/a/fence.py\n# [no](link.md)\n```\n'
		),
		'docs/page.html': '<h2 id="top">Page</h2><a href="#top">up</a><img src="gone.png"><a href="/static/x.js">served</a>',
		'docs/archive/old.md': 'It was in `app/old.py`. [Gone](old.png)\n',
		'docs/bad.md': (
			'[file](gone.md) [case](Good.md) [heading](good.md#another) [id](page.html#bottom) ![picture](gone.png)\n'
			'`app/gone.py` and `uv run pytest app/gone/`\n'
		),
	}
	assert [found.split('. ')[0] for found in problems(tree(tmp_path, content))] == [
		'docs/archive/old.md: the link old.png leads to docs/archive/old.png, which does not exist',
		'docs/bad.md: the link gone.md leads to docs/gone.md, which does not exist',
		'docs/bad.md: the link Good.md leads to docs/Good.md, which does not exist',
		'docs/bad.md: the link good.md#another names a heading that docs/good.md does not have',
		'docs/bad.md: the link page.html#bottom names a heading that docs/page.html does not have',
		'docs/bad.md: the link gone.png leads to docs/gone.png, which does not exist',
		'docs/bad.md: `app/gone.py` does not exist',
		'docs/bad.md: `app/gone/` does not exist',
		'docs/page.html: the link gone.png leads to docs/gone.png, which does not exist',
	]


def test_a_made_up_feature_is_allowed_only_on_its_own_page(tmp_path):
	pages = dict.fromkeys((*MADE_UP, 'docs/how-to/other.md'), '`docs/shuttle/x.py` `docs/clinic/x.py`')
	assert [found.partition(' does')[0] for found in problems(tree(tmp_path, pages))] == [
		'docs/how-to/add-a-feature.md: `docs/clinic/x.py`',
		'docs/how-to/add-a-sign-in-card.md: `docs/shuttle/x.py`',
		'docs/how-to/other.md: `docs/shuttle/x.py`',
		'docs/how-to/other.md: `docs/clinic/x.py`',
	]
