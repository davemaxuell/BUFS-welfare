"""Finding one class from a vague question: the real reader on a made-up class list, and the talk around it."""

import asyncio
import json
from dataclasses import replace

import pytest

import test_private_api
from evaluation import portal_classes
from evaluation.portal_classes import CLASSES, EMAIL, PHONE, PRINT_SERVICE, reply
from student_portal.records.boundary import checked_reply, valid_action
from student_portal.records.catalog import HOME, REPORTS
from student_portal.records.reasoning import Access, Purpose, Reading, Reply
from student_portal.records.research import MAX_ASKS, MAX_OFFERED, Meant, named
from student_portal.records.view import MAX_CONTROLS, UNCHANGED, UNREAD_PRINT, compose, destination, mask, matching
from test_portal_research import ANSWER, MISSING, STOP, Planner, ScriptedBrowser, control, link, notes, page, press
from test_private_records import Browser
from test_record_window import ROOT, campus, connected, pick

client = test_private_api.client

KEY = 'syllabus'
VAGUE = "What's Professor Michael's English speaking class like?"
LINES = [
	'과목코드 GCE107 · 분반 01 · 과목명 College English: Speaking A2 · 강의시간 월1,2 · 담당교수 마이클',
	'과목코드 GCE107 · 분반 02 · 과목명 College English: Speaking A2 · 강의시간 화1,2 · 담당교수 마이클',
]
LABELS = ['College English: Speaking A2 · 분반 01 · 월1,2 · 마이클', 'College English: Speaking A2 · 분반 02 · 화1,2 · 마이클']
WHICH = 'Which of these classes do you mean?'
ASK = {'move': 'ask', 'text': WHICH, 'choices': [1, 2], 'labels': LABELS}
PLAN = '교과목 개요 · Students hold weekly debates.'


def syllabus_page(*lines, **extra):
	return page(*lines, key=KEY, **extra)


class Talker(Planner):
	"""Also says what kind of request each message is."""

	def __init__(self, *moves, kinds=(), meant=(), intent='Class', **extra):
		super().__init__(*moves, **extra)
		self.meant = list(meant)
		self.source, self.kinds, self.intent = KEY, list(kinds), intent
		self.reading = Reading(result='Direct', evidence=[1], reply='The class holds weekly debates.')

	async def structured(self, messages, schema, **kwargs):
		if schema is Reply:
			self.inputs.append(('Reply', json.loads(messages[-1]['content'])))
			return Reply(kind=self.kinds.pop(0))
		if schema is Meant:
			self.inputs.append(('Meant', json.loads(messages[-1]['content'])))
			return Meant(meant=self.meant.pop(0))
		if schema is Access and self.intent:
			self.inputs.append(('Access', json.loads(messages[-1]['content'])))
			return Access(intent=self.intent)
		return await super().structured(messages, schema, **kwargs)


def begin(client, model, *views, question=VAGUE):
	window = ScriptedBrowser(link(KEY), *views)
	b = Browser(client)
	client.app.state.private_interpreter = model
	client.app.state.portal_factory = lambda: window
	assert b.act('plan', 'consent', text=question)['report']['id'] == KEY
	b.act('connect', 'waiting', pause_after_signin=True)
	window.signed_in = True
	b.act('resume', 'consent')
	return b, window


def test_the_student_picks_a_class_and_gets_the_answer_to_the_first_question(client):
	model = Talker(ASK, press('button 보기 in the row "분반 02"'), {'move': 'answer', 'keep': [1]})
	b, window = begin(
		client,
		model,
		syllabus_page(*LINES),
		syllabus_page(*LINES, controls=[control('button', '보기', row='분반 01'), control('button', '보기', row='분반 02')]),
		syllabus_page(PLAN, inner=True, entry=1, turn=1),
	)
	asked = b.act('research', 'choose')
	assert (asked['ask'], asked['choices'], asked['question']) == (WHICH, LABELS, VAGUE)
	assert not window.closed and asked['connected']
	model.reading = Reading(result='Direct', evidence=[1, 2], reply='Section 02 holds weekly debates.')
	done = b.act('pick', 'answered', selected=[1])
	assert done['question'] == VAGUE and [row['text'] for row in done['evidence']] == [LINES[1], PLAN]
	assert [visit[1] for visit in window.visits] == ['survey', 'follow', 'look', 'use'] and window.visits[-1][2] == 2
	for name in ('Offered', 'Reading', 'Verification'):
		assert model.given(name)[-1]['asked_back'] == [{'assistant': WHICH, 'offered': LABELS, 'student': LINES[1]}]
		assert model.given(name)[-1]['request'] == VAGUE


def test_one_of_several_similar_rows_is_not_opened_by_guessing(client):
	rows = [control('button', '보기', row='같은 줄', line=i) for i in (1, 2)]
	model = Talker(press('button 보기 in line 1'), ASK, press('button 보기 in line 2'), meant=['Unclear', 'This'])
	model.reading = Reading(result='Direct', evidence=[1, 2], reply='Section 02 holds weekly debates.')
	b, window = begin(
		client, model, *[syllabus_page(*LINES, controls=rows)] * 2, syllabus_page(PLAN, inner=True, entry=1, turn=1)
	)
	b.act('research', 'choose')
	assert [visit[1] for visit in window.visits] == ['survey', 'follow'] and 'Ask the student' in notes(
		model.given('Offered')[-1]
	)
	assert model.given('Meant')[0]['line'] == LINES[0] and model.given('Meant')[0]['other_lines'] == [LINES[1]]
	b.act('pick', 'answered', selected=[1])
	assert model.given('Meant')[-1]['asked_back'][0]['student'] == LINES[1] and window.visits[-1][2] == 2


def test_a_row_that_stands_alone_needs_no_second_opinion(client):
	model = Talker(press('button 보기 in line 1'))
	b, _ = begin(
		client,
		model,
		syllabus_page(LINES[0], controls=[control('button', '보기', row='분반 01', line=1)]),
		syllabus_page(PLAN, inner=True, entry=1, turn=1),
	)
	b.act('research', 'answered')
	assert not model.given('Meant')


def test_a_typed_reply_continues_and_a_new_question_starts_over(client):
	model = Talker(ASK, ASK, kinds=['Answer', 'New'])
	b, window = begin(client, model, syllabus_page(*LINES), syllabus_page(*LINES))
	b.act('research', 'choose')
	b.act('reply', 'choose', text='the Tuesday one')
	assert model.given('Offered')[-1]['asked_back'][0]['student'] == 'the Tuesday one'
	told = model.given('Reply')[0]
	assert (told['assistant_said'], told['previous_question'], told['request']) == (WHICH, VAGUE, 'the Tuesday one')
	assert not told['filling_in_a_form']
	new = b.act('reply', 'consent', text='What is the textbook of the debate class?')
	assert new['question'] == 'What is the textbook of the debate class?' and 'choices' not in new
	assert model.given('Access')[-1]['previous_question'] == f'{VAGUE} (the Tuesday one)'
	assert b.post(b.payload('pick', selected=[0])).status_code == 409


def test_a_follow_up_remembers_which_class_was_chosen(client):
	model = Talker(ASK, ANSWER)
	b, _ = begin(client, model, syllabus_page(*LINES), syllabus_page(*LINES))
	b.act('research', 'choose')
	b.act('pick', 'answered', selected=[1])
	b.act('plan', 'answered', text='And when is it?')
	assert model.given('Reading')[-1]['previous_question'] == f'{VAGUE} ({LINES[1]})'


def test_only_a_choice_that_was_offered_can_be_picked(client):
	b, _ = begin(client, Talker(ASK), syllabus_page(*LINES))
	b.act('research', 'choose')
	assert b.post(b.payload('pick', selected=[2])).status_code == 409
	for wrong in ({'selected': [0, 1]}, {'text': 'one'}, {}):
		assert b.post(b.payload('pick', **wrong)).status_code == 400
	assert b.post(b.payload('reply', text='가' * 2001)).status_code == 400


def test_a_made_up_or_repeated_name_is_replaced_by_the_line_itself(client):
	ask = {**ASK, 'labels': ['College English · Room Z999', '분반 02 · 화1,2']}
	b, _ = begin(client, Talker(ask), syllabus_page(*LINES))
	assert b.act('research', 'choose')['choices'] == [LINES[0], '분반 02 · 화1,2']
	assert named('마이클 · 월1, 2', LINES[0]) == '마이클 · 월1, 2' and named(' · ', LINES[0]) == LINES[0]
	b, _ = begin(client, Talker({**ASK, 'labels': ['마이클', '마이클']}), syllabus_page(*LINES))
	assert b.act('research', 'choose')['choices'] == LINES


def test_a_question_may_come_without_choices_but_not_with_lines_that_are_not_there(client):
	b, _ = begin(client, Talker({**ASK, 'choices': [], 'labels': []}), syllabus_page(*LINES))
	assert b.act('research', 'choose')['choices'] == []
	model = Talker({**ASK, 'choices': [0, 7], 'labels': []}, ANSWER)
	b, _ = begin(client, model, syllabus_page(*LINES))
	b.act('research', 'answered')
	assert 'None of those numbers' in notes(model.given('Offered')[-1])


@pytest.mark.parametrize('cut', ['College English: Speaking A', '분반 0', '월1', 'nglish'])
def test_a_name_cut_short_is_not_the_same_name(cut):
	assert named(cut, LINES[0]) == LINES[0] and named('college english:  speaking a2', LINES[0]) != LINES[0]


BACK = control('back', '이전 화면으로 돌아가기')


def test_the_details_of_two_classes_are_never_mixed(client):
	rows = [control('button', '보기', row='같은 줄', line=i) for i in (1, 2)]
	model = Talker(
		press('button 보기 in line 1'),
		{'move': 'use', 'press': 'back', 'keep': [1, 2]},
		press('button 보기 in line 2'),
		{'move': 'answer', 'keep': [1, 2]},
		meant=['This', 'This'],
	)
	b, _ = begin(
		client,
		model,
		syllabus_page(*LINES, controls=rows),
		syllabus_page('기말고사 40%', '출석 10%', inner=True, entry=1, turn=1, controls=[BACK]),
		syllabus_page(*LINES, controls=rows, entry=2, turn=2),
		syllabus_page('기말고사 30%', '출석 10%', inner=True, entry=3, turn=3, controls=[BACK]),
		question='Compare the grading of both sections.',
	)
	b.act('research', 'answered')
	given = model.given('Reading')[-1]
	about = {n: item['line'] for item in given['opened_from'] for n in item['rows']}
	told = {(about[int(n)], text) for n, text in given['rows'].items()}
	assert told == {(LINES[0], '기말고사 40%'), (LINES[0], '출석 10%'), (LINES[1], '기말고사 30%'), (LINES[1], '출석 10%')}
	assert model.given('Verification')[-1]['opened_from'] == given['opened_from']
	assert [data.get('details_of') for data in model.given('Offered')] == [None, LINES[0], None, LINES[1]]


def test_the_same_class_in_two_semesters_is_told_apart(client):
	row, look = control('button', '보기', row='같은 줄', line=1), control('button', '조회')

	def listed(now, **extra):
		term = control('choice', '학기', options=['1학기', '2학기'], selected=now)
		return syllabus_page(LINES[0], controls=[row, term, look], **extra)

	model = Talker(
		press('button 보기'),
		{'move': 'use', 'press': 'back', 'keep': [1]},
		{'move': 'use', 'press': 'choice 학기', 'option': 1},
		press('button 조회'),
		press('button 보기'),
		{'move': 'answer', 'keep': [1]},
		effects=['Shows', 'Search', 'Shows'],
	)
	b, _ = begin(
		client,
		model,
		listed(1),
		syllabus_page('기말고사 40%', inner=True, entry=1, turn=1, controls=[BACK]),
		listed(1, entry=2, turn=2),
		listed(0, entry=2, turn=2),
		listed(0, entry=2, turn=3),
		syllabus_page('기말고사 30%', inner=True, entry=4, turn=4, controls=[BACK]),
		question='Compare the grading of both semesters.',
	)
	b.act('research', 'answered')
	opened = model.given('Reading')[-1]['opened_from']
	assert [(item['line'].split(' · ')[0], item['rows']) for item in opened] == [('학기 2학기', [1]), ('학기 1학기', [2])]


def test_a_class_can_be_opened_once_the_student_confirms_it(client):
	"""The same press was turned down before the student was asked."""
	rows = [control('button', '보기', row='같은 줄', line=i) for i in (1, 2)]
	model = Talker(press('button 보기 in line 1'), ASK, press('button 보기 in line 1'), ANSWER, meant=['Unclear', 'This'])
	b, window = begin(
		client, model, *[syllabus_page(*LINES, controls=rows)] * 2, syllabus_page(PLAN, inner=True, entry=1, turn=1)
	)
	b.act('research', 'choose')
	b.act('pick', 'answered', selected=[0])
	assert window.visits[-1][1:3] == ('use', 1)


def test_the_chosen_class_still_counts_when_nothing_more_can_be_asked(client):
	rows = [control('button', '보기', row='같은 줄', line=i) for i in (1, 2)]
	model = Talker(
		*[ASK] * MAX_ASKS,
		press('button 보기 in line 2'),
		press('button 보기 in line 1'),
		kinds=['Answer'] * 2,
		meant=['Unclear', 'This'],
	)
	b, window = begin(
		client,
		model,
		*[syllabus_page(*LINES, controls=rows)] * (MAX_ASKS + 1),
		syllabus_page(PLAN, inner=True, entry=1, turn=1),
	)
	b.act('research', 'choose')
	b.act('reply', 'choose', text='not sure')
	b.act('reply', 'choose', text='still not sure')
	b.act('pick', 'answered', selected=[0])
	assert window.visits[-1][2] == 1 and 'what the student chose' in notes(model.given('Offered')[-2])


def test_a_document_that_could_not_be_read_is_not_called_absent(client):
	blank = {**syllabus_page(inner=True, entry=1, turn=1), 'notices': [UNREAD_PRINT]}
	rows = [control('button', '보기', row='분반 01', line=1)]
	b, _ = begin(client, Talker(press('button 보기 in line 1'), STOP), syllabus_page(LINES[0], controls=rows), blank)
	assert b.act('research', 'blocked')['issue'] == 'navigation'
	listed = syllabus_page(LINES[0], controls=rows)
	# It never opened, and the list was shown again.
	b, _ = begin(client, Talker(press('button 보기 in line 1'), STOP), listed, {'state': 'temporary'}, listed)
	assert b.act('research', 'blocked')['issue'] == 'navigation'
	# The press did nothing at all.
	still = {**listed, 'notices': [UNCHANGED]}
	b, _ = begin(client, Talker(press('button 보기 in line 1'), STOP), listed, still)
	assert b.act('research', 'blocked')['issue'] == 'navigation'
	# It opened on the second try and does not hold the answer.
	again = [press('button 보기 in line 1'), press('button 보기 in line 1'), STOP]
	details = syllabus_page(PLAN, inner=True, entry=1, turn=1)
	model = Talker(*again)
	model.reading = MISSING
	b, _ = begin(client, model, listed, {'state': 'temporary'}, listed, details)
	assert b.act('research', 'blocked')['issue'] == 'absent'


def in_a_syllabus(*lines):
	return compose(raw(*lines), KEY, ROOT, inner=True, entry=1, turn=1)[0]['lines']


@pytest.mark.parametrize(
	'typed',
	[
		'509-6123',
		'509 - 6123',
		'509.6123',
		'509 6123',
		'509-6100으로',
		'051 - 509 - 6123',
		'051) 509-6123',
		'+82 10 2222 3333',
		'+82-10-2222-3333',
		'+82 (0)51 509 6123',
		'010–2222–3333',
		'010 · 2222 · 3333',
		'010- 2222- 3333',
		'010- · 2222- · 3333',
		'010-22 22-3333',
		'010-2222-',
		'2222-3333',
		'내선 6123',
		'교내 6123번',
		'ext. 6123',
		'TEL 6123',
		'☎ 6123',
		'연락처: 6123',
		'6123 (내선)',
		'kim @ bufs.ac.kr',
		'kim(at)bufs.ac.kr',
		'kim at bufs.ac.kr',
		'kim골뱅이bufs.ac.kr',
		'kim(골뱅이)naver.com',
		'kim @bufs.ac.kr',
		'kim@',
		'kim · @bufs.ac.kr',
		'카톡 kimprof',
		'카카오톡 ID: kimprof',
		'카카오톡: kimprof',
		'010/2222/3333',
		'010, 2222, 3333',
		'kim@bufs,ac,kr',
		'kim [at] bufs [dot] ac [dot] kr',
		'kim AT bufs DOT ac DOT kr',
		'kim · @ · bufs.ac.kr',
		'이메일: kimprof',
		'전화번호 · 6123',
	],
)
def test_a_contact_in_a_syllabus_is_hidden_however_it_was_typed(typed):
	shown = in_a_syllabus(f'사전 문의 · {typed}')[0]
	assert '[' in shown and not any(part in shown for part in ('kim', '6123', '6100', '2222', '3333'))


@pytest.mark.parametrize(
	'text',
	[
		'과제 분량 · 500-1000자 · 어휘 3000-5000',
		'2025-2026학년도 · 2026-1000 과정',
		'분반 01 · 정원 300 · 2026학년도 2학기',
		'시간 · 월1,2 · 09:00-10:15 · D405',
		'출석 20 · 중간고사 20 · 기말고사 20 · 발표 20 · 기타 20',
		'1주차 · 03-02 ~ 03-08 · 2주차 · 03-09 ~ 03-15',
		'제3주 · Business E-mail Writing · Unit 3 · 토론',
		'과제 · e-mail 제출 · 20% · 3주',
		'제5주 · How to write an E-mail · 9/24(목) 수업일수 1/4선 · NA',
		'1 · E-mail English · Paul Emmerson · Macmillan · 2013',
		'수업 장소 @ D405 · A+ @ 4.5 · 과제 (at) 23:59',
		'자료 · resources at www.cambridge.org',
		'교내 2025년 행사 · 전화 영어 3주 · text 2023 · 교내 300시간 봉사 · 교내 1000자 에세이',
		'제3주 · E-mail · Unit 3 · 토론',
		'과제 제출방법 · E-mail · 20%',
		'제5주 · Kakao Bank 사례 · KakaoPay 사례 · 비즈니스 이메일 Writing',
	],
)
def test_study_facts_are_not_taken_for_a_contact(text):
	assert in_a_syllabus(text) == [text] and mask(text) == text


@pytest.mark.parametrize(
	'text', ['IEEE 754-2008', '학수번호 205-1001', '석차 010 · 100 · 1000', '장학금 500-2000', '05-06 07-08 09-10']
)
def test_the_wide_patterns_stay_within_the_syllabus(text):
	assert mask(text) == text and compose(raw(text), 'grades', ROOT)[0]['lines'] == [text]


def test_what_stands_beside_a_contact_caption_is_hidden_on_both_sides_of_the_boundary():
	lines = [
		'연락처 및 · 내선 6123 · 상담안내',
		'E-mail · kim.bufs · (Office Hours)',
		'강의실 · D405',
		'연락처 및 · 상담안내 · I217',
	]
	hidden = ['연락처 및 · [개인정보] · 상담안내', 'E-mail · [개인정보] · (Office Hours)', *lines[2:]]
	assert in_a_syllabus('연락처 및 E-mail · 연구실 · 6123 · kimprof') == ['연락처 및 E-mail · [개인정보]']
	view, _ = compose(raw(*lines), KEY, ROOT, inner=True, entry=1, turn=1)
	assert view['lines'] == hidden
	reply_ = checked_reply('use', {'state': 'page', 'cursor': '0' * 32, **view, 'lines': lines}, KEY)
	assert reply_['lines'] == hidden


def test_a_tab_is_named_by_its_panel_and_many_filters_do_not_shred_a_page():
	lines = [f'줄 {i}' for i in range(300)]
	tab = {'kind': 'tab', 'label': '상세', 'row': '줄 1', 'at': 2, 'active': False}
	view, _ = compose(raw(*lines, controls=[tab]), KEY, ROOT)
	assert view['controls'][0]['row'] == '줄 1' and 'line' not in view['controls'][0]
	filters = [
		{'kind': 'choice', 'label': '구분', 'row': line, 'at': i, 'options': ['가'], 'selected': 0}
		for i, line in enumerate(lines)
	]
	assert compose(raw(*lines, controls=filters), KEY, ROOT)[0]['part'] == [1, 3]


@pytest.mark.parametrize(
	'bad',
	[
		{'text': ''},
		{'text': '가' * 201},
		{'text': 'See https://elsewhere.test'},
		{'text': '<b>Which?</b>'},
		{'choices': list(range(1, MAX_OFFERED + 2))},
	],
)
def test_an_unusable_question_is_explained_to_the_explorer_and_never_shown(client, bad):
	model = Talker({**ASK, **bad}, ANSWER)
	b, _ = begin(client, model, syllabus_page(*(f'{line} · {i}' for i in range(5) for line in LINES)))
	b.act('research', 'answered')
	assert notes(model.given('Offered')[-1])


def test_the_student_is_not_asked_forever(client):
	model = Talker(*[ASK] * (MAX_ASKS + 1), ANSWER, kinds=['Answer'] * MAX_ASKS)
	b, _ = begin(client, model, *[syllabus_page(*LINES)] * (MAX_ASKS + 1))
	b.act('research', 'choose')
	for i in range(MAX_ASKS):
		b.act('reply', 'choose' if i + 1 < MAX_ASKS else 'answered', text='not sure')


def test_closing_forgets_the_paused_lookup(client):
	b, window = begin(client, Talker(ASK), syllabus_page(*LINES))
	b.act('research', 'choose')
	flow = next(iter(client.app.state.private_sessions.active.values())).records
	assert flow.paused
	asyncio.run(flow.revoke())
	assert flow.paused is None and not flow.meant and window.closed


def test_a_class_that_is_not_there_is_not_called_a_loading_problem(client):
	model = Talker(STOP)
	model.reading = MISSING
	b, _ = begin(client, model, syllabus_page('조회된 자료가 없습니다.'))
	result = b.act('research', 'blocked')
	assert result['issue'] == 'absent' and '(lines: 1)' in result['looked'][0]


def test_a_class_question_reaches_the_portal_even_when_confirmed_by_hand(client):
	class Confirmed(Talker):
		async def structured(self, messages, schema, **kwargs):
			if schema is Purpose:
				return Purpose(actor='Public', operation='Class')
			return await super().structured(messages, schema, **kwargs)

	model = Confirmed(intent='General')
	b = Browser(client)
	client.app.state.private_interpreter = model
	b.act('plan', 'general', text=VAGUE)
	model.intent = 'Class'
	assert b.act('personal', 'consent')['report']['id'] == KEY


def raw(*lines, controls=(), identity=()):
	return {'lines': list(lines), 'controls': list(controls), 'printed': [], 'moving': False, 'identity': list(identity)}


def test_finding_needs_every_word_and_ignores_spaces_and_capitals():
	assert matching(['College English: Speaking', '영어 토론 입문', '영어읽기'], 'englishspeaking') == []
	assert matching(['College English: Speaking', '영어 토론 입문', '영어읽기'], 'SPEAKING college') == [0]
	assert matching(['College English: Speaking', '영어 토론 입문', '영어읽기'], '영어토론') == [1]


def test_a_found_line_brings_its_own_button_from_any_part():
	lines = [f'과목 {i} ' + '가' * 100 for i in range(300)]
	controls = [{'kind': 'button', 'label': '보기', 'row': line[:20], 'at': i} for i, line in enumerate(lines)]
	view, items = compose(raw(*lines, controls=controls), KEY, ROOT, sought='과목 287')
	assert view['lines'] == [lines[287]] and view['part'] == [1, 1] and view['sought'] == '과목 287'
	assert [item.get('index') for item in items if item['kind'] == 'button'] == [287]
	assert [item['kind'] for item in view['controls']] == ['button', 'find', 'whole']
	missed, _ = compose(raw(*lines, controls=controls), KEY, ROOT, sought='없는 과목')
	assert missed['sought'] == '' and missed['notices'] and missed['part'][1] > 1


def test_a_button_names_its_line_even_when_rows_start_alike():
	lines = ['# 목록', *(f'{"같은 말로 시작하는 줄 " * 8}{i}' for i in range(300))]
	controls = [{'kind': 'button', 'label': '보기', 'row': line, 'at': i} for i, line in enumerate(lines) if i]
	for extra in ({}, {'part': 3}, {'sought': '줄 27'}):
		view, items = compose(raw(*lines, controls=controls), KEY, ROOT, **extra)
		pairs = [
			(view['lines'][c['line'] - 1], lines[i['index'] + 1])
			for c, i in zip(view['controls'], items, strict=True)
			if 'line' in c
		]
		assert pairs and all(seen == real for seen, real in pairs)
		assert checked_reply('use', {'state': 'page', 'cursor': '0' * 32, **view}, KEY)['state'] == 'page'
		wrong = {**view, 'controls': [{**view['controls'][0], 'line': len(view['lines']) + 1}]}
		assert checked_reply('use', {'state': 'page', 'cursor': '0' * 32, **wrong}, KEY)['state'] == 'expired'


def test_finding_never_confirms_a_hidden_value():
	lines = ['성명 · 홍길동 · 학번 · 20260001', '연락처 · ' + PHONE, *(f'과목 {i} ' + '가' * 100 for i in range(300))]
	for secret in ('홍길동', '20260001', PHONE, '2222'):
		view, _ = compose(raw(*lines, identity=['홍길동', '20260001']), KEY, ROOT, sought=secret)
		assert view['sought'] == '' and secret not in json.dumps(view, ensure_ascii=False)


def test_every_row_button_of_a_long_list_can_be_reached():
	lines = [f'과목 {i}' for i in range(500)]
	controls = [{'kind': 'button', 'label': '보기', 'row': line, 'at': i} for i, line in enumerate(lines)]
	filters = [{'kind': 'field', 'label': f'조건 {i}', 'at': 0} for i in range(6)]
	reached, part, last = set(), 0, 1
	while part < last:
		view, items = compose(raw(*lines, controls=[*filters, *controls]), KEY, ROOT, part=part)
		reached |= {item['index'] for item in items if item['kind'] == 'button'}
		assert not view['notices'] and len(items) <= MAX_CONTROLS + 3
		part, last = part + 1, view['part'][1]
	assert len(reached) == 500


def test_only_its_own_page_can_open_a_printed_window():
	here, window = ROOT + REPORTS[KEY].address, ROOT + '/MRD/LESN/LESN2010P_RD.aspx?year=2026'
	assert destination(window, here, windows=REPORTS[KEY].windows) == ''
	assert destination(window, here) is None
	assert destination(window, ROOT + REPORTS['offered_courses'].address, windows=REPORTS['offered_courses'].windows) is None
	for other in ('/MRD/LESN/LESN2010P_RD.aspx/x', '/MRD/LESN/OTHER.aspx', '/MRD/LESN/LESN2010P_RD%2Easpx'):
		assert destination(ROOT + other, here, windows=REPORTS[KEY].windows) is None
	assert destination(window.replace('m.bufs', 'n.bufs'), here, windows=REPORTS[KEY].windows) is None


def test_a_find_without_words_is_refused_at_the_boundary():
	cursor = '0' * 32
	assert valid_action('use', KEY, cursor, 5, None, '마이클')
	assert not valid_action('use', KEY, cursor, 5, None, '') and not valid_action('use', KEY, cursor, 5, None, '가' * 41)


async def campus_with_classes(api, log):
	async def serve(route):
		request = route.request
		log.append((request.method, request.url.removeprefix(ROOT)))
		report = REPORTS[KEY]
		if not request.url.startswith((ROOT, PRINT_SERVICE)):
			body = ''
		elif request.url == HOME:
			body = '<!doctype html><meta charset="utf-8">' + campus((report.address, report.title))
		else:
			body = reply(request.method, request.url, request.post_data or '')
		headers = {'access-control-allow-origin': '*'}
		if body is None:
			return await route.fulfill(status=404, body='')
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=body, headers=headers)

	portal = await connected(api, serve)
	await portal.page.goto(HOME)
	assert await portal.verify()
	first = await portal.navigate('survey', KEY)
	log.clear()
	return portal, await portal.navigate('follow', KEY, first['cursor'], 1)


def control_of(view, kind):
	return next(i for i, item in enumerate(view['controls'], 1) if item['kind'] == kind)


@pytest.mark.asyncio
async def test_a_class_is_found_by_professor_and_its_syllabus_is_read_whole():
	api, log = pytest.importorskip('playwright.async_api'), []
	portal, view = await campus_with_classes(api, log)
	try:
		assert view['part'][1] > 10 and len(CLASSES) > 1200 and not view['notices']
		log.clear()
		view = await portal.navigate('use', KEY, view['cursor'], control_of(view, 'find'), text='마이클 speaking')
		assert len(view['lines']) == 3 and all('마이클' in line for line in view['lines']) and not log
		second = next(i for i, item in enumerate(view['controls'], 1) if '분반 02' in item.get('row', ''))
		view = await portal.navigate('use', KEY, view['cursor'], second)
		assert checked_reply('use', view, KEY)['state'] == 'page'
		text = '\n'.join(view['lines'])
		assert view['inner'] and 'Students hold weekly debates' in text and '제15주' in text
		assert '비율(%) · 출석 10% · 중간고사 25% · 기말고사 25% · 토의토론 15% · 발표 25% · 계 100%' in text
		assert PHONE not in text and EMAIL not in text and '연락처 및 E-mail · [개인정보]\n' in text
		assert [item['kind'] for item in view['controls'] if item['usable']] == ['back']
		assert [call for call in log if call[0] == 'POST'] == [('POST', REPORTS[KEY].address), ('POST', PRINT_SERVICE)]
		view = await portal.navigate('use', KEY, view['cursor'], pick(view, '이전 화면으로 돌아가기'))
		assert not view['inner'] and view['part'][0] == 1 and view['sought'] == ''
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_lookup_on_the_page_clears_what_was_being_found():
	api, log = pytest.importorskip('playwright.async_api'), []
	portal, view = await campus_with_classes(api, log)
	try:
		view = await portal.navigate('use', KEY, view['cursor'], control_of(view, 'find'), text='카를로스')
		assert len(view['lines']) == 2
		view = await portal.navigate('use', KEY, view['cursor'], pick(view, '과목명/코드'), text='토론')
		view = await portal.navigate('use', KEY, view['cursor'], pick(view, '조회'))
		assert view['sought'] == '' and any('영어토론입문' in line for line in view['lines']) and view['part'] == [1, 1]
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_professor_is_never_taken_for_the_student(monkeypatch):
	"""The syllabus may caption its teacher as 성명, and staff type their contacts in their own way."""
	api, log = pytest.importorskip('playwright.async_api'), []
	sheets = portal_classes._sheets
	retyped = {'담당교수': '성명', PHONE: '509-6123', EMAIL: 'kim @ bufs.ac.kr'}
	classes = [replace(c, professor='Michael Smith') if c.professor == '마이클' else c for c in CLASSES]
	monkeypatch.setattr(portal_classes, 'CLASSES', classes)
	monkeypatch.setattr(
		portal_classes, '_sheets', lambda c: [[(x, y, w, retyped.get(t, t)) for x, y, w, t in sheet] for sheet in sheets(c)]
	)
	portal, view = await campus_with_classes(api, log)
	try:
		view = await portal.navigate('use', KEY, view['cursor'], control_of(view, 'find'), text='michael speaking')
		found = view['lines']
		view = await portal.navigate(
			'use', KEY, view['cursor'], next(i for i, c in enumerate(view['controls'], 1) if c['label'] == '보기')
		)
		assert view['inner'] and not any(part in line for line in view['lines'] for part in ('6123', 'kim'))
		view = await portal.navigate('use', KEY, view['cursor'], pick(view, '이전 화면으로 돌아가기'))
		view = await portal.navigate('use', KEY, view['cursor'], control_of(view, 'find'), text='michael speaking')
		assert view['lines'] == found and 'Michael Smith' in ' '.join(found)
	finally:
		await portal.close()
