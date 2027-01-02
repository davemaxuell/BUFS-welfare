# Start of the server

This page follows the server from `start.bat`, or from `uv run python -m app.main`, until it answers, and then until it stops. [Run it on this computer](../how-to/run-locally.md) and [Host the service](../how-to/host.md) have the instructions.

```mermaid
sequenceDiagram
  participant S as start.bat
  participant M as app/main.py
  participant U as Uvicorn
  participant L as lifespan
  participant D as data/conversations.sqlite3
  participant B as Web browser
  S->>S: docker build, four images
  S->>M: uv run python -m app.main
  Note over M: The imports load .env
  M->>M: main() reads the options
  M->>M: build_app() makes the routes and app.state
  M->>U: run()
  U->>L: start
  L->>D: connect(), create the tables
  L->>D: mark unfinished questions as interrupted
  L->>L: start the background tasks
  L->>L: open the private sessions
  L-->>U: ready
  U->>U: listen on the port
  U->>B: open the page, only with --open
```

The server listens only after the lifespan is ready. If the database is locked or the port is taken, the process ends and no page opens.

## `start.bat`

1. It goes to the project folder. It takes no argument except `--help` and `/?`.
2. It builds four images, in this order: `bufs-portal:13`, `bufs-browser:1`, `bufs-eclass:4`, `bufs-library:3`. The last two start from `bufs-browser`. If Docker is missing or a build fails, it says so and goes on without private sign-ins.
3. It starts the server with `--open --no-scope-check`. The page opens in the default browser at `http://127.0.0.1:7861/`. If `BUFS_PUBLIC_ORIGIN` is set, it starts the server without these two options.

`start.bat` reads two names, and it reads them from the environment only. It does not look into `.env`.

| Name | Effect in `start.bat` |
| --- | --- |
| `BUFS_PORTAL_DEMO=1` | It builds no image. |
| `BUFS_PUBLIC_ORIGIN` | It starts the hosted form of the server, with the scope check. |

**Set `BUFS_PUBLIC_ORIGIN` in the environment and not in `.env`.** `app/main.py` finds it in `.env` too, but `start.bat` does not. The server would then be open to every network without the scope check.

The server never builds an image itself. See [Change a container](../how-to/change-a-container.md).

## On Railway

The [trial image](../how-to/railway.md) uses its own startup script. It checks the disk, domain, Gemini key and trial password, gives the service account the top folder of the volume and switches to that account. It runs one server with one chat slot and fictional records. Railway checks `GET /healthz` after the server starts. If the server may sleep, [a cron job wakes it](../how-to/railway.md#let-it-sleep), because the background tasks sleep with it.

## Options

`main` in `app/main.py` reads them. `uv run python -m app.main --help` prints them, and [Settings and limits](settings-and-limits.md#options-of-the-server) explains them.

| Option | Default |
| --- | --- |
| `--port` | `PORT`, or 7861 |
| `--public-origin` | `BUFS_PUBLIC_ORIGIN`, or none |
| `--portal-demo` | On if `BUFS_PORTAL_DEMO` is `1` |
| `--sample-records` | Off. The Railway image turns it on. |
| `--own-chrome` | Off. The Railway image turns it on. |
| `--open` | Off. It has no effect together with a public origin. |
| `--no-scope-check` | Off |
| `--max-seconds` | 210 |
| `--max-tokens`, `--max-usd` | No limit |
| `--daily-usd-per-student`, `--daily-usd` | `BUFS_DAILY_USD_PER_STUDENT` and `BUFS_DAILY_USD`, or 1 and 5 with a public origin, else no limit |
| `--daily-roadmaps-per-student`, `--daily-usd-roadmaps` | `BUFS_DAILY_ROADMAPS_PER_STUDENT` and `BUFS_DAILY_USD_ROADMAPS`, or 1 and 2.5 with a public origin, else no limit |
| `--workers` | 2 |
| `--queue-size` | 8 |

Without a public origin the server listens on `127.0.0.1`, so only this computer reaches it. With one it listens on `0.0.0.0`.

## Where the keys come from

`app/core/ai/model.py` loads `.env` from the project folder while it is imported. That happens before `main` runs, so `PORT`, `BUFS_PUBLIC_ORIGIN` and `BUFS_PORTAL_DEMO` may stand there too. A name that is already in the environment keeps its value.

Some modules read a name while they are imported, perhaps before `.env` is loaded. They call `env` in `app/config.py`, which looks into the environment first and then into `.env`. `NOTICES_HOME` and `CALENDAR_HOME` are read this way.

An import opens no browser and no saved data. `tests/architecture/test_startup.py` checks that.

## `build_app`

`build_app` puts the app together and starts nothing.

1. It checks the numbers of workers and of waiting places, and the public origin. The origin must be HTTPS, with a host name and no path. A wrong value stops the start with a message.
2. It sets the media types of `.js`, `.css` and `.svg`. Windows takes them from the registry, and there they are often wrong.
3. It lists every address with its function and checks the host name. On a hosted server only `GET /healthz` also accepts Railway's health check host.
4. It fills `app.state`. The functions behind the addresses find everything they need there.

The commands of the private cards are joined in `PRIVATE_COMMANDS` while the module is imported. Two commands with the same name stop the server there.

| `app.state` | Holds | Set by |
| --- | --- | --- |
| `database` | The path of the SQLite file | `build_app` |
| `driver` | The function that answers a question. It is `drive` in `app/research/run.py`, with the scope check and the limits filled in. | `build_app` |
| `workers`, `queue_size` | The size of the queue | `build_app` |
| `public_origin` | The outside address, or `None` | `build_app` |
| `scope_check` | Whether questions are refused, and whether refusals can block a student | `build_app` |
| `daily_limits` | What a day may cost | `build_app` |
| `contact` | Whom a student can ask, or `None` | `build_app` |
| `portal_factory`, `eclass_factory`, `library_factory` | What opens a private browser. With `--portal-demo` it is a made-up one. | `build_app` |
| `sample_records` | With this on, the portal has no browser and only offers sample rows, and e-Class and the library use their demo readers. `own_chrome` takes precedence. | `build_app` |
| `own_chrome` | Whether students sign in in their own Chrome | `build_app` |
| `offers` | What the page offers only if this server has the key for it. Today this is the [roadmap](../features/roadmap.md). | `build_app` |
| `private_commands` | The commands of `POST /api/portal` | `build_app` |
| `private_interpreter` | Private requests to Gemini | `build_app` |
| `keepers` | The background tasks | `build_app` |
| `notice_background`, `matcher` | The text of an attached notice, and the labels for one student | `build_app` |
| `profiles` | The saved profiles | `lifespan` |
| `watches` | Topics, matches and the background check for each student | `lifespan` |
| `spending` | What each student has cost today | `lifespan` |
| `misuse` | How often a student was refused | `lifespan` |
| `forget` | The function that deletes everything about one student | `lifespan` |
| `runs` | The questions that wait or run, with `runs.store` for the saved chats | `lifespan` |
| `private_sessions` | Who is signed in | `lifespan` in `app/core/sessions/api.py` |

## What the lifespan opens, in this order

1. **The database.** `connect` in `app/core/database.py` creates `data/` if it is missing, and locks the file for this process. A second server with the same file fails to start, so it cannot end the questions of the first one.
2. **The profiles, the refusals, the costs of the day and topic watches.** `Profiles`, `Misuse`, `Spending` and `Watches` create one table each.
3. **The chats.** `Conversations` creates its tables and adds columns that an older file lacks. Then it ends every question that has no result.
4. **The queue.** `Runs` starts empty.
5. **The log lines** of the notices and the calendar.
6. **The background tasks**, one for each entry of `app.state.keepers`.
7. **The private sessions.** `Sessions` starts empty. Its task `maintain` looks every 10 seconds for sessions whose time is over.

### Questions that were unfinished

A question that waited or ran at the last stop gets the result `interrupted`. The server never repeats it by itself, because each run costs money. The page shows that it was interrupted, and the student can ask again. The time while the server was off does not count as research time.

## Background tasks

Each task looks once right after the start, and then goes on for the life of the process. An error is logged and does not end the task. None of them follows a timetable. Each compares the saved state with the clock, so a server that was off does the missed work once.

| Task | Looks | Does | Paid |
| --- | --- | --- | --- |
| `keep` in `app/features/notices/_keeper.py` | Every 10 minutes | Reads each board every 3 hours, and opens shown notices every 4 hours and those that stand by every 12 hours. Gemini judges and ranks new ones. | **Yes.** No paid request starts once the day in Korea has cost $1. |
| `keep` in `app/features/academic_calendar/academic.py` | Every 10 minutes | Reads the academic dates if no update has succeeded since the 1st of this month. After a failure it waits 10 minutes, then longer, up to a day. | **Yes** |
| `keep` in `app/features/academic_calendar/holidays.py` | Every hour | Reads the public holidays if the saved ones are a day old. | No |
| `keep` in `app/tools/public_sites/offices.py` | Every 30 minutes | Reads the [guide to the offices](../features/research.md#naming-an-office) of BUFS if the saved one is not from today, about 90 pages in half a minute. | No |
| `keep` in `app/tools/public_sites/scholarships.py` | At startup and every 12 hours, or after an hour if that failed | Asks for the newest file with [scholarships from outside BUFS](../decisions/outside-scholarships.md), and loads and saves it if the saved one is older. | No |
| `keep` in `app/features/notices/watches.py` | At startup, on creation and every 10 minutes | Deletes expired topics and compares new or changed notices with active topics | **Yes**, for active watches, within student and server daily limits |

Starting the server can therefore cost money before anybody asks a question.

## When the server stops

1. Ctrl+C tells Uvicorn to stop. It takes no new connections and waits for answers that are still being sent. **An open page that follows a running question holds the server until that question ends.** A second Ctrl+C ends the waiting.
2. `Sessions.maintain` ends every private session and waits until the containers are closed.
3. The background tasks are cancelled.
4. `Runs.close` marks every question that still waits or runs as `interrupted`, and cancels it.
5. The database is closed.

After a second Ctrl+C, Uvicorn does not ask the app to go through steps 2 to 5 in order. A question that has no result by then gets it at the next start. A container ends by itself after one hour at the latest.

## Start the app in a test

`tests/conftest.py` sets false keys and empty folders, and forbids requests to Gemini. A test still has to switch the background tasks off, because they start with the app.

```python
app = build_app(database=tmp_path / 'test.sqlite3', driver=driver)
app.state.keepers = ()
with TestClient(app, base_url='http://127.0.0.1') as client:
	client.get('/')
```

- Set `keepers` before the `with` line. The lifespan reads it there.
- Use `with`. Without it the lifespan never runs, and `app.state.runs` does not exist.
- Give `base_url`. The app refuses the usual host name of a test client.
- `driver` is an async function that takes the question, the number of steps and a function for progress, and returns the result.

For a test in Chrome, `local_chat` in `tests/support/chat_page.py` does the same on a real port.
