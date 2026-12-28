# Search evaluation

Formerly Block 2C.2.

19 December 2026 · [Questions, queries and usage](../../../evaluation/recordings/output/search-evaluation.json) · [Opt-in runner](../../../evaluation/search.py)

**Three complete answers and two partial answers.** Each synthetic question ran once with Gemini and headless Chrome. I checked whether the answer covered the requested details against the public sources. The cap was four agent steps for the menu and five for the other questions. The local assistant normally allows 30. Scope checks and the extra model judge were off.

| Question | Searches | Review |
| --- | ---: | --- |
| Winter registration dates, asked in English | 4 | Complete. The agent used Korean and distinguished the [application window](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&wr_id=1164) from class dates. |
| Winter work-study placement, asked in Korean | 3 | Partial. It located the [notice and manual](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_sch&wr_id=804) but left the application route unverified. |
| Dorm menu only | 2 | Complete. The directory supplied the [correct link](https://dorm.bufs.ac.kr/60/6050.do). Both searches returned nothing. |
| Grade review notice after an empty first round | 5 | Complete. After three simulated misses the agent shortened its query to `성적` and found the [academic notice](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&wr_id=1170). |
| Off-campus exchange student seeking rent support | 8 | Partial. It found relevant offices but could not verify eligibility. It acknowledged the uncertainty. |

## Findings

- The five runs made 22 search calls, including the three simulated misses. No source, query and page combination repeated within a run. The agent still tried several variations together before seeing results.
- The agent saved search observations for 17 calls. Only one of 11 goal checks had a saved finding. A correct final answer can leave gaps in research memory.
- Four runs tried BeautifulSoup. The worker environment lacked that package and could not import the project's page reader. With the playground on the temporary import path, the reader found both file links on a local test notice.
- The five runs used 197,580 input tokens, including cache reads, and 25,162 output tokens. The [project rates](../../../app/core/ai/model.py) estimate $0.3815.

## One comparison

On a second menu run, an extra instruction asked the agent to inspect one promising route before trying another. It again returned the right link and made two empty searches. This single comparison cost an estimated $0.0426. The service prompt stayed unchanged.

**Offline follow-up** · The [reader integration test](../../../tests/integration/test_reader_integration.py) completed the five-step workflow with a scripted model and a local scanned manual. The live results above remain the baseline.

**Live follow-up** · The [reader evaluation](research-evaluation.md) repeated the work-study case at the same limit and compared it with a longer run.
