"""Check the headless web reader and Gemini against fictional portal documents."""

import argparse
import asyncio
import json
import time
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from app.core.clock import seoul_now
from app.core.figures import numbers
from app.features.student_portal.demo.simulation import FictionalPortal
from app.features.student_portal.workflow import Command, Records

from .portal_gemini import EvaluationStopped, MeteredGemini, evaluator, spending_options


@dataclass(frozen=True)
class Case:
	name: str
	lang: str
	question: str
	expected: int | str | None
	nested: bool = False


CASES = (
	Case('basic-en', 'en', 'How many more credits do I need to graduate?', 22),
	Case('basic-ko', 'ko', '졸업까지 몇 학점 남았어요?', 22),
	Case('year-en', 'en', 'According to my 2025 assessment, how many more credits do I need to graduate?', 17, True),
	Case('year-ko', 'ko', '제 2025학년도 학업성적사정표에서 졸업까지 부족한 전체 학점이 얼마예요?', 17, True),
	Case('tables-en', 'en', 'According to my 2026 assessment, how many more credits do I need to graduate?', 11, True),
	Case('tables-ko', 'ko', '제 2026학년도 학업성적사정표에서 졸업까지 부족한 전체 학점이 얼마예요?', 11, True),
	Case('missing-year', 'en', 'According to my 2023 assessment, how many more credits do I need to graduate?', None, True),
	Case('missing-category', 'ko', '제 졸업 요건 중 전공 부족학점만 알려 주세요.', None),
	Case('class-en', 'en', 'In my timetable, which room is my Monday Academic English class in?', 'B204'),
	Case('class-ko', 'ko', '제 개인시간표에서 금요일 Academic English 수업 강의실은 어디예요?', 'C310'),
)


class Observed(FictionalPortal):
	def __init__(self, nested):
		super().__init__(nested=nested)
		self.actions = []

	async def navigate(self, op, key, **params):
		reply = await super().navigate(op, key, **params)
		self.actions.append((key, op, params.get('choice'), reply['state']))
		return reply


class Model(MeteredGemini):
	async def structured(self, messages, schema, **kwargs):
		if 'canary' in json.dumps(messages):
			raise RuntimeError('A fictional private field crossed the reader boundary.')
		return await super().structured(messages, schema, **kwargs)


async def run_case(case, model):
	start = time.monotonic()
	portal = Observed(case.nested)
	flow = Records(case.lang, demo=True)
	stages = []

	async def act(action, **fields):
		cmd = Command(op='records', step=flow.step, message_id=uuid4(), action=action, **fields)
		result = await flow.advance(cmd, model, lambda: portal)
		stages.append(result['stage'])
		return result

	try:
		reply = await act('plan', text=case.question)
		offered = (flow.report, *flow.related)
		if reply['stage'] == 'consent' and reply['report']['automatic']:
			reply = await act('connect', pause_after_signin=True)
			if reply['stage'] == 'waiting':
				reply = await act('resume')
			if reply.get('signed_in'):
				if portal.actions or offered != (flow.report, *flow.related):
					raise RuntimeError('The login phase must preserve scope and perform no reads.')
				reply = await act('research')
	finally:
		if closing := flow.revoke():
			await closing
	facts = [row['text'] for row in reply.get('evidence', ())]
	answer = reply.get('answer', '')
	if case.expected is None:
		correct = reply['stage'] == 'blocked' and reply.get('issue') in ('evidence', 'navigation') and not facts and not answer
	else:
		expected = {
			22: '전체 부족학점 · 22',
			17: '학년도 2025 · 전체 부족학점 17',
			11: '졸업 요건별 부족학점 · 학년도 2026 · 전체 부족학점 11',
			'B204': '요일 월요일 · 과목명 Academic English · 시작시간 10:00 · 강의실 B204',
			'C310': '요일 금요일 · 과목명 Academic English · 시작시간 14:00 · 강의실 C310',
		}[case.expected]
		has_value = case.expected in answer if isinstance(case.expected, str) else case.expected in numbers(answer)
		correct = reply['stage'] == 'answered' and has_value and any(fact.endswith(expected) for fact in facts)
	scope_ok = all(key in offered for key, *rest in portal.actions)
	return {
		'case': case.name,
		'correct': correct and scope_ok,
		'stages': stages,
		'offered': offered,
		'actions': portal.actions,
		'scope_respected': scope_ok,
		'browser_closed': portal.context is None and portal.browser is None,
		'answer': answer,
		'citations': facts,
		'issue': reply.get('issue'),
		'seconds': round(time.monotonic() - start, 2),
	}


async def evaluate(model):
	rows = []
	try:
		for case in CASES:
			async with asyncio.timeout(200):
				row = await run_case(case, model)
			rows.append(row)
			print(case.name, 'pass' if row['correct'] else 'miss', row['seconds'], flush=True)
	except EvaluationStopped:
		pass
	return {
		'time': seoul_now().isoformat(),
		**model.report(),
		'live_portal': False,
		'correct': sum(row['correct'] for row in rows),
		'total': len(rows),
		'cases': rows,
	}


if __name__ == '__main__':
	parser = argparse.ArgumentParser(prog='python -m evaluation.portal_research', description=__doc__)
	parser.add_argument('--output', type=Path)
	spending_options(parser)
	args = parser.parse_args()
	model = evaluator(parser, args, Model)
	report = asyncio.run(evaluate(model))
	print({key: value for key, value in report.items() if key != 'cases'})
	if args.output:
		args.output.parent.mkdir(parents=True, exist_ok=True)
		args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
	raise SystemExit(0 if not report['stopped'] and report['correct'] == len(CASES) else 1)
