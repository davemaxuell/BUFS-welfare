"""What the e-Class card sends."""

from starlette.responses import JSONResponse

from app.core.sessions.api import Call, open_card, response, turn
from app.core.sessions.connections import Conflict

from .flow import Eclass, EclassCommand, EclassNotes, StartEclass


async def start(call: Call, command: StartEclass) -> JSONResponse:
	return open_card(call, Eclass(command.language, call.state.eclass_factory))


async def advance(call: Call, command: EclassCommand) -> JSONResponse:
	return await turn(call, command, Eclass, lambda flow: flow.advance(command, call.state.private_interpreter))


async def notes(call: Call, command: EclassNotes) -> JSONResponse:
	flow = call.session().records
	if not isinstance(flow, Eclass):
		raise Conflict
	found = await flow.notes()
	call.session()
	return response(found)


COMMANDS = {StartEclass: start, EclassCommand: advance, EclassNotes: notes}
