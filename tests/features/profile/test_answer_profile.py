"""What an answer says about the profile: which details it used, and which would make it more exact. No Chrome, no paid requests."""

import json

import pytest
from pydantic_ai.models.function import FunctionModel

from app.features.profile.profiles import Profile
from app.research.agents.goals import Goal, understand_goal
from app.research.question import Question
from tests.support.profile import assistant
from tests.support.research import SHUTTLE, approved, reply

SAVED = Profile(name='김하늘', department='영어학부', entry_year=2023, student_group='domestic')


def goal(**fields):
	return SHUTTLE.model_copy(update=fields)


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'used, missing, kept_used, kept_missing',
	[
		(['entry_year', 'department'], ['year_of_study'], ['department', 'entry_year'], ['year_of_study']),
		(['year_of_study'], ['entry_year'], [], []),
		([], ['nationality', 'visa_type'], [], []),
		([], ['commute_mode'], [], []),
	],
	ids=['fits', 'the other way round', 'international-only fields for a domestic student', 'commute mode without commuting'],
)
@pytest.mark.parametrize('scope_check', [True, False])
async def test_a_field_that_does_not_fit_the_profile_is_dropped(scope_check, used, missing, kept_used, kept_missing):
	named = goal(profile_used=used, profile_missing=missing)

	async def respond(messages, info):
		return reply(approved(named) if scope_check else named.model_dump_json())

	intake, _ = await understand_goal(FunctionModel(respond), Question('Credits?', profile=SAVED), scope_check=scope_check)
	result = intake if isinstance(intake, Goal) else intake.goal
	assert (result.profile_used, result.profile_missing) == (kept_used, kept_missing)


def test_the_research_team_hears_what_is_missing_but_not_the_field_names():
	sent = json.loads(
		goal(unknowns=['Which route?'], profile_used=['department'], profile_missing=['entry_year']).research_json()
	)
	assert sent['unknowns'] == ['Which route?', "The student's entry year"]
	assert not [key for key in sent if key.startswith('profile')]


def test_an_answer_keeps_the_details_it_was_based_on_after_the_profile_changes(tmp_path):
	async def driver(question, steps, emit):
		emit(goal(profile_used=['department', 'entry_year'], profile_missing=['year_of_study']))
		return {'type': 'done', 'status': 'completed', 'success': True, 'answer': '130학점이에요.'}

	message = '00000000-0000-4000-8000-000000000001'
	with assistant(tmp_path / 'chat.sqlite3', driver) as client:
		client.patch('/api/profile', json=SAVED.model_dump())
		body = {'message_id': message, 'parent_id': None, 'task': '졸업 학점은?'}
		run = client.post('/api/messages', json=body).json()['run_id']
		client.get(f'/api/runs/{run}/events')
		client.patch('/api/profile', json={'entry_year': 2020})
		(turn,) = client.get(f'/api/messages/{message}').json()['turns']
	assert turn['goal']['profile_used'] == {'department': '영어학부', 'entry_year': 2023}
	assert turn['goal']['profile_missing'] == ['year_of_study']
	assert '김하늘' not in json.dumps(turn, ensure_ascii=False)
