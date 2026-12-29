"""Who may import whom. A new folder in app/, or a new dependency between two, is a line in the tables below."""

import sys
from graphlib import TopologicalSorter
from pathlib import Path

import pytest

from tests.architecture import project
from tests.architecture.project import AGENT_TOOLS, tree

OUTSIDE = ('evaluation', 'scripts', 'tests')
# Not features: whoever may use one of these may use all of it. 'core' means the modules directly in app/core/.
BASE = {'config', 'core', 'core/ai', 'tools', 'agent tools'}
SIGN_IN = {'core/sessions', 'core/browser'}
CARDS = {'timetable', 'student_portal', 'eclass', 'library'}
ASSEMBLE = {'main'}  # it builds the app, so it may use every part of it

ALLOWED = {
	'app': set(),
	'config': set(),
	'agent tools': set(),
	'core': {'config'},
	'core/ai': {'config', 'core'},
	'core/sessions': {'config', 'core'},
	'core/browser': {'config', 'core', 'core/sessions'},
	'tools': {'config', 'core', 'core/ai', 'agent tools'},
	# student_portal only for its catalog: the AI is told what the portal can do
	'research': BASE | {'profile', 'notices', 'student_portal'},
	'features': set(),
	'chat': BASE | {'research', 'profile', 'notices'},
	'notices': BASE,
	'academic_calendar': BASE | {'research'},
	'profile': BASE,
	'account': BASE,
	**{card: BASE | SIGN_IN for card in CARDS},
}

# What others may use of a feature or of the research, as paths below its folder. '' is the package itself.
PUBLIC = {
	'research': {
		'agents.goals',
		'agents.scope_replies',
		'events',
		'evidence.answer_images',
		'limits',
		'memory.notes',
		'question',
	},
	'student_portal': {'container.catalog'},
	'notices': {''},
	'profile': {'profiles', 'store'},
}
ALSO_PUBLIC = {('academic_calendar', 'research'): {'search.public_search'}}  # it searches the web for the year's PDF

WHY = {
	'core': 'app/core/ is used by several features and knows none of them',
	'core/sessions': 'a session knows neither the browser nor the card that uses it',
	'core/browser': 'the private browser is the platform of every card and knows no card',
	'tools': 'app/tools/ reads for everybody and knows no feature',
}


def area_of(module: str) -> str | None:
	"""The part of the project that a module belongs to, None for what is installed."""
	top, *rest = module.split('.')
	if top in AGENT_TOOLS:
		return 'agent tools'
	if top in OUTSIDE:
		return top
	if top != 'app':
		return None
	if not rest:
		return 'app'
	if rest[0] == 'features' and len(rest) > 1:
		return rest[1]
	if rest[0] == 'core' and len(rest) > 1 and (len(rest) > 2 or f'core/{rest[1]}' in ALLOWED):
		return f'core/{rest[1]}'
	return rest[0]


def below(module: str, area: str) -> str:
	"""The part of a module's name below the folder of its feature or of the research."""
	folder = 'app.research' if area == 'research' else f'app.features.{area}'
	return module.removeprefix(folder).lstrip('.')


def import_problems(folder: Path) -> list[str]:
	known, problems = project.modules(folder), []
	for name, path in known.items():
		source, file = area_of(name), path.relative_to(folder).as_posix()
		if source in OUTSIDE:
			continue
		if source not in ALLOWED and source not in ASSEMBLE:
			problems.append(
				f'{path.parent.relative_to(folder).as_posix()}/ has no row in ALLOWED ({__name__}). Say what it may use.'
			)
			continue
		for found in project.imports(path, name, known):
			target = area_of(found.target)
			where = f'{file}:{found.line} imports {found.target}.'
			if target in (None, source):
				continue
			if target in OUTSIDE:
				problems.append(f'{where} The app never imports {target}/. Move what it needs into app/.')
			elif source == 'agent tools':
				problems.append(f"{where} The agent's own Python cannot see app. Pass the value in, or move the code here.")
			elif source in ASSEMBLE:
				continue
			elif target not in ALLOWED[source]:
				why = WHY.get(source) or ('the private cards never use each other' if {source, target} <= CARDS else '')
				problems.append(
					f'{where} {source} may not use {target}{": " + why if why else ""}. '
					'Move what both need into app/core/ or app/tools/, or let app/main.py hand it over.'
				)
			elif target not in BASE | SIGN_IN:
				part, public = below(found.target, target), PUBLIC.get(target, set()) | ALSO_PUBLIC.get((source, target), set())
				if part not in public:
					names = ', '.join(sorted(name or 'the package itself' for name in public)) or 'nothing'
					problems.append(
						f'{where} Of {target}, {source} may use only {names}. '
						f'Ask {target} for it through one of those, or add the module to PUBLIC on purpose.'
					)
	return sorted(set(problems))


def tool_name_problems(folder: Path) -> list[str]:
	"""app/tools/ is on the path itself. A module that is found under two names is loaded twice, and an error that one copy
	raises is not caught by the other. A name of Python's own library would hide that library."""
	known, problems = project.modules(folder), []
	tools = {path.relative_to(folder).with_suffix('').parts[2] for path in project.files(folder / 'app' / 'tools', '*.py')}
	for name, path in known.items():
		for found in project.imports(path, name, known):
			top, *rest = found.target.split('.')
			where = f'{path.relative_to(folder).as_posix()}:{found.line} imports {found.target}.'
			if top == 'app' and rest[:1] == ['tools'] and rest[1:2] and rest[1] in AGENT_TOOLS:
				problems.append(f'{where} Everybody imports it as {".".join(rest[1:])}.')
			elif top in tools - AGENT_TOOLS:
				problems.append(f'{where} It is a tool of the server. Import it as app.tools.{found.target}.')
	for name in sorted(tools & sys.stdlib_module_names):
		problems.append(
			f'app/tools/ has a "{name}", which is also a module of Python itself. The agent may need that one. Rename it.'
		)
	return sorted(set(problems))


def private_problems(folder: Path) -> list[str]:
	"""A module that begins with _ belongs to its package. Tests may look inside."""
	known, problems = project.modules(folder), []
	for name, path in known.items():
		if area_of(name) == 'tests':
			continue
		for found in project.imports(path, name, known):
			package, private, _ = found.target.rpartition('._') if found.target in known else ('', '', '')
			if private and not (name == package or name.startswith(package + '.')):
				problems.append(
					f'{path.relative_to(folder).as_posix()}:{found.line} imports {found.target}. '
					f'It belongs to {package}. Let {package} offer what is needed.'
				)
	return sorted(set(problems))


@pytest.mark.parametrize('rule', [import_problems, tool_name_problems, private_problems])
def test_the_project_keeps_the_rule(rule):
	problems = rule(project.ROOT)
	assert not problems, '\n' + '\n'.join(problems)


def test_the_tables_have_no_circle():
	TopologicalSorter({name: uses - {name} for name, uses in ALLOWED.items()}).prepare()


@pytest.mark.parametrize(
	'file, line, told',
	[
		('app/core/a.py', 'from app.features.chat import routes', 'core may not use chat'),
		(
			'app/core/sessions/a.py',
			'def f():\n\tfrom ...features.eclass import flow',
			'app/core/sessions/a.py:2 imports app.features.eclass.flow. core/sessions may not',
		),
		('app/core/sessions/a.py', 'from app.core.browser import bridge', 'core/sessions may not use core/browser'),
		('app/tools/a.py', 'from app.features.chat import routes', 'tools may not use chat'),
		('app/features/eclass/a.py', 'import app.features.library.flow', 'the private cards never use each other'),
		(
			'app/features/chat/a.py',
			'from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n\tfrom app.features.eclass import flow',
			'chat may not use eclass',
		),
		('app/research/a.py', 'from app.features.notices import _sources', 'research may use only the package itself'),
		('app/features/chat/a.py', 'from app.research.search.public_search import find', 'chat may use only agents.goals'),
		('app/main.py', 'from tests.support import chrome', 'The app never imports tests/'),
		('app/tools/web_tools/new.py', 'from app import config', "The agent's own Python cannot see app"),
		('app/features/payments/a.py', '', 'app/features/payments/ has no row in ALLOWED'),
		('app/core/payments/a.py', '', 'app/core/payments/ has no row in ALLOWED'),
	],
)
def test_a_wrong_import_is_named(tmp_path, file, line, told):
	others = [
		'config',
		'core/browser/bridge',
		'features/chat/routes',
		'features/eclass/flow',
		'features/library/flow',
		'features/notices/_sources',
		'research/search/public_search',
	]
	content = {f'app/{name}.py': '' for name in others}
	problems = import_problems(tree(tmp_path, {**content, 'tests/support/chrome.py': '', file: line}))
	assert len(problems) == 1 and told in problems[0], problems


def test_what_the_tables_allow_is_not_named(tmp_path):
	content = {
		'app/main.py': 'from app.features.eclass import flow',
		'app/features/academic_calendar/a.py': 'from app.research.search.public_search import find',
		'app/features/eclass/flow.py': 'from app.core.browser import bridge\nfrom app.core.sessions import api',
		'app/features/notices/__init__.py': '',
		'app/core/browser/bridge.py': 'from app.core.sessions import api',
		'app/core/sessions/api.py': 'from app.core import clock',
		'app/core/clock.py': '',
		'app/research/a.py': 'from app.features import notices\nfrom app.tools import vision_reader\nimport web_tools',
		'app/research/search/public_search.py': '',
		'app/tools/vision_reader/__init__.py': '',
		'app/tools/web_tools/__init__.py': '',
	}
	assert import_problems(tree(tmp_path, content)) == tool_name_problems(tmp_path) == []


def test_a_private_module_is_used_in_its_package_only(tmp_path):
	content = {
		'app/tools/document_reader/__init__.py': 'from . import _pdf',
		'app/tools/document_reader/_pdf.py': 'from ._model import Page',
		'app/tools/document_reader/_model.py': '',
		'tests/a.py': 'from document_reader import _pdf',
	}
	assert private_problems(tree(tmp_path, content)) == []
	line = 'from document_reader._model import Page'
	problems = private_problems(tree(tmp_path, {**content, 'app/features/eclass/papers.py': line}))
	assert problems == [
		'app/features/eclass/papers.py:1 imports document_reader._model. It belongs to document_reader. '
		'Let document_reader offer what is needed.'
	]


@pytest.mark.parametrize(
	'file, line, told',
	[
		('app/tools/html.py', '', '"html", which is also a module of Python itself'),
		('tests/a.py', 'from app.tools.web_tools import page', 'Everybody imports it as web_tools.'),
		('app/research/a.py', 'from app.tools import web_tools', 'Everybody imports it as web_tools.'),
		('app/research/a.py', 'import vision_reader', 'Import it as app.tools.vision_reader'),
	],
)
def test_a_tool_under_a_wrong_name_is_named(tmp_path, file, line, told):
	tools = {'app/tools/web_tools/page.py': '', 'app/tools/vision_reader/__init__.py': ''}
	problems = tool_name_problems(tree(tmp_path, {**tools, file: line}))
	assert len(problems) == 1 and told in problems[0], problems
