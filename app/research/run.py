"""One question from start to end: understand it, research it, deliver the answer."""

import asyncio
import contextlib
import logging
import os
import tempfile
import time
from collections.abc import Callable
from contextvars import ContextVar
from pathlib import Path
from typing import Any

from browser_use import Agent, Browser, Tools
from pydantic_ai.models import Model
from pydantic_ai.usage import RequestUsage

from app import config
from app.core.ai.model import MODEL, chat_model, deepseek_enabled, estimate_cost, price_band, public_model
from app.core.clock import seoul_now
from app.research.agents.goals import (
	BROWSER_INSTRUCTIONS,
	Assessment,
	Goal,
	GoalFailure,
	allows_public_readers,
	browser_task,
	understand_goal,
)
from app.research.agents.office import NO_CONTACT, whom_to_ask
from app.research.agents.progress import UNCONFIRMED, ResearchAnswer, ResearchModel, limited_delivery
from app.research.agents.roadmap import make_roadmap, only_changes
from app.research.agents.scope_replies import PRIVATE_LOOKUP, UNAVAILABLE, scope_message
from app.research.agents.team import Outcome, Reply, SentBack, Team
from app.research.evidence.answer_sources import for_student
from app.research.evidence.reader_log import ReaderLog
from app.research.memory.notes import ResearchMemory
from app.research.search.leads import LinkBook
from app.research.search.public_search import register_search_tools
from app.research.search.source_directory import bufs_sources
from app.research.skills import card_of
from app.tools import vision_reader
from app.tools.public_sites.downloads import Downloads
from app.tools.public_sites.sources import NOT_FOR_BROWSER, Library

from .events import Progress
from .limits import ROADMAP_SECONDS, Limit, LimitReached, MeteredModel, RunLimits, RunMeter, counts
from .question import Question

# The line with which browser-use starts a task holds the words of the student. The log of the server gets only its warnings,
# and the page gets every step from StepHandler.
for _handler in logging.getLogger('browser_use').handlers:
	_handler.setLevel(logging.WARNING)

Line = dict[str, Any]
log_scope: ContextVar[logging.Handler | None] = ContextVar('browser_run', default=None)
_public_readers: ContextVar[bool] = ContextVar('public_readers', default=True)
_downloads: ContextVar[Downloads | None] = ContextVar('downloads', default=None)


class StepHandler(logging.Handler):
	def __init__(self, on_step: Callable[[str], None]):
		super().__init__(logging.INFO)
		self.on_step, self.loop = on_step, asyncio.get_running_loop()

	def emit(self, record: logging.LogRecord) -> None:
		if log_scope.get() is self:
			self.loop.call_soon_threadsafe(self.on_step, self.format(record))


def stats(seconds: float, goal_usage: RequestUsage, browser_usage: dict | None = None, vision: dict | None = None) -> Line:
	browser_usage = browser_usage or {}
	usage = {
		'input': browser_usage.get('input', 0) + goal_usage.input_tokens,
		'cache_read': browser_usage.get('cache_read', 0) + goal_usage.cache_read_tokens,
		'output': browser_usage.get('output', 0) + goal_usage.output_tokens,
	}
	if vision:
		for key in usage:
			usage[key] += vision.get(key, 0)
	return {
		'tokens': usage,
		**({'vision_tokens': vision} if vision and any(vision.values()) else {}),
		'cost_usd': estimate_cost(usage),
		'seconds': round(seconds, 1),
	}


async def drive(
	question: Question,
	max_steps: int,
	on_step: Progress,
	*,
	scope_check: bool = True,
	limits: RunLimits | None = None,
	public_readers: bool = True,
	downloads: Downloads | None = None,
) -> Line:
	"""A queued request enters here only once it owns a worker. Evaluators may supply their own deadline. `downloads` is what the
	questions of a server share. Without it nothing of another question can change a result."""
	started = time.monotonic()
	use_flash = public_readers and deepseek_enabled()
	initial_band = price_band(MODEL)
	if limits and question.wants_roadmap:
		limits = limits.with_time_for(ROADMAP_SECONDS)
	meter = RunMeter(limits, max_steps, on_step) if limits else None
	if meter is None and (use_flash or question.wants_roadmap):
		# Offline replay and unbounded evaluations also need per-request pricing for mixed runs and for several teams.
		meter = RunMeter(RunLimits(max_seconds=None), max_steps, lambda _: None)
	deadline = asyncio.timeout(limits.max_seconds if limits else None)
	failures: list[GoalFailure] = []
	usage = RequestUsage()
	memory = ResearchMemory(())
	scope_info: Line = {}
	message = ''
	portal_may_help = form_may_help = False
	sent_back: list[SentBack] = []  # finished replies for which the team still looks for something

	def metrics(browser_usage=None, vision=None) -> Line:
		if meter:
			data = meter.totals(browser_usage, vision, band=initial_band)
			if use_flash:
				data['model_usage'] = meter.snapshot()['model_usage']
		else:
			data = stats(time.monotonic() - started, usage, browser_usage, vision)
		if failures:
			data['goal_failures'] = failures
			if any(f in ('timeout', 'network', 'unavailable', 'provider_error') for f in failures):
				data['usage_incomplete'] = True
		return data

	def finish(fields: Line, steps: int, data: Line, status: str = 'completed') -> Line:
		fields['answer'] = '\n\n'.join(filter(None, (fields['answer'], message)))
		if message and 'roadmap' in fields:
			fields['roadmap']['note'] = message  # the page draws the roadmap in place of the answer
		if form_may_help:
			# Knowing how to apply is half of it. The student decides whether to do the form together now.
			scope_info.setdefault('offer', 'portal_form')
		if portal_may_help and fields.get('completion') == 'partial':
			# The web comes first because it needs no sign-in. The student decides whether to look further.
			scope_info.setdefault('offer', 'portal_guide')
		return {'type': 'done', 'status': status, 'steps': steps, **fields, **scope_info, **data}

	def limited(reason: Limit) -> Line:
		fields = limited_delivery(memory, reason, question.language)
		if not question.wants_roadmap:
			fields['ask'] = NO_CONTACT
		return finish(fields, meter.steps if meter else 0, metrics())

	if card := card_of(question.text):
		# The student named the card, so no model has to find out what they mean.
		scope_info = {'scope_checked': False, 'offer': card, 'portal_only': True}
		return finish({'answer': PRIVATE_LOOKUP[card][question.language], 'success': True}, 0, metrics())

	try:
		async with deadline:
			model = chat_model()
			goal_model = MeteredModel(model, meter, 'goal') if meter else model
			intake, usage = await understand_goal(goal_model, question, scope_check=scope_check, failures=failures)
			if intake is None:
				if meter:
					meter.check()
				return {'type': 'error', 'message': UNAVAILABLE[question.language], **metrics()}

			if isinstance(intake, Assessment):
				scope_info = intake.model_dump(exclude={'goal'})
				message = scope_message(intake, question.language)
				if intake.goal is None:
					return finish({'answer': '', 'success': True}, 0, metrics())
				goal = intake.goal
			else:
				# Never record an unchecked turn as approved for subsequent guarded searches.
				scope_info = {'scope_checked': False}
				goal = intake

			if (
				goal.clarification
				and goal.unknowns
				and not (goal.records or goal.profile_missing or question.retry or question.after_clarification)
				and (not isinstance(intake, Assessment) or intake.decision == 'answer')
			):
				on_step(goal)
				return finish(
					{
						'answer': goal.clarification.question,
						'clarification': {'choices': goal.clarification.choices},
						'completion': 'clarify',
						'success': False,
					},
					0,
					metrics(),
				)
			if not question.wants_roadmap:  # one button below it could not say which of its steps it is for
				portal_may_help, form_may_help = goal.portal_may_help, goal.form_may_help
			personal = goal.records
			if personal:
				# This result can suggest a lookup. It cannot authorize one.
				offer = scope_info['offer'] = goal.records_on if goal.records_on in PRIVATE_LOOKUP else 'student_records'
				if personal == 'only':
					scope_info['portal_only'] = not message
					# The private card opens below this message and knows nothing else of the conversation.
					scope_info['wish'] = goal.objective
					return finish({'answer': PRIVATE_LOOKUP[offer][question.language], 'success': True}, 0, metrics())
			on_step(goal)
			memory = ResearchMemory(goal.checks)
			if meter:
				meter.check()
			token, shared = _public_readers.set(public_readers), _downloads.set(downloads)
			try:
				if question.wants_roadmap:
					fields = await _roadmap(question, intake, max_steps, on_step, model, memory, meter)
					return finish(fields, meter.steps, metrics())
				result, vision_usage = await _research(question, intake, max_steps, on_step, model, memory, meter, sent_back)
			finally:
				_public_readers.reset(token)
				_downloads.reset(shared)
	except TimeoutError:
		if not deadline.expired():
			raise
		if not sent_back:
			return limited('time')
		# Chrome can take longer to close than the seconds that are kept for the reply.
		result, vision_usage = Outcome('completed', sent_back[-1].reply, None, meter.steps if meter else 0, {}), {}
	except LimitReached as error:
		return limited(error.reason)

	data = metrics(result.usage, vision_usage)
	delivery = getattr(result, 'structured_output', None)
	# Browser Use may translate the stop into its own terminal status. A checked answer already paid for survives.
	reason: Limit | None = (meter.reached() or meter.final_reason) if meter else None
	if meter and not reason:
		if result.status == 'max_steps':
			reason = 'steps'
		elif result.status == 'timeout':
			reason = 'time'
	if reason and not (result.status == 'completed' and isinstance(delivery, ResearchAnswer)):
		return limited(reason)
	if result.status == 'error':
		error = UNAVAILABLE[question.language] if meter else result.error or 'The run failed.'
		return {'type': 'error', 'message': '\n\n'.join(filter(None, (error, message))), **scope_info, **data}
	if result.status == 'completed' and not isinstance(delivery, ResearchAnswer):
		# Never pass through an unchecked draft or serialized tool arguments.
		delivery = ResearchAnswer(answer=UNCONFIRMED[question.language], evidence=[])
	if isinstance(delivery, ResearchAnswer):
		fields = delivery.delivery(memory, result.success, question.language)
		if result.status == 'completed':
			plan = delivery.application if isinstance(delivery, Reply) and not delivery.assumed and not personal else None
			fields.update(for_student(memory, fields, plan))
		images = question.answer_images
		if images and delivery.images and result.status == 'completed':
			# A slow preview must not consume the remaining turn budget at the expense of a checked reply.
			try:
				async with asyncio.timeout_at(deadline.when()):
					images.selected = await asyncio.to_thread(images.select, delivery.images, memory, fields)
			except TimeoutError:
				pass
		if reason and fields['completion'] == 'partial':
			fields['limit_reason'] = reason
		if fields['completion'] == 'partial':
			on_step('Office: whom the student can ask about the rest')
			ask, asked = await whom_to_ask(model, meter, browser_task(question, intake), fields)
			if ask:
				fields['ask'] = ask
			data = metrics({key: (result.usage or {}).get(key, 0) + n for key, n in counts(asked).items()}, vision_usage)
	else:
		fields = {'answer': '', 'success': False}
	return finish(fields, result.steps, data, result.status)


async def _research(
	question: Question,
	intake: Assessment | Goal,
	max_steps: int,
	on_step: Progress,
	model: Model,
	memory: ResearchMemory,
	meter: RunMeter | None,
	sent_back: list[SentBack],
) -> tuple[Outcome, dict]:
	"""Chrome starts only if the team hands a page over to the browser agent."""

	async def browse(steps: int, handover: str):
		return await _browse(question, intake, steps, on_step, model, memory, meter, handover)

	team = Team(
		question,
		intake,
		max_steps,
		on_step,
		model,
		memory,
		meter,
		**_reading(question, intake, model),
		sent_back=sent_back,
	)
	return await team.run(browse)


async def _roadmap(
	question: Question,
	intake: Assessment | Goal,
	max_steps: int,
	on_step: Progress,
	model: Model,
	memory: ResearchMemory,
	meter: RunMeter,
) -> Line:
	"""A new one costs several times as much as an answer, so a student can have only so many a day. A change counts as a question."""
	goal = intake if isinstance(intake, Goal) else intake.goal
	payer = None if only_changes(question, goal) else meter.payer
	if payer:
		payer.may_begin_large()
	began = seoul_now().date()
	fields: Line = {}
	try:
		fields = await make_roadmap(
			question, intake, max_steps, on_step, model, memory, meter, **_reading(question, intake, model)
		)
		return fields
	finally:
		if payer:
			payer.large(meter.charges.usd, began=began, done='roadmap' in fields)


def _reading(question: Question, intake: Assessment | Goal, model: Model) -> dict[str, Any]:
	"""What a team reads with: the links that it knows, the pages behind them, and the model of its readers."""
	goal = intake if isinstance(intake, Goal) else intake.goal
	book = LinkBook(question)
	public = _public_readers.get() and deepseek_enabled() and goal and allows_public_readers(goal, book)
	# A retry says that the first answer did not help. Perhaps a page was broken just then, or has changed since.
	library = Library(_downloads.get(), anew=question.retry)
	return {'library': library, 'book': book, 'reader_model': public_model() if public else model}


async def _browse(
	question: Question,
	intake: Assessment | Goal,
	max_steps: int,
	on_step: Progress,
	model: Model,
	memory: ResearchMemory,
	meter: RunMeter | None,
	handover: str = '',
):
	# Browser Use launches Python with -P in a separate workspace. Keep the project readers
	# importable there without adding the run's working directory to the import path.
	paths = [p for p in os.environ.get('PYTHONPATH', '').split(os.pathsep) if p and p != str(config.TOOLS)]
	os.environ['PYTHONPATH'] = os.pathsep.join([str(config.TOOLS), *paths])
	tools = Tools()
	tools.action()(bufs_sources)
	slots = asyncio.Semaphore(3)
	register_search_tools(tools, memory, on_step, slots=slots)
	with tempfile.TemporaryDirectory(prefix='bufs-', ignore_cleanup_errors=True) as folder:
		workspace = Path(folder) / 'browser'
		image_model = MeteredModel(model, meter, 'vision') if meter else model
		vision = vision_reader.VisionReader(Path(folder) / 'vision', image_model, transcripts=question.image_transcripts)
		images = question.answer_images
		with contextlib.closing(ReaderLog(workspace, memory, on_step, images)) as reads:
			memory.register_tools(tools, on_step, sync_reads=reads.drain)
			vision_reader.register_tools(
				tools,
				vision,
				workspace,
				observe=reads.image,
				check=memory.check,
				slots=slots,
				capture=images.capture if images else None,
			)

			def progress(line: str) -> None:
				reads.drain()
				on_step(line)

			handler = StepHandler(progress)
			scope = log_scope.set(handler)
			logger = logging.getLogger('browser_use')
			logger.addHandler(handler)
			try:
				research = ResearchModel(model, memory, reads.drain, max_steps, save=on_step, meter=meter)
				agent = Agent(
					task='\n\n'.join(filter(None, (browser_task(question, intake), handover))),
					llm=research,
					judge=False,
					output_model_schema=research.answer_schema(),
					browser=Browser('chromium', headless=True, prohibited_domains=NOT_FOR_BROWSER),
					workspace=workspace,
					tools=tools,
					extend_system_message=BROWSER_INSTRUCTIONS,
				)
				result = await agent.run(max_steps=max_steps)
				await asyncio.sleep(0)  # Drain final step callbacks before closing the run.
			finally:
				logger.removeHandler(handler)
				log_scope.reset(scope)
	return result, vision.usage
