"""Portal forms and a student who fills them in."""

import asyncio
import json
from urllib.parse import parse_qs

import pytest

from app.features.student_portal.container.catalog import HOME, REPORTS
from app.features.student_portal.reasoning import Access, Reading, Reply
from app.features.student_portal.research import FORM_LIMITS, Belongs, Investigation, Origin

from .portal import Browser, Planner, Window, press, screen
from .portal_pages import ROOT, campus, connected

FORM = 'course_evaluation'

GOAL, WORK, ADVICE = '1 · 수업 목표가 분명했다', '2 · 과제가 도움이 되었다', '3. 이 수업을 추천하겠습니까?'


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


# Pages that behave in ways a real form might.
HEAD = '<!doctype html><meta charset="utf-8"><div id="divMember"><span class="name">홍길동</span></div><div id="content">'

SAVED = "<script>alert('저장되었습니다.')</script>"
CHECK = {'move': 'hand', 'text': '확인해 주세요.'}
COMMENT = '<p><label for="note">좋았던 점</label> <textarea id="note" name="note"></textarea></p>'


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


HAND = {'move': 'hand', 'text': '확인하고 저장을 눌러 주세요.'}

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


def same_step(b, action, **kwargs):
	"""A message that leaves everything on screen as it is."""
	reply = b.post(b.payload(action, **kwargs))
	assert reply.status_code == 200, reply.text
	result = reply.json()['result']
	assert result['step'] == b.step
	return result


ESSAY = '어머니가 암 투병 중이셔서 제가 간병을 해야 하고 가계 소득이 없어 등록금을 마련하기 어려운 형편이라 휴학을 신청합니다'

HERE = ROOT + REPORTS['leave'].address


def api_of():
	return pytest.importorskip('playwright.async_api')


WHY = '<p><label for="why">휴학사유</label> <select id="why" name="why"><option value="">선택<option value="M" selected>군 입대</select></p>'
STOPS = ({'move': 'stop'}, {'move': 'stop'})

HOLDER = '<p><label for="holder">신청인</label> <input id="holder" name="holder"{0}></p>'
SHOWN = '<p>접수 {0}</p>'


async def typed(body, student, *, posted='', key='leave', others=()):
	"""Everything Gemini got after the student did this with the form."""
	sent = []
	portal = await drawn(api_of(), body, sent, {**dict(others), **({'POST': posted} if posted else {})}, key)
	model = Helper(CHECK, *STOPS)
	agent = helping(portal, model, key)
	try:
		assert (await agent.run()).handover
		portal.report.on('dialog', lambda box: box.accept())
		await student(portal.report)
		await asyncio.sleep(0.5)
		await agent.give_back()
		return json.dumps(model.inputs, ensure_ascii=False).casefold()
	finally:
		await portal.close()


async def served(answer, key='leave'):
	async def serve(route):
		request = route.request
		page = await answer(request)
		if page is None:
			page = campus((REPORTS[key].address, REPORTS[key].title))
		elif not page.startswith('raw:'):
			page = HEAD + page + '</div>'
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=page.removeprefix('raw:'))

	portal = await connected(api_of(), serve)
	await portal.page.goto(HOME)
	assert await portal.verify()
	return portal
