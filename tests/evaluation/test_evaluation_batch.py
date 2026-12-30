import asyncio
import json
from contextlib import closing

import pytest
from pydantic_ai.models import override_allow_model_requests

from app.core.database import connect
from app.features.chat.conversations import Conversations
from app.research import run as research_run
from evaluation import cli
from evaluation.batch import DATABASE, Budget, create, execute, load_plan
from evaluation.loader import load_cases, select_cases
from evaluation.runner import OWNER, Settings
from evaluation.schemas import EvaluationRun

CASES = select_cases(load_cases(), difficulties=['follow-up'], limit=2)
CONFIG = Settings(build='test', model='scripted')


def scripted(calls):
	async def driver(name, question, steps, timeout, simulate_empty):
		calls.append(question)
		return dict(
			case=name,
			question=question.text,
			step_limit=steps,
			timeout_seconds=timeout,
			model=CONFIG.model,
			result=dict(
				type='done',
				status='completed',
				answer='saved reply',
				completion='complete',
				success=True,
				cost_usd=0.02,
				tokens={'input': 120, 'cache_read': 100, 'output': 10},
				seconds=1,
			),
		)

	return driver


def test_resume_after_first_message_restores_real_history_and_ignores_finished_runs(tmp_path):
	folder = tmp_path / 'test'
	create(folder, CASES, CONFIG, Budget())
	with pytest.raises(FileExistsError):
		create(folder, CASES, CONFIG, Budget())
	calls = []
	first = asyncio.run(execute(folder, scripted(calls), max_turns=1))
	assert first['new_turns'] == 1 and first['remaining'] == 3 and first['pause_reason'] == 'turn_limit'
	next((folder / 'runs').glob('*.json')).unlink()
	done = asyncio.run(execute(folder, scripted(calls)))
	assert done['remaining'] == 0 and done['new_turns'] == 3 and done['recorded'] == 4
	assert calls[1].history[-1] == {'role': 'assistant', 'text': 'saved reply'}
	assert not calls[2].history and len(list((folder / 'runs').glob('*.json'))) == 4
	assert asyncio.run(execute(folder, scripted(calls)))['new_turns'] == 0
	assert len(calls) == 4 and done['known_tokens'] == 520


@pytest.mark.parametrize(('budget', 'reason'), [(Budget(max_usd=0.02), 'cost_limit'), (Budget(max_tokens=130), 'token_limit')])
def test_limits_are_cumulative_across_resume(tmp_path, budget, reason):
	folder = tmp_path / 'test'
	create(folder, CASES, CONFIG, budget)
	calls = []
	for _ in range(2):
		output = asyncio.run(execute(folder, scripted(calls)))
		assert output['pause_reason'] == reason and len(calls) == 1
	assert asyncio.run(execute(folder, scripted(calls), budget=Budget(max_usd=0.099)))['remaining'] == 0
	assert load_plan(folder).budget.max_usd == 0.099


def test_abrupt_interruption_does_not_charge_twice_or_run_orphaned_followup(tmp_path):
	folder = tmp_path / 'test'
	plan = create(folder, CASES, CONFIG, Budget())
	with closing(Conversations(connect(folder / DATABASE))) as chat:
		first = chat.submit(OWNER, str(plan.message_ids[0]), None, CASES[0].student_message(1), CONFIG.steps)
		chat.start(first.run_id)
	calls = []
	data = asyncio.run(execute(folder, scripted(calls)))
	assert data['failed'] == 1 and data['unknown_cost_runs'] == 1
	assert data['skipped_followups'] == [{'case': CASES[0].id, 'turn': 2}]
	assert [q.text for q in calls] == list(CASES[1].messages)


def test_missing_usage_pauses_budgeted_calls(tmp_path):
	folder = tmp_path / 'test'
	create(folder, CASES, CONFIG, Budget(max_usd=0.05))

	async def unavailable(*args, **kwargs):
		raise TimeoutError()

	status = asyncio.run(execute(folder, unavailable))
	assert status['failed'] == 1 and status['pause_reason'] == 'unknown_cost' and status['remaining'] == 2
	assert status['unknown_cost_runs'] == 1


@pytest.mark.parametrize('helium_only', [False, True])
def test_cli_preview_and_real_entry_point_with_local_driver(tmp_path, monkeypatch, capsys, helium_only):
	monkeypatch.setenv('DEEPSEEK_API_KEY', 'offline')
	calls = []

	async def offline(question, limit, emit, *, scope_check, limits, public_readers=True):
		calls.append((question, limit, scope_check, public_readers))
		return {
			'type': 'done',
			'status': 'completed',
			'answer': 'Scripted',
			'success': True,
			'completion': 'complete',
			'steps': 1,
		}

	monkeypatch.setattr(research_run, 'drive', offline)
	flags = ['--run', 'baseline', '--output', str(tmp_path)]
	if helium_only:
		flags.append('--helium-only')
	request = ['run', *flags, '--case', CASES[0].id, '--steps', '7', '--max-turns', '1']
	with override_allow_model_requests(False):
		cli.main(request)
		assert json.loads(capsys.readouterr().out)['preview'] and not calls and not list(tmp_path.iterdir())
		cli.main([*request, '--live'])
		assert json.loads(capsys.readouterr().out)['new_turns'] == 1
		cli.main(['resume', *flags])
		assert json.loads(capsys.readouterr().out)['preview'] and len(calls) == 1
		cli.main(['resume', *flags, '--live'])
		assert json.loads(capsys.readouterr().out)['new_turns'] == 1
	assert [c[1:] for c in calls] == [(7, False, not helium_only), (7, False, not helium_only)]
	assert calls[1][0].history[-1]['text'] == 'Scripted'
	runs = [EvaluationRun.model_validate_json(p.read_bytes()) for p in (tmp_path / 'baseline' / 'runs').glob('*.json')]
	assert len(runs) == 2 and len({r.run_id for r in runs}) == 2
	assert len({r.conversation_id for r in runs}) == 1
	assert all(r.prompts and CASES[0].evaluation_intent not in r.model_dump_json() for r in runs)
	assert {r.model for r in runs} == {'gemini-helium' if helium_only else 'gemini-helium+deepseek-flash-readers'}
