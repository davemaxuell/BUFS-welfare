# Student portal · Access and privacy

[Block 6](block-6.md) · [Student portal](https://m.bufs.ac.kr/Default.aspx) · [Portal review](student-portal.md)

## Web service

- The [chat server](../playground/server.py) saves the first question in the public conversation and sends it to Gemini. Keep identifiers and credentials out of chat.
- The student controls the BUFS page through a [private display](../playground/student_portal/records/viewer.py). The server relays its binary stream, including input, and the files that the student attaches or saves. Trust in the host and its administrators is required. The app has no credential form, vault or session recording.
- [Each container](../playground/student_portal/records/Dockerfile) runs one browser with a temporary profile in memory. It has no host mounts, published display ports or public debugging URL. The [Playwright profile](https://playwright.dev/python/docs/docker) supports Chromium sandboxing.
- The display checks the browser cookie, origin, tab secret and active step. A second viewer is rejected. The [agent](block-6i.md) gets only status during sign-in. After confirmation Gemini can receive the text of the approved pages it opens, with [identity and contact details hidden](../playground/student_portal/records/view.py).
- One press on an approved [Open page](portal-access.md) allows one request to that same page. On an application page the agent's presses can only load a list. Only the student can save or send, by a press in the [window](portal-access.md#filling-in-a-form-together). Message boxes are read, and every confirmation question that the agent meets is answered no. The [print reader](../playground/student_portal/records/dom/printed.js) reads the words of every sheet or reports that it could not. It sends no images.
- [Private state](../playground/student_portal/sessions.py) expires after 15 minutes idle or one hour total. Sign-in has a five-minute deadline. Disconnect ends the browser session and cannot retract earlier model requests.

## Institutional integration

The [BUFS student guide](https://oiaglobal.bufs.ac.kr/it) explains portal use. A university-supported connection and test environment have yet to be confirmed.

The web service uses no BUFS API. The sign-in check establishes continuity of the portal session. Independent student identity verification is pending.

If BUFS supports OAuth, use [authorization code with PKCE](https://www.rfc-editor.org/rfc/rfc9700.html#section-2.1.1). An [ordinary portal tab](https://developer.mozilla.org/en-US/docs/Web/Security/Same-origin_policy) cannot grant access by itself.

## What to borrow

| Reference | BUFS decision |
| --- | --- |
| [Hermes implementation](https://github.com/NousResearch/hermes-agent/blob/197b4c50b93cb8ddf4a3eec5d2963b7c074328bd/tools/browser_vault_tool.py#L456-L491) and [vault guide](https://github.com/NousResearch/hermes-agent/blob/197b4c50b93cb8ddf4a3eec5d2963b7c074328bd/apps/docs/content/en/user-guide/features/credential-vault.md#L135-L144) | Adopt exact origin checks. Hermes exposes login identifiers as metadata. Keep ours private. |
| [OpenAI secure sign-in](https://help.openai.com/en/articles/20001280-using-cloud-browser-in-chatgpt) | Protect both fields from the model. Limit reuse to the active session. |
| [MCP URL elicitation](https://modelcontextprotocol.io/specification/2025-11-25/client/elicitation) | Use an external sign-in with explicit consent. Keep credentials outside chat. |

## Before a student trial with real records

- Compare an authorized student's selected report, visible rows and answer against the live portal. Verify the account and the allowed read scope independently before any multi-user rollout.
- Isolate the public Python worker from the reader and its session. Test a malicious page requesting records, two students on one device, wrong destinations, repeated callbacks and disconnect during lookup. Enforce [expiry on the server](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html#session-expiration).
- Put unique fake values in both login fields and unapproved rows. Check Gemini requests for those values. Check all personal data against SQLite, browser storage, [logs](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html#data-to-exclude), history, traces and image previews for leaks.
