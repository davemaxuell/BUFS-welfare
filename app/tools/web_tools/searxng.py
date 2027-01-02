"""Public web search through our own SearXNG server, for what Tavily cannot answer. It needs no key and has no monthly limit.

SearXNG is a free program that passes the words on to other search engines. It runs unchanged beside the app.
"""

import os

import httpx
from pydantic import BaseModel

from .links import clean
from .search import RESULTS, Hit, SearchError, SearchResults

# Who gets the words. The privacy page names both, so change it together with this line.
ENGINES = ('google cse', 'duckduckgo web')
# A server that sleeps refuses to connect until it has started. This many new tries take about 8 seconds.
TRIES_TO_CONNECT = 5


class _Page(BaseModel):
	url: str
	title: str | None = None
	content: str | None = None


class _Answer(BaseModel):
	results: list[_Page]
	unresponsive_engines: list[object] = []


def searxng_address() -> str | None:
	"""SEARXNG_URL (the server loads it from .env), or None."""
	return os.environ.get('SEARXNG_URL', '').strip().rstrip('/') or None


def searxng_search(query: str, *, language: str = 'ko', client: httpx.Client | None = None) -> SearchResults:
	"""The ten best pages in this language. Raises SearchError with a kind and what to do about it."""
	query = clean(query)
	if not query:
		raise SearchError('bad_request', 'the query is empty')
	server = searxng_address()
	if server is None:
		raise SearchError('not_configured', 'set SEARXNG_URL to the address of a SearXNG server')
	wanted = {'q': query, 'format': 'json', 'engines': ','.join(ENGINES), 'safesearch': '2'}
	waiting = httpx.HTTPTransport(retries=TRIES_TO_CONNECT)
	with client or httpx.Client(transport=waiting, timeout=httpx.Timeout(10, connect=3)) as http:
		try:
			# The words stand in the body, because an address can end up in a log.
			response = http.post(f'{server}/search', data={**wanted, 'language': language})
			if response.status_code == 400:
				# It refuses a language that it does not know. The words of the query still say which pages are meant.
				response = http.post(f'{server}/search', data=wanted)
		except (httpx.HTTPError, httpx.InvalidURL) as e:
			raise SearchError('network', f'{type(e).__name__}: {e}') from None
	if response.status_code == 403:
		raise SearchError('not_configured', 'HTTP 403: allow json under search.formats in its settings')
	if response.status_code != 200:
		raise SearchError('rate_limited' if response.status_code == 429 else 'unavailable', f'HTTP {response.status_code}')
	try:
		answer = _Answer.model_validate_json(response.content)
	except ValueError:
		raise SearchError('unavailable', f'SearXNG returned an unreadable answer: {response.text[:200]}') from None
	if not answer.results and answer.unresponsive_engines:
		# Nobody knows then whether there are such pages.
		raise SearchError('rate_limited', 'a search engine refused, and no other found a page')
	return SearchResults(query, tuple(Hit(clean(page.title), page.url, clean(page.content)) for page in answer.results[:RESULTS]))
