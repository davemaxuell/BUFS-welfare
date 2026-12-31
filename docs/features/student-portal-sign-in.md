# Sign-in on the server and automatic lookup

Formerly Block 6K. It also carries out Block 6G, the web service.

This page shows how the [student portal](student-portal.md) card gets from a question to a signed-in browser. The browser runs on the server, so the student installs nothing. [With the student's own Chrome](#with-the-students-own-chrome) some of it is different.

[Interactive walkthrough](../archive/architecture.html#timetable) · [Server setup](../how-to/host.md) · [Access and privacy](student-portal-privacy.md) · [The private browser](../architecture/private-browser.md)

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
| Web card, `app/frontend/features/student_portal/student-records.js` | It shows the scope, the sign-in options, the progress, and the cited answer. |
| Display, `app/core/browser/viewer.py` | It gives the picture of the browser only to the tab that owns the current step. It uses [noVNC](https://novnc.com/noVNC/docs/API.html). |
| Container, `app/core/browser/bridge.py` | It starts and ends one container for each student. |
| Browser and screen, `app/features/student_portal/container/live.py` | It runs Chromium on a virtual screen inside the container. It ends the picture when the browser leaves the sign-in page. |
| Verifier, `app/features/student_portal/container/window.py` | It confirms a BUFS session on the portal before anything is read. The button **로그인 확인** asks for another check. |
| Research loop, `app/features/student_portal/research.py` | It shows Gemini each approved page with its [permitted controls](student-portal-access.md), one move at a time. It keeps to the approved scope and checks the citations. |

The student has five minutes to sign in. A session ends after 15 minutes without use and after one hour in all.

## With the student's own Chrome

With `--own-chrome` the server needs no Docker, and the student needs [our Chrome extension](../how-to/sign-in-with-own-chrome.md).

1. After the student has agreed, the extension opens the portal in a new window and goes on to the sign-in page. A student who is signed in already skips this.
2. The server asks every few seconds whether the page has a button to sign out. It hears only yes or no.
3. When the answer is yes, the reader starts, and the chat comes to the front again. The window stays open behind it. It also works when other windows cover it or when it is minimized.
4. If the student closes the window before they have signed in, the card can open it again. If they close it later, or press **Cancel** in the bar of Chrome, the visit ends, and the card says so.

[A window for the student portal](../architecture/private-browser.md#a-window-for-the-student-portal) says which part does what.

## What was tried

The [graduation audit](student-portal-menus.md#reading-a-graduation-audit) was inspected in a signed-in Chrome session. The complete automated answer had not been compared with a live BUFS report when this was written.

`tests/integration/test_web_handoff.py` uses the same display and reader with two simulated challenges and a fictional graduation report of two pages. It needs Docker with the `bufs-portal` image, and Chrome. The container has no network.
