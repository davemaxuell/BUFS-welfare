# Tests by kind

29 December 2026. In force.

## Situation

Before the restructuring the test files lay among the code. More than half of them imported something from another test file, so a change to one test could break many. Nothing said which tests need Chrome or Docker, and those take most of the time.

## Decision

**The folder says what a test is about.**

| Folder | Holds |
| --- | --- |
| `tests/core/`, `tests/features/`, `tests/research/`, `tests/tools/` | One part of the app on its own, in the same folders as in `app/` |
| `tests/evaluation/`, `tests/scripts/` | The programs for developers |
| `tests/e2e/` | The page in a hidden Chrome, by feature |
| `tests/integration/` | Several real parts together, such as an image, the live picture of a browser, or the browser agent's own Python |
| `tests/architecture/` | The project itself: imports, images, addresses and documents |

**The mark says what a test needs.** `browser` starts Chrome on this computer. `docker` needs Docker and a built image. A test without either is quick. The folder is not enough for this, because some tests of a feature start Chrome too, for example to try the guard of a sign-in window. `uv run pytest -m "not browser and not docker"` runs the quick ones.

**`tests/support/` holds what several tests need**, and no tests. A `conftest.py` in a folder brings these fixtures in.

| Fixture | Gives |
| --- | --- |
| `chrome` | A hidden Chrome and a server for local pages |
| `local_chrome` | The browser agent's own Chrome, away from real settings |
| `client` | The app with the address of the private cards. It fails if private input reaches the public research. |
| `web_records` | The app with a made-up student portal |

`tests/conftest.py` keeps every test free. It sets a made-up key, empty data folders and a guard against real requests to Gemini.

## Reasons

The other choice was one folder for each feature with all its tests inside. The slow page tests and the quick ones would then stand together. Tests beside the code were refused too, because `app/` is what Docker builds from and what a package would contain.

## What it costs

The tests of one feature are in two or three folders. For the library you run this.

```sh
uv run pytest tests/features/library tests/e2e/library tests/integration/test_my_library_container.py
```

Nobody checks that a mark is there. A test that starts Chrome without the mark runs with the quick ones. Tests that miss Docker are skipped, and a skipped test proves nothing.

## What would make us change it

People often forget the second folder of a feature and break its page. A short command for "all tests of one feature" would be the first step then, before a move.
