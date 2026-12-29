"""POST /api/portal, a separate, no-store channel for private lookups. It never calls the public chat submit path.

Each card brings a table from its commands to the functions that carry them out. `app.main` joins the tables. What is
true for every command stands here: who may ask, how a body is read, and how an error is told.
"""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass
from hashlib import sha256
from typing import Annotated, Any, Literal, Union

from pydantic import UUID4, Field, TypeAdapter
from starlette.datastructures import State
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.core.spending import DailyLimitReached
from app.core.web_policy import browser, owner

from .connections import MAX_SECONDS, Busy, Conflict, Connection, Expired, Flow, Lookup, PortalFailure, Sessions, Unavailable
from .wire import Input

# Several paragraphs for a form fit in one command.
MAX_BODY = 65536
HEADERS = {
	'Cache-Control': 'no-store, private',
	'Cross-Origin-Resource-Policy': 'same-origin',
	'X-Content-Type-Options': 'nosniff',
}


@dataclass(frozen=True, slots=True, repr=False)
class Call:
	"""Who asks. The session belongs to the browser, and chats and the profile to the owner. The proof is a secret of the tab."""

	state: State
	sessions: Sessions
	browser: str
	owner: str
	proof: str

	def session(self) -> Connection:
		return self.sessions.check(self.browser, self.proof)


Handler = Callable[[Call, Any], Awaitable[JSONResponse]]


class Commands:
	"""All commands of the address. Two with the same `op` stop the server while it starts."""

	def __init__(self, *tables: Mapping[type[Input], Handler]):
		self.handlers = {command: handler for table in tables for command, handler in table.items()}
		self.request = TypeAdapter(Annotated[Union[tuple(self.handlers)], Field(discriminator='op')])

	async def carry_out(self, call: Call, body: bytes | bytearray) -> JSONResponse:
		command = self.request.validate_json(body)
		return await self.handlers[type(command)](call, command)


@asynccontextmanager
async def lifespan(app):
	app.state.private_sessions = Sessions()
	cleanup = asyncio.create_task(app.state.private_sessions.maintain())
	try:
		yield
	finally:
		cleanup.cancel()
		await asyncio.gather(cleanup, return_exceptions=True)


def response(data: dict, status: int = 200):
	return JSONResponse(data, status_code=status, headers=HEADERS)


def described(call: Call, connection: Connection, **new) -> JSONResponse:
	"""The state of a session. `new` is what only the page that opened it learns."""
	return response(
		{
			'status': 'ready' if connection.reader or connection.records else 'waiting',
			**new,
			'source': connection.source,
			'expires_in': max(0, int(connection.deadline - call.sessions.clock())),
			# Whether the hour is up then. Any other end moves on when the student does something.
			'last': connection.deadline >= connection.started + MAX_SECONDS,
		}
	)


def open_card(call: Call, flow: Flow) -> JSONResponse:
	"""Start a session for one card. It replaces the session this browser had."""
	connection = call.sessions.start(call.browser, 'records')
	connection.records = flow
	return described(call, connection, step=str(flow.step), proof=connection.proof)


async def turn(call: Call, command, card: type, advance: Callable[[Any], Awaitable[dict]]) -> JSONResponse:
	"""Take a card one step further. The same message sent again gets the same answer."""
	sessions = call.sessions
	flow = call.session().records
	# Each card takes only its own commands.
	if not isinstance(flow, card):
		raise Conflict

	async def step(access: Lookup):
		access.current()
		return await advance(flow), None

	digest = sha256(command.model_dump_json().encode()).digest()
	try:
		receipt = await sessions.execute(call.browser, call.proof, str(command.message_id), digest, step)
		# Recheck after model work and on transport retries, including closure of the university window.
		await flow.check()
		connection = call.session()
		if receipt['result']['step'] != str(flow.step):
			raise Conflict
		return response({**receipt, 'expires_in': max(0, int(connection.deadline - sessions.clock()))})
	except (Expired, Unavailable):
		# A delayed request from one tab must never close its replacement.
		if getattr(sessions.active.get(call.browser), 'records', None) is flow:
			sessions.clear(call.browser)
		raise


class Status(Input):
	op: Literal['status', 'progress', 'disconnect']


class CheckLogin(Input):
	op: Literal['check_login']
	step: UUID4


async def status(call: Call, command: Status) -> JSONResponse:
	sessions, connection = call.sessions, call.session()
	if command.op == 'progress':
		# Observe only the current phase. Do not touch the browser, issue a
		# command, refresh the lease, or reveal any report content here.
		if not connection.records:
			raise Conflict
		return response({'progress': connection.records.current_progress()})
	if command.op == 'disconnect':
		sessions.clear(call.browser)
		return response({'status': 'closed'})
	if connection.records:
		try:
			await connection.records.check()
		except Expired:
			if sessions.active.get(call.browser) is connection:
				sessions.clear(call.browser)
			raise
		call.session()
	return described(call, connection)


async def check_login(call: Call, command: CheckLogin) -> JSONResponse:
	flow = call.session().records
	if not flow:
		raise Conflict
	flow.request_recheck(command.step)
	return response({'status': 'checking'})


COMMANDS = {Status: status, CheckLogin: check_login}


async def private_chat(request: Request) -> JSONResponse:
	"""Reject untrusted origins and avoid echoing inputs in exceptions or validation errors."""
	device, who = browser(request), owner(request)
	if (
		request.headers.get('origin') != (request.app.state.public_origin or str(request.base_url).rstrip('/'))
		or request.headers.get('sec-fetch-site', 'same-origin') != 'same-origin'
	):
		return response({'error': 'origin'}, 403)
	if request.headers.get('content-type', '').split(';')[0].strip().lower() != 'application/json':
		return response({'error': 'format'}, 415)
	proof = request.headers.get('x-bufs-session', '')
	if not proof.isascii() or len(proof) > 64:
		return response({'error': 'expired'}, 401)
	body = bytearray()
	async for chunk in request.stream():
		if len(body) + len(chunk) > MAX_BODY:
			return response({'error': 'size'}, 413)
		body.extend(chunk)
	sessions: Sessions = request.app.state.private_sessions
	try:
		with request.app.state.spending.by(who):
			call = Call(request.app.state, sessions, device, who, proof)
			return await request.app.state.private_commands.carry_out(call, body)
	except ValueError:
		return response({'error': 'input'}, 400)
	except Conflict:
		return response({'error': 'conflict'}, 409)
	except PortalFailure as exc:
		return response({'error': exc.code}, 503 if exc.code == 'browser_error' else 401)
	except Expired:
		return response({'error': 'expired'}, 401)
	except DailyLimitReached as error:
		return response({'error': 'limit', 'limit': error.whose}, 429)
	except Busy:
		return response({'error': 'busy'}, 429)
	except Unavailable:
		return response({'error': 'unavailable'}, 503)
