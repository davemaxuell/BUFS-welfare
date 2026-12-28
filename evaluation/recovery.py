"""Score agent decisions against synthetic notices. Live Gemini is opt-in, replay never calls a model."""

import argparse
import asyncio
import json
import os
import re
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

if __name__ == '__main__':
	os.environ['ANONYMIZED_TELEMETRY'] = 'false'
	os.environ['BROWSER_USE_AUTO_LOGIN'] = '0'

from app.research import run as research_run
from app.research.memory.notes import SourceRead

from .campus import CASES, campus
from .search import evaluate

STOPPING_TRIAL = (
	'Before another search, identify what is still unresolved. Inspect a promising link before looking for '
	'alternatives to it. When a source directly answers the question and supplies its own link, deliver '
	'the answer immediately. You can cite its read ID without saving a separate note.'
)


async def run_case(name: str, steps: int = 7, timeout: int = 120, *, trial: bool = False) -> dict:
	case = CASES[name]
	prompt = research_run.BROWSER_INSTRUCTIONS + ('\n' + STOPPING_TRIAL if trial else '')
	with campus(case) as origin, patch.object(research_run, 'BROWSER_INSTRUCTIONS', prompt):
		question = replace(case.question, text=case.question.text.format(site=origin))
		report = await evaluate(
			name, question=question, campus=origin, steps=steps, timeout=timeout, simulate_empty=case.obstacle == 'empty'
		)
	report['variant'] = 'stopping_trial' if trial else 'baseline'
	# Links identify the frozen resources, independent of which ephemeral port was used.
	return json.loads(json.dumps(report, ensure_ascii=False).replace(origin, 'https://campus.test'))


def score(report: dict) -> dict:
	"""Check known codes, referenced documents and stop decisions independently of the agent's success flag."""
	case = CASES[report['case']]
	result = report['result']
	actions = report.get('actions_by_turn', [])
	answer = result.get('answer', '')
	evidence = result.get('evidence', [])
	reads = {r['id']: SourceRead.model_validate(r) for r in report['reads']}
	usable = {
		i: urlsplit(str(r.source_url)).path
		for i, r in reads.items()
		if r.usable and urlsplit(str(r.source_url)).netloc == 'campus.test'
	}
	cited = {usable.get(i) for item in evidence for i in item['read_ids']}
	links = {urlsplit(s.rstrip('.,)]>')).path for s in re.findall(r'https://campus\.test/[^\s<>\]`]+', answer)}

	def mentioned(code: str) -> bool:
		return bool(re.search(r'(?<![A-Za-z0-9])' + re.escape(code) + r'(?![A-Za-z0-9])', answer, re.I))

	missing = [fact for fact in case.facts if not mentioned(fact)]
	distractors = [fact for fact in case.avoid if mentioned(fact)]
	decision = (
		result.get('status') == 'completed'
		and result.get('completion') == case.completion
		and (case.gap is None or any(item['verdict'] == case.gap for item in evidence))
	)
	checks = {
		'facts': not missing,
		'sources': set(case.sources) <= cited,
		'links': set(case.sources) <= links,
		'decision': decision,
	}
	# Only an event in a later model turn demonstrates a reaction to a previous result.
	searches = {item['id']: item for item in report['searches'] if item['origin'] == 'tool'}
	trigger = None
	retried = False
	read_turns: dict[str, int] = {}
	search_turns: list[int] = []
	for event in report['timeline']:
		turn = event['turn']
		path = usable.get(event.get('read'))
		search = searches.get(event.get('search'))
		if path and path in case.resources:
			read_turns.setdefault(path, turn)
		if search:
			search_turns.append(turn)
		if trigger is not None and turn > trigger:
			retried = True
		if trigger is None and case.obstacle:
			if (case.obstacle == 'empty' and search and search.get('hit_count') == 0) or path == case.obstacle:
				trigger = turn
	all_read = max(read_turns.values()) if len(read_turns) == len(case.resources) else None
	if result.get('status') != 'completed':
		recovery = 'incomplete_run' if report.get('goal') else 'intake_failed'
	elif not case.obstacle:
		recovery = 'control'
	elif trigger is None:
		recovery = 'not_exposed'
	elif all_read is not None and all_read <= trigger:
		recovery = 'same_turn'
	elif any(first > trigger for first in read_turns.values()):
		if (
			case.obstacle == 'empty'
			and case.directory_hit
			and 0 < trigger <= len(actions)
			and 'bufs_sources' in actions[trigger - 1]
		):
			recovery = 'parallel_fallback'
		else:
			recovery = 'followed'
	else:
		recovery = 'retried' if retried else 'stopped'
	# A response can correctly contrast an old date or code with the current one.
	# Preserve both values for human review instead of inferring intent from a word match.
	outcome = 'fail' if not all(checks.values()) else 'review' if distractors else 'pass'
	return {
		'outcome': outcome,
		'passed': outcome == 'pass',
		'checks': checks,
		'missing': missing,
		'distractors': distractors,
		'recovery': recovery,
		'obstacle_turn': trigger,
		'unread': [p for p in case.resources if p not in read_turns],
		'actions': sum(map(len, actions)),
		'searches': len(searches),
		'repeated_searches': report['summary']['exact_repeats'],
		'searches_after_all_reads': sum(t > all_read for t in search_turns) if all_read is not None else None,
		'reads': len(reads),
		'repeated_reads': len(usable) - len(set(usable.values())),
	}


def summarize(runs: list[dict]) -> dict:
	results = [r['result'] for r in runs]
	scores = [score(r) for r in runs]
	return {
		'runs': len(runs),
		'passed': sum(s['passed'] for s in scores),
		'review': sum(s['outcome'] == 'review' for s in scores),
		'failed': sum(s['outcome'] == 'fail' for s in scores),
		'tokens': {k: sum(r['tokens'].get(k, 0) for r in results) for k in ('input', 'output', 'cache_read')},
		'seconds': round(sum(r['seconds'] for r in results), 1),
		'estimated_usd': round(sum(r['cost_usd'] for r in results), 6),
		'cases': [
			{
				'case': r['case'],
				'variant': r.get('variant', 'baseline'),
				**s,
				'seconds': r['result']['seconds'],
				'tokens': r['result']['tokens'],
				'estimated_usd': round(r['result']['cost_usd'], 6),
			}
			for r, s in zip(runs, scores, strict=True)
		],
	}


if __name__ == '__main__':
	parser = argparse.ArgumentParser(prog='python -m evaluation.recovery', description=__doc__)
	mode = parser.add_mutually_exclusive_group()
	mode.add_argument('--live', choices=CASES, help='One paid Gemini run against the local fixtures.')
	mode.add_argument('--replay', type=Path, help='Rescore a saved report offline.')
	parser.add_argument('--steps', type=int, default=7)
	parser.add_argument('--trial', action='store_true', help='Add the evaluation-only stopping instruction.')
	parser.add_argument('--timeout', type=int, default=120)
	parser.add_argument('--save', type=Path, help='New JSON report for a live run.')
	args = parser.parse_args()
	if args.save and (not args.live or args.save.exists()):
		parser.error('--save requires --live and an unused path.')
	if args.save:
		args.save.parent.mkdir(parents=True, exist_ok=True)  # before the run, which costs money
	if args.trial and not args.live:
		parser.error('--trial requires a live evaluation.')
	if args.live:
		runs = [asyncio.run(run_case(args.live, args.steps, args.timeout, trial=args.trial))]
		data = {'summary': summarize(runs), 'runs': runs}
		if args.save:
			with args.save.open('x', encoding='utf-8') as stream:
				json.dump(data, stream, ensure_ascii=False, indent=2)
		print(json.dumps(data, ensure_ascii=False, indent=2))
	elif args.replay:
		print(json.dumps(summarize(json.loads(args.replay.read_text(encoding='utf-8'))['runs']), ensure_ascii=False, indent=2))
	else:
		parser.print_help()
