"""Each image holds what its programs import, and every place that names a tag says the same one.

What an image lacks only shows when a student signs in, so it is read from the sources here, without Docker.
"""

import re
import sys
from functools import cache
from importlib.metadata import packages_distributions
from pathlib import Path

import pytest

from tests.architecture import project
from tests.architecture.project import CODE, tree

TAG = re.compile(r'\b(bufs-[a-z]+):(\d[\w.-]*)')
installed = cache(packages_distributions)
# The one import that the image need not hold: the demo runs the same worker on this computer.
DEMO = ('app/features/student_portal/container/worker.py', 'app.features.student_portal.demo.simulation')


def packages_of(module: str) -> set[str]:
	"""The names that install a module. PIL comes from pillow."""
	return {project.package(name) for name in (module, *installed().get(module, ()))}


def image_problems(folder: Path) -> list[str]:
	known, problems = project.modules(folder), set()
	names = {path: name for name, path in known.items()}
	for image in project.images(folder).values():
		waiting, seen = [], set()
		for path in image.needs:
			file = path.relative_to(folder).as_posix()
			if (CODE / file).as_posix() not in image.holds:
				problems.add(f'{file} is not in the image of {image.dockerfile}. Copy it, and let it in with its .dockerignore.')
			elif path in names:
				waiting.append(names[path])
		while waiting:
			name = waiting.pop()
			if name in seen:
				continue
			seen.add(name)
			file = known[name].relative_to(folder).as_posix()
			for found in project.imports(known[name], name, known):
				where, top = f'{file}:{found.line} imports {found.target}.', found.target.partition('.')[0]
				if found.target in known:
					if (CODE / known[found.target].relative_to(folder)).as_posix() in image.holds:
						waiting.append(found.target)
					elif (file, found.target) != DEMO:
						problems.add(
							f'{where} It is not in the image of {image.dockerfile}. Copy it and let it in, or do without it.'
						)
				elif top not in sys.stdlib_module_names and not packages_of(top) & image.packages:
					problems.add(f'{where} {image.dockerfile} does not install it. Add it to requirements.txt, or do without it.')
	return sorted(problems)


def tag_problems(folder: Path) -> list[str]:
	"""start.bat builds an image, a bridge starts it and the documents name it. docs/archive/ and the changelog keep old tags."""
	documents = [p for p in project.files(folder / 'docs', '*.md') if 'archive' not in p.relative_to(folder).parts]
	documents += [p for p in folder.glob('*.md') if p.name != 'CHANGELOG.md']
	said: dict[str, dict[str, set[str]]] = {}
	for path in [
		folder / 'start.bat',
		*project.files(folder / 'infrastructure', 'Dockerfile'),
		*project.files(folder / 'app', '*.py'),
		*documents,
	]:
		for image, tag in TAG.findall(path.read_text(encoding='utf-8')):
			said.setdefault(image, {}).setdefault(tag, set()).add(path.relative_to(folder).as_posix())
	problems = []
	for image, tags in sorted(said.items()):
		if len(tags) > 1:
			told = '; '.join(f'{tag} in {", ".join(sorted(where))}' for tag, where in sorted(tags.items()))
			problems.append(f'{image} has several tags: {told}. Change them together.')
	built = {image for image, _ in TAG.findall((folder / 'start.bat').read_text(encoding='utf-8'))}
	return problems + [f'start.bat does not build {name}. Add its line.' for name in project.images(folder) if name not in built]


@pytest.mark.parametrize('rule', [image_problems, tag_problems])
def test_the_project_keeps_the_rule(rule):
	problems = rule(project.ROOT)
	assert not problems, '\n' + '\n'.join(problems)


# A small project that keeps both rules: a base image and one image on it. Each case below breaks one thing.
START = '# docker build --tag bufs-eclass:3 .\nFROM bufs-browser:1\n'
CMD = 'CMD ["python", "-m", "app.features.eclass.container.worker"]\n'
GOOD = {
	'start.bat': 'docker build --tag bufs-browser:1 .\ndocker build --tag bufs-eclass:3 .\n',
	'app/core/clock.py': '',
	'app/core/browser/container/reads.py': 'import json\nfrom playwright.sync_api import Page\n',
	'app/core/browser/container/requirements.txt': 'pillow==13.0\nplaywright==1.0\n',
	'app/features/eclass/bridge.py': "image = 'bufs-eclass:3'\n",
	'app/features/eclass/container/worker.py': 'from PIL import Image\nfrom app.core.browser.container import reads\n',
	'infrastructure/docker/browser/Dockerfile': '# docker build --tag bufs-browser:1 .\nFROM python:3.12\n'
	'COPY core/browser/container/requirements.txt .\nRUN pip install -r requirements.txt\n'
	'COPY core/browser/container/ /srv/app/core/browser/container/\n',
	'infrastructure/docker/browser/Dockerfile.dockerignore': '*\n!core/browser/container/*.py\n'
	'!core/browser/container/requirements.txt\n',
	'infrastructure/docker/eclass/Dockerfile': START
	+ 'COPY features/eclass/container/ /srv/app/features/eclass/container/\n'
	+ CMD,
	'infrastructure/docker/eclass/Dockerfile.dockerignore': '*\n!features/eclass/container/*.py\n',
}
ECLASS, WORKER = 'infrastructure/docker/eclass/Dockerfile', 'app/features/eclass/container/worker.py'


def test_the_small_project_keeps_both_rules(tmp_path):
	folder = tree(tmp_path, GOOD)
	assert image_problems(folder) == tag_problems(folder) == []


@pytest.mark.parametrize(
	'rule, changed, told',
	[
		(
			image_problems,
			{WORKER: 'def f():\n\tfrom app.core import clock\n'},
			f'{WORKER}:2 imports app.core.clock. It is not in the image of {ECLASS}',
		),
		(image_problems, {WORKER: 'import requests\n'}, f'{WORKER}:1 imports requests. {ECLASS} does not install it'),
		(image_problems, {'app/features/eclass/container/look.js': ''}, 'look.js is not in the image'),
		(image_problems, {ECLASS: START + CMD}, f'{WORKER} is not in the image'),
		(
			image_problems,
			{ECLASS: START + 'COPY features/eclass/container/ /srv/app/eclass/\n' + CMD},
			f'{WORKER} is not in the image',
		),
		(
			tag_problems,
			{'start.bat': GOOD['start.bat'].replace(':3', ':2')},
			f'bufs-eclass has several tags: 2 in start.bat; 3 in app/features/eclass/bridge.py, {ECLASS}',
		),
		(tag_problems, {'docs/how-to/a.md': 'Needs `bufs-eclass:2`.'}, '2 in docs/how-to/a.md'),
		(tag_problems, {'AGENTS.md': 'Needs `bufs-eclass:2`.'}, '2 in AGENTS.md'),
		(tag_problems, {'start.bat': 'docker build --tag bufs-browser:1 .\n'}, 'start.bat does not build bufs-eclass'),
	],
)
def test_a_broken_project_is_named(tmp_path, rule, changed, told):
	problems = rule(tree(tmp_path, {**GOOD, **changed}))
	assert len(problems) == 1 and told in problems[0], problems
