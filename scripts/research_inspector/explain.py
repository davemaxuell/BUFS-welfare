"""Why the run ended where it did, from recorded facts only. Pure: one sentence table, ordered rules.

Each rule reads a Trace (built without reasons) and yields Reasons. A rule whose input the source did not record
yields nothing, and the page shows that part as "not recorded". Wording states what was recorded, never intent.
`derived` marks a sentence that follows from a documented server rule instead of one stored field.
"""

from collections.abc import Callable, Iterable, Sequence

from .inspection import Check, Evidence, Read, Reason, Tone, Trace, key

# code -> (tone, derived, sentence template). The only list of reason codes; the page renders `text` and `refs`.
REASONS: dict[str, tuple[Tone, bool, str]] = {
	'queued': ('neutral', False, 'Waiting for the browser. No research has started.'),
	'running': ('neutral', False, 'Still running: {lines} step-log lines and {records} research records so far.'),
	'finished': ('neutral', False, 'The agent finished and delivered an answer after {steps}.'),
	'steps_spent': ('neutral', False, 'The run used {steps}.'),
	'step_limit': ('critical', False, 'The browser agent stopped at its step limit after {steps}.'),
	'timed_out': ('critical', False, 'The browser agent timed out after {steps}.'),
	'time_limit': ('warning', False, 'The active time budget ended research after {steps}.'),
	'token_limit': ('warning', False, 'The token budget ended research after {steps}.'),
	'cost_limit': ('warning', False, 'The estimated spending budget ended research after {steps}.'),
	'usage_unknown': ('warning', False, 'Research stopped because a request had no verifiable usage receipt.'),
	'agent_error': ('critical', False, 'The run failed: {message}'),
	'stopped_by_user': ('warning', False, 'Someone pressed Stop{after}.'),
	'interrupted': ('warning', False, 'A server restart interrupted the run{after}.'),
	'superseded': ('warning', False, 'A follow-up replaced this run before it finished{after}.'),
	'scope_reply': ('neutral', False, 'The scope check answered with a fixed reply. No research ran.'),
	'clarify': ('warning', True, 'Check {checks} needs input only the student can give, so the reply asks for it.'),
	'partial_open': ('warning', True, 'Check {checks} still open at the end, so the answer is partial.'),
	'partial_self_reported': (
		'warning',
		True,
		'Every check is settled but the agent reported success=false, so the answer is partial.',
	),
	'partial_recorded': (
		'warning',
		False,
		"The run is recorded as partial. This source did not record each check's final state.",
	),
	'complete': ('good', True, 'Every check ended supported{by}, so the answer is complete.'),
	'complete_recorded': ('good', False, "The run is recorded as complete. This source did not record each check's final state."),
	'answer_replaced': (
		'warning',
		True,
		'The server rejected the assessment of check {checks}, so it replaced the answer with the supported bases.',
	),
	'evidence_issue': ('critical', False, 'Check {check}: the server rejected the assessment ({issue}).'),
	'agent_assessment': ('neutral', False, 'Check {check}: the agent assessed it as {verdict}, citing {reads}.'),
	'cited_no_read': ('critical', True, 'Check {check} was marked supported without citing any read.'),
	'cited_unusable_read': ('critical', True, 'Check {check} cites read {read}, which is unusable: {why}.'),
	'disputed_by_note': (
		'warning',
		True,
		'Check {check}: note {note} marked {url} as {coverage}, and the assessment cites that source.',
	),
	'never_searched': ('warning', False, 'Check {check} has no search and no read.'),
	'searches_missed': ('warning', False, 'All {count} searches for check {check} came back {outcomes}.'),
	'results_unread': ('warning', True, 'Check {check}: {searches} returned {hits}, and no read for the check follows {them}.'),
	'reads_unusable': ('warning', True, 'Every read for check {check} is unusable ({why}).'),
	'no_finding': ('warning', False, 'Check {check} has no saved finding.'),
	'lead_open': ('neutral', False, 'Lead note {note} on check {check} was never followed up.'),
	'reopened': ('warning', True, 'Check {check} was supported, then note {note} reopened it ({issue}).'),
	'retried_after_miss': (
		'neutral',
		False,
		'Check {check}: searches {misses} came back {outcomes}, and the agent searched again (search {last}).',
	),
	'exact_repeat': ('warning', False, 'Search {search} repeats search {first} exactly.'),
	'searched_after_supported': (
		'warning',
		True,
		'Check {check}: searches {searches} ran after note {note} supported it, the first {delay} s later.',
	),
	'log_warning': ('warning', False, 'The step log holds {count} warning(s). First: {first}'),
	'score': ('neutral', False, 'Evaluator: {verdict}.{failed}'),
	'score_missing': ('critical', False, 'Expected values missing from the answer: {values}.'),
	'score_incorrect': ('critical', False, 'Values the evaluator marked incorrect: {values}.'),
	'score_distractor': ('warning', False, 'The answer mentions competing values: {values}.'),
	'score_unread': ('warning', False, 'Pages the evaluator expected to be read: {values}.'),
	'reviewer': ('neutral', False, 'Reviewer: {verdict}{note}'),
}
ISSUES = {
	'unknown_check': 'it named a check that does not exist',
	'missing_or_duplicate_check': 'the check was missing or assessed twice',
	'unknown_read': 'it cited a read that does not exist',
	'unverified_source': 'it was marked supported without a usable read',
	'disputed_source': 'a cited source was still marked mismatch or conflict for this check',
	'changed_source': 'the citations dropped earlier evidence without explaining what replaced it',
}
MISSES = ('empty', 'irrelevant', 'blocked', 'error')
LIMIT_CODES = {
	'time': 'time_limit',
	'tokens': 'token_limit',
	'cost': 'cost_limit',
	'steps': 'step_limit',
	'usage_unknown': 'usage_unknown',
}
SCORE_TONES: dict[str, Tone] = {'pass': 'good', 'review': 'warning', 'fail': 'critical'}
Rule = Callable[[Trace], Iterable[Reason]]


def reason(code: str, refs: Iterable[str], *, tone: Tone | None = None, **facts: object) -> Reason:
	default, derived, template = REASONS[code]
	refs = tuple(dict.fromkeys(refs))
	assert refs, f'{code} needs at least one ref'
	return Reason(code, tone or default, template.format(**facts), refs, derived)


def numbers(ids: Sequence[object]) -> str:
	items = [str(i) for i in ids]
	return ', '.join(items[:-1]) + ' and ' + items[-1] if len(items) > 1 else ''.join(items)


def steps_phrase(trace: Trace) -> str:
	used, limit = trace.usage.steps_used, trace.usage.max_steps
	if used is not None and limit is not None:
		return f'{used} steps (limit {limit})'
	return f'{used} steps' if used is not None else 'an unrecorded number of steps'


def after(trace: Trace) -> str:
	seconds = trace.usage.seconds
	return f' after {seconds} s' if seconds is not None else ''


def stop_cause(trace: Trace) -> Iterable[Reason]:
	"""Exactly one reason, from the phase and the agent's own status. Ref: result."""
	out = trace.outcome
	ref = ['result']
	steps = steps_phrase(trace)
	match out.phase:
		case 'queued':
			yield reason('queued', ref)
		case 'running':
			lines = len(trace.steps or ())
			records = sum(len(items or ()) for items in (trace.searches, trace.reads, trace.notes))
			yield reason('running', ref, lines=lines, records=records)
		case 'error':
			yield reason('agent_error', ref, message=out.message or 'no message was recorded')
		case 'interrupted':
			yield reason('interrupted', ref, after=after(trace))
		case 'stopped':
			yield reason('stopped_by_user', ref, after=after(trace))
		case 'superseded':
			yield reason('superseded', ref, after=after(trace))
		case _:
			if out.limit_reason and out.limit_reason in LIMIT_CODES:
				yield reason(LIMIT_CODES[out.limit_reason], ref, steps=steps)
			elif out.scope_reply:
				yield reason('scope_reply', ref)
			elif out.agent_status == 'max_steps':
				yield reason('step_limit', ref, steps=steps)
			elif out.agent_status == 'timeout':
				yield reason('timed_out', ref, steps=steps)
			elif out.agent_status == 'error':
				yield reason('agent_error', ref, message=out.message or 'the browser agent reported an error')
			elif out.agent_status == 'completed':
				yield reason('finished', ref, steps=steps)
			elif trace.usage.steps_used is not None and trace.usage.max_steps is not None:
				yield reason('steps_spent', ref, steps=steps)


def completion_cause(trace: Trace) -> Iterable[Reason]:
	"""Replays ResearchAnswer.delivery's precedence on the recorded final states: clarify, then partial, then complete.

	It explains the recorded completion and never recomputes it. A source with no completion yields nothing.
	"""
	completion = trace.outcome.completion
	if completion is None or trace.outcome.scope_reply:
		return
	checks = trace.checks or ()
	known = bool(checks) and all(c.state is not None for c in checks)
	if completion == 'clarify' and known:
		asking = [c for c in checks if c.state == 'needs_input']
		if asking:
			yield reason('clarify', [key('check', c.id) for c in asking], checks=numbers([c.id for c in asking]))
	elif completion == 'partial':
		if trace.outcome.limit_reason:
			return  # The recorded budget stop already explains this delivery, even with no goal yet.
		if not known:
			yield reason('partial_recorded', ['result'])
		elif open_ := [c for c in checks if c.state == 'open']:
			yield reason('partial_open', [key('check', c.id) for c in open_], checks=numbers([c.id for c in open_]))
		else:
			yield reason('partial_self_reported', ['result'])
	elif completion == 'complete':
		if not known:
			yield reason('complete_recorded', ['result'])
		elif all(c.state == 'supported' for c in checks):
			usable = trace.reads is not None and all(
				c.evidence is not None and c.evidence.read_ids and all(_usable(trace, i) for i in c.evidence.read_ids)
				for c in checks
			)
			yield reason('complete', [key('check', c.id) for c in checks], by=' by usable reads' if usable else '')
	if trace.answer_replaced:
		bad = [row for row in trace.evidence or () if row.issue]
		yield reason('answer_replaced', [key('evidence', r.check_id) for r in bad], checks=numbers([r.check_id for r in bad]))


def _usable(trace: Trace, read_id: int) -> bool:
	read = next((r for r in trace.reads or () if r.id == read_id), None)
	return bool(read and read.usable)


def _why(read: Read) -> str:
	if read.usable is None:
		return 'not checked against the current model'
	return read.unusable_because or 'usable'


def open_check_causes(trace: Trace) -> Iterable[Reason]:
	"""For each check that did not end supported, every recorded fact that bears on it."""
	for check in trace.checks or ():
		if check.state in ('supported', 'needs_input'):
			continue
		yield from _evidence_causes(trace, check)
		yield from _search_causes(trace, check)
		if check.reads and all(_usable_or_none(trace, i) is False for i in check.reads):
			reads = [r for r in trace.reads or () if r.id in check.reads]
			why = ', '.join(dict.fromkeys(_why(r) for r in reads))
			yield reason('reads_unusable', [key('read', r.id) for r in reads], check=check.id, why=why)
		if check.has_finding is False:
			yield reason('no_finding', [key('check', check.id)], check=check.id)
		for note_id in check.open_leads or ():
			yield reason('lead_open', [key('note', note_id)], check=check.id, note=note_id)
		yield from _reopened(check)


def _usable_or_none(trace: Trace, read_id: int) -> bool | None:
	read = next((r for r in trace.reads or () if r.id == read_id), None)
	return read.usable if read else None


def _evidence_causes(trace: Trace, check: Check) -> Iterable[Reason]:
	row = check.evidence
	if row is None:
		return
	evidence_ref = key('evidence', row.check_id)
	if row.issue is None:
		cited = f'read {numbers(row.read_ids)}' if len(row.read_ids) == 1 else f'reads {numbers(row.read_ids)}'
		cited = cited if row.read_ids else 'no read'
		yield reason(
			'agent_assessment',
			[evidence_ref, *(key('read', i) for i in row.read_ids if _exists(trace, i))],
			check=check.id,
			verdict=row.verdict,
			reads=cited,
		)
		return
	yield reason('evidence_issue', [evidence_ref], check=check.id, issue=ISSUES.get(row.issue, row.issue))
	if row.issue == 'unverified_source':
		if not row.read_ids:
			yield reason('cited_no_read', [evidence_ref, key('check', check.id)], check=check.id)
		for read_id in row.read_ids:
			read = next((r for r in trace.reads or () if r.id == read_id), None)
			if read and read.usable is False:
				yield reason(
					'cited_unusable_read', [evidence_ref, key('read', read_id)], check=check.id, read=read_id, why=_why(read)
				)
	elif row.issue == 'disputed_source':
		yield from _disputing_notes(trace, check, row)


def _exists(trace: Trace, read_id: int) -> bool:
	return any(r.id == read_id for r in trace.reads or ())


def _disputing_notes(trace: Trace, check: Check, row: Evidence) -> Iterable[Reason]:
	# One small repeat of evidence.review's match, only to point at the notes behind a recorded disputed_source.
	# It never produces a verdict; the issue itself is the server's.
	cited = {_bare(r.source_url): r.id for r in trace.reads or () if r.id in row.read_ids and r.source_url}
	for note in trace.notes or ():
		if (
			note.check_id == check.id
			and note.coverage in ('mismatch', 'conflict')
			and note.source_url
			and _bare(note.source_url) in cited
		):
			refs = [key('evidence', row.check_id), key('note', note.id), key('read', cited[_bare(note.source_url)])]
			yield reason(
				'disputed_by_note', refs, check=check.id, note=note.id, url=_bare(note.source_url), coverage=note.coverage
			)


def _bare(url: str) -> str:
	return url.partition('#')[0]


def _search_causes(trace: Trace, check: Check) -> Iterable[Reason]:
	if check.searches is None or check.reads is None:
		return
	if not check.searches and not check.reads:
		yield reason('never_searched', [key('check', check.id)], check=check.id)
		return
	mine = [s for s in trace.searches or () if s.id in check.searches]
	if mine and all(s.outcome in MISSES for s in mine):
		outcomes = numbers(list(dict.fromkeys(s.outcome for s in mine)))
		yield reason('searches_missed', [key('search', s.id) for s in mine], count=len(mine), check=check.id, outcomes=outcomes)
	times = {p.key: p.at for p in trace.chronology.placed}
	hits = [s for s in mine if s.outcome == 'results' and s.hit_count and _unread(check, s.id, times)]
	if hits:
		counts = [s.hit_count for s in hits]
		if len(hits) == 1:
			phrase = f'{counts[0]} hit' + ('' if counts[0] == 1 else 's')
		elif len(set(counts)) == 1:
			phrase = f'{counts[0]} hit' + ('' if counts[0] == 1 else 's') + ' each'
		else:
			phrase = f'hits {numbers(counts)}'
		refs = [key('search', s.id) for s in hits] + [key('check', check.id)]
		yield reason(
			'results_unread',
			refs,
			check=check.id,
			searches=f'search {hits[0].id}' if len(hits) == 1 else f'searches {numbers([s.id for s in hits])}',
			hits=phrase,
			them='it' if len(hits) == 1 else 'them',
		)


def _unread(check: Check, search_id: int, times: dict[str, float]) -> bool:
	"""No read for the check at or after the search. Unknown order is not evidence, so it says nothing."""
	if not check.reads:
		return True
	stamps = [times.get(key('read', r)) for r in check.reads]
	mine = times.get(key('search', search_id))
	return mine is not None and all(stamp is not None and stamp < mine for stamp in stamps)


def _reopened(check: Check) -> Iterable[Reason]:
	previous = None
	for change in check.history or ():
		if previous == 'supported' and change.state == 'open' and change.issue:
			yield reason(
				'reopened',
				[key('note', change.note_id), key('check', check.id)],
				check=check.id,
				note=change.note_id,
				issue=change.issue,
			)
		previous = change.state


def search_behaviour(trace: Trace) -> Iterable[Reason]:
	"""Retries after a miss, exact repeats, and (live runs only, where both share a clock) searches after support."""
	searches = trace.searches or ()
	for check in trace.checks or ():
		mine = [s for s in searches if s.check_id == check.id]
		missed = [s for s in mine[:-1] if s.outcome in MISSES]
		if missed:
			outcomes = numbers(list(dict.fromkeys(s.outcome for s in missed)))
			refs = [key('search', s.id) for s in missed] + [key('search', mine[-1].id)]
			yield reason(
				'retried_after_miss',
				refs,
				check=check.id,
				misses=numbers([s.id for s in missed]),
				outcomes=outcomes,
				last=mine[-1].id,
			)
	seen: dict[tuple, int] = {}
	for s in searches:
		signature = (s.query, s.source, s.page)
		if signature in seen:
			yield reason(
				'exact_repeat', [key('search', s.id), key('search', seen[signature])], search=s.id, first=seen[signature]
			)
		else:
			seen[signature] = s.id
	if trace.chronology.clock != 'seconds':
		return
	times = {p.key: p.at for p in trace.chronology.placed}
	for check in trace.checks or ():
		first = next((c for c in check.history or () if c.state == 'supported'), None)
		if first is None:
			continue
		stamp = times.get(key('note', first.note_id))
		if stamp is None:
			continue
		late = [s for s in searches if s.check_id == check.id and times.get(key('search', s.id), stamp) > stamp]
		if late:
			delay = round(times[key('search', late[0].id)] - stamp, 1)
			refs = [key('search', s.id) for s in late] + [key('note', first.note_id)]
			yield reason(
				'searched_after_supported',
				refs,
				check=check.id,
				searches=numbers([s.id for s in late]),
				note=first.note_id,
				delay=delay,
			)


def log_warnings(trace: Trace) -> Iterable[Reason]:
	warnings = [line for line in trace.steps or () if line.kind == 'warning']
	if warnings:
		first = warnings[0].text if len(warnings[0].text) <= 140 else warnings[0].text[:137] + '...'
		yield reason('log_warning', [key('step', w.seq) for w in warnings], count=len(warnings), first=first)


def evaluator_verdict(trace: Trace) -> Iterable[Reason]:
	"""The score and the hand review, copied from the file."""
	score = trace.score
	if score is None:
		return
	if score.outcome is not None:
		verdict = score.outcome
	elif score.passed is not None:
		verdict = 'pass' if score.passed else 'fail'
	else:
		verdict = None
	if verdict is not None:
		failed = [k for k, ok in (score.criteria or {}).items() if not ok]
		text = f' Failed criteria: {", ".join(failed)}.' if failed else ''
		yield reason('score', ['score'], tone=SCORE_TONES.get(verdict, 'neutral'), verdict=verdict, failed=text)
	for code, name in (
		('score_missing', 'missing'),
		('score_incorrect', 'incorrect'),
		('score_distractor', 'distractors'),
		('score_unread', 'unread'),
	):
		if score.lists.get(name):
			yield reason(code, ['score'], values=', '.join(score.lists[name]))
	if score.review is not None:
		verdict = {True: 'marked correct', False: 'marked not correct', None: 'no verdict'}[score.review.correct]
		yield reason('reviewer', ['score'], verdict=verdict, note=f': {score.review.note}' if score.review.note else '.')


RULES: tuple[Rule, ...] = (stop_cause, completion_cause, open_check_causes, search_behaviour, log_warnings, evaluator_verdict)


def explain(trace: Trace) -> tuple[Reason, ...]:
	return tuple(r for rule in RULES for r in rule(trace))
