"""What an answer may say, and how the rows behind it are shown. Every record is made up."""

from datetime import datetime

import pytest

import test_private_api
from student_portal.records import reasoning
from student_portal.records.handbook import BOOK
from student_portal.records.reasoning import Reading, Row, Talk, Working, analyze, grounded
from student_portal.records.view import NOT_FOUND, cells_under
from student_portal.timetable import KST
from test_portal_research import ANSWER, MISSING, STOP, Planner, ScriptedBrowser, control, link, page, press, start

client = test_private_api.client

NAMES = '과목명 | 이수구분 | 학점 | 성적'
GRADES = ['과목명 영어회화 · 이수구분 전공필수 · 학점 3 · 성적 A+', '과목명 국제통상론 · 학점 3 · 성적 B0']


@pytest.fixture(autouse=True)
def today(monkeypatch):
	monkeypatch.setattr(reasoning, 'seoul_now', lambda: datetime(2026, 12, 24, 9, 30, tzinfo=KST))


def rows(*lines, **extra):
	return [Row('credit_audit', line, 'portal', **extra) for line in lines]


def reading(reply, evidence=(1,), **extra):
	return Reading(result='Direct', evidence=list(evidence), reply=reply, **extra)


@pytest.mark.parametrize(
	'line,reply',
	[
		('신청기간 2026.12.21 ~ 2027.01.08', '2026년 12월 21일부터 2027년 1월 8일까지예요.'),
		('접수 1.11(월) 10:00 ~ 1.22(금) 17:00', '1월 11일 오전 10시부터 1월 22일 오후 5시까지예요.'),
		('등록금 3,125,000원', '312만 5천 원이에요.'),
		('마감 2027-01-08', '오늘은 12월 24일이니 1월 8일까지는 아직 시간이 있어요.'),
		('총평점 3.45', '3.45점이에요.'),
	],
)
def test_a_date_a_time_or_an_amount_may_be_said_in_other_words(line, reply):
	assert grounded(reading(reply), rows(line))[0]['answer'] == reply


@pytest.mark.parametrize(
	'line,reply',
	[
		('신청기간 2026.12.21 ~ 2027.01.08', '1월 9일까지예요.'),
		('시험 14:30', '오후 3시 30분이에요.'),
		('등록금 3,125,000원', '312만 원이에요.'),
		('총평점 3.45', '45점이에요.'),
		('취득 112 / 기준 130', '18학점 남았어요.'),
	],
)
def test_a_number_that_no_row_states_is_refused_and_named(line, reply):
	answer, problem = grounded(reading(reply), rows(line))
	assert answer is None and 'No cited row states' in problem


@pytest.mark.parametrize(
	'working,reply,shown',
	[
		(Working(kind='Sum', values=['300,000', '500,000원']), '모두 800,000원이에요.', '300,000 + 500,000원 = 800,000'),
		(Working(kind='Difference', values=['130', '112']), '18학점 남았어요.', '130 − 112 = 18'),
		(Working(kind='Days', values=['2027.01.08']), '마감까지 15일 남았어요.', '2026-12-24 → 2027.01.08 = 15'),
		(Working(kind='Count', rows=[1, 2]), '두 번, 그러니까 2건 받았어요.', None),
	],
)
def test_a_result_counts_only_after_code_worked_it_out_again(working, reply, shown):
	lines = rows('1학기 장학금 300,000', '2학기 장학금 500,000원', '취득 112 · 기준 130', '접수 2026.12.21 ~ 2027.01.08')
	answer, _ = grounded(reading(reply, [1, 2, 3, 4], worked_out=[working]), lines)
	assert answer['answer'] == reply and answer.get('worked_out', [None])[0] == shown


@pytest.mark.parametrize(
	'working',
	[
		Working(kind='Sum', values=['300,000', '300,000']),
		Working(kind='Sum', values=['300,000', '700,000']),
		Working(kind='Difference', values=['130', '100']),
		Working(kind='Days', values=['2027.01.09']),
		Working(kind='Count'),
	],
)
def test_nothing_is_worked_out_from_values_that_the_rows_do_not_hold(working):
	lines = rows('1학기 장학금 300,000', '취득 112 · 기준 130', '접수 2026.12.21 ~ 2027.01.08')
	assert grounded(reading('It is there.', [1, 2, 3], worked_out=[working]), lines)[0] is None


def test_a_row_of_a_table_comes_apart_by_the_names_of_its_columns():
	names = NAMES.split(' | ')
	assert cells_under(names, GRADES[0]) == ('영어회화', '전공필수', '3', 'A+')
	# A blank cell is left out of the line, and a value can hold the same dot that parts the cells.
	assert cells_under(names, GRADES[1]) == ('국제통상론', '', '3', 'B0')
	assert cells_under(names, '과목명 글쓰기 · 말하기 · 학점 2')[0] == '글쓰기 · 말하기'
	assert cells_under(['학점', '학점구분'], '학점구분 이론 · 비고') == ('', '이론 · 비고')
	assert cells_under(names, '합계 6') == ()


def test_a_whole_table_is_drawn_from_the_portal_and_not_from_the_model(client):
	model = Planner({'move': 'answer', 'keep': [1, 2, 3, 4]})
	model.reading = reading(
		'이번 학기에 들은 과목은 2개예요.', [], listed=[3, 4], worked_out=[Working(kind='Count', rows=[3, 4])]
	)
	table = page('# 성적', NAMES, *GRADES)
	b, _ = start(client, model, ScriptedBrowser(link(), table))
	(block,) = b.act('research', 'answered')['listed']
	assert block['title'] == '성적' and block['columns'] == ['과목명', '이수구분', '학점', '성적']
	assert block['rows'] == [['영어회화', '전공필수', '3', 'A+'], ['국제통상론', '', '3', 'B0']]


def test_a_refused_number_gets_a_second_try_with_the_reason(client):
	model = Planner(ANSWER, readings=[reading('You need 23 more credits.'), reading('You need 22 more credits.')])
	b, _ = start(client, model, ScriptedBrowser(link(), page('전체 부족학점 · 22')))
	assert b.act('research', 'answered')['answer'] == 'You need 22 more credits.'
	first, second = model.given('Reading')
	assert 'problem' not in first and '23' in second['problem']


def test_that_something_is_not_there_is_an_answer_with_the_place_and_the_words(client):
	find = control('find', '이 화면 전체에서 찾기')
	listed = page('과목명 영어회화', '과목명 국제통상론', controls=[find])
	nothing = {**page('과목명 영어회화', '과목명 국제통상론', controls=[find]), 'notices': [NOT_FOUND]}
	model = Planner({**press('find'), 'text': '한국사'}, {'move': 'answer', 'keep': []})
	model.reading = reading('한국사는 목록에 없었어요.', [2])
	b, _ = start(client, model, ScriptedBrowser(link(), listed, nothing))
	result = b.act('research', 'answered')
	(given,) = model.given('Reading')
	assert not given['rows'] and '한국사' in given['looked_through']['2'] and '(lines: 2)' in given['looked_through']['1']
	assert result['evidence'][0]['origin'] == 'searched' and '한국사' in result['evidence'][0]['text']


def test_when_no_answer_holds_the_student_still_sees_what_was_found_and_where(client):
	model = Planner({'move': 'use', 'control': 1, 'keep': [1]}, STOP, readings=[MISSING])
	tab = control('tab', '성적', active=False)
	b, _ = start(client, model, ScriptedBrowser(link(), page('전체 취득학점 · 98', controls=[tab]), page('전체 취득학점 · 98')))
	result = b.act('research', 'blocked')
	assert result['found'][0]['rows'] == [['전체 취득학점 · 98']] and result['looked']


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'question,talk',
	[
		('2024학번인데 졸업하려면 몇 학점이 필요해요?', Talk()),
		('졸업하려면 몇 학점이 필요해요?', Talk(profile={'entry_year': 2024})),
		('졸업하려면 몇 학점이 필요해요?', Talk(said=('2024학번이에요',))),
	],
	ids=['question', 'profile', 'earlier'],
)
async def test_an_answer_may_repeat_a_number_that_the_student_gave(question, talk):
	good = reading('2024학번은 2023학년도 이후 입학자 기준이라 120학점이 필요해요.')
	row = Row('graduation_guide', '입학년도 2023학년도 이후 · 졸업학점 120', 'portal')
	assert (await analyze(Planner(readings=[good, good]), question, [row], 'Korean', talk=talk)).get('answer')


def test_a_number_that_nobody_gave_is_still_refused():
	row = Row('graduation_guide', '입학년도 2023학년도 이후 · 졸업학점 120', 'portal')
	assert not grounded(reading('130학점이 필요해요.'), [row], said='2024학번인데 몇 학점이 필요해요?')[0]


def test_whoever_writes_and_checks_the_answer_knows_that_the_card_offers_the_document():
	assert 'document itself' in reasoning.READ and 'document itself' in reasoning.COMPLETE
	documents = ('transcript', 'event_absence', 'micro_major_certificate')
	assert not [key for key in documents if 'on this page of the portal' in BOOK[key].interpret]
