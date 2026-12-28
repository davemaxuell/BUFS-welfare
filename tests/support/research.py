"""Questions, goals and readings for research without a model."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from browser_use import ChatGoogle
from pydantic import HttpUrl
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models import override_allow_model_requests
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import RequestUsage

from app.research import run as research_run
from app.research.agents.goals import Assessment, Goal
from app.research.agents.progress import ResearchAnswer
from app.research.evidence.checks import CheckAssessment
from app.research.memory.notes import Note, SourceRead, Verdict

SHUTTLE = Goal(
	objective='Check what I need to ride the BUFS shuttle.',
	checks=['How much is the fare?', 'Do I need to show my student ID?'],
	constraints=[],
	unknowns=[],
	plan=[],
)


@pytest.fixture(autouse=True)
def offline():
	with override_allow_model_requests(False):
		yield


def fake_browser(monkeypatch, respond, *, allow_chrome=True):
	"""Only substitute the provider and browser boundary. Record exactly what gets handed off. The browser agent works alone."""
	calls = []
	monkeypatch.setattr(research_run, '_research', research_run._browse)
	model = FunctionModel(respond)
	monkeypatch.setattr(ChatGoogle, 'pydantic_model', lambda self: model)

	def browser(*args, **kwargs):
		if not allow_chrome:
			pytest.fail('A browser was created without an approved goal')
		assert args == ('chromium',) and kwargs.get('headless') is True
		assert 'library.bufs.ac.kr' in kwargs['prohibited_domains'], (
			'Chrome would show what app/tools/public_sites/library.py leaves out'
		)
		return object()

	monkeypatch.setattr(research_run, 'Browser', browser)

	class BrowserAgent:
		def __init__(self, **kwargs):
			assert kwargs['llm'].wrapped is model and kwargs['judge'] is False
			calls.append(kwargs)

		async def run(self, max_steps):
			calls[-1]['max_steps'] = max_steps
			memory = calls[-1]['llm'].memory
			memory.reads.append(
				SourceRead(
					id=1,
					check_id=1,
					kind='page',
					outcome='read',
					source_url=HttpUrl('https://example.org/fare'),
					detail='Shuttle guide',
				)
			)
			evidence = [
				CheckAssessment(check_id=i, verdict='supported', read_ids=[1], basis='Shuttle guide')
				for i in range(1, len(memory.checks) + 1)
			]
			return SimpleNamespace(
				usage={'input': 50, 'cache_read': 10, 'output': 20},
				steps=2,
				success=True,
				status='completed',
				structured_output=research_run.ResearchAnswer(answer='Previous answer.', evidence=evidence),
				final_result=lambda: 'Previous answer.',
			)

	monkeypatch.setattr(research_run, 'Agent', BrowserAgent)
	return calls


def reply(text):
	return ModelResponse(parts=[TextPart(text)], usage=RequestUsage(input_tokens=100, cache_read_tokens=5, output_tokens=30))


def approved(goal):
	return Assessment(decision='answer', reason='in_scope', dropped=[], goal=goal).model_dump_json()


GOAL = Goal(objective='Shuttle policy', checks=['Fare?', 'Student ID?'], constraints=[], unknowns=[], plan=[])
FARE = Note.model_validate(
	{'check_id': 1, 'kind': 'finding', 'content': 'Test fare', 'source_url': 'https://example.org/fare', 'location': 'Table 1'}
)

READ = SourceRead(id=1, check_id=1, kind='page', outcome='read', source_url=FARE.source_url, detail='Table 1')

URL = 'https://example.org/notice'


def read(ident=1, **changes):
	data = dict(id=ident, kind='page', outcome='read', source_url=URL, detail='Notice', check_id=1)
	return SourceRead.model_validate({**data, **changes})


def entry(check=1, verdict: Verdict = 'supported', ids=(1,), basis='The notice gives 19 June as the closing date.'):
	return CheckAssessment(check_id=check, verdict=verdict, read_ids=list(ids), basis=basis)


def deliver(memory, *entries, language='en'):
	reply = ResearchAnswer(evidence=list(entries), answer='Combined reply.')
	return reply.delivery(memory, True, language)


def update(check=1, source=1, coverage='supported', fact='Current fare in table 1'):
	return dict(check_id=check, read_id=source, coverage=coverage, content=fact)


def action(*updates):
	return ToolCallPart('python', {'code': 'print(p)', 'check_updates': list(updates)})


def question(text='장학금 찾아줘', parent=None):
	return {'message_id': str(uuid4()), 'task': text, 'parent_id': parent}
