"""What the timetable card sends: choose a source, confirm it, ask."""

from hashlib import sha256
from typing import Annotated, Literal, get_args

from pydantic import UUID4, StringConstraints, model_validator
from starlette.responses import JSONResponse

from app.core.clock import seoul_now
from app.core.sessions.api import Call, described, response
from app.core.sessions.connections import Conflict, Expired, Lookup
from app.core.sessions.wire import Input

from .access import Manual, Source, authorize_local
from .answers import WEEK, Action, answer
from .calendars import REVIEWED, public_question
from .demo import DEMO_NOW
from .language import Interpreter
from .timetable import Timetable, resolve


class Start(Input):
	op: Literal['start']
	source: Source


class Confirm(Input):
	op: Literal['confirm']
	manual: Manual | None = None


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


async def start(call: Call, command: Start) -> JSONResponse:
	connection = call.sessions.start(call.browser, command.source)
	return described(call, connection, proof=connection.proof)


async def confirm(call: Call, command: Confirm) -> JSONResponse:
	connection = call.sessions.confirm(call.browser, call.proof, lambda source: authorize_local(source, command.manual))
	return described(call, connection, proof=connection.proof)


async def read_table(access: Lookup) -> Timetable:
	reader = access.current().reader
	if reader is None:
		raise Expired
	table = await reader.read_timetable()
	access.current()
	return table


async def ask(call: Call, command: Ask) -> JSONResponse:
	interpreter: Interpreter | None = call.state.private_interpreter

	async def lookup(access: Lookup):
		session = access.current()
		if session.records is not None:
			raise Conflict
		context = session.context
		# A slow first inference must not move "next" past the start of a class.
		now = seoul_now() if session.source == 'manual' else DEMO_NOW
		action = command.action
		if command.text:
			call.state.spending.begin(call.owner)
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
		table = await read_table(access)
		dates = None if action in (*WEEK, 'week') else REVIEWED.get(table.term)
		result = answer(resolve(table), action, now, dates)
		if result['status'] == 'unverified':
			result['public_questions'] = {lang: public_question(table.term, lang == 'ko') for lang in ('en', 'ko')}
		return result, action

	digest = sha256(command.model_dump_json().encode()).digest()
	receipt = await call.sessions.execute(
		call.browser,
		call.proof,
		str(command.message_id),
		digest,
		lookup,
		replaces=str(command.replaces) if command.replaces else None,
	)
	return response({**receipt, 'expires_in': int(call.session().deadline - call.sessions.clock())})


COMMANDS = {Start: start, Confirm: confirm, Ask: ask}
