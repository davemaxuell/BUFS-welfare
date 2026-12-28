"""Reads a project folder for the rules in this directory: who imports what, and what each image holds."""

import ast
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
# app/tools is on the path itself, and everybody imports these three by their bare names. app/tools/__init__.py says why.
AGENT_TOOLS = {'document_reader', 'web_tools', 'reader_events'}
CODE = PurePosixPath('/srv')  # the project folder inside an image
MADE_BY_PROGRAMS = {'node_modules', '__pycache__'}


def files(folder: Path, pattern: str) -> list[Path]:
	return sorted(p for p in folder.rglob(pattern) if p.is_file() and not MADE_BY_PROGRAMS & set(p.parts))


def modules(folder: Path) -> dict[str, Path]:
	"""Every Python module of the project by the name that imports it."""
	found = {}
	for top in ('app', 'evaluation', 'scripts', 'tests'):
		for path in files(folder / top, '*.py'):
			parts = list(path.relative_to(folder).with_suffix('').parts)
			if parts[:2] == ['app', 'tools'] and len(parts) > 2 and parts[2] in AGENT_TOOLS:
				parts = parts[2:]
			found['.'.join(parts[:-1] if parts[-1] == '__init__' else parts)] = path
	return found


@dataclass(frozen=True)
class Import:
	target: str  # the module, or the package when the name taken from it is not a module
	line: int


def imports(path: Path, name: str, known: dict[str, Path]) -> list[Import]:
	"""Also those inside functions and under TYPE_CHECKING."""
	package = name.split('.') if path.name == '__init__.py' else name.split('.')[:-1]
	found = []
	for node in ast.walk(ast.parse(path.read_text(encoding='utf-8'))):
		if isinstance(node, ast.Import):
			found += [Import(alias.name, node.lineno) for alias in node.names]
		elif isinstance(node, ast.ImportFrom):
			base = node.module or ''
			if node.level:
				base = '.'.join(package[: len(package) - node.level + 1] + ([node.module] if node.module else []))
			for alias in node.names:
				target = f'{base}.{alias.name}'
				# `from app.tools import web_tools` takes a real module by a wrong name.
				a_module = target in known or (base == 'app.tools' and alias.name in AGENT_TOOLS)
				found.append(Import(target if a_module else base, node.lineno))
	return list(dict.fromkeys(found))


@dataclass
class Image:
	"""infrastructure/docker/<folder>/Dockerfile, built with app/ as its context."""

	dockerfile: str
	base: str = ''
	holds: set[str] = field(default_factory=set)  # paths inside the image
	needs: list[Path] = field(default_factory=list)  # every file beside the program it starts, and of each folder it copies
	packages: set[str] = field(default_factory=set)


def images(folder: Path) -> dict[str, Image]:
	"""Every image of the project by the name it is built under. It also holds what the image below it holds."""
	context, found = folder / 'app', {}
	for dockerfile in files(folder / 'infrastructure' / 'docker', 'Dockerfile'):
		image = Image(dockerfile.relative_to(folder).as_posix())
		allowed = _allowed(dockerfile.with_name('Dockerfile.dockerignore'))
		text = re.sub(r'\\\r?\n', ' ', dockerfile.read_text(encoding='utf-8'))
		name = re.search(r'^# docker build --tag ([\w-]+):', text, re.M)
		assert name, f'{image.dockerfile} must start with the comment "# docker build --tag <name>:<version> ..." that builds it'
		pinned = text
		for word, *rest in (line.split() for line in text.splitlines() if line.strip()):
			if word == 'FROM':
				image.base = rest[0].partition(':')[0]
			elif word == 'CMD':
				for module in re.findall(r'"-m", "([\w.]+)"', ' '.join(rest)):
					image.needs += files((folder / module.replace('.', '/')).parent, '*')
			elif word == 'COPY':
				*sources, target = rest
				for source in (context / source for source in sources):
					if source.is_dir():
						image.needs += files(source, '*')
					elif source.name == 'requirements.txt':
						pinned += source.read_text(encoding='utf-8')
					for path in files(source, '*') if source.is_dir() else [source]:
						if allowed(path.relative_to(context)):
							below = path.relative_to(source) if source.is_dir() else path.name
							image.holds.add((CODE / target / PurePosixPath(below)).as_posix())
		image.packages = {package(name) for name in re.findall(r'([\w.-]+)==', pinned)}
		found[name[1]] = image
	for image in found.values():
		below = image.base
		while below in found:
			image.holds |= found[below].holds
			image.packages |= found[below].packages
			below = found[below].base
	return found


def package(name: str) -> str:
	return name.lower().replace('-', '_')


def _allowed(ignore: Path):
	"""What a .dockerignore lets into the build. Ours shut everything out with `*` and then name what may come in."""
	first, *others = [line for line in ignore.read_text(encoding='utf-8').splitlines() if line and not line.startswith('#')]
	assert first == '*' and all(line.startswith('!') for line in others), f'{ignore} must start with * and then name files with !'
	patterns = [line[1:].rstrip('/') for line in others]

	def allowed(relative: Path) -> bool:
		path = PurePosixPath(relative.as_posix())
		return any(part.match(pattern) for part in (path, *path.parents[:-1]) for pattern in patterns)

	return allowed


def tree(folder: Path, content: dict[str, str]) -> Path:
	"""A made-up project that breaks a rule, to prove that the rule notices."""
	for name, text in content.items():
		(folder / name).parent.mkdir(parents=True, exist_ok=True)
		(folder / name).write_text(text, encoding='utf-8')
	return folder
