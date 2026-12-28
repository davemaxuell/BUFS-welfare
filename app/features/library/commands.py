"""What the library card sends."""

from starlette.responses import JSONResponse

from app.core.sessions.api import Call, open_card, turn

from .flow import Library, LibraryCommand, StartLibrary


async def start(call: Call, command: StartLibrary) -> JSONResponse:
	return open_card(call, Library(command.language, call.state.library_factory, tab=command.first))


async def advance(call: Call, command: LibraryCommand) -> JSONResponse:
	return await turn(call, command, Library, lambda flow: flow.advance(command))


COMMANDS = {StartLibrary: start, LibraryCommand: advance}
