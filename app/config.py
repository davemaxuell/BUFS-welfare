"""Where the project's folders and files are. No other module works that out from its own position.

A wrong folder rarely fails loudly. Saved notices would start again from nothing, and new chats would land in a new
database, so a folder that moves is changed here and nowhere else.

docs/architecture/settings-and-limits.md lists the names that the app reads from the environment.
"""

import os
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parent.parent

KEYS = ROOT / '.env'
"""The secret keys. `app.core.ai.model` loads them. Never in Git and never in an image."""

DATA = ROOT / 'data'
"""Saved chats, profiles, notices and calendar dates. Never in Git."""

FRONTEND = ROOT / 'app' / 'frontend'
"""What the student's browser loads, served under /static."""

TOOLS = ROOT / 'app' / 'tools'
"""The one folder that the browser agent's own Python can import from. That Python cannot import `app`."""

SECCOMP = ROOT / 'infrastructure' / 'docker' / 'seccomp.json'
"""Which system calls a sign-in container may make."""


def menu_plan() -> Path | None:
	"""An optional, read-only map prepared from the published portal catalog."""
	name = os.getenv('BUFS_MENU_PLAN')
	return Path(name) if name else None


def env(name: str) -> str | None:
	"""For a name that a module reads while it loads, when `.env` may not be loaded yet. The environment decides first."""
	return os.environ.get(name) or dotenv_values(KEYS).get(name)
