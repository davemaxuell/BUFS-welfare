"""Command-line entry point for the BUFS evaluation suite. Offline by default."""

import argparse
import asyncio
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from functools import partial
from pathlib import Path
from uuid import uuid4

from app.config import ROOT

from .audit import audit_evidence
from .batch import Budget, create, execute, load_plan
from .compare import compare
from .loader import CASES, describe, load_cases, select_cases
from .metrics import summarize
from .reports import load_reports
from .runner import Settings
from .schemas import EvaluationRun

OUTPUT = ROOT / 'output' / 'evaluations'


def positive(value):
	number = int(value)
	if number < 1:
		raise argparse.ArgumentTypeError('Expected a positive integer.')
	return number


def run_path(root: Path, name: str) -> Path:
	if not name.strip() or name in ('.', '..') or any(c in name for c in '/\\:'):
		raise ValueError('Use a run name directly inside the output folder.')
	return root / name


def source(root: Path, name: str) -> Path:
	path = Path(name)
	return path if path.is_file() or path.is_dir() and (path / 'runs').is_dir() else root / path


def progress(run: EvaluationRun):
	result = run.result
	status = result.completion or result.status or result.type
	price = 'usage unknown' if result.cost_usd is None or result.usage_incomplete else f'${result.cost_usd:.4f}'
	print(f'{run.case} · turn {run.turn} · {status} · {price}', file=sys.stderr, flush=True)


def execution(parser: argparse.ArgumentParser, resume: bool = False):
	parser.add_argument('--run', required=resume, help='Unique batch name.')
	parser.add_argument('--output', type=Path, default=OUTPUT, help='Parent directory for batches.')
	parser.add_argument('--live', action='store_true', help='Allow paid model calls. Without this flag only preview the plan.')
	parser.add_argument(
		'--public-only', action='store_true', help='Use the public route for synthetic first turns. Requires a DeepSeek key.'
	)
	parser.add_argument('--max-turns', type=positive, help='Hard limit on new student turns this invocation.')
	parser.add_argument(
		'--max-usd', type=float, help='Pause before the next turn once estimated total spend reaches this amount.'
	)
	parser.add_argument('--max-tokens', type=positive, help='Pause between turns based on input plus output tokens.')


def run_batch(args):
	resume = args.command == 'resume'
	name = args.run or datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S-') + uuid4().hex[:6]
	folder = run_path(args.output, name)
	plan = load_plan(folder) if resume else None
	cases = list(plan.cases) if plan else selected(args)
	previous = plan.budget if plan else Budget()
	budget = Budget(
		max_usd=args.max_usd if args.max_usd is not None else previous.max_usd,
		max_tokens=args.max_tokens if args.max_tokens is not None else previous.max_tokens,
	)
	if not args.live:
		config = (
			plan.config
			if plan
			else Settings(
				build=args.build or name,
				model='public-only' if args.public_only else 'configured',
				steps=args.steps,
				timeout_seconds=args.timeout,
				mixed_language=args.mixed_language,
			)
		)
		return dict(
			preview=True,
			run=name,
			selection=describe(cases),
			settings=config.model_dump(),
			budget=budget.model_dump(),
			max_new_turns=args.max_turns,
		)
	os.environ['ANONYMIZED_TELEMETRY'] = 'false'
	os.environ['BROWSER_USE_AUTO_LOGIN'] = '0'
	from app.core.ai import model as ai_model

	from . import search

	if args.public_only and not ai_model.deepseek_enabled():
		raise ValueError('Set DEEPSEEK_API_KEY for a public evaluation.')
	model = ai_model.research_route() if args.public_only else ai_model.MODEL
	if plan:
		if plan.config.model != model:
			raise ValueError('Configured model changed. Start a new batch.')
	else:
		config = Settings(
			build=args.build or name,
			model=model,
			steps=args.steps,
			timeout_seconds=args.timeout,
			mixed_language=args.mixed_language,
		)
		create(folder, cases, config, budget)
	print(f'Saving evaluation {name} in {folder}', file=sys.stderr, flush=True)
	return asyncio.run(
		execute(
			folder,
			partial(search.evaluate, record=True, public_only=args.public_only),
			max_turns=args.max_turns,
			budget=budget,
			on_record=progress,
		)
	)


def selection(parser: argparse.ArgumentParser):
	parser.add_argument('--dataset', type=Path, default=CASES, help='Folder of case JSON files or a single case file.')
	for name in ('case', 'language', 'category', 'difficulty'):
		parser.add_argument('--' + name, action='append', default=[], help='Repeat to match any of these labels.')
	parser.add_argument('--limit', type=int, help='Maximum number of whole conversations.')


def selected(args):
	return select_cases(
		load_cases(args.dataset),
		ids=args.case,
		languages=args.language,
		categories=args.category,
		difficulties=args.difficulty,
		limit=args.limit,
	)


def main(argv=None):
	parser = argparse.ArgumentParser(prog='python -m evaluation', description=__doc__)
	commands = parser.add_subparsers(dest='command', required=True)
	selection(commands.add_parser('validate', help='Validate all cases and preview the selection.'))
	run = commands.add_parser('run', allow_abbrev=False, help='Preview or start a batch.')
	selection(run)
	execution(run)
	run.add_argument('--build', help='Build label. Defaults to the run name.')
	run.add_argument('--steps', type=positive, default=8)
	run.add_argument('--timeout', type=positive, default=210, help='Total seconds per message, including goal preparation.')
	run.add_argument('--mixed-language', choices=['ko', 'en'], default='ko', help='Interface language for mixed cases.')
	execution(commands.add_parser('resume', allow_abbrev=False, help='Continue from a saved batch.'), resume=True)
	for command, description in (
		('replay', 'Summarize a batch or saved full reports offline.'),
		('audit-evidence', 'Check saved citations against current evidence validation offline.'),
	):
		report = commands.add_parser(command, help=description)
		report.add_argument('recording')
		report.add_argument('--output', type=Path, default=OUTPUT)
		report.add_argument('--variant')
	diff = commands.add_parser('compare', help='Compare matched student turns. Deltas are after minus before.')
	diff.add_argument('before')
	diff.add_argument('after')
	diff.add_argument('--output', type=Path, default=OUTPUT)
	diff.add_argument('--before-variant')
	diff.add_argument('--after-variant')
	try:
		args = parser.parse_args(argv)
		if args.command == 'compare':
			output = compare(
				load_reports(source(args.output, args.before), args.before_variant),
				load_reports(source(args.output, args.after), args.after_variant),
			)
		elif args.command in ('replay', 'audit-evidence'):
			measure = summarize if args.command == 'replay' else audit_evidence
			output = measure(*load_reports(source(args.output, args.recording), args.variant))
		elif args.command == 'validate':
			output = describe(selected(args))
		else:
			output = run_batch(args)
		print(json.dumps(output, ensure_ascii=False, indent=2, allow_nan=False))
	except (ValueError, OSError, sqlite3.Error) as error:
		parser.error(str(error))
	except KeyboardInterrupt:
		parser.exit(130, 'Evaluation interrupted. Resume the named batch to keep completed turns.\n')
