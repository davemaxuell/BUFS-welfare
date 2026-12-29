# Account

A student can read what the app saves about them and delete all of it. The owner can close the service for everybody who has no invitation code. There are no accounts yet.

## At a glance

| | |
| --- | --- |
| Purpose | Decide who may come in, say what is saved, and delete it. |
| Entry points | `GET /privacy` calls `privacy`, `POST /api/invitation` calls `enter` and `DELETE /api/me` calls `forget_me`, all in `app/features/account/routes.py`.<br>`Door` in `app/features/account/invitation.py` stands before every address. |
| Source files | `app/features/account/invitation.py` holds the code, who gave it, and the door.<br>`app/features/account/privacy.py` takes out of the privacy page what is not true on this server.<br>`app/features/account/routes.py` receives the requests.<br>`forget` in `app/main.py` deletes, because only that module knows every feature. |
| Frontend files | `app/frontend/features/account/door.html` and `door.js` are the page that asks for the code.<br>`app/frontend/features/account/privacy.html` and `privacy.js` are the privacy page with its delete button.<br>`app/frontend/features/account/account.css` is for both. |
| Dependencies | `app/core/web_policy.py` for the cookie and the pages. The table is in the database that `app/core/database.py` opens.<br>`app/tools/web_tools/search.py` says whether Naver is in use. |
| Configuration | `BUFS_INVITE_CODE` is the invitation code. `BUFS_CONTACT` is whom a student can ask. See [Settings and limits](../architecture/settings-and-limits.md#names-that-the-app-reads). |
| Tests | `tests/features/account/` and `tests/core/test_database.py`.<br>`tests/e2e/account/` needs Chrome. |
| Extension points | [Save something new about a student](#save-something-new-about-a-student).<br>Accounts will change what `owner` in `app/core/web_policy.py` returns. See [the decision](../decisions/before-accounts.md). |

## The invitation code

Without `BUFS_INVITE_CODE` everybody may come in. With it, a browser must give the code once.

- Everybody gets the same code. It keeps strangers out. It does not say who somebody is, and a student can pass it on.
- It needs at least 8 characters. Capitals do not count, and neither do spaces around it. A shorter code stops the start of the server.
- The server saves a hash of the code that a browser gave. So a new code closes the door for all who came in with the old one.
- After 20 wrong codes within a minute even the right code has to wait. Everybody shares this count, because behind a proxy all requests come from one address. Students who are already in notice nothing.

`Door` shows the page that asks for the code at `/` and at `/t/…`. Any other address answers 401, and it closes a WebSocket with 1008. The files under `/static/` and the addresses in `OPEN` stay open for everybody. These are the privacy page, the address for the code, and the deleting. So a new code locks nobody out of their own data.

## The privacy page

`app/frontend/features/account/privacy.html` holds the text in Korean and in English. The address chooses the language, `/privacy` or `/privacy#en`, and that works without JavaScript too.

Some sentences are true only with certain settings. They stand between `<!--if name-->` and `<!--end name-->`, and the server takes out what is not true.

| Part | Shown if |
| --- | --- |
| `invitation` | The server has an invitation code. |
| `naver` | Both keys for the Naver search are set. |
| `usage-data` | The package browser-use sends usage data. `ANONYMIZED_TELEMETRY=false` stops it. |
| `contact`, `no-contact` | `BUFS_CONTACT` is set, or it is not. |

**The page is a promise.** Change it in the same commit when the code saves something new or sends something to somebody new. Change both languages and the date at the end. A test compares the outline of the two languages, but nobody checks the sentences.

The page cannot know everything. The company that hosts the server and the time that logs and backups are kept are missing. [Host the service](../how-to/host.md#before-you-invite-students) says what the owner must add.

## Deleting everything

The button asks for a second press within 4 seconds.

1. The page sends `DELETE /api/me`.
2. `forget` in `app/main.py` first marks this browser as unknown. From then on `browser` and `owner` answer 401 for its cookie. So nothing is saved afterwards for a question from another tab, or for one that still waits for the page of a notice.
3. It ends the private sign-in, stops a running question, and deletes the chats, the profile and the invitation.
4. The database writes the change into its file at once. The text is then neither in the file nor in [the log beside it](../architecture/data-and-storage.md#deleted-text).
5. The server deletes the cookie. The page removes every saved name that begins with `playground.`, and tells the other open tabs. Each of them does the same, because a slow tab can have saved something a moment later. Then it starts again.

If the server fails, the page says so and keeps what is in the browser. The server then knows the browser again, so the student can press the button once more.

The marks are in memory only. The last 1000 are enough, because a mark has to outlive only the requests that are already on their way.

Three things stay. The amount that the student has cost today stays beside the hash of the cookie, because it also counts for everybody together. What Gemini received cannot be taken back. A backup of `data/` keeps the text until the owner deletes the backup.

## What the log holds

The app writes no question and no answer into the log of the server. The package browser-use would write each task into it, and with the task the question. So `app/research/run.py` lets only the warnings of the package through. The app itself logs the type of an error and not its text, because the text can quote a question.

Two rare lines can still quote a few words. One is a warning of browser-use that repeats what Google answered to a failed request. The other is an error that nobody expected, because the server prints its text.

## Save something new about a student

1. Call `owner(request)` right before saving, after the last `await`. The student can delete everything while the app waits for something.
2. Delete it in `forget` in `app/main.py`.
3. Let the made-up student in `tests/features/account/test_forget_me.py` save it. The test fails as long as a table stays empty.
4. Name it on the privacy page, in both languages.
