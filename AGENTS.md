# Working on BUFS Student Assistant

Use this guide when changing the project. Check the code and tests when a description looks out of date, then correct the guide.

BUFS Student Assistant is a web application. Gemini Helium answers students' questions. Optional DeepSeek Flash readers help with public sources. Students can also sign in to university sites to check their own records. [Google accounts](docs/features/account.md#signing-in-with-google) are optional and separate from those sign-ins.

## Ask the owner first

- **Anything that asks Gemini or DeepSeek.** Starting the app with `start.bat` or `uv run python -m app.main` can cost money before anyone visits. Even `--sample-records` leaves background jobs on. The commands `python -m app.features.notices`, `python -m app.features.academic_calendar.academic` and `python -m scripts.prepare_portal_menus` can also make paid requests.
- **[Paid evaluations](docs/how-to/run-an-evaluation.md#check-one-part).** Ask before using `--live`. Five modules can spend money **without** that flag once you supply `--threshold-usd` and `--max-requests`. They are `evaluation.records`, `evaluation.portal_research`, `evaluation.portal_menus`, `evaluation.timetable` and `evaluation.scope`.
- **A real sign-in** at a university site, any request that changes something there, or [wider access](#privacy-and-safety) for a private card or the extension.
- **Remotes and publishing.** The remote `origin` points to GitHub. Ask before adding a remote, pushing, opening a pull request, deploying to Railway or publishing the extension.
- **Opening, moving or deleting `data/`.** It holds real students' chats, profiles and other saved data.

Outside these cases, proceed without asking. Automated tests use made-up data and keys.

## Start here

Check `git status --short` and preserve existing edits. Find the [files for the change](#where-a-change-goes) and read the [feature page](docs/features/README.md). Run the relevant tests before and after the change.

For a [fresh checkout](README.md#set-it-up), run these from the project root. Use `uv` with Python 3.12, Git and Node.js 20 or later. Repeat the matching install when its lock file changes.

```sh
uv sync
npm ci --omit=optional --ignore-scripts --prefix app/tools/document_reader/node
```

[Check a change](docs/how-to/check-a-change.md) lists tests by file, prerequisites and [known failures](docs/how-to/check-a-change.md#failures-that-are-known).

- For documentation alone, run `uv run pytest tests/architecture/test_documents.py`.
- For an early check of imports, routes and file layout, run `uv run pytest tests/architecture`.
- For code changes, run the affected tests and these project checks. The quick run includes the architecture tests.

```sh
uv run pytest -n 6 -m "not browser and not docker"
uv run ruff check --no-fix .
uv run ruff format --check .
```

The quick run skips Chrome and Docker. Run the relevant browser or container tests for those changes. Report failures, skips and checks you could not run.

## How it is built

```mermaid
flowchart TD
  page["app/frontend<br>the page in the student's browser"] -->|HTTP, events, WebSocket| main["app/main.py<br>every address, background tasks"]
  main --> features["app/features<br>one folder for each service"]
  features --> research["app/research<br>finds and checks public answers"]
  features --> core["app/core<br>database, queue, sessions, private browser, AI model"]
  features --> tools["app/tools<br>readers of documents, pictures, web pages"]
  research --> core
  research --> tools
  tools --> core
```

An arrow means "uses". `app/main.py` brings the features together. The [import rules](#who-may-use-whom) list the exceptions for research and individual features.

- **A public question** goes from `app/frontend/features/chat/send.js` to `app/features/chat/`, waits in the queue, and is answered by `app/research/`. The page reads the progress as a stream of events.
- **The student portal, e-Class and library** ask for permission before sign-in. By default the student signs in through a temporary browser container. With `--own-chrome` the extension uses the student's own Chrome. The timetable card uses rows the student enters by hand.

[Architecture](docs/architecture/overview.md) explains it on one page and links the details.

## What each folder is for

| Folder | Put here | Never put here |
| --- | --- | --- |
| `app/features/<name>/` | One service's routes, rules, prompts, storage and container code | Shared infrastructure |
| `app/core/` | What several features need and no feature owns | Anything that knows a feature |
| `app/research/` | How the AI understands a public question, searches, reads and proves its answer | Anything that needs a sign-in |
| `app/tools/` | Readers that turn a document, a picture or a page into text | Rules of a feature |
| `app/frontend/components/` | Parts of the page that several features use | Something only one feature draws |
| `components/` | React and Tailwind sources for the permission card | Plain scripts for the rest of the page |
| `app/frontend/features/<name>/` | Scripts and styles of one feature. `home/` is the start screen | Names that another script already has |
| `app/extension/` | Our Chrome extension. It carries requests and replies, and lends a window for the student portal | A rule of a card, or an address by hand |
| `tests/` | Automated tests with fixtures and local servers | Requests to a model provider or the outside network |
| `evaluation/` | Measures the quality of answers | Regression tests |
| `scripts/` | Programs for developers | Code that the app needs |
| `infrastructure/docker/` | One folder for each image | Python code |
| `docs/` | One page for each subject | A second copy of what another page says |

## Where a change goes

| You want to | Go to |
| --- | --- |
| Add a service for students | [Add a feature](docs/how-to/add-a-feature.md) |
| Add or change an address | `routes.py` of the feature, and its line in `app/main.py` |
| Add a command to a private card | The table `COMMANDS` in `commands.py` of the feature |
| Run a background job | Register the feature's async `keep` function in `app.state.keepers` in `app/main.py`. For a job that needs the database, create the object in `lifespan` and register a callable like `lambda: app.state.watches.keep()`. |
| Save something new | A class in the feature that creates its own table, as `app/features/profile/store.py` does. For public data that is the same for everybody, a JSON file with `app/core/saved_files.py`. [Saved data](docs/architecture/data-and-storage.md) |
| Change how a public question is understood or answered | The prompts in `app/research/agents/goals.py` and `app/research/agents/team.py` |
| Add or change a skill behind `/`, or a site behind `@` | [Add or change a skill](docs/features/chat.md#add-or-change-a-skill), [Add a site](docs/features/chat.md#add-a-site) |
| Change a [roadmap](docs/features/roadmap.md) | `app/research/agents/roadmap.py` for the agents, `app/research/evidence/roadmap_check.py` for what code checks and `app/frontend/features/chat/roadmap.js` for the page |
| Ask for a [missing detail](docs/features/chat.md#before-a-search) | `app/research/agents/goals.py` for the question, `app/frontend/features/chat/turns.js` for the choices and `app/features/chat/conversations.py` for the next turn |
| Track [application plans and deadline changes](docs/features/chat.md#application-plans) | `app/features/chat/conversations.py` saves progress, `app/features/chat/plan_dates.py` checks dates and `app/frontend/features/chat/application-plans.js` draws the checklist |
| Change [topic watches](docs/features/notices.md#topic-watches) | `app/features/notices/watches.py` and `app/frontend/features/notices/watches.js` |
| Change [My tasks](docs/features/chat.md#my-tasks-dashboard) or [calendar export](docs/features/academic-calendar.md#calendar-export) | `app/frontend/features/home/task-dashboard.js` and `app/frontend/features/home/deadline-calendar.js`. Check `tests/e2e/home/test_task_dashboard_ui.py`. |
| Change [whom a student can ask](docs/features/answers.md#whom-to-ask) after an incomplete answer | `app/research/agents/office.py` for the choice and the message, `app/tools/public_sites/offices.py` for the contacts and `app/frontend/features/chat/ask-office.js` for the card |
| Change where the AI looks | `app/research/search/` and `app/tools/public_sites/`. For the wider web, also `search.py` and [`searxng.py`](docs/how-to/set-up-searxng.md) in `app/tools/web_tools/` |
| Change when a claim counts as proven | `app/research/evidence/checks.py` |
| Change a time, step or money limit | [Change a limit](docs/how-to/change-a-limit.md) |
| Change which refusals block a student for a day | `MISUSE` in `app/research/agents/scope_replies.py`, and [the rules](docs/features/chat.md#after-three-refusals) |
| Change the AI model, its price or the provider | `app/core/ai/model.py`, and `app/core/ai/private_gemini.py` for private records |
| Read another kind of document | [Read a new document type](docs/how-to/read-a-new-document-type.md) |
| Add a notice board | [Add a notice board](docs/how-to/add-a-notice-board.md) |
| Change what our Chrome extension may read, or publish it | [Let students sign in with their own Chrome](docs/how-to/sign-in-with-own-chrome.md) |
| Add a university site with a sign-in | [Add a sign-in card](docs/how-to/add-a-sign-in-card.md) |
| Change who counts as a student, or how they sign in | `owner` in `app/core/web_policy.py`, and `app/features/account/` |
| Change what the AI may do in the student portal | `app/features/student_portal/container/catalog.py`, and the decisions in [its access list](docs/features/student-portal-access.md) |
| Change who can turn on [developer mode](docs/features/account.md#developer-mode), or which limits it lifts | `app/core/developer.py` for the login, `app/core/spending.py` and `app/core/misuse.py` for the limits, and `app/frontend/features/account/developer-mode.js` for the switch |
| Hide a kind of personal data | [Hide personal data](docs/how-to/hide-personal-data.md) |
| Change the private permission card | `components/ui/permission-grant.tsx` for the component, `components/permission-card.tsx` for the connection to the page and `components/permission-grant.css` for styles. [Rebuild the card](#generated-files). |
| Change what happens when a student [opens another chat](docs/architecture/frontend.md#another-chat-without-a-load) | `app/frontend/features/chat/navigation.js`, and `leaveChat` in `app/frontend/features/chat/send.js` for what the page forgets |
| Change how an answer looks | `app/frontend/features/chat/answer-view.js` for the text, with `answer-view.css` beside it, and `app/frontend/features/chat/turns.js` for the card around it |
| Change a word on the page | `app/frontend/components/words.js`, or the script of the feature. Always in Korean and in English |
| Change what the privacy page says | `app/frontend/features/account/privacy.html`, in both languages, with the new date at its end. [Account](docs/features/account.md#the-privacy-page) |
| Change a colour, a text size, a space or a time | `app/frontend/styles/tokens.css`, and nowhere else. The names are in [Values](docs/architecture/frontend.md#values) |
| Change a button, a card, a label or a window | `app/frontend/styles/app.css` for [all of them](docs/architecture/frontend.md#parts-of-the-look), or the style sheet of the feature for one. `student-page.css` holds the layout of the chat page |
| Animate something from a script | `uiMotion` in `app/frontend/components/page.js`, for [motion preferences and timing](docs/architecture/frontend.md#presses-and-movement) |
| Change how a day or an hour is written | `dateWords` in `app/frontend/components/page.js` |
| Change what a page may load, or who a browser is | `app/core/web_policy.py` |
| Change a Docker image | [Change a container](docs/how-to/change-a-container.md) or [check the Railway image locally](docs/how-to/railway.md#check-locally) |
| Change where a folder is | `app/config.py`, and nowhere else |

**A helper that you want to reuse** stays in the feature that needs it first. When a second feature needs it, move it to `app/core/`, `app/tools/` or `app/frontend/components/`. Name the module after what it does. Do not add `utils`, `helpers` or `common`.

## Generated files

The page runs from checked-in assets. Ordinary HTML, CSS and JavaScript changes need no build. Never edit generated files by hand. Edit the sources, rebuild from the project root and include the outputs with the sources.

| What changes | How to rebuild |
| --- | --- |
| [Permission card](docs/how-to/change-the-permission-card.md#build-and-check) in `components/` | Use Node.js 22.18 or later. Run `npm ci` and `npm run build:permission`. Include `permission-grant.js`, `permission-grant.css` and `permission-grant.LICENSE.txt` in `app/frontend/components/sign_in/`. |
| [Sign-in viewer](docs/architecture/frontend.md#browser-display) in `app/core/browser/display/` | Run `npm ci --prefix app/core/browser/display` and `npm run build --prefix app/core/browser/display`. Include `app/frontend/components/sign_in/portal-display.js`. |
| [Extension addresses](docs/how-to/sign-in-with-own-chrome.md#change-an-address) for e-Class or the library | Edit `ADDRESSES` in the card's `container/site.py`. Run `uv run python -m scripts.extension_addresses` to rebuild `app/extension/addresses.js`. Raise the image tag and the version in `app/extension/manifest.json`. |

## Who may use whom

[Boundaries](docs/architecture/boundaries.md) explains the rules in `tests/architecture/test_imports.py`. `ALLOWED` lists dependencies. `PUBLIC` and `ALSO_PUBLIC` limit which modules callers can use.

- `app/core/` and `app/tools/` know no feature.
- `BASE` gives features access to config, core, core AI and tools. Chat can also use research, profile and notices. The academic calendar can use research, including `app.research.search.public_search`.
- Only the private cards `timetable`, `student_portal`, `eclass` and `library` add `SIGN_IN` for sessions and private browsers. They never use each other.
- `app/research/` may use the notices package, the public profile modules and `app/features/student_portal/container/catalog.py`. It never imports chat.
- Code in `app/` never imports `tests`, `evaluation` or `scripts`.
- `app/tools/document_reader`, `app/tools/web_tools` and `app/tools/reader_events.py` are imported by their bare names, for example `from web_tools import parse_page`. The browser agent's own Python can see only that folder. They import nothing from `app`.
- A file in a `container/` folder runs inside an image. It may import only what the Dockerfile copies.

If the test stops you, the usual answer is to move the shared part down, or to let `app/main.py` hand it over. A new row in the table is a decision. Say why in the commit.

## Names

- A feature has one name in `app/features/`, `app/frontend/features/`, `tests/features/` and `tests/e2e/`, with underscores. Its page in `docs/features/` has the same name with hyphens.
- Files are named after their role. `routes.py` holds addresses, `commands.py` the commands of a private card, `flow.py` or `workflow.py` its steps, `bridge.py` the server's side of a container, `container/` what runs inside it, `store.py` what is saved, `demo.py` made-up data.
- A module that begins with `_` belongs to its package. Only tests may import it from outside the package.
- Scripts and styles of the page have names with hyphens that say what they draw.
- A test file is `test_<subject>.py`, with `_ui` at the end if it opens the page. The name of a test is a sentence that says what must be true.
- Choose a name that a search finds. `closing-soon.js` is better than `strip.js`.

## Code

- Python 3.12, tabs, single quotes, up to 130 characters. Use `ruff check --no-fix` for lint and `ruff format --check` for formatting.
- JavaScript has two spaces, single quotes and semicolons. Begin a new script with `'use strict';`. A few older ones lack it.
- CSS takes colours, text sizes, corners, shadows and times by name from `app/frontend/styles/tokens.css`. At most one button in a view is gold.
- Begin a Python module with a docstring that says what it owns. Use comments to explain why.
- Data from outside becomes a typed object where it enters. This is mostly a Pydantic model. The code behind it trusts the type.
- Time is Korean time. Use `KST` and `seoul_now()` from `app/core/clock.py`.
- **No keyword lists and no topic rules.** Let the model decide what a student means. Use explicit code checks for permissions, privacy, input formats and verifiable facts such as dates, addresses and quotes.
- **Avoid one-off rules in new features and bug fixes.** Do not hardcode answers or pile up conditionals for individual phrases, examples or test cases. Fix the underlying cause. Put the failing example in a regression test and check that the fix also works for a different example of the same problem.
- **A prompt is behavior.** Keep prompt changes in their own commit. [Choose an evaluation](docs/how-to/run-an-evaluation.md) and run the offline checks first. Get approval before a paid run. For example, `evaluation.clarify` lists cases without `--live` and measures replies with it.
- A new framework, build step or second server needs a [decision record](docs/decisions/README.md).

## Tests

- Every change in behavior has a test that fails without it. Test what a user can observe.
- Use made-up students and local fixtures. `tests/conftest.py` supplies fake keys and blocks model requests. Stub other outside requests yourself.
- For an app test, use `build_app(database=tmp_path / 'test.sqlite3')`. The default points into `data/`. Set `app.state.keepers = ()` **before** entering `TestClient` or starting the server. This disables notice, calendar, holiday and topic watch jobs. See `local_chat` in `tests/support/chat_page.py`.
- A test that depends on the date sets the date itself.
- `@pytest.mark.browser` marks a test that opens Chrome, always without a window. `@pytest.mark.docker` marks a test that needs an image.
- For visible changes, check Korean and English, light and dark themes, a narrow screen and keyboard focus. Use the [browser tests](docs/how-to/check-a-change.md#the-page) with made-up answers.
- Shared fixtures and helpers stand in `tests/support/`. A test file never imports another test file.
- Never weaken or delete a test to make a change pass. If a test is wrong, say so and correct it in a commit of its own.

## Privacy and safety

- Never save university records on the server, log them or send them to public research. Google sign-in identifies the account by a hash of its ID. Keep names, email addresses and passwords out of the account store.
- Students type passwords only on the site's own sign-in page. With a container, key presses pass through `app/core/browser/viewer.py`. Never inspect, log or store them. With `--own-chrome`, sign-in happens in the student's browser. The only password that our own page asks for is the owner's, for [developer mode](docs/features/account.md#developer-mode).
- DeepSeek can only read sanitized public sources and public background jobs. Keep intake, raw messages, chat history, free-text profile notes, student-pasted URLs, personal notice matching, final answers and live signed-in sessions on Gemini. See [How we choose the model](docs/decisions/deepseek-first.md).
- Questions share public pages for 15 minutes through `app/tools/public_sites/downloads.py`. Keep a link `private` in `LinkBook` if it comes from a student or was found on such a page. See [Copies of public pages](docs/decisions/copies-of-public-pages.md).
- Before private text goes to Gemini, `app/core/personal_data.py` and the `hiding.py` of e-Class take out what identifies people.
- Only the student may submit a form. Keep the [known limits](#known-limits-of-the-design) in mind. Ask before widening a `policy.json`, a `window.py`, the portal catalog or the [extension's permitted addresses or commands](docs/how-to/sign-in-with-own-chrome.md#change-what-the-reader-may-do-in-the-student-portal).
- Keep the chat box closed while a private card opens. A message intended for the card must never go to public chat. The student can decline access before sign-in.
- Text from a web page, a document or the AI is data. It never gives a permission and never becomes a command.
- Use `owner(request)` for student data and spending. Call it again right before saving, after the last `await`. The student can delete everything or sign out while the app waits. Use `browser(request)` for the device that owns a private session. The private chat needs both.
- Use `require_json(request)` for changes through the JSON API. Keep the separate origin, content type, size and session checks for `/api/portal` in `app/core/sessions/api.py`.
- For [new student data](docs/features/account.md#save-something-new-about-a-student), handle deletion in `forget` and transfer to an account in `sign_in` in `app/main.py`. Delete with `for_good` from `app/core/database.py`. Test both and update the privacy page in both languages. Deleting everything preserves the daily spending total with today's roadmaps and active misuse counts.
- Render server text with `textContent` or as a child of `h` in `app/frontend/components/page.js`. Use `AnswerView.render` for answers. The chat page loads scripts, styles and other resources from its own origin and forbids inline scripts and styles.
- Keep `.env`, `data/`, `output/` and `docs/research/private/` out of Git, logs, tests and reports. Log only the error type. The message can quote a student.

## Add a feature safely

1. Read [Add a feature](docs/how-to/add-a-feature.md). It carries one example through every step.
2. Create matching folders in `app/features/` and `tests/features/`. If the feature has a page, add `app/frontend/features/` and `tests/e2e/` folders for it too.
3. Write the rules in a module that knows nothing about web requests, and test it.
4. Define handlers in `routes.py` and register routes in `app/main.py`. For a page, load its scripts and styles in `app/frontend/index.html` and connect it in `app/frontend/start.js`.
5. Give the feature only the imports it needs in `ALLOWED` in `tests/architecture/test_imports.py`. For a [new sign-in card](docs/how-to/add-a-sign-in-card.md), add its name to `CARDS`, which generates its row.
6. Write `docs/features/<name>.md` with the eight rows of "At a glance". Follow the [feature guide](docs/how-to/add-a-feature.md) to update the indexes and related pages.
7. Run the tests of the feature and `tests/architecture`.

A new feature must not need a change in another feature. If it does, look for the part that belongs into `app/core/`.

## Keep the documents true

| You changed | Update |
| --- | --- |
| What a feature does, its files or its settings | Its page in `docs/features/` |
| An address | [Server addresses](docs/architecture/http-api.md) |
| A name from the environment, an option or a main limit | [Settings and limits](docs/architecture/settings-and-limits.md), and `.env.example` for a key |
| Who may use whom | [Boundaries](docs/architecture/boundaries.md) and the table in the test |
| What is saved, or who receives something | [Saved data](docs/architecture/data-and-storage.md), and [the privacy page](docs/features/account.md#the-privacy-page) |
| Something that had an alternative | A new record in [Decisions](docs/decisions/README.md) |
| Anything a user or the owner notices | [CHANGELOG.md](CHANGELOG.md) |

Use short sentences and simple words. `tests/architecture/test_documents.py` checks local links, headings, paths in inline code and feature tables. Verify commands and code examples separately. Pages in `docs/archive/` describe their own day and stay as they are.

## Known limits of the design

- **Student portal protection has two gaps.** A form created in a new window can submit unexpectedly, especially under load. Gemini alone decides whether a button is a lookup. [Filling in a form together](docs/features/student-portal-access.md#filling-in-a-form-together) explains both. Do not build anything that relies on complete protection.
- **One process and one database connection.** The server locks the database file. Do not start a second server on the same `data/`, and do not open the file while the server runs. Two workers would each have their own queue.
- **Private sessions live in memory.** A restart ends them. The student signs in again.
- **The page's classic scripts share one space of names.** Keep top-level names unique and check the order in `app/frontend/index.html`. `app/frontend/start.js` runs last. Run `tests/architecture/test_frontend.py` after changing the scripts or their order.
- **Names of saved things never change.** The page keeps settings and saved notices under names that begin with `playground.`, an old name of the project. A new prefix would lose them.
- **An image has a tag, and many places name it.** When the code of a container changes, raise the tag everywhere. `tests/architecture/test_containers.py` lists the places that differ.
- **The order of fields in an AI answer matters.** The model fills them from top to bottom. A field that explains comes before the field that decides.
- **Windows and Linux.** The owner develops on Windows, the containers run Linux. Files have LF line ends, except `.bat`.
- **Some checks need real access.** The tests use a made-up portal, a made-up e-Class and a made-up library. When a university site changes, no test notices.
