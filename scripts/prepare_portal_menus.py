"""Prepare optional portal navigation choices with DeepSeek, from the shipped public catalog only."""

import argparse
import asyncio
import json
from collections.abc import Iterator
from pathlib import Path

from pydantic_ai import Agent, NativeOutput
from pydantic_ai.models import Model

from app.core.ai.model import deepseek_enabled, public_model
from app.core.ai.usage import ChargedModel
from app.features.student_portal.container.boundary import valid_menu
from app.features.student_portal.container.catalog import REPORTS
from app.features.student_portal.menu_plan import fingerprint, menu_input
from app.features.student_portal.reasoning import MENU_CHOICE, MenuChoice


def standard_menus(key: str) -> Iterator[tuple[dict, str]]:
	report = REPORTS[key]
	groups = list(dict.fromkeys(page.group for page in REPORTS.values() if valid_menu([page.group])))
	titles = list(dict.fromkeys(page.title for page in REPORTS.values() if page.group == report.group))
	if report.group in groups and valid_menu(groups):
		yield menu_input(key, groups), report.group
	if valid_menu(titles) and report.path != report.title:
		yield menu_input(key, titles, [report.group]), report.title


async def prepare(model: Model, keys: list[str]) -> dict[str, int]:
	agent = Agent(model, output_type=NativeOutput(MenuChoice), instructions=MENU_CHOICE, retries=0)
	plan = {}
	for key in dict.fromkeys(keys):
		for data, target in standard_menus(key):
			result = await agent.run(json.dumps(data, ensure_ascii=False))
			index = result.output.index
			if data['menus'].get(index) == target:
				plan[fingerprint(MENU_CHOICE, data)] = index
	return plan


def main() -> None:
	parser = argparse.ArgumentParser(description=__doc__)
	parser.add_argument('reports', nargs='+', choices=sorted(REPORTS))
	parser.add_argument('--output', type=Path, required=True)
	args = parser.parse_args()
	if not deepseek_enabled() or args.output.exists():
		parser.error('Set DEEPSEEK_API_KEY and choose a new output file.')
	model = ChargedModel(public_model(effort='none'))
	plan = asyncio.run(prepare(model, args.reports))
	with args.output.open('x', encoding='utf-8') as out:
		json.dump(plan, out, indent=2)
	print(f'Prepared {len(plan)} verified menu choices for ${model.charges.usd:.6f}.')


if __name__ == '__main__':
	main()
