# Run it on this computer

Do the setup in the [README](../../README.md#set-it-up) first.

Only one server can run at a time, because it locks its database. If a second one does not start, stop the first one.

## Start on Windows

1. Start Docker if you want to try the private sign-ins. Without Docker, `start.bat` says so and goes on. The public search still works.
2. Run `start.bat` in the project folder. It builds four images for the private sign-ins, starts the server and opens the page in your browser. The first build takes some minutes.
3. To stop the server, press Ctrl+C in its window.

`start.bat` switches the scope check off, so the assistant also answers questions that have nothing to do with student life. This is for development only.

## Start on any system

```sh
uv run python -m app.main
```

Open <http://127.0.0.1:7861/>. Only this computer can reach that address. The scope check is on. Private sign-ins need the images, so build them once with the commands in [Change a container](change-a-container.md#build-the-images).

`uv run python -m app.main --help` lists the options. [Settings and limits](../architecture/settings-and-limits.md) explains them.

## Know what costs money

| What happens | Cost |
| --- | --- |
| The page is open, no profile is saved | Free |
| The page is open, a profile is saved | **Paid**, a small request when there are notices that were not compared with this profile yet. It does not count toward the $1 a day below. |
| A question in the chat | **Paid** |
| The server is running | **Paid** when a new notice is judged, up to about $1 a day, and when the academic calendar is read each month |
| A question in the student portal card or the e-Class card | **Paid** |
| The library card and the timetable buttons | Free |
| The tests | Free |

The amount for the notices is `DAILY_BUDGET_USD` in `app/features/notices/_state.py`. To cap one question, start the server with `--max-usd`.

## Try the private cards without an account

```sh
uv run python -m app.main --portal-demo --open
```

The cards then show a made-up student. They need no Docker and no account. The chat itself still asks Gemini, so a question is **paid**. On Windows you can also set `BUFS_PORTAL_DEMO=1` before you run `start.bat`. It then builds no images.

## Find the saved data

Everything that the server saves is in `data/`. [Saved data](../architecture/data-and-storage.md) describes each file. To start with empty chats, stop the server and rename that folder. `NOTICES_HOME` and `CALENDAR_HOME` put the notices and the dates somewhere else.

Never copy `data/` or `.env` to another person. They hold chats and keys.
