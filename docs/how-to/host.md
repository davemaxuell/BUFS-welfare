# Host the service

This page is for a server that other people can reach. Hosting it has not been tried yet with real students. Start with a small supervised trial.

For the trial with fictional records, follow [Test on Railway](railway.md). The setup below supports real private sign-ins on a host that can run the separate browser containers.

## What the server needs

| Need | Why |
| --- | --- |
| One computer that stays on, with the programs from the [README](../../README.md#set-it-up) | The app is one process. It has no second server that could take over. |
| Docker with the Linux engine on the same computer | The app starts a container for each private sign-in. Each may use 1 GB of memory. Without Docker only the public questions work. |
| A host name with an HTTPS certificate, and a proxy that uses it | The app itself speaks only HTTP. |
| A disk that stays after an update | `data/` holds the chats, the profiles, the notices and the dates. |
| Access to the internet, from a country that BUFS answers | The app asks Gemini and reads the university's sites. BUFS does not answer servers in [Singapore or the Netherlands](../decisions/railway-trial.md#decision), for example. |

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

**Choose what a day may cost.** Without another choice one student can cost 1 dollar a day and all students together 5 dollars. Six measured public questions cost [0.16 dollars on average](../decisions/research-team.md), so that is about six questions for one student and thirty for all. A [bar under the chat box](../features/chat.md#what-is-left-today) shows students about how many are left. `BUFS_DAILY_USD_PER_STUDENT` and `BUFS_DAILY_USD` change the amounts. A new [roadmap](../features/roadmap.md#limits) costs about three times as much. Each student can have one a day, and all of them together can cost 2.50 dollars of the 5. `BUFS_DAILY_ROADMAPS_PER_STUDENT` and `BUFS_DAILY_USD_ROADMAPS` change that. [The amount for one day](../features/research-reliability.md#the-amount-for-one-day) says what counts and what goes on when it is used up.

**Let students sign in.** [Let students sign in with Google](sign-in-with-google.md) has the steps. Without it everybody who knows the address can ask, and somebody who deletes the cookie begins with a new amount for the day. With it a student needs a Google account, but it need not be one of a BUFS student. So the amount for all students together also limits what strangers can cost you. If they use it up, students must wait until midnight.

**Choose a login for developer mode.** Set `BUFS_STAGING_PASSWORD` to a long random password, and `BUFS_STAGING_USERNAME` if it should not be `tester`. Whoever turns on [developer mode](../features/account.md#developer-mode) with them can ask without a limit for the day, so keep them from students. They do not close the site. Without a password nobody can turn developer mode on.

**Say whom a student can ask.** Put a name and an address into `BUFS_CONTACT` in `.env`. The privacy page at `/privacy` shows it to everybody.

**Run one server process only.** The process locks the database, so a second one does not start. Running questions and private sessions live in its memory. Do not start several workers of a web server, and do not open the database with another program while the server runs.

The app has no program that starts it again after a crash or a reboot. Use the one of your system.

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
- Use a Gemini key of a project with billing. [Google's terms](https://aistudio.google.com/docs/terms) say only for paid use that the text does not improve their products. Without billing, people at Google may read it. The privacy page speaks of paid use.
- With a key for Tavily, read [its terms](https://www.tavily.com/terms) and its [rules of use](https://www.tavily.com/acceptable-use-policy). Everybody who uses the app has to keep to these rules too. The app has no page yet that says so.
- With [SearXNG](set-up-searxng.md), decide whether you accept [its risk](../decisions/searxng.md#what-it-costs). Google has not agreed to these searches.
- Only people who are 18 or older may use it. The same terms ask for it, and they forbid an app that younger people are likely to use. Our pages say 18, but nothing checks it.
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
