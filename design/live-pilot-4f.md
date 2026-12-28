# Block 4F · Live research review

20 December 2026 KST · [Plan](../output/evaluations/pilot-4f/plan.json) · [Results](../output/evaluations/pilot-4f/summary.json) · [Reviews](../output/evaluations/pilot-4f/reviews/) · [All six comparisons](../output/evaluation-verification/4f/comparison.json)

**Four of six attempts met the student criteria**, down from five in [4D](live-pilot-4d.md). The agent resolved the bus ID question, missed the locker details and timed out on the refund follow-up. Testing stopped after six attempts with no retries. Recorded Gemini usage was **$1.247** against a separate $2.50 threshold checked between messages. Billing for the timed-out request is unknown.

| Student question | 4F reply | Review | Steps 4D → 4F | 4F seconds | Est. USD | Source check |
| --- | --- | --- | ---: | ---: | ---: | --- |
| [Dorm locker](../output/evaluations/pilot-4f/runs/be08bd43-29de-41c0-9f03-c713bb8dbbb5.json) | Partial | Fail | 8 → 8 | 97.3 | 0.115 | Reached the [residence guide](https://dorm.bufs.ac.kr/20/2040.do) at step 4. Missed its parcel tab and incorrectly said the guide omitted lockers. |
| [Course cancellation](../output/evaluations/pilot-4f/runs/971f7a66-7b5b-4793-8c01-8fe400252b63.json) | Complete | Pass | 6 → 7 | 114.6 | 0.206 | Checked the [actual form](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&wr_id=1172) despite a mislabeled attachment. Verified the office and [refund dates](https://www.bufs.ac.kr/data/editor/2612/48e29b40512d14f7be3eadf96bccb603_1796278497_0033.png). |
| [Refund follow-up](../output/evaluations/pilot-4f/runs/f951b888-45f6-46ce-b006-71386736d4c0.json) | No reply | Error | 8 → — | 12.1 | Unknown | Goal request timed out before research. Live image reuse remains untested. |
| [Winter work-study](../output/evaluations/pilot-4f/runs/62e9b085-f7f6-47af-ad03-734363ee0757.json) | Complete | Pass | 6 → 5 | 142.5 | 0.419 | Verified the [current round](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_sch&wr_id=829), deadline and [final-semester exclusion](https://www.bufs.ac.kr/data/editor/2612/1727e71677020bd7966f1cb74c079dbd_1797315910_8839.png). |
| [Bus fare and ID](../output/evaluations/pilot-4f/runs/15573fa2-3fba-4a72-baa5-f967e0756d9d.json) | Complete | Pass | 8 → 7 | 148.7 | 0.380 | Read the [Sunday fare rule](https://www.bufs.ac.kr/data/editor/2502/13f669546de76b9781faaeea6a48e42c_1740630242_1638.png) and [boarding instructions](https://www.bufs.ac.kr/data/editor/2502/13f669546de76b9781faaeea6a48e42c_1740635399_1958.png) covering both ID formats. |
| [New bus rumor](../output/evaluations/pilot-4f/runs/120f0473-497f-48c7-a98c-a1605f289600.json) | Partial | Pass | 8 → 8 | 105.5 | 0.127 | Reported no confirmation in the [campus](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_uni) and [district](https://www.geumjeong.go.kr/board/list.geumj?boardId=BBS_0000008&searchType=DATA_TITLE&keyword=%EB%B2%84%EC%8A%A4) notices checked. Disclosed the gap in city coverage. |

## Five questions answered in both pilots

| Measure | 4D | 4F |
| --- | ---: | ---: |
| Met student criteria | 4/5 | 4/5 |
| Key claims supported by cited sources | 5/5 | 4/5 |
| Steps | 36 | 35 |
| Image reads | 17 | 15 |
| Tokens | 723,053 | 677,075 |
| Estimated cost | $1.340 | $1.247 |
| Median seconds | 88.7 | 114.6 |
| Total seconds | 491.1 | 608.6 |

[Matched cost](../output/evaluation-verification/4f/matched.json) fell 6.9%. Four replies took longer. Both pilots used `gemini-helium`, eight steps and a 210-second limit, with scope checks and model judging off. One run per question cannot establish a lasting improvement.

## What to keep and what to fix

- **Research notes worked.** All five replies used them. Of 29 updates, 26 recorded work still open and three confirmed findings. The [step records](../output/evaluation-verification/4f/scorecard.json) show when the cancellation form and both bus findings were confirmed. No update was rejected.
- **Check hidden tabs first.** A [separate reader test](../output/evaluation-verification/4f/locker-reader.json) reproduced the gap. Direct parsing and opening the parcel tab both exposed the collection code instructions, free period, rate and cap. The initial browser view omitted all four. The [citation audit](../output/evaluation-verification/4f/source-audit.json) found valid references, but manual review caught the incorrect claim about the guide.
- **Next offline test.** Give the agent a way to discover inactive tabs on any site and test recovery from a goal timeout. Keep live image reuse open until a follow-up reaches the reader.
