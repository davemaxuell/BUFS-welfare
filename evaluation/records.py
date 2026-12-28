"""Measure Gemini report routing and credit answers with fictional records, without a browser."""

import argparse
import asyncio
import json
import time
from pathlib import Path
from uuid import uuid4

from app.core.clock import seoul_now
from app.core.figures import numbers
from app.features.student_portal.demo.examples import SAMPLES
from app.features.student_portal.workflow import Command, Records

from .portal_gemini import EvaluationStopped, evaluator, spending_options


async def evaluate(model, split='development'):
	fixtures = Path(__file__).with_name('record_holdout.jsonl' if split == 'holdout' else 'record_cases.jsonl')
	cases = [json.loads(row) for row in fixtures.read_text(encoding='utf-8').splitlines()]
	primary = {lang: next(c['request'] for c in cases if c['lang'] == lang) for lang in ('en', 'ko')}
	rows = []
	try:
		for case in cases:
			start = time.monotonic()
			flow = Records(case['lang'])
			if 'request' in case:
				reply = await flow.plan(model, case['request'])
				target = case['target']
				allowed = target if isinstance(target, list) else [target]
				got = reply.get('report', {}).get('id')
				ok = got in allowed and reply['stage'] != 'offline'
				row = {'test': 'route', 'question': case['request'], 'target': target, 'report': got}
				if target and not ok and reply.get('can_clarify'):
					clarification = Command(op='records', step=flow.step, action='personal', message_id=uuid4())
					corrected = await flow.advance(clarification, model)
					row['after_confirmation'] = corrected.get('report', {}).get('id')
					row['recovered'] = row['after_confirmation'] in allowed
			else:
				flow.question = primary[case['lang']]
				flow.report = 'credit_audit'
				flow.mode = 'sample'
				flow.preview(case['rows'] or SAMPLES[flow.report], 'sample')
				approve = Command(
					op='records', step=flow.step, action='approve', selected=list(range(len(flow.candidates))), message_id=uuid4()
				)
				reply = await flow.advance(approve, model)
				if 'next' in case and reply['stage'] == 'answered':
					reply = await flow.plan(model, case['next'])
				answer = reply.get('answer', '')
				target = case['remaining']
				ok = (
					reply['stage'] == 'missing'
					if target is None
					else reply['stage'] == 'answered' and set(numbers(answer)) == {target}
				)
				row = {
					'test': 'evidence',
					'name': case['name'],
					'target': target,
					'answer': answer,
					'evidence': reply.get('evidence', []),
				}
			row.update(stage=reply['stage'], correct=ok, ms=round((time.monotonic() - start) * 1000))
			rows.append(row)
			if reply['stage'].startswith('offline'):
				raise RuntimeError('Gemini unavailable.')
			assert flow.bridge is None
	except EvaluationStopped:
		pass
	return {
		'checked_at': seoul_now().isoformat(timespec='seconds'),
		**model.report(),
		'split': split,
		'fictional_records': True,
		'live_portal': False,
		'correct': sum(row['correct'] for row in rows),
		'recovered_after_confirmation': sum(bool(row.get('recovered')) for row in rows),
		'total': len(rows),
		'route_correct': sum(row['test'] == 'route' and row['correct'] for row in rows),
		'route_total': sum(row['test'] == 'route' for row in rows),
		'evidence_correct': sum(row['test'] == 'evidence' and row['correct'] for row in rows),
		'evidence_total': sum(row['test'] == 'evidence' for row in rows),
		'cases': rows,
	}


if __name__ == '__main__':
	parser = argparse.ArgumentParser(prog='python -m evaluation.records', description=__doc__)
	parser.add_argument('--split', choices=('development', 'holdout'), default='development')
	parser.add_argument('--output', type=Path)
	spending_options(parser)
	args = parser.parse_args()
	model = evaluator(parser, args)
	report = asyncio.run(evaluate(model, args.split))
	print({key: value for key, value in report.items() if key != 'cases'})
	print('Misses:', [row for row in report['cases'] if not row['correct']])
	if args.output:
		args.output.parent.mkdir(parents=True, exist_ok=True)
		args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
	if model.stop_reason:
		raise SystemExit(1)
