# Settings and limits

This page lists every option, every name that is read from the environment, and the main limits. Nearly every other limit is a constant at the top of the module that uses it.

A limit stands once in the server code, in the file named here. A few have a copy in the page, and those rows name both files. To change one, follow [Change a limit](../how-to/change-a-limit.md).

## Options of the server

`uv run python -m app.main --help` prints them. [`app/main.py`](../../app/main.py) reads them.

| Option | Default | Meaning |
| --- | --- | --- |
| `--port` | `PORT`, or 7861 | The port |
| `--public-origin` | `BUFS_PUBLIC_ORIGIN`, or none | The outside HTTPS address. With it the server listens on every network, else only on this computer. |
| `--open` | Off | Open the page in the browser |
| `--no-scope-check` | Off | Answer questions about anything. For development only. |
| `--portal-demo` | On with `BUFS_PORTAL_DEMO=1` | The private cards show a made-up student |
| `--sample-records` | Off | The portal offers sample rows only. e-Class and the library use fictional students. This takes precedence over `--portal-demo` and needs no sign-in browser. |
| `--own-chrome` | Off | Students sign in [in their own Chrome](../how-to/sign-in-with-own-chrome.md), without Docker. It takes precedence over the made-up students and the sample rows. |
| `--max-seconds` | 210 | Working time for one question. The last 30 seconds are kept for the reply, or half of the time if that is less. |
| `--max-tokens` | None | Input and output of one question |
| `--max-usd` | None | Estimated cost of one question, with the prices in `app/core/ai/model.py` |
| `--daily-usd-per-student` | `BUFS_DAILY_USD_PER_STUDENT`, or 1 with a public origin, else none | Estimated cost of one student in one day in Korea |
| `--daily-usd` | `BUFS_DAILY_USD`, or 5 with a public origin, else none | The same for all students together. 0 stops every new question. |
| `--daily-roadmaps-per-student` | `BUFS_DAILY_ROADMAPS_PER_STUDENT`, or 1 with a public origin, else none | New [roadmaps](../features/roadmap.md) of one student in one day |
| `--daily-usd-roadmaps` | `BUFS_DAILY_USD_ROADMAPS`, or 2.5 with a public origin, else none | Estimated cost of all new roadmaps together in one day. 0 stops every new one. |
| `--workers` | 2 | Questions at the same time. A [roadmap](#roadmaps) does not count here. |
| `--queue-size` | 8 | Questions that may wait. The next one gets 429. |

The limits for tokens and dollars are checked **between model requests**, so one request can go past them. With either limit set, the readers work one after another, and replies take longer. The notice service and the evaluations have limits of their own.

[The amount for one day](../features/research-reliability.md#the-amount-for-one-day) says what a student notices when a daily amount is used up.

## Environment variables

### Names that the app reads

They can stand in the environment or in `.env` in the project folder. The environment decides first.

| Name | Read in | Meaning |
| --- | --- | --- |
| `GOOGLE_API_KEY` or `GEMINI_API_KEY` | `app/core/ai/private_gemini.py` and `app/core/ai/model.py` | Required for Gemini Helium, including intake, final answers, personal work and reviews. |
| `DEEPSEEK_API_KEY` | `app/core/ai/model.py` | Optional. Enables Flash for [public scouts, readers and scheduled notice/calendar jobs](../decisions/deepseek-first.md). Leave blank for Helium only. |
| `BUFS_MENU_PLAN` | `app/config.py` | Optional path to a [prepared menu file](../decisions/deepseek-first.md#portal-menus). Restart after replacing it. |
| `TAVILY_API_KEY` | `app/tools/web_tools/search.py` | Optional. Switches the [search of the wider web](../decisions/web-search.md) on. |
| `SEARXNG_URL` | `app/tools/web_tools/searxng.py` | Optional, together with `TAVILY_API_KEY`. The address of [our own SearXNG server](../how-to/set-up-searxng.md), which searches the wider web when Tavily cannot. |
| `NOTICES_HOME` | `app/features/notices/_state.py` | Another folder for the notices. The default is `data/notices`. |
| `CALENDAR_HOME` | `app/features/academic_calendar/academic.py` | Another folder for the dates. The default is `data/calendar`. |
| `PORT`, `BUFS_PUBLIC_ORIGIN`, `BUFS_PORTAL_DEMO`, `BUFS_DAILY_USD_PER_STUDENT`, `BUFS_DAILY_USD`, `BUFS_DAILY_ROADMAPS_PER_STUDENT`, `BUFS_DAILY_USD_ROADMAPS` | `app/main.py` | See the options above. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | `app/main.py` | Both together switch the accounts on. Students then [sign in with Google](../how-to/sign-in-with-google.md) before they ask. With only one of them the server does not start. |
| `BUFS_CONTACT` | `app/main.py` | Whom a student can ask, as the privacy page shows it. Without it the page says that there is no contact yet. |
| `ANONYMIZED_TELEMETRY` | `app/core/ai/model.py`, `app/features/account/routes.py`, and the package browser-use | `true` lets the package send its usage data to its makers. Without a value the app sets it to `false`. The privacy page names the package only if the data is sent. |
| `BUFS_STAGING_USERNAME`, `BUFS_STAGING_PASSWORD` | `app/main.py`, `app/core/developer.py` | The login for [developer mode](../features/account.md#developer-mode). The username is `tester` if only the password is set. Both must be printable ASCII, and the username has no colon. With a username alone the server does not start. With neither, a hosted server has no developer mode, and your own computer asks nobody. |

`app/core/ai/model.py` loads `.env` when the server starts. `NOTICES_HOME` and `CALENDAR_HOME` are read through `env` in `app/config.py`, because their modules can load earlier.

### Railway

The [Railway startup script](../../infrastructure/docker/railway/start.sh) uses `https://` and `RAILWAY_PUBLIC_DOMAIN` when `BUFS_PUBLIC_ORIGIN` is absent. Railway supplies `PORT`. The script requires a Gemini key, ignores `NOTICES_HOME` and `CALENDAR_HOME` so the files stay on the mounted disk, and starts with `--sample-records --own-chrome --workers 1`. The image sets `ANONYMIZED_TELEMETRY=false`.

### Names that `start.bat` reads

`start.bat` reads two of these names itself. It looks **only at the environment** and never into `.env`.

| Name | What `start.bat` does with it |
| --- | --- |
| `BUFS_PORTAL_DEMO` | With `1` it does not build the images for the private cards. |
| `BUFS_PUBLIC_ORIGIN` | If it is set, the server starts without `--open` and `--no-scope-check`. |

So set `BUFS_PUBLIC_ORIGIN` in the environment when you host with `start.bat`. If it stands only in `.env`, the server is public but starts with `--no-scope-check`, and then it answers questions about anything.

### Names for the Python of the browser agent

The browser agent runs its own Python beside the server. Nobody sets these names by hand.

| Name | Set by | Read in | Meaning |
| --- | --- | --- | --- |
| `PYTHONPATH` | `app/research/run.py`, which keeps what was there | Python | Puts `app/tools/` first, so that the agent finds the readers |
| `BU_MODEL_CODE` | The package browser-use | `app/tools/reader_events.py` | `1` in code that the AI wrote. Only then are reads recorded. |
| `BU_STATE_DIR` | The package browser-use | `app/tools/reader_events.py` | The folder of the record |
| `BU_DOMAINS` | The package browser-use | `app/tools/document_reader/__init__.py` | The sites that the agent may not open |

### Names outside the server

| Name | Where | Meaning |
| --- | --- | --- |
| `BROWSER_USE_AUTO_LOGIN` | The package browser-use reads it. The evaluations set it to `0`. | `0` stops the package from asking for a sign-in to its own service. |
| `LANGUAGE` | `app/core/browser/bridge.py` gives it to a container. | The language of the browser inside |
| `DISPLAY`, `HOME`, `PYTHONDONTWRITEBYTECODE` | The Dockerfiles in `infrastructure/docker/` | The screen, the home folder, and no cached Python files in a container |
| `X11VNC_AVOID_WINDOWS` | `app/features/student_portal/container/hands.py` gives it to the picture server. | A setting of that program |
| `CHROME`, `STREAM_SHOTS`, `PROGRESS_SHOTS`, `INSPECTOR_SHOTS` | Some tests | The path of Chrome, and folders for screenshots |

The package browser-use reads more names of its own, which start with `BROWSER_USE_` or `BU_`. The app sets none of them for the server.

## Questions and chats

| Limit | Value | Owner |
| --- | --- | --- |
| `HOSTED_LIMITS` | $1.00 a day for one student and $5.00 for all, on a server with a public origin. One new roadmap for each student and $2.50 for all roadmaps. | `app/core/spending.py` |
| `UNKNOWN_USD` | A new question or a request for notice labels counts $0.01 at once, and so does a request that is cut off | `app/core/spending.py` |
| `USUAL_USD` | $0.16, the average cost of a question. It stops nothing. [The bar at the chat box](../features/chat.md#what-is-left-today) uses it to turn what is left of a day into a number of questions. | `app/core/spending.py` |
| `OPEN_CARD_TIMES` | An open private card ends at twice the amount | `app/core/spending.py` |
| `REFUSALS`, `DAY` | 3 [refusals](../features/chat.md#after-three-refusals) within 24 hours block new questions for 24 hours. The page has both numbers in its texts, `refused` and `limitMisuse`. | `app/core/misuse.py`, and `app/frontend/components/words.js` |
| No constant | One running question for each student, whatever `--workers` says | `Queue._available` in `app/core/queue.py` |
| `MAX_TASK_CHARS` | 4,000 characters in a question | `app/features/chat/routes.py` |
| `MAX_TITLE_CHARS` | 80 characters in the title of a chat | `app/features/chat/routes.py` |
| `MAX_QUERY_CHARS` | 100 characters in a search of the chats | `app/features/chat/routes.py` |
| `MAX_NOTICES` | 5 notices attached to a question | `app/features/chat/routes.py`, and `MAX_ATTACHED` in `app/frontend/features/chat/send.js` |
| `MAX_SOURCES` | Up to 24 source entries per answer. Every page gets one before another gets its second. | `app/research/evidence/answer_sources.py` |
| `Application` | Up to 12 steps per plan. A longer plan is left out. | `app/research/agents/team.py` |
| `Clarification` | One question with up to three distinct suggested replies, each up to 80 characters. | `app/research/agents/goals.py` |
| `DEFAULT_STEPS`, `STEPS_LIMIT` | 30 steps, at most 100 | `app/research/limits.py`, and `MAX_STEPS` in `app/frontend/features/chat/send.js` |
| `CHATS_SHOWN` | 50 chats in the list, and every pinned one | `app/features/chat/conversations.py` |
| `IMAGE_STORE_BYTES` | 128 MiB of saved pictures. The oldest go first. | `app/features/chat/conversations.py` |
| `SETTLE_SECONDS` | 5 seconds for a stopped run to clean up | `app/features/chat/runs.py` |

## Accounts

These hold only on a server with [accounts](../features/account.md#signing-in-with-google).

| Limit | Value | Owner |
| --- | --- | --- |
| `SIGNED_IN_SECONDS` | 90 days until a student has to sign in again. The privacy page names it too. | `app/features/account/accounts.py`, and `app/frontend/features/account/privacy.html` |
| `LUGGAGE_SECONDS` | 10 minutes to come back from Google. The privacy page names it too. | `app/features/account/routes.py`, and `app/frontend/features/account/privacy.html` |
| `SECONDS` | 10 seconds for an answer of Google | `app/features/account/google.py` |

## Developer mode

These hold only on a server with a login for [developer mode](../features/account.md#developer-mode).

| Limit | Value | Owner |
| --- | --- | --- |
| `DEVELOPER_SECONDS` | 30 days until it ends by itself. The privacy page names it too. | `app/core/developer.py`, and `app/frontend/features/account/privacy.html` |
| `WRONG_LOGINS`, `WRONG_SECONDS` | 30 wrong logins within 10 minutes close the login for 10 minutes. The page names the minutes in `developerTooMany`. | `app/core/developer.py`, and `app/frontend/components/words.js` |

## Research

| Limit | Value | Owner |
| --- | --- | --- |
| `GOAL_TIMEOUT` | 12 seconds for one try to understand the goal | `app/research/agents/goals.py` |
| `AGENTS` | 8 model requests at the same time | `app/research/agents/team.py` |
| `USUAL`, `THOROUGH` | 8 sources between two turns of the lead agent and 5 results that one scout may choose. 16 and 10 in [a thorough search](../features/research.md#a-thorough-search). | `app/research/agents/team.py` |
| `HOPS` | 3 links from a search result onward | `app/research/agents/team.py` |
| `TAVILY_RESTS` | 1 hour until Tavily is asked again, once its free searches of the month are used up. Meanwhile [SearXNG](../decisions/searxng.md) searches the wider web, or nobody does. | `app/research/search/public_search.py` |
| `TRIES_TO_CONNECT` | 5 new tries in about 8 seconds to reach SearXNG, which may still be waking up | `app/tools/web_tools/searxng.py` |
| `SETTLED_GRACE` | 8 seconds for a source that is still being read when all is settled | `app/research/agents/team.py` |
| `LOOK_SECONDS` | 20 seconds for the look at a finished reply | `app/research/agents/team.py` |
| `BROWSER_SECONDS` | 60 seconds. With less time left, no browser agent starts. | `app/research/agents/team.py` |
| `DELIVERY_SECONDS` | 3 seconds to check and save the reply | `app/research/agents/team.py` |
| `MAX_IMAGES` | 6 pictures in an answer | `app/research/evidence/answer_images.py` |
| `OFFICE_SECONDS`, `LEAST_SECONDS` | 15 seconds to choose [whom to ask](../features/research.md#naming-an-office). With less than 4 seconds left, the student gets the link to the guide. | `app/research/agents/office.py` |

## Roadmaps

[Roadmap](../features/roadmap.md) says what these numbers mean for a student.

| Limit | Value | Owner |
| --- | --- | --- |
| `ROADMAP_SECONDS` | 360 seconds, if `--max-seconds` is lower | `app/research/limits.py` |
| `ROADMAPS_WAITING` | 1 roadmap at a time and 4 that wait, beside the queue for questions | `app/features/chat/runs.py` |
| `PLANNING_SECONDS` | 110 of the seconds are kept for the plan, the look at it and one correction | `app/research/agents/roadmap.py` |
| `REPORT_SECONDS`, `DRAFT_SECONDS` | 30 seconds are kept for the report of a team, and one draft of the plan has 60 | `app/research/agents/roadmap.py` |
| `ROUNDS`, `DEPTH` | 3 turns of the agent that leads a team, with 6 sources between two of them | `app/research/agents/roadmap.py` |
| `MOST_NEEDS`, `MOST_OFFERS` | 10 needs of a goal, and 12 offers from each of the two BUFS teams | `app/research/agents/roadmap.py` |
| `PERIODS` | 24 semesters and vacations, which are six years | `app/research/evidence/roadmap_check.py` |
| `SOURCES_EACH`, `STEPS` | 2 sources for an entry, and 12 first steps for My tasks | `app/research/evidence/roadmap_check.py` |

## Reading public pages

These are in `app/tools/public_sites/sources.py`.

| Limit | Value |
| --- | --- |
| `SHARE_CHARS`, `SHARE_TILES` | 20,000 characters and 12 picture tiles for one reader |
| `MAX_SHARES` | 3 readers for one long source |
| `LISTED` | 15 entries of a long list for one reader. If three readers are not enough for that, they share all of them. |
| `OPEN_SECONDS`, `REQUEST_SECONDS`, `FILE_SECONDS` | 25 seconds for a source, 12 for one request, 150 for one long file |
| `HOST_REQUESTS` | 4 requests to one site at the same time |
| `KEEP_ALIVE` | A connection that nobody uses stays open for 30 seconds |
| `MAX_REDIRECTS` | 5 |
| `MAX_PAGE_BYTES`, `MAX_FILE_BYTES` | 5 MB for a page, 20 MB for a file |
| `MAX_FILES`, `MAX_MEMBERS` | 10 attachments of a page, 5 files of a ZIP |
| `MAX_LINKS` | 80 links of a page |

These are in `app/tools/public_sites/downloads.py`, for the [copies that questions share](../decisions/copies-of-public-pages.md).

| Limit | Value |
| --- | --- |
| `KEPT_SECONDS` | A copy is used for 15 minutes |
| `KEPT_BYTES` | 64 MB for all copies together |

These are in `app/tools/public_sites/scholarships.py`, for the list of [scholarships from outside BUFS](../features/research.md#reading-sources).

| Limit | Value |
| --- | --- |
| `KEPT` | After 12 hours the server asks whether there is a newer file. A question asks only if the server has not. |
| `REST` | If that fails, the older file has to do, and the app asks again after one hour. |
| `SHOWN` | 20 scholarships on the page of one name |

These are in `app/tools/public_sites/offices.py`, for the [guide to the offices](../features/research.md#naming-an-office).

| Limit | Value |
| --- | --- |
| `LOOK_EVERY` | Every 30 minutes the server looks whether its guide is from today. If not, it reads the guide again. If that fails, the older one has to do. |
| `AT_ONCE` | 2 requests at the same time, so that the readers of a question find a free place at the site |
| `ABOUT_CHARS`, `TASK_CHARS` | 160 characters for what an office is for, and 200 for one task |

The document reader has [limits of its own](../../app/tools/document_reader/README.md#know-the-limits), and so does the [image reader](../../app/tools/vision_reader/README.md#know-the-limits).

## Notices

| Limit | Value | Owner |
| --- | --- | --- |
| `PLACES` | 10 shown and 15 kept for www.bufs.ac.kr, 5 and 8 for the library | `app/features/notices/_state.py` |
| `LOOKBACK` | A post older than 30 days is never new | `app/features/notices/_state.py` |
| `UNDATED_DAYS` | A notice without a deadline closes after 45 days | `app/features/notices/_state.py`, and `UNDATED` in `app/frontend/features/home/closing-soon.js` |
| `DAILY_BUDGET_USD` | $1.00 a day in Korea for reading and rating new notices. The labels for one student (`_match.py`) count for that student instead. | `app/features/notices/_state.py` |
| `TICK_EVERY` | 10 minutes | `app/features/notices/_keeper.py` |
| `MAX_NOTICE_CHANGES` | 5 previous versions per bookmark, kept in the browser | `app/frontend/features/notices/stored.js` |
| `MAX_WATCHES`, `Topic` | 5 active topics, 240 characters each, for 7, 30 or 90 days | `app/features/notices/watches.py` |
| `INTERVAL` | 600 seconds between topic checks. The first comparison starts when the watch is added. | `app/features/notices/watches.py` |
| `REST` | After a failed check a topic waits 10 minutes. The wait doubles, up to 6 hours. | `app/features/notices/watches.py` |
| `SHARE` | Topic checks stop at half of the student's and of the common daily amount | `app/features/notices/watches.py` |
| `READ_BOARD_EVERY`, `READ_BOARD_MAX` | Each board every 3 hours. After failures the wait doubles, up to 6 hours. | `app/features/notices/_keeper.py` |
| `WATCH_SHOWN_EVERY`, `WATCH_STANDBY_EVERY` | 4 hours for a shown notice, 12 for one that stands by | `app/features/notices/_keeper.py` |
| `MAX_PAGES` | 3 pages of a list in one round | `app/features/notices/_keeper.py` |
| `JUDGES_AT_ONCE` | 4 notices judged at the same time | `app/features/notices/_keeper.py` |
| `SECONDS`, `REMEMBERED` | 40 seconds to match notices with a profile, 500 sets of details kept in memory | `app/features/notices/_match.py` |

## Calendar

| Limit | Value | Owner |
| --- | --- | --- |
| `RUN_SECONDS` | 300 seconds for one update of the academic dates | `app/features/academic_calendar/academic.py` |
| `MAX_REQUESTS`, `MAX_TOOL_CALLS` | 10 model requests and 12 uses of a tool in one update | `app/features/academic_calendar/academic.py` |
| `STALE` | The public holidays are read again after one day | `app/features/academic_calendar/holidays.py` |

## Private cards

| Limit | Value | Owner |
| --- | --- | --- |
| `PENDING_SECONDS` | 180 seconds to begin after a card was opened | `app/core/sessions/connections.py` |
| `SIGN_IN_SECONDS` | 300 seconds to sign in | `app/core/sessions/visit.py` |
| `IDLE_SECONDS`, `MAX_SECONDS` | 15 minutes without use, one hour in all. See below. | `app/core/sessions/connections.py` |
| `MAX_CONNECTIONS` | 128 sessions at the same time | `app/core/sessions/connections.py` |
| `MAX_TURNS`, `MAX_RECORD_TURNS` | 60 questions about a timetable, 200 steps of the other cards | `app/core/sessions/connections.py` |
| `REPLY_SECONDS`, `REPLY_CHARS`, `TEXT_BYTES` | 40 seconds for one reply from the student's own Chrome, about 25 MB for all open replies of a visit, and 4 MB for one page of text | `app/core/browser/own_chrome.py` |
| `MOST_SAID`, `MOST_CHARS` | About 4 million characters in one message from a lent window, and 33 million that may wait for the student's page | `app/core/browser/lent_window.py` |
| `MOST_READERS` | 12 readers for the student portal in lent windows at the same time, with about 140 MB each | `app/features/student_portal/bridge.py` |
| `MAX_BODY` | 64 KiB for one command | `app/core/sessions/api.py` |
| `MAX_ROWS`, `MAX_EVIDENCE` | 80 lines and 12,000 characters of evidence for one portal lookup | `app/features/student_portal/research.py` |
| `Limits`, `FORM_LIMITS` | 30 actions and 170 seconds for a portal lookup, 120 actions for help with a form | `app/features/student_portal/research.py` |
| `LIMITS` | 200 actions and 280 seconds for a look through several portal pages | `app/features/student_portal/overview.py` |
| `QUESTION_SECONDS` | 110 seconds for one question about e-Class | `app/features/eclass/assistant.py` |
| `TURN_SECONDS` | 30 seconds for one request to Gemini from a private card | `app/core/ai/private_gemini.py` |
| `MAX_NOTES` | 24 e-Class notices summed up after the sign-in | `app/features/eclass/assistant.py` |

**The page keeps its own copy of the 15 minutes.** The copies are in `app/frontend/components/sign_in/private-card.js`, `app/frontend/features/student_portal/student-records.js` and `app/frontend/features/timetable/timetable.js`. They are the time that the page counts before the server has told it the real rest. The texts of the e-Class and library cards name 15 minutes too, in `app/frontend/features/eclass/eclass.js` and `app/frontend/features/library/my-library.js`. Change both sides together.

`MAX_SECONDS` has a copy as well. Each Dockerfile of a card ends its container after `3600s`.
