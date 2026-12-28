# Automatic report lookup

Formerly Block 6I.

This page shows how the [student portal](student-portal.md) card finds an answer, and who decides what. The [sign-in](student-portal-sign-in.md) comes first. The student reviews the proposed reports and chooses **로그인하고 내 기록 확인하기**. **로그인만 하기** stops before anything is read.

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

| Decision | Who decides, and how |
| --- | --- |
| What to check | Gemini selects up to three reports by meaning, in `app/features/student_portal/reasoning.py`. Signing in approves the listed reports for reading. **로그인만 하기** leaves that approval for later. |
| Where to look next | `app/features/student_portal/research.py` shows Gemini one page at a time and takes one move. Before it gives up, it names the tabs and approved pages that nobody opened. |
| When to stop | A lookup stops at 30 browser actions or 170 seconds. Help with a form may take 120 actions in the same time. The search for all open applications has its own limits in `app/features/student_portal/overview.py`, 200 actions and 280 seconds. |
| What may open | `app/features/student_portal/container/window.py` checks the sign-in and accepts each choice once, only for pages that the [access settings](student-portal-access.md) allow. The addresses of the reports stay inside the container. |
| How to read a report | `app/features/student_portal/container/handbook.py` gives Gemini notes about the fields of the page in view. One press may send one request, to that same page only. Gemini first judges whether the button only shows something. A printed document counts only when every sheet was read. |
| Which rows to use | `app/features/student_portal/container/view.py` hides names, student numbers, contact details, nationality, and birth date, and then gives Gemini the text. Each kept line carries its heading and the filter of the reply that brought it. When that is not certain, the line says so. One lookup keeps at most 80 lines and 12,000 characters. |
| When to ask the student | Gemini may ask back three times for one question, and twelve times while it helps with a form. The student sends every form, and opens closed pages alone. If evidence is missing, the app explains the gap. |

One request to Gemini drafts a cited answer. A second one checks all approved rows for contradictions, scope, dates, and completeness. The app rejects row numbers that do not exist and figures that no row supports.

The sign-in page, the password, and the cookies never reach Gemini. The question, the menu labels, and the approved academic data do.

## Earlier verification with fictional records

The [earlier Gemini check](../archive/evaluation/evidence/evaluation-verification/block-6i/gemini-chat.json) followed two menu levels, chose 2026, selected the graduation table, and answered a follow-up on one connection. It required no Continue click. Disconnect cleared the session, and the temporary profile was removed at exit.

The [16 fictional checks](../archive/evaluation/evidence/evaluation-verification/block-6i/gemini-synthetic.json) passed in English and Korean, including missing and conflicting evidence. Together with the earlier conversation, the test used [60 Gemini requests](../archive/evaluation/evidence/evaluation-verification/block-6i/gemini-meter.json) for an estimated $0.056 at [standard rates](https://aistudio.google.com/docs/pricing#gemini-helium). No live student data was used. The [verification summary](../archive/evaluation/evidence/evaluation-verification/block-6i/gemini-verification.json) lists the separate runs.

A live signed-in comparison had not been made when this was written.

## Tests

The tests in `tests/features/student_portal/` replace Gemini with prepared replies. They cost nothing and use fictional pages. The [table of the feature](student-portal.md#at-a-glance) says which of them need Chrome or Docker. `evaluation/portal_menus.py` and `evaluation/portal_research.py` ask the real Gemini about fictional pages, and that costs money.
