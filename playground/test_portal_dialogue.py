"""What a student can say at any point: a question in between, another wish, stop, go on. Every record is fictional."""

import json
from hashlib import sha256
from uuid import uuid4

import pytest

import test_private_api
from conversations import Conversations, NotFound
from profiles import Profile
from server import COOKIE
from student_portal.records.reasoning import Access, Reading, Reply
from test_portal_forms import FORM, Helper
from test_portal_research import notes
from test_private_records import Browser, Window, screen

client = test_private_api.client

HAND = {'move': 'hand', 'text': '확인하고 저장을 눌러 주세요.'}
ASK = {'move': 'ask', 'text': '어떤 점이 좋았나요?'}
ANSWER = {'move': 'answer', 'keep': [1]}


class Listener(Helper):
	"""Understands each message the way the test says."""

	def __init__(self, *moves, access=(), replies=(), **more):
		super().__init__(*moves, **more)
		self.access, self.replies = list(access), list(replies)

	async def structured(self, messages, schema, **kwargs):
		data = json.loads(messages[-1]['content'])
		if schema is Access and self.access:
			self.inputs.append(('Access', data))
			return Access(**self.access.pop(0))
		if schema is Reply and self.replies:
			self.inputs.append(('Reply', data))
			return Reply(**self.replies.pop(0))
		return await super().structured(messages, schema, **kwargs)


class Portal(Window):
	"""Any page of the portal with one line on it. It remembers what was done, and who had the form."""

	def __init__(self):
		super().__init__()
		self.signed_in, self.log, self.filled = True, [], []
		self.line = '평점평균 · 3.9'

	async def navigate(self, op, key, *, cursor=None, choice=None, option=None, text=None, filling=False, lookup=False):
		self.log.append(f'{op} {key}')
		if op == 'survey':
			return await super().navigate(op, key)
		return {'state': 'page', 'cursor': '0' * 32, **screen(key, self.line)}

	async def present(self, key):
		self.log.append(f'present {key}')
		return {'state': 'shown', 'filled': self.filled}


def card(client, model, *, form=True):
	b = Browser(client, 'ko')
	b.window = Portal()
	client.app.state.portal_factory = lambda: b.window
	client.app.state.private_interpreter = b.model = model
	model.intent, model.source = ('Fill', FORM) if form else ('Own', 'grades')
	model.reading = Reading(result='Direct', evidence=[1], reply='화면에 그렇게 나와요.')
	return b


def handed(client, *moves, **more):
	"""A form the student has in front of them."""
	b = card(client, Listener(HAND, *moves, **more))
	b.act('plan', 'consent', text='수업평가 같이 써 줘. 좋았던 점은 발표 연습이야')
	b.act('research', 'waiting')
	b.act('resume', 'submit')
	return b


def same_step(b, action, **kwargs):
	"""A message that leaves everything on screen as it is."""
	reply = b.post(b.payload(action, **kwargs))
	assert reply.status_code == 200, reply.text
	result = reply.json()['result']
	assert result['step'] == b.step
	return result


def test_a_public_question_in_between_leaves_the_open_form_alone(client):
	b = handed(client, ANSWER, replies=[{'kind': 'General', 'public': '수업평가는 언제까지 할 수 있나요?'}])
	result = same_step(b, 'reply', text='근데 이거 언제까지야?')
	assert (result['stage'], result['aside']) == ('submit', '수업평가는 언제까지 할 수 있나요?')
	assert b.window.log[-1] == f'present {FORM}'
	# The form is still the student's, and giving it back works as before.
	b.act('done', 'answered')


@pytest.mark.parametrize('sent', [True, False])
def test_a_form_that_was_not_sent_yet_comes_back_to_the_student_once(client, sent):
	b = card(client, Listener(HAND, ANSWER))
	b.window.nothing_sent, b.window.filled = True, [{'label': '좋았던 점', 'value': '발표 연습'}]
	b.act('plan', 'consent', text='수업평가 같이 써 줘. 좋았던 점은 발표 연습이야')
	b.act('research', 'waiting')
	b.act('resume', 'submit')
	early = same_step(b, 'done')
	assert early['unsent'] and early['stage'] == 'submit' and b.window.log[-1] == f'present {FORM}'
	# Whoever presses it again wants the assistant to look, whether they sent it by then or not.
	b.window.nothing_sent = not sent
	assert 'unsent' not in b.act('done', 'answered') and b.window.log[-1] == f'reclaim {FORM}'


def test_a_page_that_only_opened_an_empty_form_goes_straight_on(client):
	b = handed(client, ANSWER)
	b.window.nothing_sent = True
	assert 'unsent' not in b.act('done', 'answered') and b.window.log[-1] == f'reclaim {FORM}'


def test_the_browser_speaks_the_language_of_the_student(client):
	b = handed(client)
	assert b.window.language == 'ko'


def test_a_public_question_keeps_the_assistants_own_question_open(client):
	b = card(
		client,
		Listener(ASK, HAND, replies=[{'kind': 'General', 'public': '수업평가 결과는 교수님이 보나요?'}, {'kind': 'Answer'}]),
	)
	b.act('plan', 'consent', text='수업평가 같이 써 줘')
	b.act('research', 'waiting')
	b.act('resume', 'choose')
	result = same_step(b, 'reply', text='이거 교수님이 봐?')
	assert (result['ask'], result['aside']) == (ASK['text'], '수업평가 결과는 교수님이 보나요?')
	b.act('reply', 'submit', text='발표 연습이 좋았어요')


def test_a_number_in_a_question_in_between_never_leaves_the_card(client):
	b = handed(client, replies=[{'kind': 'General', 'public': '계좌 1002-555-123456 은 어디서 바꾸나요?'}])
	assert '123456' not in str(same_step(b, 'reply', text='계좌는 어디서 바꿔? 1002-555-123456'))


def test_another_wish_waits_until_the_student_lets_go_of_the_form_and_the_form_can_be_taken_up_again(client):
	b = handed(client, ANSWER, HAND, ANSWER, replies=[{'kind': 'New'}])
	result = same_step(b, 'reply', text='내 평점은?')
	assert result['leaving'] == '내 평점은?' and b.window.log[-1] == f'present {FORM}'
	b.model.intent, b.model.source = 'Own', 'grades'
	b.model.readings = [Reading(result='Direct', evidence=[1], reply='평점평균은 3.9예요.')]
	offer = b.act('leave', 'consent', text='내 평점은?')
	assert b.window.log[-1] == f'reclaim {FORM}' and 'filling' not in offer
	assert [page['id'] for page in offer['kept']] == [FORM]
	done = b.act('research', 'answered')
	assert done['answer'] == '평점평균은 3.9예요.' and [page['id'] for page in done['kept']] == [FORM]
	again = b.act('continue', 'submit', selected=[0])
	assert again['filling'] and 'kept' not in again and again['question'].startswith('수업평가 같이 써 줘')
	assert b.window.log[-3:] == [f'survey {FORM}', f'follow {FORM}', f'present {FORM}']
	step = b.model.given('Offered')[-1]
	assert 'opened afresh' in notes(step) and '발표 연습' in step['request']
	assert b.post(b.payload('continue', selected=[0])).status_code == 409


def test_a_form_question_is_left_at_once_because_nothing_of_the_students_own_is_on_the_page(client):
	b = card(client, Listener(ASK, replies=[{'kind': 'New'}]))
	b.act('plan', 'consent', text='수업평가 같이 써 줘')
	b.act('research', 'waiting')
	b.act('resume', 'choose')
	b.model.intent, b.model.source = 'Own', 'grades'
	offer = b.act('reply', 'consent', text='아 그전에 내 평점은?')
	assert [page['id'] for page in offer['kept']] == [FORM] and not [step for step in b.window.log if 'reclaim' in step]


@pytest.mark.parametrize('said', [True, False], ids=['in words', 'with the button'])
def test_a_student_who_stops_gets_the_page_taken_back_and_can_still_go_on_later(client, said):
	b = handed(client, HAND, replies=[{'kind': 'Stop'}])
	ended = b.act('reply', 'ended', text='아 그냥 나중에 할래') if said else b.act('stop', 'ended')
	assert ended['handed'] and [page['id'] for page in ended['kept']] == [FORM]
	assert b.window.log[-1] == f'reclaim {FORM}'
	b.act('continue', 'submit', selected=[0])


def test_a_misunderstood_request_can_be_corrected_before_anything_is_opened(client):
	b = card(client, Listener())
	b.act('plan', 'consent', text='휴학 신청 도와줘')
	b.model.source = 'leave'
	offer = b.act('plan', 'consent', text='아니 복학 말이야')
	assert offer['report']['id'] == 'leave' and not b.window.opened
	assert b.model.given('Access')[-1]['previous_question'] == '휴학 신청 도와줘'


def test_starting_over_forgets_the_talk_but_not_the_sign_in(client):
	b = handed(client, ANSWER)
	start = b.act('fresh', 'question')
	assert start['connected'] and 'question' not in start and b.window.log[-1] == f'reclaim {FORM}'
	b.model.intent, b.model.source = 'Own', 'grades'
	offer = b.act('plan', 'consent', text='내 평점은?')
	assert offer['connected'] and 'previous_question' not in b.model.given('Access')[-1]
	b.act('research', 'answered')
	assert b.window.opened == 1


def test_a_second_wish_is_offered_after_the_first(client):
	both = '내 평점 알려 주고 수업평가도 같이 써 줘'
	first = {'intent': 'Own', 'first': '내 평점 알려 줘', 'later': '수업평가도 같이 써 줘'}
	b = card(client, Listener(access=[first, {'intent': 'Fill'}]), form=False)
	offer = b.act('plan', 'consent', text=both)
	assert (offer['question'], offer['later']) == (first['first'], first['later'])
	b.act('research', 'waiting')
	assert b.act('resume', 'answered')['later'] == first['later']
	assert b.model.given('Offered')[0]['earlier_messages_of_the_student'] == [both]
	b.model.source = FORM
	assert 'later' not in b.act('plan', 'consent', text=first['later'])


def test_another_try_at_the_same_question_needs_no_second_permission(client):
	b = card(client, Listener({'move': 'stop'}, ANSWER), form=False)
	b.act('plan', 'consent', text='내 평점은?')
	b.act('research', 'waiting')
	b.model.offline = False
	b.model.readings = [Reading(result='Missing', evidence=[], reply='')]
	b.act('resume', 'blocked')
	assert b.act('retry', 'answered')['evidence'][0]['text'] == b.window.line
	assert b.window.log == ['survey grades', 'follow grades'] * 2


def test_the_rows_of_a_preview_are_never_read_by_a_second_try(client):
	b = card(client, Listener({'move': 'stop'}, {'move': 'stop'}), form=False)
	b.act('plan', 'consent', text='내 평점은?')
	b.act('connect', 'waiting')
	b.act('verify', 'review')
	assert b.post(b.payload('retry')).status_code == 409


@pytest.mark.parametrize('intent,site', [('Eclass', 'eclass'), ('Library', 'library'), ('StudyRooms', 'study_rooms')])
def test_what_another_site_knows_is_sent_there(client, intent, site):
	b = card(client, Listener(access=[{'intent': intent}]))
	assert b.act('plan', 'elsewhere', text='이번 주 과제 뭐 있어?')['site'] == site
	assert not b.window.opened


def test_a_general_question_is_put_so_that_it_can_be_searched(client):
	b = card(client, Listener(access=[{'intent': 'General', 'public': '휴학 신청 기간은 언제인가요?'}]))
	assert b.act('plan', 'general', text='그거 언제까지야?')['public'] == '휴학 신청 기간은 언제인가요?'


def test_a_long_reply_reaches_the_form_and_a_long_first_question_does_not(client):
	plan = '교환학생을 준비하면서 ' + '계획을 자세히 적었습니다. ' * 60
	b = handed(client, HAND, replies=[{'kind': 'Answer'}])
	b.act('reply', 'submit', text=plan)
	assert b.model.given('Offered')[-1]['asked_back'][-1]['student'] == plan.strip()
	assert b.post(b.payload('reply', text='가' * 2001)).status_code == 400
	assert b.post(b.payload('fresh', text='x')).status_code == 400
	b.act('fresh', 'question')
	assert b.post(b.payload('plan', text=plan)).status_code == 400


def test_a_lost_session_starts_again_with_what_the_student_had_answered(client):
	b = card(client, Listener(HAND))
	b.act('plan', 'consent', text='수업평가 같이 써 줘', said=['발표 연습이 좋았어요', '계좌는 1002-555-123456'])
	b.act('research', 'waiting')
	b.act('resume', 'submit')
	step = b.model.given('Offered')[-1]
	assert step['earlier_messages_of_the_student'][0] == '발표 연습이 좋았어요' and '123456' not in str(b.model.inputs)
	assert b.post(b.payload('reply', text='네', said=['x'])).status_code == 400


def test_the_card_knows_the_conversation_it_was_opened_from(tmp_path):
	conversations = Conversations(tmp_path / 'talk.sqlite3')
	try:

		def ask(task, parent=None, **result):
			sent = conversations.submit('owner', str(uuid4()), parent, task, 2)
			conversations.finish(sent.run_id, {'type': 'done', 'status': 'completed', 'answer': '답', 'success': True, **result})
			return sent.message_id

		first = ask('국가장학금 2차는 언제까지야?')
		last = ask('그거 신청 도와줘', first, offer='student_records', wish='국가장학금 2차 신청서 작성 도움')
		known = conversations.said_before('owner', last)
		assert known == {
			'task': '그거 신청 도와줘',
			'said': ['국가장학금 2차는 언제까지야?'],
			'meaning': '국가장학금 2차 신청서 작성 도움',
		}
		with pytest.raises(NotFound):
			conversations.said_before('someone else', last)
	finally:
		conversations.close()


def test_a_card_opened_from_the_chat_is_told_what_was_said_there(client):
	store = client.app.state.runs.store
	owner = sha256(client.cookies[COOKIE].encode()).hexdigest()

	def ask(task, parent=None, **result):
		sent = client.portal.call(store.submit, owner, str(uuid4()), parent, task, 2)
		done = {'type': 'done', 'status': 'completed', 'answer': '답', 'success': True, **result}
		client.portal.call(store.finish, sent.run_id, done)
		return sent.message_id

	def forget():
		with store.db:
			store.db.execute('DELETE FROM turns')

	saved = Profile(name='홍길동', department='일본어융합학부', interests=('clubs_and_events',), note='비밀 메모')
	client.portal.call(store.save_profile, owner, saved)
	try:
		last = ask(
			'그거 신청 도와줘', ask('국가장학금은 언제까지야?'), offer='student_records', wish='국가장학금 신청서 작성 도움'
		)
		b = card(client, Listener())
		b.act('plan', 'consent', text='그거 신청 도와줘', about=last)
		heard = b.model.given('Access')[-1]
		assert heard['earlier_messages_of_the_student'] == ['국가장학금은 언제까지야?']
		assert heard['what_the_request_means_in_the_whole_chat'] == '국가장학금 신청서 작성 도움'
		assert heard['what_the_student_saved_about_themselves'] == {'department': '일본어융합학부'}
		assert '홍길동' not in str(b.model.inputs) and '비밀 메모' not in str(b.model.inputs)
		# Another question from the same card has a meaning of its own.
		b.act('plan', 'consent', text='수업평가도 도와줘', about=last)
		assert 'what_the_request_means_in_the_whole_chat' not in b.model.given('Access')[-1]
		# A message that is not theirs tells nothing.
		b.act('plan', 'consent', text='그거 신청 도와줘', about=str(uuid4()))
	finally:
		client.portal.call(forget)


def filled_in(client, *moves, **more):
	"""The same with something the agent filled in, so that an early look brings the form back."""
	b = card(client, Listener(HAND, *moves, **more))
	b.window.nothing_sent, b.window.filled = True, [{'label': '좋았던 점', 'value': '발표 연습'}]
	b.act('plan', 'consent', text='수업평가 같이 써 줘. 좋았던 점은 발표 연습이야')
	b.act('research', 'waiting')
	b.act('resume', 'submit')
	return b


def test_each_time_a_form_is_handed_over_it_comes_back_once(client):
	b = filled_in(client, HAND)
	assert same_step(b, 'done')['unsent']
	b.act('done', 'submit')
	assert same_step(b, 'done')['unsent']


def test_a_form_that_was_sent_before_is_not_called_unsent_after_a_change(client):
	b = filled_in(client, HAND, ANSWER)
	b.window.nothing_sent = False
	b.act('reply', 'submit', text='좋았던 점만 조금 고쳐 줘')
	b.window.nothing_sent = True
	assert 'unsent' not in b.act('done', 'answered')


def test_the_end_does_not_deny_what_was_sent_before(client):
	"""수업평가 has a form for each course. The student sent the first one and stops when they are asked about the next."""
	b = handed(client, ASK)
	b.window.nothing_sent = False
	b.act('done', 'choose')
	b.window.nothing_sent = True
	ended = b.act('stop', 'ended')
	assert ended['handed'] and ended['kept'][0]['sent']


@pytest.mark.parametrize('sent', [True, False])
@pytest.mark.parametrize('end', ['stop', 'no answer', 'another question'])
def test_a_kept_form_says_whether_something_was_sent_from_it(client, end, sent):
	moves = {'stop': [], 'no answer': [{'move': 'stop'}] * 2, 'another question': [ANSWER]}[end]
	b = handed(client, *moves, replies=[{'kind': 'New'}])
	b.window.nothing_sent = not sent
	if end == 'another question':
		assert same_step(b, 'reply', text='내 평점은?')['leaving']
		b.model.intent, b.model.source = 'Own', 'grades'
		b.act('leave', 'consent', text='내 평점은?')
		last = b.act('research', 'answered')
	else:
		last = b.act('stop', 'ended') if end == 'stop' else b.act('done', 'blocked')
	assert [form.get('sent', False) for form in last['kept']] == [sent]


class Down(Listener):
	"""Gemini, which can stop answering."""

	down = False

	async def structured(self, messages, schema, **kwargs):
		return None if self.down else await super().structured(messages, schema, **kwargs)


def test_a_message_that_gemini_never_answers_leaves_the_form_with_the_student(client):
	b = card(client, Down(HAND, ANSWER))
	b.act('plan', 'consent', text='수업평가 같이 써 줘. 좋았던 점은 발표 연습이야')
	b.act('research', 'waiting')
	b.act('resume', 'submit')
	b.model.down = True
	assert same_step(b, 'reply', text='근데 이거 언제까지야?')['unheard']
	assert b.window.log[-1] == f'present {FORM}'
	b.model.down = False
	b.act('done', 'answered')


def test_many_questions_in_between_do_not_end_an_open_form(client):
	b = handed(client, ANSWER, replies=[{'kind': 'General', 'public': '언제까지인가요?'}] * 65)
	for _ in range(65):
		assert same_step(b, 'reply', text='언제까지야?')['stage'] == 'submit'
	b.act('done', 'answered')
