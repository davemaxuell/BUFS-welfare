"""Public web search through the official Tavily Search API, for pages from anywhere. Its free plan has 1,000 searches a month.

It runs in the server process. The agent's Python worker inherits only an allowlist of environment variables, so the
key is not in its environment; the worker can still read files, .env included, like the Gemini key there.
"""

import asyncio
import os
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from typing import TYPE_CHECKING, Annotated, Literal

import httpx
from pydantic import BaseModel, Field

from .links import clean

if TYPE_CHECKING:
	from browser_use import Tools

TAVILY = 'https://api.tavily.com/search'
RESULTS = 10  # a search has no second page

ErrorKind = Literal['not_configured', 'bad_request', 'auth', 'rate_limited', 'used_up', 'unavailable', 'network']


class SearchError(Exception):
	def __init__(self, kind: ErrorKind, detail: str) -> None:
		super().__init__(f'{kind}: {detail}')
		self.kind = kind
		self.detail = detail


@dataclass(frozen=True)
class Hit:
	title: str
	url: str
	snippet: str


@dataclass(frozen=True)
class SearchResults:
	query: str
	hits: tuple[Hit, ...]

	def __str__(self) -> str:
		if not self.hits:
			return f'No web results for "{self.query}".'
		lines = [f'Web results for "{self.query}":']
		for i, hit in enumerate(self.hits, 1):
			lines.append(f'{i}. {hit.title} -> {hit.url}')
			if hit.snippet:
				lines.append(f'   {hit.snippet}')
		return '\n'.join(lines)


class _Page(BaseModel):
	url: str
	title: str | None = None
	content: str | None = None
	published_date: str | None = None


class _Answer(BaseModel):
	results: list[_Page]


def credentials() -> str | None:
	"""TAVILY_API_KEY (the server loads it from .env), or None."""
	return os.environ.get('TAVILY_API_KEY', '').strip() or None


def tavily_search(
	query: str, *, language: str = 'ko', key: str | None = None, client: httpx.Client | None = None
) -> SearchResults:
	"""The ten best pages, with those in this language first. Raises SearchError with a kind and what to do about it."""
	query = clean(query)
	if not query:
		raise SearchError('bad_request', 'the query is empty')
	key = key or credentials()
	if key is None:
		raise SearchError('not_configured', 'set TAVILY_API_KEY from a Tavily account')
	wanted = {
		'query': query,
		'search_depth': 'basic',  # costs one search of the month, and every deeper one two
		'max_results': RESULTS,
		'chunks_per_source': 1,
		'include_published_date': True,
		'safe_search': True,
	}

	def ask(body: dict[str, object]) -> httpx.Response:
		try:
			return (client or httpx).post(TAVILY, json=body, headers={'Authorization': f'Bearer {key}'}, timeout=10)
		except httpx.HTTPError as e:
			raise SearchError('network', f'{type(e).__name__}: {e}') from None

	response = ask({**wanted, 'language': language})
	if response.status_code == 400:
		# It refuses a language that it does not know, such as Burmese. The words of the query still say which pages are meant.
		response = ask(wanted)
	if response.status_code != 200:
		raise _failure(response)
	try:
		pages = _Answer.model_validate_json(response.content).results
	except ValueError:
		raise SearchError('unavailable', f'Tavily returned an unreadable answer: {response.text[:200]}') from None
	return SearchResults(
		query,
		tuple(
			Hit(clean(page.title), page.url, ' · '.join(filter(None, (_day(page.published_date), clean(page.content)))))
			for page in pages
		),
	)


def _day(stated: str | None) -> str:
	"""When the page was written or last changed, so that whoever chooses can tell a new page from an old one. Often nobody knows."""
	try:
		return str(parsedate_to_datetime(stated or '').date())
	except ValueError:
		return ''


def _failure(response: httpx.Response) -> SearchError:
	try:
		reason = str(response.json()['detail']['error'])
	except (ValueError, KeyError, TypeError):
		reason = response.text
	status = response.status_code
	reason = f'HTTP {status} {clean(reason)[:200]}'
	if status in (401, 403):
		return SearchError('auth', f'{reason}: check the key')
	if status in (432, 433):
		return SearchError('used_up', f'{reason}: the searches of this month, or those of the key, are used up')
	if status == 429:
		return SearchError('rate_limited', f'{reason}: too many at once')
	if status in (400, 422):
		return SearchError('bad_request', reason)
	return SearchError('unavailable', reason)


def register_tools(tools: 'Tools') -> bool:
	"""Add the web_search action when the key is set. Returns whether it was added."""
	if credentials() is None:
		return False

	@tools.action(
		'Search the public web. Returns ten titles, URLs and snippets. '
		'Snippets can be stale or wrong: open a result and read it before relying on it.'
	)
	async def web_search(query: Annotated[str, Field(min_length=1, max_length=200)]) -> str:
		try:
			return str(await asyncio.to_thread(tavily_search, query))
		except SearchError as e:
			return f'Web search failed ({e.kind}): {e.detail}'

	return True
