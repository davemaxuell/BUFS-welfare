"""A separate, no-store channel for private lookups. It never calls the public chat submit path."""

import asyncio
from contextlib import asynccontextmanager
from hashlib import sha256
from typing import Annotated, Literal, get_args

from pydantic import UUID4, Field, StringConstraints, TypeAdapter, model_validator
from starlette.requests import Request
from starlette.responses import JSONResponse

from conversations import NotFound
from eclass.flow import Eclass, EclassCommand, EclassNotes, StartEclass
from my_library.flow import Library, LibraryCommand, StartLibrary

from .access import Input, Manual, Source
from .answers import WEEK, Action, answer
from .calendars import REVIEWED, public_question
from .demo import DEMO_NOW
from .language import Interpreter
from .records.reasoning import Talk
from .records.view import withhold
from .records.workflow import Command, PortalFailure, Records, StartRecords
from .sessions import MAX_SECONDS, Busy, Conflict, Expired, Lookup, Sessions, Unavailable
from .timetable import resolve, seoul_now

# Several paragraphs for a form fit in one command.
MAX_BODY = 65536
HEADERS = {
	'Cache-Control': 'no-store, private',
	'Cross-Origin-Resource-Policy': 'same-origin',
	'X-Content-Type-Options': 'nosniff',
}


class Start(Input):
	op: Literal['start']
	source: Source


class Confirm(Input):
	op: Literal['confirm']
	manual: Manual | None = None


class Status(Input):
	op: Literal['status', 'progress', 'disconnect']


class CheckLogin(Input):
	op: Literal['check_login']
	step: UUID4


class Ask(Input):
	op: Literal['ask']
	message_id: UUID4
	replaces: UUID4 | None = None
	action: Action | None = None
	text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)] | None = None

	@model_validator(mode='after')
	def one_request(self):
		if (self.action is None) == (self.text is None):
			raise ValueError('Choose a control or ask a question.')
		if self.replaces and (self.text or self.replaces == self.message_id):
			raise ValueError('Only a new direct selection can replace a pending question.')
		return self


REQUEST = TypeAdapter(
	Annotated[
		Start
		| Confirm
		| Status
		| CheckLogin
		| Ask
		| StartRecords
		| Command
		| StartEclass
		| EclassCommand
		| EclassNotes
		| StartLibrary
		| LibraryCommand,
		Field(discriminator='op'),
	]
)

# Each card takes only its own commands.
CARDS = {Command: Records, EclassCommand: Eclass, LibraryCommand: Library}

# What a record or a form can depend on. Interests and the student's own note stay with the chat.
PROFILE = ('department', 'entry_year', 'year_of_study', 'student_group', 'nationality')


@asynccontextmanager
async def lifespan(app):
	app.state.private_sessions = Sessions()
	cleanup = asyncio.create_task(app.state.private_sessions.maintain())
	try:
		yield
	finally:
		cleanup.cancel()
		await asyncio.gather(cleanup, return_exceptions=True)


async def ask(sessions: Sessions, owner: str, proof: str, command: Ask, interpreter: Interpreter | None):
	async def lookup(access: Lookup):
		session = access.current()
		if session.records is not None:
			raise Conflict
		context = session.context
		# A slow first inference must not move "next" past the start of a class.
		now = seoul_now() if session.source == 'manual' else DEMO_NOW
		action = command.action
		if command.text:
			decision = await interpreter.decide(command.text, context) if interpreter is not None else None
			if decision == 'repeat':
				previous = access.current().last_answer
				if previous is not None:
					return previous, context
				decision = 'clarify'
			action = decision
			if action not in get_args(Action):
				status = action if action in ('guide', 'exam', 'clarify', 'unsupported') else 'unavailable'
				return {'status': status, 'classes': []}, context
		table = await access.read()
		dates = None if action in (*WEEK, 'week') else REVIEWED.get(table.term)
		result = answer(resolve(table), action, now, dates)
		if result['status'] == 'unverified':
			result['public_questions'] = {lang: public_question(table.term, lang == 'ko') for lang in ('en', 'ko')}
		return result, action

	digest = sha256(command.model_dump_json().encode()).digest()
	receipt = await sessions.execute(
		owner,
		proof,
		str(command.message_id),
		digest,
		lookup,
		replaces=str(command.replaces) if command.replaces else None,
	)
	return response({**receipt, 'expires_in': int(sessions.check(owner, proof).deadline - sessions.clock())})


async def records(request: Request, owner: str, proof: str, command: Command | EclassCommand | LibraryCommand):
	state = request.app.state
	sessions: Sessions = state.private_sessions
	flow = sessions.check(owner, proof).records
	if not isinstance(flow, CARDS[type(command)]):
		raise Conflict

	def lookup_public(message_id: str, question: str):
		runs = getattr(state, 'runs', None)
		return runs.store.record_guidance(owner, message_id, question) if runs else ''

	def talk(message_id: str, text: str) -> Talk | None:
		"""What the student said in the chat before they opened this card. Their name stays out of it."""
		runs = getattr(state, 'runs', None)
		try:
			known = runs.store.said_before(owner, message_id) if runs else None
		except NotFound:
			known = None
		if not known:
			return None
		facts = runs.store.profile(owner).facts()
		return Talk(
			said=tuple(map(withhold, known['said'])),
			meaning=withhold(known['meaning']) if text == known['task'] else '',
			profile={name: facts[name] for name in PROFILE if name in facts},
		)

	async def advance(access: Lookup):
		access.current()
		if isinstance(flow, Eclass):
			return await flow.advance(command, state.private_interpreter), None
		if isinstance(flow, Library):
			return await flow.advance(command), None
		result = await flow.advance(command, state.private_interpreter, state.portal_factory, lookup_public, talk)
		return result, None

	digest = sha256(command.model_dump_json().encode()).digest()
	try:
		receipt = await sessions.execute(owner, proof, str(command.message_id), digest, advance)
		# Recheck after model work and on transport retries, including closure of the university window.
		await flow.check()
		connection = sessions.check(owner, proof)
		if receipt['result']['step'] != str(flow.step):
			raise Conflict
		return response({**receipt, 'expires_in': max(0, int(connection.deadline - sessions.clock()))})
	except (Expired, Unavailable):
		# A delayed request from one tab must never close its replacement.
		if getattr(sessions.active.get(owner), 'records', None) is flow:
			sessions.clear(owner)
		raise


def response(data: dict, status: int = 200):
	return JSONResponse(data, status_code=status, headers=HEADERS)


async def handle(request: Request, owner: str):
	"""Reject untrusted origins and avoid echoing inputs in exceptions or validation errors."""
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
		command = REQUEST.validate_json(body)
		if isinstance(command, Start):
			connection = sessions.start(owner, command.source)
		elif isinstance(command, StartRecords):
			connection = sessions.start(owner, 'records')
			factory = request.app.state.portal_factory
			live = getattr(factory, 'live', False) is True
			connection.records = Records(command.language, live=live, demo=factory is not None and not live)
		elif isinstance(command, StartEclass):
			connection = sessions.start(owner, 'records')
			connection.records = Eclass(command.language, request.app.state.eclass_factory)
		elif isinstance(command, StartLibrary):
			connection = sessions.start(owner, 'records')
			connection.records = Library(command.language, request.app.state.library_factory, tab=command.first)
		elif isinstance(command, Command | EclassCommand | LibraryCommand):
			return await records(request, owner, proof, command)
		elif isinstance(command, EclassNotes):
			flow = sessions.check(owner, proof).records
			if not isinstance(flow, Eclass):
				raise Conflict
			notes = await flow.notes()
			sessions.check(owner, proof)
			return response(notes)
		elif isinstance(command, CheckLogin):
			flow = sessions.check(owner, proof).records
			if not flow:
				raise Conflict
			flow.request_recheck(command.step)
			return response({'status': 'checking'})
		elif isinstance(command, Confirm):
			connection = sessions.confirm(owner, proof, command.manual)
		elif isinstance(command, Ask):
			return await ask(sessions, owner, proof, command, request.app.state.private_interpreter)
		else:
			connection = sessions.check(owner, proof)
			if command.op == 'progress':
				# Observe only the current phase. Do not touch the browser, issue a
				# command, refresh the lease, or reveal any report content here.
				if not connection.records:
					raise Conflict
				return response({'progress': connection.records.current_progress()})
			if command.op == 'disconnect':
				sessions.clear(owner)
				return response({'status': 'closed'})
			if connection.records:
				try:
					await connection.records.check()
				except Expired:
					if sessions.active.get(owner) is connection:
						sessions.clear(owner)
					raise
				sessions.check(owner, proof)
		return response(
			{
				'status': 'ready' if connection.reader or connection.records else 'waiting',
				**(
					{'step': str(connection.records.step)}
					if isinstance(command, StartRecords | StartEclass | StartLibrary)
					else {}
				),
				**({'proof': connection.proof} if not isinstance(command, Status) else {}),
				'source': connection.source,
				'expires_in': max(0, int(connection.deadline - sessions.clock())),
				# Whether the hour is up then. Any other end moves on when the student does something.
				'last': connection.deadline >= connection.started + MAX_SECONDS,
			}
		)
	except ValueError:
		return response({'error': 'input'}, 400)
	except Conflict:
		return response({'error': 'conflict'}, 409)
	except PortalFailure as exc:
		return response({'error': exc.code}, 503 if exc.code == 'browser_error' else 401)
	except Expired:
		return response({'error': 'expired'}, 401)
	except Busy:
		return response({'error': 'busy'}, 429)
	except Unavailable:
		return response({'error': 'unavailable'}, 503)
