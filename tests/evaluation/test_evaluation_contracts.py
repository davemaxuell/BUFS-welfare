"""Offline examples of the dataset, chat and review boundaries."""

import json
from contextlib import closing

import pytest
from pydantic import ValidationError

from app.core.database import connect
from app.features.chat.conversations import Conversations
from app.features.chat.routes import MAX_TASK_CHARS
from app.research.limits import STEPS_LIMIT
from evaluation import EvaluationCase, EvaluationReview, EvaluationRun
from evaluation.reports import split_report

CASE = {
	'id': 'BUFS-001',
	'language': 'mixed',
	'category': 'housing',
	'difficulty': 'follow-up',
	'messages': ['기숙사 신청 언제까지야?', 'What about exchange students?'],
	'evaluation_intent': 'Check whether the second deadline applies to exchange students.',
}
REPORT = {
	'case': CASE['id'],
	'question': CASE['messages'][0],
	'model': 'offline',
	'step_limit': 5,
	'timeout_seconds': 90,
	'result': {'type': 'done', 'status': 'completed', 'answer': 'Which semester?', 'success': False, 'completion': 'clarify'},
}


def test_only_student_messages_reach_the_real_chat_history(tmp_path):
	case = EvaluationCase.model_validate(CASE)
	assert EvaluationCase.model_validate_json(case.model_dump_json()) == case
	with closing(Conversations(connect(tmp_path / 'evaluation.sqlite'))) as chat:
		first = chat.submit('test', 'one', None, case.student_message(1), 5)
		q = chat.question('test', first, case.student_message(1), 'ko')
		assert json.loads(q.prompt()) == {'history': [], 'latest_user_message': CASE['messages'][0]}
		chat.finish(first.run_id, REPORT['result'])
		second = chat.submit('test', 'two', 'one', case.student_message(2), 5)
		q = chat.question('test', second, case.student_message(2), 'en')
		assert json.loads(q.prompt()) == {
			'history': [{'role': 'user', 'text': CASE['messages'][0]}, {'role': 'assistant', 'text': 'Which semester?'}],
			'latest_user_message': CASE['messages'][1],
		}
		assert q.approved_history == []
		assert first.run_id != second.run_id and first.conversation_id == second.conversation_id
		run = EvaluationRun.model_validate(
			{
				**REPORT,
				'question': q.text,
				'turn': 2,
				'run_id': second.run_id,
				'conversation_id': second.conversation_id,
				'message_id': second.message_id,
				'build': 'baseline',
				'result': {'type': 'interrupted'},
			}
		)
		run.check_case(case)
		assert case.evaluation_intent not in run.model_dump_json()
		assert run.result.tokens is None and run.result.cost_usd is None
		with pytest.raises(ValueError, match='does not match'):
			run.check_case(EvaluationCase.model_validate({**CASE, 'messages': ['A', 'B']}))


@pytest.mark.parametrize(
	'messages', [[], [' '], 'hello', [False], ['x' * (MAX_TASK_CHARS + 1)], [{'role': 'assistant', 'content': 'hint'}]]
)
def test_reject_invalid_messages(messages):
	with pytest.raises(ValidationError):
		EvaluationCase.model_validate({**CASE, 'messages': messages})


def test_future_turns_and_reference_fields_cannot_be_selected_by_accident():
	case = EvaluationCase.model_validate(CASE)
	for turn in (0, -1, 3, True):
		with pytest.raises(ValueError):
			case.student_message(turn)
	with pytest.raises(ValidationError):
		EvaluationCase.model_validate({**CASE, 'expected_answer': 'Hidden solution'})


@pytest.mark.parametrize('completion,correct', [('complete', False), ('partial', True), ('clarify', True)])
def test_review_is_independent_of_agent_success(completion, correct):
	report = {
		**REPORT,
		'result': {**REPORT['result'], 'success': completion == 'complete', 'completion': completion},
		'review': {'correct': correct, 'note': 'Reviewed against the housing notice.'},
	}
	run, review = split_report(report, run_id='recording-1', build='baseline')
	assert review and review.run_id == run.run_id
	assert review.outcome == ('pass' if correct else 'fail')
	assert review.note == report['review']['note'] and review.note not in run.model_dump_json()
	assert EvaluationReview.model_validate_json(review.model_dump_json()) == review
	assert EvaluationRun.model_validate_json(run.model_dump_json()) == run
	with pytest.raises(ValidationError):
		EvaluationRun.model_validate({**report, 'build': 'baseline', 'run_id': run.run_id})


def test_unknown_review_stays_unknown_and_estimated_cost_does_not_round():
	tokens = {'input': 430, 'cache_read': 170, 'output': 12}
	result = {'type': 'error', 'seconds': 1.4, 'tokens': tokens, 'cost_usd': 0.000061}
	run, review = split_report({**REPORT, 'result': result}, run_id='recording-2', build='baseline')
	assert review is None
	assert run.result.model_dump(mode='json', exclude_none=True) == result
	with pytest.raises(ValueError, match='boolean'):
		split_report({**REPORT, 'review': {'correct': 'false'}}, run_id='recording-3', build='baseline')


@pytest.mark.parametrize(
	'result',
	[
		{'type': 'error', 'tokens': {}, 'seconds': 12},
		{'type': 'stopped'},
		{'type': 'done', 'status': 'timeout', 'answer': '', 'success': False},
		{'type': 'done', 'status': 'completed', 'answer': 'Hello', 'decision': 'greeting', 'success': True, 'steps': 0},
	],
)
def test_unanswered_and_non_research_turns_preserve_their_reported_fields(result):
	run, review = split_report({**REPORT, 'result': result}, run_id='recording', build='baseline')
	assert review is None and run.result.completion is None
	assert run.result.model_dump(mode='json', exclude_none=True) == result


@pytest.mark.parametrize(
	'change',
	[
		{'step_limit': STEPS_LIMIT + 1},
		{'timeout_seconds': 0},
		{'turn': 2},
		{'schema_version': 2},
		{'result': {**REPORT['result'], 'success': True}},
		{'result': {'type': 'error', 'seconds': -1}},
		{'result': {'type': 'error', 'cost_usd': float('nan')}},
		{'result': {'type': 'error', 'tokens': {'input': False, 'output': 0}}},
		{'result': {**REPORT['result'], 'evidence': [{'check_id': 1, 'verdict': 'open', 'read_ids': [1]}]}},
		{'timeline': [{'turn': 1, 'search': 1}]},
		{'timeline': [{'turn': 1, 'search': 1, 'read': 1}]},
		{'notes': [{'id': 1, 'check_id': 1, 'kind': 'finding', 'content': 'Missing read', 'read_id': 1}]},
	],
)
def test_invalid_run_is_rejected(change):
	with pytest.raises(ValidationError):
		split_report({**REPORT, **change}, run_id='bad-record', build='baseline')


def test_reviews_can_request_human_attention_and_only_link_public_sources():
	fields = {'run_id': 'r1', 'outcome': 'review', 'note': 'Two undated notices differ.'}
	review = EvaluationReview.model_validate({**fields, 'sources': ['https://campus.test/guide']})
	assert str(review.sources[0]) == 'https://campus.test/guide'
	for url in ('file:///private.txt', 'https://user:password@campus.test/'):
		with pytest.raises(ValidationError):
			EvaluationReview.model_validate({**fields, 'sources': [url]})


@pytest.mark.parametrize(
	'extra',
	[
		{'clarification': {'choices': ['Spring', 'Fall']}},
		{
			'sources': [
				{'url': 'https://example.org/apply', 'title': 'Office', 'location': '', 'kind': 'page', 'excerpt': 'Apply.'}
			],
			'application': {'title': 'Exchange', 'steps': [{'action': 'Apply', 'source': 0, 'due': '2027-04-01'}]},
		},
	],
)
def test_a_recording_keeps_the_clarification_and_the_sources_that_a_student_would_see(extra):
	run, _ = split_report({**REPORT, 'result': REPORT['result'] | extra}, run_id='recording-4', build='baseline')
	saved = json.loads(run.model_dump_json(exclude_none=True))['result']
	assert {name: saved[name] for name in extra} == extra
