"""A roadmap from the message to the delivery, with scripted agents. Nothing asks a model or the network."""

import json
import math
import re
import threading
from datetime import date, datetime

import pytest
from pydantic_ai.models.function import FunctionModel

from app import config
from app.core.ai.model import FLASH
from app.core.clock import KST
from app.core.database import connect
from app.core.spending import DailyLimitReached, DailyLimits, Spending
from app.features.profile.profiles import Profile
from app.research import run as research_run
from app.research.agents import goals
from app.research.agents import roadmap as agents
from app.research.evidence.roadmap_check import Period, calendar, settle, unstated
from app.research.limits import RunLimits
from app.research.question import Question
from app.research.search import public_search, source_directory
from app.tools.public_sites.sources import Source
from tests.support.research_world import NOTHING, SITE, World, page, picture
from web_tools.search import Hit, SearchError, SearchResults

TODAY = datetime(2027, 1, 4, 10, 40, tzinfo=KST)
LANGUAGE = '일본 기업 공고 12곳 중 9곳이 JLPT N2 이상을 요구합니다'
HIRING = '신입 채용은 졸업 전년도 3월에 시작합니다'
COURSE = '3학년 | 1학기 | 전공선택 | 일본마케팅론 | 3학점'
ABROAD = '2026학년도 해외 인턴십 신청: 2026. 4. 10.까지'
CAMP = '취업 캠프 신청: 2027. 1. 20.까지'
# Two pages that every run knows, by their names in the directory.
MICRO, JOBS = '마이크로전공 안내', '취업·현장실습공지'
ADDRESSES = {link['name']: link['url'] for links in source_directory.sections().values() for link in links}


def found(*facts):
	"""What a reader reports, as pairs of a check and the words of the page."""
	rows = [{'check_id': check, 'part': 1, 'quote': quote, 'fact': quote} for check, quote in facts]
	return {'findings': rows, 'settles': [], 'follow': [], 'needs_browser': None}


def need(finding_ids, name='JLPT N2', detail='일본 기업 대부분이 요구해요.', required=True):
	return {'name': name, 'detail': detail, 'finding_ids': finding_ids, 'required': required}


def offer(title, finding_ids, what='이 목표에 도움이 돼요.', needs=(1,)):
	return {'title': title, 'what': what, 'needs': list(needs), 'finding_ids': finding_ids}


def item(title, period=1, *, lane='skills', why='꼭 필요해요.', needs=(1,), offer=None, finding_ids=(), deadline=None):
	return {
		'period': period,
		'lane': lane,
		'title': title,
		'why': why,
		'needs': list(needs),
		'offer': offer,
		'finding_ids': list(finding_ids),
		'deadline': deadline,
	}


def plan(*items, **fields):
	usual = {
		'goal': '일본 마케터',
		'have': ['일본어 전공'],
		'reason': '일본어는 충분하고, 실무 경험이 부족해요.',
		'fit': 'enough',
		'other_ways': [],
		'graduation': 5,
		'items': list(items),
		'assumed': [],
		'summary': '지금 가진 일본어에서 시작해요.',
	}
	return usual | fields


def shown(text, name):
	"""A named part of what an agent was shown."""
	return json.loads(text.split(f'{name} (JSON)\n')[1].split('\n\n')[0])


def finding(text, words):
	"""The number under which an agent sees the finding with these words."""
	rows = shown(text, 'Findings')
	return next(row['finding_id'] for row in rows if words in row.get('quote', row.get('source', '')))


class Careers(World):
	"""The web says what the goal asks for, and two pages of BUFS help with it. Every agent does the obvious thing."""

	def __init__(self, monkeypatch, *, bufs=(('course', COURSE), ('abroad', ABROAD)), **options):
		course, programme = bufs
		pages = {
			'jobs': page('jobs', f'{LANGUAGE}\n{HIRING}'),
			ADDRESSES[MICRO]: page(*course),
			ADDRESSES[JOBS]: page(*programme),
		}
		start = {'open': [], 'searches': [{'check_id': 1, 'query': 'マーケター 新卒', 'source': 'Web', 'language': 'ja'}]}
		checks = ('What do employers ask for?', 'Which courses teach it?', 'Which programmes help?')
		super().__init__(monkeypatch, pages, checks=checks, start=start, constraints=['3학년', '일본어과'], **options)
		self.web = []
		monkeypatch.setattr(public_search, 'credentials', lambda: 'made-up-key')
		monkeypatch.setattr(public_search, 'tavily_search', self.search_web)
		monkeypatch.setattr(agents, 'seoul_now', lambda: TODAY)
		monkeypatch.setattr(goals, '_now', lambda: f'In Korea it is now {TODAY:%A %Y-%m-%d %H:%M} (KST).')
		facts = {'jobs': [(1, LANGUAGE), (1, HIRING)], course[0]: [(2, course[1])], programme[0]: [(3, programme[1])]}
		self.reader = lambda text: next((found(*facts[name]) for name in facts if f'\n{SITE}{name}' in text), NOTHING)
		self.demand = lambda text: {'needs': [need([finding(text, 'JLPT N2')])]}
		self.courses = lambda text: {'offers': [offer('일본마케팅론', [finding(text, course[1][-8:])])]}
		self.programmes = lambda text: {'offers': [offer('해외 프로그램', [finding(text, programme[1][:8])])]}
		self.plans = [
			plan(item('일본마케팅론', 2, lane='courses', offer=1), item('해외 프로그램', 3, lane='programmes', offer=2))
		]
		self.doubts = []
		self.lead = lambda text, may_ask: self.report(text, may_ask)
		self.others = {
			'Demand': lambda text: self.report(text, False),
			'Offers': lambda text: self.report(text, False),
			'Plan': lambda text: self.plans.pop(0),
			'RoadmapLook': lambda text: {'problems': self.doubts},
		}

	def search_web(self, query, *, language):
		self.web.append((query, language))
		return SearchResults(query, (Hit('Jobs in marketing', SITE + 'jobs', 'snippet'),))

	def report(self, text, may_ask):
		"""The lead of a BUFS team first opens the page of its part."""
		if 'Your part is what this goal asks for' in text:
			return self.demand(text)
		courses = 'Your part is what this student can learn' in text
		if not shown(text, 'Findings'):
			if not may_ask:
				return {'offers': []}
			number = int(re.search(rf'(\d+) {MICRO if courses else JOBS}', text)[1])
			return {'missing': 'the page', 'open': [number], 'searches': []}
		return self.courses(text) if courses else self.programmes(text)

	def make(self, text='@로드맵 일본에서 마케터', **options):
		return self.drive(text, language='ko', **options) if isinstance(text, str) else self.drive(text, **options)

	def planner(self):
		return self.agents('Plan')[-1].text


def test_a_roadmap_puts_what_three_teams_found_into_the_calendar(monkeypatch):
	world = Careers(monkeypatch)
	result = world.make()
	roadmap, sources = result['roadmap'], result['sources']
	assert (result['completion'], result['success'], roadmap['goal']) == ('complete', True, '일본 마케터')
	assert world.web == [('マーケター 新卒', 'ja')]
	assert [(row['year'], row['part'], [one['title'] for one in row['items']]) for row in roadmap['periods']] == [
		(2027, 'spring', ['일본마케팅론']),
		(2027, 'summer', ['해외 프로그램']),
		(2028, 'winter', []),
	]
	assert [row.get('graduation', False) for row in roadmap['periods']] == [False, False, True]

	def words(entry):
		return [sources[place]['excerpt'] for place in entry['sources']]

	assert [words(one) for one in roadmap['needs']] == [[LANGUAGE]]
	assert [words(row['items'][0]) for row in roadmap['periods'][:2]] == [[COURSE], [ABROAD]]
	assert [row['verdict'] for row in result['evidence']] == ['supported'] * 3
	assert '일본마케팅론' in result['answer'] and sources[0]['url'] in result['answer']


def test_the_wait_card_knows_each_part_of_a_roadmap_by_its_step(monkeypatch):
	world = Careers(monkeypatch)
	world.make()
	page = (config.FRONTEND / 'features' / 'chat' / 'wait-progress.js').read_text(encoding='utf-8')
	parts = [event for event in world.events if isinstance(event, str) and event.startswith('Roadmap: ')]
	assert parts == re.findall(r"'(Roadmap: [^']+)': '", page) and len(parts) == 3


def test_both_bufs_teams_know_what_the_goal_asks_for_and_work_at_the_same_time(monkeypatch):
	world = Careers(monkeypatch)
	world.make()
	leads = [seen for seen in world.seen if seen.agent in ('Step', 'Demand', 'Offers')]
	assert 'Needs (JSON)' not in leads[0].text and world.opened[0] == 'jobs'
	assert all(shown(seen.text, 'Needs')[0]['name'] == 'JLPT N2' for seen in leads[1:])
	parts = ['courses' if 'can learn in courses' in seen.text else 'programmes' for seen in leads[1:]]
	assert parts == ['courses', 'programmes'] * 2, 'one team waited for the other'
	# Each of them judges what it found itself.
	assert all(len(shown(seen.text, 'Findings')) == 1 for seen in leads[3:])


def test_only_the_planner_and_the_last_look_know_who_asks(monkeypatch):
	world = Careers(monkeypatch)
	profile = Profile(department='일본어과', language_tests=('JLPT N3',), housing='dormitory', note='요즘 많이 힘들어요')
	world.make(Question('@로드맵 일본에서 마케터, 가족 때문에 부산에 있어야 해요', 'ko', profile=profile))
	for seen in world.seen:
		knows = seen.agent in ('Plan', 'RoadmapLook')
		if seen.agent != 'Goal':
			assert ('가족 때문에' in seen.text) is knows, seen.agent
			assert ('JLPT N3' in seen.text) is knows, seen.agent
			assert '힘들어요' not in seen.text, 'the free note stays with the intake'
	assert {seen.agent for seen in world.seen} >= {'Goal', 'Reading', 'Step', 'Plan', 'RoadmapLook'}


def test_only_readers_and_scouts_run_on_the_public_provider(monkeypatch):
	world = Careers(monkeypatch)
	monkeypatch.setenv('DEEPSEEK_API_KEY', 'fake-key')
	public = []

	async def flash(messages, info):
		public.append(info.model_request_parameters.output_object.name)
		return await world.respond(messages, info)

	monkeypatch.setattr(research_run, 'public_model', lambda: FunctionModel(flash, model_name=FLASH))
	result = world.make(limits=RunLimits())
	assert result['success'] and set(public) <= {'Reading', 'Moves'} and public.count('Reading') == 3
	gemini = {name for name in result['model_usage'] if name.endswith('/gemini-helium')}
	assert gemini == {f'{job}/gemini-helium' for job in ('goal', 'lead', 'planner', 'look')}


@pytest.mark.parametrize('needs', [[], [need([99])], [need([1], detail='공고의 75%가 요구해요.')]])
def test_without_proof_of_what_the_goal_asks_for_nothing_is_drawn(monkeypatch, needs):
	world = Careers(monkeypatch)
	world.demand = lambda text: {'needs': needs}
	result = world.make()
	assert result['answer'] == agents.NOT_FOUND['ko'] and 'roadmap' not in result
	assert (result['completion'], result['success']) == ('partial', False)
	assert world.opened == ['jobs'] and not world.agents('Plan')


def test_without_web_searches_there_is_no_new_roadmap_and_an_old_one_can_still_be_changed(monkeypatch):
	first = Careers(monkeypatch).make()
	monkeypatch.setattr(public_search, '_tavily_rests_until', math.inf)
	world = Careers(monkeypatch)
	result = world.make()
	assert (result['answer'], result['success'], 'roadmap' in result) == (agents.NO_WEB['ko'], False, False)
	assert [seen.agent for seen in world.seen] == ['Goal'] and not world.web, 'a team is paid for nothing'
	world = Careers(monkeypatch)
	world.start, world.plans = None, [plan(item('학원', 1))]
	assert 'roadmap' in world.make(Question('@로드맵 학원에 다니기로 했어요', 'ko', roadmap=first))


def test_a_roadmap_whose_web_searches_run_out_on_the_way_says_so(monkeypatch):
	world = Careers(monkeypatch)
	monkeypatch.setattr(public_search, '_tavily_rests_until', 0.0)

	def used_up(query, *, language):
		raise SearchError('used_up', 'nothing is left')

	monkeypatch.setattr(public_search, 'tavily_search', used_up)
	world.demand = lambda text: {'needs': []}
	assert world.make()['answer'] == agents.NO_WEB['ko'] and public_search.WEB not in public_search.sources()


def test_a_roadmap_is_drawn_with_our_own_search_server_when_the_searches_of_the_month_are_used_up(monkeypatch):
	world = Careers(monkeypatch)
	monkeypatch.setattr(public_search, '_tavily_rests_until', math.inf)
	monkeypatch.setattr(public_search, 'tavily_search', lambda *_, **__: pytest.fail('Tavily has nothing left'))
	monkeypatch.setenv('SEARXNG_URL', 'http://made-up:8080')
	monkeypatch.setattr(public_search, 'searxng_search', world.search_web)
	assert 'roadmap' in world.make() and world.web == [('マーケター 新卒', 'ja')]


def test_a_figure_that_no_finding_states_goes_back_to_the_team_once(monkeypatch):
	world = Careers(monkeypatch)
	said = [need([1], detail='공고의 75%가 요구해요.'), need([1], detail='공고 12곳 중 9곳이 요구해요.')]
	world.demand = lambda text: {'needs': [said.pop(0)]}
	assert world.make()['roadmap']['needs'][0]['detail'] == '공고 12곳 중 9곳이 요구해요.'
	assert 'No listed finding states all figures' in [seen for seen in world.agents('Step')][1].last


def test_a_team_without_a_report_is_named_to_the_planner_and_the_others_go_on(monkeypatch):
	world = Careers(monkeypatch)
	world.courses = lambda text: 'not what was asked for'
	world.plans = [plan(item('해외 프로그램', 3, lane='programmes', offer=1))]
	result = world.make()
	assert shown(world.planner(), 'What could not be looked up') == ['courses']
	assert [one['title'] for row in result['roadmap']['periods'] for one in row['items']] == ['해외 프로그램']
	assert [row['verdict'] for row in result['evidence']] == ['supported', 'open', 'supported']


def test_a_plan_that_cannot_work_is_corrected_once(monkeypatch):
	world = Careers(monkeypatch)
	world.doubts = ['일본어 시험이 지원보다 늦어요.']
	world.plans = [plan(item('지원하기', 2)), plan(item('일본어 시험', 1), item('지원하기', 2))]
	result = world.make()
	assert [row['items'][0]['title'] for row in result['roadmap']['periods'][:2]] == ['일본어 시험', '지원하기']
	first, second = world.agents('Plan')
	assert '지원보다 늦어요' not in first.text and shown(second.text, 'What is wrong') == world.doubts
	assert shown(second.text, 'The plan')['items'][0]['title'] == '지원하기'
	assert len(world.agents('RoadmapLook')) == 1, 'the student already waits'


@pytest.mark.parametrize('broken', ['the look', 'the correction'])
def test_what_fails_after_the_plan_does_not_cost_it(monkeypatch, broken):
	world = Careers(monkeypatch)
	first = plan(item('지원하기', 2))
	if broken == 'the look':
		world.others['RoadmapLook'] = lambda text: 'no JSON'
		world.plans = [first]
	else:
		world.doubts = ['일본어 시험이 지원보다 늦어요.']
		world.plans = [first, 'no JSON']
	result = world.make()
	assert result['success'] and result['roadmap']['periods'][0]['items'][0]['title'] == '지원하기'


def test_without_a_plan_the_student_gets_what_the_goal_asks_for(monkeypatch):
	world = Careers(monkeypatch)
	world.plans = ['no JSON', 'no JSON']
	result = world.make()
	assert result['answer'].startswith(agents.NOT_DRAWN['ko']) and 'JLPT N2' in result['answer']
	assert result['sources'][0]['excerpt'] == LANGUAGE
	assert (result['completion'], result['success'], 'roadmap' in result) == ('partial', False, False)


def test_a_slow_page_cannot_take_the_time_that_the_plan_needs(monkeypatch):
	world = Careers(monkeypatch)
	monkeypatch.setattr(research_run, 'ROADMAP_SECONDS', 4)
	for name, seconds in (('PLANNING_SECONDS', 2), ('REPORT_SECONDS', 0.2), ('DELIVERY_SECONDS', 0.2)):
		monkeypatch.setattr(agents, name, seconds)
	world.delays = {'abroad': 30}
	world.plans = [plan(item('일본마케팅론', 2, lane='courses', offer=1))]
	result = world.make(limits=RunLimits(max_seconds=1))
	assert result['success'] and result['seconds'] < 4, (
		'the limit of an answer would be too short, and nobody waits for that page'
	)
	assert [one['title'] for one in shown(world.planner(), 'What BUFS offers for it')] == ['일본마케팅론']


@pytest.mark.parametrize('slow', [('Step',), ('Step', 'Offers')])
def test_a_slow_lead_cannot_take_the_time_that_the_plan_needs(monkeypatch, slow):
	"""In `Step` it may still send its team out again. `Offers` is the last turn, in which the two teams for BUFS only report."""
	world = Careers(monkeypatch)
	monkeypatch.setattr(research_run, 'ROADMAP_SECONDS', 6)
	for name, seconds in (('PLANNING_SECONDS', 4), ('REPORT_SECONDS', 0.5), ('DELIVERY_SECONDS', 0.2)):
		monkeypatch.setattr(agents, name, seconds)
	world.delays = dict.fromkeys(slow, 30)
	world.plans = [plan(item('지원하기', 2))]
	result = world.make(limits=RunLimits(max_seconds=1))
	assert result['success'] and result['roadmap']['needs'][0]['name'] == 'JLPT N2'
	assert world.agents('Plan')[0].at - world.seen[0].at < 2.5, 'the plan has lost its time'
	assert ('What could not be looked up' in world.planner()) is ('Offers' in slow), 'what a team knows so far is a report too'
	assert not [seen for seen in world.agents('Step') if agents.GOAL_TASK in seen.text], 'it has no time for another round'


def test_a_new_roadmap_uses_up_the_day_of_its_student_and_a_change_or_a_failure_does_not(monkeypatch, tmp_path):
	day = Spending(connect(tmp_path / 'spending.db'), DailyLimits(large_each=1, large_usd=100))

	def ask(student, text='@로드맵 일본에서 마케터', *, plans, roadmap=None):
		world = Careers(monkeypatch)
		world.start = None if roadmap else world.start
		world.plans = plans
		with day.by(student):
			return world.make(Question(text, 'ko', roadmap=roadmap))

	good = [plan(item('일본마케팅론', 2, lane='courses', offer=1))]
	assert 'roadmap' not in ask('A', plans=['no JSON'] * 2)
	first = ask('A', plans=[*good])
	with pytest.raises(DailyLimitReached, match='large_student'):
		ask('A', plans=[*good])
	assert 'roadmap' in ask('A', '@로드맵 학원에 다니기로 했어요', plans=[plan(item('학원', 1))], roadmap=first)
	assert 'roadmap' in ask('B', plans=[*good])
	# What the failed one has cost still counts for everybody.
	rows = day.db.execute('SELECT owner, done, usd FROM large_jobs').fetchall()
	assert [(row['owner'], row['done']) for row in rows] == [('A', 0), ('A', 1), ('B', 1)]
	assert all(row['usd'] > 0 for row in rows)
	day.limits = DailyLimits(large_usd=sum(row['usd'] for row in rows))
	with pytest.raises(DailyLimitReached, match='large_everyone'):
		ask('C', plans=[*good])


def test_a_roadmap_that_ends_after_midnight_does_not_use_up_that_of_the_next_day(monkeypatch, tmp_path):
	now = [datetime(2027, 3, 2, 23, 58, tzinfo=KST)]
	for module in ('app.core.spending', 'app.research.run'):
		monkeypatch.setattr(f'{module}.seoul_now', lambda: now[0])
	day = Spending(connect(tmp_path / 'spending.db'), DailyLimits(large_each=1))

	def after_midnight(text):
		now[0] = datetime(2027, 3, 3, 0, 1, tzinfo=KST)
		return plan(item('일본마케팅론', 2, lane='courses', offer=1))

	def ask():
		world = Careers(monkeypatch)
		world.others['Plan'] = after_midnight
		with day.by('A'):
			return world.make()

	assert 'roadmap' in ask() and 'roadmap' in ask()
	with pytest.raises(DailyLimitReached, match='large_student'):
		ask()


# What code checks


@pytest.mark.parametrize(
	('fields', 'cited', 'told'),
	[
		({'title': '일본마케팅론 3학점', 'offer': 1}, True, False),
		({'title': '일본마케팅론', 'why': '4학점이에요.', 'offer': 1}, False, True),
		({'title': 'JLPT N2 따기', 'needs': (1,), 'offer': 1}, True, False),  # a figure of the need that it serves
		({'title': 'JLPT N2 따기', 'needs': (), 'offer': 1}, False, True),
		({'title': '2028년에 다시 듣기', 'offer': 1}, True, False),  # a year of the calendar
		({'title': '일본마케팅론', 'why': '2학기에 들어요.', 'offer': 1}, True, False),  # a semester of the calendar
		({'title': '일본마케팅론', 'why': '5과목 가운데 하나예요.', 'offer': 1}, False, True),
		({'title': '매일 단어 외우기'}, False, False),  # advice, which the page calls a suggestion
		({'title': '매일 단어 50개 외우기'}, False, True),
		({'title': '일본마케팅론', 'finding_ids': (77,)}, False, False),
	],
)
def test_an_entry_keeps_its_sources_only_if_they_state_its_figures(monkeypatch, fields, cited, told):
	world = Careers(monkeypatch)
	step = {'title': '', 'period': 2} | fields
	world.plans = [plan(item(**step))] * 2
	result = world.make()
	assert bool(result['roadmap']['periods'][0]['items'][0]['sources']) is cited
	assert (len(world.agents('Plan')) == 2) is told
	assert ('제안' in result['answer'].split('1학기')[1].split('###')[0]) is not cited


@pytest.mark.parametrize(
	('text', 'source', 'missing'),
	[
		('3월 15일까지 신청해요.', 'Applications close on March 15, 2027.', []),
		('Apply by April 10, 5 pm.', '締切：2027年4月10日17:00', []),
		('Apply by April 10.', '신청: 2027. 4. 10.(토)까지', []),
		('연봉은 보통 3,000만 원이에요.', '초봉 30,000,000원', []),
		('2027년 2학기에 들어요.', '2027년부터 전공선택', []),
		('2학점이에요.', '2027년부터 전공선택 3학점', ['2']),
		('4월 13일까지 신청해요.', '신청은 4월 20일부터 5월 13일까지', ['4월 13일']),
	],
)
def test_a_figure_can_stand_in_its_source_in_another_form(text, source, missing):
	assert unstated(text, [1], {1: source}, '') == missing


@pytest.mark.parametrize(
	('words', 'deadline', 'day'),
	[
		(CAMP, '2027-01-20', {'due': '2027-01-20'}),
		(CAMP, '2027-01-21', {}),
		(ABROAD, '2026-04-10', {'usual': '04-10'}),  # last year's
		(ABROAD, '2027-04-10', {'usual': '04-10'}),  # the next one is not announced yet
		('취업 캠프 신청: 1월 20일까지', '2027-01-20', {'usual': '01-20'}),  # nobody knows of which year
		('취업 캠프 신청: 1월 20일까지', '01-20', {'usual': '01-20'}),
		(CAMP, 'soon', {}),
		('Applications close on March 15, 2027.', '2027-03-15', {'due': '2027-03-15'}),
		('Bewerbung: 15 March 2027', '2027-03-15', {'due': '2027-03-15'}),
		('エントリー締切：2027年4月10日', '2027-04-10', {'due': '2027-04-10'}),
		('エントリー締切：2026年4月10日', '2026-04-10', {'usual': '04-10'}),
		('Applications close on March 15.', '2027-03-15', {'usual': '03-15'}),
		('접수: 2027. 3. 2.(화) 10:00 ~ 3. 15.(월) 17:00', '2027-03-15', {'due': '2027-03-15'}),
	],
)
def test_only_a_day_to_come_that_stands_there_with_its_year_is_a_deadline(monkeypatch, words, deadline, day):
	world = Careers(monkeypatch, bufs=(('course', COURSE), ('camp', words)))
	world.plans = [plan(item('해외 프로그램', 1, lane='programmes', offer=2, deadline=deadline))] * 2
	result = world.make()
	entry = result['roadmap']['periods'][0]['items'][0]
	assert {name: entry[name] for name in ('due', 'usual') if name in entry} == day
	assert result['application']['steps'][0].get('due') == day.get('due')
	assert len(world.agents('Plan')) == (1 if day else 2), 'a day that no finding names goes back to the planner'


def test_a_sentence_with_a_figure_that_nobody_gives_does_not_reach_the_student(monkeypatch):
	"""No source stands beside it, so nobody could tell a guess from a fact. That it is 10:40 proves no 40 percent, and a check only
	asks."""
	world = Careers(monkeypatch)
	world.checks = ('Do they pay 450?', *world.checks[1:])
	says = {
		'summary': '지금 가진 일본어에서 시작해요. 합격률은 40%예요.',
		'reason': '공고 12곳 중 9곳이 N2를 요구해요. 신청은 2026. 4. 10.에 끝났어요. 다음은 2027. 5. 6.이에요. 연봉은 보통 450만 엔이에요!',
		'fit': 'tight',
		'other_ways': ['한국에 있는 일본 기업에서 시작해요.', '6개월 동안 연수를 다녀와요.'],
	}
	world.plans = [plan(item('지원하기', 2), **says)] * 2
	roadmap = world.make()['roadmap']
	assert shown(world.agents('Plan')[1].text, 'What is wrong') == [
		'In summary, no finding gives 40.',
		'In reason, no finding gives 5. 6.',
		'In reason, no finding gives 450.',
		'In other_ways, no finding gives 6.',
	]
	assert roadmap['summary'] == '지금 가진 일본어에서 시작해요.'
	assert roadmap['reason'] == '공고 12곳 중 9곳이 N2를 요구해요. 신청은 2026. 4. 10.에 끝났어요.'
	assert roadmap['other_ways'] == ['한국에 있는 일본 기업에서 시작해요.']


def test_the_checks_of_a_plan_do_not_hold_up_the_server(monkeypatch):
	"""They compare every sentence with every finding, which can take a second."""
	world = Careers(monkeypatch)
	world.doubts = ['일본어 시험이 지원보다 늦어요.']
	world.plans *= 2
	threads = []
	monkeypatch.setattr(agents, 'settle', lambda *given: threads.append(threading.current_thread()) or settle(*given))
	assert world.make()['success'] and len(threads) == 2 and threading.current_thread() not in threads


def test_a_reason_that_nobody_can_prove_leaves_only_whether_the_time_is_enough(monkeypatch):
	world = Careers(monkeypatch)
	world.plans = [plan(item('지원하기', 2), summary='', reason='합격률은 40%예요.', fit='tight')] * 2
	result = world.make()
	assert result['roadmap']['reason'] == '' and '\n\n시간이 빠듯해요.\n\n' in result['answer']


def test_a_day_on_a_poster_is_never_a_deadline(monkeypatch):
	"""Code cannot read a picture. Only its reader says that the day stands there."""
	world = Careers(monkeypatch, bufs=(('course', COURSE), ('camp', CAMP)))
	world.pages[ADDRESSES[JOBS]] = Source(SITE + 'camp', 'camp', (picture('camp'),))
	world.plans = [plan(item('취업 캠프', 1, lane='programmes', offer=2, deadline='2027-01-20'))]
	entry = world.make()['roadmap']['periods'][0]['items'][0]
	assert entry['usual'] == '01-20' and 'due' not in entry


def test_what_the_planner_made_up_is_left_out(monkeypatch):
	world = Careers(monkeypatch)
	good = item('일본마케팅론 (https://made-up.example/a)', 2, needs=(1, 9), offer=1)
	world.plans = [plan(good, item('지난 학기에 했어야 할 일', 0), item('너무 먼 일', 25), graduation=99)] * 2
	roadmap = world.make()['roadmap']
	assert [[one['title'] for one in row['items']] for row in roadmap['periods']] == [['일본마케팅론 ()']]
	assert roadmap['periods'][0]['items'][0]['needs'] == [1] and 'graduation' not in roadmap['periods'][0]
	assert [one['title'] for one in roadmap['more']] == ['해외 프로그램'], 'what the plan leaves out stays a choice'


@pytest.mark.parametrize(
	('today', 'first'),
	[
		(date(2027, 1, 1), (2027, 'winter')),
		(date(2027, 2, 28), (2027, 'winter')),
		(date(2027, 3, 1), (2027, 'spring')),
		(date(2027, 6, 30), (2027, 'spring')),
		(date(2027, 7, 1), (2027, 'summer')),
		(date(2027, 9, 1), (2027, 'fall')),
		(date(2027, 12, 31), (2027, 'fall')),
	],
)
def test_the_calendar_begins_with_the_semester_or_vacation_of_today(today, first):
	periods = calendar(today)
	assert periods[0] == first and len(set(periods)) == len(periods) == 24
	following = periods[1]
	assert following == (Period(2028, 'winter') if first[1] == 'fall' else periods[1]) and following.year >= today.year


# A change


def made(monkeypatch, *items, **fields):
	"""An answer with a roadmap, as the chat keeps it."""
	world = Careers(monkeypatch)
	world.plans = [plan(*items, **fields)] * 2
	result = world.make()
	return {name: result[name] for name in ('roadmap', 'sources')}


def test_a_change_needs_no_new_research_and_keeps_what_was_proven(monkeypatch):
	earlier = made(
		monkeypatch,
		item('일본마케팅론', 2, lane='courses', why='3학점 과목이에요.', offer=1),
		item('해외 프로그램', 2, lane='programmes', offer=2, deadline='2026-04-10'),
		item('매일 단어 외우기', 1),
	)
	world = Careers(monkeypatch)
	world.start = None
	kept = item('일본마케팅론', 2, lane='courses', why='3학점 과목이에요.')
	abroad = item('해외 프로그램', 2, lane='programmes', deadline='04-10')

	def changed(text):
		rows = shown(text, 'The roadmap so far')['items']
		assert [(row['title'], row['period'], row['deadline']) for row in rows] == [
			('매일 단어 외우기', 1, None),
			('일본마케팅론', 2, None),
			('해외 프로그램', 2, '04-10'),
		]
		numbers = {row['title']: row['finding_ids'] for row in rows}
		return plan(*(one | {'finding_ids': numbers[one['title']]} for one in (kept, abroad)), have=['매일 단어 외우기'])

	world.others['Plan'] = changed
	result = world.make(Question('@로드맵 이미 했어요: 매일 단어 외우기', 'ko', roadmap=earlier))
	assert not world.opened and not world.web and {seen.agent for seen in world.seen} == {'Goal', 'Plan', 'RoadmapLook'}
	[row] = [row for row in result['roadmap']['periods'] if row['items']]
	assert [one['title'] for one in row['items']] == ['일본마케팅론', '해외 프로그램']
	assert [result['sources'][one['sources'][0]]['excerpt'] for one in row['items']] == [COURSE, ABROAD]
	assert row['items'][1]['usual'] == '04-10' and result['roadmap']['have'] == ['매일 단어 외우기']
	assert result['roadmap']['needs'][0]['name'] == 'JLPT N2' and result['success']
	assert '이미 했어요' in world.planner() and agents.CHANGE in world.agents('Plan')[0].instructions


def test_a_change_may_repeat_what_the_student_said_for_the_first_roadmap(monkeypatch):
	says = {'have': ['토익 850점'], 'summary': '토익 850점에서 시작해요.'}
	world = Careers(monkeypatch)
	world.plans = [plan(item('지원하기', 2), **says)]
	earlier = world.make('@로드맵 일본에서 마케터, 토익은 850점이에요')
	world = Careers(monkeypatch)
	world.start = None
	world.plans = [plan(item('토익 850점보다 높이기', 1), item('모의고사 5번 보기', 1), **says)] * 2
	result = world.make(Question('@로드맵 영어도 더 하고 싶어요', 'ko', roadmap=earlier))
	assert shown(world.agents('Plan')[1].text, 'What is wrong') == ['In "모의고사 5번 보기", no finding gives 5.']
	assert result['roadmap']['summary'] == says['summary']


def test_an_unused_offer_can_take_the_place_of_what_does_not_suit_them(monkeypatch):
	earlier = made(monkeypatch, item('일본마케팅론', 2, lane='courses', offer=1))
	assert [one['title'] for one in earlier['roadmap']['more']] == ['해외 프로그램']
	world = Careers(monkeypatch)
	world.start = None
	world.plans = [plan(item('해외 프로그램', 3, lane='programmes', offer=1))]
	result = world.make(Question('@로드맵 안 맞아요: 일본마케팅론', 'ko', roadmap=earlier))
	[row] = [row for row in result['roadmap']['periods'] if row['items']]
	assert result['sources'][row['items'][0]['sources'][0]]['excerpt'] == ABROAD and not result['roadmap']['more']


def test_what_stood_in_a_time_that_is_over_comes_back_without_one(monkeypatch):
	earlier = made(monkeypatch, item('매일 단어 외우기', 1), item('일본마케팅론', 2, lane='courses', offer=1))
	world = Careers(monkeypatch)
	world.start = None
	monkeypatch.setattr(agents, 'seoul_now', lambda: datetime(2027, 4, 1, tzinfo=KST))
	world.plans = [plan(item('일본마케팅론', 1, lane='courses'))]
	world.make(Question('@로드맵 학원에 다니기로 했어요', 'ko', roadmap=earlier))
	rows = shown(world.planner(), 'The roadmap so far')['items']
	assert [(row['title'], row['period']) for row in rows] == [('매일 단어 외우기', None), ('일본마케팅론', 1)]


def test_a_failed_change_says_that_the_roadmap_still_stands(monkeypatch):
	earlier = made(monkeypatch, item('일본마케팅론', 2, lane='courses', offer=1))
	world = Careers(monkeypatch)
	world.start = None
	world.plans = ['no JSON', 'no JSON']
	result = world.make(Question('@로드맵 학원에 다니기로 했어요', 'ko', roadmap=earlier))
	assert result['answer'] == agents.NOT_CHANGED['ko'] and not {'roadmap', 'sources'} & result.keys()


def test_another_goal_in_the_same_chat_is_searched_for(monkeypatch):
	earlier = made(monkeypatch, item('일본마케팅론', 2, lane='courses', offer=1))
	world = Careers(monkeypatch)
	world.make(Question('@로드맵 이번에는 베트남에서 무역', 'ko', roadmap=earlier))
	assert world.web and 'The roadmap so far' not in world.planner()
