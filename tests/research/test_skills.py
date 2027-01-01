"""What a skill adds to the usual prompts, and that nothing else changes. No paid requests."""

import json
import re

import pytest
from pydantic_ai.models.function import FunctionModel

from app import config
from app.features.profile.profiles import Profile
from app.research import run as research_run
from app.research.agents import goals
from app.research.agents.team import Reply
from app.research.limits import RunLimits
from app.research.question import Question
from app.research.skills import NAMES, SKILLS, called, card_of, for_intake
from tests.support.research import (
	SHUTTLE,
	approved,
	fake_browser,
	offline,  # noqa: F401  (a fixture for every test here)
	reply,
)

SAVED = Profile(name='김하늘', department='영어학부', year_of_study='2', interests=('scholarships',), note='집안 사정이 어려워요')
ANSWERS = [skill for skill in SKILLS if not skill.card]


async def intake(question, scope_check):
	"""The whole instructions that the intake gets."""
	seen = []

	async def respond(messages, info):
		seen.append(messages[0].instructions)
		return reply(approved(SHUTTLE) if scope_check else SHUTTLE.model_dump_json())

	await goals.understand_goal(FunctionModel(respond), question, scope_check=scope_check)
	return seen[0]


@pytest.mark.parametrize('message', ['/요약', '/summary', '  /Summary the notice', '/요약\nhttps://www.bufs.ac.kr/notice/1'])
def test_a_message_calls_a_skill_with_its_first_word(message):
	assert called(message) is NAMES['/summary']


@pytest.mark.parametrize(
	'message', ['', ' ', '/', '/ 요약', '요약', '요약해 줘', '/요약해줘', '공지를 /요약', '/없는이름 장학금']
)
def test_every_other_message_is_an_ordinary_question(message):
	assert called(message) is None


def test_the_page_offers_every_skill_under_the_same_names():
	page = (config.FRONTEND / 'features' / 'chat' / 'skills.js').read_text(encoding='utf-8')
	offered = set(re.findall(r"{ ko: '([^']+)', en: '([^']+)', icon", page))
	assert offered == {skill.names for skill in SKILLS} | {('마감', 'deadlines')}, 'only the page knows the deadlines'
	assert len(NAMES) == 2 * len(SKILLS), 'two skills share a name'


@pytest.mark.asyncio
@pytest.mark.parametrize('scope_check', [True, False])
async def test_a_skill_only_adds_to_the_end_and_a_reader_never_hears_of_it(monkeypatch, scope_check):
	monkeypatch.setattr(goals, '_now', lambda: 'Now')
	for skill in ANSWERS:
		name = f'/{skill.names[0]}'
		usual, question = (Question(f'{word} 셔틀', 'ko', profile=SAVED) for word in ('/뭐든', name))
		plain = await intake(usual, scope_check)
		assert plain.endswith('Now')
		_, _, added = (await intake(question, scope_check)).partition(plain)
		assert skill.goal in added and skill.reply not in added
		plain = goals.browser_task(usual, SHUTTLE).replace('/뭐든', name)
		assert '영어학부' not in plain
		_, _, added = goals.browser_task(question, SHUTTLE).partition(plain)
		assert skill.reply in added and skill.goal not in added
		assert ('영어학부' in added) == skill.compares and not {'김하늘', '집안 사정이 어려워요'} & set(re.split('"', added))
		assert goals.reader_task(question, SHUTTLE) == goals.reader_task(usual, SHUTTLE)


@pytest.mark.asyncio
async def test_words_that_a_card_cannot_be_asked_make_an_ordinary_question(monkeypatch):
	monkeypatch.setattr(goals, '_now', lambda: 'Now')
	assert card_of('/library') == 'library' and card_of('/과제 이번 주에 뭐 있어?') == 'eclass'
	book = Question('/library is "Kafka on the Shore" there?')
	assert card_of(book.text) is None and card_of('/summary') is None
	assert (await intake(book, True)).endswith('Now')
	assert '/library' not in goals.browser_task(book, SHUTTLE).replace(book.text.replace('"', '\\"'), '')


def test_the_wording_speaks_of_fields_that_the_agents_have():
	intake = ' '.join(for_intake(skill) for skill in ANSWERS)
	for field in ('start', 'records', 'profile_used', 'unknowns', 'clarification', 'profile_missing'):
		assert re.search(rf'\b{field}\b', intake) and field in goals.Goal.model_fields
	assert 'the field application' in NAMES['/checklist'].reply and 'application' in Reply.model_fields


def test_a_retry_still_ends_with_why_it_comes_again():
	again = goals.browser_task(Question('/요약 셔틀', retry=True), SHUTTLE)
	assert again.endswith(goals.RETRY_NOTE)


@pytest.mark.asyncio
@pytest.mark.parametrize('scope_check', [True, False])
@pytest.mark.parametrize(
	('message', 'language', 'card', 'said'),
	[('/과제 이번 주 뭐 있어?', 'ko', 'eclass', '내 e-Class'), ('/library', 'en', 'library', 'your library account')],
)
async def test_a_card_opens_without_asking_a_model(monkeypatch, message, language, card, said, scope_check):
	fake_browser(monkeypatch, lambda *_: pytest.fail('A model was asked'), allow_chrome=False)
	steps = []
	question = Question(message, language)
	result = await research_run.drive(question, 3, steps.append, scope_check=scope_check, limits=RunLimits())
	assert (result['type'], result['status'], result['offer'], result['portal_only']) == ('done', 'completed', card, True)
	assert said in result['answer'] and result['cost_usd'] == 0 and not steps
	assert json.dumps(result) and result['scope_checked'] is False
