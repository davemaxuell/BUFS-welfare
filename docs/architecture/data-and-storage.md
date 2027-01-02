# Saved data

Everything that the server keeps is in the folder `data/` of the project. It holds one SQLite database and a few JSON files. Git ignores the folder.

## Files of the server

| File | What it holds | Owner | If it is missing |
| --- | --- | --- | --- |
| `data/conversations.sqlite3` | Chats and their plans, pictures of answers, topic watches, profiles, who is signed in in which browser, what each student has cost today, how often a student was refused, and who has developer mode on, in SQLite | `app/core/database.py` opens it. `app/features/chat/conversations.py`, `app/features/notices/watches.py`, `app/features/profile/store.py`, `app/features/account/accounts.py`, `app/core/spending.py`, `app/core/misuse.py` and `app/core/developer.py` own the tables. | The server makes an empty one. All chats, watches and profiles are gone, and everybody has to sign in again. |
| `data/conversations.sqlite3-wal` | The latest changes to the database, while the server runs | SQLite | Normal after a clean stop. After a crash it holds changes that are nowhere else. |
| `data/notices/state.json` | The notices on the panel, those that wait, every post seen in the last 30 days, and the money spent | `app/features/notices/_state.py` | The state is empty. The next round reads all boards and **pays** again to judge the posts of the last 30 days. |
| `data/notices/state.tmp` | A draft of that file | `app/features/notices/_state.py` | Normal |
| `data/notices/writer.lock` | A lock, so that only one process changes the notices | `app/features/notices/_state.py` | It is made again. |
| `data/calendar/state.json` | The academic dates of each year | `app/features/academic_calendar/academic.py` | The calendar is empty. The next look makes a **paid** update. |
| `data/calendar/previous-<date>.json` | The academic dates from before an update that changed something | `app/features/academic_calendar/academic.py` | There is no earlier version to go back to. |
| `data/calendar/holidays.json` | The public holidays | `app/features/academic_calendar/holidays.py` | They are read again within the hour, free of charge. |
| `data/public_sites/offices.json` | The [offices of BUFS](../features/research.md#naming-an-office) with their tasks, rooms and telephone numbers, without names of staff | `app/tools/public_sites/offices.py` | They are read again at the next start in about half a minute, free of charge. |
| `data/public_sites/scholarships.json` | The newest file with [scholarships from outside BUFS](../decisions/outside-scholarships.md), as it came | `app/tools/public_sites/scholarships.py` | It is loaded again at the next start in about two seconds, free of charge. |

`NOTICES_HOME` and `CALENDAR_HOME` put the notices and the dates into other folders. The database and the two public lists have no such setting.

The JSON files are written in full to a draft, which then replaces the old file. A crash leaves the old file whole.

The database does not wait for the disk after each save, because every other student would wait too. So a power cut can undo the last seconds. It cannot damage the file, and a crash of the server alone loses nothing. See [Saves that do not wait for the disk](../decisions/saves-without-a-wait.md).

A broken file is not the same as a missing one.

- **Database.** The server does not start with a file that is not a database.
- **Notices.** The server never guesses. `GET /api/notices` answers 500, and each round writes an error to the log.
- **Academic dates.** The calendar fails to load, and the log says why.
- **Holidays and public lists.** The file counts as missing.

The command line tools of [the notices](../features/notices.md) and [the academic calendar](../features/academic-calendar.md) read these files, and can bring an earlier calendar back.

## Tables of the database

The existing usage record may include `model_usage` with counts and estimated costs by job and price band when [DeepSeek Flash](../decisions/deepseek-first.md) reads public sources for the research team. It does not change the saved profile or add a table.

```mermaid
erDiagram
    turns {
        INTEGER position PK
        TEXT owner
        TEXT conversation_id
        TEXT message_id "unique for one owner"
        TEXT parent_id "the message before, or null"
        TEXT task "the question"
        INTEGER max_steps
        TEXT run_id UK
        REAL created_at
        REAL started_at
        TEXT status
        TEXT goal "JSON"
        TEXT notice "JSON"
        TEXT usage "JSON"
        TEXT plan_progress "JSON checked step numbers or null"
        TEXT plan_dates "JSON linked notice keys and accepted dates or null"
        TEXT result "JSON"
        INTEGER retry
        INTEGER public_only
    }
    steps {
        TEXT run_id PK, FK
        INTEGER seq PK
        TEXT text
    }
    research_notes {
        TEXT run_id PK, FK
        INTEGER note_id PK
        REAL recorded_at
        TEXT note "JSON"
    }
    research_searches {
        TEXT run_id PK, FK
        INTEGER search_id PK
        REAL recorded_at
        TEXT attempt "JSON"
    }
    research_reads {
        TEXT run_id PK, FK
        INTEGER read_id PK
        REAL recorded_at
        TEXT event "JSON"
    }
    answer_images {
        TEXT run_id PK, FK
        INTEGER slot PK
        TEXT caption
        INTEGER after_block
        TEXT source_url
        INTEGER width
        INTEGER height
        BLOB preview
        BLOB full
    }
    chats {
        TEXT owner PK
        TEXT conversation_id PK
        TEXT title
        REAL pinned_at
    }
    notice_watches {
        TEXT id PK
        TEXT owner
        TEXT topic
        TEXT until
        TEXT reviewed "JSON"
        TEXT status
        INTEGER failures
        REAL rest_until
    }
    profiles {
        TEXT owner PK
        TEXT profile "JSON"
    }
    sign_ins {
        TEXT browser PK
        TEXT account "the owner in the other tables"
        REAL until "null while the server has no Google"
    }
    spending {
        TEXT day PK
        TEXT owner PK
        REAL usd
    }
    large_jobs {
        TEXT day
        TEXT owner
        INTEGER done "1 if it led to a roadmap"
        REAL usd
    }
    misuse {
        TEXT owner PK
        INTEGER refusals "1 to 3"
        REAL ends_at
        REAL warned_at "null until the last warning has gone to a page"
    }
    developers {
        TEXT owner PK
        TEXT login "cannot be turned back"
        REAL until
    }
    turns ||--o{ steps : "run_id"
    turns ||--o{ research_notes : "run_id"
    turns ||--o{ research_searches : "run_id"
    turns ||--o{ research_reads : "run_id"
    turns ||--o{ answer_images : "run_id"
    chats |o..|{ turns : "same chat, no foreign key"
    profiles |o..o{ turns : "same owner, no foreign key"
    spending |o..o{ turns : "same owner, no foreign key"
    large_jobs }o..o{ turns : "same owner, no foreign key"
    misuse |o..o{ turns : "same owner, no foreign key"
    developers |o..o{ turns : "same owner, no foreign key"
    sign_ins }o..o{ turns : "account is the owner, no foreign key"
```

- One row of `turns` is one question with its answer. A chat is all rows with the same `conversation_id`.
- `public_only` is a retired column kept for compatibility with earlier database files. Actual provider use appears in the usage record.
- `chats` has a row only for a chat that was renamed or pinned.
- `owner` is the student. With [accounts](../features/account.md#signing-in-with-google) it is `google:` and the SHA-256 hash of the number of the Google account. Without them it is the SHA-256 hash of the cookie. Neither the number nor the cookie is saved.
- `sign_ins` has one row for each browser that is signed in. `browser` is the hash of its cookie. `until` is 90 days after the sign-in. A row whose time is over counts for nothing. The next sign-in of anybody removes it, and so does the next start of the server.
- `parent_id` can be used once for each owner, so a chat never branches.
- `result` can include selected source passages, a proposed plan and a [roadmap](../features/roadmap.md) with its sources. The next message of the chat can change that roadmap. Tracking saves checked steps in `plan_progress`. For a step tied to a public notice, `plan_dates` keeps the notice key and the last deadline the student accepted, starting with the date in the answer and the hour in the notice. Stopping clears both columns and keeps the answer. Signing in moves them with the chat. Deleting the chat removes all three.
- The [dashboard](../features/chat.md#my-tasks-dashboard) joins the current views in memory. The browser makes a calendar file only on request. The student controls downloaded copies and calendar imports.
- `notice_watches` belongs to `app/features/notices/watches.py`. Each topic keeps its end date, status and, for each open notice, the key, a hash of the compared fields, match and unread flags. After failed checks it also keeps how many there were and when the next one may start. A student can stop a watch. The next check deletes expired watches. Signing in moves watches with the chats. Deleting everything removes both.
- `spending` holds the estimated cost of the current day in Korea. The rows of an earlier day go when the next cost is written. What was asked in developer mode stands there under the owner `developers` and counts for nobody.
- `large_jobs` has one row for each new [roadmap](../features/roadmap.md#limits), with the day on which it began, its cost and whether it was finished. The rows of an earlier day go together with those of `spending`. A change of a roadmap leaves no row.
- Neither `spending` nor `large_jobs` moves into the account when a student signs in for the first time. Both end with the day.
- `misuse` counts [refused requests](../features/chat.md#after-three-refusals). `ends_at` is 24 hours after the first one. With the third it moves to 24 hours after that one, and the student is blocked until then. A row whose time is over counts for nothing. The next refusal for misuse of anybody removes it, and so does the next start of the server.
- `developers` has one row for each student with [developer mode](../features/account.md#developer-mode) on. `login` is a form of the username and the password that cannot be turned back. At a start with another login every row of the old one goes. `until` is 30 days after the login. A row whose time is over counts for nothing. The next time somebody turns it on removes it, and so does the next start of the server.

Chats stay until the student deletes them. Deleting a chat removes its rows from every table. A profile stays until the student clears it. Pictures share 128 MiB, and the oldest galleries go first.

A question that opens a private card is saved like any other question. The offer of the card is saved with it. What the card shows afterwards is not.

A student can delete all of this at once. [Deleting everything](../features/account.md#deleting-everything) says how, and what stays.

### Deleted text

SQLite normally only marks the place of a deleted row as free. The text stays in the file until something else needs the place. `connect` therefore sets `secure_delete`, which overwrites the text with zeros. The log beside the file can still hold the text until the log is emptied. That happens when the server stops. After a student deleted something it happens at once, through `for_good`. So not even a power cut brings it back.

Two places can still hold old text.

- **Backups.** Nobody deletes in them.
- **A file from before 29 December 2026.** What was deleted earlier was not overwritten. To remove it, stop the server, make a backup, and let SQLite write the file anew:

  ```sh
  uv run python -c "import sqlite3; db = sqlite3.connect('data/conversations.sqlite3'); db.execute('VACUUM'); db.close()"
  ```

## One connection and one process

`app/core/database.py` opens one connection when the server starts. The connection holds an exclusive lock until the server stops. A second program that opens the file gets "database is locked", even if it only wants to read.

The reason is the restart. When the server starts, it marks every unfinished question as interrupted, because it must never repeat paid requests by itself. A second server would do that to questions that are still running in the first one.

This rules out:

- two server processes on one `data/` folder, so also a web server with several worker processes
- looking into the database with another program while the server runs
- a copy of the database file while the server runs

Sessions of the private cards are in the memory of the same process. They would not survive a second process either. [One database file](../decisions/one-database-file.md) gives the reasons for the choice.

The notices can be changed from outside, for example by a scheduled job. `data/notices/writer.lock` lets one process write at a time.

## What is never stored

| What | Where it is instead |
| --- | --- |
| Passwords for BUFS | The student types them into the browser in the container. The server passes the keys on and does not read them. With `--own-chrome` they type them into their own Chrome, and nothing of it reaches the server. |
| The password of a Google account, and its name and email address | The student signs in on a page of Google. The app does not ask Google for the name or the address. |
| The number of a Google account, and the code and the token of a sign-in | They pass through the server once. Only a hash of the number stays. |
| The login for developer mode | It passes through the server once. The database has only a form of it that cannot be turned back. |
| Records from the student portal, e-Class, and the library | In memory, until the session ends |
| Questions and answers inside a private card | In memory, until the session ends |
| A timetable that was typed in | In memory, until the session ends |
| Files that a student attaches to a portal form or saves from it | They pass through the server in pieces. |
| Which notices fit a profile | In memory, for the last 500 sets of details. A hash stands for the details. |
| Public pages and files that were read for an answer | In memory for 15 minutes, [for every question](../decisions/copies-of-public-pages.md). Nothing there says who asked. An address from a chat is not among them. |

After a restart all of this is gone. [The private browser](private-browser.md) describes the sessions.

A research run uses a temporary folder whose name starts with `bufs-`. It is removed after the run.

## What the browser keeps

| Place | Name | Content |
| --- | --- | --- |
| Cookie | `bufs_browser` | A random secret for one year. A sign-in with Google puts a new one in its place. Scripts cannot read it. |
| Cookie | `bufs_google` | Two random values and the page to return to, while the student is at Google. It lasts 10 minutes and goes when they are back. Scripts cannot read it. |
| localStorage | `playground.lang`, `playground.theme`, `playground.mode` | Language, light or dark, student or developer view. On a server with a login for developer mode the server keeps the view. |
| localStorage | `playground.thorough` | Whether [the thorough search](../features/research.md#a-thorough-search) is switched on |
| localStorage | `playground.welcomeSeen` | The date in Korea when the student chose **Hide for today** in the [welcome tour](../features/chat.md#home-screen). Only a match for today hides it. |
| localStorage | `playground.examples`, `playground.hero`, `playground.intro`, `playground.scene` | What the home screen showed last, so the next visit shows something else |
| localStorage | `playground.menu.<section>`, `playground.menu.panel` | Which parts of the menu are open |
| localStorage | `playground.saved` | Saved notices and up to five earlier versions of their titles, deadlines and later steps. They stay in this browser. |
| localStorage | `playground.seen` | Which notices are no longer new |
| localStorage | `playground.calendar` | The last calendar, to draw it at once |
| localStorage | `playground.closingDismissed` | Which closing dates were put away today |
| sessionStorage | `playground.noticeTab`, `playground.noticeFilter` | The open tab and the filter of the notices |
| sessionStorage | `playground.send.<path>`, `playground.send.<path>.cards` | A question on its way, so that a reload does not lose it. It is removed when the server has it. |
| sessionStorage | `playground.signIn` | What the student was writing when they left for the sign-in with Google, or when they signed in in another tab. It is removed when the page is back. |

Every name in localStorage and sessionStorage starts with `playground.`. A changed prefix would make every student lose saved notices and choices.

The private cards keep nothing in the browser. With `--own-chrome` the extension remembers the number of its sign-in window for e-Class and the library until Chrome closes. While the student has a page of the portal to themselves, it leaves the note `bufsTheirs` in the sessionStorage of that tab, so that the page may print. It goes with the tab.

Whoever has the cookie has the chats. With accounts this ends with the sign-out or after 90 days, and a student who loses the cookie signs in again and finds everything. Without accounts a student who deletes the cookie cannot reach the old chats again, and they stay in the database.

## Back up or move `data/`

1. Stop the server. A clean stop also moves the latest changes into the database file.
2. Copy the whole folder. If `data/conversations.sqlite3-wal` is still there, copy it together with the database.
3. If `NOTICES_HOME` or `CALENDAR_HOME` is set, copy those folders too.
4. To move, put the copy into the new project folder as `data/`, then start the server there.

The folder holds the chats and profiles of students. Treat a copy like the original, and never hand it on.

## Change a table

There is no migration tool. The server compares the table with the code at each start and adds what is missing. `goal`, `notice`, `usage`, `plan_progress`, `plan_dates` and `retry` came into `turns` in this way.

1. Add the column to the `CREATE TABLE` statement, for new databases.
2. In the same `__init__`, add it to the check that reads `PRAGMA table_info(turns)` and runs `ALTER TABLE`. The column must allow no value.
3. Let every reader accept an old row without the value. `stored_notices` in `app/features/chat/conversations.py` shows this for an older form.
4. Add a test that removes the column, opens the database again, and reads an old chat. `tests/features/chat/test_conversations.py` has two such tests.

A new table needs only `CREATE TABLE IF NOT EXISTS`. If its rows belong to a run, remove them where a chat is deleted.

Do not rename or remove a column. An older version of the app could then no longer open the file. The JSON in `data/notices/state.json` and `data/calendar/state.json` refuses unknown names, so there an older version cannot read a file with a new field.

## Data of the evaluations

An evaluation never touches `data/`. Each batch has its own `evaluation.sqlite3` in `output/evaluations/<run>/`, with the same tables. See [Run an evaluation](../how-to/run-an-evaluation.md).
