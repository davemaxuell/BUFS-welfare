"""The inspector's one data model. Every source (a live conversation, four saved-file formats) becomes a Bundle of Traces.

Pure: no I/O, no network. The production rules for read usability and check-state replay are imported from
app.research.memory.notes, never copied. Nothing here imports app.core.ai.model, which loads the Gemini key into the environment.

A collection a source did not record is None. A collection the source recorded and found empty is ().
"""

import json
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, fields, is_dataclass
from typing import Any, Literal

from pydantic import ValidationError

from app.research.memory.notes import Note as StoredNote
from app.research.memory.notes import ResearchMemory, SourceRead

Format = Literal['live', 'search_eval', 'recovery_eval', 'research_report', 'search_baseline']
Clock = Literal['seconds', 'turn', 'none']
Tone = Literal['good', 'warning', 'critical', 'neutral']
Phase = Literal['queued', 'running', 'done', 'error', 'interrupted', 'stopped', 'superseded', 'recorded']
Number = int | float

PHASES = ('queued', 'running', 'done', 'error', 'interrupted', 'stopped', 'superseded')
UNTIMED = 'this file did not record when each record happened'
KIND_ORDER = {'search': 0, 'read': 1, 'note': 2}
# Lines the browser_use logger writes at warning level. One table, so the page and the reasons agree.
WARNING_MARKERS = (
	'Delivered as it is on the last request',
	'no answer within',
	'retrying once',
	'compacting',
	'asking again',
	'rejected the forced delivery',
	'could not read',
)
SCORE_LISTS = ('missing', 'distractors', 'incorrect', 'unread')
SCORE_SKIPPED = {'case', 'variant', 'outcome', 'passed', 'checks', 'review', 'tokens', *SCORE_LISTS}
TOTALS = ('runs', 'passed', 'review', 'failed', 'tokens', 'seconds', 'estimated_usd')
META = (
	'date_kst',
	'started_kst',
	'model',
	'environment',
	'limits',
	'stopping_trial_instruction',
	'scope_check',
	'model_judge',
	'focused',
	'run_id',
	'build',
	'schema_version',
)


class UnsupportedFile(ValueError):
	"""Raised at the boundary with what was seen, so the page can say what it did not recognize."""


def key(kind: str, number: int) -> str:
	return f'{kind}:{number}'


@dataclass(frozen=True)
class Link:
	to: str
	rel: str


@dataclass(frozen=True)
class Goal:
	objective: str
	checks: tuple[str, ...]
	constraints: tuple[str, ...]
	unknowns: tuple[str, ...]
	plan: tuple[str, ...]
	optional_context: tuple[str, ...] = ()


@dataclass(frozen=True)
class Search:
	id: int
	check_id: int | None
	origin: str | None
	query: str | None
	source: str | None
	page: int | None
	outcome: str | None
	hit_count: int | None
	observation: str | None
	recorded_at: float | None


@dataclass(frozen=True)
class Read:
	id: int
	check_id: int | None
	kind: str | None
	outcome: str | None
	source_url: str | None
	title: str | None
	detail: str | None
	limitation: str | None
	usable: bool | None  # SourceRead.usable; None when the record does not validate against today's model
	unusable_because: str | None
	recorded_at: float | None


@dataclass(frozen=True)
class Note:
	id: int
	check_id: int | None
	kind: str | None
	content: str | None
	source_url: str | None
	title: str | None
	location: str | None
	lead_id: int | None
	closed_by: int | None  # derived: the first later note whose lead_id is this lead
	coverage: str | None
	read_id: int | None
	recorded_at: float | None


@dataclass(frozen=True)
class StepLine:
	"""One browser_use log line. `text` is always the raw line; the parsed fields are conveniences."""

	seq: int
	kind: Literal['task', 'step', 'status', 'warning', 'other']
	text: str
	agent_step: int | None
	error: str | None  # text after the first ' -> '; ambiguous when the cell's own first line has one


@dataclass(frozen=True)
class ModelTurn:
	turn: int
	actions: tuple[str, ...]


@dataclass(frozen=True)
class Evidence:
	"""The server-reviewed row. A row with an issue lost its basis on the server."""

	check_id: int
	verdict: str | None
	read_ids: tuple[int, ...]
	basis: str | None
	issue: str | None
	replacement_reason: str | None = None


@dataclass(frozen=True)
class StateChange:
	"""One check's state after replaying notes 1..note_id through today's ResearchMemory.progress()."""

	note_id: int
	state: str
	issue: str | None


@dataclass(frozen=True)
class Check:
	id: int
	text: str | None
	state: str | None  # recorded final: result.check_states, else the progress row
	issue: str | None  # the progress row's issue; the evidence row carries the server's issue
	evidence: Evidence | None
	history: tuple[StateChange, ...] | None  # replayed with the current rules, not recorded by the run
	searches: tuple[int, ...] | None
	reads: tuple[int, ...] | None
	notes: tuple[int, ...] | None
	has_finding: bool | None
	open_leads: tuple[int, ...] | None


@dataclass(frozen=True)
class Outcome:
	phase: Phase
	agent_status: str | None
	completion: str | None
	success: bool | None
	scope_reply: bool
	message: str | None
	limit_reason: str | None = None


@dataclass(frozen=True)
class Tokens:
	input: int | None  # includes cache_read
	cache_read: int | None
	output: int | None


@dataclass(frozen=True)
class Usage:
	tokens: Tokens | None
	vision: Tokens | None  # already inside tokens
	cost_usd: float | None  # as the source recorded it
	seconds: float | None
	queue_seconds: float | None
	steps_used: int | None
	max_steps: int | None
	timeout_seconds: float | None


@dataclass(frozen=True)
class Review:
	correct: bool | None
	note: str | None


@dataclass(frozen=True)
class Score:
	"""The recovery evaluator's Score plus the hand review, copied and never recomputed."""

	outcome: str | None
	passed: bool | None
	criteria: Mapping[str, bool] | None
	lists: Mapping[str, tuple[str, ...]]
	diagnostics: Mapping[str, Any]
	review: Review | None
	variant: str | None


@dataclass(frozen=True)
class Placed:
	key: str
	at: Number


@dataclass(frozen=True)
class Group:
	kind: str
	why: str
	keys: tuple[str, ...]


@dataclass(frozen=True)
class Chronology:
	"""`clock` says what `at` means: seconds since the run started, a research-model turn, or none (nothing was timed)."""

	clock: Clock
	placed: tuple[Placed, ...]
	unplaced: tuple[Group, ...]


@dataclass(frozen=True)
class Reason:
	code: str
	tone: Tone
	text: str
	refs: tuple[str, ...]
	derived: bool  # follows from a documented server rule, not from one stored field


@dataclass(frozen=True)
class Trace:
	key: str  # 'live:<run_id>' or '<file key>#<run index>'
	format: Format
	label: str
	question: str | None
	goal: Goal | None
	outcome: Outcome
	usage: Usage
	answer: str | None
	answer_replaced: bool
	checks: tuple[Check, ...] | None
	evidence: tuple[Evidence, ...] | None
	searches: tuple[Search, ...] | None
	reads: tuple[Read, ...] | None
	notes: tuple[Note, ...] | None
	steps: tuple[StepLine, ...] | None
	turns: tuple[ModelTurn, ...] | None
	chronology: Chronology
	links: Mapping[str, tuple[Link, ...]]
	reasons: tuple[Reason, ...]
	score: Score | None
	raw: Mapping[str, Any]


@dataclass(frozen=True)
class Bundle:
	source: str
	format: Format
	title: str
	meta: Mapping[str, str]
	recorded_totals: Mapping[str, Any] | None
	traces: tuple[Trace, ...]


def to_json(value: Any) -> Any:
	if is_dataclass(value) and not isinstance(value, type):
		return {f.name: to_json(getattr(value, f.name)) for f in fields(value)}
	if isinstance(value, Mapping):
		return {str(k): to_json(v) for k, v in value.items()}
	if isinstance(value, (tuple, list)):
		return [to_json(v) for v in value]
	return value


def selectable_keys(trace: Trace) -> set[str]:
	"""Every key a Reason or Link may point at. The page selects exactly these."""
	found = {'result'}
	if trace.score is not None:
		found.add('score')
	for kind, items in (('check', trace.checks), ('search', trace.searches), ('read', trace.reads), ('note', trace.notes)):
		found.update(key(kind, item.id) for item in items or ())
	found.update(key('evidence', row.check_id) for row in trace.evidence or ())
	found.update(key('step', line.seq) for line in trace.steps or ())
	found.update(key('turn', turn.turn) for turn in trace.turns or ())
	return found


def load_file(raw: bytes, name: str) -> Bundle:
	"""Parse JSON, detect the saved format by its keys, convert every run. Raises UnsupportedFile."""
	try:
		data = json.loads(raw)
	except ValueError as error:
		raise UnsupportedFile(f'{name} is not valid JSON: {error}') from error
	if not isinstance(data, dict):
		raise UnsupportedFile(f'{name} holds a JSON {type(data).__name__}, not an object.')
	format = detect(data)
	if format is None:
		raise UnsupportedFile(f'{name} has no format the inspector reads. Top-level keys: {", ".join(sorted(data)) or "none"}.')
	return {'recovery_eval': _recovery, 'research_report': _report, 'search_baseline': _baseline, 'search_eval': _search_eval}[
		format
	](data, name)


def sniff(raw: bytes) -> Format | None:
	"""The format of a saved file's bytes, or None when they are not a JSON object of a format the inspector reads."""
	try:
		data = json.loads(raw)
	except ValueError:
		return None
	return detect(data) if isinstance(data, dict) else None


def detect(data: Mapping) -> Format | None:
	"""The saved format a parsed JSON object has, by its keys, or None. load_file and the file catalog share this."""
	runs = data.get('runs')
	first = runs[0] if isinstance(runs, list) and runs and isinstance(runs[0], dict) else {}
	summary = data.get('summary')
	if isinstance(runs, list) and isinstance(summary, dict) and isinstance(summary.get('cases'), list):
		return 'recovery_eval'
	if 'requested_tools_by_turn' in first:
		return 'research_report'
	if 'attempts' in first:
		return 'search_baseline'
	if 'actions_by_turn' in data and 'question' in data:
		return 'search_eval'
	return None


def _search_eval(data: Mapping, name: str) -> Bundle:
	trace = _file_trace(data, name, 0, 'search_eval', score=None)
	return Bundle(name, 'search_eval', trace.label, _meta(data), None, (trace,))


def _recovery(data: Mapping, name: str) -> Bundle:
	runs, cases = data['runs'], data['summary']['cases']
	if len(runs) != len(cases):
		raise UnsupportedFile(f'{name} lists {len(runs)} runs but {len(cases)} scored cases.')
	traces = tuple(
		_file_trace(run, name, i, 'recovery_eval', score=_score(case, run)) for i, (run, case) in enumerate(zip(runs, cases))
	)
	totals = {k: v for k, v in data['summary'].items() if k in TOTALS}
	return Bundle(name, 'recovery_eval', name, _meta(data), totals, traces)


def _report(data: Mapping, name: str) -> Bundle:
	traces = tuple(_report_trace(run, data, name, i) for i, run in enumerate(data['runs']))
	totals = {'runs': len(traces), **{k: data[k] for k in ('tokens', 'estimated_usd') if k in data}}
	return Bundle(name, 'research_report', name, _meta(data), totals, traces)


def _baseline(data: Mapping, name: str) -> Bundle:
	traces = tuple(_baseline_trace(run, name, i) for i, run in enumerate(data['runs']))
	return Bundle(name, 'search_baseline', name, _meta(data), None, traces)


def _meta(data: Mapping) -> dict[str, str]:
	return {k: v if isinstance(v, str) else json.dumps(v, ensure_ascii=False) for k, v in data.items() if k in META}


def _score(case: Mapping, run: Mapping) -> Score:
	review = run.get('review')
	checks = case.get('checks')
	return Score(
		outcome=case.get('outcome'),
		passed=case.get('passed'),
		criteria={k: bool(v) for k, v in checks.items()} if isinstance(checks, Mapping) else None,
		lists={k: tuple(str(x) for x in case[k]) for k in SCORE_LISTS if isinstance(case.get(k), list)},
		diagnostics={k: v for k, v in case.items() if k not in SCORE_SKIPPED and not isinstance(v, (dict, list))},
		review=Review(review.get('correct'), review.get('note')) if isinstance(review, Mapping) else None,
		variant=case.get('variant'),
	)


def _tokens(value: Any) -> Tokens | None:
	if not isinstance(value, Mapping):
		return None
	return Tokens(value.get('input'), value.get('cache_read'), value.get('output'))


def _goal(value: Any) -> Goal | None:
	if not isinstance(value, Mapping):
		return None
	return Goal(
		objective=value.get('objective', ''),
		checks=tuple(value.get('checks', ())),
		constraints=tuple(value.get('constraints', ())),
		unknowns=tuple(value.get('unknowns', ())),
		plan=tuple(value.get('plan', ())),
		optional_context=tuple(value.get('optional_context', ())),
	)


def _file_trace(run: Mapping, name: str, index: int, format: Format, *, score: Score | None) -> Trace:
	result = run.get('result')
	if not isinstance(result, Mapping):
		result = {}
	goal = _goal(run.get('goal'))
	timeline = run.get('timeline')
	when: dict[str, dict[int, Number]] = {'search': {}, 'read': {}, 'note': {}}
	for event in timeline or ():
		for kind in ('search', 'read'):
			if kind in event:
				when[kind].setdefault(event[kind], event['turn'])
	label = run.get('case', name)
	if variant := run.get('variant'):
		label = f'{label} / {variant}'
	if timeline is not None:
		why = {
			'search': 'the timeline did not list these',
			'read': 'the timeline did not list these',
			'note': 'notes are saved without a turn',
		}
	else:
		why = dict.fromkeys(KIND_ORDER, UNTIMED)
	return _trace(
		key=f'{name}#{index}',
		format=format,
		label=label,
		question=run.get('question'),
		goal=goal,
		outcome=Outcome(
			'recorded',
			result.get('status'),
			result.get('completion'),
			result.get('success'),
			False,
			result.get('message'),
			result.get('limit_reason'),
		),
		usage=Usage(
			_tokens(result.get('tokens')),
			_tokens(result.get('vision_tokens')),
			result.get('cost_usd'),
			result.get('seconds'),
			result.get('queue_seconds'),
			result.get('steps'),
			run.get('step_limit'),
			run.get('timeout_seconds'),
		),
		answer=result.get('answer'),
		evidence=result.get('evidence'),
		final_states=result.get('check_states'),
		progress=run.get('progress'),
		check_texts=goal.checks if goal else None,
		searches=run.get('searches'),
		reads=run.get('reads'),
		notes=run.get('notes'),
		summary=run.get('summary'),
		steps=None,
		turns=run.get('actions_by_turn'),
		clock='turn' if 'actions_by_turn' in run else 'none',
		when=when,
		why=why,
		score=score,
		raw=run,
	)


def _report_trace(run: Mapping, data: Mapping, name: str, index: int) -> Trace:
	label = f'{run.get("case", name)} / {run["version"]}' if run.get('version') else run.get('case', name)
	checks = run.get('checks')
	return _trace(
		key=f'{name}#{index}',
		format='research_report',
		label=label,
		question=run.get('question'),
		goal=None,
		outcome=Outcome('recorded', run.get('status'), None, run.get('agent_success'), False, None),
		usage=Usage(
			_tokens(run.get('tokens')),
			_tokens(run.get('vision_tokens_included')),
			run.get('estimated_usd'),
			run.get('elapsed_seconds'),
			None,
			run.get('reported_steps'),
			run.get('step_limit'),
			run.get('browser_timeout_seconds'),
		),
		answer=None,
		evidence=None,
		final_states=None,
		progress=None,
		check_texts=tuple(checks) if isinstance(checks, list) else None,
		searches=run.get('searches'),
		reads=run.get('reads'),
		notes=None,
		summary=run.get('summary'),
		steps=None,
		turns=run.get('requested_tools_by_turn'),
		clock='turn' if 'requested_tools_by_turn' in run else 'none',
		when={'search': {}, 'read': {}, 'note': {}},
		why=dict.fromkeys(('search', 'read', 'note'), UNTIMED),
		score=None,
		raw=run,
	)


def _baseline_trace(run: Mapping, name: str, index: int) -> Trace:
	checks = run.get('checks')
	review = run.get('review')
	return _trace(
		key=f'{name}#{index}',
		format='search_baseline',
		label=f'{run.get("case", name)} / focused' if run.get('focused') else run.get('case', name),
		question=run.get('question'),
		goal=None,
		outcome=Outcome('recorded', None, review if review in ('complete', 'partial', 'clarify') else None, None, False, None),
		usage=Usage(
			_tokens(run.get('tokens')), None, run.get('estimated_usd'), None, None, run.get('steps'), run.get('step_limit'), None
		),
		answer=None,
		evidence=None,
		final_states=None,
		progress=None,
		check_texts=(None,) * checks if isinstance(checks, int) else None,
		searches=run.get('attempts'),
		reads=None,
		notes=None,
		summary=_baseline_summary(run),
		steps=None,
		turns=None,
		clock='none',
		when={'search': {}, 'read': {}, 'note': {}},
		why={'search': 'this report keeps each search but not when it ran'},
		score=None,
		raw=run,
	)


def _baseline_summary(run: Mapping) -> dict | None:
	count = run.get('checks')
	if not isinstance(count, int):
		return None
	return {'without_findings': [i for i in range(1, count + 1) if i not in run.get('checks_with_findings', ())]}


def load_live(conversation: Mapping, research: Mapping[str, Mapping]) -> Bundle:
	"""conversation = GET /api/messages/{id}; research = run_id -> GET /api/runs/{run_id}/research.

	A turn without a research payload (or one the server has not recorded anything for) still becomes a trace.
	"""
	turns = conversation.get('turns')
	if not isinstance(turns, list):
		raise UnsupportedFile('The conversation has no turns list.')
	traces = tuple(_live_trace(turn, research.get(turn.get('run_id'))) for turn in turns)
	first = turns[0].get('task') if turns else None
	title = (first or conversation.get('conversation_id') or 'conversation')[:120]
	return Bundle(f'live:{conversation.get("conversation_id")}', 'live', title, {}, None, traces)


def _live_trace(turn: Mapping, research: Mapping | None) -> Trace:
	result = turn.get('result') if isinstance(turn.get('result'), Mapping) else None
	status = result.get('type') if result else turn.get('status')
	if status not in PHASES:
		raise UnsupportedFile(f'Turn {turn.get("run_id")} has the status {status!r}, which the inspector does not know.')
	result = result or {}
	goal_raw = turn.get('goal') or (research or {}).get('goal')
	goal = _goal(goal_raw)
	started, created = turn.get('started_at'), turn.get('created_at')
	research = research or {}
	records = {'search': research.get('searches'), 'read': research.get('reads'), 'note': research.get('notes')}
	stamps = [r['recorded_at'] for items in records.values() for r in items or () if 'recorded_at' in r]
	origin = started if started is not None else min(stamps, default=None)
	when = {
		kind: {r['id']: round(r['recorded_at'] - origin, 3) for r in items or () if 'recorded_at' in r and origin is not None}
		for kind, items in records.items()
	}
	why = {'step': 'step lines have sequence numbers and no times'}
	if started is None and stamps:
		why['clock'] = 'this turn has no start time, so seconds count from its first record'
	steps = turn.get('steps')
	meter = research.get('usage') or turn.get('usage') or {}
	steps_used = result.get('steps', research.get('steps_used', meter.get('steps')))
	scope_reply = (
		status == 'done'
		and steps_used == 0
		and goal is None
		and result.get('status') == 'completed'
		and not result.get('limit_reason')
	)
	return _trace(
		key=f'live:{turn.get("run_id")}',
		format='live',
		label=str(turn.get('task', ''))[:80],
		question=turn.get('task'),
		goal=goal,
		outcome=Outcome(
			status,
			result.get('status') if status == 'done' else None,
			result.get('completion') or research.get('completion'),
			result.get('success'),
			scope_reply,
			result.get('message'),
			result.get('limit_reason'),
		),
		usage=Usage(
			_tokens(result.get('tokens', meter.get('tokens'))),
			_tokens(result.get('vision_tokens')),
			result.get('cost_usd', meter.get('cost_usd')),
			result.get('seconds', meter.get('seconds')),
			round(started - created, 3) if started is not None and created is not None else result.get('queue_seconds'),
			steps_used,
			research.get('max_steps', meter.get('max_steps')),
			meter.get('limits', {}).get('max_seconds'),
		),
		answer=result.get('answer') if 'answer' in result else None,
		evidence=research.get('evidence'),
		final_states=result.get('check_states'),
		progress=research.get('progress'),
		check_texts=goal.checks if goal else None,
		searches=records['search'],
		reads=records['read'],
		notes=records['note'],
		summary=research if 'without_findings' in research else None,
		steps=steps,
		turns=None,
		clock='seconds',
		when=when,
		why=why,
		score=None,
		raw={'turn': turn, 'research': research or None},
	)


def parse_step(seq: int, text: str) -> StepLine:
	if text.startswith('Task: '):
		return StepLine(seq, 'task', text, None, None)
	if match := re.match(r'step (\d+): ', text):
		head, _, error = text.partition(' -> ')
		return StepLine(seq, 'step', text, int(match.group(1)), error or None)
	if re.match(r'(completed|error|timeout|max_steps) in \d+ steps, \d+s$', text):
		return StepLine(seq, 'status', text, None, None)
	if any(marker in text for marker in WARNING_MARKERS):
		return StepLine(seq, 'warning', text, None, None)
	return StepLine(seq, 'other', text, None, None)


def _check_ids(items: Sequence[Any], what: str) -> None:
	for position, item in enumerate(items, 1):
		if not isinstance(item, Mapping) or item.get('id') != position:
			found = item.get('id') if isinstance(item, Mapping) else item
			raise UnsupportedFile(f'The {what} list must have ids equal to positions; entry {position} has id {found!r}.')


def _trace(
	*,
	key: str,
	format: Format,
	label: str,
	question: str | None,
	goal: Goal | None,
	outcome: Outcome,
	usage: Usage,
	answer: str | None,
	evidence: Sequence[Mapping] | None,
	final_states: Sequence[str] | None,
	progress: Sequence[Mapping] | None,
	check_texts: Sequence[str | None] | None,
	searches: Sequence[Mapping] | None,
	reads: Sequence[Mapping] | None,
	notes: Sequence[Mapping] | None,
	summary: Mapping | None,
	steps: Sequence[str] | None,
	turns: Sequence[Sequence[str]] | None,
	clock: Clock,
	when: Mapping[str, Mapping[int, Number]],
	why: Mapping[str, str],
	score: Score | None,
	raw: Mapping[str, Any],
) -> Trace:
	"""The one constructor every adapter calls."""
	from . import explain  # explain imports this module's types

	for items, what in ((searches, 'search'), (reads, 'read'), (notes, 'note')):
		if items is not None:
			_check_ids(items, what)
	stored_reads = _validated(reads, SourceRead)
	stored_notes = _validated(notes, StoredNote)
	read_rows = (
		tuple(_read(r, stored_reads[i] if stored_reads else None) for i, r in enumerate(reads, 0)) if reads is not None else None
	)
	closers: dict[int, int] = {}
	for n in notes or ():
		if isinstance(n.get('lead_id'), int):
			closers.setdefault(n['lead_id'], n['id'])
	note_rows = tuple(_note(n, closers) for n in notes) if notes is not None else None
	search_rows = tuple(_search(s) for s in searches) if searches is not None else None
	evidence_rows = tuple(_evidence(e) for e in evidence) if evidence else None
	history = _history(goal, stored_notes, stored_reads)
	checks = _checks(
		goal.checks if goal else check_texts,
		final_states,
		progress,
		evidence_rows,
		history,
		search_rows,
		read_rows,
		note_rows,
		stored_notes,
		summary,
	)
	step_rows = tuple(parse_step(i, text) for i, text in enumerate(steps, 1)) if steps is not None else None
	turn_rows = tuple(ModelTurn(i, tuple(actions)) for i, actions in enumerate(turns, 1)) if turns is not None else None
	chronology = _chronology(clock, when, why, search_rows, read_rows, note_rows, step_rows)
	links = _links(checks, search_rows, read_rows, note_rows, evidence_rows, chronology, turn_rows)
	trace = Trace(
		key=key,
		format=format,
		label=label,
		question=question,
		goal=goal,
		outcome=outcome,
		usage=usage,
		answer=answer,
		answer_replaced=bool(evidence_rows) and any(row.issue for row in evidence_rows),
		checks=checks,
		evidence=evidence_rows,
		searches=search_rows,
		reads=read_rows,
		notes=note_rows,
		steps=step_rows,
		turns=turn_rows,
		chronology=chronology,
		links=links,
		reasons=(),
		score=score,
		raw=raw,
	)
	return Trace(**{**{f.name: getattr(trace, f.name) for f in fields(trace)}, 'reasons': explain.explain(trace)})


def _validated(records: Sequence[Mapping] | None, model: type) -> list | None:
	"""Today's model for each record, or None when any record no longer validates."""
	if records is None:
		return None
	drop = {'recorded_at', 'id'} if model is StoredNote else {'recorded_at'}
	try:
		return [model.model_validate({k: v for k, v in r.items() if k not in drop}) for r in records]
	except ValidationError:
		return None


def _search(record: Mapping) -> Search:
	return Search(
		record['id'],
		record.get('check_id'),
		record.get('origin'),
		record.get('query'),
		record.get('source'),
		record.get('page'),
		record.get('outcome'),
		record.get('hit_count'),
		record.get('observation'),
		record.get('recorded_at'),
	)


def _read(record: Mapping, validated: SourceRead | None) -> Read:
	usable = validated.usable if validated else None
	because = None
	if usable is False:
		if record.get('outcome') in ('failed', 'empty'):
			because = record['outcome']
		elif record.get('limitation'):
			because = record['limitation']
		else:
			because = 'no URL'
	return Read(
		record['id'],
		record.get('check_id'),
		record.get('kind'),
		record.get('outcome'),
		record.get('source_url'),
		record.get('title'),
		record.get('detail'),
		record.get('limitation'),
		usable,
		because,
		record.get('recorded_at'),
	)


def _note(record: Mapping, closers: Mapping[int, int]) -> Note:
	return Note(
		record['id'],
		record.get('check_id'),
		record.get('kind'),
		record.get('content'),
		record.get('source_url'),
		record.get('title'),
		record.get('location'),
		record.get('lead_id'),
		closers.get(record['id']),
		record.get('coverage'),
		record.get('read_id'),
		record.get('recorded_at'),
	)


def _evidence(record: Mapping) -> Evidence:
	return Evidence(
		record['check_id'],
		record.get('verdict'),
		tuple(record.get('read_ids', ())),
		record.get('basis'),
		record.get('issue'),
		record.get('replacement_reason'),
	)


def _history(goal: Goal | None, notes: list | None, reads: list | None) -> dict[int, tuple[StateChange, ...]] | None:
	"""Replay the notes one at a time through the production ResearchMemory. Labelled 'replayed with the current rules'."""
	if goal is None or notes is None or reads is None:
		return None
	memory = ResearchMemory(goal.checks)
	memory.reads = reads
	last = {i: ('open', None) for i in range(1, len(goal.checks) + 1)}
	changes: dict[int, list[StateChange]] = {i: [] for i in last}
	try:
		for k in range(1, len(notes) + 1):
			memory.notes = notes[:k]
			for row in memory.progress():
				now = (row['state'], row.get('issue'))
				if now != last[row['id']]:
					last[row['id']] = now
					changes[row['id']].append(StateChange(k, *now))
	except IndexError:
		return None
	return {i: tuple(items) for i, items in changes.items()}


def _checks(
	texts: Sequence[str | None] | None,
	final_states: Sequence[str] | None,
	progress: Sequence[Mapping] | None,
	evidence: tuple[Evidence, ...] | None,
	history: Mapping[int, tuple[StateChange, ...]] | None,
	searches: tuple[Search, ...] | None,
	reads: tuple[Read, ...] | None,
	notes: tuple[Note, ...] | None,
	stored_notes: list | None,
	summary: Mapping | None,
) -> tuple[Check, ...] | None:
	if texts is None:
		return None
	by_row = {row.get('id'): row for row in progress or ()}
	by_evidence = {row.check_id: row for row in evidence or ()}
	if stored_notes is not None:
		# Older exports can carry just the check count. Keep their slots when replaying lead IDs.
		open_leads = ResearchMemory([text or '' for text in texts], stored_notes).summary()['open_leads']
	else:
		open_leads = summary.get('open_leads') if summary else None
	without = summary.get('without_findings') if summary else None
	rows = []
	for i, text in enumerate(texts, 1):
		row = by_row.get(i, {})
		state = final_states[i - 1] if final_states and len(final_states) == len(texts) else row.get('state')
		mine = [n for n in notes or () if n.check_id == i]
		if notes is not None:
			has_finding = any(n.kind == 'finding' for n in mine)
		else:
			has_finding = (i not in without) if without is not None else None
		rows.append(
			Check(
				id=i,
				text=text,
				state=state,
				issue=row.get('issue'),
				evidence=by_evidence.get(i),
				history=history.get(i) if history is not None else None,
				searches=tuple(s.id for s in searches if s.check_id == i) if searches is not None else None,
				reads=tuple(r.id for r in reads if r.check_id == i) if reads is not None else None,
				notes=tuple(n.id for n in mine) if notes is not None else None,
				has_finding=has_finding,
				open_leads=tuple(n.id for n in mine if n.id in open_leads)
				if open_leads is not None and notes is not None
				else None,
			)
		)
	return tuple(rows)


def _chronology(
	clock: Clock,
	when: Mapping[str, Mapping[int, Number]],
	why: Mapping[str, str],
	searches: tuple[Search, ...] | None,
	reads: tuple[Read, ...] | None,
	notes: tuple[Note, ...] | None,
	steps: tuple[StepLine, ...] | None,
) -> Chronology:
	placed: list[tuple[Number, str, int]] = []
	unplaced: dict[str, list[str]] = {}
	for kind, items in (('search', searches), ('read', reads), ('note', notes)):
		for item in items or ():
			if item.id in when.get(kind, {}):
				placed.append((when[kind][item.id], kind, item.id))
			else:
				unplaced.setdefault(kind, []).append(key(kind, item.id))
	if steps:
		unplaced['step'] = [key('step', s.seq) for s in steps]
	placed.sort(key=lambda p: (p[0], KIND_ORDER[p[1]], p[2]))
	groups = tuple(Group(kind, why.get(kind, ''), tuple(keys)) for kind, keys in unplaced.items())
	return Chronology(clock, tuple(Placed(key(kind, i), at) for at, kind, i in placed), groups)


def _links(
	checks: tuple[Check, ...] | None,
	searches: tuple[Search, ...] | None,
	reads: tuple[Read, ...] | None,
	notes: tuple[Note, ...] | None,
	evidence: tuple[Evidence, ...] | None,
	chronology: Chronology,
	turns: tuple[ModelTurn, ...] | None,
) -> dict[str, tuple[Link, ...]]:
	"""Each relation is stored twice, once from each end, so the page can highlight in both directions."""
	found: dict[str, list[Link]] = {}

	def both(source: str, rel: str, target: str, reverse: str) -> None:
		found.setdefault(source, []).append(Link(target, rel))
		found.setdefault(target, []).append(Link(source, reverse))

	known = {c.id for c in checks or ()}
	read_ids = {r.id for r in reads or ()}
	for kind, items in (('search', searches), ('read', reads), ('note', notes)):
		for item in items or ():
			if item.check_id in known:
				both(key(kind, item.id), 'about', key('check', item.check_id), 'has')
	for row in evidence or ():
		if row.check_id in known:
			both(key('evidence', row.check_id), 'about', key('check', row.check_id), 'has')
		for read_id in dict.fromkeys(row.read_ids):
			if read_id in read_ids:
				both(key('evidence', row.check_id), 'cites', key('read', read_id), 'cited_by')
	lead_ids = {n.id for n in notes or ()}
	for note in notes or ():
		if note.read_id in read_ids:
			both(key('note', note.id), 'cites', key('read', note.read_id), 'cited_by')
		if note.lead_id in lead_ids:
			both(key('note', note.id), 'closes', key('note', note.lead_id), 'closed_by')
	if chronology.clock == 'turn' and turns:
		turn_numbers = {t.turn for t in turns}
		for placed in chronology.placed:
			if int(placed.at) in turn_numbers:
				both(placed.key, 'turn_of', key('turn', int(placed.at)), 'in_turn')
	return {k: tuple(v) for k, v in found.items()}


def iter_refs(trace: Trace) -> Iterable[str]:
	"""Every key a link or reason mentions, for tests that check they resolve."""
	for source, links in trace.links.items():
		yield source
		yield from (link.to for link in links)
	for reason in trace.reasons:
		yield from reason.refs
