# Chat

A student asks, gets an answer, and finds the conversation again later.

## At a glance

| | |
| --- | --- |
| Purpose | Take a question, run it, show its progress and keep the conversation. |
| Entry points | `app/main.py` maps the addresses to functions in `app/features/chat/routes.py`.<br>`POST /api/messages` sends a question to `submit`. `GET /api/messages/{id}` gives its state.<br>`/api/conversations` and `/api/conversations/{id}` list, rename, pin and delete chats.<br>`/api/runs/{id}/…` gives the events, the research record and the pictures of one run, and stops it.<br>[Server addresses](../architecture/http-api.md) lists them all. |
| Source files | `app/features/chat/routes.py` checks what the page sends and answers it.<br>`app/features/chat/runs.py` starts, stops and streams runs.<br>`app/features/chat/conversations.py` owns the saved chats and decides what a later question may know.<br>`app/features/chat/plan_dates.py` compares tracked steps with published deadlines. |
| Frontend files | In `app/frontend/features/chat/`:<br>`state.js` holds the state of the page.<br>`send.js` sends, tries again and follows a run.<br>`composer.js` is the input with its attached notices.<br>`skills.js` and `skills.css` are the list of [skills](#skills), [sites and notices](#sites-and-notices), and its two buttons.<br>`daily-limit.js` and `daily-limit.css` draw the bar that says [what is left today](#what-is-left-today).<br>`turns.js` builds the cards of questions and answers.<br>`recent-chats.js` is the list in the side menu.<br>`application-plans.js` and `application-plans.css` draw checklists, their progress and the source passages.<br>`ask-office.js` and `ask-office.css` say [whom to ask](answers.md#whom-to-ask) after an incomplete answer.<br>`roadmap.js` and `roadmap.css` draw a [roadmap](roadmap.md).<br>`answer-view.js` and `answer-view.css` draw an [answer](answers.md).<br>`wait-progress.js` and `wait-progress.css` say what happens while a student waits.<br>`app/frontend/components/render.js` draws the whole page. |
| Dependencies | `app/core/queue.py` for the order of the runs, `app/core/spending.py` for the amount of the day, `app/core/misuse.py` for the block after three refusals, `app/core/web_policy.py` for the cookie and the request checks, and `app/core/database.py`, which opens the database.<br>`app/research/` finds the answer.<br>`app/features/profile/` and `app/features/notices/` supply the student's details and the attached notices. |
| Configuration | `--workers`, `--queue-size`, `--daily-usd-per-student`, `--daily-usd`, `--daily-roadmaps-per-student` and `--daily-usd-roadmaps` of `app/main.py`.<br>Lengths and counts of a request in `app/features/chat/routes.py`.<br>`CHATS_SHOWN` and `IMAGE_STORE_BYTES` in `app/features/chat/conversations.py`.<br>[Settings and limits](../architecture/settings-and-limits.md) lists the values. |
| Tests | `tests/features/chat/`. `test_answer_images.py` and `test_answer_view.py` there also use Chrome, and the second needs Node.<br>`tests/e2e/chat/` needs Chrome.<br>`tests/core/test_misuse.py` is about the block after three refusals, and `tests/core/test_spending.py` about the amount of the day. |
| Extension points | A new address needs a function in `app/features/chat/routes.py` and a line in `app/main.py`.<br>A new part of an answer card belongs in `buildCard` in `app/frontend/features/chat/turns.js`.<br>[Add or change a skill](#add-or-change-a-skill), or [add a site](#add-a-site).<br>What a later question may know is decided in `Conversations.question`.<br>To change a number, see [Change a limit](../how-to/change-a-limit.md). |

[Request lifecycle](../architecture/request-lifecycle.md) follows one question from the click to the answer.

## Home screen

The welcome tour opens each time the student opens or refreshes the app, including a link to a conversation. Switching chats or starting a new chat within the same page does not reopen it. It leaves a restored draft or conversation in place. If a sign-in message is open, the tour waits for it to close.

The tour has five slides. Each example appears against a blue-to-gold gradient, beside the description on a wide screen and below it on a phone.

When the tour opens, the greeting and six questions appear in order, with typing dots between messages. The controls work immediately. Going back shows all six questions together. The next three slides follow an exchange application from a question with sources to a checklist and a calendar deadline. Choose a slide beside the slide number or use **Next** and **Back**.

The fifth slide plays one demo of a day at BUFS. Drag the slider to pause at a feature, or press **Get started** at any time. A screen reader announces the selected scene when you move the slider. The demo includes the daily limit, roadmap and Google sign-in only where the app offers them.

Each example uses made-up details. It sends no question, opens no session and saves no plan. Use the corner buttons to enlarge or pause the example. With reduced motion, the greeting and questions appear at once, the examples show results and the slider works manually. The arrow keys move between slides, or between scenes when the slider has focus. Home and End go to the first and last.

**Get started**, the close button and Escape close the tour for this visit. **오늘 그만 보기** (**Hide for today**) hides it across tabs in this browser until midnight in Korea. **Settings → Tour the AI assistant** opens the tour even on that day.

`app/frontend/features/home/welcome.js` and `app/frontend/features/home/welcome.css` run the tour. `app/frontend/features/home/welcome-examples.js` builds each view using the page’s controls and styles. `app/frontend/features/home/welcome-player.js` plays the views inside an inert shadow tree with `app/frontend/features/home/welcome-examples.css`. The browser tests are in `tests/e2e/home/test_welcome_ui.py`.

The tour's sky appears behind the campus drawing and the [My tasks heading](#my-tasks-dashboard). A lighter tint marks the student's own questions in a conversation.

The question box comes before the three examples on phones and computers. Choosing an example fills the box. The student can edit it before sending. The eight campus links below the examples show their names in the current language.

Clicking in the question box changes the colour of its edge without shifting the text. Pressing Tab moves the focus mark to the next control, including the buttons inside the box.

On a short phone with [upcoming dates](notices.md), the greeting takes less space. The dates stay above the question box and scroll with the page.

On a phone, **Chats**, **Tasks**, **Notices** and **Calendar** share one row. Tap a shortcut to open it, then tap it again to close it. The open section fills the screen. Opening another section closes the previous one. When an account is required, **Tasks** appears after sign-in. A number on **Tasks** tells the student how many new matches there are. A wider screen remembers each section separately.

In a conversation, **New question** is in the top bar. The status above the question box shows the current activity and elapsed time. Long messages wrap so the student can still see the stop button.

## Numbers that belong to a question

| ID | Created by | Purpose |
| --- | --- | --- |
| `message_id` | The browser, once for each send | Names the question at `/t/{message_id}`. A retry uses the same UUID. |
| `conversation_id` | The server, on the first question | Groups the messages and answers in order. |
| `run_id` | The server, when it accepts a new message | Names the job, its progress and its result. |

A question link opens only for the student who asked. With [accounts](account.md#signing-in-with-google) this is the Google account, on every device. Without them it is the browser with its cookie, `bufs_browser`. The server stores a hash and no name.

The server keeps questions, step logs and results in `data/conversations.sqlite3`. The tab keeps a send that was not yet confirmed until it gets a receipt. Tell students not to type personal details into the chat.

## What a student can do

- **Recent chats** opens an earlier conversation. Another chat, a new chat and the browser's Back button change the chat [without loading the page](../architecture/frontend.md#another-chat-without-a-load). A chat can be renamed, pinned, searched and deleted. The settings menu deletes all chats at once.
- A sent question stands in the chat at once, before the server has it. If it gets lost on the way, its words and notices are back in the box.
- **Stop** ends a search.
- **꼼꼼하게 찾기** at the chat box, in English **Thorough search**, lets the next questions take longer so that less is left out. [A thorough search](research.md#a-thorough-search) says what changes. It is off at first, and the browser remembers the choice. Switching it on briefly pops up a note saying what it costs. A private card that uses the box has no such switch.
- A follow-up continues the conversation. It starts a new run with the earlier messages and answers.
- **다시 찾아보기** under the latest answer repeats the latest question as a new search, with the notices it had.
- The copy button under an answer copies it as plain text. Its links stand below the text.
- A student can attach up to five notices to a question.
- **스킬** at the chat box, in English **Skills**, lists prepared ways to get help. So does `/` as the first character. See [Skills](#skills).
- **@** at the chat box lists the university sites with a sign-in and the notices. So does `@` anywhere in a message. See [Sites and notices](#sites-and-notices).

While a student waits, the card names the page that is being read and counts the parts of the question that have an answer. When all of them have one and the search goes on, the card says that it is checking for anything missing.

## Skills

A message can begin with the name of a skill, for example `/요약 교환학생 모집 공지`. The assistant then helps in the way that is prepared for it. The Korean and the English name both work in either language of the page.

| Skill | What the student gets |
| --- | --- |
| `/요약`, `/summary` | One notice, page or file in short |
| `/자격`, `/eligible` | The conditions beside their [saved details](profile.md#how-an-answer-uses-it): what they meet, and what they have to check themselves |
| `/준비`, `/checklist` | The steps of an application, as an [application plan](#application-plans) |
| `/마감`, `/deadlines` | The [My tasks dashboard](#my-tasks-dashboard) |

Picking a name from the list only writes it into the box, and nothing goes out until the student sends it. Only `/마감` opens the dashboard at once. The last row of the list leads to the [sites and notices](#sites-and-notices) behind `@`.

The list folds out of the chat box and back into it, for `/` and for `@`. Its names stand still and only its edge moves. On the home screen it ends where the page does, and a longer list scrolls inside. So on a computer the box stays where it is. With reduced motion the list is there at once.

- **The model decides what the message is about.** The words behind the name say it, an attached notice or the chat so far. If nothing does, the assistant [asks one short question](#before-a-search). The reply to it and **다시 찾아보기** keep the skill.
- **Code only looks up the name**, and only as the first word. A name that no skill has is an ordinary question.
- **Everything else is as usual**: the scope check, the checks of the sources, the limits and the amount of the day. The message is saved as the student wrote it.
- **`/마감` needs no model to find out what is meant.** The dashboard cannot be asked anything, so words behind `/마감` make an ordinary question.

[What a skill adds to the prompts](research.md#a-question-with-a-skill) stands with the research. [The decision](../decisions/skills.md) says why there are no keywords and no rules for topics.

### Add or change a skill

1. Add an entry to `SKILLS` in `app/research/skills.py`. `goal` tells the intake what the student wants, and `reply` tells the agents that write what helps most. A few plain sentences are enough. A list of words or a rule for one topic does not belong there.
2. Add the same names to `SKILLS` in `app/frontend/features/chat/skills.js`, with a short text in Korean and in English. A test compares the two files.
3. Add a case to `CASES` in `evaluation/search.py`. A test asks for it. Then [measure the skill](../how-to/run-an-evaluation.md#check-one-part). That is **paid**.
4. Add it to the table above.

A name never changes once it is in use, because saved chats hold it.

## Sites and notices

`/` says what the assistant should do, and `@` says what it should use. `@로드맵` is the one name behind `@` that starts something new. The list opens with `@` anywhere in a message, or with the button **@** beside **스킬**. In a chat on a phone and on very narrow screens that button has no room. There the last row behind `/` opens the same list.

| Behind `@` | What happens |
| --- | --- |
| `@학생포털`, `@portal` | The [student portal card](student-portal.md) opens at once, without a search |
| `@e-Class` | The [e-Class card](eclass.md) opens at once |
| `@도서관`, `@library` | The [library card](library.md) opens with the loans |
| `@스터디룸`, `@study-rooms` | The library card opens with the free study rooms |
| `@로드맵`, `@roadmap` | The words behind it are a goal, and the answer is [the way there by semester](roadmap.md). Only on a server that can [search the web](../decisions/web-search.md) |
| A notice on the panel or a saved one | It is attached to the question, as with **이 공지로 질문하기** |

- **A site stands in front of the message.** A picked site goes there by itself and replaces a skill or another site. Nothing goes out until the student sends the message. Then the card opens, and no model has to find out what is meant. The card of the student portal or e-Class is asked the words behind the name. The library card cannot be asked anything, so words behind `@도서관` or `@스터디룸` make an ordinary question. No card learns of a notice that is attached to the question.
- **A notice is found by its title in either language, or by its board.** The letters behind `@` then leave the message, and the student writes on where they were. This works with a skill too: `/요약`, then `@` and a notice.
- **The search compares letters**, like the lists in the [profile](profile.md). It knows no other words for the same thing. A space ends it. A word that finds nothing stays in the message, which is then an ordinary question.
- **Two sites were skills at first.** `/과제`, `/eclass`, `/도서관` and `/library` are in no list any more. They still open their card, because saved chats hold them.

[The decision](../decisions/at-sign.md) says what else could stand behind `@` and why it does not.

### Add a site

1. Build [its sign-in card](../how-to/add-a-sign-in-card.md) first.
2. Add an entry to `SITES` in `app/research/skills.py`. `answers` says whether the card can be asked the words behind the name.
3. Add the same names to `SITES` in `app/frontend/features/chat/skills.js`, with a short text in Korean and in English. A test compares the two files.
4. Add it to the table above.

## Before a search

When two meanings would lead to different searches, the assistant can ask one short question. Pick a suggested reply to edit it in the chat box or type your own. Nothing goes out until you send it. **Search without this detail** repeats the original question with its attachments. Both choices let research proceed without another pause, also when a reply was stopped or replaced before its answer came. A reply is still about the notices attached to the original question, and the assistant knows the choices it offered. A skipped detail is not asked for again. Reopening the chat keeps this choice available on the latest turn.

## Application plans

Ask how to apply for something. If the [research lead](research.md#application-plans-and-source-passages) can give a checklist, the answer shows each action, a link to its source and any verified deadline in Korean time. The checklist reflects the sources at the time of the answer. Check the latest notice before applying.

Choose **Track plan** to add it to **My tasks**. The link there reopens the answer and shows the number of completed steps and the earliest deadline still unchecked. Only the student marks steps. Nothing is submitted to the university. **Stop tracking** clears the ticks and accepted date changes. Deleting the chat removes its plans and progress too. The first steps of a [roadmap](roadmap.md) can be tracked in the same way. A suggestion among them has no link to a source.

### When a deadline moves

Tracking links a step to a notice when the cited URL and date match its main deadline. A stated hour must match too. If the answer gave no hour, the tracked step takes it from the notice and says so. A notice that is listed only after tracking began is linked the next time the plans are opened, if its date still matches. The app checks the notice attached to the question first, then the current list for other sources. A date shared with a later step is ambiguous and stays unlinked.

When a linked notice changes, the checklist shows both dates. Open **Check notice** before choosing **Use new deadline**. The server compares the proposal with the latest copy again. An accepted date changes only the tracked step. The original answer and evidence stay as written, including any dates in their text. A missing or ambiguous deadline gets a warning until the day is over. The last accepted date stays in the lists. Other sources and changes to application requirements still need a manual check.

## My tasks dashboard

Open **My tasks → Open dashboard**. Changes to review link to a plan or the saved notice's history. Steps that are done need no review. The dashboard also shows upcoming dates in Korean time, each unfinished plan with its next step, and unread matches for [topic watches](notices.md#topic-watches).

Select deadlines and choose **Download calendar file** to [take them to a calendar](academic-calendar.md#calendar-export). A pending correction stays out of the list until accepted. A date that could not be confirmed stays in it with a warning. A separately saved notice can still supply its current date.

`app/frontend/features/home/task-dashboard.js` and its stylesheet draw this view. `tests/e2e/home/test_task_dashboard_ui.py` checks both languages, changed dates and the downloaded file.

## The queue

`app/features/chat/runs.py` runs two questions at a time and lets eight wait. [Roadmaps](roadmap.md#limits) take minutes, so they have a second queue in the same file, with one at a time and four that wait. A question that finds no place gets 429, and the page keeps the text so that the student can send it again. The same happens when [the amount for one day](research-reliability.md#the-amount-for-one-day) is used up, and to a student who is [blocked](#after-three-refusals).

`app/core/queue.py` decides the order. Each browser has one active question. When a place opens, the oldest question that may start does so. A follow-up replaces a question that is still running. The place becomes free only after the earlier run has cleaned up.

After a restart, unfinished questions are marked as interrupted. The server never sends them again by itself, because each one costs money.

## What is left today

On a server with an [amount for one day](research-reliability.md#the-amount-for-one-day) a bar stands under the chat box, on the home screen and in every chat. It is full on a new day and gets shorter with each answer. The words beside it say about how many questions are left. At two or fewer the bar changes its colour. When nothing new can start it is empty, and the words say that it fills up again at midnight in Korea.

- **It is an estimate.** `USUAL_USD` in `app/core/spending.py` holds what a question costs on average. A long or [thorough](research.md#a-thorough-search) search costs more, and a [roadmap](roadmap.md#limits) about three times as much, so one answer can take away more than one question. The amount stops a question, never this number. Dollars are not shown.
- **Whose amount it is.** The bar follows the amount that ends first. If that is the one for everybody, the words say that all students share it.
- **When it asks again.** The page brings the first values along. Then `app/frontend/features/chat/daily-limit.js` asks `GET /api/daily-limit` after each answer, after a question that was refused, with each chat that the student opens, after each step of a private card, when the student comes back to the tab, and at midnight. If that fails, the bar keeps what it knew.
- **Where there is none.** On a server without an amount, before the sign-in, during a [block](#after-three-refusals), and in [developer mode](account.md#developer-mode) on a hosted server. Your own computer has no amount. Start the app with `--daily-usd-per-student 1` to see the bar there.

The chat box stays open when nothing is left. `/마감` still opens My tasks, and a form in a private card can still be finished.

## After three refusals

The [scope check](research.md#understand-the-goal) refuses what the assistant is not for. The third such refusal within 24 hours blocks the student for 24 hours. [The decision](../decisions/misuse-block.md) says why, and how often the check was wrong in a test.

| Refusal | What stands below the usual reply |
| --- | --- |
| The first | After three requests like this, nothing new can be asked for 24 hours. |
| The second | After one more, nothing new can be asked for 24 hours. |
| The third | The day and the time from which new questions are possible. The closed chat box says the same. |

- **What counts.** Code, coursework, personal writing, topics that have nothing to do with BUFS, other browsing, and attempts to change the rules of the assistant. The model chooses the reason by meaning, and `MISUSE` in `app/research/agents/scope_replies.py` says which reasons count.
- **What does not count.** A request to sign in or to apply for the student, a question about another person or about the assistant, and a message that is answered in part. The same question again with **다시 찾아보기** does not count, and neither does anything that a private card asks.
- **Both warnings come first.** A refusal counts only if the warning before it had gone to a page of the student when they sent the message. Otherwise the answer has the same warning once more. So messages sent together count as one, and nobody is blocked who always goes on in a new chat before the answer is there.

| | What happens during a block |
| --- | --- |
| A new question | It is refused, in the chat, the student portal, e-Class and the timetable. The words stay in the field. **다시 찾아보기** and the examples are switched off. |
| A question that waits in the queue | It is not asked when its turn comes. Its chat says why. |
| A question that has started, and what was begun in an open card | It is finished. |
| Notices and their labels, the calendar, saved chats, the library, the profile | Nothing changes. |

The block belongs to the student. With [accounts](account.md#signing-in-with-google) this is the Google account, so another browser, signing out and deleting everything do not lift it. Without them it is the browser, and deleting everything makes a new student of it. When the time is over, the page opens the box by itself and the count begins again at zero. In [developer mode](account.md#developer-mode) nothing counts and no block holds.

`Runs._execute` in `app/features/chat/runs.py` counts. `app/core/misuse.py` keeps the number and the time when a warning went to a page. `Spending.may_ask` in `app/core/spending.py` refuses. On your own computer `start.bat` runs without the scope check. It refuses nothing there, and a block from another start of the server does not hold.

## What later questions may know

`Conversations.question` in `app/features/chat/conversations.py` leaves out every turn that only the student's own records could answer. If a question also had a public part, it keeps that part and its answer, but not the student's own words. So a question about private records does not reach a later public search. A turn that offers help with a portal page or form below a public answer is kept. Answers from the private cards are never saved in the chat.
