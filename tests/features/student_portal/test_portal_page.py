"""A page of the portal that the student has to themselves. The assistant opens it and never reads it. Every record is fictional."""

import asyncio

import pytest

from app.core.browser.viewer import on_show
from app.features.student_portal.container.catalog import HOME, REPORTS
from app.features.student_portal.reasoning import Reading
from app.features.student_portal.routes import on_file
from tests.support.portal import Browser
from tests.support.portal_forms import ANSWER, FORM, HAND, HEAD, Listener, Portal, api_of, same_step
from tests.support.portal_pages import ROOT, campus, connected
from tests.support.private import refused, request_private, use_up

OWN = 'contact_details'
PHONE = '010-9876-5432'


class Shown(Portal):
	"""A signed-in portal that can open every page but the ones in `broken`."""

	live = True

	def __init__(self):
		super().__init__()
		self.broken, self.view_finished = (), False

	async def show(self, key):
		self.log.append(f'show {key}')
		return key not in self.broken

	async def hide(self):
		self.log.append('hide')

	async def has_paper(self, key):
		return False


def card(client, model, intent='Show', source='timetable'):
	b = Browser(client, 'ko')
	b.window, b.model = Shown(), model
	client.app.state.private_interpreter = model
	client.app.state.portal_factory = type('Live', (), {'live': True, '__new__': lambda cls: b.window})
	# Whether there is a real portal is settled when a session starts.
	start = request_private(client, 'start_records', language='ko').json()
	b.proof, b.step = start['proof'], start['step']
	model.intent, model.source = intent, source
	model.reading = Reading(result='Direct', evidence=[1], reply='화면에 그렇게 나와요.')
	return b


def flow(client, b):
	sessions = client.app.state.private_sessions
	return client.portal.call(lambda: next(iter(sessions.active.values())).records)


def opened(client, source='timetable', **more):
	"""A page the student asked for, after they signed in."""
	b = card(client, Listener(**more), source=source)
	offer = b.act('plan', 'consent', text='시간표 화면 열어 줘')
	assert offer['showing'] and offer['can_show'] and 'filling' not in offer
	b.act('show', 'waiting')
	page = b.act('resume', 'page')
	assert page['report']['id'] == source and 'showing' not in page
	return b


def test_a_page_the_student_asks_for_opens_after_sign_in_and_nothing_of_it_is_read(client):
	b = opened(client)
	assert b.window.log == ['show timetable']
	assert not b.model.given('Offered') and not b.model.given('Reading')
	ended = b.act('done', 'ended')
	assert ended['seen'] and b.window.log[-1] == 'hide'


def test_a_page_with_contact_details_can_be_opened_but_never_looked_up(client):
	b = card(client, Listener(), 'Own', OWN)
	offer = b.act('plan', 'consent', text='내 전화번호 바꾸고 싶어')
	assert offer['can_show'] and not offer['report']['automatic']
	for action in ('research', 'lookup'):
		assert b.post(b.payload(action)).status_code == 409
	b.act('show', 'waiting')
	b.act('resume', 'page')
	assert b.window.log == [f'show {OWN}']


def test_pages_that_only_the_student_uses_are_named_to_the_planner(client):
	b = opened(client)
	told = b.model.given('Access')[0]
	assert any(REPORTS[OWN].title in name for name in told['only_by_themselves'])
	assert not any(REPORTS[OWN].title in name for name in told['forms'])


def test_someone_who_is_signed_in_gets_the_page_at_once(client):
	b = opened(client)
	b.act('done', 'ended')
	b.model.source = 'grades'
	assert b.act('plan', 'page', text='성적 화면도 보여 줘')['report']['id'] == 'grades'
	assert b.window.log == ['show timetable', 'hide', 'show grades']


def test_the_page_behind_an_answer_opens_as_a_wish_of_its_own(client):
	b = card(client, Listener(ANSWER), 'Own', 'grades')
	b.act('plan', 'consent', text='내 평점은?')
	b.act('research', 'waiting')
	answer = b.act('resume', 'answered')
	assert answer['can_show']
	page = b.act('show', 'page')
	assert page['topic'] == answer['topic'] + 1 and REPORTS['grades'].title in page['question']
	assert b.window.log[-1] == 'show grades'


def test_a_page_that_does_not_open_leaves_the_link_to_the_portal(client):
	b = card(client, Listener())
	b.window.broken = ('timetable',)
	b.act('plan', 'consent', text='시간표 화면 열어 줘')
	b.act('show', 'waiting')
	assert b.act('resume', 'blocked')['issue'] == 'page'


def test_another_question_closes_a_page_that_is_only_looked_at(client):
	b = opened(client, replies=[{'kind': 'New'}])
	b.model.intent, b.model.source = 'Own', 'grades'
	b.act('reply', 'consent', text='내 평점은?')
	assert b.window.log == ['show timetable', 'hide']


@pytest.mark.parametrize('source', [OWN, FORM])
def test_a_page_on_which_something_may_be_half_done_closes_only_when_the_student_says_so(client, source):
	b = opened(client, source, replies=[{'kind': 'New'}])
	assert same_step(b, 'reply', text='내 평점은?')['leaving'] == '내 평점은?'
	assert b.window.log == [f'show {source}']
	b.model.intent, b.model.source = 'Own', 'grades'
	b.act('leave', 'consent', text='내 평점은?')
	assert b.window.log[-1] == 'hide'


@pytest.mark.parametrize('action', ['reply', 'leave'])
def test_a_page_stays_open_when_the_amount_of_the_day_leaves_nothing_for_another_question(client, action):
	b = opened(client, replies=[{'kind': 'New'}])
	use_up(client)
	assert refused(b.post(b.payload(action, text='내 평점은?')))
	assert b.window.log == ['show timetable']
	b.act('done', 'ended')


def test_a_public_question_in_between_leaves_the_page_open(client):
	b = opened(client, replies=[{'kind': 'General', 'public': '수강신청은 언제인가요?'}, {'kind': 'Stop'}])
	assert same_step(b, 'reply', text='수강신청은 언제야?')['aside'] == '수강신청은 언제인가요?'
	assert b.window.log == ['show timetable']
	assert b.act('reply', 'ended', text='이제 됐어')['seen']


def test_a_form_can_be_done_alone_and_an_unfinished_one_waits_meanwhile(client):
	b = card(client, Listener(HAND, HAND, replies=[{'kind': 'New'}]), 'Fill', FORM)
	b.act('plan', 'consent', text='수업평가 같이 써 줘')
	b.act('research', 'waiting')
	b.act('resume', 'submit')
	b.model.intent, b.model.source = 'Show', 'timetable'
	page = b.act('leave', 'page', text='시간표 화면 열어 줘')
	assert 'filling' not in page and [form['id'] for form in page['kept']] == [FORM]
	assert b.act('continue', 'submit', selected=[0])['filling']
	assert b.window.log[-4:] == ['hide', f'survey {FORM}', f'follow {FORM}', f'present {FORM}']


def test_the_picture_and_the_students_files_pass_only_while_they_have_the_page(client):
	b = opened(client)
	page = flow(client, b)
	assert on_show(page) and on_file(page, giving=True)
	b.act('done', 'ended')
	assert not on_show(page) and not on_file(page, giving=True)


def test_the_demonstration_has_no_window_to_show(client):
	b = Browser(client, 'ko')
	b.window = Portal()
	client.app.state.portal_factory = lambda: b.window
	model = client.app.state.private_interpreter = Listener()
	model.intent, model.source = 'Show', 'timetable'
	offer = b.act('plan', 'consent', text='시간표 화면 열어 줘')
	assert 'showing' not in offer and 'can_show' not in offer
	assert b.post(b.payload('show')).status_code == 409


# From here on in a real browser.


async def portal_with(key, body, sent, title=''):
	"""A signed-in portal whose menu lists one page with this content. It answers every other request in `sent`."""
	place = ROOT + REPORTS[key].address

	async def serve(route):
		request, page = route.request, campus((REPORTS[key].address, title or REPORTS[key].title))
		if request.url == place and request.method == 'GET':
			page = f'{HEAD}<h1>{REPORTS[key].title}</h1>{body}</div>'
		elif request.url != HOME:
			sent.append((request.method, request.url.removeprefix(ROOT)))
			page = '<p>저장되었습니다.</p>'
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=page)

	portal = await connected(api_of(), serve)
	await portal.page.goto(HOME)
	assert await portal.verify()
	sent.clear()
	return portal


CONTACT = '<form method="post"><p><label for="tel">휴대폰</label> <input id="tel" name="tel"></p><button>저장</button></form>'


@pytest.mark.browser
@pytest.mark.asyncio
async def test_the_student_changes_their_number_and_nobody_reads_it():
	portal = await portal_with(OWN, CONTACT, sent := [])
	try:
		assert await portal.show(OWN) == {'state': 'shown'}
		await portal.report.fill('#tel', PHONE)
		await portal.report.click('button')
		await portal.report.wait_for_load_state()
		assert sent == [('POST', REPORTS[OWN].address)]
		assert await portal.hide() == {'state': 'manual'} and portal.report is None
		# It stays out of whatever the assistant opens later in this session.
		assert PHONE in portal.own
		assert await portal.navigate('look', OWN) == {'state': 'expired'}
		assert await portal.read(OWN) == {'state': 'expired'}
	finally:
		await portal.close()


@pytest.mark.browser
@pytest.mark.asyncio
async def test_a_page_with_contact_details_can_never_be_read_while_or_after_it_is_open():
	portal = await portal_with(OWN, CONTACT, [])
	try:
		assert await portal.navigate('survey', OWN) == {'state': 'expired'}
		assert await portal.show(OWN) == {'state': 'shown'}
		assert await portal.read(OWN) == {'state': 'expired'} and await portal.assist(OWN) == {'state': 'expired'}
		assert await portal.present(OWN) == {'state': 'expired'} and not await portal.has_paper()
	finally:
		await portal.close()


@pytest.mark.browser
@pytest.mark.asyncio
async def test_a_page_for_the_student_loads_its_content_the_way_it_does_in_any_browser():
	body = "<p id='out'></p><script>fetch('/SAHJ/list.ashx', {method: 'POST'}).then(r => r.text()).then(t => out.innerHTML = t)</script>"
	for alone in (True, False):
		portal = await portal_with('timetable', body, sent := [])
		try:
			if alone:
				assert await portal.show('timetable') == {'state': 'shown'}
			else:
				link = await portal.navigate('survey', 'timetable')
				assert (await portal.navigate('follow', 'timetable', link['cursor'], 1))['state'] == 'page'
			await asyncio.sleep(0.2)
			assert sent == ([('POST', '/SAHJ/list.ashx')] if alone else [])
		finally:
			await portal.close()


@pytest.mark.browser
@pytest.mark.asyncio
async def test_what_the_page_says_while_it_loads_is_said_again_once_the_student_can_see_it():
	portal = await portal_with('leave', "<p>휴학</p><script>alert('신청기간이 아닙니다.')</script>", [])
	try:
		assert await portal.show('leave') == {'state': 'shown'}
		for _ in range(20):
			if portal.boxes:
				break
			await asyncio.sleep(0.1)
		assert [box.message for box in portal.boxes] == ['신청기간이 아닙니다.']
		assert await portal.valid()
		await portal.hide()
		assert not portal.boxes and portal.report is None
	finally:
		await portal.close()


@pytest.mark.browser
@pytest.mark.asyncio
async def test_after_an_answer_the_student_sees_the_page_as_the_assistant_left_it():
	body = '<p id="term">1학기</p><table><tr><th>과목<th>요일<tr><td>영어회화<td>월</table>'
	portal = await portal_with('timetable', body, [])
	try:
		link = await portal.navigate('survey', 'timetable')
		view = await portal.navigate('follow', 'timetable', link['cursor'], 1)
		await portal.report.evaluate('() => { term.textContent = "2학기"; }')
		assert await portal.show('timetable') == {'state': 'shown'}
		assert await portal.report.inner_text('#term') == '2학기'
		# The assistant cannot go on with what it had open.
		assert await portal.navigate('use', 'timetable', view['cursor'], 1) == {'state': 'expired'}
	finally:
		await portal.close()


@pytest.mark.browser
@pytest.mark.asyncio
async def test_a_form_opens_empty_for_the_student_and_a_page_the_menu_does_not_list_does_not_open():
	portal = await portal_with('leave', '<p><label for="why">사유</label> <input id="why" name="why"></p>', [])
	try:
		link = await portal.navigate('survey', 'leave', filling=True, lookup=True)
		await portal.navigate('follow', 'leave', link['cursor'], 1, filling=True)
		await portal.report.fill('#why', '찾던 말')
		assert await portal.show('leave') == {'state': 'shown'}
		assert await portal.report.input_value('#why') == ''
		await portal.hide()
		assert await portal.show('surveys') == {'state': 'manual'} and not portal.presenting
	finally:
		await portal.close()
