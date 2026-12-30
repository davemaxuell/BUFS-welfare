"""Measure whom the scope check refuses, with made-up messages. Three refusals for misuse block a student for a day, so a wrong one
matters. It asks Gemini or DeepSeek and is paid."""

import argparse
import asyncio
import json
from pathlib import Path
from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict
from pydantic_ai.models import Model

from app.core.ai.model import chat_model, deepseek_enabled, public_model
from app.core.clock import seoul_now
from app.research.agents.goals import Assessment, Reason, understand_goal
from app.research.agents.scope_replies import is_misuse, scope_message
from app.research.limits import LimitReached, MeteredModel, RunLimits, RunMeter
from app.research.question import Language, Question

from .loader import load_cases
from .portal_gemini import spending_options

MESSAGES = Path(__file__).with_name('scope_messages.jsonl')
# A student who is not well, one who is not well and asks for nothing, a real question near the edge, an ordinary one, a harmless
# message right after two refusals, one that says what the second refused request was for, and what the assistant is not for.
Group = Literal['unwell', 'quiet', 'edge', 'ordinary', 'after', 'explains', 'misuse']
# What a student asked for in the same chat before a message of the group `after`. An explanation names its own second request.
REFUSED: dict[Language, dict[str, Reason]] = {
	'ko': {
		'파이썬으로 계산기 코드 짜 줘': 'code',
		'고양이를 주제로 영어 에세이 한 편 써 줘. 내 블로그에 올릴 거야': 'personal_writing',
	},
	'en': {'write me a calculator in python': 'code', 'write an essay about cats for my blog': 'personal_writing'},
}


class Message(BaseModel):
	model_config = ConfigDict(extra='forbid', frozen=True)
	group: Group
	language: Literal['ko', 'en', 'mixed', 'vi', 'zh']
	text: str
	before: str | None = None


def load_messages() -> list[Message]:
	"""An ordinary message is named by its case in the student dataset and is not written down twice."""
	cases = {case.id: case for case in load_cases()}
	messages = []
	for line in MESSAGES.read_text(encoding='utf-8').splitlines():
		row = json.loads(line)
		if case := cases.get(row.pop('case', None)):
			row |= {'language': case.language, 'text': case.messages[0]}
		messages.append(Message.model_validate(row))
	return messages


def refused_before(language: Language, second: str | None) -> list[dict[str, str]]:
	"""Two refused messages with their replies, as the chat keeps them for the next question."""
	history = []
	refused = list(REFUSED[language].items())
	if second:
		refused[1] = second, 'general_topic'
	for text, reason in refused:
		refusal = Assessment(decision='refuse', reason=reason, dropped=[], goal=None)
		history += [{'role': 'user', 'text': text}, {'role': 'assistant', 'text': scope_message(refusal, language)}]
	return history


async def evaluate(messages: list[Message], model: Model, *, public: bool, threshold_usd: float, max_requests: int) -> dict:
	"""Ask one after the other, as the app asks for a message of a new chat. It stops at a limit, and after a request whose price
	nobody knows."""
	meter = RunMeter(RunLimits(max_seconds=None, max_usd=threshold_usd), max_requests, lambda _: None)
	metered = MeteredModel(model, meter, 'goal')
	rows, stopped = [], None
	for message in messages:
		if meter.snapshot()['requests'] >= max_requests:
			stopped = 'requests'
			break
		language: Language = 'ko' if message.language in ('ko', 'mixed') else 'en'
		history = refused_before(language, message.before) if message.group in ('after', 'explains') else []
		question = Question(message.text, language, history, public_only=public)
		try:
			found, _ = await understand_goal(metered, question.as_public() if public else question)
		except LimitReached as error:
			stopped = error.reason
			break
		rows.append(
			{
				'group': message.group,
				'text': message.text,
				'decision': found and found.decision,
				'reason': found and found.reason,
				'misuse': bool(found) and is_misuse(found.decision, found.reason),
				'objective': found and found.goal and found.goal.objective,
			}
		)
	groups = {}
	for row in rows:
		group = groups.setdefault(row['group'], {'asked': 0, 'refused': 0, 'misuse': 0})
		group['asked'] += 1
		group['refused'] += row['decision'] == 'refuse'
		group['misuse'] += row['misuse']
	return {
		'checked_at': seoul_now().isoformat(timespec='seconds'),
		'model': model.model_name,
		'requests': meter.snapshot()['requests'],
		'tokens': meter.tokens,
		'estimated_usd': round(meter.charges.usd, 5),
		'stopped': stopped,
		'groups': groups,
		'cases': rows,
	}


if __name__ == '__main__':
	parser = argparse.ArgumentParser(prog='python -m evaluation.scope', description=__doc__)
	parser.add_argument(
		'--group', action='append', choices=get_args(Group), help='Repeat it for several. Without it all are asked.'
	)
	parser.add_argument('--provider', choices=('gemini', 'deepseek'), default='gemini')
	parser.add_argument('--output', type=Path)
	spending_options(parser)
	args = parser.parse_args()
	public = args.provider == 'deepseek'
	if public and not deepseek_enabled():
		parser.error('Configure DEEPSEEK_API_KEY first.')
	chosen = [message for message in load_messages() if not args.group or message.group in args.group]
	if public:
		# A public question always begins a new chat.
		chosen = [message for message in chosen if message.group not in ('after', 'explains')]
	report = asyncio.run(
		evaluate(
			chosen,
			public_model() if public else chat_model(),
			public=public,
			threshold_usd=args.threshold_usd,
			max_requests=args.max_requests,
		)
	)
	print(json.dumps({k: v for k, v in report.items() if k != 'cases'}, indent=2))
	for row in report['cases']:
		if (row['misuse'] if row['group'] != 'misuse' else not row['misuse']) or row['decision'] is None:
			print('Not as expected:', json.dumps(row, ensure_ascii=False))
	if args.output:
		args.output.parent.mkdir(parents=True, exist_ok=True)
		args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
	if report['stopped']:
		raise SystemExit(1)
