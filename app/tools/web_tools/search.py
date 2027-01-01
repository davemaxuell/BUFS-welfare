"""Public web search through the official Brave Search API, for pages anywhere in the world. Each answered search costs money.

It runs in the server process. The agent's Python worker inherits only an allowlist of environment variables, so the
key is not in its environment; the worker can still read files, .env included, like the Gemini key there.

Brave's terms forbid storing its results. Whoever asks keeps them in memory while the question is open, and saves only what
the app then reads on the pages themselves.
"""

import asyncio
import html
import os
import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Literal

import httpx
from pydantic import Field

from .links import clean

if TYPE_CHECKING:
	from browser_use import Tools

BRAVE_WEB = 'https://api.search.brave.com/res/v1/web/search'
PAGE_SIZE = 10
MAX_PAGE = 10  # the API counts its pages from 0 to 9
SEARCH_USD = 0.005  # for each answered search, price page of the API as of 2027-01-01
# What the API can look for. It refuses a search that names any other language, and without one it looks for English pages.
LANGUAGES = (
	'ar bg bn ca cs da de el en en-gb es et eu fi fr gl gu he hi hr hu is it ja kn ko lt lv ml mr ms nb nl pa pl pt-br pt-pt ro ru '
	'sk sl sr sv ta te th tr uk vi zh-hans zh-hant'.split()
)
TAG = re.compile(r'<[^>]+>')
DAY = re.compile(r'\d{4}-\d{2}-\d{2}')

ErrorKind = Literal['not_configured', 'bad_request', 'auth', 'rate_limited', 'unavailable', 'network']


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
	start: int
	hits: tuple[Hit, ...]

	def __str__(self) -> str:
		if not self.hits:
			return f'No web results for "{self.query}".'
		lines = [f'Web results {self.start}-{self.start + len(self.hits) - 1} for "{self.query}":']
		for i, hit in enumerate(self.hits, self.start):
			lines.append(f'{i}. {hit.title} -> {hit.url}')
			if hit.snippet:
				lines.append(f'   {hit.snippet}')
		return '\n'.join(lines)


def credentials() -> str | None:
	"""BRAVE_SEARCH_API_KEY (the server loads it from .env), or None."""
	return os.environ.get('BRAVE_SEARCH_API_KEY', '').strip() or None


def brave_search(
	query: str, page: int = 1, *, language: str = 'ko', key: str | None = None, client: httpx.Client | None = None
) -> SearchResults:
	"""One page of ten web results in this language. Raises SearchError with a kind and what to do about it."""
	query = clean(query)
	if not query:
		raise SearchError('bad_request', 'the query is empty')
	if not 1 <= page <= MAX_PAGE:
		raise SearchError('bad_request', f'page must be 1 to {MAX_PAGE}')
	key = key or credentials()
	if key is None:
		raise SearchError('not_configured', 'set BRAVE_SEARCH_API_KEY from a Brave Search API account with the plan Search')
	request = {
		'params': {
			'q': query,
			'count': PAGE_SIZE,
			'offset': page - 1,
			'country': 'ALL',  # a job in Japan is searched from Busan, and the language already says whose pages are meant
			**({'search_lang': code} if (code := _code(language)) else {}),
			'result_filter': 'web',
			'text_decorations': 'false',
			'extra_snippets': 'false',
		},
		'headers': {'Accept': 'application/json', 'X-Subscription-Token': key},
	}
	try:
		if client is None:
			with httpx.Client(timeout=10) as own:
				response = own.get(BRAVE_WEB, **request)
		else:
			response = client.get(BRAVE_WEB, **request)
	except httpx.HTTPError as e:
		raise SearchError('network', f'{type(e).__name__}: {e}') from None
	if response.status_code != 200:
		raise _failure(response)
	try:
		items = (response.json().get('web') or {}).get('results') or []
	except (ValueError, AttributeError):
		raise SearchError('unavailable', f'Brave returned an unreadable answer: {response.text[:200]}') from None
	hits = tuple(
		Hit(title, str(item.get('url') or ''), ' · '.join(filter(None, (_day(item), _plain(item.get('description'))))))
		for item in items
		# A page whose owner keeps AI away from it comes as a bare address. Nobody opens it then.
		if isinstance(item, dict) and (title := _plain(item.get('title')))
	)
	return SearchResults(query, 1 + (page - 1) * PAGE_SIZE, hits)


def _code(language: str) -> str | None:
	"""What the API calls this language. It knows zh-hans and zh-hant, and whoever asks may write zh or zh-CN."""
	asked = language.lower()
	return asked if asked in LANGUAGES else next((code for code in LANGUAGES if code.split('-')[0] == asked.split('-')[0]), None)


def _plain(value: object) -> str:
	return clean(html.unescape(TAG.sub('', str(value or ''))))


def _day(item: dict) -> str:
	"""When the page was written or last changed, so that whoever chooses can tell a new page from an old one."""
	found = DAY.match(str(item.get('page_age') or ''))
	return found[0] if found else ''


def _failure(response: httpx.Response) -> SearchError:
	try:
		error = response.json()['error']
		code, reason = str(error['code']), f'{error["code"]} {error.get("detail") or ""}'.strip()
	except (ValueError, KeyError, TypeError):
		code, reason = '', response.text[:200]
	status = response.status_code
	# A wrong key comes as 422, and a key without a plan as 404.
	if status in (401, 403) or code.startswith('SUBSCRIPTION'):
		return SearchError('auth', f'HTTP {status} {reason}: check the key and its plan')
	if status in (402, 429):
		return SearchError('rate_limited', f'HTTP {status} {reason}: too many at once, or the credit or the limit is used up')
	if status in (400, 404, 422):
		return SearchError('bad_request', f'HTTP {status} {reason}')
	return SearchError('unavailable', f'HTTP {status} {reason}')


def register_tools(tools: 'Tools') -> bool:
	"""Add the web_search action when the key is set. Returns whether it was added."""
	if credentials() is None:
		return False

	@tools.action(
		'Search the public web. Returns ten titles, URLs and snippets per page. '
		'Snippets can be stale or wrong: open a result and read it before relying on it.'
	)
	async def web_search(
		query: Annotated[str, Field(min_length=1, max_length=200)], page: Annotated[int, Field(ge=1, le=MAX_PAGE)] = 1
	) -> str:
		try:
			return str(await asyncio.to_thread(brave_search, query, page))
		except SearchError as e:
			return f'Web search failed ({e.kind}): {e.detail}'

	return True
