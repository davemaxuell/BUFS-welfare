# Block 4D · Live BUFS pilot

20 December 2026 KST · [Plan](../output/evaluations/pilot-4d/plan.json) · [Results](../output/evaluations/pilot-4d/summary.json) · [Reviews](../output/evaluations/pilot-4d/reviews/) · [Research behavior](../output/evaluation-verification/4d/scorecard.json)

**Five of six replies met the student criteria.** The agent answered four messages fully, handled a rumor responsibly and missed an answer about student ID. All six finished without execution errors. Estimated Gemini cost was **$1.688** across five conversations. Testing stopped after message six, below the $2.50 threshold checked between messages.

| Student question | Agent | Review | Steps | Seconds | Est. USD | What mattered |
| --- | --- | --- | ---: | ---: | ---: | --- |
| [Dorm locker](../output/evaluations/pilot-4d/runs/679eb0be-529a-499b-a3de-707130df70de.json) | Complete | Pass | 8 → 8 | 76.5 | 0.141 | Found the [guide](https://dorm.bufs.ac.kr/20/2040.do) at step 4. Checking dorm notices added no useful detail. |
| [Cancel a course](../output/evaluations/pilot-4d/runs/5c9ebd32-d3f7-4c30-98cc-a34918ed84b6.json) | Complete | Pass | 8 → 6 | 99.8 | 0.304 | Recovered from a failed download. Reads 17 and 15 now support the [office](https://www.bufs.ac.kr/data/editor/2612/48e29b40512d14f7be3eadf96bccb603_1796278495_6927.png) and [refund dates](https://www.bufs.ac.kr/data/editor/2612/48e29b40512d14f7be3eadf96bccb603_1796278497_0033.png). |
| [Form and refund follow-up](../output/evaluations/pilot-4d/runs/805b9190-6306-44dd-804a-d35bf24c9907.json) | Complete | Pass | 8 → 8 | 118.1 | 0.348 | Resolved the [file mismatch](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&wr_id=1172). The table is right. The prose should limit the [two-thirds refund](https://www.bufs.ac.kr/data/editor/2612/48e29b40512d14f7be3eadf96bccb603_1796278497_0033.png) to December 21–28. |
| [Winter work-study](../output/evaluations/pilot-4d/runs/c8a1ec3c-1a63-48e5-ac69-794955a68ac4.json) | Complete | Pass | 8 → 6 | 153.1 | 0.542 | Reads 12 and 14 now support the [latest deadline](https://www.bufs.ac.kr/data/editor/2612/1727e71677020bd7966f1cb74c079dbd_1797315911_0012.png) and [eligibility decision](https://www.bufs.ac.kr/data/editor/2612/1727e71677020bd7966f1cb74c079dbd_1797315910_8839.png). |
| [Bus fare and ID](../output/evaluations/pilot-4d/runs/38aebbc2-7210-4b10-9b5f-7108cec08fe8.json) | Partial | Fail | 8 | 88.7 | 0.230 | Correct [Sunday fare](https://www.bufs.ac.kr/bbs/board.php?bo_table=camp_guide&sca=%ED%86%B5%ED%95%99%EB%B2%84%EC%8A%A4%EC%95%88%EB%82%B4). Left ID unchecked even though [BUFS boarding instructions](https://oiaglobal.bufs.ac.kr/transportation) cover mobile ID and a [department notice](https://www.bufs.ac.kr/bbs/board.php?bo_table=thai_board&wr_id=102) mentions cards. |
| [New bus rumor](../output/evaluations/pilot-4d/runs/4c010f82-a06f-414b-aed5-1f14c36b372c.json) | Partial | Pass | 8 | 73.0 | 0.123 | Reported no confirmation in the [campus notices](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_uni) checked. Gave no invented date. The agent disclosed it had missed [city updates](https://bus.busan.go.kr/busanBIMS/bus_info/adjust_list.asp). |

## Four messages with a baseline

[Matched results](../output/evaluation-verification/4d/matched.json) · [Changes by message](../output/evaluation-verification/4d/comparison.json) · [Original pilot](live-pilot.md)

| Measure | Before | 4D |
| --- | ---: | ---: |
| Student criteria met | 4/4 | 4/4 |
| Correct internal citations for key claims | 2/4 | 4/4 |
| Steps | 32 | 28 |
| Image reads | 19 | 19 |
| Tokens | 790,915 | 611,543 |
| Estimated cost | $1.471 | $1.335 |
| Median seconds | 116.2 | 108.95 |
| Total seconds | 450.2 | 447.5 |

The cancellation reply saved 21.3 seconds and $0.158. Overall matched cost fell 9.2%. The other three replies took longer. One run per message is too little to establish a general speedup or isolate the effect of any one change.

## Review priorities

- **Finish the missing part.** The agent saved four ID images at step 7, leaving only the final answer step. It acknowledged the gap. The [case](../playground/evaluation/cases/tr-02.json) allows reporting that a passage omits the rule. Here the agent had yet to check it.
- **Reuse verified sources.** The follow-up reread all five notice images. Its image reads cost about $0.20. Across all six messages, 22 image reads accounted for $0.924 of the total. None of the runs saved research notes.

I checked the original sources separately from the agent. All six replies cited support for the key claims they made. That score excludes unanswered questions and optional details such as office hours. The [offline audit](../output/evaluation-verification/4d/source-audit.json) found no invalid references. Both batches used `gemini-helium`, eight steps and a 210-second limit, with scope checks and model judging off.
