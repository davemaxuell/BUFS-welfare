"""What the student records card sends, and what it may know from the chat."""

from starlette.responses import JSONResponse

from app.core.sessions.api import Call, open_card, turn
from app.features.student_portal.container.view import withhold

from .reasoning import Talk
from .workflow import Command, Records, StartRecords

# What a record or a form can depend on. Interests and the student's own note stay with the chat.
PROFILE = ('department', 'entry_year', 'year_of_study', 'student_group', 'nationality')


async def start(call: Call, command: StartRecords) -> JSONResponse:
	factory = call.state.portal_factory
	live = getattr(factory, 'live', False) is True
	return open_card(call, Records(command.language, live=live, demo=factory is not None and not live))


async def advance(call: Call, command: Command) -> JSONResponse:
	state, owner = call.state, call.owner

	def lookup_public(message_id: str, question: str):
		runs = getattr(state, 'runs', None)
		return runs.store.record_guidance(owner, message_id, question) if runs else ''

	def talk(message_id: str, text: str) -> Talk | None:
		"""What the student said in the chat before they opened this card. Their name stays out of it."""
		runs = getattr(state, 'runs', None)
		known = runs.store.said_before(owner, message_id) if runs else None
		if not known:
			return None
		facts = state.profiles.get(owner).facts()
		return Talk(
			said=tuple(map(withhold, known['said'])),
			meaning=withhold(known['meaning']) if text == known['task'] else '',
			profile={name: facts[name] for name in PROFILE if name in facts},
		)

	async def step(flow: Records) -> dict:
		# Only these ask something new. Every other action goes on with what the student asked before.
		if command.action in ('plan', 'leave'):
			state.spending.begin(owner)
		return await flow.advance(command, state.private_interpreter, state.portal_factory, lookup_public, talk)

	return await turn(call, command, Records, step)


COMMANDS = {StartRecords: start, Command: advance}
