"""Measure when the app asks for a missing detail, and what it does after the reply or the skip. The students are made up.
Without --live it only shows what it would ask. With it, it asks Gemini and is paid."""

import argparse
import asyncio
import json
import tempfile
from collections.abc import Awaitable, Callable
from contextlib import closing
from pathlib import Path
from typing import Any, Literal
from unittest.mock import patch

from pydantic import BaseModel, ConfigDict

from app.core.clock import seoul_now
from app.core.database import connect
from app.features import notices
from app.features.chat.conversations import Conversations
from app.research import run as research_run
from app.research.agents.goals import Goal
from app.research.agents.team import Outcome
from app.research.limits import RunLimits
from app.research.question import Language, Question

from .loader import load_cases
from .portal_gemini import spending_options

CASES = Path(__file__).with_name('clarify_cases.json')
STEPS, SECONDS = 8, 210  # as in a batch of saved questions
Row = dict[str, Any]


class _Case(BaseModel):
	model_config = ConfigDict(extra='forbid', frozen=True)
	language: Language
	text: str


class Message(_Case):
	# One that has two real meanings, one that needs no question, and one from the student dataset, which a person judges.
	group: Literal['unclear', 'clear', 'saved']
	name: str = ''
	history: list[dict[str, str]] = []


class Dialog(_Case):
	"""A question of the app that is already asked, and what the student does then. Without a reply they skip it."""

	name: str
	question: str
	choices: list[str]
	reply: str | None = None
	notice: str | None = None


def load() -> tuple[list[Message], list[Dialog]]:
	data = json.loads(CASES.read_text(encoding='utf-8'))
	cases = {case.id: case for case in load_cases()}
	saved = [
		Message(group='saved', name=name, language='en' if cases[name].language == 'en' else 'ko', text=cases[name].messages[0])
		for name in data['saved']
	]
	return [*map(Message.model_validate, data['messages']), *saved], [*map(Dialog.model_validate, data['dialogs'])]


async def first_step(message: Message) -> Row:
	"""The app's own way from the message to the search, which is left out."""
	goals: list[Goal] = []

	async def no_search(*_):
		return Outcome('completed', None, None, 0, {}), {}

	question = Question(message.text, message.language, message.history, message.history)
	with patch.object(research_run, '_research', no_search):
		result = await research_run.drive(
			question, STEPS, lambda event: goals.append(event) if isinstance(event, Goal) else None,
			limits=RunLimits(max_seconds=SECONDS), public_readers=False,
		)  # fmt: skip
	asked = 'clarification' in result
	return {
		'group': message.group,
		'name': message.name,
		'text': message.text,
		'asked': asked,
		**({'question': result['answer'], 'choices': result['clarification']['choices']} if asked else {}),
		'decision': result.get('decision'),
		'goal': goals[0].model_dump(exclude_none=True) if goals else None,
		'result': {name: result.get(name) for name in ('type', 'cost_usd', 'usage_incomplete')},
	}


async def next_question(dialog: Dialog) -> Question:
	"""What the chat hands to the research after the student replied or skipped."""
	notice = await notices.background(dialog.notice) if dialog.notice else None
	if dialog.notice and not notice:
		raise ValueError(f'The notice of {dialog.name} is gone. Choose another one.')
	attached = [notice] if notice else []
	asks = {'type': 'done', 'decision': 'answer', 'answer': dialog.question, 'clarification': {'choices': dialog.choices}}
	with tempfile.TemporaryDirectory() as folder, closing(Conversations(connect(Path(folder) / 'chat.sqlite'))) as chat:
		first = chat.submit('student', 'first', None, dialog.text, STEPS, attached)
		chat.finish(first.run_id, asks)
		skips = dialog.reply is None
		text = dialog.text if dialog.reply is None else dialog.reply
		second = chat.submit('student', 'second', 'first', text, STEPS, attached if skips else (), retry=skips)
		return chat.question('student', second, text, dialog.language)


async def whole_answer(dialog: Dialog) -> Row:
	from . import search

	question = await next_question(dialog)
	report = await search.evaluate(
		dialog.name, question=question, steps=STEPS, timeout=SECONDS, simulate_empty=False, record=True, public_readers=False
	)
	return {'name': dialog.name, 'prompt': json.loads(question.prompt()), **report}


async def measure[Case: _Case](
	cases: list[Case], ask: Callable[[Case], Awaitable[Row]], *, threshold_usd: float, max_requests: int
) -> Row:
	"""One after the other. It stops at a limit, and after a request whose price nobody knows."""
	rows: list[Row] = []
	spent, stopped = 0.0, None
	for case in cases:
		if len(rows) >= max_requests or spent >= threshold_usd:
			stopped = 'requests' if len(rows) >= max_requests else 'cost'
			break
		row = await ask(case)
		rows.append(row)
		cost = row['result'].get('cost_usd')
		print(f'{len(rows)}/{len(cases)} {case.text[:40]!r} ${cost or 0:.4f}', flush=True)
		if cost is None or row['result'].get('usage_incomplete'):
			stopped = 'usage_unknown'
			break
		spent += cost
	return {
		'checked_at': seoul_now().isoformat(timespec='seconds'),
		'estimated_usd': round(spent, 5),
		'stopped': stopped,
		'cases': rows,
	}


def main(argv: list[str] | None = None) -> None:
	parser = argparse.ArgumentParser(prog='python -m evaluation.clarify', description=__doc__)
	parser.add_argument('part', choices=('messages', 'dialogs'), help='Only the first step, or whole answers after the question.')
	parser.add_argument('--group', action='append', choices=('unclear', 'clear', 'saved'), help='Only for messages. Repeatable.')
	parser.add_argument('--name', action='append', help='Only the dialog or saved question with this name. Repeatable.')
	parser.add_argument('--live', action='store_true', help='Allow paid model calls. Without it nothing is sent.')
	parser.add_argument('--output', type=Path)
	spending_options(parser)
	args = parser.parse_args(argv)
	messages, dialogs = load()
	chosen = [m for m in messages if not args.group or m.group in args.group] if args.part == 'messages' else dialogs
	chosen = [case for case in chosen if not args.name or case.name in args.name]
	if not args.live:
		print(
			json.dumps(
				{'preview': True, 'cases': [case.model_dump(exclude_none=True) for case in chosen]}, ensure_ascii=False, indent=2
			)
		)
		return
	limits = {'threshold_usd': args.threshold_usd, 'max_requests': args.max_requests}
	if args.output:
		args.output.parent.mkdir(parents=True, exist_ok=True)  # before the run, which costs money
	ask = first_step if args.part == 'messages' else whole_answer
	report = asyncio.run(measure(chosen, ask, **limits))  # type: ignore[arg-type]
	if args.output:
		args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + '\n', encoding='utf-8')
	print(json.dumps({name: value for name, value in report.items() if name != 'cases'}, indent=2))
	if report['stopped']:
		raise SystemExit(1)


if __name__ == '__main__':
	main()
