# Block 6J · Recovering a portal lookup

[Sign-in flow](block-6i.md) · [Access and privacy](block-6-access.md)

```mermaid
flowchart LR
    A[Approved lookup] --> B{Connection check}
    B -->|Verified| C[Continue the same question]
    B -->|Control briefly missing or redrawn| D[Pause and recheck]
    D -->|Same page and account area confirmed| C
    B -->|New login or changed account area| E[Clear private data and reconnect]
    D -->|Still uncertain| E
```

| What happened | What the assistant does |
| --- | --- |
| The logout control redraws | Both readers use the [same check](../playground/student_portal/records/dom/session.js). They wait up to eight times at 200 ms intervals. An identical replacement must stay in the same position in the original account area across two checks. |
| A report times out or returns a server error | The [agent](../playground/student_portal/records/research.py) can inspect the menu afresh once per report, within the existing action and time limits. |
| Chat loses a reply | Chat retries the same request ID once. A completed lookup returns its existing result. |
| The connection can no longer be verified | The card explains the problem in Korean or English. Only fixed error codes cross the [reader boundary](../playground/student_portal/records/boundary.py). |

The check establishes continuity of the original browser page. BUFS has yet to provide independent confirmation of account identity. The [web card](../playground/test_record_ui.py) and [browser](../playground/test_record_window.py) tests use fictional records.
