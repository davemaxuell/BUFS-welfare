"""Check Gemini timetable intent in Korean and English using fictional examples."""

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path

from app.core.clock import seoul_now

from .portal_gemini import EvaluationStopped, evaluator, spending_options


async def evaluate(model, split: str) -> dict:
	cases = Path(__file__).with_name('timetable_intents.jsonl').read_text(encoding='utf-8').splitlines()
	rows = []
	try:
		for index, line in enumerate(cases, 1):
			case = json.loads(line)
			if split != 'all' and case['split'] != split:
				continue
			for language in ('en', 'ko'):
				start = time.perf_counter()
				actual = await model.decide(case[language], case['previous'])
				if not actual:
					raise RuntimeError('Gemini inference unavailable.')
				expected = case['expected']
				# Without a previous result the runtime asks for clarification. With one,
				# repeating it differs from doing a fresh lookup after the clock advances.
				resolved = 'clarify' if actual == 'repeat' and case['previous'] is None else actual
				rows.append(
					{
						'case': index,
						'split': case['split'],
						'language': language,
						'expected': expected,
						'predicted': actual,
						'correct': resolved == expected,
						'ms': round((time.perf_counter() - start) * 1000),
					}
				)
	except EvaluationStopped:
		pass
	return {
		'checked_at': seoul_now().isoformat(timespec='seconds'),
		**model.report(),
		'exact_labels': sum(item['predicted'] == item['expected'] for item in rows),
		'correct': sum(item['correct'] for item in rows),
		'total': len(rows),
		'first_ms': rows[0]['ms'] if rows else None,
		'median_ms': statistics.median(item['ms'] for item in rows) if rows else None,
		'cases': rows,
	}


if __name__ == '__main__':
	parser = argparse.ArgumentParser(prog='python -m evaluation.timetable', description=__doc__)
	parser.add_argument('--split', choices=('development', 'holdout', 'all'), default='all')
	parser.add_argument('--output', type=Path)
	spending_options(parser)
	args = parser.parse_args()
	model = evaluator(parser, args)
	report = asyncio.run(evaluate(model, args.split))
	print({k: v for k, v in report.items() if k != 'cases'})
	print('Misses:', [row for row in report['cases'] if not row['correct']])
	if args.output:
		args.output.parent.mkdir(parents=True, exist_ok=True)
		args.output.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
	if model.stop_reason:
		raise SystemExit(1)
