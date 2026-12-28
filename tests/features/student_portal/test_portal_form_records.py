"""A form that needs something from the student's own records: the agent looks it up, copies it and says so. All fictional."""

import json

import pytest

import test_private_api
from student_portal.records.boundary import valid_action
from student_portal.records.catalog import FORMS
from student_portal.records.research import Belongs, Entry, Meaning, recorded
from student_portal.records.worker import LINE_BYTES
from test_portal_dialogue import HAND, Listener, Portal, card
from test_portal_forms import entry, helping
from test_portal_research import control, link, notes
from test_private_records import screen

client = test_private_api.client

ABSENCE, TIMETABLE = 'excused_absence', 'timetable'
LINE = '영어회화 · ENG101 · 01분반 · 화 3-4교시 · 박마이클'
COURSES = ['선택', 'ENG101 영어회화', 'JPN202 일본문화']


class Desk(Portal):
	"""An absence form with a course and a reason, and the timetable. The form is empty each time it is opened."""

	def __init__(self):
		super().__init__()
		self.course, self.reason = 0, ''

	def sheet(self):
		return screen(
			ABSENCE,
			'공인결석 신청',
			controls=[
				control('choice', '과목', options=COURSES, selected=self.course),
				control('field', '사유', value=self.reason),
				control('button', '신청'),
			],
		)

	async def navigate(self, op, key, *, cursor=None, choice=None, option=None, text=None, filling=False, lookup=False):
		assert filling == (key == ABSENCE), 'Only the form itself is ever filled in.'
		self.log.append(f'{op} {key}')
		if op == 'survey':
			self.course, self.reason = 0, ''
			return link(key)
		if op == 'use':
			self.course, self.reason = (self.course if option is None else option), text or self.reason
		return {'state': 'page', 'cursor': '0' * 32, **(self.sheet() if key == ABSENCE else screen(key, LINE))}

	async def present(self, key):
		self.log.append(f'present {key}')
		filled = [('과목', COURSES[self.course]), ('사유', self.reason)]
		return {
			'state': 'shown',
			'filled': [{'label': name, 'value': value} for name, value in filled if value not in ('', '선택')],
		}


def absence(portal, model, **more):
	agent = helping(portal, model, key=ABSENCE, **more)
	agent.scope, agent.question = (ABSENCE, TIMETABLE), '화요일 영어 수업 공인결석 신청 도와줘. 예비군 훈련이야'
	return agent


@pytest.mark.asyncio
async def test_the_course_is_looked_up_in_the_timetable_and_the_student_is_told_where_it_came_from():
	portal = Desk()
	model = Listener(
		{'move': 'open', 'page': TIMETABLE},
		{'move': 'open', 'page': ABSENCE, 'keep': [1]},
		{'move': 'fill', 'entries': [entry('과목', 2), entry('사유', text='예비군 훈련')]},
		HAND,
		origins=[['Record', 'Said']],
	)
	shown = await absence(portal, model).run()
	assert portal.log[-1] == f'present {ABSENCE}'
	assert list(shown.handover.filled) == [
		{'label': '과목', 'value': 'ENG101 영어회화', 'copied': True},
		{'label': '사유', 'value': '예비군 훈련'},
	]
	assert model.given('Origin')[0]['records'] == [LINE]
	assert not [step for step in portal.log if step.startswith('use') and TIMETABLE in step]


@pytest.mark.asyncio
async def test_what_no_record_states_is_asked_and_not_copied():
	portal = Desk()
	model = Listener(
		{'move': 'open', 'page': TIMETABLE},
		{'move': 'open', 'page': ABSENCE, 'keep': [1]},
		{'move': 'fill', 'entries': [entry('과목', 3), entry('사유', text='병원 진료')]},
		HAND,
		origins=[['Record', 'Record']],
	)
	shown = await absence(portal, model).run()
	assert not shown.handover.filled
	assert 'The student did not say this, so ask them: 과목, 사유' in notes(model.given('Offered')[-1])


@pytest.mark.asyncio
async def test_nothing_is_filled_in_or_handed_over_on_another_page():
	portal = Desk()
	model = Listener(
		{'move': 'open', 'page': TIMETABLE}, HAND, {'move': 'fill', 'entries': []}, {'move': 'stop'}, {'move': 'stop'}
	)
	result = await absence(portal, model).run()
	assert not result.handover and not [step for step in portal.log if step.startswith(('use', 'present'))]
	said = notes(model.given('Offered')[-1])
	assert 'before you hand it over' in said and 'before you fill anything in' in said


@pytest.mark.parametrize(
	'words,whole,known',
	[
		('ENG101 영어회화', False, True),
		('JPN202 일본문화', False, False),
		('ENG10', True, False),
		('01', True, True),
		('화 3', True, True),
		('화 7', True, False),
		('…', False, False),
		('', True, False),
	],
)
def test_a_copied_value_stands_in_the_record(words, whole, known):
	assert recorded(words, [LINE], whole) is known


def test_a_form_may_be_offered_with_other_records_that_are_never_forms(client):
	b = card(client, Listener(related=[TIMETABLE, 'contact_details']))
	b.model.source = ABSENCE
	offer = b.act('plan', 'consent', text='공인결석 신청 도와줘')
	assert [page['id'] for page in offer['related']] == [TIMETABLE] and offer['filling']
	data = b.model.given('Selection')[0]
	assert set(data['catalog']) == set(FORMS) and TIMETABLE in data['only_for_related']
	assert not {'contact_details', 'dorm'} & set(data['only_for_related'])
	b.model.intent, b.model.source = 'Own', 'grades'
	b.act('plan', 'consent', text='내 평점은?')
	assert 'only_for_related' not in b.model.given('Selection')[-1]


class Interpreter(Listener):
	"""Also says what the places are called in English."""

	def __init__(self, *moves, meanings=(), **more):
		super().__init__(*moves, **more)
		self.meanings = list(meanings)

	async def structured(self, messages, schema, **kwargs):
		reply = await super().structured(messages, schema, **kwargs)
		return reply.model_copy(update={'meanings': self.meanings}) if schema is Belongs else reply


ASKED = {'move': 'ask', 'text': 'Which course is it, and why were you absent?', 'fields': ['과목', '사유']}


@pytest.mark.asyncio
async def test_a_student_who_writes_english_reads_what_each_place_and_option_means():
	means = [Meaning(name='Course', options=['Choose', 'English Conversation', 'Japanese Culture']), Meaning(name='Reason')]
	model = Interpreter(ASKED, meanings=means)
	asked = await absence(Desk(), model, speaks='English').run()
	course, reason = asked.question.fields
	assert (course['label'], course['means']) == ('과목', 'Course') and course['options'] == COURSES
	assert course['options_mean'] == ['Choose', 'English Conversation', 'Japanese Culture'] and reason['means'] == 'Reason'
	assert model.given('Belongs')[0]['language'] == 'English'


@pytest.mark.asyncio
@pytest.mark.parametrize('speaks,means', [('Korean', []), ('English', [Meaning(name='Course')])])
async def test_a_place_keeps_its_own_words_when_there_is_nothing_to_explain_or_an_explanation_is_missing(speaks, means):
	model = Interpreter(ASKED, meanings=means)
	asked = await absence(Desk(), model, speaks=speaks).run()
	assert all('means' not in place for place in asked.question.fields)
	assert ('language' in model.given('Belongs')[0]) == (speaks == 'English')


PLAN = '첫째 학기에는 회화를 듣습니다.\n둘째 학기에는 번역을 배웁니다. ' * 60


@pytest.mark.parametrize(
	'kind,text,fine',
	[
		({'type': 'long'}, PLAN, True),
		({'type': 'long', 'size': 100}, PLAN, False),
		({}, PLAN, False),
		({}, '둘째 줄이\n있어요', False),
		({'type': 'long'}, '가' * 4001, False),
		({'type': 'long'}, 'a\x00b', False),
	],
)
def test_only_a_long_place_takes_paragraphs(kind, text, fine):
	agent = helping(Desk(), Listener(), key=ABSENCE)
	view = {**screen(ABSENCE, controls=[control('field', '학업 계획', **kind)]), 'cursor': '0' * 32}
	assert (agent.entry_problem(view, Entry(control=1, text=text)) == '') is fine


def test_paragraphs_reach_the_browser_only_for_a_form_that_is_filled_in():
	step = ('0' * 32, 1, None)
	assert valid_action('use', ABSENCE, *step, PLAN.strip(), True)
	assert not valid_action('use', ABSENCE, *step, PLAN.strip(), False)
	assert not valid_action('use', TIMETABLE, *step, 'a\nb', False)
	assert not valid_action('use', ABSENCE, *step, '가' * 4001, True)
	command = {'op': 'use', 'report': ABSENCE, 'text': '😀' * 4000, 'filling': True}
	assert len(json.dumps(command)) < LINE_BYTES
