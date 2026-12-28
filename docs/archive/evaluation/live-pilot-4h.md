# Live recovery check

Formerly Block 4H.

20 December 2026 KST · [Plan](evidence/evaluations/pilot-4h/plan.json) · [Summary](evidence/evaluations/pilot-4h/summary.json) · [Source reviews](evidence/evaluations/pilot-4h/reviews/) · [Scorecard](evidence/evaluation-verification/4h/scorecard.json)

**Three of three answers passed both student and source review.** The pilot stopped after three messages across two conversations. Estimated Gemini cost was **$0.514** against the $1.00 threshold checked between messages. All requests reported usage.

| Question and saved run | Steps | Seconds | Est. USD | What the agent verified |
| --- | ---: | ---: | ---: | --- |
| [Dorm locker](evidence/evaluations/pilot-4h/runs/ed43e61d-af50-42ff-96e3-7a4a6e313a06.json) | 7 | 59.5 | 0.097 | Selected and cited the [parcel tab](https://dorm.bufs.ac.kr/20/2040.do) on read 10. Correct residence, location, phone code, free period, daily fee and cap. |
| [Course cancellation](evidence/evaluations/pilot-4h/runs/c8f3e20a-4383-401f-a7e5-c51dfe7e15a8.json) | 6 | 90.5 | 0.300 | Opened the [cancellation form](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&wr_id=1172) and checked the [office, documents and instructor confirmation](https://www.bufs.ac.kr/data/editor/2612/48e29b40512d14f7be3eadf96bccb603_1796278495_6927.png). |
| [Form and refund follow-up](evidence/evaluations/pilot-4h/runs/6b387dc0-4579-4dfb-8b51-dfe11798c5c7.json) | 5 | 65.6 | 0.117 | Opened both files. Attachment 3 is for registration and 4 is for cancellation. Correct [refund bands](https://www.bufs.ac.kr/data/editor/2612/48e29b40512d14f7be3eadf96bccb603_1796278497_0033.png) and credit examples. |

**Image reuse worked live.** All five [image fingerprints](evidence/evaluation-verification/4h/c8f3e20a-4383-401f-a7e5-c51dfe7e15a8.json) matched on the [follow-up](evidence/evaluation-verification/4h/6b387dc0-4579-4dfb-8b51-dfe11798c5c7.json). Each transcript got a fresh read ID. The follow-up used zero new vision tokens. The [citation audit](evidence/evaluation-verification/4h/source-audit.json) flagged no invalid references.

## Comparing the same questions

| Baseline | Replies in both pilots | Review passes | Estimated cost | Total seconds |
| --- | ---: | ---: | ---: | ---: |
| [4D → 4H](evidence/evaluation-verification/4h/pilot-4d-comparison.json) | 3 | 3 → 3 | $0.793 → $0.514 | 294.4 → 215.6 |
| [4F → 4H](evidence/evaluation-verification/4h/pilot-4f-comparison.json) | 2 | 1 → 2 | $0.321 → $0.397 | 211.9 → 150.0 |

Across all three questions, cost fell 35.2% from 4D. The [matched comparison](evidence/evaluation-verification/4h/matched.json) excludes 4F’s timed-out follow-up. Its two delivered replies cost less than 4H’s, with two initial image reads versus five in 4H.

**Limits.** Gemini chose the correct tab after a direct HTTP read had already exposed the information. No goal request timed out. Browser-only recovery and timeout retries remain [offline checks](../../decisions/research-recovery.md). All pilots used `gemini-helium` with eight steps. The 210-second limit now includes goal preparation. One run per question cannot establish typical speed or cost.

**Next review.** Both cancellation replies were long. The first should avoid implying a mid-February payout deadline. The [latest notice](https://www.bufs.ac.kr/data/editor/2612/48e29b40512d14f7be3eadf96bccb603_1796278497_0033.png) allows the date to vary within February.
