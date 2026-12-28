"""Answers and notice summaries, with a scripted model. Every record below is fictional."""

import json
from datetime import datetime

import pytest

from app.features.eclass.assistant import Inquiry
from app.features.eclass.assistant import notes as judge
from app.features.eclass.board import KST, Board
from app.features.eclass.container.shapes import Course, File, Gap, Notice, Snapshot, Task
from app.features.eclass.hiding import Names
from app.features.eclass.papers import Papers
from app.features.eclass.rooms import Library, Place
from tests.support.eclass import Bridge

pytestmark = pytest.mark.asyncio
NOW = datetime(2026, 3, 10, 12, 0, tzinfo=KST)
SEA = 101


def on(month, day, hour=23, minute=59):
	return datetime(2026, month, day, hour, minute, tzinfo=KST)


def notice(number, title='안내', text='', **facts):
	return Notice(course=SEA, id=number, title=title, text=text, **{'posted': on(3, 9, 10, 0), **facts})


REPORT = Task(course=SEA, id=501, kind='assignment', title='답사 보고서', due=on(3, 13), how=('online_upload',))
EXAM = notice(901, '기말시험 안내', '기말시험은 3월 19일에 A동 201호에서 봅니다.')


def library(*notices, tasks=(REPORT,), gaps=(), language='ko'):
	course = Course(id=SEA, name='바다와 문화', term='연습 학기')
	snapshot = Snapshot(taken=NOW, courses=(course,), tasks=tasks, notices=notices, gaps=gaps)
	return Library(Board(snapshot, NOW), language)


class Scripted:
	"""Replies in order. A reply can be a function of what the model was shown."""

	def __init__(self, *replies):
		self.replies, self.shown = list(replies), []

	async def structured(self, messages, schema, **options):
		data = json.loads(messages[-1]['content'])
		self.shown.append((schema.__name__, data))
		reply = self.next(schema.__name__)
		if callable(reply):
			reply = reply(data)
		return None if reply is None else schema(**reply)

	def next(self, schema):
		assert self.replies, f'No reply scripted for {schema}'
		return self.replies.pop(0)


class Steady(Scripted):
	"""Gives the same reply to every call of one kind, in whatever order the calls come."""

	def __init__(self, **replies):
		super().__init__()
		self.kinds = replies

	def next(self, schema):
		return self.kinds[schema]


def plan(*places, request='Look'):
	return {'request': request, 'places': [{'number': number, 'room': room} for number, room in places]}


def answer(reply, *evidence):
	"""Cites the lines that hold each given piece of text."""

	def read(data):
		cited = [int(key) for piece in evidence for key, line in data['lines'].items() if piece in line]
		return {'result': 'Answer', 'evidence': cited, 'reply': reply, 'places': [], 'open': []}

	return read


def look_further(*places):
	return {'result': 'More', 'evidence': [], 'reply': '', 'places': plan(*places)['places'], 'open': []}


SUPPORTED = {'result': 'Supported', 'fault': ''}


async def ask(model, held=None, question='뭐 해야 해?', bridge=None, previous=()):
	async def check():
		pass

	held = held or library(EXAM)
	reader = Papers(bridge or Bridge(), held, Names(), model)
	return await Inquiry(model, held, reader, check, lambda progress: None, question, list(previous)).run()


async def notes(model, held, known):
	return await judge(model, held, known, Papers(Bridge(), held, Names(), model))


def seen(model):
	return json.dumps([data for _, data in model.shown], ensure_ascii=False)


async def test_an_answer_that_keeps_to_its_lines_reaches_the_student_with_them():
	model = Scripted(plan((0, 'todo')), answer('답사 보고서는 3월 13일까지예요.', '답사 보고서'), SUPPORTED)
	reply = await ask(model)
	assert (reply.kind, reply.text) == ('answer', '답사 보고서는 3월 13일까지예요.')
	assert len(reply.rows) == 1 and '답사 보고서' in reply.rows[0].text and '3월 13일' in reply.rows[0].text
	assert reply.rows[0].link.endswith('/courses/101/assignments/501')


@pytest.mark.parametrize(
	'wrong',
	['답사 보고서는 3월 14일까지예요.', '답사 보고서는 201호에 내요.'],
	ids=['a-number-nowhere', 'a-number-from-a-line-not-cited'],
)
async def test_a_number_that_is_not_in_the_cited_lines_never_reaches_the_student(wrong):
	model = Scripted(
		plan((0, 'todo'), (0, 'notices')),
		*(answer(wrong, '답사 보고서') for _ in range(6)),
		# A checker that would let anything through must not be what decides.
		*(SUPPORTED for _ in range(6)),
	)
	reply = await ask(model)
	assert (reply.kind, reply.text) == ('missing', '')
	assert ['답사 보고서' in row.text for row in reply.rows] == [True]


@pytest.mark.parametrize('verdict', ['Wrong', 'Incomplete', 'Coursework'])
async def test_a_reply_the_checker_turns_down_never_reaches_the_student(verdict):
	refused = answer('보고서는 다음 주까지 내면 돼요.', '답사 보고서')
	turned_down = [refused, {'result': verdict, 'fault': 'Line 2 says otherwise.'}] * 6
	reply = await ask(Scripted(plan((0, 'todo')), *turned_down))
	assert (reply.kind, reply.text) == ('missing', '')
	assert reply.rows


async def test_a_second_try_after_a_rejection_can_still_answer():
	model = Scripted(
		plan((0, 'todo')),
		answer('3월 13일이 지났어요.', '답사 보고서'),
		{'result': 'Wrong', 'fault': 'Line 2 says that it is still open.'},
		answer('3월 13일까지예요.', '답사 보고서'),
		SUPPORTED,
	)
	reply = await ask(model)
	assert (reply.kind, reply.text) == ('answer', '3월 13일까지예요.')
	# The next try gets its own words back, with what the checker found.
	(first, second) = [data for name, data in model.shown if name == 'Reading']
	assert 'rejected' not in first and second['rejected']['reply'] == '3월 13일이 지났어요.'
	assert second['rejected']['why'].endswith('Line 2 says that it is still open.')


async def test_a_reply_that_broke_off_is_asked_for_once_more():
	model = Scripted(plan((0, 'todo')), answer('답사 보고서는 3월 13일까지예요.', '답사 보고서'), None, SUPPORTED)
	reply = await ask(model)
	assert (reply.kind, reply.text) == ('answer', '답사 보고서는 3월 13일까지예요.')
	assert [name for name, _ in model.shown] == ['Plan', 'Reading', 'Check', 'Check']
	assert (await ask(Scripted(None, None))).kind == 'offline'


async def test_a_reply_that_counted_for_itself_is_told_which_numbers_stand_nowhere():
	model = Scripted(
		plan((0, 'todo')),
		answer('할 일은 모두 7개이고 답사 보고서는 3월 14일까지예요.', '답사 보고서'),
		answer('답사 보고서는 3월 13일까지예요.', '답사 보고서'),
		SUPPORTED,
	)
	reply = await ask(model)
	assert (reply.kind, reply.text) == ('answer', '답사 보고서는 3월 13일까지예요.')
	assert ': 3월 14일, 7.' in model.shown[2][1]['rejected']['why']


async def test_every_reading_of_a_question_begins_with_the_same_words():
	"""Gemini reads what it has read before at a tenth of the price, but only from the first letter on."""
	model = Scripted(plan((1, 'work')), look_further((1, 'messages')), NOT_THERE)
	await ask(model)
	first, second = [json.dumps(data, ensure_ascii=False) for name, data in model.shown if name == 'Reading']
	kept = first[: first.index('"opened"')].rstrip(' ,}')
	assert '답사 보고서' in kept and second.startswith(kept)


async def test_it_may_look_in_more_places_and_then_answer():
	model = Scripted(
		plan((1, 'work')),
		look_further((1, 'notices')),
		answer('기말시험은 A동 201호예요.', '201호'),
		SUPPORTED,
	)
	reply = await ask(model, question='시험 어디서 봐?')
	assert (reply.kind, reply.text) == ('answer', '기말시험은 A동 201호예요.')
	assert reply.places == (Place(number=1, room='work'), Place(number=1, room='notices'))
	assert any('201호' in row.text for row in reply.rows)


@pytest.mark.parametrize(
	'places, opened',
	[
		([(9, 'todo'), (1, 'notices'), (-1, 'work')], [(1, 'notices')]),
		# All classes together have no lessons and no guide.
		([(0, 'lessons'), (0, 'guide'), (9, 'guide')], [(0, 'todo')]),
	],
	ids=['some-exist', 'none-exists'],
)
async def test_places_that_do_not_exist_are_ignored(places, opened):
	bridge = Bridge()
	model = Scripted(plan(*places), {'result': 'Missing', 'evidence': [], 'reply': '', 'places': [], 'open': []})
	reply = await ask(model, bridge=bridge)
	assert reply.places == tuple(Place(number=number, room=room) for number, room in opened)
	assert not bridge.log


@pytest.mark.parametrize(
	'request_kind, shown',
	[('Coursework', 'coursework'), ('Change', 'change'), ('OtherPerson', 'other_person'), ('Elsewhere', 'elsewhere')],
)
async def test_what_the_helper_does_not_do_is_refused_without_opening_anything(request_kind, shown):
	bridge = Bridge()
	model = Scripted(plan((1, 'guide'), (1, 'work'), request=request_kind))
	reply = await ask(model, question='보고서 써 줘', bridge=bridge)
	assert (reply.kind, reply.text, reply.rows, reply.places) == (shown, '', (), ())
	assert not bridge.log and len(model.shown) == 1


PRIVATE = ('051-123-4567', 'prof.kim@example.invalid', 'https://example.invalid/form?key=abc', '20991234')


async def test_contact_details_and_links_are_hidden_from_the_model_and_kept_in_the_sources():
	phone, mail, link, number = PRIVATE
	told = notice(
		901, '문의 안내', f'전화 {phone}\n메일 {mail}\n신청 {link}\n접수 번호 {number}', files=(File(id=7, name=f'{number}.pdf'),)
	)
	model = Scripted(plan((0, 'notices')), answer('아래 원문에서 확인해 주세요.', '문의 안내'), SUPPORTED)
	reply = await ask(model, library(told))
	source = ' '.join(row.text for row in reply.rows)
	for private in PRIVATE:
		assert private not in seen(model)
		assert private in source


@pytest.mark.parametrize(
	'text, leaked',
	[
		('신청 https://example.invalid/form?key=' + 'a' * 500 + 'TAILSECRET', 'TAILSECRET'),
		('말' * 195 + ' ' + '말' * 195 + ' 051 123 4567', '4567'),
	],
	ids=['long-address', 'spaced-phone-number'],
)
async def test_a_value_that_crosses_a_line_break_is_still_hidden(text, leaked):
	model = Scripted(plan((0, 'notices')), {'result': 'Missing', 'evidence': [], 'reply': '', 'places': [], 'open': []})
	await ask(model, library(notice(901, '신청', text)))
	assert leaked not in seen(model)


async def test_an_address_written_without_http_is_hidden():
	model = Scripted(plan((0, 'notices')), {'result': 'Missing', 'evidence': [], 'reply': '', 'places': [], 'open': []})
	await ask(model, library(notice(901, '신청', '신청 www.example.invalid/form?key=abc')))
	assert 'www.example.invalid' not in seen(model)


async def test_text_that_does_not_fit_says_so_and_every_title_is_still_listed():
	long = [notice(900 + number, f'공지 제목 {number}', '긴 설명입니다. ' * 600) for number in range(12)]
	model = Scripted(plan((0, 'notices')), {'result': 'Missing', 'evidence': [], 'reply': '', 'places': [], 'open': []})
	await ask(model, library(*long, language='en'))
	lines = list(model.shown[-1][1]['lines'].values())
	assert 'more not shown here' in lines[-1]
	assert sum(map(len, lines)) < 30_000
	assert all(any(f'공지 제목 {number} ·' in line for line in lines) for number in range(12))


async def test_a_part_that_could_not_be_read_is_said_to_the_model():
	model = Scripted(plan((0, 'todo')), {'result': 'Missing', 'evidence': [], 'reply': '', 'places': [], 'open': []})
	await ask(model, library(tasks=(), gaps=(Gap(course=SEA, part='work'),), language='en'))
	assert any('바다와 문화' in line and 'does not mean it is empty' in line for line in model.shown[-1][1]['lines'].values())


def judged(*gists, matters='Act'):
	"""One note for each notice shown, in order."""

	def judge(data):
		return {
			'notices': [
				{'notice': int(key), 'matters': matters, 'gist': gist, 'dates': []} for key, gist in zip(data['notices'], gists)
			]
		}

	return judge


def each(data):
	return {
		'notices': [{'notice': int(key), 'matters': 'Know', 'gist': '확인해 주세요.', 'dates': []} for key in data['notices']]
	}


FINE = {'gists': [], 'dates': []}
TWO = (notice(901, '과제', '3월 13일까지 내세요.'), notice(902, '휴강', '3월 17일은 쉽니다.'))


@pytest.mark.parametrize(
	'first, faults',
	[('3월 25일까지 내 주세요.', []), ('3월 13일은 휴강이에요.', [1])],
	ids=['date-not-in-the-notice', 'named-by-the-checker'],
)
async def test_a_wrong_summary_is_dropped_and_its_verdict_stays(first, faults):
	model = Steady(Notes=judged(first, '3월 17일은 휴강이에요.'), Faults={'gists': faults, 'dates': []})
	found = await notes(model, library(*TWO), {})
	assert found == {
		901: {'matters': 'Act', 'gist': '', 'dates': [], 'unchecked': False},
		902: {'matters': 'Act', 'gist': '3월 17일은 휴강이에요.', 'dates': [], 'unchecked': False},
	}


MOVED = notice(
	903,
	'보강',
	'3월 17일 수업은 쉽니다. 보강은 3월 24일 오후 6시 30분 B동 105호입니다. 2월 3일 안내를 대신합니다.',
	posted=on(3, 9),
)


@pytest.mark.parametrize(
	'day, clock, what, kept',
	[
		('2026-03-24', '18:30', '보강', {'day': '2026-03-24', 'time': '18:30', 'what': '보강'}),
		('2026-03-17', '', '휴강', {'day': '2026-03-17', 'time': '', 'what': '휴강'}),
		('2026-03-24', '19:30', '보강', {'day': '2026-03-24', 'time': '', 'what': '보강'}),
		('2026-03-25', '', '보강', None),
		('2026-02-03', '', '안내', None),
		('2027-03-24', '', '보강', None),
		('다음 주', '', '보강', None),
		('2026-03-24', '', '보강 (3월 26일도 가능)', None),
		('2026-03-24', '', '', None),
	],
	ids=['evening', 'no-hour', 'a-wrong-hour', 'a-wrong-day', 'past', 'a-year-on', 'no-date', 'a-number-from-nowhere', 'empty'],
)
async def test_a_day_that_a_notice_names_is_kept_only_when_it_stands_there_and_is_ahead(day, clock, what, kept):
	def judge(data):
		dates = [{'day': day, 'time': clock, 'what': what}]
		return {'notices': [{'notice': 1, 'matters': 'Know', 'gist': '보강이 있어요.', 'dates': dates}]}

	found = await notes(Steady(Notes=judge, Faults=FINE), library(MOVED), {})
	assert found[903]['dates'] == ([kept] if kept else [])
	# What is over needs no word. Any other day that was dropped does.
	assert found[903]['gist'] == '보강이 있어요.' and found[903]['unchecked'] == (kept is None and day != '2026-02-03')


@pytest.mark.parametrize(
	'day, clock, kept',
	[
		('2026-03-14', '14:00', ('2026-03-14', '')),
		('2026-04-20', '', None),
		('2026-03-31', '', ('2026-03-31', '')),
		('2026-03-27', '12:00', ('2026-03-27', '12:00')),
		# The end of a day must not look like its beginning.
		('2026-03-28', '00:00', ('2026-03-28', '')),
		('2026-03-28', '24:00', ('2026-03-28', '24:00')),
	],
	ids=['the-hour-is-the-day', 'last-year', 'the-end-of-a-span', 'noon', 'midnight', 'the-end-of-the-day'],
)
async def test_an_hour_and_a_year_count_only_as_they_are_written(day, clock, kept):
	told = notice(
		906,
		'시험',
		'시험은 3월 14일, 작년 시험은 2025년 4월 20일, 상담은 3/30-31, 신청은 3/27 정오, 취소는 3/28 24시까지입니다.',
		posted=on(3, 9),
	)

	def judge(data):
		dates = [{'day': day, 'time': clock, 'what': '시험'}]
		return {'notices': [{'notice': 1, 'matters': 'Know', 'gist': '', 'dates': dates}]}

	found = await notes(Steady(Notes=judge, Faults=FINE), library(told), {})
	assert [(one['day'], one['time']) for one in found[906]['dates']] == ([kept] if kept else [])


async def test_a_deadline_that_is_made_of_two_dates_is_refused_and_named():
	told = notice(907, '일정', '보고서 제출은 4월 20일, 발표는 5월 13일입니다.')
	model = Scripted(
		plan((0, 'notices')),
		answer('보고서는 4월 13일까지 내면 돼요.', '보고서 제출'),
		answer('보고서는 4월 20일까지 내면 돼요.', '보고서 제출'),
		SUPPORTED,
	)
	reply = await ask(model, library(told))
	assert reply.text == '보고서는 4월 20일까지 내면 돼요.'
	assert '4월 13일' in model.shown[2][1]['rejected']['why']


async def test_a_wrong_day_takes_only_the_days_away_and_no_check_takes_everything():
	def judge(data):
		dates = [{'day': '2026-03-24', 'time': '', 'what': '휴강'}]
		return {'notices': [{'notice': 1, 'matters': 'Know', 'gist': '보강이 있어요.', 'dates': dates}]}

	found = await notes(Steady(Notes=judge, Faults={'gists': [], 'dates': [1]}), library(MOVED), {})
	assert found == {903: {'matters': 'Know', 'gist': '보강이 있어요.', 'dates': [], 'unchecked': True}}
	found = await notes(Steady(Notes=judge, Faults=None), library(MOVED), {})
	assert found == {903: {'matters': 'Know', 'gist': '', 'dates': [], 'unchecked': True}}


async def test_a_notice_that_needs_nothing_is_said_so_and_one_left_out_is_unjudged():
	def judge(data):
		return {
			'notices': [
				{'notice': 1, 'matters': 'Skip', 'gist': '', 'dates': []},
				{'notice': 7, 'matters': 'Act', 'gist': '내 주세요.', 'dates': []},
			]
		}

	found = await notes(Steady(Notes=judge, Faults=FINE), library(*TWO), {})
	assert found == {901: {'matters': 'Skip', 'gist': '', 'dates': [], 'unchecked': False}, 902: None}


MANY = tuple(notice(900 + number, f'공지 {number}') for number in range(1, 9))
KNOWN = {'matters': 'Know', 'gist': '확인해 주세요.', 'dates': [], 'unchecked': False}


@pytest.mark.parametrize('lost', [1, 8], ids=['first-batch', 'last-batch'])
async def test_a_failed_batch_leaves_its_notices_unjudged_and_keeps_the_others(lost):
	def judge(data):
		return None if any(f'· 공지 {lost} ·' in text for text in data['notices'].values()) else each(data)

	model = Steady(Notes=judge, Faults=FINE)
	found = await notes(model, library(*MANY), {})
	assert sorted(found) == [item.id for item in MANY]
	assert found[900 + lost] is None and found[900 + 9 - lost] == KNOWN
	assert all(verdict in (None, KNOWN) for verdict in found.values())


async def test_when_every_batch_fails_every_notice_is_unjudged():
	assert await notes(Steady(Notes=None, Faults=FINE), library(*MANY), {}) == dict.fromkeys(item.id for item in MANY)
	assert await notes(Steady(), library(), {}) == {}


async def test_only_the_newest_twenty_four_notices_are_judged():
	dated = [notice(900 + day, f'공지 {day}', posted=on(1, day, 10, 0)) for day in range(1, 31)]
	found = await notes(Steady(Notes=each, Faults=FINE), library(*dated), {})
	assert sorted(found) == [900 + day for day in range(7, 31)]


async def test_a_notice_that_was_judged_before_is_not_sent_again():
	earlier = {'matters': 'Act', 'gist': '이미 본 요약이에요.', 'dates': []}
	model = Steady(Notes=each, Faults=FINE)
	found = await notes(model, library(*TWO), {901: earlier})
	assert found == {901: earlier, 902: KNOWN}
	assert '13일까지' not in seen(model) and '17일은' in seen(model)

	model = Steady()
	assert await notes(model, library(*TWO), {901: earlier, 902: KNOWN}) == {901: earlier, 902: KNOWN}
	assert not model.shown


async def test_a_long_notice_keeps_its_phone_number_from_the_summary_model():
	model = Steady(Notes=each, Faults=FINE)
	phones = [notice(900 + number, '문의', 'a' * (1400 + 4 * number) + ' 051-123-4567') for number in range(24)]
	await notes(model, library(*phones), {})
	assert model.shown
	assert '051-123' not in seen(model)


NOT_THERE = {'result': 'Missing', 'evidence': [], 'reply': '', 'places': [], 'open': []}
LONG = tuple(notice(900 + number, f'공지 제목 {number}', '긴 설명입니다. ' * 600) for number in range(12))


@pytest.mark.parametrize('kind', ['answer', 'missing'])
async def test_a_part_that_could_not_be_read_is_named_beside_the_reply(kind):
	held = library(gaps=(Gap(course=SEA, part='work'),))
	said = answer('답사 보고서가 있어요.', '답사 보고서') if kind == 'answer' else NOT_THERE
	reply = await ask(Steady(Plan=plan((0, 'todo')), Reading=said, Check=SUPPORTED), held)
	assert reply.kind == kind
	assert any('바다와 문화' in text for text in reply.unread)


@pytest.mark.parametrize('kind', ['answer', 'missing'])
async def test_a_part_that_did_not_fit_is_named_beside_the_reply(kind):
	said = answer('공지가 여러 개 있어요.', '공지 제목') if kind == 'answer' else NOT_THERE
	reply = await ask(Steady(Plan=plan((1, 'notices')), Reading=said, Check=SUPPORTED), library(*LONG))
	assert reply.kind == kind
	assert any('바다와 문화' in text and '공지' in text for text in reply.unread)


async def test_nothing_is_named_as_unread_when_everything_was_read():
	reply = await ask(Steady(Plan=plan((0, 'todo')), Reading=NOT_THERE))
	assert reply.unread == ()


async def test_a_place_that_did_not_fit_can_be_read_again_alone():
	told = [notice(901 + number, f'안내 {number}', '긴 설명입니다. ' * 330) for number in range(2)]
	told.append(notice(903, '마지막', '긴 설명입니다. ' * 330 + '끝표시'))
	model = Scripted(
		plan((1, 'notices'), (1, 'todo'), (1, 'work'), (1, 'lessons'), (1, 'attendance')),
		look_further((1, 'notices')),
		NOT_THERE,
	)
	await ask(model, library(*told))
	read = [json.dumps(data['lines'], ensure_ascii=False) for name, data in model.shown if name == 'Reading']
	assert len(read) == 2
	assert '끝표시' not in read[0] and '끝표시' in read[1]


async def test_a_number_from_the_students_own_question_does_not_support_a_reply():
	said = answer('네, 3월 31일까지예요.', '답사 보고서')
	model = Steady(Plan=plan((0, 'todo')), Reading=said, Check=SUPPORTED)
	reply = await ask(model, question='답사 보고서 3월 31일까지야?')
	assert (reply.kind, reply.text) == ('missing', '')


ENGLISH = notice(904, 'Final exam', 'The final exam is on June 12 at 10:00 in room A201.')


@pytest.mark.parametrize(
	'said, kind',
	[
		('기말시험은 6월 12일 10:00예요.', 'answer'),
		('기말시험은 7월 12일 10:00예요.', 'missing'),
		# The small word after a number is not the month.
		('The exam on JUNE 12 may end late, and the 12 may still change.', 'answer'),
		('The exam is on 12 May.', 'missing'),
	],
)
async def test_a_month_written_as_a_word_is_the_same_date_and_another_month_is_not(said, kind):
	model = Steady(Plan=plan((0, 'notices')), Reading=answer(said, 'June 12'), Check=SUPPORTED)
	assert (await ask(model, library(ENGLISH))).kind == kind


WRITTEN = notice(905, '발표', '발표는 2026.3.19.(목) 14:00, 준비 모임은 이번 주 금요일(3.13), 지난 평균은 3.45, 상품권은 5만원')


@pytest.mark.parametrize(
	'said, kind',
	[
		('발표는 3월 19일(목) 14:00예요.', 'answer'),
		('발표는 3월 20일 14:00예요.', 'missing'),
		('준비 모임은 3월 13일이에요.', 'answer'),
		('준비 모임은 3.13(금)이에요.', 'answer'),
		('준비 모임(3.13)은 금요일이에요.', 'answer'),
		('준비 모임은 3월 1일이에요.', 'missing'),
		('준비 모임은 3.1(일)이에요.', 'missing'),
		('상품권은 50,000원이에요.', 'answer'),
		# A score is no date, so its parts support nothing.
		('지난 평균은 45점이에요.', 'missing'),
		('오늘은 2026년 3월 10일(화)이고, 발표는 3월 19일이에요.', 'answer'),
	],
)
async def test_a_day_may_be_written_another_way_but_not_be_another_day(said, kind):
	model = Steady(Plan=plan((0, 'notices')), Reading=answer(said, '준비 모임'), Check=SUPPORTED)
	assert (await ask(model, library(WRITTEN))).kind == kind


@pytest.mark.parametrize('day, kept', [('2026-03-13', True), ('2026-03-19', True), ('2026-03-31', False)])
async def test_a_day_that_a_notice_writes_with_dots_is_kept(day, kept):
	def judge(data):
		return {'notices': [{'notice': 1, 'matters': 'Know', 'gist': '', 'dates': [{'day': day, 'time': '', 'what': '모임'}]}]}

	found = await notes(Steady(Notes=judge, Faults=FINE), library(WRITTEN), {})
	assert found[905]['dates'] == ([{'day': day, 'time': '', 'what': '모임'}] if kept else [])


async def test_a_summary_may_name_the_month_in_the_students_language():
	model = Steady(Notes=judged('기말시험은 6월 12일 10:00예요.'), Faults=FINE)
	assert await notes(model, library(ENGLISH), {}) == {
		904: {'matters': 'Act', 'gist': '기말시험은 6월 12일 10:00예요.', 'dates': [], 'unchecked': False}
	}


async def test_contact_details_from_an_earlier_question_stay_hidden():
	model = Steady(Plan=plan((0, 'todo')), Reading=NOT_THERE)
	await ask(model, previous=[{'question': '010-1234-5678이 교수님 번호야?', 'reply': 'missing'}])
	assert '1234' not in seen(model) and '[전화번호]' in seen(model)


@pytest.mark.parametrize('room, facts', [('notices', {'notices': True}), ('work', {'notices': False})])
async def test_a_text_that_was_cut_is_named_beside_the_reply(room, facts):
	cut = notice(905, '긴 안내', '내용…', cut=True)
	held = library(cut) if facts['notices'] else library(tasks=(REPORT.model_copy(update={'text': '내용…', 'cut': True}),))
	model = Steady(Plan=plan((1, room)), Reading=NOT_THERE)
	reply = await ask(model, held)
	assert reply.unread == (f'바다와 문화 · {"공지 · 긴 안내" if facts["notices"] else "과제 · 답사 보고서"}',)
	assert '여기까지만 읽었어요' in seen(model)


async def test_a_room_that_does_not_fit_even_alone_is_not_called_complete():
	model = Steady(Plan=plan((1, 'notices')), Reading=NOT_THERE)
	await ask(model, library(*LONG))
	assert model.shown[-1][1]['opened'] == {'바다와 문화 · 공지': 'cut'}


@pytest.mark.parametrize('cut, matters', [(True, 'Know'), (False, 'Skip')])
async def test_a_notice_whose_end_nobody_read_is_never_called_unneeded(cut, matters):
	told = notice(906, '학기를 시작하며', '반갑습니다…', cut=cut)
	assert await notes(Steady(Notes=judged('', matters='Skip')), library(told), {}) == {
		906: {'matters': matters, 'gist': '', 'dates': [], 'unchecked': False}
	}


async def test_a_phone_number_in_the_name_of_a_class_is_hidden_too():
	course = Course(id=SEA, name='상담 010-1234-5678')
	held = Library(Board(Snapshot(taken=NOW, courses=(course,), notices=(EXAM,)), NOW), 'ko')
	model = Steady(Plan=plan((1, 'notices')), Reading=NOT_THERE)
	await ask(model, held)
	assert '5678' not in seen(model) and '[전화번호]' in seen(model)
