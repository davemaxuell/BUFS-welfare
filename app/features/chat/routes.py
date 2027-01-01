"""The chat's addresses: questions, answers as they are written, and saved chats."""

import asyncio
from dataclasses import asdict
from typing import Any, Literal

from pydantic import BaseModel, Field, TypeAdapter
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from app.core.queue import QueueFull
from app.core.spending import NothingNew
from app.core.web_policy import NO_STORE, owner, parse_id, require_json
from app.features.notices import Unreachable as NoticeUnreachable
from app.research.limits import DEFAULT_STEPS, STEPS_LIMIT
from app.research.question import Language

from .conversations import ChatChanges, Conflict, NotFound

MAX_TASK_CHARS = 4000
MAX_TITLE_CHARS = 80
MAX_QUERY_CHARS = 100
MAX_NOTICES = 5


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


async def submit(request: Request) -> Response:
	require_json(request)
	owner(request)  # whoever may not ask hears it at once, and no page of a notice is opened for them
	# Before the page of a notice is opened. A warning that comes meanwhile is one that the student had not got yet.
	sent_at = request.app.state.misuse.clock()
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
		from_card, thorough = body.get('from_card', False), body.get('thorough', False)
		if not isinstance(from_card, bool):
			raise ValueError('"from_card" must be a boolean.')
		if not isinstance(thorough, bool):
			raise ValueError('"thorough" must be a boolean.')
		receipt = request.app.state.runs.submit(
			owner(request),
			message_id,
			parent_id,
			task,
			max_steps,
			language,
			notices=notices,
			retry=bool(retry_of),
			thorough=thorough,
			# Only what the student has just written can be misuse. A private card words its own questions, and the same
			# question again is not a second one.
			sent_at=None if retry_of or from_card else sent_at,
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
	except NothingNew as error:
		return JSONResponse({'message': error.message, **error.why}, status_code=429, headers=NO_STORE)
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
	runs, misuse, who = request.app.state.runs, request.app.state.misuse, owner(request)
	data = runs.store.snapshot(who, str(request.path_params['message_id']))
	for turn in data['turns']:
		if turn['status'] == 'queued':
			turn['queue_position'] = runs.position(turn['run_id'])
		if turn['result']:
			misuse.warned(who, turn['result'])
	return JSONResponse(data | {'blocked_until': misuse.until(who)}, headers=NO_STORE)


async def daily_limit(request: Request) -> Response:
	"""What this student can still ask today, for the bar at the chat box."""
	left = request.app.state.spending.left(owner(request))
	return JSONResponse({'left': asdict(left) if left else None}, headers=NO_STORE)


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


class TrackPlan(BaseModel, extra='forbid', strict=True):
	tracking: bool


class CheckStep(BaseModel, extra='forbid', strict=True):
	step: int = Field(ge=0)
	done: bool


class AcceptDate(BaseModel, extra='forbid', strict=True):
	step: int = Field(ge=0)
	accept: str = Field(min_length=1, max_length=40)


plan_change = TypeAdapter(TrackPlan | CheckStep | AcceptDate)


async def plans(request: Request) -> Response:
	store = request.app.state.runs.store
	if request.method == 'PATCH':
		require_json(request)
		try:
			change = plan_change.validate_json(await request.body())
		except ValueError as error:
			raise HTTPException(400, 'Send a tracking choice, a completed step or a proposed date version.') from error
		try:
			store.change_plan(owner(request), str(request.path_params['run_id']), **change.model_dump())
		except Conflict as error:
			raise HTTPException(409, str(error)) from error
	return JSONResponse(store.plans(owner(request)), headers=NO_STORE)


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
