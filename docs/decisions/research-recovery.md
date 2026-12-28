# Recovering missing information

Formerly Block 4G.

20 December 2026 · [4F findings](../archive/evaluation/live-pilot-4f.md) · [Offline results](../archive/evaluation/evidence/evaluation-verification/4g-offline.json) · [Reader guide](../../app/tools/web_tools/README.md#reading-a-panel)

| Stage | Behavior |
| --- | --- |
| 4G.1 · Discover | The page outline lists tabs and expandable sections. Gemini chooses which one matters. The reader first uses content already on the page. It can open a verified public control when content requires a click. |
| 4G.2 · Follow up | An open question gets a reminder when a new page offers panels. Each selected panel keeps the parent URL and gets its own read ID. Gemini assesses the evidence before marking the question answered. |
| 4G.3 · Recover | A temporary goal failure allows one retry with the same history and scope setting. Each attempt gets up to 12 seconds within the evaluation deadline. Missing usage pauses a budgeted batch before the next message. |

## 4G.4 · Offline checks

| Check | Result |
| --- | --- |
| Saved residence guide | Found 11 tabs. Reading the parcel tab exposed all five requested details without a click. |
| Unrelated page in Chrome | A scripted agent recovered after a timeout, opened the selected tab and cited the loaded text. |
| Two timeouts or cancellation | No browser started. |
| Follow-up images | Five scripted vision reads initially, zero after the retry, one after changing a single image. |
| Past pilots | Both six-message summaries reproduced. The unconfirmed route and date stayed open in replay. |

**Still to measure live.** Will Gemini choose the right panel on its own and reuse image transcripts in a real follow-up? Check answer quality, time and cost against 4F. The evaluation clock now includes goal preparation.
