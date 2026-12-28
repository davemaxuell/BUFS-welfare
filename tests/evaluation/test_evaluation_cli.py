"""Drive the opt-in path end to end using a local campus, real Chrome and a scripted model."""

import json
from functools import partial

from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models import override_allow_model_requests
from pydantic_ai.models.function import FunctionModel

import evaluate
import evaluate_search
import test_reader_integration
from evaluation.reports import load_reports
from goals import Goal
from recovery_cases import CASES, campus

local_chrome = test_reader_integration.local_chrome


def test_local_campus_to_cli_and_replay(local_chrome, tmp_path, monkeypatch, capsys):
	goal = Goal(objective='Choir meeting room', checks=['Which room?'], constraints=[], unknowns=[], plan=[])
	case = CASES['direct']
	private = 'PRIVATE EVALUATION INTENT'
	seen = []

	async def respond(messages, info):
		seen.append(str(messages))
		if info.model_request_parameters.output_mode == 'native':
			return ModelResponse(parts=[TextPart(goal.model_dump_json())])
		events = [p for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
		if not events:
			code = f'import web_tools as wt; url={url!r}; page=wt.parse_page(http_get(url),url,check_id=1); print(page)'
			return ModelResponse(parts=[ToolCallPart('python', dict(code=code))])
		assert 'C214' in str(events[-1].content)
		check = dict(check_id=1, verdict='supported', read_ids=[1], basis='Choir meets in C214.')
		return ModelResponse(
			parts=[ToolCallPart('finish', dict(result={'answer': f'C214 {url}', 'evidence': [check]}, success=True))]
		)

	monkeypatch.setattr(evaluate_search.server.ChatGoogle, 'pydantic_model', lambda self: FunctionModel(respond))
	monkeypatch.setattr(evaluate_search.server, 'MODEL', 'scripted')
	with override_allow_model_requests(False), campus(case) as origin:
		url = origin + '/clubs/70'
		monkeypatch.setattr(evaluate_search, 'evaluate', partial(evaluate_search.evaluate, campus=origin))
		path = tmp_path / 'single.json'
		path.write_text(
			json.dumps(
				dict(
					id='sample',
					language='en',
					difficulty='simple',
					category='clubs',
					messages=[case.question.text.format(site=origin)],
					evaluation_intent=private,
				)
			),
			encoding='utf8',
		)
		args = ['--output', str(tmp_path), '--run', 'first', '--live']
		evaluate.main(['run', '--dataset', str(path), *args])
		data = json.loads(capsys.readouterr().out)
		assert data['recorded'] == 1 and data['failed'] == 0
		runs, reviews = load_reports(tmp_path / 'first')
		run = runs[0]
		assert run.result.answer == f'C214 {url}' and run.result.completion == 'complete'
		assert run.result.evidence and run.result.evidence[0].read_ids == (1,)
		assert len(run.reads) == 1 and run.prompts and url in run.prompts['task']
		assert not reviews and private not in run.model_dump_json()
		assert len(seen) == 3 and all(private not in prompt for prompt in seen)
		evaluate.main(['resume', *args])
		assert json.loads(capsys.readouterr().out)['new_turns'] == 0
		evaluate.main(['replay', 'first', '--output', str(tmp_path)])
		summary = json.loads(capsys.readouterr().out)
		assert summary['research']['reads'] == 1 and summary['reviews'] == {'unreviewed': 1}
		assert len(seen) == 3
