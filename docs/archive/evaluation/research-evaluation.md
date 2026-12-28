# Following a lead

Formerly Block 2C.3b.

20 December 2026 · [Run data and citations](../../../evaluation/recordings/output/research-evaluation.json) · [Earlier baseline](search-evaluation.md)

**Gemini followed leads and recovered from empty searches. It still stopped with a requested file missing.**

| Live case | Search calls | Checks with saved findings | Observed behavior |
| --- | ---: | ---: | --- |
| Work-study, 5 steps | 3 | 0/3 | Read one poster. The first poster was missing from the outline and the download returned HTML. |
| Grade notice, 5 steps | 10 | 0/1 | After four simulated misses, changed the query and found the [right notice](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&wr_id=1170). Returned local file paths despite the request for one link. |
| Work-study after fixes, 5 steps | 3 | 0/3 | Read both posters and recovered the PDF. Reached the final step before reading its pages. |
| Work-study after fixes, 8 steps | 4 | 3/3 | Read the cover, caught the audience mismatch, checked older notices and saved four findings. Still marked the task successful. |

## What the student needed

The [BUFS notice](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_sch&wr_id=804) names a placement manual. The PDF cover identifies it as a university participation guide. One region on page 3 remained unread. The [foundation's own notice](https://www.kosaf.go.kr/ko/notice.do?mode=view&seqNo=21449) lists the student guides for web and mobile.

After the live runs, we added the [foundation's notice board](https://www.kosaf.go.kr/ko/notice.do) to the scholarship directory. A scripted Chrome check used the board's search form, downloaded its ZIP and opened the first pages of the 14-page web guide and 11-page mobile guide. Gemini's independent use of this route remains untested.

## Limits

Four live runs used two synthetic questions with local Chrome, scope checks and judge off, and no Naver credentials. Estimated total cost was **$1.00**. Each setup ran once. The longer run changed both the step cap and time limit, from 5 steps and 110 seconds to 8 steps and 210 seconds. The last step is for delivery. The first run also used one delivery repair.

## Block 2C.3c · Offline follow-up

In [scripted Chrome tests](../../../tests/integration/test_reader_integration.py), a direct lookup finished after one read. A manual for universities left the student guide request open through another search. The server labeled the reply partial even when the agent also reported success. Live Gemini behavior after this change remains untested.

## Block 3A · Evidence assessment

In offline tests, an early answer cited a nonexistent read. With steps left, the same scripted agent read a corrected notice and answered. A repeated unsupported claim or a last-step guess gave a partial reply with the guess withheld.

We replayed the 17 saved work-study reads with the manual explicitly marked as a mismatch. Citing a different page of that PDF initially bypassed the check. After [the fix](../../../tests/research/test_evidence.py), all three citation combinations kept the application route and notice supported and the student guide open. This tests the server's handling of a known mismatch. Live Gemini judgment remains untested.
