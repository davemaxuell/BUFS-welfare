# A trial on Railway

29 December 2026. In force for the trial.

## Situation

Fewer than fifteen students are expected to try the service at different times. The project already has [one database file](one-database-file.md) and an in-memory queue. Private sign-ins normally need [a separate container](private-browser-in-a-container.md) for each session.

## Decision

Use one web service, one chat slot and a persistent disk for SQLite and the two sets of background files. The existing Python server serves the page. The image includes Chromium for public research and Node for the document reader. The Railway CLI can upload the app without a Git remote.

Use a shared trial password over HTTPS to limit who can start paid work. Each browser keeps its own cookie. Anyone with the password can use the trial, so rotate it when the group changes. Railway checks only the public health endpoint. Set the build and deployment options on the service itself because Railway has deprecated its single-service configuration file.

Use `--sample-records` in this image. The portal's local demo normally drives a browser through fictional pages. In the local Docker check, its sandbox could not start with the standard container settings. The trial uses the existing fictional rows and the same review step. The separate sign-in images and their security settings stay unchanged.

## What it costs

There is a pause during deployment. A restart ends private sessions. The test cannot check university sign-in, portal navigation or forms. A separate database would add a second service while the queue and sessions would still belong to one process.

The [trial guide](../how-to/railway.md) explains access and costs. Revisit this choice before a test with real records or when one process can no longer handle the load.
