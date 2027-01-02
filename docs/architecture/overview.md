# Architecture

BUFS Welfare is one Python server for students of Busan University of Foreign Studies. It runs as one process, answers every address, and keeps its data in the folder `data/`. A student asks a question on a web page. For a public question, several research agents search and read public websites. For a question about the student's own records, a private card opens, and the student signs in on the real university site inside a temporary browser.

The page runs without a build step. It uses HTML, CSS and JavaScript with a [prebuilt React permission card](../decisions/permission-card.md).

## The main parts

An arrow means "uses".

```mermaid
flowchart TB
  page["app/frontend/<br>the page in the student's browser"] -->|HTTP and WebSocket| main["app/main.py<br>all addresses"]
  main --> chat["chat"]
  main --> calendar["academic_calendar"]
  main --> daily["notices, profile"]
  main --> account["account"]
  main --> cards["student_portal, eclass, library, timetable"]
  chat --> research["app/research/<br>finds public answers"]
  chat --> daily
  research --> tools["app/tools/<br>readers"]
  research --> daily
  calendar --> research
  research -->|"list of pages only"| cards
  cards --> private["app/core/sessions/ and app/core/browser/<br>sign-in"]
  private --> box["one Docker container<br>for each sign-in"]
  cards --> tools
  tools --> core["the rest of app/core/<br>database, queue, model clients, clock"]
  chat --> core
  daily --> core
  account --> core
  calendar --> core
  private --> core
```

`app/main.py` is the only module that knows all features. The private cards never use each other. [Boundaries](boundaries.md) has the full table of who may import whom, and a test checks it.

## The folders of `app/`

| Place | What it owns |
| --- | --- |
| `app/main.py` | The list of all addresses, the background tasks, the options of the command line |
| `app/config.py` | Where the project's folders and files are |
| `app/core/web_policy.py` | Who a browser is, which requests are accepted, what the page may load |
| `app/core/database.py` | The one connection to the SQLite file. Each feature creates its own tables. |
| `app/core/saved_files.py` | Reading and replacing a JSON file that outlives a restart |
| `app/core/queue.py` | Which job works now and which one waits |
| `app/core/spending.py` | What each student and everybody together has cost today, and when new questions end |
| `app/core/misuse.py` | How often a student was refused, and who can ask nothing new for a day |
| `app/core/developer.py` | The login for developer mode, and for whom no limit of the day holds |
| `app/core/clock.py` | The time in Korea |
| `app/core/figures.py`, `app/core/dates.py` | The comparison of numbers, and of the days and hours that a text can name in several languages |
| `app/core/personal_data.py` | The search for personal data in a text |
| `app/core/ai/` | [Model selection and pricing](../decisions/deepseek-first.md) and private requests to Gemini |
| `app/core/sessions/` | Who is signed in to a university site, and the one address for all private commands |
| `app/core/browser/` | The container of a sign-in and its picture on the page, and the line to a student's own Chrome |
| `app/features/chat/` | Questions, runs, saved conversations |
| `app/features/notices/` | The notice boards, and the panel that the public model ranks |
| `app/features/academic_calendar/` | The university's dates and the public holidays |
| `app/features/profile/` | What a student saved about themselves |
| `app/features/account/` | The sign-in with Google, the privacy page, and deleting everything |
| `app/features/timetable/` | A timetable that the student types in. It needs no container. |
| `app/features/student_portal/` | The student portal card: records and forms |
| `app/features/eclass/` | The e-Class card: classes, deadlines, files, messages |
| `app/features/library/` | The library card: loans and study rooms |
| `app/research/run.py` | One public question from start to end |
| `app/research/question.py`, `app/research/events.py`, `app/research/limits.py` | What the research gets, what it reports while it works, what it may cost |
| `app/research/agents/` | The agents and their prompts |
| `app/research/search/` | The searches, the list of university websites, the links found on the way |
| `app/research/memory/` | What one run has read and noted |
| `app/research/evidence/` | The check of a reply against what was read, and its pictures |
| `app/tools/public_sites/` | Opens a public address and returns everything on it |
| `app/tools/web_tools/`, `app/tools/document_reader/`, `app/tools/vision_reader/` | Read web pages, attachments and pictures |
| `app/tools/reader_events.py`, `app/tools/document_lines.py` | The reading log of the browser agent, and a document as plain lines |
| `app/extension/` | Our Chrome extension. It reads e-Class and the library, and lends a window for the student portal, where the server has no container. See [The private browser](private-browser.md#with-the-students-own-chrome). |
| `app/frontend/` | Everything that the student's browser loads. See [The page](frontend.md). |

A feature has the same name in `app/features/` and `tests/features/`. Its page in `docs/features/` has the name with hyphens, such as `docs/features/academic-calendar.md`. Its scripts and styles are in the folder with that name in `app/frontend/features/`.

## One public question

1. The page sends the question to `POST /api/messages`. `submit` in `app/features/chat/routes.py` checks it.
2. `Runs` in `app/features/chat/runs.py` saves it and puts it in the queue. Two questions run at the same time by default.
3. `drive` in `app/research/run.py` asks the selected model what the student wants to know. If only the student's own records can answer, the run ends here with an `offer`, and the page opens a private card.
4. Otherwise `Team` in `app/research/agents/team.py` searches, reads and quotes public sources. Code compares the reply with what was read.
5. The page follows the run through a stream of events and draws the answer when it arrives.

[A request and its answer](request-lifecycle.md) follows the request. [The research](research-workflow.md) explains steps 3 and 4.

## One private sign-in

The library card is the smallest one, so it is the example here.

1. The student agrees. The page sends `start_library` and then `library` to `POST /api/portal`.
2. `private_chat` in `app/core/sessions/api.py` finds the function for each command. `Sessions` in `app/core/sessions/connections.py` keeps the session in memory.
3. `LiveLibrary` in `app/features/library/bridge.py` starts a new container. `app/core/browser/viewer.py` shows its browser as a picture inside the chat, and the student signs in on the real page.
4. The code in `app/features/library/container/` notices the sign-in, closes the browser and reads the loans or the study rooms. Only the facts described in `app/features/library/container/shapes.py` may leave the container.
5. The card shows them. **Disconnect**, a time limit or closing the page destroys the container. Nothing is saved.

The other cards differ after the sign-in. For e-Class, Gemini also answers questions about the classes. The student portal keeps its browser open, because Gemini moves through its pages and fills in forms with the student. These requests go through `app/core/ai/private_gemini.py` and never through the public research. See [The private browser](private-browser.md).

## Which module owns which rule

| Rule | Owner |
| --- | --- |
| What a cookie, an origin and a content policy allow | [`app/core/web_policy.py`](../../app/core/web_policy.py) |
| What is deleted when a student deletes everything | `forget` in [`app/main.py`](../../app/main.py) |
| Who may work now and who waits | [`app/core/queue.py`](../../app/core/queue.py) |
| Whether a student may ask another question today | `may_ask` in [`app/core/spending.py`](../../app/core/spending.py) |
| When a run starts, stops, or is replaced | [`app/features/chat/runs.py`](../../app/features/chat/runs.py) |
| What later questions may know from earlier ones | [`app/features/chat/conversations.py`](../../app/features/chat/conversations.py) |
| What the model is told about a goal, and what it may decide | [`app/research/agents/goals.py`](../../app/research/agents/goals.py) |
| Whether a quote stands in its source | [`app/research/agents/team.py`](../../app/research/agents/team.py) |
| Whether a reply rests on what was read | [`app/research/evidence/checks.py`](../../app/research/evidence/checks.py) |
| Which public addresses may be opened | [`app/tools/public_sites/sources.py`](../../app/tools/public_sites/sources.py) |
| Which notice boards exist | [`app/features/notices/_sources.py`](../../app/features/notices/_sources.py) |
| Which model is used and what it costs | [`app/core/ai/model.py`](../../app/core/ai/model.py) |
| What counts as personal data | [`app/core/personal_data.py`](../../app/core/personal_data.py), and [`app/features/eclass/hiding.py`](../../app/features/eclass/hiding.py) for names in e-Class |
| How long a private session lasts | [`app/core/sessions/connections.py`](../../app/core/sessions/connections.py) |
| Which commands a private card takes | `COMMANDS` in the `commands.py` of each card, such as [`app/features/library/commands.py`](../../app/features/library/commands.py) |
| Which portal pages may be read, filled in, or only shown | [`app/features/student_portal/container/catalog.py`](../../app/features/student_portal/container/catalog.py) |
| Which requests may leave a container | `window.py` in the `container/` folder of each card. The student portal also has [`app/features/student_portal/container/live.py`](../../app/features/student_portal/container/live.py) for the sign-in. |
| Who may import whom | [`tests/architecture/test_imports.py`](../../tests/architecture/test_imports.py) |
| Limits of time and money | [Settings and limits](settings-and-limits.md) names the owner of each number |

## Background tasks

The server starts six tasks, listed in `app.state.keepers` in `app/main.py`. They keep the [notices](../features/notices.md), the academic dates and the [public holidays](../features/academic-calendar.md) current. The fourth reads the [guide to the offices](../features/research.md#naming-an-office), and the fifth loads the [scholarships from outside BUFS](../decisions/outside-scholarships.md). The sixth checks [topic watches](../features/notices.md#topic-watches). **The first two and any active watches can make paid requests.** Tests put an empty tuple there. [Start of the server](startup.md#background-tasks) says when each one works.

## The other architecture pages

- [Start of the server](startup.md) follows `start.bat` and `app/main.py` until the first page, and the way the server stops.
- [A request and its answer](request-lifecycle.md) covers public questions, private commands and every form of error.
- [The research](research-workflow.md) shows how the AI finds and checks a public answer.
- [Saved data](data-and-storage.md) says what is stored where, and for how long.
- [The private browser](private-browser.md) explains the container of a sign-in.
- [Boundaries](boundaries.md) says who may import whom.
- [The page](frontend.md) explains the scripts and styles.
- [Server addresses](http-api.md) lists every address with its fields and answers.
- [Settings and limits](settings-and-limits.md) lists every option, name and limit.

[One application with a folder for each feature](../decisions/modular-monolith.md) gives the reasons for this structure, and names the places where it differs from what you might expect. [Features](../features/README.md) describe each part in detail. [Measurements](../archive/evaluation/README.md) say how well the answers were. The [interactive walkthrough](../archive/architecture.html) shows the service as it was on 22 December 2026.
