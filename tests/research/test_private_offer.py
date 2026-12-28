"""The public goal may request a portal lookup, never grant access to private data."""

import json
from uuid import uuid4

import pytest
from pydantic_ai.models import override_allow_model_requests

from app.core.database import connect
from app.features.chat.conversations import Conversations
from app.research import run as research_run
from app.research.agents.goals import Goal, browser_task
from app.research.agents.scope_replies import PRIVATE_OFFERS
from app.research.question import Question
from tests.support.research import SHUTTLE, approved, fake_browser, reply


@pytest.mark.asyncio
@pytest.mark.parametrize('scope', [True, False])
@pytest.mark.parametrize('mode', ['only', 'also', None])
async def test_existing_single_goal_call_can_invite_a_student_without_reading_records(monkeypatch, scope, mode):
	goal = SHUTTLE.model_copy(update={'records': mode})
	requests = []

	async def respond(messages, info):
		requests.append(messages)
		return reply(approved(goal) if scope else goal.model_dump_json())

	browser = fake_browser(monkeypatch, respond, allow_chrome=mode != 'only')
	question = Question('Original question', 'ko' if scope else 'en', history=[{'role': 'user', 'text': 'Earlier question'}])
	with override_allow_model_requests(False):
		result = await research_run.drive(question, 3, lambda _: None, scope_check=scope)
	assert len(requests) == 1
	assert result.get('offer') == ('student_records' if mode else None)
	assert 'My BUFS' not in result['answer']
	if mode == 'only':
		assert result['success'] and not browser
		with pytest.raises(ValueError):
			browser_task(question, goal)
	elif mode == 'also':
		assert len(browser) == 1
		assert 'Original question' not in browser[0]['task'] and 'Earlier question' not in browser[0]['task']
		assert goal.research_json() in browser[0]['task'] and 'records' not in goal.research_json()
	else:
		assert 'Original question' in browser[0]['task']


@pytest.mark.asyncio
@pytest.mark.parametrize('language, said', [('ko', '내 e-Class를 확인해야'), ('en', 'I need to check your e-Class')])
async def test_a_goal_about_ones_own_classes_opens_the_eclass_card(monkeypatch, language, said):
	goal = SHUTTLE.model_copy(update={'records': 'only', 'records_on': 'eclass'})

	async def respond(messages, info):
		return reply(goal.model_dump_json())

	fake_browser(monkeypatch, respond, allow_chrome=False)
	with override_allow_model_requests(False):
		result = await research_run.drive(Question('What is due?', language), 3, lambda _: None, scope_check=False)
	assert (result['offer'], result['portal_only']) == ('eclass', True)
	assert said in result['answer']


@pytest.mark.asyncio
@pytest.mark.parametrize('helps', [True, False])
@pytest.mark.parametrize('found', [True, False])
async def test_the_portal_is_offered_only_when_the_web_left_something_open(monkeypatch, helps, found):
	goal = SHUTTLE.model_copy(update={'portal_may_help': helps})

	async def respond(messages, info):
		return reply(approved(goal))

	browser = fake_browser(monkeypatch, respond)
	if not found:
		monkeypatch.setattr(research_run.ResearchAnswer, 'delivery', partly(research_run.ResearchAnswer.delivery))
	with override_allow_model_requests(False):
		result = await research_run.drive(Question('How do I register for courses?'), 3, lambda _: None)
	assert len(browser) == 1 and 'portal_may_help' not in browser[0]['task']
	assert result['completion'] == ('complete' if found else 'partial')
	assert result.get('offer') == ('portal_guide' if helps and not found else None)
	assert 'Previous answer.' in result['answer']


@pytest.mark.asyncio
@pytest.mark.parametrize('found', [True, False])
async def test_an_answer_about_applying_offers_to_do_the_form_together(monkeypatch, found):
	goal = SHUTTLE.model_copy(update={'form_may_help': True, 'portal_may_help': True})

	async def respond(messages, info):
		return reply(approved(goal))

	browser = fake_browser(monkeypatch, respond)
	if not found:
		monkeypatch.setattr(research_run.ResearchAnswer, 'delivery', partly(research_run.ResearchAnswer.delivery))
	with override_allow_model_requests(False):
		result = await research_run.drive(Question('How do I take a leave of absence?'), 3, lambda _: None)
	assert result['offer'] == 'portal_form' and 'Previous answer.' in result['answer']
	assert len(browser) == 1 and 'form_may_help' not in browser[0]['task']


def partly(delivery):
	return lambda self, memory, success, language: delivery(self, memory, False, language)


def test_an_answer_with_a_portal_offer_stays_in_the_conversation(tmp_path):
	store = Conversations(connect(tmp_path / 'messages.db'))
	try:
		first = store.submit('owner', str(uuid4()), None, 'How do I register for courses?', 2)
		done = {'type': 'done', 'offer': 'portal_guide', 'completion': 'partial', 'decision': 'answer', 'answer': 'In February.'}
		store.finish(first.run_id, done)
		second = store.submit('owner', str(uuid4()), first.message_id, 'And for freshmen?', 3)
		assert 'In February.' in store.question('owner', second, 'And for freshmen?', 'en').prompt()
	finally:
		store.close()


@pytest.mark.parametrize('offer', sorted(PRIVATE_OFFERS))
def test_offer_turn_is_saved_but_original_does_not_reenter_model_history(tmp_path, offer):
	store = Conversations(connect(tmp_path / 'messages.db'))
	try:
		first = store.submit('owner', str(uuid4()), None, 'Only in saved public chat', 2)
		store.finish(first.run_id, {'type': 'done', 'offer': offer, 'decision': 'answer', 'answer': 'Open My BUFS.'})
		assert store.snapshot('owner', first.message_id)['turns'][0]['task'] == 'Only in saved public chat'
		second = store.submit('owner', str(uuid4()), first.message_id, 'Next question', 3)
		question = store.question('owner', second, 'Next question', 'en')
		assert 'Only in saved public chat' not in question.prompt()
		assert 'Only in saved public chat' not in question.prompt(for_browser=True)
	finally:
		store.close()


@pytest.mark.parametrize('completed', [True, False])
def test_followup_can_reuse_the_public_objective_of_a_mixed_request(tmp_path, completed):
	store = Conversations(connect(tmp_path / 'mixed.db'))
	try:
		first = store.submit('owner', str(uuid4()), None, 'First my timetable, then the shuttle', 2)
		store.save_goal(first.run_id, json.dumps({**SHUTTLE.model_dump(), 'timetable': 'also'}))
		result = {'type': 'done', 'offer': 'my_bufs', 'decision': 'answer', 'answer': 'Shuttle information.'}
		store.finish(first.run_id, result if completed else {'type': 'interrupted'})
		second = store.submit('owner', str(uuid4()), first.message_id, 'And the weekend?', 3)
		question = store.question('owner', second, 'And the weekend?', 'en')
		assert SHUTTLE.objective in question.prompt()
		assert (SHUTTLE.objective in question.prompt(for_browser=True)) == completed
		assert 'First my timetable' not in question.prompt() + question.prompt(for_browser=True)
	finally:
		store.close()


def test_public_goal_stays_compatible():
	assert 'timetable' not in Goal.model_json_schema()['properties']
	assert Goal.model_validate_json(SHUTTLE.model_dump_json()).records is None
