# Live BUFS pilot

Formerly Block 4B.2.

20 December 2026 KST · [Plan](evidence/evaluations/pilot/plan.json) · [Results](evidence/evaluations/pilot/summary.json) · [Reviews](evidence/evaluations/pilot/reviews/)

**4 of 6 messages ran across 3 of 5 conversations.** All four replies met the student criteria. Two cited the right source records for every key claim. Codex checked the replies and saved read IDs separately against the public originals.

| Student question | Agent | Answer | Evidence | Seconds | Est. USD | What the review found |
| --- | --- | --- | --- | ---: | ---: | --- |
| [Dorm locker](evidence/evaluations/pilot/runs/c5c19683-f181-4d04-864d-50c10cf6d0cc.json) | Partial | Pass | Pass | 71.9 | 0.124 | The [residence guide](https://dorm.bufs.ac.kr/20/2040.do) answered the question at step 3. The agent kept investigating disposal and other buildings. |
| [Cancel one course](evidence/evaluations/pilot/runs/1a8e3b70-2d94-4bb7-bb09-37e49f163a7b.json) | Complete | Pass | Fail | 121.1 | 0.462 | The recorded citations omitted reads 13 and 12 showing the [office](https://www.bufs.ac.kr/data/editor/2612/48e29b40512d14f7be3eadf96bccb603_1796278495_6927.png) and [refund dates](https://www.bufs.ac.kr/data/editor/2612/48e29b40512d14f7be3eadf96bccb603_1796278497_0033.png). |
| [Form and refund follow-up](evidence/evaluations/pilot/runs/94373d4e-e75e-472f-a53d-236f5e2a8150.json) | Complete | Pass | Pass | 111.3 | 0.350 | Both [attached forms](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&wr_id=1172) confirmed that file 4 cancels a course. The reply accurately explained the refund table. |
| [Winter work-study](evidence/evaluations/pilot/runs/17e294ed-e465-4368-b115-89c9d7d9432d.json) | Complete | Pass | Fail | 145.9 | 0.535 | The public link was correct. The internal citations pointed to reads 26 and 31. Reads 22 and 23 established the [current round and eligibility](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_sch&wr_id=829). |

**Cost and speed.** The runner paused at an estimated **$1.471** after crossing the $1 threshold during message four. It checks between messages. The fare and new-route cases remain untested. All four runs used eight steps. Median time was 116.2 seconds.

The 790,915 tokens include 19 image reads costing an estimated $0.814 (55%). The follow-up revisited both notice images. Scope checks and the model judge were off.

**After the pilot.** Image results now carry their own IDs. A shared URL no longer selects the last image automatically. Offline tests cover parallel reads and ambiguous links. A new live comparison is needed to measure whether Gemini chooses better citations.
