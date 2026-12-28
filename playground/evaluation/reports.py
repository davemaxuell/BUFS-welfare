"""Import the existing search and recovery runner's single-turn reports without changing them."""

import json
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from .schemas import EvaluationReview, EvaluationRun


def split_report(report: Mapping[str, Any], *, run_id: str, build: str) -> tuple[EvaluationRun, EvaluationReview | None]:
	"""Older reports lack run IDs. Supply a stable ID per recording, including repeated cases."""
	fields = dict(report)
	review = fields.pop('review', None)
	if 'run_id' in fields or 'build' in fields:
		raise ValueError('Use EvaluationRun directly for an already identified report.')
	run = EvaluationRun.model_validate(dict(fields, run_id=run_id, build=build))
	if review is None:
		return run, None
	if not isinstance(review, dict) or not isinstance(review.get('correct'), bool):
		raise ValueError('Expected an independent review with a boolean correct flag.')
	return run, EvaluationReview.model_validate(
		{
			'run_id': run.run_id,
			'outcome': 'pass' if review['correct'] else 'fail',
			'note': review.get('note'),
		}
	)


def load_reports(path: Path, variant: str | None = None) -> tuple[list[EvaluationRun], dict[str, EvaluationReview]]:
	"""Replay full reports from an evaluation folder, one export or a recovery archive."""
	runs: dict[str, EvaluationRun] = {}
	reviews: dict[str, EvaluationReview] = {}
	if path.is_dir():
		files = sorted((path / 'runs').glob('*.json'))
	else:
		files = [path]
	for file in files:
		data = json.loads(file.read_text(encoding='utf-8-sig'))
		if not isinstance(data, dict):
			raise ValueError(f'Expected a report object in {file}.')
		records = data.get('runs', [data])
		if not isinstance(records, list):
			raise ValueError(f'Expected a list of runs in {file}.')
		for i, raw in enumerate(records, 1):
			if not isinstance(raw, dict) or not isinstance(raw.get('result'), dict):
				raise ValueError(f'{file} needs full run records with results. Summary-only reports cannot be replayed.')
			if 'run_id' in raw:
				run = EvaluationRun.model_validate(raw)
			else:
				run, review = split_report(raw, run_id=f'{file.stem}-{i}', build=raw.get('variant') or file.stem)
				if review:
					reviews[run.run_id] = review
			if run.run_id in runs:
				raise ValueError(f'Duplicate run ID {run.run_id}.')
			runs[run.run_id] = run
	if path.is_dir():
		for file in sorted((path / 'reviews').glob('*.json')):
			review = EvaluationReview.model_validate_json(file.read_bytes())
			if review.run_id not in runs or review.run_id in reviews:
				raise ValueError(f'Unknown or duplicate review target in {file}.')
			reviews[review.run_id] = review
	filtered = [r for r in runs.values() if variant is None or r.variant == variant]
	if not filtered:
		raise ValueError(f'No matching runs in {path}.')
	filtered.sort(key=lambda r: (r.case, r.turn, r.run_id))
	return filtered, {r.run_id: reviews[r.run_id] for r in filtered if r.run_id in reviews}
