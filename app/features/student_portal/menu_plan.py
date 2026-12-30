"""Local lookup of reviewed menu choices. No live menu or student text leaves this module."""

import json
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from pydantic import TypeAdapter, ValidationError

from app import config
from app.core.ai.model import deepseek_enabled
from app.features.student_portal.container.catalog import REPORTS


def menu_input(key: str, options: list[str], path: tuple[str, ...] | list[str] = ()) -> dict:
	report = REPORTS[key]
	return {
		'report': f'{report.path} / {report.en} / {report.description}',
		**({'opened': list(path)} if path else {}),
		'menus': dict(enumerate(options, 1)),
	}


def fingerprint(instructions: str, data: dict) -> str:
	"""An edit to the instructions, path, description, labels or order invalidates a match."""
	return sha256(json.dumps([instructions, data], ensure_ascii=False).encode()).hexdigest()


@lru_cache(maxsize=1)
def _load(path: Path) -> dict[str, int]:
	try:
		return TypeAdapter(dict[str, int]).validate_json(path.read_bytes(), strict=True)
	except (OSError, ValidationError):
		return {}


def prepared_choice(key: str, instructions: str, data: dict) -> int | None:
	path = config.menu_plan()
	if not path or not deepseek_enabled():
		return None
	index = _load(path).get(fingerprint(instructions, data))
	report = REPORTS[key]
	opened = data.get('opened', [])
	if opened and opened != [report.group]:
		return None
	target = report.title if opened else report.group
	return index if index is not None and data['menus'].get(index) == target else None
