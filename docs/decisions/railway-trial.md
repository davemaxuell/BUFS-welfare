# A trial on Railway

29 December 2026. In force for the trial.

## Situation

Fewer than fifteen students are expected to try the service at different times. The project already has [one database file](one-database-file.md) and an in-memory queue. Private sign-ins normally need [a separate container](private-browser-in-a-container.md) for each session.

## Decision

Use one web service, one chat slot and a persistent disk for SQLite and the two sets of background files. The existing Python server serves the page. The image includes Chromium for public research and Node for the document reader. The Railway CLI can upload the app without a Git remote.

Use a shared trial password over HTTPS to limit who can start paid work. Each browser keeps its own cookie. Anyone with the password can use the trial, so rotate it when the group changes. Railway checks only the public health endpoint. Set the build and deployment options on the service itself because Railway has deprecated its single-service configuration file.

Use `--sample-records` in this image. The portal's local demo normally drives a browser through fictional pages. In the local Docker check, its sandbox could not start with the standard container settings. The trial uses the existing fictional rows and the same review step. The separate sign-in images and their security settings stay unchanged.

**Added on 30 December 2026: the server may sleep, and a cron job wakes it.** The owner wants the server to sleep while nobody uses it. The checks of the notices stay in the server, because they write to its volume. The cron job only opens `/healthz` once an hour from a public image, so there is no second copy of the code or the keys. A cron job that does the checks itself would need a database that both services can reach. Several copies of the server would need that too, and also a shared queue and shared sign-ins. Fewer than fifteen students do not need it.

**Added on 31 December 2026: e-Class and the library are real.** The image also starts with `--own-chrome`. Testers sign in with [their own Chrome](own-chrome-extension.md), so these two cards need no Docker, and BUFS does not have to answer this server. The student portal keeps its sample rows. The records of a tester now pass through the memory of the server in Singapore, and the texts of e-Class go to Gemini. Nothing of them is saved. A tester without the extension no longer sees made-up records on these two cards. The owner chose this before anybody had tried this version with a real account.

**Added later on 31 December 2026: the student portal is real too.** Our extension [lends the server one window](lent-chrome-window.md) of the tester's Chrome. The image now also holds the program of Playwright that works in this window. It needs no browser of its own for that. The sample rows stay in the image. They come back when `--own-chrome` is taken out. The text of the portal pages that a question needs passes through the server in Singapore and goes to Gemini with names and numbers hidden.

## What it costs

There is a pause during deployment. A restart ends private sessions. The first visitor after a sleep waits, and may see an error once. The trial cannot check the containers of the three cards. A separate database would add a second service while the queue and sessions would still belong to one process.

The [trial guide](../how-to/railway.md) explains access and costs. Revisit this choice before people without the trial password can use it, or when one process can no longer handle the load.
