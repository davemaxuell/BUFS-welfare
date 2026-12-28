"""Carry the agent's assessments with its next action, before that action produces any reads."""

from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from pydantic_ai.messages import ModelMessage, ModelResponse, ToolCallPart
from pydantic_ai.models import ModelRequestParameters
from pydantic_ai.tools import ToolDefinition

from research_memory import Note, PositiveID, ResearchBatch, ResearchMemory, Verdict


class CheckUpdate(BaseModel):
	model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

	check_id: PositiveID
	read_id: PositiveID
	coverage: Verdict
	content: str = Field(
		min_length=1,
		max_length=240,
		description="For supported, a standalone fact safe to show in the student's language. Otherwise a short gap.",
	)


# Keep the same declarations across turns so the provider can reuse the prompt prefix.
RESEARCH_TOOLS = frozenset({'python', 'search_public', 'read_image', 'bufs_sources'})
UPDATES = {
	'type': 'array',
	'items': CheckUpdate.model_json_schema(),
	'maxItems': 10,
	'description': 'Changed checks from earlier reads. One short fact or gap per exact read. [] if unchanged or already sent in this batch.',
}


def with_updates(tool: ToolDefinition) -> ToolDefinition:
	if tool.name not in RESEARCH_TOOLS:
		return tool
	schema = tool.parameters_json_schema
	return replace(
		tool,
		parameters_json_schema={
			**schema,
			'properties': {'check_updates': UPDATES, **schema['properties']},
			'required': ['check_updates', *schema.get('required', [])],
		},
	)


class ResearchUpdates:
	"""The provider sees the original signed calls. The browser receives only its own tool arguments."""

	def __init__(self, memory: ResearchMemory, save: Callable[[ResearchBatch], None]):
		self.memory = memory
		self.save = save
		self.originals: dict[tuple[datetime, str], ToolCallPart] = {}
		self.rejected = False

	def prepare(self, params: ModelRequestParameters) -> ModelRequestParameters:
		return replace(params, function_tools=[with_updates(t) for t in params.function_tools])

	def restore(self, message: ModelMessage) -> ModelMessage:
		if not self.originals or not isinstance(message, ModelResponse):
			return message
		parts = list(message.parts)
		changed = False
		for i, part in enumerate(parts):
			if isinstance(part, ToolCallPart):
				original = self.originals.get((message.timestamp, part.tool_call_id))
				if original is not None:
					parts[i] = original
					changed = True
		return replace(message, parts=parts) if changed else message

	def accept(self, reply: ModelResponse, *, delivery_only: bool, read_count: int | None = None) -> ModelResponse:
		self.rejected = False
		parts = list(reply.parts)
		notes: list[Note] = []
		# Tool results from this batch don't exist yet. A guessed future ID cannot become evidence.
		for i, part in enumerate(reply.parts):
			if not isinstance(part, ToolCallPart) or part.tool_name not in RESEARCH_TOOLS:
				continue
			args = part.args_as_dict().copy()
			if 'check_updates' not in args:
				continue
			updates = args.pop('check_updates')
			self.originals[reply.timestamp, part.tool_call_id] = part
			parts[i] = replace(part, args=args)
			if delivery_only:
				continue
			if not isinstance(updates, list) or len(updates) > UPDATES['maxItems']:
				self.rejected = True
				continue
			for raw in updates:
				try:
					update = CheckUpdate.model_validate(raw)
				except ValidationError:
					self.rejected = True
					continue
				if (
					update.check_id > len(self.memory.checks)
					or (read_count is not None and update.read_id > read_count)
					or not self.memory.usable(update.read_id)
				):
					self.rejected = True
					continue
				notes.append(Note(kind='finding', **update.model_dump()))
		if notes:
			ids = self.memory.record(notes, self.save)['ids']
			self.memory.public_facts.update(i for i, note in zip(ids, notes, strict=True) if note.coverage == 'supported')
		return replace(reply, parts=parts)
