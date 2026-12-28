# Research progress and follow-ups

Formerly Block 4E.

20 December 2026 · [Architecture](../architecture/overview.md) · [4D baseline](../archive/evaluation/live-pilot-4d.md) · [Offline results](../archive/evaluation/evidence/evaluation-verification/4e-offline.json)

All six pilot runs reached the answer step without saving a research note. The checklist still showed every question as open.

| Stage | What changed |
| --- | --- |
| 4E.1 · Track findings | Gemini can confirm the fare while looking up ID. The server checks each source ID against reads already available. A later conflict can reopen the question. |
| 4E.2 · Prioritize | Gemini sees unresolved questions, recent readable sources and the remaining research turns. The final turn is reserved for the answer. |
| 4E.3 · Reuse images | A follow-up can reuse a complete transcript after checking the current image bytes. The new run assigns its own citation and assesses relevance again. |

## 4E.4 · Offline checks

| Test | Result |
| --- | --- |
| Replay six saved answers | All six retained their answers and citation IDs. |
| Script two confirmed locker facts | The next instruction recommended finishing. |
| Script a confirmed fare | Only the ID question remained open. |
| Repeat five images, then change one | The scripted vision model received 5, 0 and 1 calls across the three turns. |

**Still to measure live.** Does Gemini report findings reliably, resolve the ID question and finish earlier on the locker question? Compare answer quality, citation support, time and total cost against 4D. The extra tool fields use tokens. Net savings remain unknown.
