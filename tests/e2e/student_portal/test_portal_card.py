"""The student portal card in the chat: what it shows for each step, and what it sends. The private API is a stand-in, the page is real."""

import json
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app import main
from app.features.notices import routes as notices_routes
from tests.support.chat_page import paint, serve_app, visit_chat
from tests.support.portal import Local

pytestmark = pytest.mark.browser

VIEW = '<!doctype html><body><script>parent.loads = (parent.loads || 0) + 1;</script><canvas width=758 height=608 tabindex=0></canvas>'
LEAVE = {'id': 'leave', 'path': '학적 → 온라인 휴·복학 신청', 'en': 'Leave or return application', 'automatic': True}
ABSENCE = {'id': 'excused_absence', 'path': '수업 → 공인결석계 신청', 'en': 'Excused absence request', 'automatic': True}
CONTACTS = {'id': 'contact_details', 'path': '학적 → 개인정보 변경', 'en': 'Contact details', 'automatic': False}
GRADES = {'id': 'grades', 'path': '성적 → 전체성적조회', 'en': 'All grades', 'automatic': True}
FORM = {
	'stage': 'submit',
	'filling': True,
	'report': LEAVE,
	'ask': 'Check it, then press 신청.',
	'filled': [{'label': '사유', 'value': '입대'}],
}
CONSENT = {'stage': 'consent', 'filling': True, 'report': LEAVE}
ASK = {'stage': 'choose', 'filling': True, 'report': LEAVE, 'ask': 'What should I write?', 'choices': []}
WISH = 'I want to take a leave'


class Portal:
	"""Answers each action with the next view that was prepared for it."""

	def __init__(self, **views):
		self.views = {name: list(found) if isinstance(found, list) else [found] for name, found in views.items()}
		self.calls, self.step, self.topic, self.lost, self.gaps, self.left = [], str(uuid4()), 0, False, 0, 900
		self.public = 'The library opens at 9.'

	def answer(self, route):
		data = json.loads(route.request.post_data)
		if data['op'] == 'status' and self.gaps:
			self.gaps -= 1
			return route.abort('internetdisconnected')
		self.calls.append(data)
		if self.lost:
			return route.fulfill(status=401, json={'error': 'signed_out'})
		if data['op'].startswith('start_'):
			return route.fulfill(json={'proof': 'p' * 20, 'step': self.step, 'expires_in': 900})
		if data['op'] != 'records':
			return route.fulfill(json={'progress': '', 'status': 'ready', 'expires_in': self.left})
		assert data['step'] == self.step
		view = self.views[data['action']]
		view = view.pop(0) if len(view) > 1 else view[0]
		if not {'aside', 'leaving', 'unsent', 'unheard'} & view.keys():
			self.step = str(uuid4())
		if data['action'] in ('plan', 'leave', 'continue', 'fresh') or view.pop('new', False):
			self.topic += 1
		base = {'connected': True, 'mode': '', 'live': True, 'topic': self.topic, 'question': data.get('text', '')}
		return route.fulfill(json={'result': {**base, **view, 'step': self.step}, 'expires_in': 900})

	def message(self, route):
		data = json.loads(route.request.post_data)
		if not self.calls:
			# The question that opens the card goes to the chat itself.
			return route.continue_()
		self.calls.append({'op': 'public', **data})
		route.fulfill(json={'message_id': str(uuid4()), 'run_id': str(uuid4()), 'url': '/t/x'})

	def events(self, route):
		if not self.sent('public'):
			return route.continue_()
		done = {'type': 'done', 'success': True, 'answer': self.public, 'images': []}
		route.fulfill(body=json.dumps(done) + '\n', content_type='application/x-ndjson')

	def sent(self, name):
		return [call for call in self.calls if name in (call['op'], call.get('action'))]


class Gap(Portal):
	"""Does what it is asked, but its replies are lost with the network."""

	def __init__(self, **views):
		super().__init__(**views)
		self.cut, self.done = 0, {}

	def answer(self, route):
		data = json.loads(route.request.post_data)
		if data['op'] != 'records':
			return super().answer(route)
		if data['message_id'] not in self.done:
			if data['step'] != self.step:
				return route.fulfill(status=409, json={'error': 'conflict'})
			kept = []
			super().answer(SimpleNamespace(request=route.request, fulfill=lambda **reply: kept.append(reply)))
			(self.done[data['message_id']],) = kept
		if self.cut:
			self.cut -= 1
			return route.abort('internetdisconnected')
		route.fulfill(**self.done[data['message_id']])


@pytest.fixture(scope='module')
def browser():
	sync_playwright = pytest.importorskip('playwright.sync_api').sync_playwright
	with sync_playwright() as pw:
		found = pw.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True)
		yield found
		found.close()


@pytest.fixture(scope='module')
def site(tmp_path_factory):
	async def driver(question, steps, emit):
		return {'type': 'done', 'success': True, 'offer': 'student_records', 'portal_only': True, 'answer': 'Report.'}

	with pytest.MonkeyPatch.context() as patch:
		patch.setattr(notices_routes, 'view_notices', lambda: {'items': [], 'checking': False})
		app = main.build_app(database=tmp_path_factory.mktemp('card') / 'web.db', driver=driver, private_interpreter=Local())
		app.state.keepers = ()
		with serve_app(app) as base:
			yield base


@pytest.fixture
def card(browser, site):
	"""Opens the card with a wish and gives the page and the stand-in."""
	context = browser.new_context(viewport={'width': 1200, 'height': 850}, locale='en-US')

	def begin(portal, wish=WISH):
		page = context.new_page()
		page.set_default_timeout(15000)
		page.route('**/api/portal', portal.answer)
		page.route('**/portal/sign-in', lambda route: route.fulfill(body=VIEW, content_type='text/html'))
		# The line for files stays silent here. test_form_window.py is about it.
		page.route_web_socket('**/api/portal/files', lambda socket: None)
		page.route('**/api/messages', portal.message)
		page.route('**/api/runs/*/events', portal.events)
		visit_chat(page, site)
		page.locator('[data-lang=en]').evaluate('el => el.click()')
		page.locator('#ask-text').fill(wish)
		page.locator('#ask').evaluate('el => el.requestSubmit()')
		page.locator('.my-records[data-stage], #my-take-over').first.wait_for()
		return page

	yield begin
	for page in context.pages:
		page.unroute_all(behavior='ignoreErrors')
	context.close()


def say(page, text):
	page.locator('#ask-text').fill(text)
	page.locator('#ask').evaluate('el => el.requestSubmit()')


def handed(card, **views):
	"""A card with a filled-in form that the student has in front of them. The window on it is hidden."""
	portal = Portal(plan=CONSENT, research=FORM, **views)
	page = card(portal)
	page.locator('#record-connect').click()
	page.locator('.form-window[open]').wait_for()
	page.locator('#record-hide').click()
	page.locator('.form-window').wait_for(state='hidden')
	return page, portal


def words(page, selector='#portal-session'):
	return page.locator(selector).inner_text()


def looked_at_again(page):
	"""The student comes back to the tab, and the card asks whether the session is still there."""
	page.evaluate('document.dispatchEvent(new Event("visibilitychange"))')


def test_a_question_in_between_is_answered_and_the_form_stays_as_it_is(card):
	page, portal = handed(card, reply={**FORM, 'aside': 'When does the library open?'})
	say(page, 'By the way, when does the library open?')
	page.locator('.record-public .answer-body').wait_for()
	assert [call['task'] for call in portal.sent('public')] == ['When does the library open?']
	talk = words(page, '.record-thread')
	assert talk.index(WISH if WISH in talk else 'By the way') < talk.index('The library opens at 9.')
	# The live page was neither taken away nor loaded again, and the form is still what is left to do.
	assert page.evaluate('loads') == 1 and page.locator('#record-display').count() == 1
	assert page.locator('#record-window').is_visible() and 'Check it, then press' in words(page, '.my-records')
	page.locator('#record-window').click()
	page.locator('.form-window[open]').wait_for()
	assert page.evaluate('loads') == 1


def test_asking_for_the_result_before_anything_was_sent_brings_the_form_back(card):
	arrived = {'stage': 'answered', 'report': LEAVE, 'answer': 'Your form arrived.', 'evidence': []}
	page, portal = handed(card, done=[{**FORM, 'unsent': True}, {**FORM, 'unsent': True}, arrived])
	# From the row in the chat, and from the window itself.
	for button in ('#record-sent', '.form-window #record-done'):
		page.locator(button).click()
		page.locator('.form-window[open] .form-window-unsent').wait_for()
		assert 'Nothing has been sent yet' in words(page, '.form-window')
		# It opened by itself, so the keys do not go into the page yet.
		assert page.evaluate('loads') == 1 and page.evaluate('document.activeElement.matches(".form-window")')
		# It may no longer be true once they use the page again.
		page.frame_locator('#record-display').locator('canvas').click()
		assert 'I only filled in the form' in words(page, '.form-window')
		assert not page.locator('.form-window-unsent').count()
	page.locator('.form-window #record-done').click()
	page.get_by_text('Your form arrived.').wait_for()
	assert len(portal.sent('done')) == 3 and not page.locator('.form-window').count()


def test_what_the_card_says_stays_true_after_the_student_pressed_the_button(card):
	"""Nobody sees what they press on the page, so the card only speaks of what the assistant did."""
	page, _ = handed(card)
	page.locator('#record-window').click()
	page.locator('.form-window[open]').wait_for()
	page.frame_locator('#record-display').locator('canvas').click()
	assert 'I only filled in the form and sent nothing' in words(page, '.form-window')
	page.locator('#record-hide').click()
	page.locator('.form-window').wait_for(state='hidden')
	assert 'I never send it for you. Once you have pressed 신청 or 저장, press “Check the result”.' in words(page, '.form-card')


def test_a_message_that_nobody_understood_changes_nothing_and_can_be_sent_again(card):
	page, portal = handed(card, reply=[{**FORM, 'unheard': True}, FORM])
	say(page, 'Another reason, please')
	page.get_by_text('nothing has changed').wait_for()
	assert page.locator('#ask-text').input_value() == 'Another reason, please'
	assert page.evaluate('loads') == 1 and page.locator('#record-window').is_visible()
	page.locator('#ask').evaluate('el => el.requestSubmit()')
	page.locator('.form-window[open]').wait_for()
	assert len(portal.sent('reply')) == 2 and page.evaluate('loads') == 2


def test_a_page_with_nothing_filled_in_says_so_and_leads_on(card):
	"""Such as a page where only the student may press the button that opens a new form."""
	page = card(Portal(plan=CONSENT, research={**FORM, 'ask': 'Press 신규.', 'filled': []}, done=ASK))
	page.locator('#record-connect').click()
	page.locator('.form-window[open]').wait_for()
	told = words(page, '.form-window')
	assert 'I haven’t filled in or sent anything' in told and 'Press 신규.' in told and 'What I filled in' not in told
	assert words(page, '.form-window #record-done') == 'I’m done'
	page.locator('.form-window #record-done').click()
	page.get_by_text('What should I write?').wait_for()
	assert 'I’m done' in words(page, '.record-thread')


def test_a_new_question_asks_before_it_closes_the_form(card):
	other = 'Show my grades instead'
	page, portal = handed(card, reply={**FORM, 'leaving': other}, leave={**CONSENT, 'filling': False, 'report': ABSENCE})
	say(page, other)
	page.locator('.record-leaving').wait_for()
	page.locator('#record-stay').click()
	page.locator('.form-window[open]').wait_for()
	assert page.evaluate('loads') == 1 and not page.locator('.record-leaving').count()
	page.locator('#record-hide').click()
	say(page, other)
	page.locator('#record-leave').click()
	page.locator('#record-connect').wait_for()
	assert portal.sent('leave')[0]['text'] == other
	assert not page.locator('#record-display').count()
	assert other in words(page, '.my-records') and 'Check it, then press' in words(page, '.portal-history')


def test_stopping_leaves_a_way_to_go_on_and_offers_the_second_wish(card):
	ended = {'stage': 'ended', 'handed': True, 'kept': [LEAVE], 'later': 'Also find me a scholarship'}
	page, portal = handed(card, stop=ended, **{'continue': FORM})
	page.locator('#record-reset').click()
	page.locator('#record-continue-0').wait_for()
	shown = words(page, '.my-records')
	assert 'I sent nothing' in shown and 'arrived' in shown and 'Also find me a scholarship' in shown
	page.locator('#record-continue-0').click()
	page.locator('.form-window[open]').wait_for()
	assert portal.sent('continue')[0]['selected'] == [0]
	page.locator('#record-hide').click()
	page.locator('#record-reset').click()
	page.locator('#record-later').click()
	page.locator('#record-connect').wait_for()
	assert portal.sent('plan')[-1]['text'] == 'Also find me a scholarship'
	assert WISH in portal.sent('plan')[-1]['said']


def test_a_form_from_which_something_was_sent_is_not_called_unfinished(card):
	ended = {'stage': 'ended', 'handed': True, 'kept': [{**LEAVE, 'sent': True}, ABSENCE]}
	page, _ = handed(card, stop=ended)
	page.locator('#record-reset').click()
	page.locator('#record-continue-0').wait_for()
	unfinished, sent = words(page, '.record-next').split('Something was sent from this form.')
	assert 'not finished yet' in unfinished and ABSENCE['en'] in unfinished and LEAVE['en'] not in unfinished
	assert 'no need to fill it in again' in sent and LEAVE['en'] in sent


def test_closing_the_card_asks_first_while_a_form_is_open(card):
	page, portal = handed(card)
	page.locator('#record-window').blur()
	page.keyboard.press('Escape')
	page.locator('#my-close').click()
	page.locator('#my-leave').wait_for()
	assert not portal.sent('disconnect')
	page.locator('#my-stay').click()
	assert not page.locator('#my-leave').count() and page.locator('#record-window').is_visible()
	page.locator('#my-close').click()
	page.locator('#my-leave-now').click()
	page.locator('#portal-session').wait_for(state='hidden')
	assert portal.sent('disconnect')


def test_what_the_student_said_outlives_a_lost_connection(card):
	page, portal = handed(card, reply=FORM)
	say(page, 'The reason is military service')
	page.locator('.form-window[open]').wait_for()
	portal.lost = True
	looked_at_again(page)
	page.locator('#my-restart').wait_for()
	assert 'I still have what you told me' in words(page)
	portal.lost = False
	page.locator('#my-restart').click()
	page.locator('#record-connect').wait_for()
	again = portal.sent('plan')[-1]
	assert again['text'] == WISH and again['said'] == ['The reason is military service'] and again['about']


def test_a_long_answer_outlives_a_lost_connection_too(card):
	"""The server takes an earlier message only up to a length, so a study plan goes there in pieces."""
	plan = 'In the first term I take conversation classes. ' * 60
	field = {'label': '학업계획', 'options': [], 'value': '', 'type': 'long'}
	portal = Portal(plan=CONSENT, research={**ASK, 'fields': [field]}, answer=FORM)
	page = card(portal)
	page.locator('#record-connect').click()
	page.locator('#record-place-0').fill(plan)
	page.locator('#record-fill').click()
	page.locator('.form-window[open]').wait_for()
	portal.lost = True
	looked_at_again(page)
	page.locator('#my-restart').wait_for()
	portal.lost = False
	page.locator('#my-restart').click()
	page.locator('#record-connect').wait_for()
	again = portal.sent('plan')[-1]
	main.PRIVATE_COMMANDS.request.validate_json(json.dumps(again))
	assert again['text'] == WISH and len(again['said']) > 1
	assert ''.join(''.join(again['said']).split()).endswith(''.join(plan.split()))


def test_a_gap_in_the_network_does_not_end_an_open_form(card):
	page, portal = handed(card)
	portal.gaps = 2
	looked_at_again(page)
	page.wait_for_timeout(1500)
	assert not portal.gaps and not portal.sent('disconnect')
	assert page.locator('#record-window').is_visible() and page.evaluate('loads') == 1


@pytest.mark.parametrize('text', ['Another reason, please', 'Another reason, please: study'], ids=['the same', 'changed'])
def test_a_message_can_be_sent_again_after_a_gap_in_the_network(card, text):
	portal = Gap(plan=CONSENT, research=FORM, reply=[{**FORM, 'ask': 'Changed.'}, {**FORM, 'ask': 'Changed twice.'}])
	page = card(portal)
	page.locator('#record-connect').click()
	page.locator('.form-window[open]').wait_for()
	page.locator('#record-change').click()
	portal.cut = 2
	say(page, 'Another reason, please')
	page.locator('#record-retry').wait_for()
	assert page.locator('#ask-text').input_value() == 'Another reason, please'
	say(page, text)
	page.locator('.form-window[open]').wait_for()
	assert not portal.sent('disconnect') and page.locator('#ask-text').input_value() == ''
	sent = [call['text'] for call in portal.sent('reply')]
	assert sent == list(dict.fromkeys(['Another reason, please', text]))
	assert page.locator('.form-window-ask').inner_text() == ('Changed.' if len(sent) == 1 else 'Changed twice.')


def test_the_end_is_told_in_time_to_whoever_is_still_writing_in_the_card(card):
	field = {'label': '학업계획', 'options': [], 'value': '', 'type': 'long'}
	portal = Portal(plan=CONSENT, research={**ASK, 'fields': [field]}, reply={**ASK, 'ask': 'And the reason?', 'fields': [field]})
	page = card(portal)
	page.locator('#record-connect').click()
	page.locator('#record-place-0').fill('In the first term I take conversation classes.')
	portal.left = 170
	looked_at_again(page)
	page.get_by_text('This connection ends in about 3 min.').wait_for()
	say(page, 'Which term is meant?')
	page.get_by_text('And the reason?').wait_for()
	# The message has moved the end.
	assert 'ends in about' not in words(page)
	page.locator('#record-place-0').fill('In the first term I take conversation classes.')
	page.locator('#ask-text').fill('My reason is long')
	portal.lost = True
	looked_at_again(page)
	page.locator('#my-restart').wait_for()
	assert 'goes back into the message field' in words(page)
	portal.lost = False
	page.locator('#my-restart').click()
	page.locator('#record-connect').wait_for()
	# Nobody but the student sends it.
	assert (
		page.locator('#ask-text').input_value() == '학업계획: In the first term I take conversation classes.\nMy reason is long'
	)
	assert portal.sent('plan')[-1]['said'] == ['Which term is meant?']


def test_a_message_takes_back_the_words_about_the_end(card):
	page, portal = handed(card, reply={**FORM, 'unheard': True})
	portal.left = 170
	looked_at_again(page)
	page.locator('.form-card').get_by_text('ends in about 3 min').wait_for()
	say(page, 'Another reason, please')
	page.get_by_text('nothing has changed').wait_for()
	assert 'ends in about' not in words(page, '.form-card')


def test_using_the_page_moves_the_end_of_the_session(card):
	"""Only the server knows that the student went on typing on the page, so the card asks it before it ends anything."""
	page, portal = handed(card)
	portal.left = 0
	looked_at_again(page)
	page.wait_for_timeout(500)
	portal.left = 900
	page.wait_for_timeout(2000)
	assert page.locator('#record-window').is_visible() and not portal.sent('disconnect')
	portal.left = 0
	looked_at_again(page)
	portal.lost = True
	page.locator('#my-restart').wait_for()


def test_another_tab_is_told_about_the_open_form_before_it_takes_over(card):
	page, first = handed(card)
	second = Portal(plan=CONSENT)
	other = card(second)
	other.locator('#my-take-over').wait_for()
	assert not second.calls and page.locator('#record-window').is_visible()
	other.locator('#my-take-over').click()
	other.locator('#record-connect').wait_for()
	page.locator('#my-restart').wait_for()


def test_places_say_what_they_mean_and_take_a_long_text(card):
	fields = [
		{
			'label': '구분',
			'means': 'Kind',
			'options': ['선택', '일반휴학', '군휴학'],
			'options_mean': ['Choose', 'General', 'Military'],
			'blank': 0,
			'value': '',
		},
		{'label': '학업계획', 'means': 'Study plan', 'options': [], 'value': '', 'type': 'long'},
		{'label': '전화', 'options': [], 'value': '', 'size': 5},
	]
	portal = Portal(plan=CONSENT, research={**ASK, 'fields': fields}, answer=FORM)
	page = card(portal)
	page.locator('#record-connect').click()
	page.locator('.record-places').wait_for()
	shown = words(page, '.record-places')
	assert 'Kind 구분' in shown and 'Military 군휴학' in shown and '선택' not in shown.replace('선택해', '')
	assert page.locator('#record-fill').is_disabled()
	page.get_by_role('radio', name='Military').check()
	page.locator('#record-place-1').fill('First term.\nSecond term.')
	assert page.locator('#record-place-1').get_attribute('maxlength') == '4000'
	assert page.locator('#record-place-2').get_attribute('maxlength') == '5'
	page.locator('#record-fill').click()
	page.locator('.form-window[open]').wait_for()
	assert portal.sent('answer')[0]['answers'] == [{'place': 0, 'option': 2}, {'place': 1, 'text': 'First term.\nSecond term.'}]


def test_a_paragraph_fits_in_the_chat_only_while_a_form_waits_for_it(card):
	page, portal = handed(card, reply=FORM)
	assert page.locator('#ask-text').get_attribute('maxlength') == '2000'
	say(page, 'word ' * 380)
	page.locator('.form-window[open]').wait_for()
	assert len(portal.sent('reply')[0]['text']) == 1899


PAGES = [
	{'report': LEAVE, 'state': 'open', 'line': '신청기간 2027-01-04 ~ 2027-02-26'},
	{'report': ABSENCE, 'state': 'closed', 'line': '현재 신청기간이 아닙니다.'},
	{'report': {**LEAVE, 'id': 'locker', 'path': '학적 → 사물함 신청', 'en': 'Locker request'}, 'state': 'unsure', 'line': ''},
	{'report': {**LEAVE, 'id': 'x', 'path': '장학 → 교내장학 신청', 'en': 'Campus scholarship'}, 'state': 'unread', 'line': ''},
]


def test_what_is_open_now_is_listed_and_one_tap_begins(card):
	portal = Portal(
		plan={'stage': 'consent', 'tour': [page['report'] for page in PAGES]},
		research={'stage': 'overview', 'pages': PAGES},
		pick={**FORM, 'new': True, 'question': 'Help me fill in the leave form.'},
	)
	page = card(portal, 'What can I apply for right now?')
	assert 'don’t type or send anything' in words(page, '.my-records')
	page.locator('#record-connect').click()
	page.locator('.record-overview').wait_for()
	shown = words(page, '.record-overview')
	assert '신청기간 2027-01-04' in shown and 'Locker request' in shown and 'Campus scholarship' in shown
	assert page.locator('.record-open button').count() == 2
	page.locator('.record-closed summary').click()
	page.locator('.record-closed').get_by_text('현재 신청기간이 아닙니다.').wait_for()
	page.locator('#record-begin-0').click()
	page.locator('.form-window[open]').wait_for()
	assert portal.sent('pick')[0]['selected'] == [0]
	assert 'Leave or return application' in words(page, '.portal-history')


@pytest.mark.parametrize('sent', [False, True])
def test_a_question_for_another_site_opens_its_card(card, sent):
	kept = [{**LEAVE, **({'sent': True} if sent else {})}]
	portal = Portal(plan={'stage': 'elsewhere', 'site': 'eclass', 'question': 'my assignments', 'kept': kept})
	page = card(portal)
	assert 'e-Class' in words(page, '.my-records')
	# A form that was sent is not lost with the connection.
	assert ('the unfinished form is gone' in words(page, '.my-records')) != sent
	page.locator('#record-elsewhere').click()
	page.locator('#my-title').filter(has_text='e-Class').wait_for()
	assert portal.sent('disconnect')


def test_a_general_question_is_searched_right_away(card):
	portal = Portal(plan=[{'stage': 'general', 'public': 'When does the library open?', 'can_clarify': True}, CONSENT])
	page = card(portal)
	page.locator('.record-public .answer-body').wait_for()
	# The server worded this question and not the student, so a refusal of it must not count.
	assert portal.sent('public')[0].items() >= {'task': 'When does the library open?', 'from_card': True}.items()
	say(page, 'And help me with my leave')
	page.locator('#record-connect').wait_for()
	# The answer stays in view above the next question.
	assert 'The library opens at 9.' in words(page, '.portal-history')


def test_a_page_the_assistant_never_opens_does_not_ask_for_its_lines(card):
	page = card(Portal(plan={'stage': 'consent', 'report': CONTACTS}))
	page.locator('#record-portal-link').wait_for()
	assert 'never open or read it' in words(page) and not page.locator('#record-excerpt').count()


def test_what_was_understood_can_be_corrected_before_signing_in_and_a_lookup_can_be_repeated(card):
	grades = {'id': 'grades', 'path': '성적 → 전체성적조회', 'en': 'All grades', 'automatic': True}
	blocked = {'stage': 'blocked', 'issue': 'temporary', 'report': grades, 'checked': [grades], 'can_retry': True}
	answered = {'stage': 'answered', 'report': grades, 'answer': 'Your average is 4.1.', 'evidence': []}
	portal = Portal(plan=[CONSENT, {'stage': 'consent', 'report': grades}], research=blocked, retry=answered)
	page = card(portal)
	say(page, 'No, I mean my grades')
	page.locator('.record-summary', has_text='전체성적조회').wait_for()
	page.locator('#record-connect').click()
	page.locator('#record-retry').click()
	page.locator('#record-answer').wait_for()
	assert [call['text'] for call in portal.sent('plan')] == [WISH, 'No, I mean my grades']


def test_a_lookup_that_was_allowed_no_longer_offers_to_deny_it(card):
	page = card(Portal(plan={'stage': 'consent', 'report': GRADES}))
	held = []

	def hold(route):
		if json.loads(route.request.post_data).get('action') == 'research':
			held.append(route)
		else:
			route.fallback()

	page.route('**/api/portal', hold)
	deny = page.get_by_role('button', name='Deny and disconnect')
	deny.wait_for()
	page.locator('#record-connect').click()
	page.locator('.record-busy').wait_for()
	# The button would do nothing now. The one in the header still ends the connection.
	assert not page.locator('bufs-permission').is_visible()
	assert page.locator('#my-close').inner_text() == 'Disconnect' and page.locator('#my-close').is_enabled()
	while not held:
		page.wait_for_timeout(20)
	held.pop().fulfill(status=500, json={})
	# Nothing was looked up, so the student decides again, and Deny does what it says.
	page.locator('#record-retry').wait_for()
	deny.click()
	page.locator('#portal-session').wait_for(state='hidden')


def test_a_failed_sign_in_warns_above_the_permission_card(card):
	asked = {'stage': 'consent', 'report': GRADES, 'connected': False}
	page = card(Portal(plan=asked, research={**asked, 'issue': 'login'}))
	page.locator('#record-connect').click()
	warning = page.locator('.record-warning', has_text='No report was read')
	warning.wait_for()
	assert warning.bounding_box()['y'] < page.locator('bufs-permission').bounding_box()['y']
	ground = warning.evaluate('el => getComputedStyle(el).backgroundColor')
	assert ground == page.evaluate(paint('--bg-warning-weak')), 'it looks like a warning'


def test_starting_over_keeps_the_sign_in(card):
	page, portal = handed(card, stop={'stage': 'ended', 'handed': True}, fresh={'stage': 'question', 'question': ''})
	page.locator('#record-reset').click()
	page.locator('#record-reset').filter(has_text='Start over').click()
	page.get_by_text('You are still signed in').wait_for()
	assert not portal.sent('disconnect') and not page.locator('.my-question').count()


def test_a_page_the_assistant_never_reads_opens_for_the_student_alone(card):
	alone = {'stage': 'page', 'report': CONTACTS}
	portal = Portal(
		plan={'stage': 'consent', 'report': CONTACTS, 'can_show': True},
		show=alone,
		reply={**alone, 'aside': 'Which documents does a new address need?'},
		done={'stage': 'ended', 'seen': True},
	)
	page = card(portal, 'I want to change my phone number')
	assert 'never reads it' in words(page) and not page.locator('#record-connect').count()
	page.locator('#record-show').click()
	window = page.locator('.form-window[open]')
	window.wait_for()
	assert 'doesn’t look at this page' in window.inner_text() and 'filled in' not in window.inner_text()
	page.locator('#record-change').click()
	say(page, 'Which documents does a new address need?')
	page.locator('.record-public .answer-body').wait_for()
	page.locator('#record-window').blur()
	page.keyboard.press('Escape')
	assert page.evaluate('loads') == 1 and not portal.sent('disconnect')
	page.locator('#record-sent').click()
	page.get_by_text('The page is closed').wait_for()


def test_a_page_of_their_own_is_not_thrown_away_without_a_question(card):
	"""What the student typed there is on no other screen, so closing the card, a reload and a second tab ask first."""
	alone = {'stage': 'page', 'report': CONTACTS, 'typing': True}
	portal = Portal(plan={'stage': 'consent', 'report': CONTACTS, 'can_show': True}, show=alone)
	page = card(portal, 'I want to change my phone number')
	page.locator('#record-show').click()
	page.locator('.form-window[open]').wait_for()
	page.locator('#record-hide').click()
	page.locator('.form-window').wait_for(state='hidden')
	asks = '() => { const event = new Event("beforeunload", { cancelable: true }); dispatchEvent(event); return event.defaultPrevented; }'
	assert page.evaluate(asks)
	page.locator('#my-close').click()
	page.locator('#my-leave').wait_for()
	assert 'Your page is still open' in words(page, '#my-leave') and not portal.sent('disconnect')
	page.locator('#my-stay').click()
	second = Portal(plan=CONSENT)
	other = card(second)
	other.locator('#my-take-over').wait_for()
	assert not second.calls and page.locator('#record-window').is_visible()


def test_an_answer_stays_above_the_page_that_it_came_from(card):
	grades = {'id': 'grades', 'path': '성적 → 전체성적조회', 'en': 'All grades', 'automatic': True}
	answered = {'stage': 'answered', 'report': grades, 'answer': 'Your average is 4.1.', 'evidence': [], 'can_show': True}
	wish = 'Open “All grades” for me.'
	portal = Portal(
		plan={'stage': 'consent', 'report': grades, 'can_show': True},
		research=answered,
		show={'stage': 'page', 'report': grades, 'new': True, 'question': wish},
	)
	page = card(portal, 'What is my average?')
	page.locator('#record-connect').click()
	page.locator('#record-answer').wait_for()
	page.locator('#record-show').click()
	page.locator('.form-window[open]').wait_for()
	assert 'Your average is 4.1.' in words(page, '.portal-history') and wish in words(page, '.my-records')
