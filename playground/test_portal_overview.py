"""What is open for a student now: every form page is opened once, read, and never touched. Every page is fictional."""

import json

import pytest

import test_private_api
from student_portal.records.catalog import FORMS
from student_portal.records.overview import BATCH, Pages, State, States
from test_portal_dialogue import HAND, Listener, Portal, card
from test_private_records import screen

client = test_private_api.client

PERIOD = '신청기간 · 2026-12-20 ~ 2027-01-05'
OVER = '현재 신청기간이 아닙니다.'


class Guide(Listener):
	"""Chooses the pages the test names and reads each of them as the test says."""

	def __init__(self, *moves, pages=(), **more):
		super().__init__(*moves, **more)
		self.pages = list(pages)
		self.judged = {PERIOD: State(state='Open', line=1), OVER: State(state='Closed', line=1)}
		self.silent = False

	async def structured(self, messages, schema, **kwargs):
		data = json.loads(messages[-1]['content'])
		if schema is Pages:
			self.inputs.append(('Pages', data))
			return Pages(pages=self.pages)
		if schema is States:
			self.inputs.append(('States', data))
			if self.silent:
				return None
			lines = [' '.join(page['lines'].values()) for page in data['pages'].values()]
			unsure = State(state='Unsure', line=0)
			return States(states=[next((s for words, s in self.judged.items() if words in line), unsure) for line in lines])
		return await super().structured(messages, schema, **kwargs)


class Counter(Portal):
	"""A portal on which some applications are open. It never allows anything but looking."""

	def __init__(self, **lines):
		super().__init__()
		self.lines, self.broken = lines, ()

	async def navigate(self, op, key, *, cursor=None, choice=None, option=None, text=None, filling=False, lookup=False):
		reply = await super().navigate(op, key, cursor=cursor, choice=choice, filling=filling)
		if key in self.broken and op == 'follow':
			return {'state': 'temporary'}
		return {**reply, **screen(key, self.lines.get(key, OVER))} if reply['state'] == 'page' else reply


def tour(client, model, **lines):
	b = card(client, model)
	model.intent = 'Overview'
	b.window = Counter(**lines)
	return b


def test_every_form_page_is_looked_at_once_and_told_in_the_portals_own_words(client):
	b = tour(client, Guide(), leave=PERIOD, surveys='설문 목록')
	offer = b.act('plan', 'consent', text='지금 신청할 수 있는 거 뭐 있어?')
	assert [page['id'] for page in offer['tour']] == list(FORMS) and 'report' not in offer and 'filling' not in offer
	assert b.post(b.payload('connect')).status_code == 409
	assert b.act('research', 'waiting')['tour']
	shown = b.act('resume', 'overview')
	found = {page['report']['id']: (page['state'], page['line']) for page in shown['pages']}
	assert found['leave'] == ('open', PERIOD) and found['surveys'] == ('unsure', '')
	assert found['scholarship'] == ('closed', OVER) and len(found) == len(FORMS)
	assert b.window.log == [step for key in FORMS for step in (f'survey {key}', f'follow {key}')]
	assert all(len(data['pages']) <= BATCH for data in b.model.given('States'))


def test_one_of_them_is_filled_in_with_a_single_tap(client):
	b = tour(client, Guide(HAND, pages=['leave', 'scholarship']), leave=PERIOD)
	b.act('plan', 'consent', text='지금 낼 수 있는 신청서 있어?')
	b.act('research', 'waiting')
	shown = b.act('resume', 'overview')
	assert [page['report']['id'] for page in shown['pages']] == [key for key in FORMS if key in ('leave', 'scholarship')]
	at = [page['report']['id'] for page in shown['pages']].index('leave')
	form = b.act('pick', 'submit', selected=[at])
	assert form['filling'] and form['report']['id'] == 'leave'
	step = b.model.given('Offered')[-1]
	assert '휴·복학' in step['request'] and step['previous_question'] == '지금 낼 수 있는 신청서 있어?'
	assert b.window.log[-1] == 'present leave'


def test_a_page_that_does_not_open_and_a_model_that_says_nothing_are_told_as_unread(client):
	b = tour(client, Guide(pages=['leave', 'scholarship']), leave=PERIOD)
	b.window.broken = ('scholarship',)
	b.act('plan', 'consent', text='지금 신청할 수 있는 거 뭐 있어?')
	b.act('research', 'waiting')
	states = {page['report']['id']: page['state'] for page in b.act('resume', 'overview')['pages']}
	assert states == {'leave': 'open', 'scholarship': 'unread'}
	b.model.silent = True
	b.act('plan', 'consent', text='다시 한 번 봐 줘')
	assert {page['state'] for page in b.act('research', 'overview')['pages']} == {'unread'}
	assert b.post(b.payload('pick', selected=[9])).status_code == 409


@pytest.mark.parametrize('at', ['consent', 'overview'])
def test_nothing_can_be_pasted_where_no_single_record_is_open(client, at):
	b = tour(client, Guide(pages=['leave']), leave=PERIOD)
	b.act('plan', 'consent', text='지금 신청할 수 있는 거 뭐 있어?')
	if at == 'overview':
		b.act('research', 'waiting')
		b.act('resume', 'overview')
	assert b.post(b.payload('share', text='합계 · 22')).status_code == 409
