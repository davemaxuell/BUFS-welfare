"""Offline checks for the research inspector: real saved files, fixtures, the real chat store and server, local Chrome.

No model calls and no network beyond loopback.
"""

import base64
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
import uvicorn
from pydantic_ai.usage import RequestUsage
from starlette.testclient import TestClient

from app import main
from app.core.database import connect
from app.features.chat import conversations
from app.features.chat.conversations import Conversations
from app.features.notices import routes as notices_routes
from app.research import run as research_run
from app.research.agents.goals import Goal
from app.research.agents.progress import ResearchAnswer
from app.research.evidence.checks import CheckAssessment
from app.research.memory.notes import Note, ResearchBatch, ResearchMemory, SearchAttempt, SourceRead
from evaluation.loader import RECORDINGS
from scripts.research_inspector import app as inspector_app
from scripts.research_inspector import inspection
from scripts.research_inspector.inspection import load_file, load_live, selectable_keys, to_json

FIXTURES = sorted((Path(__file__).parent / 'fixtures').glob('*.json'))
LIVE_FIXTURE = Path(__file__).parent / 'fixtures' / 'live' / 'conversation.json'
SAVED = sorted([*RECORDINGS.glob('tmp/*.json'), *RECORDINGS.glob('output/*.json')])
FILES = [pytest.param(p, id=f'{p.parent.name}/{p.name}') for p in [*FIXTURES, *SAVED]]
RECOVERY = RECORDINGS / 'output' / 'recovery-evaluation.json'
REPORT = RECORDINGS / 'output' / 'research-evaluation.json'
URL = 'https://campus.test/shuttle/9'


def load(path: Path):
	return load_file(path.read_bytes(), path.name)


def codes(trace) -> list[str]:
	return [r.code for r in trace.reasons]


def reason_of(trace, code):
	found = [r for r in trace.reasons if r.code == code]
	assert found, f'no {code} in {[(r.code, r.text) for r in trace.reasons]}'
	return found[0]


def assert_consistent(bundle, source):
	for trace in bundle.traces:
		keys = selectable_keys(trace)
		for origin, links in trace.links.items():
			assert origin in keys, f'{trace.key}: link source {origin} is not a record'
			for link in links:
				assert link.to in keys, f'{trace.key}: {origin} links to missing {link.to}'
				assert any(back.to == origin for back in trace.links[link.to]), (
					f'{trace.key}: {origin} -> {link.to} has no reverse'
				)
		for reason in trace.reasons:
			assert reason.refs, f'{trace.key}: {reason.code} cites nothing'
			assert set(reason.refs) <= keys, f'{trace.key}: {reason.code} cites {set(reason.refs) - keys}'
		placed = {p.key for p in trace.chronology.placed} | {k for g in trace.chronology.unplaced for k in g.keys}
		records = {k for k in keys if k.split(':')[0] in ('search', 'read', 'note', 'step')}
		assert placed == records, f'{trace.key}: chronology misses {records ^ placed}'
	assert json.loads(json.dumps(to_json(bundle)))['source'] == source


@pytest.mark.parametrize('path', FILES)
def test_every_file_loads_and_every_reference_resolves(path):
	bundle = load(path)
	data = json.loads(path.read_text(encoding='utf-8'))
	assert len(bundle.traces) == (len(data['runs']) if 'runs' in data else 1), 'one trace per run'
	assert_consistent(bundle, path.name)


def test_live_fixture_loads_and_every_reference_resolves():
	data = json.loads(LIVE_FIXTURE.read_text(encoding='utf-8'))
	bundle = load_live(data['conversation'], data['research'])
	assert [t.outcome.phase for t in bundle.traces] == ['done', 'running']
	assert_consistent(bundle, f'live:{data["conversation"]["conversation_id"]}')


@pytest.mark.parametrize('path', [p for p in [*FIXTURES, *SAVED] if p.name.startswith('recovery') or p.name == 'recovery.json'])
def test_replay_through_the_production_memory_reproduces_the_saved_progress(path):
	"""Our use of ResearchMemory is the evaluator's own: each saved check state and issue comes out of the saved records.
	Only those two fields feed the inspector, so a field added to progress rows later does not break the comparison."""
	for run in json.loads(path.read_text(encoding='utf-8'))['runs']:
		memory = ResearchMemory(
			run['goal']['checks'], [Note.model_validate({k: v for k, v in n.items() if k != 'id'}) for n in run['notes']]
		)
		memory.searches = [SearchAttempt.model_validate(s) for s in run['searches']]
		memory.reads = [SourceRead.model_validate(r) for r in run['reads']]
		replayed = memory.progress(run['result'].get('check_states'))
		assert [(r['state'], r.get('issue')) for r in replayed] == [(r['state'], r.get('issue')) for r in run['progress']], run[
			'case'
		]


@pytest.mark.skipif(not RECOVERY.exists(), reason='saved recovery evaluation absent')
def test_timeline_events_sit_on_turns_whose_tools_can_produce_them():
	"""Measured on every saved recovery run: a search event's turn requested a search tool, a read event's turn ran code
	or a record call, and no event sits on the finish turn."""
	search_tools = {'search_public', 'bufs_sources', 'record_search'}
	read_tools = {'python', 'search_public', 'record_search', 'record_research'}
	checked = 0
	for path in [RECOVERY, *RECORDINGS.glob('tmp/recovery-*.json')]:
		for run in json.loads(path.read_text(encoding='utf-8'))['runs']:
			for event in run['timeline']:
				assert 1 <= event['turn'] <= len(run['actions_by_turn']), f'{path.name} {run["case"]}: {event}'
				tools = set(run['actions_by_turn'][event['turn'] - 1])
				assert 'finish' not in tools, f'{path.name} {run["case"]}: {event} sits on the finish turn'
				assert tools & (search_tools if 'search' in event else read_tools), (
					f'{path.name} {run["case"]}: {event} on {tools}'
				)
				checked += 1
	assert checked >= 122


@pytest.mark.skipif(not RECOVERY.exists(), reason='saved recovery evaluation absent')
def test_recovery_evaluation_shows_ten_runs_and_explains_the_partial_ones():
	bundle = load(RECOVERY)
	assert len(bundle.traces) == 10
	outcomes = [t.score.outcome for t in bundle.traces]
	assert outcomes.count('pass') == 7 and outcomes.count('review') == 3
	assert bundle.recorded_totals['passed'] == 7 and bundle.recorded_totals['review'] == 3
	partial = [t for t in bundle.traces if t.outcome.completion == 'partial']
	assert len(partial) == 2
	for trace in partial:
		cited = reason_of(trace, 'partial_open')
		open_checks = {f'check:{c.id}' for c in trace.checks if c.state == 'open'}
		assert open_checks and set(cited.refs) == open_checks
		assert cited.derived
	retry = next(t for t in bundle.traces if t.label == 'retry / baseline')
	assert retry.chronology.clock == 'turn' and retry.chronology.placed, 'searches and reads sit on model turns'
	assert [g.kind for g in retry.chronology.unplaced] == ['note'], 'notes are saved without a turn'
	assert 'searches_after_all_reads' in retry.score.diagnostics


@pytest.mark.skipif(not REPORT.exists(), reason='saved research report absent')
def test_older_report_shows_raw_numbers_and_says_what_it_did_not_record():
	trace = load(REPORT).traces[0]
	assert (trace.usage.steps_used, trace.usage.max_steps) == (6, 5), 'reported steps above the limit are shown raw'
	assert trace.goal is None and trace.notes is None and trace.answer is None and trace.steps is None
	assert trace.searches and trace.searches[0].origin is None and trace.chronology.clock == 'turn'
	assert [c.text is None for c in trace.checks] == [False] * len(trace.checks), 'check texts come from the report'
	assert 'no_finding' in codes(trace)
	assert all(c.state is None for c in trace.checks)


def test_older_recovery_score_shape_loads_with_unknown_outcome_and_listed_incorrect_values():
	trace = load(Path(__file__).parent / 'fixtures' / 'recovery-old-score.json').traces[0]
	assert trace.score.outcome is None and trace.score.passed is False
	assert trace.score.lists == {'missing': (), 'incorrect': ('ST-14',), 'unread': ()}
	verdict = reason_of(trace, 'score')
	assert 'fail' in verdict.text and 'facts' in verdict.text and verdict.tone == 'critical'
	assert 'ST-14' in reason_of(trace, 'score_incorrect').text


def test_search_baseline_keeps_only_what_it_recorded():
	trace = load(Path(__file__).parent / 'fixtures' / 'search-baseline.json').traces[0]
	assert [c.text for c in trace.checks] == [None, None]
	assert trace.reads is None and trace.notes is None and trace.goal is None
	assert trace.chronology.clock == 'none' and [g.kind for g in trace.chronology.unplaced] == ['search']
	assert trace.outcome.completion == 'partial'
	assert [c.has_finding for c in trace.checks] == [True, False]


def test_a_file_in_an_unknown_format_names_its_keys():
	with pytest.raises(inspection.UnsupportedFile, match='alpha, beta'):
		load_file(b'{"beta": 1, "alpha": 2}', 'odd.json')
	with pytest.raises(inspection.UnsupportedFile, match='not valid JSON'):
		load_file(b'{', 'broken.json')
	with pytest.raises(inspection.UnsupportedFile, match='ids equal to positions'):
		load_file(json.dumps({'question': 'q', 'actions_by_turn': [], 'searches': [{'id': 2}]}).encode(), 'ids.json')


class Chat:
	"""The real conversation store with a clock the test controls, so payloads carry the API's exact shapes."""

	def __init__(self, tmp_path, monkeypatch):
		self.now = 1000.0
		monkeypatch.setattr(conversations, 'time', SimpleNamespace(time=lambda: self.now))
		self.store = Conversations(connect(tmp_path / 'chat.sqlite'))
		self.parent = None
		self.count = 0
		self.last = None

	def ask(self, task='Which room handles the shuttle change?', max_steps=5):
		self.count += 1
		receipt = self.store.submit('owner', f'00000000-0000-4000-8000-{self.count:012d}', self.parent, task, max_steps)
		self.parent = receipt.message_id
		self.last = receipt
		return receipt

	def run(self, receipt, *, goal=None, records=(), steps=(), result=None, wait=2.0, gap=5.0):
		"""Start the run `wait` seconds after it was queued, then save each record `gap` seconds after the previous one."""
		self.now += wait
		self.store.start(receipt.run_id)
		if goal:
			self.store.save_goal(receipt.run_id, json.dumps(goal))
		for n, line in enumerate(steps, 1):
			self.store.step(receipt.run_id, n, line)
		saves = {SourceRead: self.store.save_read, SearchAttempt: self.store.save_search, ResearchBatch: self.store.save_research}
		for record in records:
			self.now += gap
			saves[type(record)](receipt.run_id, record)
		if result is not None:
			self.now += gap
			self.store.finish(receipt.run_id, result)

	def bundle(self):
		snapshot = self.store.snapshot('owner', self.last.message_id)
		research = {t['run_id']: self.store.research('owner', t['run_id']) for t in snapshot['turns']}
		return load_live(snapshot, research)


@pytest.fixture
def chat(tmp_path, monkeypatch):
	return Chat(tmp_path, monkeypatch)


GOAL = {
	'objective': 'Find the shuttle room.',
	'checks': ['Which room?', 'Which notice?'],
	'constraints': [],
	'unknowns': [],
	'plan': ['Search notices'],
}
TOKENS = {'tokens': {'input': 10000, 'cache_read': 2000, 'output': 800}, 'cost_usd': 0.01}


def read(id, check=1, kind='page', outcome='read', url=URL, **extra):
	return SourceRead.model_validate(
		{'id': id, 'check_id': check, 'kind': kind, 'outcome': outcome, 'source_url': url, 'detail': 'html', **extra}
	)


def search(id, check=1, outcome='results', hits=3, query='shuttle', page=1):
	return SearchAttempt(
		id=id, check_id=check, origin='tool', query=query, source='notices', page=page, outcome=outcome, hit_count=hits
	)


def batch(first, *notes):
	return ResearchBatch(first, tuple(Note.model_validate(n) for n in notes))


def finding(check=1, read_id=1, coverage='supported', url=URL, **extra):
	return {
		'check_id': check,
		'kind': 'finding',
		'content': 'A fact.',
		'source_url': url,
		'read_id': read_id,
		'coverage': coverage,
		**extra,
	}


def delivered(goal, reads, notes, assessments, success=True):
	"""The server's own delivery fields, produced by the production ResearchAnswer."""
	memory = ResearchMemory(goal['checks'], [n for b in notes for n in b.notes])
	memory.reads = list(reads)
	fields = ResearchAnswer(answer='Draft answer.', evidence=[CheckAssessment(**a) for a in assessments]).delivery(
		memory, success, 'en'
	)
	return {'type': 'done', 'status': 'completed', 'steps': 3, 'scope_checked': False, **fields, **TOKENS, 'seconds': 40.0}


def assess(check, verdict, read_ids=(), basis='Basis.'):
	return {'check_id': check, 'verdict': verdict, 'read_ids': list(read_ids), 'basis': basis}


def test_step_limit_stop_cause_and_queue_wait(chat):
	receipt = chat.ask(max_steps=5)
	chat.run(
		receipt, goal=GOAL, result={'type': 'done', 'status': 'max_steps', 'steps': 5, 'answer': '', 'success': False, **TOKENS}
	)
	trace = chat.bundle().traces[0]
	assert reason_of(trace, 'step_limit').refs == ('result',) and 'limit 5' in reason_of(trace, 'step_limit').text
	assert trace.usage.queue_seconds == 2.0 and trace.usage.max_steps == 5 and trace.usage.steps_used == 5
	assert trace.outcome.phase == 'done' and trace.outcome.agent_status == 'max_steps'
	assert trace.answer == '' and trace.usage.tokens.cache_read == 2000


@pytest.mark.parametrize(
	('limit', 'code'),
	[
		('time', 'time_limit'),
		('tokens', 'token_limit'),
		('cost', 'cost_limit'),
		('steps', 'step_limit'),
		('usage_unknown', 'usage_unknown'),
	],
)
def test_budget_stops_are_distinct_from_scope_replies_and_ordinary_partial_answers(chat, limit, code):
	receipt = chat.ask(max_steps=5)
	chat.run(
		receipt,
		result={
			'type': 'done',
			'status': 'completed',
			'steps': 0,
			'completion': 'partial',
			'success': False,
			'answer': 'No confirmed answer',
			'limit_reason': limit,
			**TOKENS,
		},
	)
	trace = chat.bundle().traces[0]
	assert not trace.outcome.scope_reply and codes(trace) == [code]
	assert reason_of(trace, code).refs == ('result',)


def test_optional_context_is_visible_without_creating_extra_checks(chat):
	receipt = chat.ask()
	goal = {**GOAL, 'optional_context': ['Nearby parking']}
	chat.run(receipt, goal=goal, result={'type': 'stopped'})
	trace = chat.bundle().traces[0]
	assert trace.goal.optional_context == ('Nearby parking',)
	assert len(trace.checks) == len(GOAL['checks'])


def test_source_replacement_stays_in_owner_evidence(chat):
	receipt = chat.ask()
	goal = {**GOAL, 'checks': ['Which room?']}
	reads = [read(1), read(2, url=URL + '/correction')]
	notes = [batch(1, finding())]
	reason = 'The second notice corrects the room.'
	assessment = {**assess(1, 'supported', [2]), 'replacement_reason': reason}
	result = delivered(goal, reads, notes, [assessment])
	chat.run(receipt, goal=goal, records=[*reads, *notes], result=result)
	trace = chat.bundle().traces[0]
	assert trace.evidence[0].replacement_reason == reason
	assert trace.evidence[0].read_ids == (2,) and trace.notes[0].read_id == 1
	assert reason not in str(chat.store.snapshot('owner', receipt.message_id))
	assert chat.store.research('owner', receipt.run_id)['progress'][0]['supporting_read_ids'] == [2]


@pytest.mark.parametrize(
	('result', 'code', 'phase'),
	[
		({'type': 'stopped'}, 'stopped_by_user', 'stopped'),
		({'type': 'interrupted'}, 'interrupted', 'interrupted'),
		({'type': 'error', 'message': 'The browser agent could not complete this request.'}, 'agent_error', 'error'),
		({'type': 'done', 'status': 'timeout', 'steps': 2, 'answer': 'x', 'success': False}, 'timed_out', 'done'),
	],
)
def test_run_that_ended_early_says_how(chat, result, code, phase):
	receipt = chat.ask()
	chat.run(receipt, goal=GOAL, result=result)
	trace = chat.bundle().traces[0]
	made = reason_of(trace, code)
	assert trace.outcome.phase == phase and made.refs == ('result',)
	if code == 'stopped_by_user':
		assert 'after 5.0 s' in made.text, 'Stop reports the run seconds the server recorded'
	if code == 'agent_error':
		assert 'could not complete' in made.text and trace.outcome.message


def test_follow_up_marks_the_earlier_unfinished_turn_superseded(chat):
	first = chat.ask('First question')
	chat.run(first, goal=GOAL, wait=1.0)
	chat.ask('Follow-up')
	bundle = chat.bundle()
	assert [t.outcome.phase for t in bundle.traces] == ['superseded', 'queued']
	assert 'superseded' in codes(bundle.traces[0]) and 'queued' in codes(bundle.traces[1])
	assert [t.question for t in bundle.traces] == ['First question', 'Follow-up']


def test_scope_reply_is_not_research(chat):
	receipt = chat.ask('Hello')
	chat.run(
		receipt,
		result={
			'type': 'done',
			'status': 'completed',
			'success': True,
			'steps': 0,
			'answer': 'Hi!',
			'scope_checked': True,
			**TOKENS,
		},
	)
	trace = chat.bundle().traces[0]
	assert trace.outcome.scope_reply and codes(trace) == ['scope_reply']
	assert trace.goal is None and trace.checks is None and trace.searches == () and trace.evidence is None


def test_visual_only_read_cited_as_support_explains_the_replaced_answer(chat):
	receipt = chat.ask()
	goal = {**GOAL, 'checks': ['Which room?']}
	reads = [read(1, kind='image', outcome='partial', url='https://campus.test/poster.png', limitation='visual_only')]
	notes = [batch(1, finding(read_id=1, url='https://campus.test/poster.png'))]
	result = delivered(goal, reads, notes, [assess(1, 'supported', [1])], success=True)
	chat.run(receipt, goal=goal, records=[*reads, *notes], result=result)
	trace = chat.bundle().traces[0]
	assert result['evidence'][0]['issue'] == 'unverified_source'
	assert trace.reads[0].usable is False and trace.reads[0].unusable_because == 'visual_only'
	assert trace.answer_replaced and 'answer_replaced' in codes(trace)
	assert reason_of(trace, 'evidence_issue').refs == ('evidence:1',)
	assert set(reason_of(trace, 'cited_unusable_read').refs) == {'evidence:1', 'read:1'}
	assert reason_of(trace, 'cited_unusable_read').derived
	assert trace.checks[0].history == (inspection.StateChange(1, 'open', 'unverified_source'),), (
		'replay marks the unverifiable support'
	)
	assert trace.outcome.completion == 'partial' and reason_of(trace, 'partial_open').refs == ('check:1',)
	assert {(link.to, link.rel) for link in trace.links['read:1']} == {
		('check:1', 'about'),
		('evidence:1', 'cited_by'),
		('note:1', 'cited_by'),
	}


def test_disputed_source_points_at_the_notes_that_marked_it(chat):
	receipt = chat.ask()
	goal = {**GOAL, 'checks': ['Which room?']}
	reads = [read(1)]
	notes = [batch(1, finding(coverage='conflict', url=URL + '#part'))]
	result = delivered(goal, reads, notes, [assess(1, 'supported', [1])])
	chat.run(receipt, goal=goal, records=[*reads, *notes], result=result)
	trace = chat.bundle().traces[0]
	assert result['evidence'][0]['issue'] == 'disputed_source'
	made = reason_of(trace, 'disputed_by_note')
	assert set(made.refs) == {'evidence:1', 'note:1', 'read:1'} and 'conflict' in made.text


def test_open_lead_and_unclosed_results_are_named(chat):
	receipt = chat.ask()
	goal = {**GOAL, 'checks': ['Which room?']}
	notes = [batch(1, {'check_id': 1, 'kind': 'lead', 'content': 'Try the annex page.'})]
	result = delivered(goal, [], notes, [assess(1, 'open', [], 'No source yet.')], success=False)
	chat.run(receipt, goal=goal, records=[search(1, hits=4), *notes], result=result)
	trace = chat.bundle().traces[0]
	assert reason_of(trace, 'lead_open').refs == ('note:1',)
	assert reason_of(trace, 'results_unread').refs == ('search:1', 'check:1')
	assert reason_of(trace, 'results_unread').text == 'Check 1: search 1 returned 4 hits, and no read for the check follows it.'
	assert reason_of(trace, 'no_finding').refs == ('check:1',)
	assert trace.checks[0].open_leads == (1,) and trace.checks[0].has_finding is False
	assert reason_of(trace, 'agent_assessment').refs == ('evidence:1',)


def test_check_reopened_by_a_later_note_is_replayed(chat):
	receipt = chat.ask()
	goal = {**GOAL, 'checks': ['Which room?']}
	reads = [read(1)]
	notes = [batch(1, finding(coverage='supported')), batch(2, finding(coverage='mismatch', content='Superseded notice.'))]
	result = delivered(goal, reads, notes, [assess(1, 'open', [1])], success=False)
	chat.run(receipt, goal=goal, records=[*reads, *notes], result=result)
	trace = chat.bundle().traces[0]
	assert [(c.note_id, c.state, c.issue) for c in trace.checks[0].history] == [(1, 'supported', None), (2, 'open', 'mismatch')]
	made = reason_of(trace, 'reopened')
	assert made.refs == ('note:2', 'check:1') and made.derived and 'mismatch' in made.text


def test_clarify_names_the_check_that_needs_the_student(chat):
	receipt = chat.ask()
	goal = {**GOAL, 'checks': ['Which semester?']}
	result = delivered(goal, [], [], [assess(1, 'needs_input', [], 'Which semester do you mean?')])
	chat.run(receipt, goal=goal, result=result)
	trace = chat.bundle().traces[0]
	assert trace.outcome.completion == 'clarify' and reason_of(trace, 'clarify').refs == ('check:1',)
	assert ('check:1', 'about') in {(link.to, link.rel) for link in trace.links['evidence:1']}


def test_complete_run_with_logged_warnings_and_search_habits(chat):
	receipt = chat.ask()
	goal = {**GOAL, 'checks': ['Which room?']}
	reads = [read(1)]
	searches = [
		search(1, outcome='empty', hits=0, query='room'),
		search(2, outcome='useful', query='room change'),
		search(3, outcome='useful', query='room change'),
	]
	notes = [batch(1, finding())]
	steps = [
		'Task: Which room? (workspace x)',
		'step 1: print(1)',
		'step 2: bad() -> ValueError: nope',
		'gemini: no answer within 20.0 s; asking again',
		'completed in 3 steps, 31s',
	]
	result = delivered(goal, reads, notes, [assess(1, 'supported', [1])])
	chat.run(receipt, goal=goal, records=[*reads, *searches[:2], *notes, searches[2]], steps=steps, result=result, gap=10.0)
	trace = chat.bundle().traces[0]
	assert [s.kind for s in trace.steps] == ['task', 'step', 'step', 'warning', 'status']
	assert trace.steps[2].error == 'ValueError: nope' and trace.steps[2].agent_step == 2
	assert reason_of(trace, 'log_warning').refs == ('step:4',)
	assert reason_of(trace, 'complete').text.endswith('by usable reads, so the answer is complete.')
	assert reason_of(trace, 'retried_after_miss').refs == ('search:1', 'search:3')
	assert reason_of(trace, 'exact_repeat').refs == ('search:3', 'search:2')
	late = reason_of(trace, 'searched_after_supported')
	assert late.refs == ('search:3', 'note:1') and 'the first 10.0 s later' in late.text
	assert trace.chronology.clock == 'seconds'
	assert [(p.key, p.at) for p in trace.chronology.placed] == [
		('read:1', 10.0),
		('search:1', 20.0),
		('search:2', 30.0),
		('note:1', 40.0),
		('search:3', 50.0),
	]
	assert trace.chronology.unplaced[0].kind == 'step' and 'no times' in trace.chronology.unplaced[0].why


def test_search_saved_twice_keeps_its_first_time(chat):
	receipt = chat.ask()
	goal = {**GOAL, 'checks': ['Which room?']}
	chat.run(receipt, goal=goal, records=[search(1), search(1, outcome='useful')], gap=10.0)
	trace = chat.bundle().traces[0]
	assert len(trace.searches) == 1 and trace.searches[0].outcome == 'useful'
	assert trace.searches[0].recorded_at == 1000.0 + 2.0 + 10.0, 'recorded_at stays at the first save'


def test_running_turn_reports_progress_without_a_verdict(chat):
	receipt = chat.ask()
	goal = {**GOAL, 'checks': ['Which room?']}
	chat.run(receipt, goal=goal, records=[search(1)], steps=['Task: x (workspace y)', 'step 1: print(1)'])
	trace = chat.bundle().traces[0]
	assert trace.outcome.phase == 'running' and trace.usage.seconds is None and trace.usage.tokens is None
	assert reason_of(trace, 'running').text == 'Still running: 2 step-log lines and 1 research records so far.'
	assert 'complete' not in codes(trace) and trace.checks[0].state == 'open'


def test_every_trace_survives_a_json_round_trip(chat):
	receipt = chat.ask()
	chat.run(receipt, goal=GOAL, records=[read(1), search(1)], result={'type': 'stopped'})
	bundle = chat.bundle()
	assert json.loads(json.dumps(to_json(bundle)))['traces'][0]['outcome']['phase'] == 'stopped'


CHAT = 'http://127.0.0.1:7861'
LIVE = json.loads(LIVE_FIXTURE.read_text(encoding='utf-8'))
MESSAGE_ID = LIVE['conversation']['message_id']
SECRET = {'owner': 'must not leave the chat server'}


class FakeChat:
	"""A stand-in for the chat server that records exactly what the inspector sends it."""

	def __init__(self, cookie='abc'):
		self.cookie, self.seen = cookie, []

	def __call__(self, request: httpx.Request) -> httpx.Response:
		self.seen.append(request)
		headers = {'set-cookie': 'bufs_browser=evil; HttpOnly'}
		if request.headers.get('cookie') != f'bufs_browser={self.cookie}':
			return httpx.Response(
				401, json={'message': 'Open the assistant in this browser with cookies enabled.'}, headers=headers
			)
		path = request.url.path
		if path == '/api/conversations':
			return httpx.Response(
				200,
				json=[
					{
						'conversation_id': 'c',
						'message_id': MESSAGE_ID,
						'status': 'done',
						'title': LIVE['conversation']['turns'][0]['task'],
						**SECRET,
					}
				],
				headers=headers,
			)
		if path == f'/api/messages/{MESSAGE_ID}':
			return httpx.Response(200, json=LIVE['conversation'], headers=headers)
		if match := re.fullmatch(r'/api/runs/([0-9a-f-]{36})/research', path):
			if match.group(1) in LIVE['research']:
				return httpx.Response(200, json=LIVE['research'][match.group(1)], headers=headers)
		return httpx.Response(404, json={'message': 'Question not found.'}, headers=headers)


@pytest.fixture
def roots(tmp_path):
	saved, other = tmp_path / 'tmp', tmp_path / 'output'
	saved.mkdir()
	other.mkdir()
	for fixture in FIXTURES:
		shutil.copy(fixture, saved / fixture.name)
	(saved / 'odd.json').write_text('{"beta": 1, "alpha": 2}', encoding='utf-8')
	(saved / 'broken.json').write_text('{', encoding='utf-8')
	(saved / 'notes.txt').write_text('not json', encoding='utf-8')
	(saved / 'nested').mkdir()
	(saved / 'nested' / 'deep.json').write_text('{}', encoding='utf-8')
	(tmp_path / 'secret.json').write_text(json.dumps(SECRET), encoding='utf-8')
	return [saved, other]


def inspector(roots, chat=None):
	chat = chat or FakeChat()
	client = httpx.AsyncClient(transport=httpx.MockTransport(chat))
	app = inspector_app.build_app(chat=CHAT, roots=roots, client=client)
	return TestClient(app, base_url='http://127.0.0.1', cookies={'bufs_browser': 'abc', 'unrelated': 'keep-out'}), chat


def test_without_the_chat_cookie_nothing_reaches_the_chat_server(roots):
	web, chat = inspector(roots)
	web.cookies.clear()
	for path in ('/inspect/conversations', f'/inspect/live/{MESSAGE_ID}'):
		answer = web.get(path)
		assert (
			answer.status_code == 401
			and 'http://127.0.0.1:7861' in answer.json()['message']
			and 'not localhost' in answer.json()['message']
		)
	assert chat.seen == [], 'the 401 comes before any upstream call'


def test_relay_forwards_only_the_chat_cookie_and_never_keeps_or_returns_a_cookie(roots):
	web, chat = inspector(roots)
	rows = web.get('/inspect/conversations')
	assert rows.status_code == 200 and rows.json() == [
		{'conversation_id': 'c', 'message_id': MESSAGE_ID, 'status': 'done', 'title': LIVE['conversation']['turns'][0]['task']}
	]
	assert 'set-cookie' not in rows.headers
	web.cookies.set('bufs_browser', 'other')
	again = web.get('/inspect/conversations')
	assert again.status_code == 401, "another browser gets the chat server's own refusal"
	assert [r.headers.get('cookie') for r in chat.seen] == ['bufs_browser=abc', 'bufs_browser=other'], (
		'the stored evil cookie was never sent'
	)
	assert all(r.method == 'GET' and r.url.path == '/api/conversations' for r in chat.seen)
	sent = {k for r in chat.seen for k in r.headers}
	assert not sent & {'authorization', 'referer', 'origin', 'sec-fetch-site', 'x-forwarded-for'}


def test_live_conversation_is_assembled_from_the_three_read_only_endpoints(roots):
	web, chat = inspector(roots)
	answer = web.get(f'/inspect/live/{MESSAGE_ID}')
	assert answer.status_code == 200
	bundle = answer.json()
	assert bundle['format'] == 'live' and [t['outcome']['phase'] for t in bundle['traces']] == ['done', 'running']
	paths = sorted({r.url.path for r in chat.seen})
	run_ids = [t['run_id'] for t in LIVE['conversation']['turns']]
	assert paths == sorted([f'/api/messages/{MESSAGE_ID}', *(f'/api/runs/{r}/research' for r in run_ids)])
	assert SECRET['owner'] not in answer.text


def test_chat_errors_pass_through_with_their_own_message(roots):
	web, chat = inspector(roots)
	missing = web.get('/inspect/live/00000000-0000-4000-8000-000000000999')
	assert missing.status_code == 404 and missing.json() == {'message': 'Question not found.'}
	chat.cookie = 'rotated'
	refused = web.get('/inspect/conversations')
	assert refused.status_code == 401 and 'cookies enabled' in refused.json()['message']


@pytest.mark.parametrize('failure', [httpx.ConnectError('refused'), httpx.ReadTimeout('slow')])
def test_unreachable_chat_server_is_a_502_with_its_address(roots, failure):
	def down(request):
		raise failure

	web, _ = inspector(roots, down)
	answer = web.get('/inspect/conversations')
	assert answer.status_code == 502 and 'http://127.0.0.1:7861' in answer.json()['message']


def test_nothing_but_get_is_accepted(roots):
	web, chat = inspector(roots)
	for path in (
		'/',
		'/inspect/files',
		'/inspect/files/tmp/recovery.json',
		'/inspect/conversations',
		f'/inspect/live/{MESSAGE_ID}',
		'/shared/app.css',
	):
		for method in ('post', 'put', 'delete', 'patch'):
			assert getattr(web, method)(path).status_code == 405, f'{method} {path}'
	assert chat.seen == []


def test_saved_files_are_listed_and_opened_by_key_only(roots, tmp_path):
	web, _ = inspector(roots)
	listed = web.get('/inspect/files').json()
	keys = {row['key'] for row in listed}
	assert 'tmp/recovery.json' in keys and 'tmp/odd.json' not in keys, 'a JSON object in no known format is not listed'
	assert not keys & {'tmp/notes.txt', 'tmp/nested/deep.json', 'tmp/deep.json', 'tmp/broken.json'}, (
		'only JSON objects of a format the inspector reads are listed'
	)
	assert {'folder', 'name', 'bytes', 'modified'} <= set(listed[0])
	bundle = web.get('/inspect/files/tmp/recovery.json').json()
	assert (
		bundle['source'] == 'tmp/recovery.json'
		and len(bundle['traces']) == 2
		and bundle['traces'][0]['key'] == 'tmp/recovery.json#0'
	)
	odd = web.get('/inspect/files/tmp/odd.json')
	assert odd.status_code == 422 and 'alpha, beta' in odd.json()['message']
	assert web.get('/inspect/files/tmp/broken.json').status_code == 422
	for hostile in (
		'tmp/nope.json',
		'tmp/../secret.json',
		'..%2Fsecret.json',
		'tmp/%2e%2e/secret.json',
		'%2e%2e%5Csecret.json',
		str(tmp_path / 'secret.json'),
		'output',
	):
		answer = web.get(f'/inspect/files/{hostile}')
		assert answer.status_code == 404 and SECRET['owner'] not in answer.text, hostile


def test_nested_evaluation_runs_are_listed_and_open_while_batch_files_are_not(roots):
	batch = roots[0] / 'evaluations' / 'pilot'
	(batch / 'runs').mkdir(parents=True)
	(batch / 'reviews').mkdir()
	shutil.copy(FIXTURES[0], batch / 'runs' / 'one.json')
	(batch / 'plan.json').write_text('{"budget": {}, "cases": [], "config": {}, "message_ids": []}', encoding='utf-8')
	(batch / 'summary.json').write_text('{"cases": [], "runs": 1, "status": "done"}', encoding='utf-8')
	(batch / 'reviews' / 'one.json').write_text('{"outcome": "pass", "run_id": "x", "reviewer": "r"}', encoding='utf-8')
	web, _ = inspector(roots)
	listed = {row['key']: row for row in web.get('/inspect/files').json()}
	run = 'tmp/evaluations/pilot/runs/one.json'
	assert run in listed and listed[run]['folder'] == 'tmp/evaluations/pilot/runs' and listed[run]['name'] == 'one.json'
	assert not {k for k in listed if k.endswith(('plan.json', 'summary.json')) or '/reviews/' in k}, (
		'batch files that are not runs stay out'
	)
	assert web.get(f'/inspect/files/{run}').status_code == 200
	assert web.get('/inspect/files/tmp/evaluations/../../secret.json').status_code == 404
	assert web.get('/inspect/files/tmp/evaluations/pilot/%2e%2e/%2e%2e/%2e%2e/secret.json').status_code == 404


def test_a_fresh_copy_has_recorded_runs_to_show():
	catalog = inspector_app.Catalog(inspector_app.DEFAULT_ROOTS)
	recorded = [row['key'] for row in catalog.listing() if row['key'].startswith('recordings/')]
	assert recorded
	for key in recorded:
		inspector_app.load_file(catalog.paths()[key].read_bytes(), key)  # raises for a file the page cannot show


def test_the_inspector_never_loads_the_key_file():
	code = 'import sys, scripts.research_inspector.app; sys.exit("app.core.ai.model" in sys.modules)'
	env = {**os.environ, 'PYTHONPATH': os.pathsep.join(path for path in sys.path if path)}
	assert subprocess.run([sys.executable, '-c', code], env=env, timeout=60).returncode == 0


def test_shared_files_are_an_exact_allowlist(roots):
	web, _ = inspector(roots)
	assert web.get('/shared/app.css').headers['content-type'].startswith('text/css')
	assert (
		web.get('/shared/answer-view.js').status_code == 200
		and web.get('/shared/Pretendard-Regular.subset.woff2').status_code == 200
	)
	for name in ('student-page.css', '..%2Fstart.js', '../start.js', 'start.js', 'fonts/fonts.css', 'conversations.py'):
		assert web.get(f'/shared/{name}').status_code == 404, name


def test_rebound_host_and_cross_site_requests_are_refused(roots):
	web, chat = inspector(roots)
	assert web.get('/inspect/files', headers={'host': 'evil.test'}).status_code == 400
	for site in ('cross-site', 'same-site', 'none'):
		for path in (
			'/inspect/files',
			'/inspect/conversations',
			f'/inspect/live/{MESSAGE_ID}',
			'/inspect/files/tmp/recovery.json',
		):
			assert web.get(path, headers={'sec-fetch-site': site}).status_code == 403, (site, path)
	assert web.get('/inspect/files', headers={'sec-fetch-site': 'same-origin'}).status_code == 200
	assert chat.seen == []


def test_every_response_carries_the_protective_headers_and_the_page_has_the_chat_policy(roots):
	from app.core import web_policy

	assert inspector_app.PAGE_POLICY == web_policy.PAGE_POLICY
	web, _ = inspector(roots)
	responses = [
		web.get('/'),
		web.get('/static/inspector.js'),
		web.get('/shared/app.css'),
		web.get('/inspect/files'),
		web.get('/inspect/nope'),
		web.post('/inspect/files'),
		web.get('/inspect/files', headers={'host': 'evil.test'}),
		web.get('/inspect/files/tmp/odd.json'),
		web.get('/inspect/files', headers={'sec-fetch-site': 'cross-site'}),
	]
	for answer in responses:
		assert {k: answer.headers.get(k) for k in inspector_app.HEADERS} == inspector_app.HEADERS, answer.request.url
		assert not [h for h in answer.headers if h.startswith('access-control-')]
	assert responses[0].headers['content-security-policy'] == web_policy.PAGE_POLICY
	assert 'content-security-policy' not in responses[3].headers


@pytest.mark.parametrize(
	'chat',
	['http://example.com:7861', 'https://127.0.0.1:7861', 'http://user@127.0.0.1:7861', 'ftp://127.0.0.1', '127.0.0.1:7861'],
)
def test_a_chat_server_off_this_machine_is_rejected_at_build_time(chat, roots):
	with pytest.raises(ValueError, match='plain http URL'):
		inspector_app.build_app(chat=chat, roots=roots)


LIVE_GOAL = {
	'objective': 'Find the shuttle stop.',
	'checks': ['Which stop?', 'Which notice?'],
	'constraints': [],
	'unknowns': [],
	'plan': ['Search'],
}
LIVE_READS = [
	read(1, check=1),
	read(2, check=2, kind='image', outcome='partial', url='https://campus.test/shuttle/poster.png', limitation='visual_only'),
]
LIVE_NOTES = batch(
	1,
	{
		'check_id': 2,
		'kind': 'lead',
		'content': 'The poster may name the stop.',
		'source_url': LIVE_READS[1].source_url,
		'read_id': 2,
	},
	finding(check=1, read_id=1),
)


async def scripted(question, steps, emit):
	goal = Goal(**LIVE_GOAL)
	emit(goal)
	emit('Searching the notices')
	emit(search(1, hits=0))
	emit(search(1, hits=4))
	emit(search(2, check=2, hits=2, query='poster'))
	emit(LIVE_READS[0])
	emit('Opening the poster')
	emit(LIVE_READS[1])
	emit(LIVE_NOTES)
	memory = ResearchMemory(goal.checks, list(LIVE_NOTES.notes))
	memory.reads = list(LIVE_READS)
	answer = ResearchAnswer(
		answer='**Stop 9**',
		evidence=[CheckAssessment(**assess(1, 'supported', [1])), CheckAssessment(**assess(2, 'supported', [2]))],
	)
	usage = RequestUsage(input_tokens=1000, cache_read_tokens=200, output_tokens=100)
	result = {
		'type': 'done',
		'status': 'completed',
		'steps': 3,
		**research_run.stats(4.0, usage),
		**answer.delivery(memory, True, question.language),
	}
	if question.text.endswith('(retry)'):
		result.update(goal_failures=['timeout'], usage_incomplete=True)
	return result


@contextmanager
def serve(app):
	with socket.socket() as sock:
		sock.bind(('127.0.0.1', 0))
		sock.listen()
		instance = uvicorn.Server(uvicorn.Config(app, log_level='error', log_config=None))
		thread = threading.Thread(target=instance.run, kwargs={'sockets': [sock]}, daemon=True)
		thread.start()
		try:
			yield f'http://127.0.0.1:{sock.getsockname()[1]}'
		finally:
			instance.should_exit = True
			thread.join(10)


DEAD_PROXY = 'http://127.0.0.1:9'


class Live:
	def __init__(self, chat, inspector, saved):
		self.chat, self.inspector, self.saved = chat, inspector, saved


@pytest.fixture(scope='module')
def live(tmp_path_factory):
	work = tmp_path_factory.mktemp('inspector')
	patch = pytest.MonkeyPatch()
	patch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
	saved, output = work / 'tmp', work / 'output'
	saved.mkdir()
	output.mkdir()
	for fixture in FIXTURES:
		shutil.copy(fixture, saved / fixture.name)
	if RECOVERY.exists():
		shutil.copy(RECOVERY, output / RECOVERY.name)
	chat_app = main.build_app(database=work / 'chat.sqlite', driver=scripted, scope_check=False)
	chat_app.state.keepers = ()
	try:
		with serve(chat_app) as chat:
			with pytest.MonkeyPatch.context() as env:
				for name in ('HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY'):
					env.setenv(name, DEAD_PROXY)
				env.setenv('NO_PROXY', '')
				app = inspector_app.build_app(chat=chat, roots=[saved, output])
			with serve(app) as inspector:
				yield Live(chat, inspector, saved)
	finally:
		patch.undo()


def until(condition, what, seconds=10):
	deadline = time.monotonic() + seconds
	while not (value := condition()):
		assert time.monotonic() < deadline, what
		time.sleep(0.05)
	return value


def test_a_run_through_the_real_chat_server_is_inspected_with_only_its_owner_cookie(live):
	mine, other = httpx.Client(), httpx.Client()
	for client in (mine, other):
		client.get(live.chat + '/')
	message_id = str(uuid.uuid4())
	body = {'task': 'Which shuttle stop?', 'max_steps': 6, 'message_id': message_id}
	assert mine.post(live.chat + '/api/messages', json=body).status_code == 201
	until(
		lambda: mine.get(f'{live.chat}/api/messages/{message_id}').json()['turns'][-1]['status'] == 'done',
		'the scripted run finished',
	)
	cookie = {'Cookie': f'bufs_browser={mine.cookies["bufs_browser"]}'}

	response = httpx.get(f'{live.inspector}/inspect/live/{message_id}', headers=cookie)
	assert response.status_code == 200, f'the default client must not use a proxy: {response.text}'
	trace = response.json()['traces'][0]
	assert [s['id'] for s in trace['searches']] == [1, 2] and trace['searches'][0]['hit_count'] == 4, (
		'a search saved twice is one record holding the later values'
	)
	assert [(r['id'], r['usable'], r['unusable_because']) for r in trace['reads']] == [(1, True, None), (2, False, 'visual_only')]
	assert [(n['id'], n['kind'], n['closed_by']) for n in trace['notes']] == [(1, 'lead', None), (2, 'finding', None)]
	assert trace['usage']['tokens'] == {'input': 1000, 'cache_read': 200, 'output': 100} and trace['usage']['steps_used'] == 3
	assert [s['text'] for s in trace['steps']][:1] == ['Searching the notices']
	assert any(r['code'] == 'cited_unusable_read' and 'read:2' in r['refs'] for r in trace['reasons']), (
		'the replaced answer is explained by the unusable read'
	)
	assert 'Stop 9' not in trace['answer'] and trace['answer_replaced'] is True, (
		'the unchecked draft never reaches the student, and the inspector says it was replaced'
	)
	listing = httpx.get(f'{live.inspector}/inspect/conversations', headers=cookie).json()
	assert [item['message_id'] for item in listing] == [message_id], (
		'the default client reached the chat server although every proxy variable names a dead address'
	)

	foreign = {'Cookie': f'bufs_browser={other.cookies["bufs_browser"]}'}
	assert httpx.get(f'{live.inspector}/inspect/live/{message_id}', headers=foreign).status_code == 404, (
		'another browser cannot read this conversation'
	)
	assert httpx.get(f'{live.inspector}/inspect/live/{message_id}').status_code == 401
	assert httpx.get(f'{live.inspector}/inspect/conversations').status_code == 401


CAPTURE = """(() => {
	window.__problems = [];
	addEventListener('error', (e) => __problems.push('error ' + e.message));
	addEventListener('unhandledrejection', (e) => __problems.push('rejection ' + e.reason));
	addEventListener('securitypolicyviolation', (e) => __problems.push('csp ' + e.violatedDirective + ' ' + e.blockedURI));
	const fail = console.error;
	console.error = (...args) => { __problems.push('console ' + args.join(' ')); fail(...args); };
})()"""


def shoot(tab, directory, name, width):
	tab.send('Emulation.setDeviceMetricsOverride', width=width, height=900, deviceScaleFactor=1, mobile=False)
	time.sleep(0.3)
	data = tab.send('Page.captureScreenshot', format='png')['data']
	(directory / f'{name}-{width}.png').write_bytes(base64.b64decode(data))


@pytest.mark.browser
def test_chrome_walks_a_live_chat_and_a_saved_suite(chrome, live):
	tab, _ = chrome
	tab.send('Page.enable')
	registered = tab.send('Page.addScriptToEvaluateOnNewDocument', source=CAPTURE)['identifier']
	shots = Path(os.environ['INSPECTOR_SHOTS']) if os.environ.get('INSPECTOR_SHOTS') else None
	if shots:
		shots.mkdir(parents=True, exist_ok=True)
	try:
		tab.goto(live.chat + '/', '!!document.querySelector("#ask-text")')
		message_id = str(uuid.uuid4())
		tab.js(
			f"fetch('/api/messages', {{method: 'POST', headers: {{'Content-Type': 'application/json'}}, body: JSON.stringify({{task: 'Which shuttle stop? (retry)', max_steps: 6, message_id: {json.dumps(message_id)}}})}}).then((r) => r.status)"
		)
		until(
			lambda: tab.js(f"fetch('/api/messages/{message_id}').then((r) => r.json()).then((j) => j.turns.at(-1).status)")
			== 'done',
			'chat run finished',
		)

		tab.goto(live.inspector + '/', '!!document.querySelector("#rail-list .rail-item")')
		assert tab.js("document.querySelectorAll('#rail-list .rail-item').length") == 1, (
			"the Live list holds this browser's one chat"
		)
		tab.js("document.querySelector('#rail-list .rail-item').click()")
		until(lambda: tab.js("!!document.querySelector('.trace-head')"), 'the trace opens')
		assert 'Which shuttle stop?' in tab.js("document.querySelector('.trace-head').innerText")
		assert 'timeout' in tab.js("document.querySelector('.tiles').textContent")
		assert 'A request returned no usage receipt.' in tab.js("document.querySelector('.tiles').textContent")
		assert tab.js("document.querySelectorAll('.why .why-item').length") >= 3, 'Overview lists the reasons'
		assert tab.js("document.querySelectorAll('#main .sec-tabs [role=tab]').length") == 6

		tab.js('document.querySelector(\'.why .ref[data-ref="read:2"]\').click()')
		until(
			lambda: tab.js("document.querySelector('#drawer h2')?.textContent") == 'source 2', 'the drawer shows the cited source'
		)
		assert tab.js("document.querySelector('.why .ref[data-ref=\"read:2\"]').classList.contains('is-selected')")
		assert 'evidence 2' in tab.js("document.querySelector('#drawer').innerText"), 'the drawer lists the records linked to it'
		assert 'visual_only' in tab.js("document.querySelector('#drawer').innerText")
		assert 'sel=read:2' in tab.js('decodeURIComponent(location.hash)')

		tab.send('Page.reload')
		until(
			lambda: tab.js("document.querySelector('#drawer h2')?.textContent") == 'source 2', 'the selection survives a reload'
		)
		assert tab.js("!!document.querySelector('.is-selected')")

		if shots:
			for theme in ('light', 'dark'):
				if tab.js('document.documentElement.dataset.theme') != theme:
					tab.js("document.querySelector('#theme-toggle').click()")
				for width in (1440, 1024):
					shoot(tab, shots, f'live-drawer-{theme}', width)
		tab.js("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
		until(lambda: tab.js("document.querySelector('#drawer').hidden"), 'Escape closes the drawer')
		assert 'sel=' not in tab.js('location.hash')

		tab.js("document.dispatchEvent(new KeyboardEvent('keydown', {key: '2', bubbles: true}))")
		until(lambda: tab.js("!!document.querySelector('.tl .mark')"), 'the timeline draws its marks')
		marks = tab.js("document.querySelectorAll('.tl .mark').length")
		assert marks == 6, 'two searches, two sources and two notes are placed on the timeline'
		assert tab.js(
			"[...document.querySelectorAll('.tl .mark')].every((m) => m.tagName === 'BUTTON' && m.getAttribute('aria-label'))"
		)
		tab.js("document.querySelector('.tl .mark').click()")
		until(lambda: tab.js("!!document.querySelector('#drawer h2')?.textContent"), 'a mark opens the drawer')
		tab.js("document.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}))")
		if shots:
			for theme in ('light', 'dark'):
				if tab.js('document.documentElement.dataset.theme') != theme:
					tab.js("document.querySelector('#theme-toggle').click()")
				for width in (1440, 1024):
					tab.js("document.dispatchEvent(new KeyboardEvent('keydown', {key: '2', bubbles: true}))")
					shoot(tab, shots, f'live-timeline-{theme}', width)
					tab.js("document.dispatchEvent(new KeyboardEvent('keydown', {key: '1', bubbles: true}))")
					shoot(tab, shots, f'live-overview-{theme}', width)

		tab.js("document.querySelector('#tab-files').click()")
		until(
			lambda: tab.js(
				"[...document.querySelectorAll('#rail-list .rail-item')].some((b) => b.innerText.includes('recovery.json'))"
			),
			'the Files list names the saved file',
		)
		tab.js(
			"[...document.querySelectorAll('#rail-list .rail-item')].find((b) => b.innerText.includes('recovery.json')).click()"
		)
		until(lambda: tab.js("document.querySelectorAll('.suite tbody tr').length") == 2, 'the suite table lists both runs')
		text = tab.js("document.querySelector('.suite').innerText")
		assert 'Sum of the 2 runs' in text and "The file's own totals" in text
		tab.js("document.querySelector('.suite tbody .row-open, .suite tbody a, .suite tbody button').click()")
		until(lambda: tab.js("!!document.querySelector('.trace-head')"), 'a run opens from the suite table')

		recovery = 'src=files/output/recovery-evaluation.json' if RECOVERY.exists() else 'src=files/tmp/recovery.json'
		if shots:
			for theme in ('light', 'dark'):
				if tab.js('document.documentElement.dataset.theme') != theme:
					tab.js("document.querySelector('#theme-toggle').click()")
				for width in (1440, 1024):
					tab.js(f'location.hash = {json.dumps(recovery)}')
					until(lambda: tab.js("!!document.querySelector('.suite')"), 'the suite opens')
					tab.js("document.querySelector('.suite')?.setAttribute('open', '')")
					shoot(tab, shots, f'recovery-suite-{theme}', width)
					tab.js(f'location.hash = {json.dumps(recovery + "&run=5")}')
					until(lambda: tab.js("!!document.querySelector('.trace-head')"), 'the recovery run opens')
					shoot(tab, shots, f'recovery-trace-{theme}', width)

		tab.js("document.querySelector('#theme-toggle').click()")
		theme = tab.js('document.documentElement.dataset.theme')
		tab.send('Page.reload')
		until(
			lambda: tab.js('document.documentElement.dataset.theme') == theme
			and tab.js("!!document.querySelector('.trace-head')"),
			'the theme survives a reload',
		)

		assert tab.js('window.__problems') == [], 'no script error, CSP violation or console error'
		hosts = tab.js("[...new Set(performance.getEntriesByType('resource').map((e) => new URL(e.name).host))]")
		assert hosts == [live.inspector.removeprefix('http://')], 'the page asked for nothing but its own server'
	finally:
		tab.send('Emulation.clearDeviceMetricsOverride')
		tab.send('Page.removeScriptToEvaluateOnNewDocument', identifier=registered)
