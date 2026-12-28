# The restructuring of December 2026

This page says what was done on 28 and 29 December 2026, how it was checked, and what was left open. For the structure of today, read [Architecture](../../architecture/overview.md). For the reasons, read [One application with a folder for each feature](../../decisions/modular-monolith.md). The [README](../../../README.md#find-your-way) shows the folders, and [Add a feature](../../how-to/add-a-feature.md) shows how the next one is made.

| Page | What it holds |
| --- | --- |
| [Old and new places](old-and-new-places.md) | Where each old file is now |
| [Checklist](checklist.md) | The ten phases of the work, with what each one ended in |
| [`decision-log.tsv`](decision-log.tsv) | Each decision with its reason, its evidence and its result, in the order of the days. The paths and the commit numbers in it belong to a temporary working copy that no longer exists. |

## The goal

The owner wanted a project that a new developer or an AI agent understands quickly, with room for new features, and without any change for students.

## What was wrong before

- All code lay in one folder, `playground/`. It held 29 Python modules and 95 test files side by side, next to the packages of the features.
- `server.py` and `run.py` held the addresses, the research run, the chat and the start of the server together.
- e-Class and the library used the container code of the student portal, and the library image contained code of e-Class.
- One script, `playground.js`, drew most of the page.
- The app had no list of its own packages. It ran in the environment of a changed browser-use checkout, and its keys lay in there.
- The project had no Git repository, and no file told a new developer where to begin.

## How it was done

1. **Audit.** Every file got a place in a table before anything moved.
2. **A way back.** A full copy of the project, with a checksum for each file.
3. **A measure.** 3,470 tests, 432 recorded answers of the server, 48 fingerprints of the texts that go to Gemini, and pictures of the page, all from the old state.
4. **The app in its own environment**, with browser-use fixed at one commit.
5. **Moves by a script**, from the table. Moves and changes of logic were separate commits. This repository holds them as four: the old state, the moves alone, the new structure, and the documents.
6. **Shared parts taken out** of the features: the private sessions, the private browser, the database, the queue and the parts of the page.
7. **Tests, images, documents.**
8. **Checks against the measure**, then reviews by several AI models that had not written the change.
9. **The installation**, with a tried way back.

All of it happened in a copy. The running project was not touched before the last step.

## What the app does differently

Nothing that a student sees. These things differ inside.

| What | Before | Now |
| --- | --- | --- |
| Start | `playground\start.bat`, `python server.py` | `start.bat`, `uv run python -m app.main` |
| Addresses of page files | `/static/<file>` | `/static/styles/…`, `/static/components/…`, `/static/features/…` |
| Drawings that the page never loaded | `/static/art/` | In `docs/assets/art/`, no longer served |
| Page files | 16 scripts | 31 scripts with the same functions |
| Images | `bufs-portal:11`, `bufs-eclass:2`, `bufs-library:2` | `bufs-portal:12`, `bufs-browser:1`, `bufs-eclass:3`, `bufs-library:3` |
| Keys | `browser-use/.env` | `.env` |
| Saved data | `playground/data/` | `data/`, same files |
| `NOTICES_HOME`, `BROWSER_USE_LOGGING_LEVEL`, `BROWSER_USE_SETUP_LOGGING` | Counted only in the environment | Count in `.env` too, because the server reads that file earlier |

All other addresses, the commands of the private cards, the prompts, the limits and the format of the saved data are the same.

## Dependencies

- `pyproject.toml` and `uv.lock` belong to the app now. The versions are the ones that the app used before.
- browser-use comes from Git at commit `68dd14f0b5203a086dac0f50acee6b3322e4bd7f`. The old checkout had no change in its code, only the packages of the app in its `pyproject.toml` and `uv.lock`. It is kept in `third_party/`.
- The document reader has its Node packages in `app/tools/document_reader/node/`, with its own lock file.
- No package was added for the app. Development got nothing new either.

## What was checked

Everything ran offline, with made-up keys, made-up students and stand-ins for Gemini. Nothing was signed in to, and nothing was paid.

| What | Before | After |
| --- | --- | --- |
| Tests | 3,470. 3,457 passed, 2 failed, 11 were skipped | The same 3,470 and 79 new ones. 3,543 passed, 2 were skipped, and the same 2 failed. 2 more failed once, while all browser tests ran side by side |
| Recorded answers of the server | 432 | 400 are the same. 12 belong to page files that are gone. 20 are explained: 18 page files with new addresses or comments, the sign-in window with its new addresses, and one more name inside the app |
| Texts and tool descriptions for Gemini | 48 fingerprints | The same 48 |
| Pictures of the page, phone and computer, Korean and English | 108, of 27 scenes | Every pair is the same, pixel by pixel |
| Look of the private cards | One stylesheet | Three stylesheets. 718,917 elements in 444 states of 140 page tests have the same computed styles |
| Saved chats, pictures, profile, notices and dates | Read by the old code | Read by the new code from a copy, no difference |
| `start.bat` with stand-ins for `uv` and `docker` | 11 situations | The same steps, words and exit codes |
| Free evaluation commands | 5 outputs | The same 5 outputs |
| Ruff | 21 remarks, 20 files not formatted | 2 remarks (ASYNC110), every file formatted |
| Pyright, without the tests | About 360 errors | About 345 |
| Circles between modules | Not measured | None in `app/` |
| Installation | | Tried on a full copy, with a failure at the last step and with an open editor. In the project itself, all 1,229 old files were found again with the same content |

A program planted 25 mistakes in a copy, such as a forbidden import or a dead link. The tests in `tests/architecture/` named all of them.

The two tests that failed once wait for the page. `test_every_removed_notice_is_marked_at_once_and_brought_into_sight` and `test_a_new_lookup_replaces_the_printed_document_that_was_already_read[200]` then passed in 3 calm runs and in 15 runs under load each. Under the same load the old code failed the first one in 2 of 15 runs.

The images were built from the final code. Nine tests used the real containers, with a made-up portal and a made-up library. 78 more tests of the sign-in windows of e-Class and the library ran inside the images.

Nine AI reviewers of four model families then read the result. Seven looked for mistakes in the server, the privacy rules, the installation, the page, the documents and the comments, and one of them did 14 typical tasks as a newcomer. Two tried to refute what the others had found. Of 37 findings they confirmed 35. None changes what a student sees. All 37 were corrected, most of them in the documents.

After the installation, three more reviewers looked at the way back and at this report. The way back could not go on after a stop in the middle, and in one case it could have deleted the last copy of the keys. It was not needed so far. A new program took its place, with 28 tests on made-up projects. One of them stops it at each of 222 file operations and runs it again. It was not tried on a full copy of the project.

## What was not checked

- A real sign-in to the student portal, e-Class or the library, and a real answer of Gemini. Both need an account or money, and the owner decides about them.
- The service on another computer or on Linux. Only the images run on Linux.
- `start.bat` with the real `uv` and the real Docker together. It ran with stand-ins. Its parts ran for real: the four images were built with the same commands, and the app was started with `uv`.
- The paid evaluation commands.

## What stays on the owner's computer

Beside the project folder is the folder `BUFS-welfare-backup-2026-12-28`. It is private, because it holds saved chats and keys.

- It is a full copy of the project from before the work.
- Its folder `replaced-on-2026-12-29` holds the replaced folders, a copy of the saved chats of that day, and `HOW-TO-GO-BACK.txt`, which explains the way back in two steps.

Delete it when the new structure has proven itself. The checkout in `third_party/browser-use/` can go then too. Until then it also holds a copy of the keys, so a new key belongs in both places.

## Known before, and unchanged

These things were found on the way. They were so in the old structure, and the restructuring left them alone on purpose.

- **Two old tests fail.** `test_every_response_carries_the_protective_headers_and_the_page_has_the_chat_policy` says that the inspector's page policy lacks `frame-src`. `test_every_section_shows_its_items_with_the_date_that_matters[en]` fails near New Year, because it does not expect a year in the date.
- **A form can leave from a new window on a busy computer.** See the known limit in [which menus the agent may use](../../features/student-portal-access.md#filling-in-a-form-together). Under the same heavy load the test failed in 19 of 28 runs with the old code and in 14 of 28 with the new code.
- **`start.bat` does not see `BUFS_PUBLIC_ORIGIN` when it stands only in `.env`.** It then starts a public server without the scope check. [Settings and limits](../../architecture/settings-and-limits.md) warns about it.
- **An open page can hold the server when it stops.** The server waits for a running question, or for a second Ctrl+C.
- **`POST /api/messages` has no size limit** before its body is read. `POST /api/portal` has one.
- **browser-use sends usage data** unless `ANONYMIZED_TELEMETRY=false` stands in the environment.
- **The AI's own Python can read files of this computer**, also `.env` and the saved chats. Its browser can open addresses inside the local network. [Host the service](../../how-to/host.md#before-you-invite-students) says what to separate before students use the app, and [the web tools](../../../app/tools/web_tools/README.md) explain the second point.
- **The notice labels for one student are paid**, and they do not count towards the limit of $1 a day. See [Settings and limits](../../architecture/settings-and-limits.md).
- Smaller points. `/static/index.html` gives the page without its content policy, and `/` gives it with the policy. The program `docker` starts with the whole environment of the server, but the container does not get it. The images begin with `python:3.12-slim-trixie`, and what this name stands for changes with time. Two tests are skipped, because the package `pypdf` is only in the image.
- Unused parts were kept: `app/features/student_portal/container/dom/sso_entry.js`, `app/frontend/assets/bufs-logo.svg`, and rules for `#recent-drawer` in `app/frontend/styles/app.css`.

## What is left

- `app/frontend/features/student_portal/student-records.js` and `app/features/student_portal/container/window.py` are still long. Each does one job, and a split would change how the parts share their state.
- `THEIRS` in `app/core/sessions/visit.py` names two steps of the student portal. [The decision](../../decisions/modular-monolith.md#where-the-structure-differs-from-what-one-might-expect) says when to change that.
- The list of what a card may be asked for is spread over the cards, `app/research/agents/` and `app/features/chat/`. [Add a sign-in card](../../how-to/add-a-sign-in-card.md) names all places.
- Before the repository is made public, the owner has to decide about eight real attachments of the university in `tests/tools/fixtures/documents/`, and about [the study of the library](../../research/library-student-services.md).
