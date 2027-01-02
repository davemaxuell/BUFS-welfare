# Account

A student signs in with Google, reads what the app saves about them, and can delete all of it. Without two settings the app has no accounts, and every browser is a student of its own. The login for [developer mode](#developer-mode) is here too.

## At a glance

| | |
| --- | --- |
| Purpose | Know which student is asking, say what is saved, and delete it. |
| Entry points | In `app/features/account/routes.py`:<br>`GET /account/google` calls `to_google` and `GET /account/google/done` calls `from_google`.<br>`DELETE /api/me/sign-in` calls `sign_out`.<br>`GET /privacy` calls `privacy` and `DELETE /api/me` calls `forget_me`.<br>`POST /api/me/developer` and `DELETE /api/me/developer` call `developer_mode`. |
| Source files | `app/features/account/google.py` asks Google who signed in.<br>`app/features/account/accounts.py` saves which browser is signed in to which account.<br>`app/features/account/privacy.py` takes out of the privacy page what is not true on this server.<br>`app/features/account/routes.py` receives the requests.<br>`sign_in` and `forget` in `app/main.py` move and delete what the features have saved, because only that module knows every feature. |
| Frontend files | In `app/frontend/features/account/`:<br>`sign-in.js` and `sign-in.css` are the window with the button of Google. `developer-mode.js` is the switch for developer mode and the window that asks for its login. Both windows are in `app/frontend/index.html`, the second one as a template.<br>`privacy.html`, `privacy.js` and `account.css` are the privacy page with its delete button. |
| Dependencies | `app/core/web_policy.py` for the cookie, for who is asking, and for what the page may load.<br>`app/core/developer.py` compares the login for developer mode and saves who has it on.<br>`httpx` for the one request to Google.<br>`app/tools/web_tools/search.py` says whether Tavily is in use, and `app/tools/web_tools/searxng.py` whether SearXNG is. |
| Configuration | `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` switch the accounts on. [Let students sign in with Google](../how-to/sign-in-with-google.md) has the steps.<br>`BUFS_CONTACT` is whom a student can ask.<br>`BUFS_STAGING_USERNAME` and `BUFS_STAGING_PASSWORD` are the login for developer mode. See [Settings and limits](../architecture/settings-and-limits.md#names-that-the-app-reads). |
| Tests | `tests/features/account/`, `tests/core/test_database.py` and `tests/core/test_developer.py`.<br>`tests/e2e/account/` needs Chrome.<br>`tests/support/google.py` is the made-up Google. |
| Extension points | [Save something new about a student](#save-something-new-about-a-student).<br>`owner` in `app/core/web_policy.py` decides who a student is. See [the decision](../decisions/google-accounts.md). |

## Signing in with Google

Only what belongs to one student needs the sign-in. These are the questions, the chats and their plans, topic watches, the profile and the private cards. The notices, the calendar and the privacy page stay open to everybody.

1. A student sends a question without being signed in. The server answers 401 with `reason` `sign_in`, and nothing has started. The page opens a window with the button of Google.
2. The button leads to `GET /account/google`. The server puts two random values and the page to return to into the cookie `bufs_google`, and sends the browser on to Google. The page keeps the question in the tab.
3. The student signs in at Google. No password reaches the app.
4. Google sends the browser to `GET /account/google/done` with a code that works once. The server compares the first random value, so only a sign-in that began in this browser can end here. It shows Google the code and the secret of the app, and gets the number of the account. The second random value must be in that answer.
5. The server gives the browser a new cookie and saves it with the account. The old cookie is worth nothing any more.
6. The page starts again and sends the question by itself. It does this only if the student had pressed **Send**. Words that were only written come back into the field.

`owner` in `app/core/web_policy.py` returns the account, on every device the same. `browser` returns the device. So the chats are on every device, and a private sign-in stays on the one where it was opened.

| What happens | What the server does |
| --- | --- |
| The first sign-in in a browser that has chats from a time without accounts | The chats, plan progress, topic watches, profile and developer mode move into the account. If the account has a profile already, that one stays and the other one goes. |
| The student signs out | This browser loses its cookie and its open private card. The chats stay in the account. Every open tab starts again. Display settings and saved notices stay in the browser. |
| Another account signs in in the same browser | The private card that is open there ends. A tab that still shows the other student starts again and saves nothing on its way out. |
| A second tab was open and signed out | It starts again too, and the words in its field stay. |
| 90 days have passed | The student signs in again. Nothing is deleted. |
| The student turns back at Google | Nothing. The question is in the field again. |
| The sign-in fails | The window says so, and the log says why. The log never holds a code, a token or a number. |

**How the page knows it.** `marked` in `app/core/web_policy.py` writes `data-account` into the first tag of the page. It is `out` for nobody, and another word for each account. Every page of a signed-in student tells the other tabs its word through the channel `forget`. A tab with another word starts again (`app/frontend/start.js`).

**What is saved.** Google gives each account a number that never changes. The server keeps `google:` and a hash of it. The app asks Google for no name and no email address.

**Inside another app.** Google refuses its sign-in in the browser of an app such as KakaoTalk. The window then says how to open the page in Chrome or Safari. The page recognises such a browser by the name that it sends. This has been tested with those names and not on a phone.

## Developer mode

Developer mode shows the steps of a search, its tokens and its cost. On a server that others can reach, whoever turns it on can also ask without a limit for the day. So it needs the login of the owner. The site itself asks nobody for it.

| Where the app runs | What the switch in the settings does |
| --- | --- |
| On a hosted server with a login | It opens a window for the username and the password. They stand in `BUFS_STAGING_USERNAME` and `BUFS_STAGING_PASSWORD`. |
| On a hosted server without one | There is no switch. |
| On your own computer, without a login | It only changes what the page shows, and the browser remembers it. |

- **What no longer holds.** The [amount for the day](research-reliability.md#the-amount-for-one-day), both for one student and for everybody, the [limits for new roadmaps](roadmap.md#limits) and a [block](chat.md#after-three-refusals). The bar under the chat box is gone, and refused requests do not count.
- **What still holds.** The limits of a single answer, one running question for each student, and the queue.
- **What it costs.** The cost is added up under one name of its own. It takes nothing from the students, and nothing here stops it. Only a [limit for the month](../how-to/host.md#before-you-invite-students) at Google does.
- **Whose it is.** It belongs to the student, like the chats. With accounts it is on at every device of the account, without them in this browser. Other open tabs follow at once.
- **When it ends.** With the switch, after 30 days, and when the student deletes everything. A new username or password ends it for everybody. A restart does not. What the student had used up before counts again then, and so does a block whose time is not over.
- **Wrong logins.** After 30 of them within 10 minutes the server refuses every login for 10 minutes. They count together, because a new browser costs nothing. Whoever has developer mode on keeps it.

`app/core/developer.py` decides, and `app/core/spending.py` and `app/core/misuse.py` ask it. The page learns it from `data-developer` in its first tag. The login protects the limits and not the view. A student can get the trace of their own question from the server without it, because the page needs a part of it while they wait. The window with the login is on the page only while it is open, so every other page has no field for a password. [The decision](../decisions/login-for-developer-mode.md) has the reasons.

## The privacy page

`app/frontend/features/account/privacy.html` holds the text in Korean and in English. The address chooses the language, `/privacy` or `/privacy#en`, and that works without JavaScript too.

The language switch marks the article on screen, including after a link straight to its deletion instructions. The page reads the saved theme before it draws the text. Changing dark mode in Settings also updates open chat and privacy tabs in the same browser.

Some sentences are true only with certain settings. They stand between `<!--if name-->` and `<!--end name-->`, and the server takes out what is not true.

| Part | Shown if |
| --- | --- |
| `deepseek`, `helium-only` | The [public provider](../decisions/deepseek-first.md) is available with `DEEPSEEK_API_KEY`. Without it the page names only Gemini for chat. |
| `web-search` | The key for [Tavily](../decisions/web-search.md) is set. |
| `second-search` | The key for Tavily and the address of [SearXNG](../decisions/searxng.md) are set. It names the search engines behind SearXNG. |
| `usage-data` | The package browser-use sends usage data. It does so only with `ANONYMIZED_TELEMETRY=true`. |
| `contact`, `no-contact` | `BUFS_CONTACT` is set, or it is not. |
| `accounts`, `no-accounts` | The two settings of Google are set, or they are not. |
| `own-chrome`, `container` | Students sign in in their own Chrome, or in a browser that the server makes. |
| `developer-login` | The server has a login for [developer mode](#developer-mode). |
| `can-delete`, `must-sign-in` | The delete button, or the button of Google where a student has to sign in first. |

**The page is a promise.** Change it in the same commit when the code saves something new or sends something to somebody new. Change both languages and the date at the end. A test compares the outline of the two languages, but nobody checks the sentences.

The page cannot know everything. The company that hosts the server and the time that logs and backups are kept are missing. [Host the service](../how-to/host.md#before-you-invite-students) says what the owner must add.

## Deleting everything

The button asks for a second press within 4 seconds.

With accounts the student must be signed in. Otherwise the server could not tell what is theirs, and they would read that everything is gone while it is not.

1. The page sends `DELETE /api/me`.
2. `forget` in `app/main.py` first marks this browser as unknown, and with it every other browser where the account is signed in. From then on `browser` and `owner` answer 401 for their cookies. So nothing is saved afterwards for a question from another tab, or for one that still waits for the page of a notice.
3. It ends the private sign-ins in all these browsers, turns off developer mode, deletes the profile, topic watches and chats, waits for a running question to stop, and signs the account out in all of them.
4. The database writes the change into its file at once. The text is then neither in the file nor in [the log beside it](../architecture/data-and-storage.md#deleted-text).
5. The server deletes the cookie. The page removes every saved name that begins with `playground.`, and tells the other open tabs. Each of them does the same, because a slow tab can have saved something a moment later. Then it starts again.

If the server fails, the page says so and keeps what is in the browser. The server then knows the browser again, so the student can press the button once more.

The marks are in memory only. The last 1000 are enough, because a mark has to outlive only the requests that are already on their way.

Four things stay. The amount that the student has cost today stays beside the hash of the account or of the cookie, because it also counts for everybody together. With it stays what was noted about a [roadmap](roadmap.md#limits) of today. So nobody gets a new amount or a second roadmap by deleting and signing in again. The number of refused requests stays for its 24 hours, or an account could lift [a block](chat.md#after-three-refusals) by deleting everything. Without accounts it does, because the browser gets a new cookie. What Gemini received cannot be taken back. A backup of `data/` keeps the text until the owner deletes the backup. Google also keeps a note that the account was used here. The privacy page says where a student can remove it.

## What the log holds

The app writes no question and no answer into the log of the server. The package browser-use would write each task into it, and with the task the question. So `app/research/run.py` lets only the warnings of the package through. The app itself logs the type of an error and not its text, because the text can quote a question. When a student is [blocked](chat.md#after-three-refusals), the log says so once, with the reason of the last refusal and without the student. The privacy page names this line.

When somebody turns on [developer mode](#developer-mode), the log says so, with the number of students who have it on now and without the student. So the owner notices when the login has gone round. Another line says that too many wrong logins have closed it. The login itself never gets there.

Two rare lines can still quote a few words. One is a warning of browser-use that repeats what Google answered to a failed request. The other is an error that nobody expected, because the server prints its text.

## Save something new about a student

1. Call `owner(request)` right before saving, after the last `await`. The student can delete everything while the app waits for something.
2. Delete it in `forget` in `app/main.py`. Do it with `for_good` from `app/core/database.py`, so that not even a power cut brings it back.
3. Hand it over in `sign_in` in `app/main.py`, so that it moves into the account when a browser signs in for the first time.
4. Let the made-up students in `tests/features/account/test_forget_me.py` and `test_sign_in.py` save it. These tests fail as long as a table stays empty.
5. Name it on the privacy page, in both languages.
