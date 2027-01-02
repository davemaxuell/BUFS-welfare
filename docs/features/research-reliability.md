# Reliable student searches

Formerly Block 5.

This page explains how the service counts usage, who waits, and what a student gets when a limit is reached. The code is in `app/research/limits.py`, `app/core/spending.py`, `app/core/queue.py`, `app/features/chat/runs.py` and `limited_delivery` in `app/research/agents/progress.py`. The tests are `tests/research/test_run_limits.py`, `tests/core/test_spending.py` and `tests/features/chat/test_run_queue.py`.

[Research](research.md) · [Research workflow](../architecture/research-workflow.md) · [Settings and limits](../architecture/settings-and-limits.md) · [Offline checks](../archive/evaluation/evidence/evaluation-verification/5abc/summary.json)

| Stage | Built | Acceptance check |
| --- | --- | --- |
| 5A · Track | One meter covers goals, research and images. | Cached input counts once. Refresh and Stop preserve known usage. |
| 5B · Finish | Reserve the last step for delivery. Share time and optional spending limits across stages. | Crossing a threshold blocks the next call. Checked answers survive. |
| 5C · Schedule | Two questions at a time and eight waiting places. One active question per student. | The oldest eligible message starts after cleanup. Retrying an accepted ID reuses its run. |

```mermaid
flowchart LR
  Q[Question ID] --> W[Queue] --> G[Goal]
  W -->|Full| F[Keep draft for retry]
  G --> R[Research] --> C{Enough evidence?}
  C -->|Useful lead and room to search| R
  C -->|Ready| S{Is something missing?}
  S -->|Yes| R
  S -->|No| D[Checked reply]
  C -->|Last turn| D
  G & R --> M[Usage meter]
  M -->|Limit reached before delivery| P[Recheck saved facts]
  P --> A[Partial reply with sources or an explicit gap]
  M --> V[Developer view]
```

## The queue

`Queue` in `app/core/queue.py` decides who works and who waits, and `Runs` in `app/features/chat/runs.py` uses it for questions. A place counts as taken until the run has cleaned up. A place is one question and not one Chrome. Most questions never start Chrome, because it opens only when the browser agent has to take over from the lead agent. [Roadmaps](roadmap.md#limits) have a second `Queue` in the same object, because each takes minutes. [Chat](chat.md#the-queue) says what a student notices.

## Time

The 210 seconds start with the goal and end with the reply. The last 30 seconds are kept for the reply, or half of the time when the limit is under a minute. Once they begin, or the last step is reached, the agent may only finish.

A reply that was finished and then [looked at](research.md#before-the-answer-goes-out) is kept. If no better one is ready in time, the student gets the kept one.

## Tokens and dollars

Both limits are off unless the operator sets them. The meter checks them between requests, so one request can go past them.

- With either limit set, requests go one at a time and the Gemini library does not repeat a failed one by itself.
- The agent must finish when less than twice the size of the latest research request is left.
- If Gemini does not report the usage of a request, the search stops, because the meter can no longer be trusted. Without these limits the run continues, and the page marks its usage as incomplete.

## When a limit is reached before the reply

The server writes the reply from saved notes and makes no other model call. It checks the facts that were written for the student against their sources again, and lists those that hold. For each other check it lists up to four quoted findings separately as unchecked, with their links. Private notes and disputed claims stay out. The reply names the limit and counts as partial.

## The amount for one day

`Spending` in `app/core/spending.py` adds up what every student has cost since midnight in Korea. There is one amount for each student and one for everybody together. A server with a public address always has both, 1 and 5 dollars unless the owner chooses others. On the owner's own computer they are off. A [bar under the chat box](chat.md#what-is-left-today) shows a student how much of the day is left.

| | What happens when an amount is used up |
| --- | --- |
| A new question | It is refused, in the chat and in every private card. The page says when the next one is possible, and the words stay in the field. A form or a page of the portal that is open stays open. |
| A question that waits in the queue | It is not asked when its turn comes. Its chat says why. |
| A question that has started | It is finished. Two can run at the same time, so a day can end above the amount by what these two still cost. |
| A private card that is open | It goes on with what was asked, for example a form that is half filled in. At twice the amount it ends as well, as if Gemini did not answer. |
| e-Class after the sign-in | All dates appear. The summaries of the notices and the dates from course plans are missing, and the card says so. |
| The labels of the notices | Those that are known stay. New ones wait. |
| The checks of [topic watches](notices.md#topic-watches) | They have stopped before, at half of either amount. They go on after midnight. |
| A new [roadmap](roadmap.md#limits) | It can be refused before, because roadmaps have limits of their own. The page says so, and every other question still works. |
| Everything without Gemini | Nothing changes. These are the notices, the calendar, saved chats, the library card, the buttons of the timetable and every sign-in. |

- **What counts.** The tokens that Gemini reports, with the prices in `app/core/ai/model.py`. It is an estimate and not the bill.
- **What counts one cent.** Every new question and every request for notice labels, before the first answer. Otherwise many of them, sent together, could all start before one has cost something. A request that is cut off counts a cent too, because Gemini never reports its cost.
- **What does not count.** The notice service, which has 1 dollar a day of its own, and the calendar, which asks about once a month.
- **Who a student is.** With [accounts](account.md#signing-in-with-google) it is the Google account, on all devices together. Without them it is the browser, and somebody who deletes the cookie starts again at zero. One person can have several Google accounts. So the amount for everybody is the one that always holds.
- **Who has no amount.** Somebody in [developer mode](account.md#developer-mode), which needs the login of the owner. What they cost is added up apart and takes nothing from the amount for everybody.

A student can also be blocked [after three refusals](chat.md#after-three-refusals). A new question asks for both in `Spending.may_ask`.

The log says once when the amount for everybody is used up. The database keeps the amounts of the current day only.

## Offline verification

Measured on 2026-12-20 with scripted replies and local pages. No request went to Gemini. The [research team](../decisions/research-team.md) came two days later, so each of these questions still had its own Chrome.

Two Chrome sessions ran at the same time. One ended at 520 tokens against a 500-token threshold. The other finished at 400 with separate sources. In a burst of 16 clients, two questions started, eight waited and six were sent again successfully. Each question ran once.
