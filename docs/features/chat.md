# Chat

A student asks, gets an answer, and finds the conversation again later.

## At a glance

| | |
| --- | --- |
| Purpose | Take a question, run it, show its progress and keep the conversation. |
| Entry points | `app/main.py` maps the addresses to functions in `app/features/chat/routes.py`.<br>`POST /api/messages` sends a question to `submit`. `GET /api/messages/{id}` gives its state.<br>`/api/conversations` and `/api/conversations/{id}` list, rename, pin and delete chats.<br>`/api/runs/{id}/…` gives the events, the research record and the pictures of one run, and stops it.<br>[Server addresses](../architecture/http-api.md) lists them all. |
| Source files | `app/features/chat/routes.py` checks what the page sends and answers it.<br>`app/features/chat/runs.py` starts, stops and streams runs.<br>`app/features/chat/conversations.py` owns the saved chats and decides what a later question may know. |
| Frontend files | In `app/frontend/features/chat/`:<br>`state.js` holds the state of the page.<br>`send.js` sends, tries again and follows a run.<br>`composer.js` is the input with its attached notices.<br>`turns.js` builds the cards of questions and answers.<br>`recent-chats.js` is the list in the side menu.<br>`answer-view.js` and `answer-view.css` draw an [answer](answers.md).<br>`wait-progress.js` and `wait-progress.css` say what happens while a student waits.<br>`app/frontend/components/render.js` draws the whole page. |
| Dependencies | `app/core/queue.py` for the order of the runs, `app/core/spending.py` for the amount of the day, `app/core/web_policy.py` for the cookie and the request checks, and `app/core/database.py`, which opens the database.<br>`app/research/` finds the answer.<br>`app/features/profile/` and `app/features/notices/` supply the student's details and the attached notices. |
| Configuration | `--workers`, `--queue-size`, `--daily-usd-per-student` and `--daily-usd` of `app/main.py`.<br>Lengths and counts of a request in `app/features/chat/routes.py`.<br>`CHATS_SHOWN` and `IMAGE_STORE_BYTES` in `app/features/chat/conversations.py`.<br>[Settings and limits](../architecture/settings-and-limits.md) lists the values. |
| Tests | `tests/features/chat/`. `test_answer_images.py` and `test_answer_view.py` there also use Chrome, and the second needs Node.<br>`tests/e2e/chat/` needs Chrome. |
| Extension points | A new address needs a function in `app/features/chat/routes.py` and a line in `app/main.py`.<br>A new part of an answer card belongs in `buildCard` in `app/frontend/features/chat/turns.js`.<br>What a later question may know is decided in `Conversations.question`.<br>To change a number, see [Change a limit](../how-to/change-a-limit.md). |

[Request lifecycle](../architecture/request-lifecycle.md) follows one question from the click to the answer.

## Public questions

With `DEEPSEEK_API_KEY` configured, the student can select **Public question** before starting a chat. This leaves the saved profile out. A built-in example selects the option automatically. Editing the example clears it. A typed question starts with the box clear. The student should leave personal details out of a public question.

The server checks the request again. Follow-ups and retries always use Gemini Helium. A question with a detected link or identifier also goes to Helium, still without the profile if the box was checked. See [How we choose the model](../decisions/deepseek-first.md).

## Numbers that belong to a question

| ID | Created by | Purpose |
| --- | --- | --- |
| `message_id` | The browser, once for each send | Names the question at `/t/{message_id}`. A retry uses the same UUID. |
| `conversation_id` | The server, on the first question | Groups the messages and answers in order. |
| `run_id` | The server, when it accepts a new message | Names the job, its progress and its result. |

A question link opens only for the student who asked. With [accounts](account.md#signing-in-with-google) this is the Google account, on every device. Without them it is the browser with its cookie, `bufs_browser`. The server stores a hash and no name.

The server keeps questions, step logs and results in `data/conversations.sqlite3`. The tab keeps a send that was not yet confirmed until it gets a receipt. Tell students not to type personal details into the chat.

## What a student can do

- **Recent chats** opens an earlier conversation. A chat can be renamed, pinned, searched and deleted. The settings menu deletes all chats at once.
- **Stop** ends a search.
- A follow-up continues the conversation. It starts a new run with the earlier messages and answers.
- **다시 찾아보기** under the latest answer repeats the latest question as a new search, with the notices it had.
- The copy button under an answer copies it as plain text. Its links stand below the text.
- A student can attach up to five notices to a question.

## The queue

`app/features/chat/runs.py` runs two questions at a time and lets eight wait. A question that finds no place gets 429, and the page keeps the text so that the student can send it again. The same happens when [the amount for one day](research-reliability.md#the-amount-for-one-day) is used up.

`app/core/queue.py` decides the order. Each browser has one active question. When a place opens, the oldest question that may start does so. A follow-up replaces a question that is still running. The place becomes free only after the earlier run has cleaned up.

After a restart, unfinished questions are marked as interrupted. The server never sends them again by itself, because each one costs money.

## What later questions may know

`Conversations.question` in `app/features/chat/conversations.py` leaves out every turn that only the student's own records could answer. If a question also had a public part, it keeps that part and its answer, but not the student's own words. So a question about private records does not reach a later public search. A turn that offers help with a portal page or form below a public answer is kept. Answers from the private cards are never saved in the chat.
