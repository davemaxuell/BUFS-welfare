# Block 6I · Automatic report lookup

The [self-hosted browser](block-6g.md) connects sign-in to the research loop. The student reviews the proposed reports and chooses **Sign in and check my records**. **Sign in only** pauses before reading.

```mermaid
flowchart TD
    A[Original question] --> B[Gemini proposes reports by meaning]
    B --> C[Offer the permitted reports]
    C --> D{University session confirmed?}
    D -->|Waiting| C
    D -->|Yes| E[Check the approved scope]
    E -->|Sign in only| F[Wait for approval]
    E -->|Lookup authorized| G[Inspect available menus]
    F -->|Check my records| G
    G --> H[Gemini sees the page as lines and controls]
    H --> M[Keep useful lines and use one tab, filter, button or link]
    M --> H
    H -->|Enough lines kept| I{Can Gemini verify the full answer from the cited rows?}
    I -->|Yes| J[Answer in the same private chat]
    I -->|Not yet, with the reason| H
    I -->|No safe option left| K[Explain the gap and offer help]
    J -->|Follow-up| L{Enough evidence already?}
    L -->|Yes| J
    L -->|New read| F
```

| Decision | Owner |
| --- | --- |
| What to check | [Gemini](../playground/student_portal/records/reasoning.py) selects the report by meaning. Sign-in authorizes the listed read-only reports. **Sign in only** defers the lookup. |
| Where to look next | The [research loop](../playground/student_portal/records/research.py) shows Gemini one page at a time and takes one move. Before it gives up, it names the tabs and approved pages nobody opened. It stops at 30 browser actions or 170 seconds. |
| What may open | The [isolated reader](../playground/student_portal/records/window.py) verifies sign-in and resolves one-use choices for the pages that the [access settings](portal-access.md) allow. Report links stay inside the browser. |
| How to read a report | The [dictionary](../playground/student_portal/records/handbook.py) supplies field notes for the page in view. One press may send one request, to that same page only, and Gemini first judges whether the button only shows something. A printed document counts only when every sheet was read. |
| Which rows to use | The [page view](../playground/student_portal/records/view.py) hides names, student numbers, contact details, nationality and birth date, then gives Gemini the text. Each kept line carries its heading and the filter of the reply that brought it. When that is not certain, the line says so. Evidence is limited to 32 lines and 6,000 characters per lookup. |
| When to ask for help | Forms on application pages and closed pages stay under student control. If evidence is missing, the assistant explains the gap. **Disconnect** ends the session. |

## Earlier verification with fictional records

The [earlier Gemini check](../output/evaluation-verification/block-6i/gemini-chat.json) followed two menu levels, chose 2026, selected the graduation table and answered a follow-up on one connection. It required no Continue click. Disconnect cleared the session and the temporary profile was removed at exit.

The reader keeps the login page, credentials and cookies out of model calls. Google Gemini processes questions, menu labels and approved academic data. One call drafts a cited answer. A second checks all approved rows for contradictions, scope, dates and completeness. The app rejects invalid row numbers and unsupported numbers.

The [16 fictional checks](../output/evaluation-verification/block-6i/gemini-synthetic.json) passed in English and Korean, including missing and conflicting evidence. Together with the earlier conversation, the test used [60 Gemini requests](../output/evaluation-verification/block-6i/gemini-meter.json) for an estimated $0.056 at [standard rates](https://aistudio.google.com/docs/pricing#gemini-helium). No live student data was used.

The [offline checks](../playground/README.md#web-handoff-tests) use simulated model replies. See the [verification summary](../output/evaluation-verification/block-6i/gemini-verification.json) for the separate runs. Paid checks use fictional pages with Gemini. A live signed-in comparison is still pending.
