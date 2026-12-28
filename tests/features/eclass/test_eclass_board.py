"""What to do, decided by e-Class's own dates at a fixed moment. Every record below is fictional."""

from datetime import date, datetime, time, timedelta

import pytest

from app.features.eclass.board import KST, Board, Standing, letters, page, standing
from app.features.eclass.container.shapes import Course, Gap, Lesson, Notice, Person, Post, Posts, Snapshot, Task
from app.features.eclass.rooms import Library, Place

NOW = datetime(2026, 3, 10, 12, 0, tzinfo=KST)
SECOND = timedelta(seconds=1)
SEA, WRITING = 101, 102
COURSES = (Course(id=SEA, name='바다와 문화', term='연습 학기'), Course(id=WRITING, name='생활 글쓰기', term='연습 학기'))


def on(month, day, hour=23, minute=59):
	return datetime(2026, month, day, hour, minute, tzinfo=KST)


def video(number, course=SEA, **facts):
	facts = {'title': f'영상 {number}', 'place': '2주차 · 1차시', 'attendance': True, **facts}
	return Task(course=course, id=number, kind='video', **facts)


def work(number, course=SEA, **facts):
	facts = {'kind': 'assignment', 'title': f'과제 {number}', 'how': ('online_upload',), **facts}
	return Task(course=course, id=number, **facts)


def board(*tasks, now=NOW):
	return Board(Snapshot(taken=now, courses=COURSES, tasks=tasks), now)


def sections(*tasks, now=NOW):
	shown = page(board(*tasks, now=now))
	names = ('now', 'late', 'missed', 'later', 'undated', 'old')
	return {name: [line['titles'] for line in shown[name]] for name in names if shown[name]}


OPENS, DUE, LATE, CLOSES = on(3, 1, 9, 0), on(3, 8), on(3, 15), on(3, 31)
VIDEO = video(1, opens=OPENS, due=DUE, late=LATE, closes=CLOSES)
ASSIGNMENT = work(2, opens=OPENS, due=DUE, closes=CLOSES)


@pytest.mark.parametrize(
	'now, watching, handing_in',
	[
		(OPENS - SECOND, Standing.LATER, Standing.LATER),
		(OPENS, Standing.NOW, Standing.NOW),
		(DUE, Standing.NOW, Standing.NOW),
		(DUE + SECOND, Standing.LATE, Standing.LATE),
		(LATE, Standing.LATE, Standing.LATE),
		(LATE + SECOND, Standing.LOST, Standing.LATE),
		(CLOSES, Standing.LOST, Standing.LATE),
		(CLOSES + SECOND, Standing.MISSED, Standing.MISSED),
	],
	ids=['before-opens', 'opens', 'due', 'after-due', 'late-ends', 'after-late', 'closes', 'after-closes'],
)
def test_the_state_changes_exactly_at_each_date(now, watching, handing_in):
	assert (standing(VIDEO, now), standing(ASSIGNMENT, now)) == (watching, handing_in)


@pytest.mark.parametrize('task', [VIDEO, ASSIGNMENT], ids=['video', 'assignment'])
def test_finished_work_is_done_however_late_it_is(task):
	assert standing(task.model_copy(update={'done': True}), CLOSES + SECOND) is Standing.DONE


def test_a_video_with_no_late_period_stops_counting_at_its_deadline():
	task = video(1, due=DUE, closes=CLOSES)
	assert [standing(task, DUE), standing(task, DUE + SECOND)] == [Standing.NOW, Standing.LOST]


@pytest.mark.parametrize(
	'state, until',
	[('later', OPENS), ('now', DUE), ('late', LATE), ('missed', DUE)],
)
def test_each_line_shows_the_date_that_matters_now(state, until):
	now = {'later': OPENS - SECOND, 'now': DUE, 'late': DUE + SECOND, 'missed': LATE + SECOND}[state]
	line = page(board(VIDEO, now=now))[state][0]
	assert line['until'] == f'{until:%Y-%m-%dT%H:%M}'


def test_videos_of_one_lesson_are_one_line_with_the_number_already_finished():
	dates = {'due': on(3, 12), 'late': on(3, 19), 'closes': on(3, 31)}
	shown = page(
		board(
			video(1, done=True, minutes=20, **dates),
			video(2, minutes=18, **dates),
			video(3, minutes=22, **dates),
			video(4, place='3주차 · 1차시', minutes=5, **dates),
			video(5, course=WRITING, minutes=7, **dates),
		)
	)
	lines = [(line['course'], line['titles'], line['finished'], line['minutes']) for line in shown['now']]
	assert lines == [
		('바다와 문화', ['영상 2', '영상 3'], 1, 40),
		('바다와 문화', ['영상 4'], 0, 5),
		('생활 글쓰기', ['영상 5'], 0, 7),
	]


def test_two_assignments_due_together_stay_two_lines():
	assert sections(work(1, due=on(3, 12)), work(2, due=on(3, 12))) == {'now': [['과제 1'], ['과제 2']]}


def test_two_quizzes_of_different_classes_with_one_number_stay_two_lines():
	quizzes = [work(61, course, kind='quiz', title=title, how=()) for course, title in ((SEA, '바다 퀴즈'), (WRITING, '글 퀴즈'))]
	assert sections(*quizzes) == {'undated': [['바다 퀴즈'], ['글 퀴즈']]}


def test_work_without_a_date_stays_visible():
	assert sections(work(1), video(2)) == {'undated': [['과제 1'], ['영상 2']]}


def test_the_nearest_date_comes_first():
	found = sections(work(1, due=on(3, 20)), work(2, closes=on(3, 11)), work(3, due=on(3, 15)))
	assert found == {'now': [['과제 2'], ['과제 3'], ['과제 1']]}


@pytest.mark.parametrize('ago, where', [(1, 'missed'), (30, 'missed'), (31, 'old'), (900, 'old')])
def test_something_missed_long_ago_is_folded_away_and_not_lost(ago, where):
	gone = NOW - timedelta(days=ago)
	assert sections(work(1, due=gone, closes=gone)) == {where: [['과제 1']]}


def test_work_still_accepted_long_after_its_deadline_is_folded_too():
	assert sections(work(1, due=NOW - timedelta(days=60))) == {'old': [['과제 1']]}


def test_a_check_in_and_a_handout_are_not_something_to_do():
	dated = {'due': on(3, 12), 'closes': on(3, 31)}
	assert (
		sections(
			Task(course=SEA, id=1, kind='session', title='수업 출석', attendance=True, **dated),
			# e-Class opened these until a day, but nobody set a deadline.
			Task(course=SEA, id=2, kind='file', title='읽기 자료', closes=on(3, 31)),
			video(3, attendance=False, closes=on(3, 31)),
			# A score column for an exam on paper, after the day of the exam.
			work(4, how=('on_paper',), due=on(3, 2)),
			work(5, how=('none',)),
		)
		== {}
	)


def test_paper_work_is_listed_until_its_deadline():
	assert sections(work(1, how=('on_paper',), due=on(3, 12))) == {'now': [['과제 1']]}


@pytest.mark.parametrize(
	'now, due, days',
	[
		(on(3, 10, 22, 0), on(3, 10, 23, 59), 0),
		(on(3, 10, 22, 0), on(3, 11, 0, 10), 1),
		# Just after midnight in Korea it is still the day before by UTC.
		(on(3, 10, 0, 30), on(3, 10, 23, 59), 0),
		(on(3, 10, 23, 59), on(3, 13, 0, 1), 3),
	],
)
def test_days_left_are_counted_by_the_calendar_in_korea(now, due, days):
	assert page(board(work(1, due=due), now=now))['now'][0]['days'] == days


MIXED = (
	work(1, due=on(3, 12)),
	work(2),
	work(3, due=on(3, 8)),
	work(4, due=on(1, 5)),
	work(5, due=on(3, 2), closes=on(3, 3)),
	work(6, due=on(1, 2), closes=on(1, 3)),
	work(7, opens=on(3, 20, 0, 0), due=on(3, 27)),
	video(8, due=on(3, 1), late=on(3, 2), closes=on(3, 31)),
	work(9, course=WRITING, due=on(3, 11)),
	work(10, course=WRITING, due=on(3, 1), closes=on(3, 2)),
	work(11, done=True, due=on(3, 12)),
)


def lesson(week, number, day=None, begins=10, course=SEA, **facts):
	hours = {'day': day, 'begins': time(begins), 'ends': time(begins + 1)} if day else {}
	return Lesson(course=course, week=week, lesson=number, **hours, **facts)


def meeting(*lessons, now=NOW, courses=COURSES):
	return Board(Snapshot(taken=now, courses=courses, lessons=lessons), now)


def test_hours_that_follow_each_other_are_one_class_and_others_are_not():
	wednesday = date(2026, 3, 11)
	shown = page(
		meeting(
			lesson(2, 2, wednesday, 11),
			lesson(2, 1, wednesday, 10),
			lesson(2, 3, wednesday, 14),
			lesson(2, 1, wednesday, 12, course=WRITING),
			lesson(3, 1, date(2026, 3, 12), 9, planned=date(2026, 3, 18)),
			lesson(4, 1),
		)
	)['ahead']
	assert [(one['course'], one['day'], one['begins'], one['ends'], one['slots'], one['planned']) for one in shown] == [
		('바다와 문화', '2026-03-11', '10:00', '12:00', [(2, 1), (2, 2)], None),
		('생활 글쓰기', '2026-03-11', '12:00', '13:00', [(2, 1)], None),
		('바다와 문화', '2026-03-11', '14:00', '15:00', [(2, 3)], None),
		('바다와 문화', '2026-03-12', '09:00', '10:00', [(3, 1)], '2026-03-18'),
	]


def test_lessons_without_a_day_are_named_beside_the_class_of_their_week_until_they_are_recorded():
	shown = page(
		meeting(
			lesson(2, 1, date(2026, 3, 11)),
			lesson(2, 2, name='온라인 강좌 1'),
			lesson(2, 3, mark='attended'),
			lesson(3, 2, name='온라인 강좌 1'),
			lesson(2, 2, course=WRITING),
		)
	)['ahead']
	assert [one['beside'] for one in shown] == [[{'slot': [2, 2], 'name': '온라인 강좌 1'}]]


def test_lessons_of_a_moved_class_stay_in_their_own_week():
	shown = page(
		meeting(
			lesson(1, 1, date(2026, 3, 12), planned=date(2026, 3, 3)),
			lesson(1, 2, name='지난주 강좌'),
			lesson(2, 1, name='이번 주 강좌'),
		)
	)
	assert [one['beside'] for one in shown['ahead']] == [[{'slot': [2, 1], 'name': '이번 주 강좌'}]] and shown['anytime'] == []


def test_a_semester_class_that_can_never_come_up_is_named():
	programme = Course(id=103, name='안전 교육')
	first, coming = lesson(1, 1, course=WRITING), lesson(2, 1, date(2026, 3, 11))
	known = meeting(coming, first, lesson(1, 1, course=103), courses=(*COURSES, programme))
	assert page(known)['unforeseen'] == ['생활 글쓰기']
	# Nothing is left of a class whose lessons were all recorded, and a class without any lesson can still meet.
	assert page(meeting(coming, first.model_copy(update={'mark': 'attended'})))['unforeseen'] == []
	assert page(meeting(coming))['unforeseen'] == ['생활 글쓰기']


def test_a_timetable_that_was_not_read_is_no_timetable_without_days():
	gap = Gap(course=WRITING, part='timetable')
	held = Snapshot(
		taken=NOW, courses=COURSES, lessons=(lesson(2, 1, date(2026, 3, 11)), lesson(1, 1, course=WRITING)), gaps=(gap,)
	)
	assert page(Board(held, NOW))['unforeseen'] == []


def test_a_class_without_a_record_stands_in_the_attendance_and_a_programme_does_not():
	programme = Course(id=103, name='안전 교육')
	lessons = lesson(1, 1, mark='late'), lesson(1, 1, course=WRITING), lesson(1, 1, course=103)
	held = meeting(*lessons, courses=(*COURSES, programme))
	assert [(one['course'], sum(one['counts'].values())) for one in page(held)['attendance']] == [
		('바다와 문화', 1),
		('생활 글쓰기', 0),
	]
	assert held.attendance(programme) == [(programme, [])]


def test_a_lesson_without_a_day_is_named_once_in_a_week_with_two_classes():
	lessons = lesson(2, 1, date(2026, 3, 11)), lesson(2, 2, date(2026, 3, 13)), lesson(2, 3, name='온라인 강좌 1')
	shown = page(meeting(*lessons))
	assert [len(one['beside']) for one in shown['ahead']] == [1, 0] and shown['anytime'] == []
	# After the first class it stands with the next one.
	after = on(3, 12, 9, 0)
	assert [len(one['beside']) for one in page(meeting(*lessons, now=after))['ahead']] == [1]


@pytest.mark.parametrize('turned', [False, True])
def test_a_week_between_two_others_that_lie_apart_belongs_to_the_earlier_one(turned):
	dated = [lesson(2, 1, date(2026, 3, 3)), lesson(4, 1, date(2026, 3, 24))]
	shown = page(meeting(*(dated[::-1] if turned else dated), lesson(3, 1, name='온라인 강좌')))
	assert [one['lessons'][0]['name'] for one in shown['anytime']] == ['온라인 강좌']


def test_lessons_of_this_week_are_named_when_no_coming_class_shows_them():
	seen = meeting(
		# The class of this week is over since yesterday.
		lesson(1, 1, date(2026, 3, 2)),
		lesson(2, 1, date(2026, 3, 9)),
		lesson(2, 2, name='온라인 강좌 1'),
		lesson(2, 3, name='온라인 강좌 2', mark='attended'),
		lesson(3, 1, date(2026, 3, 23)),
		lesson(3, 2, name='다음 강좌'),
		# This class does not meet at all in its second week.
		lesson(1, 1, date(2026, 3, 4), course=WRITING),
		lesson(2, 1, course=WRITING),
		# A programme without a timetable says nothing about its weeks.
		lesson(2, 1, course=303),
		courses=(*COURSES, Course(id=303, name='안전 교육')),
	)
	shown = page(seen)
	assert [(one['course'], one['lessons']) for one in shown['anytime']] == [
		('바다와 문화', [{'slot': [2, 2], 'name': '온라인 강좌 1'}]),
		('생활 글쓰기', [{'slot': [2, 1], 'name': ''}]),
	]
	assert [one['day'] for one in shown['ahead']] == ['2026-03-23'] and shown['ahead'][0]['beside'][0]['name'] == '다음 강좌'
	texts = [row.text for row in Library(seen, 'ko').open(Place(number=0, room='todo'), 10_000).rows]
	assert any('이번 주에 날짜 없이 따로 들을 차시, 아직 출석 기록 없음: 2주차 2차시 온라인 강좌 1' in text for text in texts)
	texts = [row.text for row in Library(seen, 'ko').open(Place(number=2, room='todo'), 10_000).rows]
	assert sum('이번 주에 날짜 없이' in text for text in texts) == 1


@pytest.mark.parametrize(
	'days, shown',
	[
		# Today counts until the class is over, and the seventh day is the last one.
		([date(2026, 3, 10), date(2026, 3, 16), date(2026, 3, 17)], ['2026-03-16']),
		# In a break the next day with a class is shown, and only that one.
		([date(2026, 3, 9), date(2026, 5, 4), date(2026, 5, 6)], ['2026-05-04']),
		([date(2026, 3, 9)], []),
	],
	ids=['a-week', 'a-break', 'the-end'],
)
def test_the_classes_of_the_next_days_are_shown_and_in_a_break_the_next_one(days, shown):
	ahead = page(meeting(*(lesson(week, 1, day, 10) for week, day in enumerate(days, 1))))['ahead']
	assert [one['day'] for one in ahead] == shown
	during = meeting(lesson(1, 1, date(2026, 3, 10), 11), now=on(3, 10, 11, 59))
	assert [one['day'] for one in page(during)['ahead']] == ['2026-03-10']


def test_unread_messages_of_the_last_weeks_are_listed_and_a_silent_inbox_is_a_gap():
	def message(number, **facts):
		return Post(kind='message', id=number, title=f'메시지 {number}', others=(Person(name='바교수', staff=True),), **facts)

	inbox = Posts(
		posts=(
			message(1, at=on(3, 9), unread=True, course=SEA, text='내일은 휴강입니다.'),
			message(2, at=on(3, 8)),
			message(3, at=on(1, 8), unread=True),
			message(4, at=on(3, 1), unread=True),
		)
	)
	found = letters(board(), inbox)
	assert [(one['title'], one['people'], one['course'], one['sent']) for one in found['unread']] == [
		('메시지 1', ['바교수'], '바다와 문화', '2026-03-09T23:59'),
		('메시지 4', ['바교수'], '', '2026-03-01T23:59'),
	]
	assert not found['gap']
	assert letters(board(), None) == {'gap': True, 'unread': []} and letters(board(), Posts(more=True))['gap']


@pytest.mark.parametrize('number, course', [(0, None), (1, '바다와 문화'), (2, '생활 글쓰기')])
def test_the_totals_on_the_page_and_in_the_to_do_room_agree(number, course):
	sorted_once = board(*MIXED)
	shown = page(sorted_once)

	def of(section, *states):
		return sum(course in (None, line['course']) and (not states or line['state'] in states) for line in shown[section])

	now, undated, later = of('now'), of('undated'), of('later')
	# The page folds old lines apart. The room counts them with the rest.
	late = of('late') + of('old', 'late')
	missed = of('missed') + of('old', 'lost', 'missed')
	rows = Library(sorted_once, 'en').open(Place(number=number, room='todo'), 10_000).rows
	(total,) = [row.text for row in rows if ' to do, ' in row.text]
	assert total.endswith(
		f': {now} to do, {late} late but possible, {missed} missed, {later} opening later, {undated} without a deadline, '
		'0 classes coming up'
	)
	if course is None:
		assert (now, late, missed, later, undated) == (2, 2, 4, 1, 1)


@pytest.mark.parametrize(
	'due, written, days',
	[(on(3, 11, 0, 0), '2026-03-10T24:00', 0), (on(4, 1, 0, 0), '2026-03-31T24:00', 21)],
)
def test_a_deadline_at_midnight_belongs_to_the_day_before(due, written, days):
	line = page(board(work(1, due=due)))['now'][0]
	assert (line['due'], line['until'], line['days']) == (written, written, days)


def test_the_pages_moments_are_korean_time_without_an_offset():
	told = Notice(course=SEA, id=901, title='안내', posted=on(3, 9, 10, 5))
	snapshot = Snapshot(taken=NOW, courses=COURSES, tasks=(work(1, due=on(3, 12)),), notices=(told,))
	shown = page(Board(snapshot, NOW))
	line = shown['now'][0]
	assert [shown['taken'], line['due'], line['until'], shown['notices'][0]['posted']] == [
		'2026-03-10T12:00',
		'2026-03-12T23:59',
		'2026-03-12T23:59',
		'2026-03-09T10:05',
	]


@pytest.mark.parametrize(
	'mark, listed',
	[
		('attended', False),
		('late', False),
		('excused', False),
		('absent', True),
	],
)
def test_a_mark_of_presence_means_done_whatever_the_done_flag_says(mark, listed):
	assert bool(sections(video(1, mark=mark, done=False, due=on(3, 12)))) is listed


def test_a_dated_video_that_does_not_count_for_attendance_is_still_to_do():
	assert sections(video(1, attendance=False, due=on(3, 12))) == {'now': [['영상 1']]}


def test_a_video_that_does_not_count_for_attendance_is_late_and_not_lost():
	task = video(1, attendance=False, due=on(3, 8), late=on(3, 9), closes=on(3, 31))
	assert sections(task) == {'late': [['영상 1']]}


@pytest.mark.parametrize('how', ['on_paper', 'none', 'not_graded'])
def test_work_not_handed_in_on_eclass_with_only_a_closing_date_is_listed_until_then(how):
	assert sections(work(1, how=(how,), closes=on(3, 20))) == {'now': [['과제 1']]}


@pytest.mark.parametrize('dates', [{'closes': on(3, 8)}, {'due': on(3, 8), 'closes': on(3, 31)}], ids=['closed', 'past-due'])
def test_work_not_handed_in_on_eclass_drops_off_after_its_date(dates):
	assert sections(work(1, how=('on_paper',), **dates)) == {}


def test_late_work_is_listed_by_when_it_ends_with_no_end_last():
	found = sections(
		work(1, due=on(3, 8), closes=on(3, 20)),
		work(2, due=on(3, 2), closes=on(3, 12)),
		work(3, due=on(3, 9)),
		video(4, due=on(3, 1), late=on(3, 15), closes=on(3, 31)),
	)
	assert found == {'late': [['과제 2'], ['영상 4'], ['과제 1'], ['과제 3']]}


def test_nothing_whose_end_is_still_ahead_is_folded_away():
	long_ago = NOW - timedelta(days=60)
	found = sections(
		work(1, due=long_ago, closes=on(3, 20)),
		video(2, due=long_ago, late=on(3, 25), closes=on(3, 31)),
	)
	assert found == {'late': [['과제 1'], ['영상 2']]}


def test_videos_of_one_lesson_that_open_on_different_days_are_separate_lines():
	found = sections(video(1, opens=on(3, 1, 9, 0), due=on(3, 12)), video(2, opens=on(3, 2, 9, 0), due=on(3, 12)))
	assert found == {'now': [['영상 1'], ['영상 2']]}


def test_a_video_and_a_live_class_of_one_lesson_are_two_lines():
	live = Task(course=SEA, id=2, kind='live', title='화상', place='2주차 · 1차시', attendance=True, due=on(3, 12))
	assert sections(video(1, due=on(3, 12)), live) == {'now': [['영상 1'], ['화상']]}


def line_of(task, room='work'):
	rows = Library(board(task), 'ko').open(Place(number=1, room=room), 9999).rows
	return next(row.text for row in rows if task.title in row.text)


@pytest.mark.parametrize(
	'task, room, date',
	[
		(work(1, title='지필고사', how=('on_paper',), due=on(3, 2)), 'work', '마감 2026년 3월 2일(월) 23:59 지남(8일 전)'),
		(work(1, title='참여 점수', how=('none',)), 'work', ''),
		(
			Task(course=SEA, id=1, kind='session', title='수업 출석', attendance=True, due=on(3, 9, 10, 0), late=on(3, 12)),
			'lessons',
			'마감 2026년 3월 9일(월) 10:00 지남(1일 전)',
		),
	],
	ids=['paper-exam', 'score-column', 'check-in'],
)
def test_nobody_is_told_that_a_past_exam_or_check_in_can_still_be_done(task, room, date):
	line = line_of(task, room)
	assert '할 수 있어요' not in line and '볼 수' not in line and '인정' not in line
	assert date in line


def test_a_paper_exam_ahead_is_told_with_its_state():
	assert '지금 할 수 있어요 · 마감 2026년 3월 12일(목) 23:59' in line_of(
		work(1, title='지필고사', how=('on_paper',), due=on(3, 12))
	)
