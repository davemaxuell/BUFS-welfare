# Check a change

Every test is free. The tests use a made-up key, no saved chats and no outside network.

1. Run the tests of what you changed. The tables below name them.
2. Run the quick tests of the whole project.
3. Before you hand over a large change, run everything.

## Run the tests of what you changed

Put the folders of the right row after `uv run pytest`, for example:

```sh
uv run pytest -n 4 tests/features/notices tests/e2e/notices
```

`-n 4` runs four tests at the same time.

### A feature

A feature has its tests in `tests/features/<feature>` and the tests of its part of the page in `tests/e2e/<feature>`. These folders are for the code in `app/features/<feature>/` and for the scripts and styles in `app/frontend/features/<feature>/`. After a change in a style sheet, run `tests/architecture/test_styles.py` too. Some features are used by other code, so they need more.

| You changed | Run also |
| --- | --- |
| `app/features/profile/` | `tests/features/chat tests/research tests/features/student_portal` |
| `app/features/notices/` | `tests/features/chat tests/research tests/e2e/academic_calendar` |
| `app/features/student_portal/container/catalog.py` | `tests/research` |
| `commands.py` of a private card, or a new command | `tests/core` |
| `app/frontend/features/chat/answer-view.js` or `app/frontend/features/chat/answer-view.css` | `tests/scripts` |
| `app/frontend/features/chat/skills.js` | `tests/research/test_skills.py tests/e2e/account` |
| `app/frontend/features/chat/wait-progress.js` | `tests/research/test_roadmap.py`, if you changed the parts of a roadmap, and `tests/research/test_office.py`, if you changed the step for the office |
| `app/frontend/features/research/` | `tests/features/chat tests/e2e/chat`. This folder has no tests of its own page part. |

### The page

| You changed | Run |
| --- | --- |
| `app/frontend/components/`, `app/frontend/start.js`, `app/frontend/index.html` | `tests/architecture tests/e2e tests/features/chat`. Every feature uses these files. |
| `app/frontend/components/sign_in/` | `tests/core tests/features/library tests/e2e/student_portal tests/e2e/eclass tests/e2e/library tests/e2e/timetable` |
| `app/frontend/features/home/` | `tests/e2e/notices tests/e2e/academic_calendar tests/e2e/chat tests/e2e/profile tests/e2e/student_portal tests/e2e/library` |
| `app/frontend/styles/` | `tests/architecture tests/e2e tests/features/chat tests/scripts` |

### Shared parts of the server

| You changed | Run |
| --- | --- |
| `app/core/sessions/`, `app/core/browser/` | `tests/core`, and `tests/features/` and `tests/e2e/` of `student_portal`, `eclass`, `library` and `timetable` |
| `app/extension/`, `app/core/browser/own_chrome.py`, `app/core/browser/lent_window.py`, `app/features/student_portal/own_chrome.py`, `app/frontend/components/sign_in/own-chrome.js` | `tests/architecture/test_extension.py tests/core/test_own_chrome.py tests/core/test_lent_window.py tests/features/student_portal/test_own_chrome_reader.py tests/integration/test_own_chrome.py tests/integration/test_own_chrome_portal.py`. The last two load the extension into Chrome. |
| `app/core/web_policy.py` | `tests/architecture tests/core tests/features/account tests/features/chat tests/features/profile tests/features/student_portal tests/research tests/scripts` |
| `app/config.py` | `tests/architecture tests/core tests/features/library tests/features/student_portal tests/research tests/e2e/profile tests/scripts` |
| `app/core/database.py` | `tests/core tests/features/account tests/features/chat tests/features/profile tests/features/student_portal tests/features/library tests/research tests/evaluation tests/scripts` |
| `app/core/saved_files.py` | `tests/core/test_saved_files.py tests/tools/test_offices.py tests/tools/test_scholarships.py tests/features/notices tests/features/academic_calendar` |
| `app/core/queue.py` | `tests/features/chat` |
| `app/core/spending.py`, `app/core/misuse.py`, `app/core/developer.py` | `tests/core tests/features tests/research tests/e2e/chat/test_daily_limit_ui.py tests/e2e/chat/test_misuse_block_ui.py tests/e2e/account/test_developer_mode_ui.py` |
| `app/core/ai/` | `tests/research tests/features tests/tools tests/evaluation tests/scripts` |
| `app/core/clock.py`, `app/core/figures.py`, `app/core/dates.py` | `tests/core/test_dates.py tests/features tests/research` |
| `app/core/personal_data.py` | `tests/features/student_portal tests/tools`. It is also in an image. See [below](#images). |

### The research and the readers

| You changed | Run |
| --- | --- |
| `app/research/` | `tests/research tests/features/chat tests/features/academic_calendar tests/evaluation tests/scripts tests/integration/test_reader_integration.py` |
| `app/research/agents/goals.py` | `tests/research tests/features/chat tests/features/profile tests/features/library tests/features/student_portal tests/e2e/chat tests/e2e/profile tests/evaluation tests/scripts` |
| `app/tools/` | `tests/tools tests/research tests/features/eclass tests/features/student_portal tests/features/academic_calendar tests/features/chat tests/evaluation tests/integration/test_reader_integration.py` |

### Images

| You changed | Run |
| --- | --- |
| A file in a `container/` folder, `bridge.py` of a card, `app/core/browser/bridge.py`, `app/core/personal_data.py`, `app/core/sessions/failures.py`, or a sign-in image in `infrastructure/docker/` | First [raise the tag](change-a-container.md#raise-a-tag) if a file in the image changed, and [build the images](change-a-container.md#build-the-images). Then run `tests/architecture`, the tests of the card, and `tests/integration`. |
| `infrastructure/docker/railway/`, `railway.toml`, `.railwayignore` or `.dockerignore` | [Build the trial image and check it offline](railway.md#check-locally). |

A change in `app/core/browser/container/` concerns e-Class and the library. Without new images the last tests check the old code, or they are skipped.

### Everything else

| You changed | Run |
| --- | --- |
| `app/main.py`, an import, a new folder or a moved file | `tests/architecture tests/core` |
| A document | `tests/architecture/test_documents.py` |
| `start.bat` | `tests/architecture/test_containers.py` |
| `evaluation/` | `tests/evaluation tests/scripts tests/features/timetable` |
| `scripts/` | `tests/scripts tests/architecture`. `scripts/check_majors.py` has no test. |
| `pyproject.toml` or `uv.lock` | Everything |

If your file is in no row, search for its name in `tests/`.

## Choose the quick ones

```sh
uv run pytest -n 6 -m "not browser and not docker"
```

These are about 3,600 of about 4,600 tests. They take one to three minutes with six workers.

The whole suite takes a long time, because the other tests open Chrome or start containers. Run it before you hand over a large change.

```sh
uv run pytest -n 4
```

| Kind | Needs | If it is missing |
| --- | --- | --- |
| Quick tests | Python. Some also need Node.js. | Some tests of the document reader fail without its Node package. |
| `browser` | Google Chrome. It runs without a window. | Some are skipped and some fail. |
| `docker` | Docker with the images from [Change a container](change-a-container.md#build-the-images). They run without a network. | They are skipped. |

A skipped test proves nothing. `uv run pytest -rs` lists the skipped tests with the reason.

### Failures that are known

One test still fails. Keep its check in place.

| Test | Why it fails |
| --- | --- |
| `test_every_response_carries_the_protective_headers_and_the_page_has_the_chat_policy` in `tests/scripts/test_research_inspector.py` | The page policy of the inspector lacks `frame-src`, which the chat page has. |

Some browser tests wait for the page and can fail on a busy computer. Run such a test alone before you look for a mistake. `test_nothing_leaves_while_the_agent_fills_in` in `tests/features/student_portal/test_portal_network.py` is different. It fails now and then, more often under load, and each time it shows [a real gap in the protection](../features/student-portal-access.md#filling-in-a-form-together).

A new test that opens Chrome needs the mark `@pytest.mark.browser`. If most tests of a file do so, the file has one line for all of them, `pytestmark = pytest.mark.browser`. The quick run then leaves out the whole file.

## Check the style

```sh
uv run ruff check --no-fix .
uv run ruff format --check .
```

`--no-fix` is needed because `ruff` otherwise changes your files. Two older remarks with the code `ASYNC110` are known.

## Look at the page

[Start the app](run-locally.md) and use what you changed, in Korean and in English, in light and in dark, and in a narrow window.

To draw every form of an answer without a server, run this command. It needs Node.js and Chrome, opens no window, and writes screenshots to the folder.

```sh
node tests/features/chat/answer_view/browser-check.mjs --shots output/answer-presentation
```

## Check a prompt

No test can tell whether Gemini still answers well. If you changed a prompt, [run an evaluation](run-an-evaluation.md).
