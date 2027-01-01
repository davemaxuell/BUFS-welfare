# A request and its answer

This page follows a public question from the click to the drawn answer, and then a command of a private card. [Server addresses](http-api.md) has the fields and the answers of every address.

## What every request passes first

| Check | Where | For which requests | Refused with |
| --- | --- | --- | --- |
| The host name is the own one | `TrustedHostMiddleware`, set in `app/main.py` | All | 400, plain text |
| The address and the method exist | The list of routes in `app/main.py` | All | 404 or 405 |
| The request comes from this site | `require_json` in `app/core/web_policy.py` | Every `POST`, `PATCH` and `DELETE` of the chat and the profile, on a hosted server | 403 |
| The body is JSON | `require_json` | The same requests, on every server | 415 |
| The browser is known | `browser` and `owner` in `app/core/web_policy.py` | Every address with data of one student | 401 |
| The student is signed in | `owner` | The same addresses, on a server with accounts | 401 with `reason` `sign_in` |
| The content has the right form | The function of the address | Requests with a body | 400 |

The order of the last three checks differs between the addresses. The private cards have stricter checks of their own. See [A private command](#a-private-command).

**The cookie.** The first visit to `/` sets `bufs_browser`, a random value that lasts a year. JavaScript cannot read it, and on a hosted server it travels only over HTTPS. `browser` turns it into a hash. The database stores the hash and never the cookie. A private session belongs to this browser. Chats and the profile belong to the student, and `owner` names them. On a server with [accounts](../features/account.md#signing-in-with-google) this is the Google account that is signed in in this browser. Without accounts it is the same hash. After a student has [deleted everything](../features/account.md#deleting-everything), their old cookie counts as none. These addresses need no cookie: `/`, `/t/{message_id}`, `/static/…`, `/privacy`, `/account/google`, `/account/google/done`, `/portal/sign-in`, `/api/notices` and `/api/calendar`. `DELETE /api/me` takes a request without one too, because then there is nothing to delete. With accounts it asks for the sign-in instead.

**The content policy.** `index` in `app/core/web_policy.py` sends the page with `PAGE_POLICY`. With it the page loads scripts, styles, pictures and data only from this server, and no other site can show the page in a frame. The small page of the sign-in window has its own policy in `app/core/browser/viewer.py`.

**The browser's cache.** An answer with data carries `no-store`. The page names each static file with a fingerprint of what it holds. The browser keeps such a file and does not ask again, and a plain reload shows an update. [How files are cached](frontend.md#how-files-are-cached) has the details.

## A public question

```mermaid
sequenceDiagram
  participant P as Page, chat/send.js
  participant R as chat/routes.py
  participant Q as Runs, chat/runs.py
  participant C as Conversations
  participant D as drive, research/run.py
  P->>R: POST /api/messages
  P->>P: showSent() draws the question and the wait card
  R->>R: submit() checks it and looks up attached notices
  R->>Q: Runs.submit()
  Q->>C: submit() asks Queue.admit() and saves the turn
  Q->>Q: Queue.put() starts or queues _execute()
  R-->>P: 201 with message_id, run_id and url
  P->>R: GET /api/messages/{message_id}
  R-->>P: snapshot(), the whole conversation
  P->>R: GET /api/runs/{run_id}/events?after=0
  Q->>C: start() when a place is free
  Q->>D: drive(question, max_steps, on_step)
  loop While the research works
    D-->>Q: on_step(update)
    Q->>C: save the update
    Q-->>P: events(), one line of JSON
  end
  D-->>Q: the result
  Q->>C: finish()
  Q-->>P: the last line, type done
  P->>P: render(), paintTurns(), buildCard()
```

1. `send` in `app/frontend/features/chat/send.js` makes a new `message_id` and keeps the whole message in the tab's session storage until the server has accepted it. `showSent` puts the question into the chat at the same moment. If the server refuses it or does not answer, the question leaves the chat and the words are back in the box.
2. `submit` in `app/features/chat/routes.py` reads the question. For each attached notice it opens the notice's page, so this can take a moment.
3. `Conversations.submit` saves the turn. In the same database transaction it asks whether the student may ask something new today, and the queue for a place. A [block](../features/chat.md#after-three-refusals) and the amount of the day can forbid it. A [roadmap](../features/roadmap.md#limits) has a second queue and limits of its own. A question that is refused leaves nothing behind.
4. The page takes the address `/t/{message_id}` without a load, gets the conversation and calls `follow`, which opens the stream.
5. `Runs._execute` waits for a free place, makes a `Question` from the saved conversation and calls `drive`. [The research](research-workflow.md) explains what happens there.
6. `app/frontend/features/chat/turns.js` draws the answer as a card. `AnswerView` in `app/frontend/features/chat/answer-view.js` turns the Markdown into elements of the page. If the result has an `offer`, `window.Portal.mount` adds a private card or a button for one below the answer.

A run belongs to the server and not to the request. It goes on when the student closes the page.

### The stream of events

`GET /api/runs/{run_id}/events?after=N` answers with one JSON object on each line. The type is `application/x-ndjson`.

```json
{"type": "queued", "started_at": null, "queue_position": 1}
{"type": "running", "started_at": 1798502400.0}
{"type": "usage", "steps": 0, "max_steps": 30, "tokens": {"input": 0, "cache_read": 0, "output": 0}}
{"type": "goal", "goal": {"objective": "…", "checks": ["…"]}}
{"type": "step", "seq": 1, "text": "Search BUFS: 장학금 (10 results)"}
{"type": "done", "status": "completed", "completion": "complete", "answer": "…"}
```

- The `usage` line is shortened here. `RunMeter.snapshot` in `app/research/limits.py` has all its fields.
- `after` is the number of the last step that the page has. The server sends the later steps only. It sends the status, the usage and the goal again on each connection.
- The last line is the result. Its type is `done`, `error`, `stopped`, `superseded` or `interrupted`. Then the stream ends.
- The answer arrives whole in the last line. The page only lets it appear bit by bit.
- Notes, searches and reads are not in the stream. `app/frontend/features/chat/wait-progress.js` and `app/frontend/features/research/trace.js` read them from `GET /api/runs/{run_id}/research`.

### When the page loses the connection

- **During the stream.** `follow` shows that it reconnects and tries again after half a second. The wait doubles up to 5 seconds. It sends the number of steps it has, so nothing comes twice. After a 401 or a 404 it stops trying.
- **After a reload, or back in the chat.** The page gets the conversation again and follows the run if it still works. [Another chat](frontend.md#another-chat-without-a-load) opens without a load.
- **Before the server confirmed a question.** Sending the same `message_id` again returns the first run with status 200, so a question never costs twice. After a reload `restore` first asks whether the server has the message. If not, it puts the words back into the composer and leaves the sending to the student.

### Stop, ask again, follow up

| What the student does | Request | What happens |
| --- | --- | --- |
| **Stop** | `POST /api/runs/{run_id}/stop` with `{}` | `Runs.stop` saves the result `stopped` and then cancels the run. A result that comes later cannot replace it. Before the server has confirmed the question there is no `run_id`. The page then remembers the wish and stops the run as soon as it has one. |
| Ask the latest question again | `POST /api/messages` with `retry_of` | The server takes the question and the notices from the saved turn. The research is told that the earlier answer did not help. |
| Send a follow-up | `POST /api/messages` with `parent_id` | It starts a new run with the earlier turns. If the earlier run still works, it ends as `superseded`. |
| Delete a chat | `DELETE /api/conversations/{conversation_id}` | The saved rows go first, then the run is cancelled. The request waits up to 5 seconds for the run to clean up. |

One browser has at most one running question, and beside it one roadmap. `Queue._available` in `app/core/queue.py` holds this rule for each of the two queues. A follow-up in the same queue starts only after the replaced run has cleaned up. [What later questions may know](../features/chat.md#what-later-questions-may-know) says which earlier turns the research sees.

## A private command

Everything that a private card does goes through `POST /api/portal`. It never uses the queue, and it saves nothing in the chats. The student portal card reads three things that are saved: the student's earlier questions in this chat, a public answer that it continues, and the profile.

```mermaid
sequenceDiagram
  participant P as Page, my-library.js
  participant A as core/sessions/api.py
  participant S as Sessions
  participant F as Library, library/flow.py
  participant X as Container
  P->>A: op start_library
  A->>S: open_card() starts a session
  A-->>P: proof and step
  P->>A: op library, action connect
  A->>S: turn() calls Sessions.execute()
  S->>F: advance()
  F->>X: LiveLibrary.open(), docker run
  A-->>P: stage waiting
  P->>X: WebSocket /api/portal/display
  P->>A: op library, action resume
  Note over P,X: The student signs in. The page asks for op progress meanwhile.
  F->>X: verify(), until the site confirms the sign-in
  F->>X: shelf()
  A-->>P: stage ready, with the loans
  P->>A: op disconnect
  S->>X: close
```

`private_chat` in `app/core/sessions/api.py` checks each request in this order: the cookie, the origin, the content type, the form of the session header, the size of the body, and then the command. It checks the origin on every server, not only on a hosted one. A body may have 64 KiB.

### The table `COMMANDS`

Each command is a Pydantic class with an `op`. Each `commands.py` has a table from the class to its function, and `app/main.py` joins the tables.

| Table in | `op` |
| --- | --- |
| `app/core/sessions/api.py` | `status`, `progress`, `disconnect`, `check_login` |
| `app/features/timetable/commands.py` | `start`, `confirm`, `ask` |
| `app/features/student_portal/commands.py` | `start_records`, `records` |
| `app/features/eclass/commands.py` | `start_eclass`, `eclass`, `eclass_notes` |
| `app/features/library/commands.py` | `start_library`, `library` |

An unknown `op`, an unknown field or a value of the wrong type gives 400.

### The session

- `Sessions` keeps one session for each browser, in memory only. A new one replaces the old one. A restart ends all of them.
- Opening a card returns a `proof`. The page keeps it in memory and sends it in the header `X-Bufs-Session`. The cookie alone is not enough, so another tab cannot go on with the session.
- Each step has the ID of the view that the student sees. The card refuses a step that belongs to an older view.
- Each step has a `message_id`. The same step sent again waits for the first one or gets its answer. A step that worked never runs twice.
- One session runs one step at a time.
- `progress` tells the phase of the running step and does not extend the session. `check_login` only wakes the waiting step, and the university's site alone confirms a sign-in.

[Settings and limits](settings-and-limits.md#private-cards) has the time limits.

### The picture of the sign-in page

1. The card shows `/portal/sign-in` in a frame. The frame tells the page that it is ready, and the page hands it the `proof` and the step.
2. `app/core/browser/display/viewer.js` opens the WebSocket `/api/portal/display`. The first message holds the `proof` and the step, and it must come within 6 seconds. They never stand in the address.
3. `connect` in `app/core/browser/viewer.py` checks the cookie, the origin, the `proof`, the step and whether the student may see the browser now.
4. `Container.display` in `app/core/browser/bridge.py` reaches the screen inside the container with `docker exec`. The server passes the bytes on in both directions and does not look into them.
5. The line closes when the sign-in is confirmed, when the step changes, or when the time is over. If the page comes back on a new line, the new one replaces the old one.

The WebSocket `/api/portal/files` uses the same `connect` for files of an open portal form. It is in `app/features/student_portal/routes.py`.

## The forms of errors

There are two forms. Public addresses answer with a sentence. Private commands answer with a short code, so that nothing of the student's input comes back.

```json
{"message": "The search queue is full. Please try again shortly."}
{"error": "busy"}
```

| What happened | A public address | `POST /api/portal` |
| --- | --- | --- |
| Wrong host name | 400, plain text `Invalid host header` | The same |
| No cookie | 401 `message` | 401 `message` |
| Not signed in, on a server with accounts | 401 with `message` and `reason` `sign_in` | The same |
| No session, or the session is over | Does not occur | 401 `expired`, or the reason why the sign-in ended |
| From another site | 403 `message`, on a hosted server | 403 `origin` |
| Unknown address, or something of another student | 404 `message` | Does not occur |
| It does not fit the present state | 409 `message` | 409 `conflict` |
| Wrong form | 400 `message` | 400 `input` |
| Not JSON | 415 `message` | 415 `format` |
| Too big | 400 `message` for a question over 4,000 characters | 413 `size` for a body over 64 KiB |
| Full | 429 `message` with `Retry-After: 5` | 429 `busy`, also while another step of the session runs |
| An attached notice is gone | 400 with `message`, `reason` `gone` and `notice_keys` | Does not occur |
| The site of an attached notice does not answer | 503 with `message`, `reason` `unreachable` and `notice_keys` | Does not occur |
| The private browser is lost, or a step ends with an error | Does not occur | 503 `browser_error` or `unavailable` |
| An error that nobody expected | 500, plain text | 500, plain text |

A failure that a card expects is no error. When the time to sign in is over, or the university site does not answer, the status is 200 and the view has an `issue`.

A WebSocket has no such body. The server refuses the connection when the cookie or the origin is wrong, and closes it without a reason in every other case.

A question that was accepted cannot fail with a status any more. Its failure is a result in the stream.

| Last line | Meaning |
| --- | --- |
| `done` with `completion` `complete`, `partial` or `clarify` | An answer, a part of it, or a question to the student |
| `done` with `limit_reason` | A limit ended the run. The answer holds what was found until then. |
| `done` with `refusals` | A refusal for misuse. The number says how many count toward [a block](../features/chat.md#after-three-refusals) now. |
| `error` | The run failed. `message` holds a fixed sentence. |
| `error` with `limit` | The question waited, and nothing new could be asked when its turn came. |
| `stopped`, `superseded` | The student stopped or replaced it. |
| `interrupted` | The server stopped. |

For a refused request, `app/frontend/features/chat/send.js` and `app/frontend/components/sign_in/portal.js` choose the words that the student sees from the status or the code. They do not show the server's `message`.
