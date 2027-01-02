# Server addresses

All addresses are listed in [`app/main.py`](../../app/main.py). The tables name the file that answers each one. The page is the only client, so there is no promise that they stay the same.

## Rules for every address

- The first visit to `/` or `/t/{message_id}` sets the cookie `bufs_browser`. Addresses that read or change something of one student need it. Without it they answer 401. On a server with [accounts](../features/account.md#signing-in-with-google) they also need the sign-in with Google. Without that they answer 401 with `reason` `sign_in`. `GET /api/notices` and `GET /api/calendar` are the same for everyone and need no cookie.
- A request that changes something must have the content type `application/json`, else it gets 415. On a server with a public origin it must also come from the site itself, else it gets 403. `POST /api/portal` checks the origin on every server.
- An unknown address, and a question or run of another student, gets 404. Deleting is the exception. It answers 204 also when there was nothing to delete.
- An error answer has a `message`. The private cards use `error` with a short code, except for the missing cookie.
- A WebSocket is closed with code 1008 when the cookie is missing or the origin is wrong.
- The browser never stores an answer that holds data (`Cache-Control: no-store`).

## Pages and files

| Address | What it gives | File |
| --- | --- | --- |
| `GET /healthz` | Plain text `ok` after startup. It sets no cookie. A hosted server also accepts the host `healthcheck.railway.app` for this one request. | `app/core/web_policy.py` |
| `GET /` | The page. For a [blocked](../features/chat.md#after-three-refusals) student `data-blocked-until` in its first tag says when the block ends. On a server with an amount for the day `data-daily-limit` there holds the same as `left` of `GET /api/daily-limit`. On a server with a login for [developer mode](../features/account.md#developer-mode) `data-developer` says whether it is `on` or `off` for this student. | `app/core/web_policy.py` |
| `GET /t/{message_id}` | The same page. It opens the chat of that question. | `app/core/web_policy.py` |
| `GET /privacy` | What is saved and who receives it, in both languages. It needs no cookie and sets none. | `app/features/account/routes.py` |
| `GET /static/…` | The files of `app/frontend/`. With `?v=` and the right [fingerprint](frontend.md#how-files-are-cached) the browser keeps the file | `app/core/web_policy.py` |
| `GET /account/google?back=…` | Sends the browser on to the sign-in of Google. `back` is `/`, `/t/{message_id}`, `/privacy#ko-delete` or `/privacy#en-delete`. Everything else counts as `/`. | `app/features/account/routes.py` |
| `GET /account/google/done` | Google sends the browser here. The student is signed in and gets a new cookie. The answer leads to `back`, with `#sign-in-failed` at its end if it did not work. | `app/features/account/routes.py` |

On a server without accounts the last two answer 404.

## Questions

These are in [`app/features/chat/routes.py`](../../app/features/chat/routes.py).

| Address | What it does |
| --- | --- |
| `POST /api/messages` | Ask a question |
| `GET /api/messages/{message_id}` | The whole conversation, with the goal, the saved progress, and the result of each turn. `blocked_until` is the end of a block for `misuse`, or null. |
| `GET /api/runs/{run_id}/events?after=0` | Stream the progress as `application/x-ndjson`, one JSON object on each line. The last line is the result. To continue, pass the number of the last step. |
| `POST /api/runs/{run_id}/stop` | Stop the search. The body is not read, but the content type must be JSON. It answers 204. |
| `GET /api/runs/{run_id}/research` | The goal, notes, searches, reads, evidence, open leads, and usage |
| `GET /api/runs/{run_id}/images/{slot}` | One picture of the answer as JPEG. `?size=preview` gives the small one. |
| `GET /api/daily-limit` | `left`, [what this student can still ask today](../features/chat.md#what-is-left-today), or null on a server without an amount. `whose` names the amount that ends first, `student` or `everyone`. `share` is what is left of a whole day, from 1 down to 0. `questions` is about how many questions that is, and 0 only when nothing new can start. `ends_in` counts the seconds until midnight in Korea. |

### `POST /api/messages`

| Field | Meaning |
| --- | --- |
| `message_id` | A new UUID, version 4. Sending the same one again returns the same run. |
| `task` | The question, up to 4,000 characters |
| `parent_id` | The latest message of the chat, for a follow-up. Leave it out for a new chat. |
| `notice_keys` | Up to 5 notices to attach, also saved ones that left the panel |
| `retry_of` | Ask the latest answer again. It has the same value as `parent_id`. The server repeats the question and the notices, so `task` and `notice_keys` can be left out. |
| `max_steps` | 1 to 100. The default is 30. |
| `from_card` | Optional boolean. A private card sends `true` with a question that the server has worded. A refusal of it does not count toward [a block](../features/chat.md#after-three-refusals). |
| `thorough` | Optional boolean. `true` asks for [a thorough search](../features/research.md#a-thorough-search). It holds for this message only, also when an answer is asked again. |

The language of the page travels in `Accept-Language`. The answer holds the three IDs and the address of the question.

| Status | Meaning |
| --- | --- |
| 201 | Accepted |
| 200 | This message was accepted before. The IDs are the first ones. |
| 400 | Something in the request is wrong. With `reason` `gone`, `notice_keys` names every attached notice that was removed from its site. |
| 409 | The same `message_id` with another content, a parent that is not the latest message, or a turn to repeat that is still running |
| 429 | The queue is full. `Retry-After` is 5 seconds. With `limit`, it is something else. The amount of the day is used up for this `student` or for `everyone`, or the student is blocked for `misuse`. Then `until` is the end of the block, in seconds since 1970. For a new [roadmap](../features/roadmap.md#limits) it can also be `large_student` or `large_everyone`. |
| 503 | With `reason` `unreachable`, the site of an attached notice did not answer. |

A question can wait in the queue until the amount of the day is used up or the student is blocked. It then ends as `error` with the same `limit` and `until`, and nobody was asked.

The result of a refusal for misuse has `refusals`, from 1 to 3. That is how many count now. With 1 or 2 it also has `count_ends_at`, the end of this count, so a chat of another day is no warning for today. With 3 it has `until`, the end of the block. Whoever reads such a result, in the stream or with the chat, has got the warning, and only then can the next refusal count.

A result keeps `queue_seconds` apart from the active `seconds`. A run that met a limit can return `completion: partial` with a `limit_reason`. With `usage_incomplete`, the totals hold only the usage that was reported. `model_usage`, when present, groups request counts, tokens and estimated `cost_usd` by job and price band.

A checked answer may include `sources`. Each gives a public URL, title, location, kind and excerpt. The excerpt is empty for an image or when the wording could not be verified. An optional `application` has a title and ordered steps. Each has an action and a zero-based index into `sources`. A verified deadline adds `due` and sometimes `time`, in Korean time.

A [roadmap](../features/roadmap.md) adds `roadmap`, and `answer` holds the same as text. Its `periods` are semesters and vacations with their `items`. An item names its `lane`, its `sources` as indexes into `sources`, and the `needs` that it covers, counted from 1. `due` is a day that a source names, and `usual` is the month and the day of an earlier year. Its `application` holds the first steps, and a step without a source has no `source`.

When intake pauses for a detail, the result has `completion: clarify`. The question is in `answer`. The optional `clarification` object has a list of editable replies in `choices`. Send a normal follow-up to reply or use `retry_of` to proceed without the detail.

## Chats

These are in [`app/features/chat/routes.py`](../../app/features/chat/routes.py) too.

| Address | What it does |
| --- | --- |
| `GET /api/conversations` | The chats of this student: every pinned one, newest pin first, then the 50 that changed last |
| `GET /api/plans` | This student's tracked applications, each with `message_id`, `run_id`, `application` and zero-based checked steps in `done`. A dated step includes `source_url`. It may carry `revised`, `unconfirmed` or a `proposal` with `due`, `time` and `version`. |
| `PATCH /api/plans/{run_id}` | Send `{"tracking": true}` to start or false to clear progress and dates. Send `{"step": 0, "done": true}` to set one tick or `{"step": 0, "accept": "…"}` with the proposal's version to accept a date. Returns the updated list. A stale proposal gives 409. An unavailable plan or step gives 404. |
| `GET /api/conversations?q=…` | Up to 50 chats with this text in their title or in a question. The text can have up to 100 characters. |
| `PATCH /api/conversations/{conversation_id}` | Change `title` (1 to 80 characters, or `null` for the first question) or `pinned`. It answers with the chat. |
| `DELETE /api/conversations/{conversation_id}` | Delete one chat and stop its search. It answers 204, also when there was none. |
| `DELETE /api/conversations` | Do that for every chat of this student |

## Notices, calendar, and profile

| Address | What it gives | File |
| --- | --- | --- |
| `GET /api/notices` | `items`, the notices on the panel, and `standby`, the notices that the server still checks. `checked_at` and `checking` tell the state of the last look. | `app/features/notices/routes.py` |
| `GET /api/notices/mine` | `labels`, which open notices fit the saved profile and why. New ones cost a **paid** request, as long as the amount of the day lasts. | `app/features/notices/routes.py` |
| `GET /api/notices/watches` | This student's active topics, end dates, status and open matches with their key, version and unread flag | `app/features/notices/routes.py` |
| `POST /api/notices/watches` | Start a watch with `topic` and `days` (7, 30 or 90). Returns the list. A repeat or a sixth topic gives 409. Background checks can cost money. | `app/features/notices/routes.py` |
| `PATCH /api/notices/watches/{watch_id}` | Mark only the listed `versions` as read. Returns the list. | `app/features/notices/routes.py` |
| `DELETE /api/notices/watches/{watch_id}` | Stop and delete the watch and return the remaining list | `app/features/notices/routes.py` |
| `GET /api/calendar` | `years` with the academic dates, `holidays` and `checked_at` | `app/features/academic_calendar/routes.py` |
| `GET /api/profile` | The saved profile | `app/features/profile/routes.py` |
| `PATCH /api/profile` | Change only the named fields. A wrong value gets 400. | `app/features/profile/routes.py` |

## The student as a whole

These are in [`app/features/account/routes.py`](../../app/features/account/routes.py).

| Address | What it does |
| --- | --- |
| `DELETE /api/me` | Delete everything that is saved about this student, end the private sign-in, and delete the cookie. It answers 204, also when nothing was saved. With accounts it also signs the student out on every device, and it answers 401 with `reason` `sign_in` to a browser that is not signed in. From the first moment every other address treats the old cookies like none, also for a request that is already on its way. |
| `DELETE /api/me/sign-in` | Sign out in this browser, end its private sign-in, and delete the cookie. It answers 204, also when nobody was signed in. |
| `POST /api/me/developer` | Turn on [developer mode](../features/account.md#developer-mode) for this student with the `username` and the `password` of the owner. A wrong login gets 403 and never says which of the two was wrong. After too many wrong ones everybody gets 429 with `Retry-After`. A server without a login answers 404. |
| `DELETE /api/me/developer` | Turn it off. |

Both addresses for developer mode answer with what changes on the page. `on` says whether it is on, `left` is the same as in `GET /api/daily-limit`, and `blocked_until` is the end of a block, or null.

## Private cards

| Address | What it does | File |
| --- | --- | --- |
| `POST /api/portal` | Every command of every card | `app/core/sessions/api.py` |
| `GET /portal/sign-in` | The small page that shows the sign-in window | `app/core/browser/viewer.py` |
| WebSocket `/api/portal/display` | The picture of the browser in the container, and the student's keys and clicks | `app/core/browser/viewer.py` |
| WebSocket `/api/portal/own-chrome` | With `--own-chrome`, what the server and the extension say to each other. For e-Class and the library these are addresses and replies, for the student portal the words of its reader. The first message holds the `proof`, and `seen` with the number of the last message that has arrived. | `app/core/browser/own_chrome.py`, `app/core/browser/lent_window.py` |
| WebSocket `/api/portal/files` | Files between the student and an open portal form | `app/features/student_portal/routes.py` |

The name `portal` in these addresses is older than the other cards. All cards use them.

The field `op` of `POST /api/portal` names the command.

| `op` | Card | Meaning |
| --- | --- | --- |
| `status`, `progress`, `disconnect` | All | Look at the session, look at the current phase, end the session |
| `check_login` | All with a sign-in | Look again whether the sign-in worked |
| `start`, `confirm`, `ask` | Timetable | Open it, save what was typed in, ask about it |
| `start_records`, `records` | Student portal | Open the card, take one step |
| `start_eclass`, `eclass`, `eclass_notes` | e-Class | Open the card, take one step, wait for the summaries of the notices |
| `start_library`, `library` | Library | Open the card, take one step |

Opening a card returns a `proof`. The page sends it back in the header `X-Bufs-Session` with every later command, so another tab cannot take over the session. `confirm` gives a new `proof`.

A step has a `message_id`. Sending the same step again returns the same answer. For the cards with a sign-in this holds only for the latest step, and an older one gets 409.

Opening a card, `status` and `confirm` answer with `status`, `source` and `expires_in`, the seconds until the session ends. `last` says whether its full hour is over then. A step answers with `conversation_id`, `message_id`, `run_id`, `result` and `expires_in`. `result` holds what the card shows.

| Status | `error` | Meaning |
| --- | --- | --- |
| 400 | `input` | The command has the wrong form. |
| 401 | `expired` | There is no such session any more, or the `proof` is wrong. A session ends by time, by its number of turns, or because the student closed it. |
| 401 | `unconfirmed`, `signed_out`, `restricted`, `unfinished` | The sign-in ended. `app/core/sessions/failures.py` lists the codes. |
| 403 | `origin` | The request did not come from the page. |
| 409 | `conflict` | The step does not fit the state of the card. |
| 413 | `size` | The body is larger than 64 KiB. |
| 415 | `format` | The body is not JSON. |
| 429 | `busy` | The server has no free place for another session, or another command of this session is still running. |
| 429 | `limit` | A new question, but nothing new can be asked. `limit` says why, with the same words and the same `until` as [a question in the chat](#post-apimessages). The session goes on. |
| 503 | `browser_error` | The browser in the container failed. |
| 503 | `unavailable` | A step failed for another reason. The answer does not say which. |

A container that cannot start is not an error of the address. The answer is 200, the card stays at the consent, and `issue` is `browser`. [The private browser](private-browser.md) explains the sessions.
