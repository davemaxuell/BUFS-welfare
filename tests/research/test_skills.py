"""What a skill adds to the usual prompts and which card a site opens, and that nothing else changes. No paid requests."""

import json
import math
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
from app.research.search import public_search
from app.research.skills import NAMES, ROADMAP, SITE_NAMES, SITES, SKILLS, called, card_of, for_intake
from tests.support.research import (
	SHUTTLE,
	approved,
	fake_browser,
	offline,  # noqa: F401  (a fixture for every test here)
	reply,
)

SAVED = Profile(name='김하늘', department='영어학부', year_of_study='2', interests=('scholarships',), note='집안 사정이 어려워요')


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


def test_a_roadmap_needs_the_key_for_the_wider_web_and_stays_one_while_its_searches_are_used_up(monkeypatch):
	assert called('@roadmap Marketer in Japan') is None, 'without it the message is an ordinary question'
	monkeypatch.setattr(public_search, 'credentials', lambda: 'made-up-key')
	monkeypatch.setattr(public_search, '_tavily_rests_until', math.inf)
	assert called('@roadmap Marketer in Japan') is called('@로드맵') is ROADMAP
	assert called('/roadmap') is None and card_of('@roadmap') is None
	assert Question('3rd year', goes_on_with=('@roadmap Marketer in Japan',)).wants_roadmap
	assert not Question('/summary the roadmap').wants_roadmap


def test_the_page_offers_every_skill_and_site_under_the_same_names():
	page = (config.FRONTEND / 'features' / 'chat' / 'skills.js').read_text(encoding='utf-8')
	offered = re.findall(r"{ ko: '([^']+)', en: '([^']+)', icon", page)
	skills = [tuple(f'/{name}' for name in skill.names) for skill in SKILLS]
	tools = [tuple(f'@{name}' for name in tool.names) for tool in (*SITES, ROADMAP)]
	# Only the page knows the deadlines and the row that leads from one list to the other.
	assert offered == [*skills, ('/마감', '/deadlines'), *tools, ('@', '@')]
	earlier = re.findall(r"'(/[^']+)'", ' '.join(re.findall(r'once: \[(.+?)\]', page)))
	assert earlier == [f'/{name}' for site in SITES for name in site.once]
	assert len(NAMES) == 2 * len((*SKILLS, ROADMAP)) and not NAMES.keys() & SITE_NAMES.keys(), 'two of them share a name'
	assert len(SITE_NAMES) == sum(len({*site.names}) + len(site.once) for site in SITES), 'two sites share a name'


@pytest.mark.asyncio
@pytest.mark.parametrize('scope_check', [True, False])
async def test_a_skill_only_adds_to_the_end_and_a_reader_never_hears_of_it(monkeypatch, scope_check):
	monkeypatch.setattr(goals, '_now', lambda: 'Now')
	monkeypatch.setattr(public_search, 'credentials', lambda: 'made-up-key')
	for skill in (*SKILLS, ROADMAP):
		name = f'{skill.sign}{skill.names[0]}'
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


@pytest.mark.parametrize(
	('message', 'card'),
	[
		('@학생포털', 'student_records'),
		('@Portal how many credits are left?', 'student_records'),
		('@e-class\n이번 주에 뭐 있어?', 'eclass'),
		('@도서관', 'library'),
		(' @study-rooms ', 'study_rooms'),
		# Saved chats hold the names from before "@".
		('/과제 이번 주에 뭐 있어?', 'eclass'),
		('/eclass', 'eclass'),
		('/library', 'library'),
	],
)
def test_a_message_opens_the_card_of_the_site_it_begins_with(message, card):
	assert card_of(message) == card and Question(message).skill is None


@pytest.mark.parametrize(
	'message', ['', '@', '@없는이름', '@학생포털에서 학점 확인', '남은 학점 @학생포털', '@summary', '/portal', '/summary']
)
def test_every_other_message_opens_no_card(message):
	assert card_of(message) is None


@pytest.mark.asyncio
@pytest.mark.parametrize('name', ['/library', '@library', '@study-rooms'])
async def test_words_that_a_card_cannot_be_asked_make_an_ordinary_question(monkeypatch, name):
	monkeypatch.setattr(goals, '_now', lambda: 'Now')
	book = Question(f'{name} is "Kafka on the Shore" there?')
	assert card_of(book.text) is None
	assert (await intake(book, True)).endswith('Now')
	assert name not in goals.browser_task(book, SHUTTLE).replace(book.text.replace('"', '\\"'), '')


def test_the_wording_speaks_of_fields_that_the_agents_have():
	intake = ' '.join(for_intake(skill) for skill in (*SKILLS, ROADMAP))
	for field in ('start', 'records', 'profile_used', 'unknowns', 'clarification', 'profile_missing', 'constraints'):
		assert re.search(rf'\b{field}\b', intake) and field in goals.Goal.model_fields
	assert 'the field application' in NAMES['/checklist'].reply and 'application' in Reply.model_fields


def test_a_retry_still_ends_with_why_it_comes_again():
	again = goals.browser_task(Question('/요약 셔틀', retry=True), SHUTTLE)
	assert again.endswith(goals.RETRY_NOTE)


@pytest.mark.asyncio
@pytest.mark.parametrize('scope_check', [True, False])
@pytest.mark.parametrize(
	('message', 'language', 'card', 'said'),
	[
		('@학생포털 남은 학점', 'ko', 'student_records', '학생포털에서'),
		('@e-Class 이번 주 뭐 있어?', 'ko', 'eclass', '내 e-Class'),
		('/library', 'en', 'library', 'your library account'),
		('@study-rooms', 'en', 'study_rooms', 'Free study rooms'),
	],
)
async def test_a_card_opens_without_asking_a_model(monkeypatch, message, language, card, said, scope_check):
	fake_browser(monkeypatch, lambda *_: pytest.fail('A model was asked'), allow_chrome=False)
	steps = []
	question = Question(message, language)
	result = await research_run.drive(question, 3, steps.append, scope_check=scope_check, limits=RunLimits())
	assert (result['type'], result['status'], result['offer'], result['portal_only']) == ('done', 'completed', card, True)
	assert said in result['answer'] and result['cost_usd'] == 0 and not steps
	assert json.dumps(result) and result['scope_checked'] is False
