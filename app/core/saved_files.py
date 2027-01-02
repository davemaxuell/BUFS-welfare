"""JSON files that outlive a restart. docs/architecture/data-and-storage.md lists them with their owners."""

import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from pydantic import TypeAdapter

T = TypeVar('T')


def read_file(file: Path, shape: type[T]) -> T | None:
	"""What the file holds, as a model or a dataclass. None if there is no file. One of another form raises ValidationError."""
	try:
		return TypeAdapter(shape).validate_json(retrying(file.read_bytes))
	except FileNotFoundError:
		return None


def replace_file(file: Path, saved: object) -> None:
	"""Replaces the whole file, so a reader never meets half of one."""
	file.parent.mkdir(parents=True, exist_ok=True)
	draft = file.with_suffix(f'.{os.getpid()}.tmp')
	draft.write_bytes(TypeAdapter(type(saved)).dump_json(saved, indent=1))
	retrying(lambda: os.replace(draft, file))


def retrying(action: Callable[[], T]) -> T:
	"""On Windows a read and a replace refuse each other for a moment."""
	for _ in range(4):
		try:
			return action()
		except PermissionError:
			time.sleep(0.05)
	return action()
