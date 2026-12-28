"""Filling in a form with the student: what they said goes in, and only they send it. Every page is fictional."""

import asyncio
import json
from urllib.parse import parse_qs

import pytest

import test_private_api
from student_portal.records.boundary import valid_action
from student_portal.records.catalog import FORMS, HOME, REPORTS
from student_portal.records.reasoning import Reading, Reply
from student_portal.records.research import FORM_LIMITS, WORDLESS, Belongs, Given, Investigation, Origin, step_for
from student_portal.records.window import HELD, UNSENT
from test_portal_research import Planner, notes, press
from test_private_records import Browser, Window, screen
from test_record_window import PAGES, ROOT, campus, connected, pick

client = test_private_api.client

FORM = 'course_evaluation'
ADDRESS = REPORTS[FORM].address


async def form(api, sent, key=FORM, filling=True):
	"""The fictional form behind its real address. A saved form is answered with a message and the list."""
	body = (PAGES / 'evaluation.html').read_text(encoding='utf-8')

	async def serve(route):
		request = route.request
		text = body if request.url == ROOT + REPORTS[key].address else campus((REPORTS[key].address, REPORTS[key].title))
		if request.method == 'POST':
			sent.append(parse_qs(request.post_data, keep_blank_values=True))
			text = body.replace('미완료', '완료') + "<script>alert('저장되었습니다.')</script>"
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=text)

	portal = await connected(api, serve)
	await portal.page.goto(HOME)
	assert await portal.verify()
	link = await portal.navigate('survey', key, filling=filling)
	return portal, await portal.navigate('follow', key, link['cursor'], 1, filling=filling)


@pytest.mark.asyncio
async def test_a_form_is_filled_in_by_the_agent_and_sent_by_the_student():
	api = pytest.importorskip('playwright.async_api')
	sent = []
	portal, view = await form(api, sent)
	try:

		async def use(label, **extra):
			return await portal.navigate('use', FORM, view['cursor'], pick(view, label), filling=True, **extra)

		view = await use('평가하기')
		assert {c['label']: (c['options'], c['selected']) for c in view['controls'] if c['kind'] == 'choice'} == {
			'1 · 수업 목표가 분명했다': (['매우 그렇다', '보통이다', '그렇지 않다'], -1),
			'2 · 과제가 도움이 되었다': (['매우 그렇다', '보통이다', '그렇지 않다'], -1),
			'3. 이 수업을 추천하겠습니까?': (['예', '아니오'], -1),
			'위 내용은 본인이 작성했습니다': (['선택 안 함', '선택함'], 0),
		}
		view = await use('1 · 수업 목표가 분명했다', option=0)
		view = await use('2 · 과제가 도움이 되었다', option=1)
		view = await use('3. 이 수업을 추천하겠습니까?', option=0)
		view = await use('좋았던 점', text='발표 연습이 많아서 좋았습니다')
		assert [c['selected'] for c in view['controls'] if c['kind'] == 'choice'] == [0, 1, 0, 0]
		# The agent cannot send it. With answers in the form, its buttons are not even pressed.
		view = await use('저장')
		assert view['notices'] == [HELD] and not sent

		assert (await portal.present(FORM))['state'] == 'shown'
		# The student ticks what only they may confirm, and presses the button themselves.
		page = portal.report
		page.on('dialog', lambda box: box.accept())
		await page.check('[name=agree]')
		await page.click('text=저장')
		await page.wait_for_function('document.body.textContent.includes("경영학원론") && document.querySelector("#form").hidden')
		view = await portal.navigate('reclaim', FORM, filling=True)
		assert sent == [{'q1': ['5'], 'q2': ['3'], 'q3': ['Y'], 'note': ['발표 연습이 많아서 좋았습니다'], 'agree': ['1']}]
		assert view['notices'] == ['저장하시겠습니까?', '저장되었습니다.']
		assert '과목명 대학영어 · 분반 01 · 담당교수 마이클 · 평가여부 완료' in view['lines']
		assert await portal.navigate('reclaim', FORM, filling=True) == {'state': 'expired'}
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_question_left_open_by_the_student_is_declined_when_the_page_is_given_back():
	api = pytest.importorskip('playwright.async_api')
	sent = []
	portal, view = await form(api, sent)
	try:
		view = await portal.navigate('use', FORM, view['cursor'], pick(view, '평가하기'), filling=True)
		rating = pick(view, '1 · 수업 목표가 분명했다')
		view = await portal.navigate('use', FORM, view['cursor'], rating, option=2, filling=True)
		assert (await portal.present(FORM))['state'] == 'shown'
		await portal.report.evaluate('() => { setTimeout(() => document.querySelector("[type=submit]").click()) }')
		await asyncio.sleep(0.3)
		assert len(portal.boxes) == 1
		assert await portal.valid()
		view = await portal.navigate('reclaim', FORM, filling=True)
		assert not sent and view['notices'] == ['저장하시겠습니까?', UNSENT]
		assert view['controls'][pick(view, '1 · 수업 목표가 분명했다') - 1]['selected'] == 2
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('key', [FORM, 'leave', 'degree_deferral'])
async def test_a_form_is_only_read_until_the_student_asks_for_help_with_it(key):
	api = pytest.importorskip('playwright.async_api')
	portal, view = await form(api, [], key=key, filling=False)
	try:
		assert not any(item['usable'] for item in view['controls'])
		assert await portal.navigate('use', key, view['cursor'], 1) == {'state': 'expired'}
		assert await portal.present(key) == {'state': 'expired'} and not portal.presenting
		# Help cannot begin in the middle of a lookup. It takes a new visit.
		assert await portal.navigate('look', key, filling=True) == {'state': 'expired'}
	finally:
		await portal.close()


def test_only_a_form_can_be_opened_for_help_and_only_a_press_on_it_can_be_a_lookup():
	cursor = '0' * 32
	assert all(valid_action('survey', key, filling=True) for key in FORMS)
	assert not any(valid_action('survey', key, filling=True) for key in REPORTS if key not in FORMS)
	assert valid_action('use', FORM, cursor, 1, filling=True, lookup=True)
	assert not valid_action('use', FORM, cursor, 1, lookup=True) and not valid_action('look', FORM, filling=True, lookup=True)
	assert not valid_action('reclaim', FORM) and valid_action('reclaim', FORM, filling=True)


GOAL, WORK, ADVICE = '1 · 수업 목표가 분명했다', '2 · 과제가 도움이 되었다', '3. 이 수업을 추천하겠습니까?'
NOTE, AGREE = '좋았던 점', '위 내용은 본인이 작성했습니다'


class Helper(Planner):
	"""Plays back moves that name controls by their words, and says where each entry came from."""

	def __init__(self, *moves, origins=(), private=(), **more):
		super().__init__(*moves, **more)
		self.origins = list(origins)
		# The places that are left to the student, by their words.
		self.private = private
		self.reply = 'Answer'

	async def structured(self, messages, schema, **kwargs):
		if schema is Reply:
			return Reply(kind=self.reply)
		if schema is Origin:
			reply = Origin(origins=self.origins.pop(0))
			self.inputs.append(('Origin', json.loads(messages[-1]['content'])))
			return reply
		if schema is Belongs:
			asked = json.loads(messages[-1]['content'])
			self.inputs.append(('Belongs', asked))
			places = [place['name'] for place in asked['places'].values()]
			return Belongs(belongs=['Page' if any(words in name for words in self.private) else 'Chat' for name in places])
		if self.moves and 'move' in schema.model_fields:
			shown = json.loads(messages[-1]['content'])['controls']

			def number(words):
				return next(int(i) for i, text in shown.items() if words in text)

			move = dict(self.moves.pop(0))
			if 'fields' in move:
				move['fields'] = [number(words) for words in move['fields']]
			if 'entries' in move:
				move['entries'] = [{**entry, 'control': number(entry['control'])} for entry in move['entries']]
			self.moves.insert(0, move)
		return await super().structured(messages, schema, **kwargs)


def entry(words, option=0, text=''):
	return {'control': words, 'option': option, 'text': text}


async def nothing():
	pass


def helping(portal, model, key=FORM, **more):
	return Investigation(
		browser=portal,
		model=model,
		check=nothing,
		progress=lambda phase: None,
		scope=(key,),
		question='마이클 교수님 수업평가 도와줘',
		language='ko',
		**{'filling': True, 'limits': FORM_LIMITS, **more},
	)


OPEN_FORM = press('button 평가하기')


@pytest.mark.asyncio
async def test_the_student_answers_in_the_chat_checks_the_real_page_and_sends_it():
	api = pytest.importorskip('playwright.async_api')
	sent = []
	portal, _ = await form(api, sent)
	model = Helper(
		OPEN_FORM,
		{'move': 'ask', 'text': '문항마다 어떻게 느꼈는지 알려 주세요.', 'fields': [GOAL, WORK, ADVICE, NOTE]},
		{
			'move': 'fill',
			'entries': [
				entry(GOAL, 1),
				entry(WORK, 2),
				entry(ADVICE, 1),
				entry(NOTE, text='발표 연습이 많았다'),
				entry(AGREE, 2),
			],
		},
		{'move': 'hand', 'text': '내용을 확인하고 본인 작성에 체크한 뒤 저장을 눌러 주세요.'},
		{'move': 'answer', 'keep': []},
		effects=['Shows'],
		origins=[['Said', 'Said', 'Said', 'Said', 'Reserved']],
		readings=[Reading(result='Direct', evidence=[2], reply='수업평가가 저장되었다고 나와요.')],
	)
	agent = helping(portal, model)
	try:
		asked = await agent.run()
		assert [place['label'] for place in asked.question.fields] == [GOAL, WORK, ADVICE, NOTE]
		assert asked.question.fields[0] == {'label': GOAL, 'options': ['매우 그렇다', '보통이다', '그렇지 않다'], 'value': ''}
		shown = await agent.resume('1번 매우 그렇다, 2번 보통, 추천해요. 발표 연습이 많았던 게 좋았어요')
		assert list(shown.handover.filled) == [
			{'label': GOAL, 'value': '매우 그렇다'},
			{'label': WORK, 'value': '보통이다'},
			{'label': ADVICE, 'value': '예'},
			{'label': NOTE, 'value': '발표 연습이 많았다'},
		]
		assert not sent and AGREE in notes(model.given('Offered')[-1])
		portal.report.on('dialog', lambda box: box.accept())
		await portal.report.check('[name=agree]')
		await portal.report.click('text=저장')
		done = await agent.give_back()
		assert done.answer['answer'] == '수업평가가 저장되었다고 나와요.'
		assert done.answer['evidence'][0]['text'] == '포털 메시지 · 저장되었습니다.'
		assert sent == [{'q1': ['5'], 'q2': ['3'], 'q3': ['Y'], 'note': ['발표 연습이 많았다'], 'agree': ['1']}]
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_answers_given_in_the_places_themselves_go_in_without_another_opinion():
	api = pytest.importorskip('playwright.async_api')
	sent = []
	portal, _ = await form(api, sent)
	model = Helper(
		OPEN_FORM,
		{'move': 'ask', 'text': '문항마다 어떻게 느꼈는지 알려 주세요.', 'fields': [GOAL, WORK, ADVICE, NOTE]},
		{'move': 'hand', 'text': '본인 작성에 체크한 뒤 저장을 눌러 주세요.'},
		effects=['Shows'],
	)
	agent = helping(portal, model)
	try:
		fields = (await agent.run()).question.fields
		assert fields[3] == {'label': NOTE, 'options': [], 'value': '', 'type': 'long', 'size': 60}
		said = Given(0, option=0), Given(2, option=1), Given(3, text='발표 연습이 많았다')
		shown = await agent.resume('1번 매우 그렇다, 추천하지 않아요', given=said)
		assert list(shown.handover.filled) == [
			{'label': GOAL, 'value': '매우 그렇다'},
			{'label': ADVICE, 'value': '아니오'},
			{'label': NOTE, 'value': '발표 연습이 많았다'},
		]
		# Nobody had to judge where these came from, and what was left open is still open.
		assert not model.given('Origin') and not sent
		assert '3 of 3 entries are in.' in notes(model.given('Offered')[-1])
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_the_student_is_never_asked_in_the_chat_for_what_belongs_on_the_page():
	api = pytest.importorskip('playwright.async_api')
	portal, _ = await form(api, [])
	model = Helper(
		OPEN_FORM,
		{'move': 'ask', 'text': '확인 항목을 알려 주세요.', 'fields': [AGREE]},
		{'move': 'ask', 'text': '문항과 확인 항목을 알려 주세요.', 'fields': [GOAL, AGREE]},
		effects=['Shows'],
		private=[AGREE],
	)
	agent = helping(portal, model)
	try:
		result = await agent.run()
		assert [place['label'] for place in result.question.fields] == [GOAL]
		assert 'None of those places is one to ask about' in notes(model.given('Offered')[-1])
		# Each place is judged once.
		judged = [place['name'] for data in model.given('Belongs') for place in data['places'].values()]
		assert [name.endswith(words) for name, words in zip(judged, (AGREE, GOAL), strict=True)] == [True, True]
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_personal_number_typed_into_a_place_stays_out_of_the_form_and_answers_to_a_changed_form_are_not_forced_in():
	api = pytest.importorskip('playwright.async_api')
	portal, _ = await form(api, [])
	model = Helper(
		OPEN_FORM,
		{'move': 'ask', 'text': '좋았던 점을 알려 주세요.', 'fields': [NOTE]},
		{'move': 'ask', 'text': '이 문항은 어땠나요?', 'fields': [GOAL]},
		{'move': 'ask', 'text': '다시 알려 주세요.', 'fields': [GOAL]},
		effects=['Shows'],
	)
	agent = helping(portal, model)
	try:
		await agent.run()
		await agent.resume('좋았던 점: [전화번호]', given=(Given(0, text='010-1234-5678'),))
		assert not await portal.report.input_value('[name=note]')
		assert 'The student enters it on the page.' in notes(model.given('Offered')[-1])
		# While the student was thinking, the page got another question in front of the one they answered.
		await portal.report.evaluate("""() => document.querySelector('[name=q1]').closest('tr').before(
			Object.assign(document.createElement('tr'), { innerHTML: '<td>0</td><td>출석을 잘했다</td><td><input type=radio name=q0 value=1></td><td><input type=radio name=q0 value=2></td><td><input type=radio name=q0 value=3></td>' }))""")
		await agent.resume('1번 매우 그렇다', given=(Given(0, option=0),))
		assert not await portal.report.locator('input:checked').count()
		assert 'The form looks different now.' in notes(model.given('Offered')[-1])
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_question_that_keeps_coming_without_words_still_reaches_the_student():
	"""Gemini did this three times in a row on a fictional leave form, and the help ended there."""
	api = pytest.importorskip('playwright.async_api')
	portal, _ = await form(api, [])
	wordless = {'move': 'ask', 'text': '', 'fields': [GOAL, WORK]}
	model = Helper(OPEN_FORM, wordless, wordless, wordless, effects=['Shows'])
	agent = helping(portal, model)
	try:
		result = await agent.run()
		assert WORDLESS in notes(model.given('Offered')[-1])
		assert result.question.text and [place['label'] for place in result.question.fields] == [GOAL, WORK]
	finally:
		await portal.close()


def test_the_words_for_the_student_are_written_before_any_number():
	"""After empty numbers, Gemini left the words empty in about half of its questions."""
	names = list(step_for(3, [FORM], filling=True).model_json_schema()['properties'])
	assert names[:4] == ['seen', 'keep', 'move', 'text'] and {'control', 'option', 'fields', 'entries'} <= set(names[4:])


@pytest.mark.asyncio
async def test_a_question_with_three_full_english_sentences_is_asked_at_once():
	api = pytest.importorskip('playwright.async_api')
	portal, _ = await form(api, [])
	words = ' '.join(
		['Applications are open until 15 January, and you cannot cancel online once you have sent the form to the office.'] * 5
	)
	agent = helping(portal, Helper(OPEN_FORM, {'move': 'ask', 'text': words, 'fields': [GOAL]}, effects=['Shows']))
	try:
		assert (await agent.run()).question.text == words
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_an_answer_the_student_never_gave_is_not_filled_in_and_the_agent_cannot_send_the_form():
	api = pytest.importorskip('playwright.async_api')
	sent = []
	portal, _ = await form(api, sent)
	model = Helper(
		OPEN_FORM,
		{'move': 'fill', 'entries': [entry(GOAL, 1), entry(WORK, 1)]},
		{'move': 'use', 'control': 7},
		{'move': 'use', 'control': 7},
		{'move': 'use', 'control': 7},
		# A name that sounds harmless makes no difference once the form holds an answer.
		effects=['Shows', 'Shows'],
		origins=[['Said', 'Unsaid']],
	)
	agent = helping(portal, model)
	try:
		result = await agent.run()
		last = model.given('Offered')[-1]
		assert last['only_the_student_can_use'] == ['평가하기', '저장'] and GOAL in str(last['controls'])
		assert WORK in notes(last) and 'Only the student can use that control.' in notes(last)
		assert 'now "매우 그렇다"' in str(last['controls']) and 'now "보통이다"' not in str(last['controls'])
		assert result.issue == 'form' and not sent and not portal.boxes
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_page_loaded_afresh_gives_the_agent_its_buttons_back_with_an_empty_form():
	api = pytest.importorskip('playwright.async_api')
	portal, _ = await form(api, [])
	model = Helper(
		OPEN_FORM,
		{'move': 'fill', 'entries': [entry(GOAL, 1)]},
		{'move': 'open', 'page': FORM},
		OPEN_FORM,
		{'move': 'hand', 'text': '빈 양식을 확인해 주세요.'},
		effects=['Shows'],
		origins=[['Said']],
	)
	agent = helping(portal, model)
	try:
		result = await agent.run()
		assert result.handover.filled == ()
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_question_may_look_into_a_form_but_fills_in_and_sends_nothing():
	api = pytest.importorskip('playwright.async_api')
	sent = []
	portal, _ = await form(api, sent, filling=False)
	model = Helper(OPEN_FORM, press('button 저장'), press('button 저장'), press('button 저장'), effects=['Shows', 'Search'])
	try:
		result = await helping(portal, model, filling=False).run()
		kept = [row.text for row in result.rows]
		assert any('과제가 도움이 되었다' in text for text in kept)
		# A box that nobody ticked is no filter, so it does not stand in front of every line.
		assert not any('선택 안 함' in text for text in kept)
		assert not sent and await portal.report.evaluate(CHECKED) == []
	finally:
		await portal.close()


class FormWindow(Window):
	"""A form page that remembers when the student had it."""

	def __init__(self):
		super().__init__()
		self.signed_in, self.log = True, []

	async def navigate(self, op, key, *, cursor=None, choice=None, option=None, text=None, filling=False, lookup=False):
		assert filling
		self.log.append(op)
		if op in ('survey',):
			return await super().navigate(op, key, cursor=cursor, choice=choice)
		return {'state': 'page', 'cursor': '0' * 32, **screen(key, '저장되었습니다.')}

	async def present(self, key):
		self.log.append('present')
		return {'state': 'shown', 'filled': []}


def test_a_bank_account_in_the_request_never_reaches_the_model(client):
	b = Browser(client)
	model = client.app.state.private_interpreter = Helper()
	model.intent, model.source = 'Fill', FORM
	wrote = '2027-02-08에 입대해요. 휴학 신청 도와줘. 계좌는 우리은행 1002-555-123456, 번호는 010-1234-5678이야'
	model.offline = True
	assert b.act('plan', 'offline', text=wrote)['draft'] == wrote
	model.offline = False
	assert b.act('plan', 'consent', text=wrote)['filling']
	assert '2027-02-08' in str(model.inputs) and '123456' not in str(model.inputs) and '5678' not in str(model.inputs)


def test_help_with_a_form_is_offered_handed_over_and_reported(client):
	b = Browser(client)
	b.window = FormWindow()
	client.app.state.portal_factory = lambda: b.window
	hand = {'move': 'hand', 'text': '확인하고 저장을 눌러 주세요.'}
	model = client.app.state.private_interpreter = Helper(hand, hand, {'move': 'answer', 'keep': [1]})
	model.intent, model.source = 'Fill', FORM
	model.reading = Reading(result='Direct', evidence=[1], reply='저장되었다고 나와요.')
	offer = b.act('plan', 'consent', text='수업평가 같이 써 줘')
	assert offer['filling'] and offer['report']['id'] == FORM and not b.window.opened
	assert b.post(b.payload('done')).status_code == 409
	assert b.post(b.payload('connect')).status_code == 409
	b.act('research', 'waiting')
	shown = b.act('resume', 'submit')
	assert (shown['ask'], shown['filled'], shown['filling']) == (hand['text'], [], True)
	assert b.post(b.payload('pick', selected=[0])).status_code == 409
	b.act('reply', 'submit', text='1번은 보통으로 바꿔 줘')
	done = b.act('done', 'answered')
	assert done['evidence'][0]['text'] == '저장되었습니다.'
	assert b.window.log == ['survey', 'follow', 'present', 'reclaim', 'present', 'reclaim']
	assert [item['student'] for item in model.given('Offered')[-1]['asked_back']] == [
		'1번은 보통으로 바꿔 줘',
		'I am done with the form on the page.',
	]


def test_the_offer_below_an_answer_about_applying_leads_to_the_form(client):
	b = Browser(client)
	model = client.app.state.private_interpreter = Planner()
	model.intent, model.source = 'General', 'leave'
	assert 'filling' not in b.act('plan', 'general', text='휴학은 어떻게 신청해?')
	offer = b.act('plan', 'consent', text='휴학은 어떻게 신청해?', helping=True)
	assert offer['filling'] and offer['report']['id'] == 'leave'
	assert b.post(b.payload('connect', helping=True)).status_code == 400
	# Having chosen the offer allows nothing else.
	b = Browser(client)
	b.model.intent, b.model.source = 'Forbidden', 'leave'
	b.act('plan', 'unsupported', text='친구 휴학 신청해 줘', helping=True)


def test_every_form_and_no_other_page_can_be_filled_in(client):
	assert {'course_evaluation', 'leave', 'scholarship', 'work_log', 'degree_deferral', 'surveys'} <= set(FORMS)
	assert not {'contact_details', 'dorm', 'topik', 'tuition_receipt'} & set(FORMS)
	b = Browser(client)
	model = client.app.state.private_interpreter = Planner()
	model.intent, model.source = 'Fill', 'contact_details'
	b.act('plan', 'unsupported', text='내 계좌번호 바꿔 줘')
	assert set(model.given('Selection')[0]['catalog']) == set(FORMS)


# Pages that behave in ways a real form might.
HEAD = '<!doctype html><meta charset="utf-8"><div id="divMember"><span class="name">홍길동</span></div><div id="content">'
SCALE = '<tr><th>번호</th><th>문항</th><th>매우 그렇다</th><th>보통이다</th><th>그렇지 않다</th></tr>'
SAVED = "<script>alert('저장되었습니다.')</script>"
CHECK = {'move': 'hand', 'text': '확인해 주세요.'}
COMMENT = '<p><label for="note">좋았던 점</label> <textarea id="note" name="note"></textarea></p>'
CHECKED = '() => [...document.querySelectorAll("input:checked")].map(el => `${el.name}=${el.value}`)'


def rating(number, text, group=''):
	marks = ''.join(f'<td><input type="radio" name="{group}{number}" value="{value}"></td>' for value in (5, 3, 1))
	return f'<tr><td>{number}</td><td>{text}</td>{marks}</tr>'


async def drawn(api, body, sent, others=(), key=FORM):
	"""The form page with this content. A save is answered with the entry for POST, if there is one."""
	others = {name: HEAD + text + '</div>' for name, text in dict(others).items()}

	async def serve(route):
		request, page = route.request, HEAD + f'<h1>{REPORTS[key].title}</h1>{body}</div>'
		if request.method == 'POST' or '?' in request.url:
			sent.append(parse_qs(request.post_data or request.url.partition('?')[2], keep_blank_values=True))
			page = others.get('POST', page)
		elif request.url != ROOT + REPORTS[key].address:
			page = others.get(request.url) or campus((REPORTS[key].address, REPORTS[key].title))
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=page)

	portal = await connected(api, serve)
	await portal.page.goto(HOME)
	assert await portal.verify()
	return portal


def fill(*entries):
	return {'move': 'fill', 'entries': list(entries)}


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'sender', ['this.form.submit()', "this.form.method = 'get'; this.form.submit()", 'setTimeout(() => this.form.submit(), 300)']
)
async def test_a_choice_that_would_send_the_form_is_put_back_and_left_to_the_student(sender):
	api = pytest.importorskip('playwright.async_api')
	sent = []
	body = f"""<form method="post"><p><label for="kind">변경할 구분</label>
		<select id="kind" name="kind" onchange="{sender}"><option value="">선택<option value="M">전공선택</select></p>
		{COMMENT}<button name="save">신청</button></form>"""
	portal = await drawn(api, body, sent)
	model = Helper(fill(entry('변경할 구분', 2), entry(NOTE, text='발표가 좋았다')), CHECK, origins=[['Said', 'Said']])
	try:
		result = await helping(portal, model).run()
		assert not sent and await portal.report.input_value('#kind') == ''
		assert result.handover.filled == ({'label': NOTE, 'value': '발표가 좋았다'},)
		assert 'Leave it to the student' in notes(model.given('Offered')[-1])
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_an_answer_taken_for_a_filter_is_listed_and_still_never_sent():
	api = pytest.importorskip('playwright.async_api')
	sent = []
	portal = await drawn(api, f'<form method="post"><table>{SCALE}{rating(1, "목표")}</table><button>확인</button></form>', sent)
	model = Helper(fill(entry('목표', 1)), press('button 확인'), CHECK, effects=['Shows'], origins=[['Filter']])
	try:
		result = await helping(portal, model).run()
		assert not sent and result.handover.filled == ({'label': '1 · 목표', 'value': '매우 그렇다'},)
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_entries_stay_in_their_own_part_of_a_long_form():
	api = pytest.importorskip('playwright.async_api')
	sections = ''.join(
		f'<h2>{name}</h2><table>{SCALE}' + ''.join(rating(n, f'문항 {n}', group) for n in range(1, 36)) + '</table>'
		for group, name in (('A', '김가상 교수'), ('B', '이가상 교수'))
	)
	portal = await drawn(api, f'<form method="post">{sections}</form>', [])
	model = Helper(press('more'), fill(*(entry(f'{n} · 문항 {n}', 3) for n in (30, 31, 32))), CHECK, origins=[['Said'] * 3])
	try:
		result = await helping(portal, model).run()
		assert await portal.report.evaluate(CHECKED) == ['B30=1', 'B31=1', 'B32=1']
		assert [item['label'] for item in result.handover.filled] == [f'이가상 교수 · {n} · 문항 {n}' for n in (30, 31, 32)]
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_text_the_page_cuts_short_is_listed_as_it_is_there():
	api = pytest.importorskip('playwright.async_api')
	short = COMMENT.replace('name="note"', 'name="note" oninput="this.value = this.value.slice(0, 60)"')
	portal = await drawn(api, f'<form method="post">{short}<button>저장</button></form>', [])
	model = Helper(fill(entry(NOTE, text='가' * 90)), CHECK, origins=[['Said']])
	try:
		result = await helping(portal, model).run()
		assert [len(item['value']) for item in result.handover.filled if item['label'] == NOTE] == [60]
		assert f'"{NOTE}" took only this' in notes(model.given('Offered')[-1])
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_page_that_changes_by_itself_stops_the_filling_and_nothing_is_listed_that_is_not_there():
	api = pytest.importorskip('playwright.async_api')
	portal = await drawn(api, f'<form method="post"><p id="saved">대기</p>{COMMENT}<button>저장</button></form>', [])

	class Late(Helper):
		async def structured(self, messages, schema, **kwargs):
			if schema is Origin:
				await portal.report.evaluate("() => { saved.textContent = '자동 확인' }")
			return await super().structured(messages, schema, **kwargs)

	model = Late(fill(entry(NOTE, text='발표가 좋았다')), CHECK, origins=[['Said']])
	try:
		result = await helping(portal, model).run()
		assert await portal.report.input_value('#note') == '' and result.handover.filled == ()
		assert 'fill in what is missing' in notes(model.given('Offered')[-1])
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_later_choice_that_resets_an_earlier_one_is_not_hidden():
	api = pytest.importorskip('playwright.async_api')
	body = """<form method="post"><p><label for="a">학기</label>
		<select id="a" onchange="b.selectedIndex = 0"><option>1학기<option>2학기</select></p>
		<p><label for="b">변경할 과목</label> <select id="b"><option>선택<option>경영학원론</select></p></form>"""
	portal = await drawn(api, body, [])
	model = Helper(fill(entry('변경할 과목', 2), entry('학기', 2)), CHECK, origins=[['Said'] * 2])
	try:
		result = await helping(portal, model).run()
		assert result.handover.filled == ({'label': '학기', 'value': '2학기'},)
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_what_the_student_changes_on_the_page_is_neither_listed_nor_read():
	api = pytest.importorskip('playwright.async_api')
	portal, _ = await form(api, [])
	moves = [OPEN_FORM, fill(entry(GOAL, 1), entry(NOTE, text='발표가 좋았다')), CHECK, fill(entry(WORK, 1)), CHECK]
	model = Helper(*moves, effects=['Shows'], origins=[['Said'] * 2, ['Said']])
	agent = helping(portal, model)
	try:
		await agent.run()
		await portal.report.check('[name=q1][value="1"]')
		await portal.report.fill('#note', '직접 고친 비밀 글')
		result = await agent.give_back('2번은 매우 그렇다로')
		assert result.handover.filled == ({'label': WORK, 'value': '매우 그렇다'},)
		assert '비밀' not in str(model.inputs)
		assert await portal.report.input_value('#note') == '직접 고친 비밀 글'
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_counter_beside_a_comment_does_not_list_it_twice():
	api = pytest.importorskip('playwright.async_api')
	body = """<form method="post"><table><tr><th>좋았던 점</th><td><textarea id="note" oninput="n.textContent = this.value.length">
		</textarea> <span id="n">0</span>/500자</td></tr></table></form>"""
	portal = await drawn(api, body.replace('>\n\t\t</textarea>', '></textarea>'), [])
	model = Helper(
		fill(entry('field', text='발표가 좋았다')),
		CHECK,
		fill(entry('field', text='토론이 더 좋았다')),
		CHECK,
		origins=[['Said'], ['Said']],
	)
	agent = helping(portal, model)
	try:
		await agent.run()
		result = await agent.give_back('좋았던 점을 바꿔 줘')
		assert [item['value'] for item in result.handover.filled] == ['토론이 더 좋았다']
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_the_save_message_counts_even_when_the_page_moves_on():
	api = pytest.importorskip('playwright.async_api')
	sent, detail = [], ROOT + '/SCRO/SCRO2041.ASPX'
	form_page = f'<form method="post"><table>{SCALE}{rating(1, "목표")}</table><button>저장</button></form>'
	back = f"<script>alert('저장되었습니다.'); location.href = '{REPORTS[FORM].address}'</script>"
	portal = await drawn(
		api, '<p>대학영어 <a href="/SCRO/SCRO2041.ASPX">평가하기</a></p>', sent, {detail: form_page, 'POST': back}
	)
	model = Helper(
		press('link'),
		fill(entry('목표', 1)),
		CHECK,
		{'move': 'answer', 'keep': []},
		effects=['Shows'],
		origins=[['Said']],
		readings=[Reading(result='Direct', evidence=[1], reply='저장되었어요.')],
	)
	agent = helping(portal, model)
	try:
		await agent.run()
		portal.report.on('dialog', lambda box: box.accept())
		await portal.report.click('text=저장')
		await portal.report.wait_for_url(ROOT + REPORTS[FORM].address)
		result = await agent.give_back()
		assert len(sent) == 1 and result.rows[0].text == '포털 메시지 · 저장되었습니다.'
		assert result.answer['answer'] == '저장되었어요.'
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_saved_course_is_no_proof_for_the_next_one():
	api = pytest.importorskip('playwright.async_api')
	sent = []
	portal, _ = await form(api, sent)
	one = [OPEN_FORM, fill(entry(GOAL, 1)), CHECK]
	model = Helper(
		*one,
		{'move': 'open', 'page': FORM},
		*one,
		{'move': 'stop'},
		{'move': 'stop'},
		effects=['Shows'] * 2,
		origins=[['Said']] * 2,
	)
	agent = helping(portal, model)
	try:
		await agent.run()
		portal.report.on('dialog', lambda box: box.accept())
		await portal.report.click('text=저장')
		await portal.report.wait_for_function('document.querySelector("#form").hidden')
		again = await agent.give_back('저장했어. 다음 과목도 해 줘')
		assert again.handover and len(sent) == 1
		result = await agent.give_back()
		assert result.issue == 'unsent' and '저장되었습니다' not in str([row.text for row in result.rows])
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_looking_at_the_list_again_after_sending_does_not_forget_that_the_student_had_the_form():
	api = pytest.importorskip('playwright.async_api')
	portal, _ = await form(api, [])
	ask = {'move': 'ask', 'text': '어떠셨어요?', 'fields': [GOAL]}
	stop = {'move': 'stop'}
	moves = [OPEN_FORM, ask, fill(entry(GOAL, 1)), CHECK, {'move': 'open', 'page': FORM}, {**stop, 'keep': [2]}, stop]
	agent = helping(portal, Helper(*moves, effects=['Shows'], origins=[['Said']]))
	try:
		await agent.run()
		await agent.resume('매우 그렇다')
		assert (await agent.give_back()).issue == 'unsent'
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_guide_page_is_not_handed_over_as_the_form():
	api = pytest.importorskip('playwright.async_api')
	guide = REPORTS['grade_rules']
	link = f'<p><a href="{guide.address}">{guide.title}</a></p>'
	portal = await drawn(api, link, [], {ROOT + guide.address: '<p>기준 안내</p>'})
	model = Helper(press('link'), CHECK, CHECK, CHECK, effects=['Shows'])
	try:
		result = await helping(portal, model).run()
		assert not result.handover and result.issue == 'form' and not portal.presenting
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('after', [(), (entry(NOTE, text='발표가 좋았다'),)])
async def test_a_form_that_sends_itself_later_is_only_handed_over_empty(after):
	api = pytest.importorskip('playwright.async_api')
	sent = []
	body = f"""<form method="post"><p><label for="kind">변경할 구분</label>
		<select id="kind" name="kind" onchange="setTimeout(() => this.form.submit(), 2500)">
		<option value="">선택<option value="M">전공선택</select></p>{COMMENT}<button>신청</button></form>"""
	portal = await drawn(api, body, sent)
	moves = [fill(entry('변경할 구분', 2), *after), CHECK, {'move': 'open', 'page': FORM}, CHECK]
	try:
		result = await helping(portal, Helper(*moves, origins=[['Said'] * (1 + len(after))])).run()
		await asyncio.sleep(2.6)
		assert not sent and result.handover.filled == ()
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_button_sends_nothing_while_a_saved_draft_stands_open():
	api = pytest.importorskip('playwright.async_api')
	sent = []
	marks = rating(1, '목표').replace('value="5"', 'value="5" checked')
	portal = await drawn(api, f'<form method="post"><table>{SCALE}{marks}</table><button>확인</button></form>', sent)
	model = Helper(press('button 확인'), {'move': 'stop'}, {'move': 'stop'}, effects=['Shows'])
	try:
		await helping(portal, model).run()
		assert not sent and '양식을 전송할 수 있어서' in str(model.given('Offered')[-1]['messages'])
	finally:
		await portal.close()


BANK = """<form method="post"><p><label for="grade">TOPIK등급</label> <input id="grade" name="grade"></p>
	<p><label for="bank">은행</label> <input id="bank" name="bank" value="부산은행"></p>
	<p><label for="account">계좌번호</label> <input id="account" name="account"></p>
	<p><label for="holder">예금주</label> <input id="holder" name="holder"></p>
	<p><label for="kin">보호자</label> <input id="kin" name="kin" readonly> <a href="#" onclick="kin.value = '박서준'; return false">검색</a></p>
	<button>신청</button></form>"""


@pytest.mark.asyncio
async def test_what_the_student_types_on_the_page_never_reaches_gemini():
	"""The portal shows it again after saving, spaced in its own way and without any caption that gives it away."""
	api = pytest.importorskip('playwright.async_api')
	sent, key = [], 'topik_application'
	after = """<table><tr><th>신청</th><td>4급 · 부산은행 123-45-678 (TRAN MINH)</td><td>박서준</td></tr></table>
		<button>TRAN MINH 신청취소</button><script>alert('TRAN MINH님 계좌로 지급됩니다.')</script>"""
	portal = await drawn(api, BANK, sent, {'POST': after}, key)
	hand = {'move': 'hand', 'text': '계좌를 입력하고 신청을 눌러 주세요.'}
	model = Helper(fill(entry('TOPIK등급', text='4급')), hand, {'move': 'answer', 'keep': [1]}, origins=[['Said']])
	agent = helping(portal, model, key)
	try:
		assert (await agent.run()).handover
		page = portal.report
		page.on('dialog', lambda box: box.accept())
		await page.fill('#account', '12345678')
		await page.fill('#holder', 'Tran Minh')
		await page.click('text=검색')
		await page.click('button')
		await page.wait_for_selector('text=신청취소', timeout=5000)
		await agent.give_back()
		assert sent[0]['holder'] == ['Tran Minh'] and sent[0]['kin'] == ['박서준']
		seen = json.dumps(model.inputs, ensure_ascii=False)
		assert not any(word in seen.casefold() for word in ('123-45-678', '12345678', 'tran', '박서준'))
		last = model.given('Offered')[-1]
		assert '4급 · 부산은행 [개인정보] ([개인정보])' in str(last) and '[개인정보]님 계좌로 지급됩니다.' in str(last)
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_dates_are_filled_in_and_a_place_for_a_file_is_named():
	api = pytest.importorskip('playwright.async_api')
	sent, key = [], 'excused_absence'
	body = """<form method="post"><table><tr><th>결석일</th><td><input type="date" name="day"></td><th>시작</th>
		<td><input type="time" name="from"></td></tr><tr><th>증빙서류</th><td colspan="3"><input type="file" name="proof"></td></tr></table>
		<button>신청</button></form>"""
	portal = await drawn(api, body, sent, key=key)
	day, start = '결석일 (YYYY-MM-DD)', '시작 (HH:MM)'
	wrong, right = entry(day, text='내일'), fill(entry(day, text='2026-12-24'), entry(start, text='09:00'))
	model = Helper(fill(wrong), right, CHECK, origins=[['Said'], ['Said', 'Said']])
	agent = helping(portal, model, key)
	try:
		result = await agent.run()
		assert list(result.handover.filled) == [{'label': day, 'value': '2026-12-24'}, {'label': start, 'value': '09:00'}]
		assert f'"{day}" did not take that entry.' in str(model.given('Offered')[1])
		assert '증빙서류 · [파일 첨부]' in str(model.given('Offered')[0]) and not sent
	finally:
		await portal.close()


REASON = '<select name="{0}"><option value="">선택<option value="M">군 입대<option value="S">질병</select>'


@pytest.mark.asyncio
async def test_a_form_of_dropdowns_only_is_sent_by_nobody_but_the_student():
	"""Its button was taken for a harmless one. The student presses it, and the agent carries on from there."""
	api = pytest.importorskip('playwright.async_api')
	sent, key = [], 'leave'
	reasons = ''.join(f'<p><label>{name}</label> {REASON.format(name)}</p>' for name in ('휴학사유', '휴학기간'))
	opened = f'<form method="post"><p><label>휴학사유</label> {REASON.format("why")}</p><button>신청</button></form>'
	portal = await drawn(
		api, f'<form method="post">{reasons}<button name="new">신규</button></form>', sent, {'POST': opened}, key
	)
	ask = {'move': 'hand', 'text': '신규를 눌러 주세요.'}
	done = {'move': 'hand', 'text': '확인하고 신청을 눌러 주세요.'}
	model = Helper(press('button 신규'), ask, fill(entry('휴학사유', 2)), done, effects=['Shows'], origins=[['Said']])
	agent = helping(portal, model, key)
	try:
		result = await agent.run()
		assert not sent and result.handover.text == ask['text']
		assert 'ask them to press it' in notes(model.given('Offered')[-1])
		await portal.report.click('text=신규')
		await portal.report.wait_for_selector('text=신청')
		result = await agent.give_back()
		assert len(sent) == 1 and list(result.handover.filled) == [{'label': '휴학사유', 'value': '군 입대'}]
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('effect,sends', [('Search', 1), ('Shows', 0)])
async def test_beside_an_open_place_only_a_lookup_is_sent(effect, sends):
	api = pytest.importorskip('playwright.async_api')
	sent, key = [], 'category_change'
	term = '<p><label for="t">학기</label> <select id="t" name="t"><option>1학기<option>2학기</select></p>'
	portal = await drawn(api, f'<form method="post">{term}<button>조회</button></form>', sent, key=key)
	try:
		await helping(portal, Helper(press('button 조회'), CHECK, effects=[effect]), key).run()
		assert len(sent) == sends
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_checking_the_list_with_a_filter_after_sending_still_counts_as_sent():
	api = pytest.importorskip('playwright.async_api')
	sent = []
	term = '<p><label for="t">학기</label> <select id="t"><option>1학기<option>2학기</select></p>'
	body = f'{term}<form method="post"><table>{SCALE}{rating(1, "목표")}</table><button>저장</button></form>'
	portal = await drawn(api, body, sent)
	moves = [fill(entry('목표', 1)), CHECK, {'move': 'open', 'page': FORM}, fill(entry('학기', 2))]
	stop = {'move': 'stop'}
	agent = helping(portal, Helper(*moves, stop, stop, origins=[['Said'], ['Filter']]))
	try:
		await agent.run()
		await portal.report.click('text=저장')
		result = await agent.give_back()
		assert len(sent) == 1 and result.issue == 'unsent'
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_slow_page_does_not_unlock_the_buttons_after_a_filter():
	api = pytest.importorskip('playwright.async_api')
	sent = []
	body = """<form method="post"><p><label for="c">과목</label>
		<select id="c" name="c" onchange="fetch('/slow')"><option value="">선택<option value="M">회계원리</select></p>
		<button>확인</button></form>"""
	portal = await drawn(api, body, sent)

	async def slow(route):
		await asyncio.sleep(8)
		await route.fulfill(status=200, body='ok')

	await portal.context.route('**/slow', slow)
	model = Helper(fill(entry('과목', 2)), press('button 확인'), CHECK, effects=['Shows'], origins=[['Filter']])
	try:
		result = await helping(portal, model).run()
		assert not sent and result.handover
	finally:
		await portal.close()


def test_contact_details_in_a_reply_are_hidden_before_gemini_reads_it(client):
	b = Browser(client)
	b.window = FormWindow()
	client.app.state.portal_factory = lambda: b.window
	model = client.app.state.private_interpreter = Helper(CHECK, CHECK)
	model.intent, model.source = 'Fill', FORM
	b.act('plan', 'consent', text='수업평가 같이 써 줘')
	b.act('research', 'waiting')
	b.act('resume', 'submit')
	b.act('reply', 'submit', text='이메일 답장이 빨랐다고 써 줘. 내 번호는 010-1234-5678')
	assert '1234' not in str(model.inputs) and '이메일 답장이 빨랐다고 써 줘' in str(model.inputs)


def test_using_the_live_view_of_a_form_keeps_the_session_open_and_watching_it_does_not(client):
	from test_private_api import BASE, request_private

	class Shown(FormWindow):
		live, view_finished, closed = True, False, False

		async def display(self):
			screen_bytes = asyncio.StreamReader()
			screen_bytes.feed_data(b'RFB test')

			class Input:
				def write(self, packet):
					screen_bytes.feed_data(b'seen')

				async def drain(self):
					pass

				def close(self):
					pass

			class Process:
				stdin, stdout, returncode = Input(), screen_bytes, 0

				async def wait(self):
					return 0

			return Process()

	b = Browser(client)
	b.window = Shown()
	client.app.state.portal_factory = type('Live', (), {'live': True, '__new__': lambda cls: b.window})
	start = request_private(client, 'start_records', language='ko').json()
	b.proof, b.step = start['proof'], start['step']
	model = client.app.state.private_interpreter = Helper(CHECK)
	model.intent, model.source = 'Fill', FORM
	b.act('plan', 'consent', text='수업평가 같이 써 줘')
	b.act('research', 'waiting')
	shown = b.act('resume', 'submit')
	connection = next(iter(client.app.state.private_sessions.active.values()))
	early = connection.deadline = connection.deadline - 600
	with client.websocket_connect('ws://127.0.0.1/api/portal/display', headers={'Origin': BASE}) as sock:
		sock.send_json({'proof': b.proof, 'step': shown['step']})
		assert sock.receive_bytes() == b'RFB test'
		# A request for the next picture comes without anyone being there.
		sock.send_bytes(b'\x03\x01')
		assert sock.receive_bytes() == b'seen' and connection.deadline == early
		sock.send_bytes(b'\x04\x01')
		assert sock.receive_bytes() == b'seen' and connection.deadline > early + 500
