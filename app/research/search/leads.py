"""Where agents may look next. They name links by number, so none can make the server fetch or cite an address it invented."""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

from app.research.memory.notes import Language, PositiveID, Query
from app.research.question import Question
from app.tools.public_sites import library, scholarships

from . import public_search, source_directory

ADDRESS = re.compile(r'https?://[^\s<>"\'()\[\]{}|\\]+')


def _offer_sources(schema: dict) -> None:
	schema['enum'] = [*public_search.sources(), library.SOURCE, scholarships.SOURCE]


def _language_of_the_web(schema: dict) -> None:
	"""BUFS searches have no language. Without the wider web nobody has to choose one."""
	if public_search.WEB not in public_search.sources():
		del schema['properties']['language']


class SearchOrder(BaseModel):
	model_config = ConfigDict(extra='forbid', frozen=True, json_schema_extra=_language_of_the_web)

	check_id: PositiveID
	query: Query = Field(
		description='1 to 3 words the page itself would use, usually Korean. BUFS and its boards return only pages with every word. '
		f'For {library.SOURCE}, a title, an author or a subject, in any language.'
	)
	source: Annotated[str, Field(json_schema_extra=_offer_sources)] = Field(
		description='BUFS searches the whole university site. Board names search one notice board. '
		f'{public_search.WEB} searches the wider web. '
		f'{library.SOURCE} searches the university library’s catalogue of books and e-books, and shows whether a copy can '
		'be borrowed now and on which floor. '
		f'{scholarships.SOURCE} lists scholarships from outside BUFS that take applications now or soon, such as those of '
		'foundations, companies and cities, with their conditions. Any query gives the whole list. It comes out once a month '
		'and misses many, so search 장학공지 as well. That board also has the university’s own scholarships and those of the state.'
	)
	language: Language = Field(
		default='ko',
		description=f'For {public_search.WEB}, the language of the query and of the pages to find, such as ko, en or ja. '
		'Such a query can have more words.',
	)

	@property
	def terms(self) -> tuple[str, ...]:
		"""What tells it from other searches. Only the wider web has a language, and the list of scholarships is one for all queries."""
		if self.source == scholarships.SOURCE:
			return (self.source,)
		return self.query, self.source, *([self.language] if self.source == public_search.WEB else [])


class Moves(BaseModel):
	"""Everything listed is done at the same time, best first."""

	model_config = ConfigDict(extra='forbid')

	open: list[int] = Field(description='Numbers of listed links to read in full. At most 6.')
	searches: list[SearchOrder] = Field(description='At most 4.')


@dataclass(frozen=True)
class Link:
	number: int
	label: str
	url: str
	private: bool = False  # it stands in the chat, or was found on a page that does


class LinkBook:
	"""The curated directory has the same numbers in every run. The student's own links come next, then links found on the way."""

	def __init__(self, question: Question):
		self.links: list[Link] = []
		self._numbers: dict[str, int] = {}
		sections = source_directory.sections()
		self.directory = '\n'.join(
			f'{name}: ' + ' | '.join(f'{self.add(link["url"], link["name"])} {link["name"]}' for link in links)
			for name, links in sections.items()
		)
		self.attached = [self.add(notice['url'], notice['title']) for notice in question.notices]
		earlier = [self.add(n['url'], n['title']) for turn in question.history for n in turn.get('notices', ())]
		pasted = list(_addresses(question))
		self.student_urls = frozenset(url.partition('#')[0] for url in pasted)
		self.mentioned = [*earlier, *(self.add(url, url, private=True) for url in pasted)]

	def add(self, url: str, label: str, *, private: bool = False) -> int:
		key = url.partition('#')[0]
		if key not in self._numbers:
			self.links.append(Link(len(self.links) + 1, ' '.join(label.split())[:160] or url, key, private))
			self._numbers[key] = len(self.links)
		return self._numbers[key]

	def get(self, number: int) -> Link | None:
		return self.links[number - 1] if 1 <= number <= len(self.links) else None

	def own_links(self) -> list[dict]:
		"""Attached notices and addresses in the conversation, so a follow-up can go straight back to a page."""
		numbers = dict.fromkeys([*self.attached, *self.mentioned])
		return [{'link': n, 'label': self.links[n - 1].label, 'url': self.links[n - 1].url} for n in numbers]


def _addresses(question: Question) -> Iterator[str]:
	for text in [*(turn.get('text', '') for turn in question.history), question.text]:
		for url in ADDRESS.findall(text):
			yield url.rstrip('.,;:!?')
