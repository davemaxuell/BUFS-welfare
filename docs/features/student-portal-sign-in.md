# Block 6K · Self-hosted sign-in and automatic lookup

[Interactive walkthrough](architecture.html#timetable) · [Server setup](../playground/README.md#hosting) · [Private sessions](block-6-access.md)

```mermaid
flowchart TD
    A[Student asks in chat] --> B[Gemini understands the goal]
    B -->|Public| C[Headless public research]
    C --> D[Validate sources and answer]
    B -->|Personal| E[Show requested reports and permissions]
    E -->|New session| F[Open isolated browser on the server]
    F --> G[Student signs in on the BUFS page inside chat]
    G --> H{University session verified?}
    H -->|Pending| G
    H -->|Yes| I[Close the interactive display]
    I -->|Sign in only| E
    E -->|Approved read on existing session| J[Agent navigates the same session]
    I -->|Lookup approved| J
    J --> K[Check evidence and answer in private chat]
    K -->|Disconnect or expire| L[Destroy the temporary browser]
```

| Component | Responsibility |
| --- | --- |
| [Web card](../playground/static/student-records.js) | Show the scope, sign-in options, progress and cited answer. |
| [Display](../playground/student_portal/records/viewer.py) | Bind one [noVNC](https://novnc.com/noVNC/docs/API.html) connection to the browser, tab and current step. |
| [Isolated browser](../playground/student_portal/records/live.py) | Run Chromium and a virtual display in a disposable container. Close the display on return from sign-in. |
| [Verifier](../playground/student_portal/records/window.py) | Confirm a BUFS session on the portal before allowing a read. The manual button requests another check. |
| [Research loop](../playground/student_portal/records/research.py) | Show Gemini each approved page with its [permitted controls](portal-access.md), one move at a time. Enforce the approved scope and verify citations. |

The [graduation audit](student-portal.md#reading-a-graduation-audit) was inspected in a signed-in Chrome session. [The offline test](../playground/test_web_handoff.py) uses the same display and reader with two simulated challenges and a fictional two-page graduation report. The complete automated answer still needs comparison with a live BUFS report.
