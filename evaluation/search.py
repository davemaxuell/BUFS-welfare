"""Opt-in search evaluation with the configured model and public pages. Run one synthetic question at a time."""

import argparse
import asyncio
import json
import math
import os
import time
from collections import Counter
from contextlib import contextmanager, nullcontext
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

if __name__ == '__main__':
	os.environ['ANONYMIZED_TELEMETRY'] = 'false'
	os.environ['BROWSER_USE_AUTO_LOGIN'] = '0'

from browser_use import Agent, Browser
from pydantic_ai.messages import ModelResponse, ToolCallPart

from app.core.ai import model as ai_model
from app.features.profile.profiles import Profile
from app.research import limits as research_limits
from app.research import run as research_run
from app.research.agents.goals import GOAL_INSTRUCTIONS, GOAL_ONLY_INSTRUCTIONS, Goal
from app.research.agents.team import LEAD_INSTRUCTIONS, LOOK_INSTRUCTIONS, READER_INSTRUCTIONS, SCOUT_INSTRUCTIONS
from app.research.limits import RunLimits
from app.research.memory.notes import Note, ResearchBatch, ResearchMemory, SearchAttempt, SourceRead
from app.research.question import Question
from app.research.search import public_search

CASES = {
	'winter': Question(
		'Can you find the latest BUFS notice about signing up for winter classes? I need the application dates, not the class dates.'
	),
	'work': Question('이번 겨울방학 집중근로 희망근로지 어디서 신청해? 학교 공지랑 신청 매뉴얼 파일도 찾아줘.', 'ko'),
	'dorm': Question(
		"I live in the dorm. Could you give me just the official link for this week's dorm meal menu? I don’t want the main campus cafeteria menu."
	),
	'empty': Question(
		'학부생인데 이번 학기 기말 성적 확인이랑 정정 기간을 알려주는 최신 공지를 찾고 있어요. 공지 링크 하나만 부탁해요.', 'ko'
	),
	'aid': Question(
		"I'm an exchange student living off campus and struggling to pay rent. Could I get BUFS help with living costs, even if I don't pay tuition here?"
	),
	# One for each skill that asks a model. All three are about the notice of `work`.
	'summary': Question('/요약 겨울방학 집중근로 희망근로지 신청 안내', 'ko'),
	'eligible': Question(
		'/자격 겨울방학 집중근로',
		'ko',
		profile=Profile(department='영어학부', year_of_study='2', enrollment_status='enrolled', student_group='domestic'),
	),
	'checklist': Question('/준비 겨울방학 집중근로 희망근로지 신청', 'ko'),
	# Scholarships from outside BUFS. What is open changes, so compare an answer with the list of its own day.
	'outside': Question(
		'지금 신청할 수 있는 교외 장학금 있어?',
		'ko',
		profile=Profile(department='일본어융합학부', year_of_study='2', enrollment_status='enrolled', student_group='domestic'),
	),
	'outside_district': Question('부산 수영구에 사는데 거기 사는 학생이 받을 수 있는 장학금 있을까? 서류도 알려줘.', 'ko'),
	'outside_foreign': Question(
		"I'm from Vietnam and study at BUFS. Is there a scholarship outside the university that I can still apply for this month?"
	),
}

FOCUSED = (
	'Start with the most promising route for each missing fact. Inspect its result before trying another route '
	'for that fact. Batch independent questions together.'
)


@contextmanager
def empty_first_round(model):
	"""Return zero matches for every BUFS search chosen together in the first search turn."""
	request = model.request
	search = public_search.search_bufs
	turn = 0
	first = None
	skipped = []

	async def count_turn(*args, **kwargs):
		nonlocal turn
		turn += 1
		return await request(*args, **kwargs)

	async def intercept(query, table, page):
		nonlocal first
		if first is None:
			first = turn
		if turn == first:
			skipped.append(query)
			return []
		return await search(query, table, page)

	with patch.object(model, 'request', count_turn), patch.object(public_search, 'search_bufs', intercept):
		yield skipped


def search_summary(attempts: list[SearchAttempt]) -> dict:
	# A new page or a different board is a distinct lookup. Count only automatically captured searches.
	keys = [(a.source, a.query, a.page) for a in attempts if a.origin == 'tool']
	return {
		'calls': len(keys),
		'exact_repeats': len(keys) - len(set(keys)),
		'outcomes': dict(Counter(a.outcome for a in attempts)),
	}


async def evaluate(
	name: str,
	*,
	focused: bool = False,
	steps: int | None = None,
	timeout: int = 110,
	question: Question | None = None,
	campus: str | None = None,
	simulate_empty: bool | None = None,
	record: bool = False,
	public_readers: bool = True,
) -> dict:
	question = question or CASES[name]
	limit = steps if steps is not None else (4 if name == 'dorm' else 5)
	if not 1 <= limit <= research_limits.STEPS_LIMIT:
		raise ValueError(f'Steps must be between 1 and {research_limits.STEPS_LIMIT}.')
	if timeout <= 0:
		raise ValueError('Timeout must be positive.')
	report: dict = {
		'case': name,
		'model': ai_model.research_route() if public_readers else ai_model.MODEL,
		'question': question.text,
		'step_limit': limit,
		'timeout_seconds': timeout,
		'focused': focused,
		'thorough': question.thorough,
		'actions_by_turn': [],
		'simulated_empty_queries': [],
	}
	attempts: dict[int, SearchAttempt] = {}
	reads: list[SourceRead] = []
	notes: list[Note] = []
	timeline: list[dict] = []
	team: list[str] = []
	browsing = False
	turn = 0

	def capture(event):
		if isinstance(event, str):
			if not browsing:
				team.append(f'{time.monotonic() - started:.1f}s {event}')
		elif isinstance(event, Goal):
			report['goal'] = event.model_dump()
		elif isinstance(event, ResearchBatch):
			notes.extend(event.notes)
		elif isinstance(event, SearchAttempt):
			if event.id not in attempts:
				timeline.append({'turn': turn, 'search': event.id})
			attempts[event.id] = event
		elif isinstance(event, SourceRead):
			timeline.append({'turn': turn, 'read': event.id})
			reads.append(event)

	def instrument(**kwargs):
		nonlocal browsing
		browsing = True
		if focused:
			kwargs['extend_system_message'] += '\n' + FOCUSED
		if campus:
			kwargs['extend_system_message'] += (
				'\nThe public campus sites in this evaluation are local copies. Only use the provided links, directory '
				'and search results. For these local URLs use wt.parse_page(http_get(url),url,check_id=n) or '
				'wt.current_page after navigation, and dr.read_document(http_get(url),url,check_id=n) for files. '
				'Cite the local URLs as given.'
			)
		if record:
			report['prompts'].update(browser=kwargs['extend_system_message'], task=kwargs['task'])
		agent = Agent(**kwargs)

		async def run(max_steps):
			model = kwargs['llm']
			request = model.request

			async def track(*args, **params):
				nonlocal turn
				# The wrapper drains the previous Python cell before sending the next request.
				reply = await request(*args, **params)
				turn = model.turn
				if record and isinstance(reply, ModelResponse):
					report['actions_by_turn'].append([part.tool_name for part in reply.parts if isinstance(part, ToolCallPart)])
				return reply

			simulate = name == 'empty' if simulate_empty is None else simulate_empty
			control = empty_first_round(model) if simulate else nullcontext([])
			with patch.object(model, 'request', track), control as skipped:
				remaining = timeout - (time.monotonic() - started)
				if remaining <= 0:
					raise TimeoutError
				result = await agent.run(max_steps=max_steps, timeout=math.ceil(remaining))
			report['simulated_empty_queries'] = skipped
			report['actions_by_turn'] = [
				[part.tool_name for part in message.parts if isinstance(part, ToolCallPart)]
				for message in result.messages
				if isinstance(message, ModelResponse)
			]
			return result

		return SimpleNamespace(run=run)

	def headless(*args, **kwargs):
		if campus:
			return Browser('chromium', headless=True, allowed_domains=[campus])
		return Browser('chromium', headless=True)

	# Keep the normal goal, tool registry and usage accounting. No chat writes or extra model judge.
	# The team refuses private addresses, and the search experiments below change only the browser agent's instructions.
	alone = campus or focused or simulate_empty or (simulate_empty is None and name == 'empty')
	with (
		patch.object(research_run, 'Browser', headless),
		patch.object(research_run, 'Agent', instrument),
		patch.object(research_run, '_research', research_run._browse if alone else research_run._research),
	):
		if record:
			team_prompts = {
				'reader': READER_INSTRUCTIONS,
				'scout': SCOUT_INSTRUCTIONS,
				'lead': LEAD_INSTRUCTIONS,
				'look': LOOK_INSTRUCTIONS,
			}
			report['prompts'] = {
				'goal_template': GOAL_ONLY_INSTRUCTIONS + '\n\n' + GOAL_INSTRUCTIONS,
				**({} if alone else team_prompts),
			}
		started = time.monotonic()
		try:
			# The driver ends the turn at its own deadline, shared by intake, research and delivery. This is the backstop.
			async with asyncio.timeout(timeout + 5):
				limits = RunLimits(max_seconds=timeout)  # as in chat, so the team knows when to stop and reply
				extra = {} if public_readers else {'public_readers': False}
				result = await research_run.drive(question, limit, capture, scope_check=False, limits=limits, **extra)
		except Exception as error:
			if not record:
				raise
			# Keep observations already made. Provider exceptions may contain credentials.
			result = {'type': 'error', 'seconds': round(time.monotonic() - started, 3)}
			report['result'] = {**result, 'message': type(error).__name__}
	if 'result' not in report:
		report['result'] = {k: v for k, v in result.items() if k != 'message'}
	if team:
		report['actions_by_turn'].insert(0, team)
	report['timeline'] = timeline
	report['searches'] = [a.model_dump(exclude_none=True) for a in attempts.values()]
	report['reads'] = [r.model_dump(mode='json', exclude_none=True) for r in reads]
	report['notes'] = [{'id': i, **n.model_dump(mode='json', exclude_none=True)} for i, n in enumerate(notes, 1)]
	checks = report.get('goal', {}).get('checks', [])
	memory = ResearchMemory(checks, notes)
	memory.searches = list(attempts.values())
	memory.reads = reads
	report['summary'] = {**search_summary(memory.searches), **memory.summary()}
	report['progress'] = memory.progress(result.get('check_states'), result.get('evidence'))
	report['checks_with_findings'] = sorted({n.check_id for n in notes if n.kind == 'finding'})
	return report


if __name__ == '__main__':
	parser = argparse.ArgumentParser(prog='python -m evaluation.search', description=__doc__)
	parser.add_argument(
		'--live', choices=CASES, help='Run one synthetic case. This uses the configured public provider and costs money.'
	)
	parser.add_argument('--steps', type=int, help='Override the evaluation step cap for a comparison run.')
	parser.add_argument('--timeout', type=int, default=110, help='Browser time limit in seconds (default 110).')
	parser.add_argument('--focused', action='store_true', help='Try the one-route instruction in this evaluation only.')
	parser.add_argument('--thorough', action='store_true', help='Search as when the student switched on a thorough search.')
	args = parser.parse_args()
	if args.live:
		if args.steps is not None and not 1 <= args.steps <= research_limits.STEPS_LIMIT:
			parser.error(f'--steps must be between 1 and {research_limits.STEPS_LIMIT}')
		if args.timeout <= 0:
			parser.error('--timeout must be positive')
		question = replace(CASES[args.live], thorough=args.thorough)
		run = evaluate(args.live, focused=args.focused, steps=args.steps, timeout=args.timeout, question=question)
		print(json.dumps(asyncio.run(run), ensure_ascii=False, indent=2))
	else:
		parser.print_help()
