"""Offline tests for check-specific research, browser handoff, persistence and isolation."""

import json
from uuid import uuid4

import pytest
from pydantic import ValidationError
from starlette.testclient import TestClient

from conversations import Conversations
from evidence import CheckAssessment
from goals import Goal
from research_memory import PAGE_SIZE, Note, ResearchBatch, ResearchMemory, SourceRead
from research_progress import ResearchAnswer
from server import build_app

GOAL = Goal(objective='Shuttle policy', checks=['Fare?', 'Student ID?'], constraints=[], unknowns=[], plan=[])
FARE = Note.model_validate(
	{'check_id': 1, 'kind': 'finding', 'content': 'Test fare', 'source_url': 'https://example.org/fare', 'location': 'Table 1'}
)
LEAD = Note.model_validate(
	{'check_id': 2, 'kind': 'lead', 'content': 'Boarding rules', 'source_url': 'https://example.org/rules.pdf'}
)
READ = SourceRead(id=1, check_id=1, kind='page', outcome='read', source_url=FARE.source_url, detail='Table 1')


def test_check_progress_tracks_the_agents_assessment_separately_from_notes():
	memory = ResearchMemory(GOAL.checks)
	batches = []
	memory.record([FARE, LEAD], batches.append)
	assert memory.summary()['without_findings'] == [2]
	assert memory.progress() == [{'id': 1, 'state': 'open', 'finding': 1}, {'id': 2, 'state': 'open', 'lead': 2}]
	memory.reads = [READ]
	confirmed = FARE.model_copy(update={'coverage': 'supported'})
	failed = Note(check_id=2, kind='failed', content='The notice covers staff only.', coverage='open', lead_id=2)
	memory.record([confirmed, failed], batches.append)
	assert memory.progress() == [
		{'id': 1, 'state': 'supported', 'finding': 3, 'read': 'page read', 'read_id': 1, 'supporting_read_ids': [1]},
		{'id': 2, 'state': 'open'},
	]
	memory.record([FARE.model_copy(update={'coverage': 'open', 'content': 'A correction supersedes that fare.'})], batches.append)
	assert memory.progress()[0]['state'] == 'open'
	assert 'supporting_read_ids' not in memory.progress()[0]
	assert 'supersedes' not in json.dumps(memory.progress())
	assert memory.record([confirmed, confirmed], batches.append)['ids'] == [6, 6]
	assert memory.progress()[0]['state'] == 'supported'
	assert memory.record([confirmed], batches.append)['ids'] == [6]
	restored = ResearchMemory(GOAL.checks, memory.notes)
	restored.reads = [READ]
	assert restored.progress() == memory.progress()


@pytest.mark.parametrize(
	'states,success,completion',
	[
		(['supported', 'supported'], True, 'complete'),
		(['supported', 'supported'], False, 'partial'),
		(['supported', 'open'], True, 'partial'),
		(['open', 'needs_input'], False, 'clarify'),
		(['supported'], True, 'partial'),
		(['supported'] * 3, True, 'partial'),
	],
)
def test_assess_each_requested_outcome_at_delivery(states, success, completion):
	memory = ResearchMemory(GOAL.checks)
	memory.reads = [READ]
	evidence = [CheckAssessment(check_id=i, verdict=s, read_ids=[1], basis='Table 1') for i, s in enumerate(states, 1)]
	reply = ResearchAnswer(answer='Student-facing text only.', evidence=evidence)
	result = reply.delivery(memory, success, 'en')
	assert (result['answer'] == reply.answer) == (len(states) == 2)
	assert result['completion'] == completion
	assert result['success'] == (completion == 'complete')
	assert result['check_states'] == ((states + ['open'])[:2] if len(states) <= 2 else ['open', 'open'])


def test_findings_are_not_completions_and_failed_attempts_do_not_fill_gaps():
	memory = ResearchMemory(GOAL.checks)
	batches = []
	assert memory.summary() == {'without_findings': [1, 2], 'open_leads': []}
	assert memory.record([FARE, LEAD, FARE], batches.append) == {
		'ids': [1, 2, 1],
		'without_findings': [2],
		'open_leads': [2],
	}
	assert memory.record([FARE], batches.append)['ids'] == [1]
	assert batches == [ResearchBatch(1, (FARE, LEAD))]
	failed = Note(check_id=2, kind='failed', content='PDF could not be opened', lead_id=2)
	assert memory.record([failed], batches.append) == {'ids': [3], 'without_findings': [2], 'open_leads': []}
	assert memory.recall(2)['notes'][0]['lead_id'] == 2
	assert memory.recall(1)['notes'][0]['location'] == 'Table 1'
	# Conflicting observations, even from the same URL, remain available for Block 3.
	other = FARE.model_copy(update={'content': 'Different fare for another term'})
	memory.record([other], batches.append)
	assert [n['id'] for n in memory.recall(1)['notes']] == [4, 1]


def test_bad_references_and_failed_writes_leave_no_partial_batch():
	memory = ResearchMemory(GOAL.checks)
	saved = []
	memory.record([FARE, LEAD], saved.append)
	for check_id, lead_id in [(3, None), (1, 2), (1, 1), (2, 99)]:
		bad = Note(check_id=check_id, kind='failed', content='No result', lead_id=lead_id)
		with pytest.raises(ValueError):
			memory.record([Note(check_id=2, kind='lead', content='Try again'), bad], saved.append)
	assert len(saved) == 1

	def unavailable(batch):
		raise RuntimeError('Write failed')

	outcome = Note(check_id=2, kind='failed', content='Document unreadable', lead_id=2)
	with pytest.raises(RuntimeError):
		memory.record([outcome], unavailable)
	assert memory.summary()['open_leads'] == [2]
	assert memory.record([outcome], saved.append)['ids'] == [3]


@pytest.mark.parametrize(
	'bad',
	[
		{'kind': 'finding'},
		{'kind': 'verified'},
		{'coverage': 'supported', 'source_url': 'https://example.org'},
		{'coverage': 'unconfirmed'},
		{'check_id': 0},
		{'check_id': True},
		{'content': ' '},
		{'content': 'a' * 501},
		{'source_url': 'file:///private'},
		{'source_url': 'https://user:secret@example.org'},
		{'run_id': 'another-run'},
		{'lead_id': 1},
	],
)
def test_rejects_unusable_notes(bad):
	with pytest.raises(ValidationError):
		Note.model_validate({'check_id': 1, 'kind': 'lead', 'content': 'Note', **bad})


def test_recall_is_bounded_and_paginates_one_check():
	notes = [Note(check_id=2, kind='failed', content=f'Attempt {i}') for i in range(PAGE_SIZE + 1)]
	memory = ResearchMemory(GOAL.checks, [notes[0], FARE, *notes[1:]])
	page = memory.recall(2)
	assert page['check'] == 'Student ID?' and len(page['notes']) == PAGE_SIZE
	assert all(n['check_id'] == 2 for n in page['notes'])
	last = memory.recall(2, page['next_before_id'])
	assert [n['id'] for n in last['notes']] == [1]
	assert 'next_before_id' not in last


def test_research_is_private_persistent_and_excluded_from_chat_history(tmp_path):
	calls = []

	async def driver(question, max_steps, emit):
		calls.append(question)
		emit(GOAL)
		if len(calls) == 1:
			memory = ResearchMemory(GOAL.checks)
			emit('Opened page')
			memory.save_read(READ, emit)
			memory.record([FARE, LEAD], emit)
			emit('Read table')
			reply = ResearchAnswer(
				answer='Test answer',
				evidence=[
					CheckAssessment(check_id=1, verdict='supported', read_ids=[1], basis='Private evidence summary'),
					CheckAssessment(check_id=2, verdict='needs_input', read_ids=[], basis='Which route?'),
				],
			)
			return {'type': 'done', 'steps': 2, **reply.delivery(memory, False, question.language)}
		return {'type': 'done', 'answer': 'Test answer', 'steps': 2}

	db = tmp_path / 'test.db'
	app = build_app(database=db, driver=driver)
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		client.get('/')
		first = {'task': 'Shuttle?', 'message_id': str(uuid4()), 'max_steps': 7}
		receipt = client.post('/api/messages', json=first).json()
		path = '/api/runs/' + receipt['run_id']
		log = [json.loads(line) for line in client.get(path + '/events').text.splitlines()]
		assert [line['seq'] for line in log if line['type'] == 'step'] == [1, 2]
		assert 'Private evidence summary' not in str(log)
		assert 'evidence' not in client.get('/api/messages/' + first['message_id']).json()['turns'][0]['result']
		response = client.get(path + '/research')
		assert response.headers['cache-control'] == 'no-store'
		state = response.json()
		assert state['without_findings'] == [2] and state['open_leads'] == [2]
		assert state['completion'] == 'clarify'
		assert state['evidence'][0]['basis'] == 'Private evidence summary'
		assert [row['state'] for row in state['progress']] == ['supported', 'needs_input']
		assert state['max_steps'] == 7 and state['steps_used'] == 2
		assert state['notes'][0]['source_url'] == 'https://example.org/fare'
		assert client.post('/api/messages', json=first).json() == receipt
		reply = {'task': 'And this year?', 'message_id': str(uuid4()), 'parent_id': first['message_id']}
		second = '/api/runs/' + client.post('/api/messages', json=reply).json()['run_id']
		client.get(second + '/events')
		fresh = client.get(second + '/research').json()
		assert fresh['notes'] == [] and fresh['completion'] is None
		assert fresh['evidence'] == [] and 'Private evidence summary' not in calls[1].prompt()
		assert fresh['progress'] == [{'id': 1, 'state': 'open'}, {'id': 2, 'state': 'open'}]
		assert len(calls) == 2 and 'Test fare' not in calls[1].prompt() and 'Test answer' in calls[1].prompt()
		client.cookies.clear()
		assert client.get(path + '/research').status_code == 401
		client.get('/')
		assert client.get(path + '/research').status_code == 404


def test_interruption_preserves_notes_and_late_writes_cannot_change_a_finished_run(tmp_path):
	db = tmp_path / 'crash.db'
	store = Conversations(db)
	run_id = store.submit('owner', 'msg', None, 'Shuttle?', 5).run_id
	store.start(run_id)
	store.save_goal(run_id, GOAL.model_dump_json())
	store.save_research(run_id, ResearchBatch(1, (LEAD,)))
	assert store.research('owner', run_id)['open_leads'] == [1]
	store.close()
	store = Conversations(db)
	try:
		store.save_research(run_id, ResearchBatch(2, (FARE,)))
		state = store.research('owner', run_id)
		assert state['status'] == 'interrupted'
		assert len(state['notes']) == 1 and state['without_findings'] == [1, 2]
	finally:
		store.close()
