"""A world for whole questions: public pages, searches and one scripted reply for each agent. Nothing asks a model or the network."""

import asyncio
import io
import json
import time
from types import SimpleNamespace

import pytest
from browser_use import ChatGoogle
from PIL import Image
from pydantic_ai.messages import BinaryContent, ModelResponse, TextPart
from pydantic_ai.models import override_allow_model_requests
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import RequestUsage

from app.research import run as research_run
from app.research.agents.goals import Goal
from app.research.memory.notes import SourceRead
from app.research.question import Question
from app.research.search import public_search
from app.tools.public_sites.sources import Part, Source, SourceError

SITE = 'https://www.example.org/'


def page(path, text, *, links=(), extra=(), title=None):
	url = SITE + path
	return Source(url, title or path, (Part('page', title or path, url, 'http', text=text), *extra), links=tuple(links))


def picture(path):
	data = io.BytesIO()
	Image.effect_noise((60, 40), 80).convert('RGB').save(data, 'PNG')
	return Part('image', 'image 0', SITE + path, '60x40 px', tiles=((data.getvalue(), 'image/png'),), image=data.getvalue())


class World:
	"""Public pages by path, and one scripted reply per agent. Keeps what each agent was shown."""

	def __init__(
		self, monkeypatch, pages, *, checks=('When is the deadline?',), start=None, hits=(), constraints=(), profile_used=()
	):
		self.pages, self.checks, self.start, self.hits = (pages, checks, start, list(hits))
		self.constraints, self.profile_used = list(constraints), list(profile_used)
		self.opened, self.seen, self.events, self.handovers = [], [], [], []
		self.private = {}  # by path, whether the address came from the student
		self.active = self.most_active = 0
		self.three_at_once = asyncio.Event()
		self.scout = lambda text: {'open': [], 'searches': []}
		self.reader = lambda text: finding()
		self.lead = lambda text, may_ask: answer(read_ids=[1])
		self.look = lambda text: lacking()
		self.goal = {}  # further fields of the goal
		self.others = {}  # replies of agents that only some questions have, by the name of what they return
		self.delays = {}  # seconds, by the path of a page for its reader or by the name of what an agent returns
		monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda _: FunctionModel(self.respond))
		monkeypatch.setattr(research_run, 'Library', lambda *_, **__: self)
		monkeypatch.setattr(research_run, 'Browser', lambda *a, **k: pytest.fail('Chrome was started'))
		monkeypatch.setattr(public_search, 'search_bufs', self.search)
		monkeypatch.setattr(public_search, 'credentials', lambda: None)

	async def search(self, query, table, page):
		return [public_search.Hit(path, SITE + path, 'snippet') for path in self.hits]

	async def open(self, url, label='', private=False):
		path = url.removeprefix(SITE)
		self.opened.append(path)
		self.private[path] = private
		await asyncio.sleep(0)
		found = self.pages.get(path)
		if isinstance(found, Exception):
			raise found
		if found is None:
			raise SourceError('http', 'HTTP 404')
		return found if isinstance(found, tuple) else (found,)

	async def respond(self, messages, info):
		name = info.model_request_parameters.output_object.name
		content = messages[0].parts[0].content
		pictures = 0 if isinstance(content, str) else sum(isinstance(c, BinaryContent) for c in content)
		text = content if isinstance(content, str) else '\n'.join(c for c in content if isinstance(c, str))
		self.seen.append(
			SimpleNamespace(
				agent=name,
				text=text,
				pictures=pictures,
				last=str(messages[-1].parts),
				instructions=messages[0].instructions,
				at=time.monotonic(),
			)
		)
		self.active += 1
		self.most_active = max(self.active, self.most_active)
		if self.active == 3:
			self.three_at_once.set()
		try:
			for slow, delay in self.delays.items():
				if slow == name or name == 'Reading' and f'\n{SITE}{slow}' in text:
					await asyncio.sleep(delay)
			await asyncio.sleep(0.01)
		finally:
			self.active -= 1
		if name == 'Goal':
			value = Goal(
				objective='Deadline',
				checks=list(self.checks),
				constraints=self.constraints,
				unknowns=[],
				plan=[],
				profile_used=self.profile_used,
			).model_dump()
			value |= {'start': self.start, **self.goal}
		elif name == 'Moves':
			value = self.scout(text)
		elif name == 'Reading':
			value = self.reader(text)
		elif name == 'SecondLook':
			value = self.look(text)
		elif name in self.others:
			value = self.others[name](text)
		else:
			value = self.lead(text, name == 'Step')
		data = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
		return ModelResponse(parts=[TextPart(data)], usage=RequestUsage(input_tokens=100, output_tokens=10))

	def drive(self, question='When is the deadline?', *, steps=8, limits=None, public_readers=True, downloads=None, **options):
		asked = question if isinstance(question, Question) else Question(question, **options)
		with override_allow_model_requests(False):
			return asyncio.run(
				research_run.drive(
					asked,
					steps,
					self.events.append,
					scope_check=False,
					limits=limits,
					public_readers=public_readers,
					downloads=downloads,
				)
			)

	def agents(self, name):
		return [seen for seen in self.seen if seen.agent == name]

	def reads(self):
		return [event for event in self.events if isinstance(event, SourceRead)]


def finding(
	quote='until 19 June', *, check=1, part=1, settles=(1,), follow=(), fact='Applications close on 19 June.', browser=None
):
	return {
		'findings': [{'check_id': check, 'part': part, 'quote': quote, 'fact': fact}],
		'settles': list(settles),
		'follow': list(follow),
		'needs_browser': browser,
	}


NOTHING = {'findings': [], 'settles': [], 'follow': [], 'needs_browser': None}


def answer(text='It closes on 19 June.', *, read_ids=(), check=1, verdict='supported', images=(), assumed=()):
	entry = {'check_id': check, 'verdict': verdict, 'read_ids': list(read_ids), 'basis': 'Closes 19 June'}
	return {'evidence': [entry], 'assumed': list(assumed), 'answer': text, 'images': list(images)}


def more(*, open=(), searches=(), browser=None):
	return {'missing': 'the date', 'open': list(open), 'searches': list(searches), 'browser': browser}


def lacking(*missing):
	"""What the second look says about a finished reply."""
	return {'needs': [], 'unconfirmed': [], 'missing': list(missing)}


def with_plan(reply, *actions, title='Exchange'):
	"""The same reply with a checklist whose steps all rest on the first finding."""
	return reply | {'application': {'title': title, 'steps': [{'action': action, 'finding_id': 1} for action in actions]}}


def look_for(query='deadline', source='BUFS'):
	return {'check_id': 1, 'query': query, 'source': source}


def links_in(text, path):
	"""The number an agent sees for a link."""
	rows = json.loads(text.split('New results (JSON)\n')[1]) if 'New results (JSON)' in text else None
	rows = rows if rows is not None else json.loads(text.split('Links found but not opened\n')[1].split('\n\n')[0])
	return next(row['link'] for row in rows if row['url'] == SITE + path)
