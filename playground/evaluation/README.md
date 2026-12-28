# Evaluation engine · 4B.1

## Commands

From `playground`, use the project Python environment. The commands below run offline.

```powershell
uv run --project ../browser-use --offline --no-sync python evaluate.py validate
uv run --project ../browser-use --offline --no-sync python evaluate.py run --run baseline --difficulty follow-up --limit 2 --max-usd 1
uv run --project ../browser-use --offline --no-sync python evaluate.py replay ../output/recovery-evaluation.json
uv run --project ../browser-use --offline --no-sync python evaluate.py audit-evidence pilot
uv run --project ../browser-use --offline --no-sync python evaluate.py compare ../output/recovery-evaluation.json ../output/recovery-evaluation.json --before-variant baseline --after-variant stopping_trial
```

Filter by `--case`, `--language`, `--category` and `--difficulty`. Repeated values within one filter match any value. Different filters must all match. `--limit` counts whole conversations, sorted by ID.

**Paid runs** require adding `--live` to `run` or `resume`. A new batch uses a fresh name and defaults to eight steps and 210 seconds per message, including goal preparation. Change these with `--steps` and `--timeout`. Mixed cases use Korean interface text unless you set `--mixed-language en`. The local scope check and model judge stay off.

| Action | Arguments after `evaluate.py` |
| --- | --- |
| Pause after one new message | `run --run sample --case ac-03 --max-turns 1 --live` |
| Continue the saved conversation | `resume --run sample --live` |
| Inspect totals offline | `replay pilot` |
| Check saved citations offline | `audit-evidence pilot` |
| Compare two saved batches offline | `compare baseline improved` |

The runner checks cumulative `--max-usd` and `--max-tokens` between messages. One message can cross a limit. Missing usage pauses a batch with the corresponding limit. The runner skips follow-ups after an execution failure. Resume keeps the original inputs and skips previously started messages, including interrupted ones.

After a transient goal failure the service may retry once. `goal_failures` records the reasons. When `usage_incomplete` is true, totals include only received usage. The runner excludes that turn from cost and token comparisons and pauses a budgeted batch before another message.

## Saved files

Each batch lives in `output/evaluations/<name>/`. Keep `plan.json` and `evaluation.sqlite3` together for resume. Open a file from `runs/` in the research inspector. Save one independent review per run in `reviews/*.json` with `run_id`, `outcome` and `note`.

Comparison matches the case ID, turn and student message history. It lists skipped cases and computes changes as after minus before. Review pass rates use only decided reviews. Cached input is already included in the input total.

## Data contracts

One case describes a conversation. Each student message creates a separate run. An independent reviewer can attach a judgment to that run.

| Record | Used by | Link |
| --- | --- | --- |
| [EvaluationCase](../../output/evaluation-contracts/EvaluationCase.schema.json) | Dataset | Stable `id` across builds |
| [EvaluationRun](../../output/evaluation-contracts/EvaluationRun.schema.json) | Runner and inspector | `case` matches the case ID. Give each attempt its own `run_id`. |
| [EvaluationReview](../../output/evaluation-contracts/EvaluationReview.schema.json) | Reviewer | Match the exact `run_id`, including on retries. |

## Student messages

The [student dataset](cases/README.md) includes 40 cases across seven topics. For time-sensitive cases, check the expected answer against the actual run date.

```json
{
  "id": "BUFS-001",
  "language": "mixed",
  "category": "housing",
  "difficulty": "follow-up",
  "messages": ["기숙사 신청 언제까지야?", "What about exchange students?"],
  "evaluation_intent": "Check whether the second deadline applies to exchange students."
}
```

Send only `case.student_message(turn)` as the new chat message, starting at 1. Chat supplies the real history. Keep labels, evaluation intent, later messages and reference answers out of the prompt.

## Runs and reviews

Keep follow-ups in the same `conversation_id`. The run's `turn` counts student messages. Each `timeline` entry counts agent steps within that run. Missing usage stays unknown.

The service reports `complete`, `partial` or `clarify` in `result.completion`. Reviewers record a separate `outcome` of `pass`, `fail` or `review` with a short `note` and optional `sources`. An honest partial answer can pass.

Use the optional `evidence_outcome` to rate whether the exact cited reads support the key claims. An omitted rating stays unassessed. Replay and comparison keep both scores separate. The `usage.vision_in_total` breakdown is included in token totals. Run `evaluate.py replay pilot` to inspect the [live pilot](../../design/live-pilot.md) offline.

`audit-evidence` rechecks saved references using the current validator. It lists skipped assessments and flags by original evidence rating. Recordings and reviews stay unchanged. The audit cannot tell whether a cited passage proves a claim. See [4C results](../../design/research-decisions.md).

Use [split_report](reports.py) for a full report from `evaluate_search.evaluate` or `evaluate_recovery.run_case`. It separates any saved judgment. Summary-only historical exports lack the full run data.

The [Python contracts](schemas.py) validate references and turn consistency. Export each model with `model_dump(mode='json', exclude_none=True)` and its JSON Schema with `model_json_schema()`.
