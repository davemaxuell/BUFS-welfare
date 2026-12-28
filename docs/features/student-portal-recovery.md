# Recovering a portal lookup

Formerly Block 6J.

A part of the [student portal](student-portal.md) card. It keeps a lookup alive through short disturbances, and ends it when the app can no longer be sure whose session it is.

[Sign-in](student-portal-sign-in.md) · [Lookup](student-portal-lookup.md) · [Access and privacy](student-portal-privacy.md)

```mermaid
flowchart LR
    A[Approved lookup] --> B{Connection check}
    B -->|Verified| C[Continue the same question]
    B -->|Control briefly missing or redrawn| D[Pause and recheck]
    D -->|Same page and account area confirmed| C
    B -->|New login or changed account area| E[Clear private data and reconnect]
    D -->|Still uncertain| E
```

| What happened | What the app does |
| --- | --- |
| The logout control is missing for a moment | `app/features/student_portal/container/window.py` looks again up to eight times, 200 ms apart. The check itself is in `app/features/student_portal/container/dom/session.js`. A new control counts only when it looks the same and stands in the same position in the original account area, in two checks. |
| A page times out or returns a server error | `app/features/student_portal/research.py` looks at the menu afresh and tries the page once more, within the same action and time limits. |
| Gemini gives no usable reply | The app sends the same request once more. |
| The chat loses a reply of the server | The chat sends the same message ID once more. A step that is already finished returns its first result and does not run again. |
| The connection can no longer be verified | The card explains the problem in Korean or English. Only the fixed codes in `app/core/sessions/failures.py` can leave the container. `app/features/student_portal/container/boundary.py` enforces that. |

The check shows that the browser is still on the original page. BUFS does not confirm independently whose account it is.

`tests/features/student_portal/test_record_window.py` and `tests/e2e/student_portal/test_record_ui.py` test this in Chrome with fictional records. They need no Docker.
