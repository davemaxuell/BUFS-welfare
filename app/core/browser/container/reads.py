"""What every reader in a sign-in container needs: what is visible, and how a reading fails."""

import re
import unicodedata


class SignedOut(Exception):
	pass


class Unreadable(Exception):
	pass


def visible(text: str) -> str:
	"""The text as it looks. A Mac stores 한 as three letters, and an invisible character can sit inside a name."""
	text = ''.join(char for char in text if char.isprintable() or char.isspace())
	return unicodedata.normalize('NFC', re.sub(r'[^\S\n]', ' ', text))
