# Student portal · Access and privacy

How the [student portal](student-portal.md) card protects a student's sign-in and records, and what has to happen before real students use it. [Hide personal data](../how-to/hide-personal-data.md) says how to change what is hidden.

[Access list](student-portal-access.md) · [Portal review](student-portal-menus.md) · [The private browser](../architecture/private-browser.md)

## Web service

- **The first question is saved, and nothing else.** `app/features/chat/routes.py` saves the first question in the chat and sends it to Gemini. Students must keep identifiers and passwords out of it. What follows in the card stays in memory only.
- **The student uses the BUFS page through a picture.** `app/core/browser/viewer.py` relays the picture and the student's keys. `app/features/student_portal/routes.py` relays the files that the student attaches or saves. So students have to trust the host and its administrators. The app has no form for a password, no store for one, and records no session.
- **Each student gets one container.** `app/core/browser/bridge.py` starts it and ends it. The browser keeps its profile in memory. The container has no folder of the host, no open port, and no address for debugging. The [Playwright profile](https://playwright.dev/python/docs/docker) lets Chromium keep its own sandbox.
- **Only the student's tab gets the picture.** The server checks the browser cookie, the origin, a secret that only the tab holds, and the current step. There is one line for the picture at a time. A new line from the same tab replaces the old one, so a page that lost its connection can come back.
- **During sign-in the agent gets only the status.** After it, Gemini can get the text of the approved pages that it opens. `app/features/student_portal/container/view.py` first hides the student's name and number, the captions of personal details, and accounts. `app/core/personal_data.py` hides e-mail addresses, phone numbers, and long numbers.
- **The agent cannot send a form.** One press on an approved [Open page](student-portal-access.md) allows one request to that same page. On an application page its presses can only load a list. Only the student saves or sends, by a press in the [window](student-portal-access.md#filling-in-a-form-together). The app reads message boxes and answers every confirmation question that the agent meets with no.
- **A printed document is read as words.** `app/features/student_portal/container/dom/printed.js` reads every sheet or reports that it could not. It sends no pictures.
- **Everything ends by itself.** `app/core/sessions/connections.py` ends a session after 15 minutes without use or one hour in all. The student has five minutes to sign in. **Disconnect** ends the browser at once. It cannot take back what Gemini already got.

With `--own-chrome` these points are different.

- **The sign-in stays in the student's Chrome.** Neither the password nor a cookie reaches the server. The student stays signed in at the portal in this Chrome after the visit, and the card says so.
- **The page is in their own window, and no picture is sent.** Our extension passes on what the reader asks of this window and what the page answers. So the text of a page is in the memory of the server before names and numbers are hidden. Gemini gets the same as with a container.
- **What the student types into a page passes through the memory of the server too.** The reader remembers it until the visit ends, to hide it from Gemini. With a container it stays in there.
- **Files never reach the server.** The student picks and saves them in their own Chrome. The reader only hears the name of a file that they pick, to hide it as well.
- **Nothing locks the reader in.** It is a program beside the server. [The decision](../decisions/lent-chrome-window.md#what-it-costs) says what that means.

## Institutional integration

The [BUFS student guide](https://oiaglobal.bufs.ac.kr/it) explains portal use. A university-supported connection and test environment have yet to be confirmed.

The app uses no BUFS API. The sign-in check establishes continuity of the portal session. Independent student identity verification is pending.

If BUFS supports OAuth, use [authorization code with PKCE](https://www.rfc-editor.org/rfc/rfc9700.html#section-2.1.1). An [ordinary portal tab](https://developer.mozilla.org/en-US/docs/Web/Security/Same-origin_policy) cannot grant access by itself.

## What to borrow

| Reference | BUFS decision |
| --- | --- |
| [Hermes implementation](https://github.com/NousResearch/hermes-agent/blob/197b4c50b93cb8ddf4a3eec5d2963b7c074328bd/tools/browser_vault_tool.py#L456-L491) and [vault guide](https://github.com/NousResearch/hermes-agent/blob/197b4c50b93cb8ddf4a3eec5d2963b7c074328bd/apps/docs/content/en/user-guide/features/credential-vault.md#L135-L144) | Adopt exact origin checks. Hermes exposes login identifiers as metadata. Keep ours private. |
| [OpenAI secure sign-in](https://help.openai.com/en/articles/20001280-using-cloud-browser-in-chatgpt) | Protect both fields from the model. Limit reuse to the active session. |
| [MCP URL elicitation](https://modelcontextprotocol.io/specification/2025-11-25/client/elicitation) | Use an external sign-in with explicit consent. Keep credentials outside chat. |

## Before a student trial with real records

- With an authorized student, compare the selected report, the visible rows, and the answer with the live portal. Verify the account and the allowed read scope independently before any multi-user rollout.
- Isolate the public Python worker from the reader and its session. Test a malicious page requesting records, two students on one device, wrong destinations, repeated callbacks and disconnect during lookup. Enforce [expiry on the server](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html#session-expiration).
- Put unique fake values in both login fields and unapproved rows. Check Gemini requests for those values. Check all personal data against SQLite, browser storage, [logs](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html#data-to-exclude), history, traces and image previews for leaks.

## Tests

`tests/features/student_portal/test_portal_view.py` checks what is hidden. It needs neither Chrome nor Docker. `tests/integration/test_portal_container.py` checks the real container and needs both. All students and records in the tests are fictional.
