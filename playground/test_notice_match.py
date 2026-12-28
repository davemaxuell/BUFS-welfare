"""Which notices are marked as meant for a student or close to their interests. The model is always a stand-in here."""

import asyncio
import json
from datetime import date, datetime, timedelta

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart
from pydantic_ai.models.function import FunctionModel
from starlette.testclient import TestClient

import server
from notices import Matcher
from notices._match import Chosen, ask_gemini
from notices._state import KST, Digest, Pick, Post, State, writing

NOW = datetime(2026, 12, 22, 12, tzinfo=KST)
SENIOR = {'year_of_study': '4', 'student_group': 'domestic'}


def pick(n, audience, *, title=None, deadline=None):
	return Pick(
		post=Post(key=f'fake.a:{n}', board='fake.a', native_id=str(n), title=title or f'공지 {n}', posted=date(2026, 12, 20)),
		digest=Digest(for_students=True, importance=5, audience=audience, title_en=f'Notice {n}', deadline=deadline),
		fingerprint='f',
		seen_at=NOW,
		placed=True,
	)


def keep(home, *picks):
	with writing(home) as writer:
		writer.apply(lambda state: State(lineup=list(picks)))


class Model:
	"""Marks the notices whose keys it was told to, and records what it was asked."""

	def __init__(self, *marks, suits=()):
		self.marks = Chosen(keys=list(marks), suits=list(suits))
		self.asked = []
		self.down = False

	async def __call__(self, facts, picks, today):
		self.asked.append((facts, [p.post.key for p in picks]))
		await asyncio.sleep(0.01)
		if self.down:
			raise TimeoutError
		return self.marks


def fits(matcher, facts, now=NOW):
	return list(asyncio.run(matcher.labels(facts, now)))


def test_a_notice_is_compared_once_for_the_same_details(tmp_path):
	keep(tmp_path, pick(1, '전체 재학생'), pick(2, '4학년'))
	model = Model('fake.a:2', 'fake.a:404')
	matcher = Matcher(tmp_path, model)

	assert fits(matcher, SENIOR) == ['fake.a:2']
	assert fits(matcher, dict(reversed(SENIOR.items()))) == ['fake.a:2']
	assert model.asked == [(SENIOR, ['fake.a:1', 'fake.a:2'])]


def test_a_notice_for_the_student_wins_over_one_they_would_like(tmp_path):
	keep(tmp_path, pick(1, '전체 재학생'), pick(2, '4학년'), pick(3, '전체 재학생'))
	matcher = Matcher(tmp_path, Model('fake.a:2', suits=['fake.a:2', 'fake.a:3']))
	labels = asyncio.run(matcher.labels(SENIOR | {'interests': ['careers']}, NOW))
	assert labels == {'fake.a:2': 'group', 'fake.a:3': 'interest'}


def test_only_a_new_or_reworded_notice_is_asked_about_again(tmp_path):
	keep(tmp_path, pick(1, '전체 재학생'), pick(2, '4학년'))
	model = Model('fake.a:2', 'fake.a:3')
	matcher = Matcher(tmp_path, model)
	fits(matcher, SENIOR)

	keep(tmp_path, pick(3, '졸업예정자'), pick(1, '1학년'), pick(2, '4학년'))
	assert fits(matcher, SENIOR) == ['fake.a:3', 'fake.a:2']
	assert model.asked[1:] == [(SENIOR, ['fake.a:3', 'fake.a:1'])]


def test_other_details_are_a_question_of_their_own(tmp_path):
	keep(tmp_path, pick(1, '4학년'))
	model = Model('fake.a:1')
	matcher = Matcher(tmp_path, model)
	fits(matcher, SENIOR)
	fits(matcher, {'year_of_study': '1'})
	assert [facts for facts, _ in model.asked] == [SENIOR, {'year_of_study': '1'}]


@pytest.mark.parametrize('facts, picks', [({}, [pick(1, '4학년')]), (SENIOR, [])])
def test_nothing_to_compare_asks_nothing(tmp_path, facts, picks):
	keep(tmp_path, *picks)
	model = Model('fake.a:1')
	assert fits(Matcher(tmp_path, model), facts) == []
	assert model.asked == []


def test_a_closed_notice_is_neither_asked_about_nor_marked(tmp_path):
	keep(tmp_path, pick(1, '4학년', deadline=NOW.date()), pick(2, '4학년'))
	model = Model('fake.a:1', 'fake.a:2')
	matcher = Matcher(tmp_path, model)
	assert fits(matcher, SENIOR) == ['fake.a:1', 'fake.a:2']
	assert fits(matcher, SENIOR, NOW + timedelta(days=1)) == ['fake.a:2']
	assert len(model.asked) == 1


def test_a_failure_marks_nothing_new_and_is_asked_again(tmp_path):
	keep(tmp_path, pick(1, '4학년'))
	model = Model('fake.a:1', 'fake.a:2')
	matcher = Matcher(tmp_path, model)
	fits(matcher, SENIOR)
	keep(tmp_path, pick(1, '4학년'), pick(2, '4학년'))

	model.down = True
	assert fits(matcher, SENIOR) == ['fake.a:1']
	model.down = False
	assert fits(matcher, SENIOR) == ['fake.a:1', 'fake.a:2']


def test_two_tabs_at_once_pay_for_one_answer(tmp_path):
	keep(tmp_path, pick(1, '4학년'))
	model = Model('fake.a:1')
	matcher = Matcher(tmp_path, model)

	async def both():
		return await asyncio.gather(matcher.labels(SENIOR, NOW), matcher.labels(SENIOR, NOW))

	assert asyncio.run(both()) == [{'fake.a:1': 'group'}, {'fake.a:1': 'group'}]
	assert len(model.asked) == 1


def test_the_model_sees_the_details_and_each_audience(monkeypatch):
	import browser_use

	seen = []

	def reply(messages, info):
		seen.append(messages[0].parts[0].content)
		return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, {'keys': ['fake.a:2'], 'suits': ['fake.a:1']})])

	class Chat:
		def __init__(self, name):
			pass

		def pydantic_model(self):
			return FunctionModel(reply)

	monkeypatch.setattr(browser_use, 'ChatGoogle', Chat, raising=False)
	picks = [pick(1, '전체 재학생'), pick(2, '외국인 유학생', title='비자 안내')]
	chosen = asyncio.run(ask_gemini({'nationality': '베트남'}, picks, NOW.date()))
	assert (chosen.keys, chosen.suits) == (['fake.a:2'], ['fake.a:1'])
	assert '{"nationality": "베트남"}' in seen[0]
	assert 'fake.a:2 | 외국인 유학생 | 비자 안내' in seen[0]


def test_the_route_answers_from_this_browsers_profile_without_the_name(tmp_path):
	async def driver(question, steps, emit):
		raise AssertionError('no question is asked here')

	home = tmp_path / 'notices'
	keep(home, pick(1, '4학년'))
	model = Model('fake.a:1')
	app = server.build_app(database=tmp_path / 'chat.sqlite', driver=driver)
	app.state.keepers = ()
	app.state.matcher = Matcher(home, model)
	with TestClient(app, base_url='http://127.0.0.1') as client:
		assert client.get('/api/notices/mine').status_code == 401
		client.get('/')
		assert client.get('/api/notices/mine').json() == {'labels': {}}
		assert model.asked == []
		profile = {'name': '민지', 'year_of_study': '4'}
		assert client.patch('/api/profile', content=json.dumps(profile), headers={'content-type': 'application/json'}).is_success
		assert client.get('/api/notices/mine').json() == {'labels': {'fake.a:1': 'group'}}
	assert model.asked == [({'year_of_study': '4'}, ['fake.a:1'])]


def test_the_order_of_the_interests_costs_no_second_request(tmp_path):
	keep(tmp_path, pick(1, '전체 재학생'))
	model = Model(suits=['fake.a:1'])
	matcher = Matcher(tmp_path, model)
	for interests in (['careers', 'contests'], ['contests', 'careers']):
		assert asyncio.run(matcher.labels({'interests': interests}, NOW)) == {'fake.a:1': 'interest'}
	assert len(model.asked) == 1
