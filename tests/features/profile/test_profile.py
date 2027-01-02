"""The saved profile: its API and storage, and the one place it reaches a model. No Chrome and no paid requests."""

import json
from contextlib import closing

import pytest
from pydantic_ai.models.function import FunctionModel

from app.core import web_policy
from app.core.database import connect
from app.features.chat.conversations import Conversations
from app.features.profile.profiles import Profile
from app.features.profile.store import Profiles
from app.research.agents.goals import browser_task, understand_goal
from app.research.question import Question
from tests.support.chat_page import assert_absent_from_disk
from tests.support.profile import assistant
from tests.support.research import (
	SHUTTLE,
	approved,
	offline,  # noqa: F401  (a fixture for every test here)
	reply,
)

BLANK = {
	**dict.fromkeys(
		(
			'name',
			'avatar_color',
			'avatar_icon',
			'department',
			'second_major',
			'entry_year',
			'expected_graduation',
			'year_of_study',
			'enrollment_status',
			'student_group',
			'nationality',
			'visa_type',
			'housing',
			'commute_mode',
			'note',
		)
	),
	**{
		field: []
		for field in (
			'academic_track',
			'current_focus',
			'interests',
			'target_countries',
			'languages_spoken',
			'languages_to_learn',
			'language_tests',
		)
	},
}
FILLED = {
	'name': '김하늘',
	'avatar_color': 'navy',
	'avatar_icon': 'cap',
	'department': '영어전공',
	'second_major': 'AI빅데이터전공',
	'entry_year': 2024,
	'expected_graduation': '2028-02',
	'year_of_study': '3',
	'enrollment_status': 'enrolled',
	'academic_track': ['teaching', 'linked_micro'],
	'student_group': 'international',
	'nationality': 'Vietnam',
	'visa_type': 'D-2',
	'housing': 'commuting',
	'commute_mode': 'shuttle',
	'current_focus': ['scholarships', 'exchange'],
	'interests': ['study_abroad', 'volunteering'],
	'target_countries': ['Japan', 'South Korea'],
	'languages_spoken': ['Vietnamese', 'Korean'],
	'languages_to_learn': ['Japanese'],
	'language_tests': ['TOPIK 4', 'TOEIC 800+'],
	'note': 'TOPIK 4급이에요',
}


def test_a_profile_is_private_to_its_browser_and_survives_a_restart_until_cleared(tmp_path):
	database = tmp_path / 'chat.sqlite3'
	with assistant(database) as client:
		token = client.cookies[web_policy.COOKIE]
		assert client.get('/api/profile').json() == BLANK
		saved = client.patch('/api/profile', json=FILLED)
		assert saved.status_code == 200 and saved.json() == FILLED and saved.headers['cache-control'] == 'no-store'
		assert client.get('/api/profile').json() == FILLED

		client.cookies.clear()
		client.get('/')
		assert client.get('/api/profile').json() == BLANK

	with assistant(database) as client:
		client.cookies.clear()
		client.cookies.set(web_policy.COOKIE, token)
		assert client.get('/api/profile').json() == FILLED
		assert client.request('DELETE', '/api/conversations', headers={'content-type': 'application/json'}).status_code == 204
		assert client.get('/api/profile').json() == FILLED, 'deleting chats keeps the profile'
		assert client.patch('/api/profile', json=BLANK).json() == BLANK

	store = Conversations(connect(database))
	assert store.db.execute('SELECT COUNT(*) FROM profiles').fetchone()[0] == 0
	store.close()


def test_a_cleared_profile_is_off_the_disk_at_once(tmp_path):
	with closing(connect(tmp_path / 'chat.sqlite3')) as db:
		profiles = Profiles(db)
		profiles.save('o', Profile(note='지울 메모'))
		profiles.save('o', Profile())
		assert_absent_from_disk(tmp_path, '지울 메모'.encode())


def test_text_is_tidied_and_only_the_named_fields_change(tmp_path):
	with assistant(tmp_path / 'chat.sqlite3') as client:
		client.patch('/api/profile', json=FILLED)
		saved = client.patch('/api/profile', json={'name': '  Ha\n\n neul  ', 'department': ' \t '}).json()
		assert saved == {**FILLED, 'name': 'Ha neul', 'department': None}
		twice = {'interests': ['careers', 'careers'], 'languages_spoken': [' Korean ', 'Korean'], 'note': ' '}
		assert client.patch('/api/profile', json=twice).json() == {
			**saved,
			'note': None,
			'interests': ['careers'],
			'languages_spoken': ['Korean'],
		}


@pytest.mark.parametrize(
	'body',
	[
		{'nickname': 'x'},
		{'avatar_color': 'neon'},
		{'avatar_icon': 'unicorn'},
		{'year_of_study': '5'},
		{'enrollment_status': 'dropped'},
		{'housing': 'castle'},
		{'student_group': 'alumni'},
		{'name': 'n' * 31},
		{'department': 'd' * 61},
		{'second_major': 'd' * 61},
		{'student_group': 'international', 'nationality': 'n' * 41},
		{'student_group': 'domestic', 'nationality': 'Vietnam'},
		{'student_group': 'domestic', 'visa_type': 'D-2'},
		{'student_group': 'international', 'visa_type': 'E-7'},
		{'entry_year': True},
		{'entry_year': '2024'},
		{'entry_year': 1989},
		{'expected_graduation': '2028-05'},
		{'expected_graduation': 'next year'},
		{'academic_track': ['unknown']},
		{'housing': 'dormitory', 'commute_mode': 'shuttle'},
		{'housing': 'commuting', 'commute_mode': 'helicopter'},
		{'current_focus': ['party']},
		{'target_countries': [' ']},
		{'target_countries': [f'Country {i}' for i in range(6)]},
		{'interests': ['gambling']},
		{'interests': 'careers'},
		{'languages_spoken': [' ']},
		{'languages_spoken': ['l' * 41]},
		{'languages_to_learn': [f'Language {i}' for i in range(9)]},
		{'language_tests': [' ']},
		{'language_tests': ['t' * 41]},
		{'language_tests': [f'Test {i}' for i in range(7)]},
		{'note': 'n' * 201},
		{'name': '\ud800'},
		['name'],
		'name',
		None,
	],
)
def test_an_invalid_profile_is_refused_without_echoing_it_or_changing_anything(tmp_path, body):
	with assistant(tmp_path / 'chat.sqlite3') as client:
		client.patch('/api/profile', json=FILLED)
		response = client.patch('/api/profile', content=json.dumps(body), headers={'content-type': 'application/json'})
		assert response.status_code == 400
		assert response.json() == {'message': 'That profile could not be saved. Check each field.'}
		assert client.get('/api/profile').json() == FILLED


def test_a_nationality_goes_with_being_an_international_student(tmp_path):
	with assistant(tmp_path / 'chat.sqlite3') as client:
		assert client.patch('/api/profile', json={'nationality': 'Vietnam'}).status_code == 400
		assert client.patch('/api/profile', json={'visa_type': 'D-2'}).status_code == 400
		assert client.patch('/api/profile', json={'commute_mode': 'shuttle'}).status_code == 400
		client.patch('/api/profile', json=FILLED)
		domestic = client.patch('/api/profile', json={'student_group': 'domestic'}).json()
		assert domestic['nationality'] is None and domestic['visa_type'] is None
		dorm = client.patch('/api/profile', json={'housing': 'dormitory'}).json()
		assert dorm['commute_mode'] is None


def test_the_profile_needs_the_browser_cookie_and_a_json_request(tmp_path):
	with assistant(tmp_path / 'chat.sqlite3') as client:
		assert client.patch('/api/profile', content=b'{}', headers={'content-type': 'text/plain'}).status_code == 415
		client.cookies.clear()
		assert client.get('/api/profile').status_code == 401
		assert client.patch('/api/profile', json=FILLED).status_code == 401


def test_each_run_carries_the_profile_as_it_is_then(tmp_path):
	asked = []

	async def driver(question, steps, emit):
		asked.append(question.profile)
		return {'type': 'done', 'answer': 'Done.'}

	with assistant(tmp_path / 'chat.sqlite3', driver) as client:

		def ask(message_id, parent=None):
			body = {'message_id': message_id, 'parent_id': parent, 'task': 'Scholarships?'}
			receipt = client.post('/api/messages', json=body).json()
			client.get(f'/api/runs/{receipt["run_id"]}/events')

		first = '00000000-0000-4000-8000-000000000001'
		ask(first)
		client.patch('/api/profile', json=FILLED)
		ask('00000000-0000-4000-8000-000000000002', first)
	assert asked == [Profile(), Profile(**FILLED)]


async def intake(question):
	seen = []

	async def respond(messages, info):
		seen.extend(messages)
		return reply(approved(SHUTTLE))

	assessment, _ = await understand_goal(FunctionModel(respond), question)
	(request,) = seen
	return assessment, [part.content for part in request.parts], request.instructions


@pytest.mark.asyncio
async def test_intake_sees_the_facts_and_never_the_name():
	question = Question('Can I apply?', profile=Profile(**FILLED))
	assessment, parts, instructions = await intake(question)
	(sent,) = [part for part in parts if part.startswith('student_profile (JSON)\n')]
	hidden = {'name', 'avatar_color', 'avatar_icon'}
	assert json.loads(sent.split('\n', 1)[1]) == {key: value for key, value in FILLED.items() if key not in hidden}
	assert FILLED['name'] not in ''.join(parts) + instructions
	task = browser_task(question, assessment)
	assert not any(str(value) in task for value in (FILLED['name'], FILLED['department'], 'international', FILLED['note']))


@pytest.mark.asyncio
@pytest.mark.parametrize('profile', [Profile(), Profile(name='김하늘', avatar_color='navy', avatar_icon='cap')])
async def test_without_facts_the_request_has_no_profile_part(profile):
	_, parts, _ = await intake(Question('Can I apply?', profile=profile))
	assert not any(part.startswith('student_profile') for part in parts)


def test_a_profile_saved_before_the_newer_details_still_opens(tmp_path):
	database = tmp_path / 'chat.sqlite3'
	with assistant(database) as client:
		client.patch('/api/profile', json={'name': '하늘'})
	store = Conversations(connect(database))
	old = {
		**dict.fromkeys(('entry_year', 'year_of_study', 'student_group', 'nationality')),
		'name': '하늘',
		'department': '영어학부',
	}
	with store.db:
		store.db.execute('UPDATE profiles SET profile = ?', (json.dumps(old),))
	(token,) = store.db.execute('SELECT * FROM profiles').fetchone()[:1]
	store.close()
	assert Profile.model_validate(old) == Profile(name='하늘', department='영어학부') and token


def test_only_what_is_empty_can_be_asked_for():
	assert Profile().lacks('interests') and Profile().lacks('languages_to_learn') and Profile().lacks('language_tests')
	assert Profile().lacks('second_major') and Profile().lacks('enrollment_status') and Profile().lacks('housing')
	assert Profile().lacks('expected_graduation') and Profile().lacks('academic_track') and Profile().lacks('current_focus')
	assert Profile().lacks('target_countries')
	assert not Profile(interests=['careers']).lacks('interests')
	assert not Profile().lacks('nationality') and Profile(student_group='international').lacks('nationality')
	assert not Profile().lacks('visa_type') and Profile(student_group='international').lacks('visa_type')
	assert not Profile().lacks('commute_mode') and Profile(housing='commuting').lacks('commute_mode')
	assert Profile(name='하늘', avatar_color='navy', avatar_icon='cap').facts() == {}
