"""Public web search through the official Naver Search API: free up to 25,000 calls a day, best coverage of Korean pages.

It runs in the server process. The agent's Python worker inherits only an allowlist of environment variables, so the
keys are not in its environment; the worker can still read files, browser-use/.env included, like the Gemini key there.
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

NAVER_WEB = 'https://naverapihub.apigw.ntruss.com/search/v1/webkr'
PAGE_SIZE = 10
MAX_PAGE = 100  # the API accepts start up to 1,000
TAG = re.compile(r'<[^>]+>')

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
	total: int
	start: int
	hits: tuple[Hit, ...]

	def __str__(self) -> str:
		if not self.hits:
			return f'No web results for "{self.query}".'
		end = self.start + len(self.hits) - 1
		lines = [f'Web results {self.start}-{end} of about {self.total:,} for "{self.query}" (Naver):']
		for i, hit in enumerate(self.hits, self.start):
			lines.append(f'{i}. {hit.title} -> {hit.url}')
			if hit.snippet:
				lines.append(f'   {hit.snippet}')
		return '\n'.join(lines)


def credentials() -> tuple[str, str] | None:
	"""NAVER_CLIENT_ID and NAVER_CLIENT_SECRET (the server loads them from browser-use/.env), or None."""
	pair = (os.environ.get('NAVER_CLIENT_ID', '').strip(), os.environ.get('NAVER_CLIENT_SECRET', '').strip())
	return pair if all(pair) else None


def naver_search(
	query: str, page: int = 1, *, keys: tuple[str, str] | None = None, client: httpx.Client | None = None
) -> SearchResults:
	"""One page of ten web results. Raises SearchError with a kind and what to do about it."""
	query = clean(query)
	if not query:
		raise SearchError('bad_request', 'the query is empty')
	if not 1 <= page <= MAX_PAGE:
		raise SearchError('bad_request', f'page must be 1 to {MAX_PAGE}')
	keys = keys or credentials()
	if keys is None:
		raise SearchError(
			'not_configured',
			'set NAVER_CLIENT_ID and NAVER_CLIENT_SECRET from a NAVER API HUB application in Naver Cloud Platform with Search Webkr enabled',
		)
	start = 1 + (page - 1) * PAGE_SIZE
	request = {
		'params': {'query': query, 'display': PAGE_SIZE, 'start': start, 'format': 'json'},
		'headers': {'X-NCP-APIGW-API-KEY-ID': keys[0], 'X-NCP-APIGW-API-KEY': keys[1]},
	}
	try:
		if client is None:
			with httpx.Client(timeout=10) as own:
				response = own.get(NAVER_WEB, **request)
		else:
			response = client.get(NAVER_WEB, **request)
	except httpx.HTTPError as e:
		raise SearchError('network', f'{type(e).__name__}: {e}') from None
	if response.status_code != 200:
		raise _failure(response)
	try:
		data = response.json()
		items = data.get('items') or []
		total = int(data.get('total') or 0)
	except (ValueError, AttributeError, TypeError):
		raise SearchError('unavailable', f'Naver returned an unreadable answer: {response.text[:200]}') from None
	hits = tuple(
		Hit(_plain(item.get('title')), str(item.get('link') or ''), _plain(item.get('description')))
		for item in items
		if isinstance(item, dict)
	)
	return SearchResults(query, total, start, hits)


def _plain(value: object) -> str:
	return clean(html.unescape(TAG.sub('', str(value or ''))))


def _failure(response: httpx.Response) -> SearchError:
	try:
		body = response.json()
		reason = f'{body.get("errorCode", "")} {body.get("errorMessage", "")}'.strip()
	except (ValueError, AttributeError):
		reason = response.text[:200]
	status = response.status_code
	if status in (401, 403):
		return SearchError('auth', f'HTTP {status} {reason}: check the keys and that the application has the Search API')
	if status == 429:
		return SearchError('rate_limited', f'HTTP 429 {reason}: over the daily limit of 25,000 calls, or too many at once')
	if status in (400, 404):
		return SearchError('bad_request', f'HTTP {status} {reason}')
	return SearchError('unavailable', f'HTTP {status} {reason}')


def register_tools(tools: 'Tools') -> bool:
	"""Add the web_search action when Naver keys are set. Returns whether it was added."""
	if credentials() is None:
		return False

	@tools.action(
		'Search the public web (Naver; best for Korean pages). Returns ten titles, URLs and snippets per page. '
		'Snippets can be stale or wrong: open a result and read it before relying on it.'
	)
	async def web_search(
		query: Annotated[str, Field(min_length=1, max_length=200)], page: Annotated[int, Field(ge=1, le=MAX_PAGE)] = 1
	) -> str:
		try:
			return str(await asyncio.to_thread(naver_search, query, page))
		except SearchError as e:
			return f'Web search failed ({e.kind}): {e.detail}'

	return True
