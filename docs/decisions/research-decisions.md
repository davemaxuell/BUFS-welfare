# When to keep looking

Formerly Block 4C.

20 December 2026 · [Architecture](../architecture/overview.md) · [Pilot](../archive/evaluation/live-pilot.md) · [Offline audit](../../evaluation/README.md)

Only requested answers get check IDs. Gemini checks existing sources first. It follows a promising lead if a missing fact could change the answer. Otherwise it finishes, names the gap or asks for necessary student input.

The server tracks each finding’s source IDs. Replacing one requires a short explanation. Invalid citations can trigger one correction per run if a step remains. If they persist, the service drops the affected claims.

## Fixed Gemini comparison

| Measure | Before | 4C |
| --- | ---: | ---: |
| Goals retaining both requested parts | 4/4 | 4/4 |
| Potential missing details listed | 6 | 1 |
| Expected action and source IDs | 4/4 | 4/4 |
| Input tokens | 9,492 | 10,376 |
| Output tokens | 1,379 | 1,117 |

Both versions finished the locker and work-study cases, followed the missing ID guide and reported the unconfirmed bus date. Only the cancellation date remained an unknown in 4C.

[Eight matched examples](../archive/evaluation/evidence/evaluation-verification/4c-comparison.json) used fixed observations and reduced reasoning. [All 18 requests](../archive/evaluation/evidence/evaluation-verification/4c-prompt-check.json), including two truncated attempts, cost an estimated **$0.066165**. No live speed or cost improvement is established.

## Evidence replay

The audit flagged [both pilot evidence failures](../archive/evaluation/evidence/evaluation-verification/4c-audit-pilot.json) and no other replies across the pilot and [ten earlier runs](../archive/evaluation/evidence/evaluation-verification/4c-audit-recovery.json).

In an [offline simulation](../archive/evaluation/evidence/evaluation-verification/4c-repair-replay.json), both unchanged drafts became partial. The validator accepted narrower claims with manually corrected citations. A consistent reference can still point to the wrong image. The original reviews stand.

A separate [local Qwen check](../archive/evaluation/evidence/evaluation-verification/4c-local-goals.json) returned valid structures for 9/10 original and 10/10 revised goals. Both missed the locker location in one request. The service uses Gemini.
