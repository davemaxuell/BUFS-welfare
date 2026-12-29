# Host the service

This page is for a server that other people can reach. Hosting it has not been tried yet with real students. Start with a small supervised trial.

## What the server needs

| Need | Why |
| --- | --- |
| One computer that stays on, with the programs from the [README](../../README.md#set-it-up) | The app is one process. It has no second server that could take over. |
| Docker with the Linux engine on the same computer | The app starts a container for each private sign-in. Each may use 1 GB of memory. Without Docker only the public questions work. |
| A host name with an HTTPS certificate, and a proxy that uses it | The app itself speaks only HTTP. |
| A disk that stays after an update | `data/` holds the chats, the profiles, the notices and the dates. |
| Access to the internet | The app asks Gemini and reads the university's sites. |

The students need only a web browser.

## Prepare it

1. Do the setup in the [README](../../README.md#set-it-up).
2. [Build the images](change-a-container.md#build-the-images).
3. Put `.env` with the keys on the server. Let only the account of the service read it.
4. Put `data/` on the disk that stays. If the notices and dates belong on another disk, set `NOTICES_HOME` and `CALENDAR_HOME`. The database has no such setting.

## Start it

Set `BUFS_PUBLIC_ORIGIN` to the exact outside address. It must start with `https://` and have no path. Set it in the environment and not in `.env`, because `start.bat` does not look into that file.

```sh
export BUFS_PUBLIC_ORIGIN=https://assistant.example.edu
export PORT=7861
uv run python -m app.main --max-usd 0.5
```

With this address set, the server listens on every network of the computer. It accepts requests only for that host name, and the cookie travels only over HTTPS. Do not use `--no-scope-check`. Choose `--max-usd` yourself. It is a limit for one question, and the value here is only an example.

**Choose what a day may cost.** Without another choice one student can cost 1 dollar a day and all students together 5 dollars. Six measured public questions cost [0.16 dollars on average](../decisions/research-team.md), so that is about six questions for one student and thirty for all. `BUFS_DAILY_USD_PER_STUDENT` and `BUFS_DAILY_USD` change the amounts. [The amount for one day](../features/research-reliability.md#the-amount-for-one-day) says what counts and what goes on when it is used up.

**Say whom a student can ask.** Put a name and an address into `BUFS_CONTACT` in `.env`. The privacy page at `/privacy` shows it to everybody.

**Run one server process only.** The process locks the database, so a second one does not start. Running questions and private sessions live in its memory. Do not start several workers of a web server, and do not open the database with another program while the server runs.

The app has no program that starts it again after a crash or a reboot. Use the one of your system.

## Let in only invited students

For a first trial, close the door with an invitation code. Nobody guesses a random one:

```sh
uv run python -c "import secrets; print(secrets.token_hex(5))"
```

1. Put the code into `BUFS_INVITE_CODE` in `.env` and start the server again.
2. Give the code to the students you invite. Each of them types it once in each browser.
3. To end the trial, or if the code got around, set another one and start the server again. Everybody then needs the new code. They can still read the privacy page and delete what is saved about them.

The code does not say who somebody is, and a student can pass it on. [The invitation code](../features/account.md#the-invitation-code) explains the rest.

## Set up the HTTPS proxy

A proxy in front of the server must do these things:

- Keep the `Host` and `Origin` headers as they are.
- Pass on streamed answers at once, without collecting them.
- Allow WebSocket connections on `/api/portal/display` and `/api/portal/files`.
- Allow eight minutes for a private request. One request can wait 300 seconds for the sign-in and then read records for 170 seconds.
- Write no request bodies to a log, and record no sessions.

Block the port of the server for everybody but the proxy.

## Back it up

| What | How |
| --- | --- |
| `data/` | Stop the server first, then copy the whole folder. [Saved data](../architecture/data-and-storage.md#back-up-or-move-data) has the steps. If you set `NOTICES_HOME` or `CALENDAR_HOME`, copy those folders too. |
| `.env` | It holds the keys. Keep the copy where you keep passwords, and apart from the copy of `data/`. |

Neither of them is in Git. The images need no backup, because you can build them again. Private sessions are never saved.

A copy of `data/` holds the chats and profiles of real students. Protect it like the original, and decide how long you keep it. A student who deletes everything is still in it.

## Before you invite students

- Keep the Docker engine private. Whoever can reach it controls the server.
- Separate the browser agent from Docker, from the keys and from private files. Its Python code can read files of the account that runs it. The app does not separate it for you.
- Decide about the usage data that the package browser-use sends to its makers. The server does not switch it off. `ANONYMIZED_TELEMETRY=false` in the environment does, and then the privacy page no longer names the package.
- Use a Gemini key of a project with billing. [Google's terms](https://aistudio.google.com/docs/terms) say only for paid use that the text does not improve their products. Without billing, people at Google may read it. The privacy page speaks of paid use.
- Invite only people who are 18 or older. The same terms ask for it, and they forbid an app that younger people are likely to use. Our pages say 18, but nothing checks it.
- Set a limit for the month as well, on the Spend page of AI Studio. It reacts [after about 10 minutes](https://aistudio.google.com/docs/billing), so it is a second limit and not the first.
- Compare a real record with the answer of the card, together with a student who agrees. See [Access and privacy](../features/student-portal-privacy.md#before-a-student-trial-with-real-records).
- Ask the library's staff to allow the address of the server. The library limits requests, and all students share one address.
- Know what the logs hold. The app writes [no question and no answer](../features/account.md#what-the-log-holds) into its log. The proxy and the hosting company have logs of their own, usually with the addresses of the visitors.
- Read the privacy page and complete it, in `app/frontend/features/account/privacy.html` and in both languages. It cannot know which company hosts the server and in which country, how long the proxy keeps its logs, and how long you keep backups. No lawyer has checked the text.
- Tell the students where that page is. Chats and profiles stay on the server until a student deletes them.
- Think about the load. Two questions run at the same time and eight wait. The next one is refused. `--workers` and `--queue-size` change this.
- Start with made-up records. Ask whether students could act on the answer and whether it was worth the wait.

## Update it

1. Choose a time when few students are active. Every private session ends with the restart, and unfinished questions are marked as interrupted.
2. Stop the server and back up `data/`.
3. Get the new version and run `uv sync`. If the document reader changed, run the `npm` command from the [README](../../README.md#set-it-up) again.
4. Build the images again. Whoever changes a file in an image must [raise its tag](change-a-container.md#raise-a-tag), or the server can go on with the old one.
5. Start the server.
