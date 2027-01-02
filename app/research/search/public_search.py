"""Agents choose each query and source. Search results are unverified leads."""

import asyncio
import logging
from collections.abc import Callable
from time import monotonic
from typing import TYPE_CHECKING, Annotated, Literal
from urllib.parse import urljoin

import httpx
from pydantic import Field

from app.features.notices import BOARDS, SITE, Gnuboard
from app.research.memory.notes import Observation, PositiveID, Query, ResearchMemory, SearchAttempt, SearchOutcome
from app.tools.public_sites import library, scholarships
from web_tools import PageError, parse_page
from web_tools.search import Hit, SearchError, credentials, tavily_search
from web_tools.searxng import searxng_address, searxng_search

if TYPE_CHECKING:
	from browser_use import Tools

log = logging.getLogger(__name__)

WEB = 'Web'  # everything outside BUFS, if a key is set
TAVILY_RESTS = 3600.0  # seconds before Tavily is tried again after its last free search of the month
_tavily_rests_until = 0.0  # by the clock of monotonic

BUFS_SEARCH = f'{SITE}/bbs/search.php'
BOARDS_BY_NAME = {b.label.ko: b.reader.table for b in BOARDS if isinstance(b.reader, Gnuboard) and b.reader.site == SITE}
PageNumber = Annotated[int, Field(strict=True, ge=1, le=100)]


async def search_bufs(query: str, table: str, page: int) -> list[Hit]:
	# The site's search form can be scoped to a board. Board listings also show unrelated pinned notices.
	params = {
		'sfl': 'wr_subject||wr_content||wr_tag||wr_1||wr_2||wr_3',
		'sop': 'and',
		'stx': query,
		'on_table': table,
		'page': page,
	}
	async with httpx.AsyncClient(timeout=10) as client:
		response = await client.get(BUFS_SEARCH, params=params)
		response.raise_for_status()
	doc = parse_page(response.content, str(response.url)).doc
	hits = []
	for row in doc.find_class('sch-li-con'):
		anchors = row.xpath('.//a[@href and @class="subject"]')
		if not anchors:
			continue
		link = anchors[0]
		url = urljoin(BUFS_SEARCH, link.get('href'))
		title = ' '.join(link.text_content().split())
		if title and url.startswith(('https://', 'http://')):
			snippet = ' '.join(row.xpath('string(./p)').split())
			hits.append(Hit(title, url, snippet))
	if not hits and not doc.find_class('empty_list'):
		raise SearchError('unavailable', 'Unrecognized search page')
	return hits


async def search_web(query: str, language: str) -> list[Hit]:
	"""Tavily first. What it cannot answer goes to our own SearXNG, if there is one, so the web stays open all month."""
	global _tavily_rests_until
	if monotonic() >= _tavily_rests_until or not searxng_address():
		try:
			return list((await asyncio.to_thread(tavily_search, query, language=language)).hits)
		except SearchError as exc:
			# Otherwise only thinner answers would show that the key is wrong or its searches are used up.
			log.warning('Tavily gave no results (%s)', exc.kind)
			if exc.kind == 'used_up':
				_tavily_rests_until = monotonic() + TAVILY_RESTS
			if not searxng_address():
				raise
	try:
		return list((await asyncio.to_thread(searxng_search, query, language=language)).hits)
	except SearchError as exc:
		log.warning('SearXNG gave no results (%s)', exc.kind)
		raise


def sources() -> list[str]:
	"""Where can be searched now. While the free searches of the month are used up and nothing else can search the wider web,
	nobody is sent there in vain."""
	web = credentials() and (monotonic() >= _tavily_rests_until or searxng_address())
	return ['BUFS', *BOARDS_BY_NAME, *([WEB] if web else [])]


async def search(
	query: str, source: str, page: int = 1, *, language: str = 'ko'
) -> tuple[Literal['results', 'empty', 'blocked', 'error'], list[Hit]]:
	"""A failed search is an outcome to report, never an exception. The library and the list of scholarships are sources for the
	research team only. Only the wider web has a language, and it has no second page."""
	if source == library.SOURCE:
		# The catalogue is searched when its results page is read, so this asks nothing.
		return 'results', [Hit(f'{source}: {query}', library.results_url(query), '')]
	if source == scholarships.SOURCE:
		return 'results', [Hit(scholarships.TITLE, scholarships.results_url(), '')]
	try:
		if source == WEB:
			hits = await search_web(query, language)
		else:
			hits = await search_bufs(query, BOARDS_BY_NAME.get(source, ''), page)
		return ('results' if hits else 'empty'), hits
	except httpx.HTTPStatusError as exc:
		return ('blocked' if exc.response.status_code in (401, 403, 429) else 'error'), []
	except (SearchError, PageError) as exc:
		return ('blocked' if exc.kind in ('auth', 'rate_limited', 'used_up', 'blocked') else 'error'), []
	except httpx.RequestError:
		return 'error', []


def register_search_tools(
	tools: 'Tools',
	memory: ResearchMemory,
	save: Callable[[SearchAttempt], None],
	*,
	slots: asyncio.Semaphore | None = None,
) -> None:
	limit = slots or asyncio.Semaphore(3)
	available = sources()

	@tools.action(
		'Search BUFS site-wide or a named notice board. Use short public terms, often Korean. '
		'Each call saves its query and page for a goal check. Open promising results to verify.'
		+ (f' {WEB} searches the wider web.' if WEB in available else '')
	)
	async def search_public(
		check_id: PositiveID,
		query: Query,
		source: Annotated[str, Field(json_schema_extra={'enum': available})] = 'BUFS',
		page: PageNumber = 1,
	) -> dict:
		memory.check(check_id)
		if source not in available:
			raise ValueError('Choose an available search source.')
		if source == WEB and page > 1:
			raise ValueError(f'{WEB} has only one page. Use other search terms.')
		query = ' '.join(query.split())
		if not query:
			raise ValueError('Enter search terms.')
		async with limit:
			outcome, hits = await search(query, source, page)
		attempt = SearchAttempt(
			id=len(memory.searches) + 1,
			check_id=check_id,
			origin='tool',
			query=query,
			source=source,
			page=page,
			outcome=outcome,
			hit_count=len(hits) if outcome in ('results', 'empty') else None,
		)
		memory.save_search(attempt, save)
		return {
			'search_id': attempt.id,
			'outcome': outcome,
			'links': [{'title': hit.title[:160], 'url': hit.url, 'snippet': hit.snippet[:160]} for hit in hits[:10]],
		}

	@tools.action(
		'Report what a search taught you. Give search_id for search_public results, or query and source for a '
		'search you actually ran in the browser. Batch with the next action.'
	)
	async def record_search(
		check_id: PositiveID,
		outcome: SearchOutcome,
		observation: Observation,
		search_id: PositiveID | None = None,
		query: Query | None = None,
		source: Query | None = None,
		page: PageNumber | None = None,
	) -> dict:
		if search_id is None:
			if not query or not source:
				raise ValueError('Give the actual query and source for a browser search.')
			attempt = SearchAttempt(
				id=len(memory.searches) + 1,
				check_id=check_id,
				origin='browser',
				query=query,
				source=source,
				page=page or 1,
				outcome=outcome,
				observation=observation,
			)
		else:
			if search_id > len(memory.searches) or query is not None or source is not None or page is not None:
				raise ValueError('Use an existing search_id without changing the query, source or page.')
			previous = memory.searches[search_id - 1]
			if previous.check_id != check_id or previous.origin != 'tool':
				raise ValueError('Use a search_public ID for this check.')
			if previous.hit_count and outcome not in ('useful', 'partial', 'irrelevant'):
				raise ValueError('Describe the returned matches as useful, partial or irrelevant.')
			if not previous.hit_count and outcome != previous.outcome:
				raise ValueError('An empty or unsuccessful search retains its original outcome.')
			attempt = previous.model_copy(update={'outcome': outcome, 'observation': observation})
		memory.save_search(attempt, save)
		return {'search_id': attempt.id}
