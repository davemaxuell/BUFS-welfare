# Saves that do not wait for the disk

2 January 2027. In force.

## Situation

[One database file](one-database-file.md) says to measure how long a save makes other students wait. We replayed a published test question on the hard disk of the owner's computer.

- One question saves 104 times. After each save SQLite waited until the disk had it, and the whole server waited along. Nobody else got an answer in that time.
- On a quiet disk this was about 2 seconds for each question. On a busy disk it was 28 seconds, and a single stop took up to 4 seconds.
- The notices are in one JSON file, and every change writes the whole file. Each of these saves stopped the server for 0.02 seconds on a quiet disk and for 0.7 seconds on a busy one.

## Decision

1. **A save in the database no longer waits for the disk.** `connect` in `app/core/database.py` sets `synchronous = NORMAL`. SQLite then waits only when it empties its log into the file.
2. **What a student deletes still waits.** `for_good` in the same file empties the log at once. Chats, topic watches, the profile and a sign-in are deleted with it.
3. **The notices are saved in a thread.** The file still waits for the disk, but the server goes on.

## Reasons

We replayed 31 questions with the old and the new version in the same minutes. That is about as many as the [limit for a day](../architecture/settings-and-limits.md#options-of-the-server) allows for everybody together. The disk was quiet.

| What | Before | After |
| --- | --- | --- |
| The server stands still in all | 64 s | about 1.5 s |
| Stops of more than 0.02 seconds | 807 | 5 or 6 |
| The longest stop | 0.4 s | 0.3 s |
| The server stands still while eight notice boards are saved | 0.17 s | not at all |

The stops that are left are the moments in which SQLite empties its log.

A power cut can now undo the last seconds. That is bearable for a question or a step of an answer. It is not for a deletion, because the student was told that it is gone.

These were the other choices.

- **The database in a thread of its own.** Every save would need an `await`. Much of the code relies on nothing happening between a check and the save after it, for example that a student has not deleted everything meanwhile.
- **Fewer saves.** The steps are what a student sees after a reload, and each amount counts for the limit of the day.
- **No waiting at all** (`synchronous = OFF`). A power cut could then damage the file.

## What it costs

- After a power cut the last questions and answers can be missing. A server that crashes or is stopped loses nothing.
- New code has to delete with `for_good`. An ordinary save works too, and nobody would notice the difference before a power cut.
- Deleting a chat takes about 0.1 seconds on that disk.

## What would make us change it

- The stops that are left become long enough to notice, for example because the file is on a slow network disk. `wal_autocheckpoint` makes them shorter and more frequent.
- The service needs a second server process. Then see [One database file](one-database-file.md#what-would-make-us-change-it).
