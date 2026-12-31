"""One case can have several student messages. Each message gets its own run and independent review."""

from typing import Annotated, Literal, Self

from pydantic import (
	AwareDatetime,
	BaseModel,
	ConfigDict,
	Field,
	HttpUrl,
	JsonValue,
	StrictBool,
	StringConstraints,
	model_validator,
)

from app.research.agents.goals import Goal, GoalFailure, Reason
from app.research.memory.notes import Coverage, Note, PositiveID, SearchAttempt, SourceRead, Verdict

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
StudentText = Annotated[Text, Field(max_length=4000)]
Count = Annotated[int, Field(strict=True, ge=0)]
Amount = Annotated[float, Field(strict=True, ge=0, allow_inf_nan=False)]


class _Record(BaseModel):
	model_config = ConfigDict(extra='forbid', frozen=True, allow_inf_nan=False)


class EvaluationCase(_Record):
	"""Only the current student's text is submitted to chat. The rest describes the test."""

	schema_version: Literal[1] = 1
	id: Text
	language: Text
	category: Text
	difficulty: Text
	messages: tuple[StudentText, ...] = Field(min_length=1)
	evaluation_intent: Text

	def student_message(self, turn: int) -> str:
		"""Use the chat service's own conversation history, never a scripted assistant reply."""
		if type(turn) is not int or not 1 <= turn <= len(self.messages):
			raise ValueError(f'{self.id} has student turns 1 through {len(self.messages)}.')
		return self.messages[turn - 1]


class _Tokens(_Record):
	input: Count | None = None
	output: Count | None = None
	cache_read: Count | None = None


class _Usage(_Tokens):
	requests: Count
	cost_usd: Amount


class _Evidence(_Record):
	"""The server may replace an invalid assessment's basis with an issue."""

	check_id: PositiveID
	verdict: Verdict
	read_ids: tuple[PositiveID, ...]
	basis: Text | None = None
	issue: Text | None = None
	replacement_reason: Text | None = None


class _Result(_Record):
	"""The service's terminal event. Missing usage on an interrupted job stays unknown."""

	type: Literal['done', 'error', 'stopped', 'interrupted', 'superseded']
	status: Text | None = None
	message: str | None = None
	answer: str | None = None
	success: StrictBool | None = None
	completion: Literal['complete', 'partial', 'clarify'] | None = None
	check_states: tuple[Coverage, ...] | None = None
	evidence: tuple[_Evidence, ...] | None = None
	steps: Count | None = None
	seconds: Amount | None = None
	queue_seconds: Amount | None = None
	tokens: _Tokens | None = None
	vision_tokens: _Tokens | None = None
	model_usage: dict[Text, _Usage] | None = None
	cost_usd: Amount | None = None
	goal_failures: tuple[GoalFailure, ...] | None = Field(default=None, max_length=2)
	usage_incomplete: StrictBool | None = None
	limit_reason: Literal['time', 'tokens', 'cost', 'usage_unknown', 'steps'] | None = None
	scope_checked: StrictBool | None = None
	decision: Literal['answer', 'answer_part', 'greeting', 'refuse'] | None = None
	reason: Reason | None = None
	dropped: tuple[Reason, ...] | None = None
	offer: Text | None = None
	portal_only: StrictBool | None = None
	wish: Text | None = None
	clarification: dict[str, JsonValue] | None = None
	sources: tuple[dict[str, JsonValue], ...] | None = None
	application: dict[str, JsonValue] | None = None

	@model_validator(mode='after')
	def terminal_state(self) -> Self:
		if self.type == 'done':
			if self.status is None or self.answer is None:
				raise ValueError('A finished run needs its status and answer field.')
			if self.status != 'completed' and self.success:
				raise ValueError('Only a completed run can report success.')
			if self.status == 'completed' and not self.answer.strip():
				raise ValueError('A completed reply cannot be blank.')
		elif self.completion is not None or self.success or self.answer:
			raise ValueError('An unfinished run cannot report a completed reply.')
		if self.completion is not None:
			if self.status != 'completed' or self.success != (self.completion == 'complete'):
				raise ValueError('Completion must agree with the service status and success flag.')
		return self


class _SavedNote(Note):
	id: PositiveID


class _Event(_Record):
	turn: Count
	search: PositiveID | None = None
	read: PositiveID | None = None

	@model_validator(mode='after')
	def one_operation(self) -> Self:
		if (self.search is None) == (self.read is None):
			raise ValueError('Each timeline event identifies one search or one read.')
		return self


class EvaluationRun(_Record):
	"""One student turn. Keep the field names used by evaluate_search and the research inspector."""

	schema_version: Literal[1] = 1
	run_id: Text
	build: Text
	case: Text
	turn: PositiveID = 1
	conversation_id: Text | None = None
	message_id: Text | None = None
	started_at: AwareDatetime | None = None
	question: StudentText
	model: Text
	step_limit: PositiveID = Field(le=100)
	timeout_seconds: PositiveID
	prompts: dict[str, str] | None = None
	focused: StrictBool = False
	thorough: StrictBool = False
	variant: Text | None = None
	simulated_empty_queries: tuple[Text, ...] = ()
	goal: Goal | None = None
	actions_by_turn: tuple[tuple[Text, ...], ...] = ()
	timeline: tuple[_Event, ...] = ()
	searches: tuple[SearchAttempt, ...] = ()
	reads: tuple[SourceRead, ...] = ()
	notes: tuple[_SavedNote, ...] = ()
	summary: dict[str, JsonValue] | None = None
	progress: tuple[dict[str, JsonValue], ...] = ()
	checks_with_findings: tuple[PositiveID, ...] = ()
	result: _Result

	def check_case(self, case: EvaluationCase) -> None:
		"""Catch results accidentally attributed to another question or follow-up."""
		if self.case != case.id or self.question != case.student_message(self.turn):
			raise ValueError(f'Run {self.run_id} does not match {case.id} turn {self.turn}.')

	@model_validator(mode='after')
	def check_trace(self) -> Self:
		if self.turn > 1 and self.conversation_id is None:
			raise ValueError('A follow-up needs a conversation ID.')
		# ResearchMemory looks up each record by its one-based position within this run.
		for records in (self.reads, self.searches, self.notes):
			if any(item.id != i for i, item in enumerate(records, 1)):
				raise ValueError('Read, search and note IDs must each start at 1 and be consecutive.')
		for event in self.timeline:
			if (event.read or 0) > len(self.reads) or (event.search or 0) > len(self.searches):
				raise ValueError('Timeline references an unknown read or search.')
		for note in self.notes:
			if note.read_id is not None and note.read_id > len(self.reads):
				raise ValueError('Note references an unknown read.')
			if note.lead_id is not None and (note.lead_id >= note.id or self.notes[note.lead_id - 1].kind != 'lead'):
				raise ValueError('Note must refer to an earlier lead.')
		evidence = self.result.evidence or ()
		for row in evidence:
			if any(i > len(self.reads) for i in row.read_ids):
				raise ValueError('Evidence references an unknown read.')
		if self.goal:
			size = len(self.goal.checks)
			for item in (*self.reads, *self.searches, *self.notes, *evidence):
				if item.check_id is not None and item.check_id > size:
					raise ValueError('Trace references an unknown goal check.')
			if self.result.check_states is not None and len(self.result.check_states) != size:
				raise ValueError('Expected one state per goal check.')
		return self


ReviewOutcome = Literal['pass', 'fail', 'review']


class EvaluationReview(_Record):
	"""Judge the student reply and optionally verify the exact source reads behind it."""

	schema_version: Literal[1] = 1
	run_id: Text
	outcome: ReviewOutcome
	evidence_outcome: ReviewOutcome | None = None
	note: Text
	sources: tuple[HttpUrl, ...] = ()
	reviewer: Text | None = None
	reviewed_at: AwareDatetime | None = None

	@model_validator(mode='after')
	def public_sources(self) -> Self:
		if any(url.username or url.password for url in self.sources):
			raise ValueError('Use public source URLs without credentials.')
		return self
