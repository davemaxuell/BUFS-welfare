"""Validate the entire dataset before selecting any cases."""

from collections import Counter
from pathlib import Path

from pydantic import ValidationError

from .schemas import EvaluationCase

CASES = Path(__file__).parent / 'cases'
RECORDINGS = Path(__file__).parent / 'recordings'  # reports of earlier paid runs, which tests score again for free


def load_cases(path: Path = CASES) -> list[EvaluationCase]:
	paths = sorted(path.glob('*.json')) if path.is_dir() else [path]
	if not paths:
		raise ValueError(f'No case JSON files in {path}.')
	cases = []
	seen = {}
	errors = []
	for file in paths:
		try:
			case = EvaluationCase.model_validate_json(file.read_text(encoding='utf-8-sig'))
			if case.language not in ('en', 'ko', 'mixed'):
				raise ValueError(f'Unsupported language {case.language!r}. Use ko, en or mixed.')
			if case.id in seen:
				raise ValueError(f'Duplicate ID {case.id!r}, first seen in {seen[case.id]}.')
			seen[case.id] = file
			cases.append(case)
		except (ValueError, OSError) as error:
			detail = str(error)
			if isinstance(error, ValidationError):
				detail = ', '.join(f'{".".join(map(str, e["loc"])) or "JSON"} {e["msg"]}' for e in error.errors())
			errors.append(f'{file} - {detail}')
	if errors:
		raise ValueError('\n'.join(errors))
	return sorted(cases, key=lambda c: c.id)


def tags(case: EvaluationCase) -> set[str]:
	return {tag.strip() for tag in case.difficulty.split(',') if tag.strip()}


def select_cases(
	cases: list[EvaluationCase], *, ids=(), languages=(), categories=(), difficulties=(), limit: int | None = None
) -> list[EvaluationCase]:
	"""Match metadata only. A limit always counts complete conversations."""
	if limit is not None and (type(limit) is not int or limit < 1):
		raise ValueError('Limit must be a positive integer.')
	for field, requested, available in (
		('case', ids, {c.id for c in cases}),
		('language', languages, {c.language for c in cases}),
		('category', categories, {c.category for c in cases}),
		('difficulty', difficulties, {tag for c in cases for tag in tags(c)}),
	):
		unknown = set(requested) - available
		if unknown:
			raise ValueError(f'Unknown {field} selection: {", ".join(sorted(unknown))}.')
	selected = [
		c
		for c in cases
		if (not ids or c.id in ids)
		and (not languages or c.language in languages)
		and (not categories or c.category in categories)
		and (not difficulties or not tags(c).isdisjoint(difficulties))
	]
	if not selected:
		raise ValueError('No cases match the combined filters.')
	return selected[:limit]


def describe(cases: list[EvaluationCase]) -> dict:
	return {
		'cases': len(cases),
		'messages': sum(len(c.messages) for c in cases),
		'languages': dict(Counter(c.language for c in cases)),
		'categories': dict(Counter(c.category for c in cases)),
		'difficulties': dict(Counter(tag for c in cases for tag in sorted(tags(c)))),
		'ids': [c.id for c in cases],
	}
