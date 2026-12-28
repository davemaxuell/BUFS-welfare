# Shorter student replies

Formerly Block 4I.

**Current change.** The [reply prompt](../../app/research/agents/goals.py) leaves out the mandatory closing line. Gemini keeps the student's requested format and decides how much detail the answer needs. Research, source validation and the number of model calls stay unchanged.

## Gemini comparison

The [five pairs](../archive/evaluation/evidence/evaluation-verification/4i/gemini.json) used fixed observations, reduced reasoning and no browsing. Ten requests cost an estimated **$0.1021** against a $0.15 threshold. Each prompt ran once per question.

| Draft length including Markdown and links | 4H | Expanded prompt |
| --- | ---: | ---: |
| Dorm locker | 646 | 900 |
| Course cancellation | 884 | 930 |
| Form and refund follow-up | 1,460 | 1,556 |
| Uncertain payment date | 498 | 648 |
| Requested comparison table | 572 | 648 |

**Rejected the expanded prompt.** Drafts grew 15.3% overall. The locker reply dropped a saved citation on both checks. The refund follow-up combined two estimates into an unsupported narrower window. The table did render more clearly.

## What remains open

The final change has [offline checks only](../archive/evaluation/evidence/evaluation-verification/4i/review.json). The local model sometimes changed language or missed conditions. A Gemini improvement in brevity or accuracy remains unproven.

The [three reviewer-written targets](../archive/evaluation/evidence/evaluation-verification/4i/references.json) passed citation replay against the [4H runs](../archive/evaluation/live-pilot-4h.md). They stay outside the service prompts. Future reviews should check that each reply answers every part, preserves uncertainty and keeps the sources needed to act.
