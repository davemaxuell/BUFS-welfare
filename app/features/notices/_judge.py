"""Gemini, as the judge: its prompts and BACKGROUND. The board names come from the board registry.

Two kinds of failure, because they mean different things:
- JudgeDown: the model could not be reached, refused service, or a screen or ranking came back unusable. Nothing is
  charged to a post; the keeper rests the judge.
- NoVerdict: the model answered about one post and the answer was unusable. That post is charged a try.
"""

from __future__ import annotations

import logging
from datetime import date
from typing import Any

import httpx
from pydantic import BaseModel, Field

from model import MODEL, estimate_cost

from . import _sources
from ._state import Digest, NoticeKey, Page, Pick, Post, places_of, site_of

logger = logging.getLogger('notices')

BACKGROUND = """You choose notices for undergraduate students of Busan University of Foreign Studies (BUFS, 부산외국어대학교) \
in Busan, Korea. Most are Korean undergraduates; a sizeable group are international students.
The academic year: 1학기 March to June, 2학기 September to December, winter break late December to February, summer break \
July and August. 계절학기 run in the breaks.

What matters to students, roughly from most to least:
- Money: scholarships (교내, 교외, 국가장학금, 근로장학), tuition (등록금) payment and refunds.
- Required academic steps with deadlines: course registration and changes (수강신청, 정정), leave and return (휴학, 복학), \
majors (전과, 복수전공, 부전공, 마이크로디그리), graduation requirements and exams.
- Changes that hit everyone: portal or system outages, shuttle buses, dormitory, campus closures, safety and privacy incidents.
- University programs that build a career or a record: 비교과 points, career counselling, internships run or endorsed by the \
university, exchange and overseas programs.
- Contests and events with prizes or credit.
A single company's job ad is worth less: keep at most one unless one is exceptional.

At the university library (도서관), what helps students is longer loans, private study rooms and other things to apply \
for, closing dates for book requests, changed opening hours and contests with prizes. A database vendor's monthly \
training is routine.

Not for students: faculty or staff hiring (교원 초빙, 직원 채용), tenders, notices for staff only, results of finished events, \
routine surveys, partner-business discounts.
Prefer notices for all students over a narrow group, and notices that need action soon over general information. \
A notice whose deadline has passed is worthless."""


class JudgeDown(Exception):
	pass


class NoVerdict(Exception):
	pass


class Shortlist(BaseModel):
	keys: list[str] = Field(description='Keys of the new posts worth reading, most promising first')


class Ranking(BaseModel):
	keys: list[str] = Field(description='Keys of the notices to keep, most important for students first')
	notes: str = Field(description='One or two sentences on why the top of the list is ordered this way')


class Judge:
	"""One per working tick. Adds up its token usage; cost_usd prices it."""

	def __init__(self) -> None:
		from browser_use import ChatGoogle

		self.model = ChatGoogle(MODEL).pydantic_model()
		self._usage = {'input': 0, 'cache_read': 0, 'output': 0}

	@property
	def cost_usd(self) -> float:
		return estimate_cost(self._usage)

	async def _ask(self, output_type: type[BaseModel], prompt: list[Any]) -> Any:
		"""Maps failures: pydantic_ai UnexpectedModelBehavior (unusable output after the retries) -> NoVerdict; ModelHTTPError
		with status 400 -> NoVerdict (this request, for example an image the model rejects); any other ModelHTTPError,
		httpx.HTTPError or timeout -> JudgeDown. Usage is added only for a call that returns: pydantic_ai reports none for one
		that raises, so a failed call that Gemini billed is missing from the spend."""
		from pydantic_ai import Agent
		from pydantic_ai.exceptions import ModelHTTPError, UnexpectedModelBehavior

		try:
			result = await Agent(self.model, output_type=output_type, instructions=BACKGROUND, retries=2).run(prompt)
		except UnexpectedModelBehavior as e:
			raise NoVerdict(str(e)) from e
		except ModelHTTPError as e:
			if e.status_code == 400:
				raise NoVerdict(f'HTTP 400: {e.body}') from e
			raise JudgeDown(f'HTTP {e.status_code}: {e.body}') from e
		except (httpx.HTTPError, TimeoutError) as e:
			raise JudgeDown(str(e) or type(e).__name__) from e
		usage = result.usage
		self._usage['input'] += usage.input_tokens
		self._usage['cache_read'] += usage.cache_read_tokens
		self._usage['output'] += usage.output_tokens
		return result.output

	async def screen(self, new: list[Post], shown: list[Pick], today: date, limit: int) -> list[NoticeKey]:
		"""Returns at most `limit` keys of `new`, in the model's order, unknown keys dropped. A NoVerdict here is raised as
		JudgeDown: no single post is at fault."""
		labels = _sources.BY_ID
		listed = '\n'.join(f'- {pick.post.title} ({labels[pick.post.board].label.ko})' for pick in shown) or '- (none yet)'
		rows = '\n'.join(
			f'{post.key} | {labels[post.board].label.ko} | {post.posted} | {"pinned | " if post.pinned else ""}{post.title}'
			for post in new
		)
		prompt = (
			f'Today is {today}. These notices are on the list now:\n{listed}\n\n'
			f'New posts (key | board | posted | title):\n{rows}\n\n'
			f'Choose at most {limit} new posts a student should know about that could rank with the list above. '
			'A key begins with its site, and each site has its own places on the list, so weigh a post against the notices '
			'of its own site. Return their keys.'
		)
		try:
			chosen = await self._ask(Shortlist, [prompt])
		except NoVerdict as e:
			raise JudgeDown(f'the title screen was unusable: {e}') from e
		known = {post.key for post in new}
		return [NoticeKey(key) for key in dict.fromkeys(chosen.keys) if key in known][:limit]

	async def judge(self, post: Post, page: Page, images: list[Any], today: date) -> Digest:
		parts: list[Any] = [
			f'Today is {today}. Judge this notice from the {_sources.BY_ID[post.board].label.ko} board, posted {post.posted}, '
			f'titled "{page.title}". Its text follows, then any attached file names and poster images. When a picture\'s '
			'heading and the post disagree on the year, the posting date decides.',
			page.text or '(The post has no text; read the images.)',
		]
		if page.files:
			parts.append('Attached files: ' + ', '.join(page.files))
		return await self._ask(Digest, [*parts, *images])

	async def rank(self, picks: list[Pick], today: date) -> list[NoticeKey]:
		"""Logs the notes. Returns the keys in the model's order, unknown ones dropped. NoVerdict, or an answer that names
		none of `picks`, is raised as JudgeDown: the old order stays and the ranking is asked again after the rest."""
		labels = _sources.BY_ID
		rows = '\n'.join(
			f'{pick.post.key} | {labels[pick.post.board].label.ko} | posted {pick.post.posted} | '
			f'deadline {pick.digest.deadline or "none"} | for {pick.digest.audience} | '
			f'importance {pick.digest.importance}/10 | {pick.post.title}'
			for pick in picks
		)
		limits = ' and '.join(
			f'{places_of(site).kept} whose key begins "{site}."'
			for site in dict.fromkeys(site_of(pick.post.board) for pick in picks)
		)
		prompt = (
			f'Today is {today}. Rank these notices by how much they matter to students now. Keep at most {limits}; '
			f'leave out any that are not for students, closed, or stale. Each importance was judged from the full notice.\n'
			f'(key | board | posted | deadline | audience | importance | title)\n{rows}'
		)
		try:
			ranking = await self._ask(Ranking, [prompt])
		except NoVerdict as e:
			raise JudgeDown(f'the ranking was unusable: {e}') from e
		logger.info('ranking: %s', ranking.notes)
		known = {pick.post.key for pick in picks}
		keys = [NoticeKey(key) for key in dict.fromkeys(ranking.keys) if key in known]
		if not keys:
			raise JudgeDown('the ranking named none of the notices')
		return keys
