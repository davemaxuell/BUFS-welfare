# Measurements

What was measured, in the order of time, with the saved files. Each page describes the version of its day. To run one yourself, see [Run an evaluation](../../how-to/run-an-evaluation.md).

| Date | Page | Question |
| --- | --- | --- |
| 19 Dec 2026 | [Review of the three readers](block-2b-review.md) | Do the readers for pages, documents and images miss anything? |
| 19 Dec 2026 | [Search evaluation](search-evaluation.md) | Does Gemini choose good searches? |
| 20 Dec 2026 | [Following a lead](research-evaluation.md) | Does it follow a link to a file or a poster? |
| 20 Dec 2026 | [Recovery and persistence](recovery-evaluation.md) | Does it find another way after a dead end? |
| 20 Dec 2026 | [Live BUFS pilot](live-pilot.md), [second](live-pilot-4d.md), [third](live-pilot-4f.md) and [fourth](live-pilot-4h.md) | Are the answers to real questions right? |
| 22 Dec 2026 | [Research team](../../decisions/research-team.md#measured-on-the-pilot-questions) | Is a team of agents faster than one? |

## What was learned

- **Persistence helped.** Both runs of the locker question reached the dormitory guide. The earlier one missed the tab about parcels. The later one opened it and used it for the place and the fees. The [replay](../architecture.html#locker) shows both.
- **The pilots are small.** They covered six messages in 19 attempts. All three [replies of the fourth pilot](live-pilot-4h.md) passed the review of answer and sources. The median wait was 65.6 seconds.
- **Working in parallel cut the median wait to 28.3 seconds.** The six messages also cost less in total. Each question ran once, and one reply was wrong for the day it was asked.
- **The queue held.** Sixteen simulated clients produced 16 different runs after retries. See the [summary](evidence/evaluation-verification/5abc/summary.json).

The pilots allowed eight steps for each message. The chat now allows 30, and it uses the team. The whole of it had not been measured live when this was written.

## The files

[`evidence/`](evidence/) holds the plans, runs and reviews that the pages cite. Older saved runs that the tests use are in `evaluation/recordings/`. New runs go to `output/evaluations/`, which never enters Git.
