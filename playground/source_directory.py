"""Optional BUFS starting points. Only section names are advertised to the browser agent."""

import json
from collections import defaultdict
from pathlib import Path
from typing import Annotated

from pydantic import Field

CATALOG = Path(__file__).with_name('university-websites.json')
PAGE_SIZE = 6


def _load_sections() -> dict[str, list[dict[str, str]]]:
	data = json.loads(CATALOG.read_text(encoding='utf-8'))
	links = data['links']
	withheld = {links[name] for name in data['withheld']}
	names = defaultdict(list)
	for name, url in links.items():
		names[url].append(name)

	sections = {}
	for section, labels in data['sections'].items():
		# Several offices can share one page. Preserve its query string and all the office names.
		urls = dict.fromkeys(links[label] for label in labels)
		sections[section] = [{'name': ' · '.join(names[url]), 'url': url} for url in urls if url not in withheld]
	return sections


_SECTIONS = _load_sections()
Section = Annotated[str, Field(json_schema_extra={'enum': list(_SECTIONS)})]


def sections() -> dict[str, list[dict[str, str]]]:
	return _SECTIONS


def bufs_sources(section: Section, page: Annotated[int, Field(strict=True, ge=1)] = 1) -> dict:
	"""Look up BUFS and relevant public agencies by section. Returns up to six links. Pass next_page as page for more."""
	if section not in _SECTIONS:
		raise ValueError('Choose a listed BUFS directory section.')
	links = _SECTIONS[section]
	start = (page - 1) * PAGE_SIZE
	if not 0 <= start < len(links):
		raise ValueError('Start at page 1 and follow next_page when present.')
	end = start + PAGE_SIZE
	result: dict = {'links': links[start:end]}
	if end < len(links):
		result['next_page'] = page + 1
	return result
