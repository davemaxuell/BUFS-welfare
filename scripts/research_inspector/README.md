# Research inspector

A local, read-only developer page that shows what one research run did and why it ended the way it did. It reads live chats from the running assistant and saved evaluation JSON files. It changes nothing.

## Run it

1. [Start the app](../../docs/how-to/run-locally.md) and open <http://127.0.0.1:7861> once. This gives your browser the `bufs_browser` cookie the chat server uses to tell chats apart. If your server has accounts, sign in there too.
2. In another window, run `uv run python -m scripts.research_inspector` in the project folder.
3. Open <http://127.0.0.1:7862> in the same browser. Use `127.0.0.1` for both pages. A cookie is shared across ports on one host name, but `localhost` is a different host name and gets no cookie.

Options: `--port 7862`, `--chat http://127.0.0.1:7861` (loopback only), `--root DIR` (repeatable, replaces the default folders).

## What it shows

Live lists your 50 newest chats. Files lists the JSON files that it can read in `output/` and `evaluation/recordings/`, or in the folders that you give with `--root`. This includes the `runs/` folder of each evaluation batch. Other JSON, such as a batch's `plan.json`, `summary.json` and `reviews/`, is left out. A file over 10 MiB is left out too. Open a source, then a run. Each run has six sections.

- Overview. The question, the interpreted goal, and "Why it ended this way" with one line per cause. Each line links to the records it rests on. Unresolved checks and leads are listed below it.
- Timeline. One lane per check with a mark per search, source and note. A table below holds the same rows.
- Records. Searches, sources (pages, documents, images) and notes, with the outcome of each.
- Steps. The agent's step lines, or its model turns when the file has them.
- Answer. The delivered answer, and a notice when the server replaced the agent's draft.
- Raw. The loaded JSON.

Click any chip or mark to open the record in the drawer with the records it is linked to. The address bar keeps the source, run, section and selection, so a link reopens the same view. Press `?` for the keys.

Each reason is marked "derived" when the inspector worked it out from the records, or shows the server's or evaluator's own words when it only repeats them. A value a source did not record reads "not recorded". An empty list that was recorded reads "none".

## Which files load

Search evaluation runs, recovery evaluations (new and older score shapes), research reports, search baselines, and the single-run files of an evaluation batch. A file of another kind is not listed. If you open one by its address, the page names its top-level keys and does not guess.

## What it never does

It never writes a file, starts or stops a run, reads the chat database, calls a model, or contacts anything but loopback. It asks the chat server for three read-only endpoints (`/api/conversations`, `/api/messages/{id}`, `/api/runs/{id}/research`) and forwards only your `bufs_browser` cookie, so you see only your own chats. Saved files are opened by catalog key, never by a path from the request. The page refuses foreign host names and cross-site requests, and has a content security policy that allows only its own scripts. It uses the style, the fonts and the answer renderer of the chat page, from `app/frontend/styles/`, `app/frontend/assets/fonts/` and `app/frontend/features/chat/`.

## Tests

```sh
uv run pytest tests/scripts
```

Run them also after a change to a file that the inspector shares with the chat page.

They use the real saved files, a real chat server with a scripted research driver, and local Chrome. Without Chrome the browser test is skipped. Set `INSPECTOR_SHOTS=<folder>` to save screenshots of the main views in light and dark at 1440 and 1024 pixels wide.

## Limits

- Live chats list the 50 newest, the chat server's own limit.
- Older files record fewer facts. The page says so instead of filling the gap.
- Reasons marked "derived" replay the current production rules. A run saved under older rules can differ from what happened then.
- Colour is never the only signal. Good and critical tones are hard to tell apart for some colour-blind viewers, so each carries an icon and a word.
