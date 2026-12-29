"""The privacy page. It says what the app saves, who gets what, and how a student deletes it.

Its text stands in `privacy.html`, in both languages. The address decides which one shows, `/privacy` or `/privacy#en`, so it
can be read without JavaScript. Some sentences are true only with certain settings. They stand between `<!--if name-->` and
`<!--end name-->`, and the server takes out what is not true here.
"""

import html
import re

from app import config

PAGE = config.FRONTEND / 'features' / 'account' / 'privacy.html'
PART = re.compile(r'<!--if ([a-z-]+)-->(.*?)<!--end \1-->', re.S)


def privacy_page(true_here: dict[str, bool], contact: str | None) -> str:
	"""The page with the parts that are true here. A part whose name nobody knows is an error, never a silent gap."""
	true_here = true_here | {'contact': contact is not None, 'no-contact': contact is None}
	text = PART.sub(lambda part: part[2] if true_here[part[1]] else '', PAGE.read_text('utf-8'))
	return text.replace('{contact}', html.escape(contact or ''))
