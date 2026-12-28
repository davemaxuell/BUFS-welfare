# One database file

29 December 2026. In force. The choice itself is older than this record.

## Situation

The service must keep chats, answers, their pictures and student profiles after a restart. It runs on one computer. A question takes up to 210 seconds, most of which is waiting for Gemini and for websites. The database has little to do.

## Decision

Everything of this kind is in one SQLite file, `data/conversations.sqlite3`.

- `connect` in `app/core/database.py` opens it. The app calls it once, in `lifespan` in `app/main.py`, and hands the connection to `Profiles` and `Conversations`. Each of them creates and owns its tables.
- The connection locks the file for itself (`locking_mode = EXCLUSIVE`). A second server that starts on the same file fails with "database is locked".
- All use of it happens on the event loop of the one server process.
- `evaluation/batch.py` opens files of its own in the same way, one for each batch. It never opens the file of the app.

Two kinds of data are not in it. The notices and the calendar dates are JSON files that the background tasks write. Private sessions stay in memory and are never saved.

## Reasons

At its start the server marks unfinished questions as interrupted. If a second server could open the file, it would interrupt questions that the first one is still working on. The lock prevents that, and a test in `tests/features/chat/test_conversations.py` proves it.

The queue and the private sessions are in memory too. So one process is the rule for more than the database.

These were the other choices.

- **A database server such as PostgreSQL.** It is one more program to install, protect and back up. It helps only when several processes write.
- **One file for each feature.** Chats and profiles are read together when a question starts. One file keeps one connection and one thing to back up.
- **JSON files for chats.** Each saved step would write the whole file again.

## What it costs

- One server process only. More computers do not make the service faster.
- While the server runs, no other program can read the file. Stop the server before you copy it.
- A slow query stops everybody for that moment, because it runs on the event loop.

## What would make us change it

- The service needs a second server process, for more students or to update without a pause.
- Saving makes other requests wait for a time that a student can notice. Measure this first.

Only the tables would not be enough then. The queue in `app/core/queue.py` and the sessions in `app/core/sessions/connections.py` need a shared place too.
