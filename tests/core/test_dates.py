"""What a text writes as a day or an hour, and what a reply may make of it."""

import time

import pytest

from app.core.dates import days_of, hours_of, loose


@pytest.mark.parametrize(
	'text, days',
	[
		('5월 27일(월) 19시 ~ 6월 5일(수) 17시', {(5, 27), (6, 5)}),
		('6월 12일(수) ~ 13일(목) 10시 ~17시, 14일간', {(6, 12), (6, 13)}),
		('26-1학기 일정: 11/17(화)~18(수) 양일간 진행', {(11, 17), (11, 18)}),
		('이번 주 금요일(11.14), 2025.11.21.(금) 14:00', {(11, 14), (11, 21)}),
		('2026-10-22 09:30, 평균 3.45, 45차시, 010-1234-5678', {(10, 22)}),
		('Final exam: June 12, retake on 3 July or the 5th of Aug', {(6, 12), (7, 3), (8, 5)}),
		('다음 주 금요일 3시, 15일', set()),
		('네트워크(11/17~18, 화~수)', {(11, 17), (11, 18)}),
		('중간고사 10월 20일-22일', {(10, 20), (10, 22)}),
		('중간고사: 10. 20.(화) ~ 22.(목)', {(10, 20), (10, 22)}),
		('중간고사 4/20(월)-24(금)', {(4, 20), (4, 24)}),
		('10.20~22', {(10, 20), (10, 22)}),
		('10/20, 21, 22 시험', {(10, 20), (10, 21), (10, 22)}),
		('Midterm October 20-22, field trip 5 to 7 Nov', {(10, 20), (10, 22), (11, 5), (11, 7)}),
		# A number before a date can belong to a list. Both ways to read it count.
		('1. 10월 20일까지 보고서', {(1, 10), (10, 20)}),
		('Quiz 2, October 20', {(10, 2), (10, 20)}),
		('10/4 15:30 - 10/5 17:30', {(10, 4), (10, 5)}),
		('10월 20일 과제. 11월에는 3일(화)에 시험', {(10, 20), (10, 3), (11, 3)}),
		# The end is an hour, or a date of its own.
		('10/20 ~ 22:00, 10/27 ~ 28시', {(10, 20), (10, 27)}),
		('10/20~11/2', {(10, 20), (11, 2)}),
		('応募は4月10日(土)まで、研修は3日間', {(4, 10)}),
	],
)
def test_the_days_that_a_text_writes(text, days):
	assert set(days_of(text)) == days


def test_a_year_belongs_to_the_days_that_it_stands_with():
	found = days_of('작년 시험은 2025년 4월 20일~22일, 올해는 26.4.27, 보강은 5월 4일, exam on June 12, 2026, 9:30 - 7/3')
	assert found == {(4, 20): {2025}, (4, 22): {2025}, (4, 27): {2026}, (5, 4): {None}, (6, 12): {2026}, (7, 3): {None}}


@pytest.mark.parametrize(
	'text, years',
	[
		('접수: 2027. 3. 2.(화) 10:00 ~ 3. 15.(월) 17:00', {None, 2027}),
		('2027년 3월 2일부터 3월 15일까지', {None, 2027}),
		('2026-12-20 ~ 03-15', {None, 2027}),
		('2027年3月2日から3月15日まで', {None, 2027}),
		('締切は2027年3月15日', {2027}),
		('2026. 3. 2. 공고, 접수는 3. 15.까지', {None}),
	],
)
def test_the_last_day_of_a_span_can_have_the_year_of_the_first(text, years):
	assert days_of(text)[3, 15] == years


def test_the_hours_that_a_text_writes_stand_on_a_clock():
	assert hours_of('14:00, 오후 2시 반, 9시 30분, 10~12시, 3시간, 45차시') == {(2, 0), (2, 30), (9, 30), (10, 0), (0, 0)}
	assert hours_of('2 pm, 11:15 a.m.') == {(2, 0), (11, 15)}
	assert hours_of('9-10:50, 오후 2-3:30, 16시45, 정오') == {(9, 0), (10, 50), (2, 0), (3, 30), (4, 0), (4, 45), (0, 0)}


LINE = '2026년 3월 1일: 보고서는 4월 20일까지, 발표는 5월 13일 14:00~16:00, 지난 시험은 2025년 6월 2일, 3주차와 4주차, 평점 4.2'


@pytest.mark.parametrize(
	'said, missing',
	[
		('보고서는 4월 20일, 발표는 5월 13일(수) 오후 2시', []),
		('April 20 and 13 May, 2:00-4:00 pm', []),
		('4/20, 4.20(월), 2026년 4월 20일, 2025.6.2', []),
		('3-4주차, 평점 4.2', []),
		# Both numbers stand there, and never as this day.
		('보고서는 4월 13일까지', ['4월 13일']),
		('4.13(월)', ['4.13']),
		('April 13', ['April 13']),
		('2026년 6월 2일', ['6월 2일']),
		('발표는 15:00', ['15:00']),
		('보고서는 27쪽', ['27']),
	],
)
def test_a_reply_may_write_a_day_another_way_but_not_make_a_new_one(said, missing):
	assert loose(said, [LINE]) == missing


@pytest.mark.parametrize(
	'said, line, missing',
	[
		('- 보고서: 10월 20일까지', '1. 10월 20일까지 보고서 제출', []),
		('- Quiz 2, October 20', '퀴즈 2: 10월 20일', []),
		('9월 7일, 14일, 21일은 휴강이에요', '9.7, 9.14, 9.21 휴강', []),
		('10월 20일과 22일이에요', '시험: 10.20, 10.22', []),
		('6월 12일까지예요', '締切は6月12日(金)です', []),
		('6월 13일까지예요', '作业：6月12日之前', ['6월 13일']),
		('10월 5일 17:30까지', '10/4 15:30 - 10/5 17:30', []),
		('12:00까지', '정오까지', []),
		('2:00 PM - 4:00 PM', '2-4 PM', []),
		('15:00까지', '3 pm까지', []),
		('10월 19일~25일이에요', '중간고사 10월 19일~23일, 과제 11월 25일', ['25일']),
		('10월 19일부터 25일까지예요', '중간고사 10월 19일~23일, 정원 25명', ['25일']),
		('October 19-25', '중간고사 10월 19일~23일, 과제 11월 25일', ['25']),
		('October 19 to 23', '중간고사 10월 19일~23일, 과제 11월 25일', []),
		('1. 10월 13일까지', '1. 10월 20일, 5월 13일', ['10월 13일']),
	],
)
def test_lists_spans_and_hours_are_compared_by_what_they_mean(said, line, missing):
	assert loose(said, [line]) == missing


@pytest.mark.parametrize('piece', ['1월1일 ', '3일 ', '10/20, ', 'May 5 ', '12:00~', '1. ', '2시 '])
def test_a_long_text_is_read_in_no_time(piece):
	text = piece * (24_000 // len(piece))
	begins = time.perf_counter()
	days_of(text), hours_of(text)
	assert time.perf_counter() - begins < 2
