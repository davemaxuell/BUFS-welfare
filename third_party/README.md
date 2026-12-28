# Other projects

Whole copies of other projects that somebody needs beside this one. Git ignores everything in this folder except this page. The app never imports anything from here. The packages that the app uses are named in `pyproject.toml`.

## browser-use

The folder `browser-use/` is a checkout of [browser-use](https://github.com/browser-use/browser-use). It is a Git repository of its own, with its own history and with local changes to its `pyproject.toml` and its `uv.lock`. Until December 2026 the service ran in the environment of this checkout. It is kept so that nothing of that time is lost. You may not have it, and you do not need it. Only the way back to the old structure needs it, on the computer where the app was before that month.

- **Never share or upload this folder.** It may still hold an old `.env` with real keys. The keys of the service belong in the `.env` of the project folder.
- Do not change it for the service. A change here has no effect on the app.
- Do not add it to the Git of this project.

The app takes browser-use from GitHub, at the commit that `pyproject.toml` names. [The project owns its environment](../docs/decisions/own-project.md) says why.

## Take a new version of browser-use

The browser agent and most requests to Gemini go through this package, so a new version can change answers.

1. In `pyproject.toml`, change `rev` under `[tool.uv.sources]` to the new commit. Correct the comment above it.
2. Run `uv lock`. If the new version needs a package that is newer than the day in `exclude-newer`, move that day or give the package its own line in `exclude-newer-package`.
3. Run `uv sync` and look at what changed in `uv.lock`.
4. Run all tests with `uv run pytest -n 4`. `tests/research/test_goals.py` and `tests/integration/test_reader_integration.py` use the real process of the browser agent.
5. [Run an evaluation](../docs/how-to/run-an-evaluation.md). It is paid. No test can tell whether the answers are still good.
6. Add a line to the [changelog](../CHANGELOG.md).

## Add another project

Prefer a package in `pyproject.toml`. If you need a whole copy, put it in a folder here, and say on this page what it is, why it is here and whether it holds something private.
