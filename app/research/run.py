import argparse
import asyncio
import contextlib
import hashlib
import logging
import mimetypes
import os
import secrets
import tempfile
import time
import webbrowser
from collections.abc import Callable
from contextvars import ContextVar
from functools import partial
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

import uvicorn
from browser_use import Agent, Browser, ChatGoogle, Tools
from pydantic_ai.models import Model
from pydantic_ai.usage import RequestUsage
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles

import academic_calendar
import korean_holidays
import vision_reader
from conversations import ChatChanges, Conflict, Conversations, Language, NotFound, Question
from eclass.bridge import DemoEclass, LiveEclass
from goals import BROWSER_INSTRUCTIONS, Assessment, Goal, GoalFailure, browser_task, understand_goal
from model import MODEL, estimate_cost  # loads the key before browser_use reads it
from my_library.bridge import DemoLibrary, LiveLibrary
from notices import Matcher
from notices import Unreachable as NoticeUnreachable
from notices import background as notice_background
from notices import keep as keep_notices
from notices import view as view_notices
from public_search import register_search_tools
from reader_events import ReaderLog
from research_memory import ResearchMemory
from research_progress import UNCONFIRMED, ResearchAnswer, ResearchModel, limited_delivery
from research_team import Outcome, Team
from resources import Limit, LimitReached, MeteredModel, RunLimits, RunMeter
from runs import DEFAULT_QUEUE_SIZE, DEFAULT_WORKERS, Driver, Progress, QueueFull, Runs, validate_capacity
from scope_replies import UNAVAILABLE, scope_message
from source_directory import bufs_sources
from sources import NOT_FOR_BROWSER, Library
from student_portal import api as private_api
from student_portal.language import GeminiInterpreter, Interpreter
from student_portal.records.bridge import LivePortalBridge, PortalBridge
from student_portal.records.viewer import display, files, viewer_page

HERE = Path(__file__).resolve().parent
DEFAULT_STEPS = 30
STEPS_LIMIT = 100
MAX_TASK_CHARS = 4000
MAX_TITLE_CHARS = 80
MAX_QUERY_CHARS = 100
MAX_NOTICES = 5
COOKIE = 'bufs_browser'
NO_STORE = {'Cache-Control': 'no-store'}
PAGE_POLICY = (
	"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; "
	"base-uri 'none'; form-action 'none'; frame-src 'self'; frame-ancestors 'none'"
)

# What the chat says when only a private lookup can answer. The card below it does the lookup.
PRIVATE_LOOKUP = {
	'student_records': {
		'ko': '학생포털에서 도와드릴게요.',
		'en': 'I can help you with this in the student portal.',
	},
	'eclass': {
		'ko': '내 e-Class를 확인해야 답할 수 있어요.',
		'en': 'I need to check your e-Class to answer this.',
	},
	'library': {
		'ko': '내 도서관 대출 현황을 확인해야 답할 수 있어요.',
		'en': 'I need to check your library account to answer this.',
	},
	'study_rooms': {
		'ko': '빈 스터디룸은 도서관에 로그인해야 볼 수 있어요.',
		'en': 'Free study rooms can be seen only after a library sign-in.',
	},
}

Line = dict[str, Any]
log_scope: ContextVar[logging.Handler | None] = ContextVar('browser_run', default=None)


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
	question: Question, max_steps: int, on_step: Progress, *, scope_check: bool = True, limits: RunLimits | None = None
) -> Line:
	"""A queued request enters here only once it owns a worker. Evaluators may supply their own deadline."""
	started = time.monotonic()
	meter = RunMeter(limits, max_steps, on_step) if limits else None
	deadline = asyncio.timeout(limits.max_seconds if limits else None)
	failures: list[GoalFailure] = []
	usage = RequestUsage()
	memory = ResearchMemory(())
	scope_info: Line = {}
	message = ''
	portal_may_help = form_may_help = False

	def metrics(browser_usage=None, vision=None) -> Line:
		if meter:
			data = meter.totals(browser_usage, vision)
		else:
			data = stats(time.monotonic() - started, usage, browser_usage, vision)
		if failures:
			data['goal_failures'] = failures
			if any(f in ('timeout', 'network', 'unavailable', 'provider_error') for f in failures):
				data['usage_incomplete'] = True
		return data

	def finish(fields: Line, steps: int, data: Line, status: str = 'completed') -> Line:
		fields['answer'] = '\n\n'.join(filter(None, (fields['answer'], message)))
		if form_may_help:
			# Knowing how to apply is half of it. The student decides whether to do the form together now.
			scope_info.setdefault('offer', 'portal_form')
		if portal_may_help and fields.get('completion') == 'partial':
			# The web comes first because it needs no sign-in. The student decides whether to look further.
			scope_info.setdefault('offer', 'portal_guide')
		return {'type': 'done', 'status': status, 'steps': steps, **fields, **scope_info, **data}

	def limited(reason: Limit) -> Line:
		fields = limited_delivery(memory, reason, question.language)
		return finish(fields, meter.steps if meter else 0, metrics())

	try:
		async with deadline:
			model = ChatGoogle(MODEL).pydantic_model()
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
			result, vision_usage = await _research(question, intake, max_steps, on_step, model, memory, meter)
	except TimeoutError:
		if not deadline.expired():
			raise
		return limited('time')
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
) -> tuple[Outcome, dict]:
	"""Chrome starts only if the team hands a page over to the browser agent."""

	async def browse(steps: int, handover: str):
		return await _browse(question, intake, steps, on_step, model, memory, meter, handover)

	return await Team(question, intake, max_steps, on_step, model, memory, meter, Library()).run(browse)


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
	paths = [p for p in os.environ.get('PYTHONPATH', '').split(os.pathsep) if p and p != str(HERE)]
	os.environ['PYTHONPATH'] = os.pathsep.join([str(HERE), *paths])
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


def parse_run(body: Any) -> tuple[str, int]:
	if not isinstance(body, dict):
		raise ValueError('Send a JSON object with "task" and "max_steps".')
	task = body.get('task')
	if not isinstance(task, str) or not task.strip():
		raise ValueError('"task" must be a non-empty string.')
	if len(task) > MAX_TASK_CHARS:
		raise ValueError(f'"task" is longer than {MAX_TASK_CHARS} characters.')
	return task.strip(), parse_steps(body)


def parse_steps(body: dict) -> int:
	max_steps = body.get('max_steps', DEFAULT_STEPS)
	if isinstance(max_steps, bool) or not isinstance(max_steps, int) or not 1 <= max_steps <= STEPS_LIMIT:
		raise ValueError(f'"max_steps" must be a whole number from 1 to {STEPS_LIMIT}.')
	return max_steps


def parse_retry(body: Any) -> str | None:
	"""The message to ask again, or None for an ordinary message. It is the one this message follows."""
	if not isinstance(body, dict) or body.get('retry_of') is None:
		return None
	retry_of = parse_id(body['retry_of'])
	if body.get('parent_id') is None or parse_id(body['parent_id']) != retry_of:
		raise ValueError('"retry_of" must be the message this one follows ("parent_id").')
	return retry_of


def parse_chat_changes(body: Any) -> ChatChanges:
	if not isinstance(body, dict) or not body or not body.keys() <= {'title', 'pinned'}:
		raise ValueError('Send a JSON object with "title", "pinned" or both.')
	changes: ChatChanges = {}
	if 'title' in body:
		title = body['title']
		if title is not None:
			if not isinstance(title, str) or not 1 <= len(title.strip()) <= MAX_TITLE_CHARS:
				raise ValueError(f'"title" must be null or a string of 1 to {MAX_TITLE_CHARS} characters.')
			title = title.strip()
		changes['title'] = title
	if 'pinned' in body:
		if not isinstance(body['pinned'], bool):
			raise ValueError('"pinned" must be true or false.')
		changes['pinned'] = body['pinned']
	return changes


def owner(request: Request) -> str:
	token = request.cookies.get(COOKIE)
	if not token:
		raise HTTPException(401, 'Open the assistant in this browser with cookies enabled.')
	return hashlib.sha256(token.encode()).hexdigest()


def parse_id(value: Any) -> str:
	parsed = UUID(value) if isinstance(value, str) else None
	if parsed is None or parsed.version != 4:
		raise ValueError('Expected a UUID for the message ID.')
	return str(parsed)


def require_json(request: Request):
	origin = request.app.state.public_origin
	if origin and request.headers.get('origin') != origin:
		raise HTTPException(403, 'Use this site to send requests.')
	if request.headers.get('content-type', '').split(';')[0].strip() != 'application/json':
		raise HTTPException(415, 'Send the request as application/json.')


async def parse_notices(request: Request, body: dict) -> list[dict]:
	keys = body.get('notice_keys')
	if keys is None or keys == []:
		return []
	if not isinstance(keys, list) or len(keys) > MAX_NOTICES:
		raise ValueError(f'"notice_keys" must be a list of 1 to {MAX_NOTICES} notice keys.')
	if not all(isinstance(key, str) and 1 <= len(key) <= 100 for key in keys):
		raise ValueError('Each notice key must be a string of 1 to 100 characters.')
	if len(set(keys)) < len(keys):
		raise ValueError('"notice_keys" must not repeat a notice.')

	async def look_up(key: str) -> dict | Literal['gone', 'unreachable']:
		try:
			return await request.app.state.notice_background(key) or 'gone'
		except NoticeUnreachable:
			return 'unreachable'

	found = await asyncio.gather(*(look_up(key) for key in keys))
	# Every gone notice is named at once, so the student takes them all off in one go; a site that did not answer is
	# worth a retry only once nothing gone is left to remove.
	for reason in ('gone', 'unreachable'):
		if reason in found:
			raise NoticeTrouble(reason, [key for key, notice in zip(keys, found) if notice == reason])
	return found


class NoticeTrouble(Exception):
	"""Attached notices that cannot ride with the question: their pages are gone, or the BUFS site did not answer."""

	def __init__(self, reason: Literal['gone', 'unreachable'], keys: list[str]):
		super().__init__(reason, keys)
		self.reason, self.keys = reason, keys


class FreshStatic(StaticFiles):
	"""Static files the browser checks for a newer copy on every use, so an update shows on a plain reload. An unchanged
	file still answers 304 from its ETag."""

	def file_response(self, *args, **kwargs) -> Response:
		response = super().file_response(*args, **kwargs)
		response.headers['Cache-Control'] = 'no-cache'
		return response


async def submit(request: Request) -> Response:
	require_json(request)
	try:
		body = await request.json()
		retry_of = parse_retry(body)
		if retry_of:
			# The question and its notices are what the student asked, not what they send now.
			try:
				task, notices = request.app.state.runs.store.retry_source(owner(request), retry_of)
			except NotFound as error:
				raise ValueError('"retry_of" must name an answer in this chat.') from error
			max_steps = parse_steps(body)
		else:
			task, max_steps = parse_run(body)
			notices = await parse_notices(request, body)
		message_id = parse_id(body.get('message_id'))
		parent_id = parse_id(body['parent_id']) if body.get('parent_id') is not None else None
		language: Language = 'ko' if request.headers.get('accept-language', '').lower().startswith('ko') else 'en'
		receipt = request.app.state.runs.submit(
			owner(request), message_id, parent_id, task, max_steps, language, notices=notices, retry=bool(retry_of)
		)
	except NoticeTrouble as error:
		gone = error.reason == 'gone'
		message = 'A notice is no longer on the BUFS site.' if gone else 'The BUFS site did not answer. Try again shortly.'
		return JSONResponse(
			{'message': message, 'notice_keys': error.keys, 'reason': error.reason},
			status_code=400 if gone else 503,
			headers=NO_STORE,
		)
	except ValueError as error:
		raise HTTPException(400, str(error)) from error
	except Conflict as error:
		raise HTTPException(409, str(error)) from error
	except QueueFull as error:
		raise HTTPException(
			429, 'The search queue is full. Please try again shortly.', headers={**NO_STORE, 'Retry-After': '5'}
		) from error
	url = f'/t/{receipt.message_id}'
	return JSONResponse(
		{'conversation_id': receipt.conversation_id, 'message_id': receipt.message_id, 'run_id': receipt.run_id, 'url': url},
		status_code=201 if receipt.created else 200,
		headers={**NO_STORE, 'Location': url},
	)


async def snapshot(request: Request) -> Response:
	runs = request.app.state.runs
	data = runs.store.snapshot(owner(request), str(request.path_params['message_id']))
	for turn in data['turns']:
		if turn['status'] == 'queued':
			turn['queue_position'] = runs.position(turn['run_id'])
	return JSONResponse(data, headers=NO_STORE)


async def recent(request: Request) -> Response:
	query = request.query_params.get('q', '').strip()
	if len(query) > MAX_QUERY_CHARS:
		raise HTTPException(400, f'"q" is longer than {MAX_QUERY_CHARS} characters.')
	return JSONResponse(request.app.state.runs.store.recent(owner(request), query or None), headers=NO_STORE)


async def edit_conversation(request: Request) -> Response:
	require_json(request)
	who = owner(request)
	try:
		changes = parse_chat_changes(await request.json())
	except ValueError as error:
		raise HTTPException(400, str(error)) from error
	chat = request.app.state.runs.store.edit_chat(who, str(request.path_params['conversation_id']), changes)
	return JSONResponse(chat, headers=NO_STORE)


async def delete_conversation(request: Request) -> Response:
	require_json(request)
	await request.app.state.runs.delete(owner(request), str(request.path_params['conversation_id']))
	return Response(status_code=204, headers=NO_STORE)


async def delete_conversations(request: Request) -> Response:
	require_json(request)
	await request.app.state.runs.delete_all(owner(request))
	return Response(status_code=204, headers=NO_STORE)


async def read_profile(request: Request) -> Response:
	profile = request.app.state.runs.store.profile(owner(request))
	return JSONResponse(profile.model_dump(), headers=NO_STORE)


async def change_profile(request: Request) -> Response:
	require_json(request)
	who = owner(request)
	store = request.app.state.runs.store
	try:
		changes = await request.json()
		profile = store.profile(who).changed(changes)
	except ValueError as error:
		# A validation error quotes what was sent, so its text stays here.
		raise HTTPException(400, 'That profile could not be saved. Check each field.') from error
	store.save_profile(who, profile)
	return JSONResponse(profile.model_dump(), headers=NO_STORE)


async def research(request: Request) -> Response:
	data = request.app.state.runs.store.research(owner(request), str(request.path_params['run_id']))
	return JSONResponse(data, headers=NO_STORE)


async def answer_image(request: Request) -> Response:
	data = request.app.state.runs.store.image(
		owner(request),
		str(request.path_params['run_id']),
		request.path_params['slot'],
		preview=request.query_params.get('size') == 'preview',
	)
	return Response(
		data,
		media_type='image/jpeg',
		headers={
			**NO_STORE,
			'Cross-Origin-Resource-Policy': 'same-origin',
			'X-Content-Type-Options': 'nosniff',
		},
	)


async def events(request: Request) -> Response:
	runs = request.app.state.runs
	key, run_id = owner(request), str(request.path_params['run_id'])
	runs.store.run(key, run_id)
	try:
		after = int(request.query_params.get('after', '0'))
		if not 0 <= after < 2**63:
			raise ValueError
	except ValueError as error:
		raise HTTPException(400, 'Invalid step number.') from error
	return StreamingResponse(
		runs.events(key, run_id, after),
		media_type='application/x-ndjson',
		headers={**NO_STORE, 'X-Accel-Buffering': 'no'},
	)


async def stop(request: Request) -> Response:
	require_json(request)
	request.app.state.runs.stop(owner(request), str(request.path_params['run_id']))
	return Response(status_code=204, headers=NO_STORE)


async def error_response(request: Request, error: Exception) -> Response:
	if isinstance(error, HTTPException):
		return JSONResponse(
			{'message': error.detail}, status_code=error.status_code, headers={**(error.headers or {}), **NO_STORE}
		)
	return JSONResponse({'message': 'Question not found.'}, status_code=404, headers=NO_STORE)


async def notices(request: Request) -> Response:
	return JSONResponse(view_notices(), headers={'Cache-Control': 'no-store'})


async def fitting_notices(request: Request) -> Response:
	profile = request.app.state.runs.store.profile(owner(request))
	return JSONResponse({'labels': await request.app.state.matcher.labels(profile.facts())}, headers=NO_STORE)


async def calendar(request: Request) -> Response:
	return JSONResponse(academic_calendar.view() | {'holidays': korean_holidays.view()}, headers=NO_STORE)


async def private_chat(request: Request) -> Response:
	return await private_api.handle(request, owner(request))


async def private_display(socket):
	if not socket.cookies.get(COOKIE):
		await socket.close(code=1008)
		return
	await display(socket, owner(socket))


async def private_files(socket):
	if not socket.cookies.get(COOKIE):
		await socket.close(code=1008)
		return
	await files(socket, owner(socket))


async def index(request: Request) -> Response:
	response = FileResponse(HERE / 'static' / 'index.html', headers={'Content-Security-Policy': PAGE_POLICY, **NO_STORE})
	if not request.cookies.get(COOKIE):
		response.set_cookie(
			COOKIE,
			secrets.token_urlsafe(32),
			max_age=365 * 86400,
			httponly=True,
			samesite='lax',
			secure=bool(request.app.state.public_origin) or request.url.scheme == 'https',
		)
	return response


def build_app(
	*,
	public_origin: str | None = None,
	portal_demo: bool = False,
	database: Path = HERE / 'data' / 'conversations.sqlite3',
	driver: Driver | None = None,
	private_interpreter: Interpreter | None = None,
	scope_check: bool = True,
	limits: RunLimits = RunLimits(),
	workers: int = DEFAULT_WORKERS,
	queue_size: int = DEFAULT_QUEUE_SIZE,
) -> Starlette:
	validate_capacity(workers, queue_size)
	hosts = ['127.0.0.1', 'localhost']
	if public_origin is not None:
		site = urlsplit(public_origin)
		if (
			site.scheme != 'https'
			or not site.hostname
			or site.username is not None
			or site.password is not None
			or any(c not in 'abcdefghijklmnopqrstuvwxyz0123456789.-' for c in site.hostname)
			or (not site.port and ':' in site.netloc)
			or public_origin != f'https://{site.netloc}'
		):
			raise ValueError('Use an exact HTTPS origin, for example https://assistant.example.edu')
		hosts = [site.hostname]
		public_origin = f'https://{site.hostname}' + (f':{site.port}' if site.port not in (None, 443) else '')
	# Windows takes these from the registry, where .js and .css are often text/plain, which a browser will not run or apply.
	mimetypes.add_type('text/css', '.css')
	mimetypes.add_type('text/javascript', '.js')
	mimetypes.add_type('image/svg+xml', '.svg')
	app = Starlette(
		routes=[
			Route('/', index),
			Route('/t/{message_id:uuid}', index),
			Route('/api/messages', submit, methods=['POST']),
			Route('/api/portal', private_chat, methods=['POST']),
			Route('/portal/sign-in', viewer_page),
			WebSocketRoute('/api/portal/display', private_display),
			WebSocketRoute('/api/portal/files', private_files),
			Route('/api/messages/{message_id:uuid}', snapshot),
			Route('/api/conversations', recent),
			Route('/api/conversations', delete_conversations, methods=['DELETE']),
			Route('/api/conversations/{conversation_id:uuid}', edit_conversation, methods=['PATCH']),
			Route('/api/conversations/{conversation_id:uuid}', delete_conversation, methods=['DELETE']),
			Route('/api/runs/{run_id:uuid}/research', research),
			Route('/api/runs/{run_id:uuid}/images/{slot:int}', answer_image),
			Route('/api/runs/{run_id:uuid}/events', events),
			Route('/api/runs/{run_id:uuid}/stop', stop, methods=['POST']),
			Route('/api/notices', notices),
			Route('/api/notices/mine', fitting_notices),
			Route('/api/calendar', calendar),
			Route('/api/profile', read_profile),
			Route('/api/profile', change_profile, methods=['PATCH']),
			Mount('/static', FreshStatic(directory=HERE / 'static')),
		],
		middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=hosts, www_redirect=False)],
		exception_handlers={NotFound: error_response, HTTPException: error_response},
		lifespan=lifespan,
	)
	# The client cannot switch transports. Only a server-side test option enables fixtures.
	app.state.portal_factory = PortalBridge if portal_demo else LivePortalBridge
	app.state.eclass_factory = DemoEclass if portal_demo else LiveEclass
	app.state.library_factory = DemoLibrary if portal_demo else LiveLibrary
	app.state.public_origin = public_origin
	app.state.database = database
	app.state.private_interpreter = GeminiInterpreter() if private_interpreter is None else private_interpreter
	app.state.driver = driver if driver is not None else partial(drive, scope_check=scope_check, limits=limits)
	app.state.workers = workers
	app.state.queue_size = queue_size
	# The first two make paid requests and all three use the network, so tests put () here.
	app.state.keepers = (keep_notices, academic_calendar.keep, korean_holidays.keep)
	app.state.notice_background = notice_background
	app.state.matcher = Matcher()
	return app


@contextlib.asynccontextmanager
async def lifespan(app: Starlette):
	app.state.runs = Runs(
		Conversations(app.state.database), app.state.driver, workers=app.state.workers, queue_size=app.state.queue_size
	)
	for name in ('notices', 'calendar'):
		log = logging.getLogger(name)
		log.setLevel(logging.INFO)
		if not log.handlers:
			handler = logging.StreamHandler()
			handler.setFormatter(logging.Formatter('%(asctime)s %(name)s: %(message)s', '%H:%M'))
			log.addHandler(handler)
	tasks = [asyncio.create_task(keep()) for keep in app.state.keepers]
	try:
		async with private_api.lifespan(app):
			yield
	finally:
		for task in tasks:
			task.cancel()
		await asyncio.gather(*tasks, return_exceptions=True)
		await app.state.runs.close()


class DevelopmentServer(uvicorn.Server):
	"""Open the web UI once the development listener is ready."""

	async def startup(self, sockets=None):
		await super().startup(sockets=sockets)
		if self.started:
			port = self.servers[0].sockets[0].getsockname()[1]
			webbrowser.open(f'http://127.0.0.1:{port}/')


if __name__ == '__main__':
	parser = argparse.ArgumentParser(description='BUFS Student Assistant web server')
	parser.add_argument('--port', type=int, default=os.getenv('PORT', '7861'))
	parser.add_argument('--public-origin', default=os.getenv('BUFS_PUBLIC_ORIGIN'), help='External HTTPS origin behind a proxy.')
	parser.add_argument(
		'--portal-demo',
		action='store_true',
		default=os.getenv('BUFS_PORTAL_DEMO') == '1',
		help='Offer the fictional student portal for web handoff testing. Gemini requests still use paid tokens.',
	)
	parser.add_argument('--open', action='store_true', help='Open the development site in your default browser.')
	parser.add_argument('--no-scope-check', action='store_true', help='Local development: request only the research goal.')
	parser.add_argument(
		'--max-seconds', type=float, default=RunLimits().max_seconds, help='Active seconds per message (default 210).'
	)
	parser.add_argument('--max-tokens', type=int, help='Input plus output threshold per message.')
	parser.add_argument('--max-usd', type=float, help='Estimated USD threshold per message, checked between model requests.')
	parser.add_argument('--workers', type=int, default=DEFAULT_WORKERS, help='Concurrent chat browser slots in this process.')
	parser.add_argument('--queue-size', type=int, default=DEFAULT_QUEUE_SIZE, help='Maximum waiting messages.')
	args = parser.parse_args()
	try:
		limits = RunLimits(max_seconds=args.max_seconds, max_tokens=args.max_tokens, max_usd=args.max_usd)
		app = build_app(
			public_origin=args.public_origin,
			portal_demo=args.portal_demo,
			scope_check=not args.no_scope_check,
			limits=limits,
			workers=args.workers,
			queue_size=args.queue_size,
		)
	except ValueError as error:
		parser.error(str(error))
	if args.open and not args.public_origin:
		DevelopmentServer(uvicorn.Config(app, host='127.0.0.1', port=args.port, access_log=False)).run()
	else:
		uvicorn.run(app, host='0.0.0.0' if args.public_origin else '127.0.0.1', port=args.port, access_log=False)
