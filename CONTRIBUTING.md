# Contributing

This page says how to change the project so that the next person still finds their way. [AGENTS.md](AGENTS.md) holds the rules and the table of places. [README.md](README.md) holds the setup.

## The way of every change

1. **Find the place.** Look into the table [Where a change goes](AGENTS.md#where-a-change-goes), then read the page of the feature in `docs/features/`.
2. **Run the tests of that place** before you change something. You then know what was broken before you.
3. **Change one thing.** Move code in one commit and change behavior in another. A reader can check a pure move at a glance.
4. **Test it.** Run the tests of the feature and `tests/architecture`. [Check a change](docs/how-to/check-a-change.md) has the list.
5. **Update the documents** in the same commit. See [below](#document-your-change).
6. **Look at the page** if you changed something that a student sees. Check it in Korean and in English, in light and in dark, and in a narrow window.

## Add a new feature

Follow [Add a feature](docs/how-to/add-a-feature.md). It builds one small feature from the first file to the last test.

A feature is one folder with the same name in four places.

| Place | Holds |
| --- | --- |
| `app/features/<name>/` | Rules, addresses, prompts, storage |
| `app/frontend/features/<name>/` | Scripts and styles |
| `tests/features/<name>/`, `tests/e2e/<name>/` | Tests of the rules, and tests of the page |
| `docs/features/<name>.md` | One page that begins with the table "At a glance" |

Outside of these you touch only a few lines. They are the address in `app/main.py`, the tags in `app/frontend/index.html`, the call in `app/frontend/start.js`, the row in `tests/architecture/test_imports.py`, and the words of the page if you keep them in `app/frontend/components/words.js`.

If the feature signs a student in to a university site, follow [Add a sign-in card](docs/how-to/add-a-sign-in-card.md) too.

## Change an existing feature

- Read the page of the feature first. It names decisions that the code alone does not explain.
- Keep the public side of a feature stable. The table `PUBLIC` in `tests/architecture/test_imports.py` says what others use of it.
- When you replace something, move every caller and delete the old way in the same change. This project keeps no second way of doing the same thing.
- **Take care with names that are saved somewhere.** These are the columns of the database, the fields in the files of `data/`, the cookie `bufs_browser`, and the names in the browser's storage. A new name makes saved chats, profiles or notices disappear.
- Before you change a prompt, a limit or a rule that hides personal data, read the how-to page for it.

## Create something reusable

1. Write it in the feature that needs it.
2. When a second feature needs it, move it. A mechanism of the server goes to `app/core/`, a reader of documents or pages to `app/tools/`, a part of the page to `app/frontend/components/`.
3. Name the module after what it does, such as `clock.py` or `personal_data.py`. A folder called `utils` tells nobody what is inside.
4. It must not know a feature. If it needs something from one, the caller passes it in.

Do not write something general for a second user who does not exist yet.

## Write tests

- `tests/features/`, `tests/core/`, `tests/research/`, `tests/tools/`, `tests/evaluation/` and `tests/scripts/` have the same folders as the code.
- `tests/e2e/` opens the real page in a hidden Chrome with made-up answers. `tests/integration/` needs an image or the browser agent's own Python.
- Write what a user can observe. The name of a test is a sentence, for example `test_a_notice_past_its_deadline_is_closed`.
- See a new test fail before you trust it. Take the change out, run it, and put the change back.
- Use only made-up students. No test asks Gemini, signs in anywhere, or reads `data/`.
- Put a helper that two test files need into `tests/support/`.

The marks `browser` and `docker` keep slow tests out of the quick run. [Check a change](docs/how-to/check-a-change.md#choose-the-quick-ones) explains them.

An evaluation is something else. It measures how good the answers of the real AI are, and it costs money. See [Run an evaluation](docs/how-to/run-an-evaluation.md).

## Manage dependencies

| Task | Do |
| --- | --- |
| Add a Python package | `uv add "name==version"`, or `uv add --group dev "name==version"` for a tool. Both change `pyproject.toml` and `uv.lock`. Commit both. |
| Install what the project needs | `uv sync` |
| Check the lock file | `uv lock --check` |
| Move to newer versions | Move the day in `exclude-newer` in `pyproject.toml`, run `uv lock --upgrade`, then run all tests |
| Take a newer browser-use | Change `rev` in `pyproject.toml`. See [third_party/README.md](third_party/README.md) |
| Add a package to an image | The `requirements.txt` in the `container/` folder, with an exact version. See [Change a container](docs/how-to/change-a-container.md) |
| Change the document reader's Node package | `app/tools/document_reader/node/package.json`, then `npm install --prefix app/tools/document_reader/node` |

Each new package is code that somebody must keep up to date. First look whether Python, Starlette or an installed package can do it. Never change the code of an installed package to fit the app.

## Document your change

- [AGENTS.md](AGENTS.md#keep-the-documents-true) lists which page belongs to which change.
- One page has one purpose. A how-to page gives steps, a feature page describes, a decision record says why.
- Write a decision record when there was a real alternative. [Decisions](docs/decisions/README.md) shows the form.
- Add a line to [CHANGELOG.md](CHANGELOG.md) when a student or the owner notices the change.
- Use short sentences and simple words. Many readers do not have English as their first language.

## Commit

- The first line says what the change does, in plain words, for example `Close a library notice at its hour`.
- Look at `git status` and `git diff --cached` before every commit. `.env`, `data/`, `output/` and real documents of students never go in. `.gitignore` keeps them out, and you check it.
- The repository stays on the owner's computer. Do not add a remote and do not push without the owner's word.
