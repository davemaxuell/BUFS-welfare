# Bare names for three tools

29 December 2026. In force.

## Situation

When a page needs a click, a browser agent works on it. The agent writes Python code, and browser-use runs that code in a process of its own. The prompt in `app/research/agents/goals.py` tells the agent to write `import web_tools as wt, document_reader as dr`. Both readers note what they read with a third module, `reader_events`.

So these three must be importable in that process, under exactly these names. Nothing else of the project should be. Before the restructuring, the whole folder of the service was on the path of that process, so the agent could import the server's modules too.

## Decision

- `document_reader`, `web_tools` and `reader_events` stand in `app/tools/`, and **everybody** imports them by these bare names, the server and the tests too.
- `_browse` in `app/research/run.py` puts only `app/tools/` on the path of the agent's process.
- `uv sync` also puts only `app/tools/` on the path of the environment (`dev-mode-dirs` in `pyproject.toml`). The agent's process uses the same environment. The server finds `app`, because it starts in the project folder.
- These three import nothing from `app`. All other tools are for the server and are imported as `app.tools.<name>`.

## Reasons

The code of the agent comes from a model that reads web pages, and a page can try to mislead it. browser-use gives its process no keys. But `app/core/ai/model.py` loads `.env` when it is imported. If the agent could import `app`, one line would bring the keys in.

This is a precaution, not a wall. The process runs under the same account and can still read files. [Host the service](../how-to/host.md#before-you-invite-students) says what a public server needs.

One name for everybody matters too. A module that is imported under two names is loaded twice, and an error raised by one copy is not caught by the other.

These were the other choices.

- **Import `app.tools.web_tools` everywhere.** The agent's process would then need the project folder on its path, with everything in it.
- **A separate package for the readers.** It would need its own `pyproject.toml` and version for code that only this project uses.

## What it costs

- Two ways to import from one folder. The tests in `tests/architecture/test_imports.py` name each wrong one.
- A new file in `app/tools/` must not have the name of a module of Python itself, or it would hide that module. The same test checks this.
- The names are part of a prompt. Changing one changes what the agent is told.

`tests/research/test_goals.py` starts the real process. It imports the two readers and expects `import app` to fail.

## What would make us change it

The browser agent runs in a container of its own. The image would then decide what it can import.
