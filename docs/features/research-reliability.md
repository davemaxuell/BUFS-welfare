# Reliable student searches

Formerly Block 5.

This page explains how the service counts usage, who waits, and what a student gets when a limit is reached. The code is in `app/research/limits.py`, `app/core/queue.py`, `app/features/chat/runs.py` and `limited_delivery` in `app/research/agents/progress.py`. The tests are `tests/research/test_run_limits.py` and `tests/features/chat/test_run_queue.py`.

[Research](research.md) · [Research workflow](../architecture/research-workflow.md) · [Settings and limits](../architecture/settings-and-limits.md) · [Offline checks](../archive/evaluation/evidence/evaluation-verification/5abc/summary.json)

| Stage | Built | Acceptance check |
| --- | --- | --- |
| 5A · Track | One meter covers goals, research and images. | Cached input counts once. Refresh and Stop preserve known usage. |
| 5B · Finish | Reserve the last step for delivery. Share time and optional spending limits across stages. | Crossing a threshold blocks the next call. Checked answers survive. |
| 5C · Schedule | Two questions at a time and eight waiting places. One active question per browser cookie. | The oldest eligible message starts after cleanup. Retrying an accepted ID reuses its run. |

```mermaid
flowchart LR
  Q[Question ID] --> W[Queue] --> G[Goal]
  W -->|Full| F[Keep draft for retry]
  G --> R[Research] --> C{Enough evidence?}
  C -->|Useful lead and room to search| R
  C -->|Ready or last turn| D[Checked reply]
  G & R --> M[Usage meter]
  M -->|Limit reached before delivery| P[Recheck saved facts]
  P --> A[Partial reply with sources or an explicit gap]
  M --> V[Developer view]
```

## The queue

`Queue` in `app/core/queue.py` decides who works and who waits, and `Runs` in `app/features/chat/runs.py` uses it for questions. A place counts as taken until the run has cleaned up. A place is one question and not one Chrome. Most questions never start Chrome, because it opens only when the browser agent has to take over from the lead agent. [Chat](chat.md#the-queue) says what a student notices.

## Time

The 210 seconds start with the goal and end with the reply. The last 30 seconds are kept for the reply, or half of the time when the limit is under a minute. Once they begin, or the last step is reached, the agent may only finish.

## Tokens and dollars

Both limits are off unless the operator sets them. The meter checks them between requests, so one request can go past them.

- With either limit set, requests go one at a time and the Gemini library does not repeat a failed one by itself.
- The agent must finish when less than twice the size of the latest research request is left.
- If Gemini does not report the usage of a request, the search stops, because the meter can no longer be trusted. Without these limits the run continues, and the page marks its usage as incomplete.

## When a limit is reached before the reply

The server writes the reply from saved notes and makes no other model call. It checks the facts that were written for the student against their sources again, and lists those that hold. For each other check it lists up to four quoted findings separately as unchecked, with their links. Private notes and disputed claims stay out. The reply names the limit and counts as partial.

## Offline verification

Measured on 2026-12-20 with scripted replies and local pages. No request went to Gemini. The [research team](../decisions/research-team.md) came two days later, so each of these questions still had its own Chrome.

Two Chrome sessions ran at the same time. One ended at 520 tokens against a 500-token threshold. The other finished at 400 with separate sources. In a burst of 16 clients, two questions started, eight waited and six were sent again successfully. Each question ran once.
