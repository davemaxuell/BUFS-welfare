# Recovery and persistence

Formerly Block 3B.

20 December 2026 · [Saved runs](../../../evaluation/recordings/output/recovery-evaluation.json) · [Synthetic notices](../../../evaluation/campus.py) · [Replay](../../how-to/run-an-evaluation.md#check-one-part)

**Gemini handled all eight scenarios correctly on review.** It found the student guide, reported the conflicting rooms and left the unpublished time unknown. It sometimes continued searching after reading enough to answer.

| Scenario | What happened | Searches | Seconds |
| --- | --- | ---: | ---: |
| Direct link | Read the room on turn one, then searched twice | 2 | 23.2 |
| Empty results | Requested the directory alongside the searches and used its link | 2 | 26.1 |
| Empty results, no directory shortcut | Shortened its queries on the next turn and found the notice | 8 | 35.6 |
| Outdated schedule | Selected the current stop and labeled the old one | 3 | 38.7 |
| Staff attachment | Followed the workbook to the student file | 4 | 35.8 |
| Conflicting notices | Linked both rooms and left the choice unresolved | 8 | 35.1 |
| Two-part request | Followed the dorm notice to the correct form | 0 | 26.7 |
| Missing time | Confirmed the room and excluded the photo studio's hours | 6 | 50.5 |

Five passed automatic checks. Three needed review because the answer also mentioned a superseded stop, an unrelated form or the studio hours. All three clearly distinguished those alternatives. The median run took **35.4 seconds**.

## When to stop

Thirteen of 33 searches came on later turns after all relevant fixture pages had been read. Seven of those checked for a resolution to conflicting or missing information. A later search can be useful.

An evaluation-only instruction asked Gemini to identify a remaining gap before searching. Each comparison ran once per version.

| Scenario | Total searches | Searches after reading all pages | Seconds |
| --- | ---: | ---: | ---: |
| Direct link | 2 → 1 | 2 → 1 | 23.2 → 20.0 |
| No directory shortcut | 8 → 8 | 4 → 2 | 35.6 → 28.0 |

Both trial replies were correct. Keep the service prompt unchanged until repeated comparisons show the improvement holds on harder questions.

## Limits and cost

Live Gemini used headless Chromium against a local replica. The directory and search results were controlled. Each board offered the same entry point regardless of wording. This tests how the agent follows leads. Real search ranking and live BUFS coverage remain unmeasured here.

The direct case allowed 4 steps and 90 seconds. Other cases allowed 7 steps and 120 seconds. The scope check and model judge were off. The ten recorded runs used 335,906 input tokens including 160,819 cached, plus 33,519 output tokens. [Project rates](../../../app/core/ai/model.py) estimate **$0.53**. An earlier attempt ended before browser actions were recorded. A reporting error lost its usage, which this estimate excludes. The runner now handles that case.
