# Add a sign-in card

A card opens under an answer when the question needs the student's own records on another BUFS site. The library card is the smallest one. Copy its shape. [The private browser](../architecture/private-browser.md) shows how a sign-in travels through the code.

This is the largest kind of change in the project, because a wrong guard can change something in a student's account. Read [Access and privacy](../features/student-portal-privacy.md) first, and ask the owner before you sign in to a real site.

A card is also a feature. [Add a feature](add-a-feature.md) explains the folders, the tests and the documents that every feature needs. This page adds what is special about a sign-in. In the steps, `clinic` stands for the name of the new card.

## 1. Study the site

Write down these facts before you write code.

- The address of the sign-in page, and how the site shows that the sign-in worked.
- The addresses that only read. The card may use nothing else.
- The addresses that change something, also the ones that look like a read. The tests throw them at the guard.

## 2. Write the container part

Create `app/features/clinic/container/`. Its code runs in a container that is destroyed after use.

| File | What it holds |
| --- | --- |
| `__init__.py` | One line that says what runs here |
| `window.py` | A class on top of `SignInWindow` from [`app/core/browser/container/window.py`](../../app/core/browser/container/window.py). It opens the sign-in page, decides about every request in `_guard`, and closes the browser after the sign-in. |
| `site.py` | A fixed list of read addresses, and the way from the replies to plain facts. It raises the errors of [`app/core/browser/container/reads.py`](../../app/core/browser/container/reads.py). |
| `shapes.py` | The only facts that may leave the container |
| `worker.py` | The loop that takes one command and gives one reply |
| `policy.json` | Settings of the browser in the container, with the hosts that it may open |

These files may import each other, `app/core/browser/container/` and what the image installs. They may import nothing else.

## 3. Describe the image

Create the folder `infrastructure/docker/clinic/` with two files. Copy both from `infrastructure/docker/library/` and change the names.

| File | What it holds |
| --- | --- |
| `Dockerfile` | The first line is a comment with the build command and the tag `bufs-clinic`, version 1. The image starts `FROM bufs-browser:1`. It copies `policy.json` to the policies of Chromium and the folder `container/` to the same path below `/srv/app/`. Its last line starts the worker with a limit of one hour. |
| `Dockerfile.dockerignore` | It shuts everything out and then names what may come in. |

The build folder is `app/`, so the paths in both files start below it.

This page names the tag of the base image. When `bufs-browser` gets a new tag, change it here too. `tests/architecture/test_containers.py` compares them.

## 4. Write the server part

Create these files in `app/features/clinic/`.

| File | What it holds |
| --- | --- |
| `__init__.py` | One line that says what the card is |
| `bridge.py` | A class on top of `Container` from [`app/core/browser/bridge.py`](../../app/core/browser/bridge.py) with the `image`, the seconds for each command, and `checked`. `checked` accepts only the replies that you expect. A second class plays a made-up student. |
| `demo.py` | The made-up student's data |
| `flow.py` | The steps of the card, on top of `Visit` from [`app/core/sessions/visit.py`](../../app/core/sessions/visit.py), and the commands that the page may send |
| `commands.py` | The table `COMMANDS`, from each command to its function |

A card usually has two commands.

| Command | `op` | Its function |
| --- | --- | --- |
| Open the card | `start_clinic` | Calls `open_card`, which makes a new session |
| Everything after that | `clinic` | Calls `turn`, which checks the secret of the session first |

`app/frontend/components/sign_in/private-card.js` sends exactly these two names. `open_card` and `turn` are in `app/core/sessions/api.py`.

**Every other function must call `turn` or `call.session()` before it does anything.** Otherwise another tab could use the session. `tests/core/test_private_api.py` sends every command with a wrong secret and expects a refusal. Only a command that opens a session is an exception, so add `start_clinic` to `OPENS_A_SESSION` in that file.

Every command has its own `op`. Two commands with the same `op` stop the server while it starts.

## 5. Connect it in `app/main.py`

1. Import `commands` of the card as `clinic_commands`, and the two classes of its `bridge.py`.
2. Add `clinic_commands.COMMANDS` to `PRIVATE_COMMANDS`.
3. In `build_app`, set `app.state.clinic_factory` to the made-up student when `portal_demo` is on, and to the container otherwise. The line for `library_factory` shows how.

The card needs no address of its own. All commands arrive at `POST /api/portal`.

A card that reads a fixed list of addresses can also work without a container. See [Add a card](sign-in-with-own-chrome.md#add-a-card) to the Chrome extension.

## 6. Let Gemini choose the card

Prompts are behavior. Change only what the new card needs.

1. In [`app/research/agents/goals.py`](../../app/research/agents/goals.py), add `clinic` to `records_on` and describe in one sentence what the site holds. Look also at the lines of the prompt that name the other sites.
2. In [`app/research/agents/scope_replies.py`](../../app/research/agents/scope_replies.py), add the Korean and English sentence for `clinic` to `PRIVATE_LOOKUP`. Without it the card is never offered.

   `PRIVATE_OFFERS` in the same file takes its names from that table. It keeps a question about private records out of later public searches.

3. Let the portal card hand a question on to the new card.
   - In [`app/features/student_portal/reasoning.py`](../../app/features/student_portal/reasoning.py), add the new value to the field `intent` and one sentence to the prompt.
   - In [`app/features/student_portal/workflow.py`](../../app/features/student_portal/workflow.py), add it to `ELSEWHERE`.
   - In `app/frontend/features/student_portal/student-records.js`, add the words for the new site to the function `elsewhere` and to the heading `elsewhere`. Both know only e-Class today and call every other site the library.

## 7. Draw the card

1. Write `app/frontend/features/clinic/clinic.js` and `app/frontend/features/clinic/clinic.css`. Use `app/frontend/components/sign_in/private-card.js`, which draws the consent, the sign-in window and the errors. `app/frontend/features/library/my-library.js` is an example.
2. Add the card to `CARDS` in `app/frontend/components/sign_in/portal.js`.
3. In `app/frontend/features/chat/turns.js`, find the list of offers that holds `study_rooms`. Add `clinic` to the list and give the button its words in the line below.
4. Add those words to `app/frontend/components/words.js`, in Korean and in English.
5. [Give the card a name behind `@`](../features/chat.md#add-a-site), so that a student can open it without asking a model first.
6. Link the script and the stylesheet in `app/frontend/index.html`. The script comes before `/static/components/sign_in/portal.js`.

## 8. Build the image

1. Add the build to `start.bat`, after `bufs-browser`. Copy the two lines of the library.
2. Add the image to the tables and the commands in [Change a container](change-a-container.md), and to [the list of images](../architecture/private-browser.md#the-images).
3. Build it with the command in the first line of its `Dockerfile`.

## 9. Test it

The library has one test for each of these questions. Write the same for the new card.

| Question | Example |
| --- | --- |
| Do odd replies become "could not read"? | `tests/features/library/test_my_library_site.py` |
| Do the steps go in the right order? | `tests/features/library/test_my_library_flow.py` |
| Does the guard stop every address that changes something? | `tests/features/library/test_my_library_window.py` |
| Does the card show each state? | `tests/e2e/library/test_library_ui.py` |
| Does the real image work without a network? | `tests/integration/test_my_library_container.py` |

In `tests/architecture/test_imports.py`, add `clinic` to the set `CARDS`. The card may then import `app/core/sessions/` and `app/core/browser/`, and no other card. It needs no row of its own in `ALLOWED`.

```sh
uv run pytest tests/features/clinic tests/e2e/clinic tests/core tests/research tests/features/student_portal tests/e2e/student_portal tests/architecture
uv run pytest tests/integration
```

The second command needs Docker and the images. A skipped test proves nothing.

Try the card with the made-up student: `uv run python -m app.main --portal-demo --open`. The card itself is free there, unless you let it ask Gemini. The question in the chat is **paid**, because Gemini chooses the card.

A real sign-in needs the owner's word and a student who agrees to it. Never use somebody's account for a test.

## 10. Describe it

Write `docs/features/clinic.md` as [step 8 of Add a feature](add-a-feature.md#8-describe-it) shows. Then add the card to these pages: [The private browser](../architecture/private-browser.md), [Settings and limits](../architecture/settings-and-limits.md#private-cards) if it has limits, and [Host the service](host.md) if the site must allow the server.
