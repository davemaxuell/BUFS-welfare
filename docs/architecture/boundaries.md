# Boundaries

The truth about who may import whom is `tests/architecture/test_imports.py`. This page explains its tables. If the two differ, the test is right and this page needs a correction.

The rules keep a change in one place. A feature can change its inner modules without looking at the others, because nobody else uses them.

## The layers

An arrow means "may import". The features and the research may also use the base, so those arrows are left out.

```mermaid
flowchart TD
    main["app/main.py puts everything together"]
    chat[chat]
    calendar[academic_calendar]
    cards["The four private cards: timetable, student_portal, eclass, library"]
    research[app/research]
    notices[notices]
    profile[profile]
    account[account]
    catalog["student_portal: container.catalog only"]
    browser[app/core/browser]
    sessions[app/core/sessions]
    subgraph base[The base]
        tools["app/tools, for the server"]
        ai[app/core/ai]
        core["modules directly in app/core"]
        config[app/config.py]
        agent["document_reader, web_tools, reader_events"]
    end
    main --> chat & calendar & cards & account
    chat --> research & notices & profile
    calendar --> research
    research --> notices & profile & catalog
    cards --> browser & sessions
    browser --> sessions
    sessions --> core
    tools --> ai & core & config & agent
    ai --> core & config
    core --> config
```

## Allowed imports

| Part | May import |
| --- | --- |
| `app/config.py` | Nothing of the project |
| `app/core/`, the modules directly in it | `app/config.py` |
| `app/core/ai/` | `app/config.py`, the modules of `app/core/` |
| `app/core/sessions/` | `app/config.py`, the modules of `app/core/` |
| `app/core/browser/` | The same, and `app/core/sessions/` |
| `document_reader`, `web_tools`, `reader_events` in `app/tools/` | Nothing of the project except each other |
| The rest of `app/tools/` | `app/config.py`, the modules of `app/core/`, `app/core/ai/`, the three above |
| `app/research/` | The base, `notices`, `profile`, `student_portal` |
| `app/features/chat/` | The base, `app/research/`, `notices`, `profile` |
| `app/features/academic_calendar/` | The base, `app/research/` |
| `app/features/notices/`, `app/features/profile/`, `app/features/account/` | The base |
| `app/features/timetable/`, `app/features/student_portal/`, `app/features/eclass/`, `app/features/library/` | The base, `app/core/sessions/`, `app/core/browser/` |
| `app/main.py` | Everything in `app/` |
| `evaluation/`, `scripts/`, `tests/` | Everything. The app never imports them. |

The base is `app/config.py`, the modules directly in `app/core/`, `app/core/ai/`, and all of `app/tools/`. The features and the research may use all of it. `app/core/` and `app/tools/` may use only what their row names.

The tables must not form a circle. A test checks that too.

## Public modules

Where a feature or the research may be used, only these modules may be imported. Everything else in the folder is private.

| Of | Public | For whom |
| --- | --- | --- |
| `app/research/` | `agents.goals`, `agents.scope_replies`, `events`, `evidence.answer_images`, `limits`, `memory.notes`, `question` | Everyone who may use the research |
| `app/research/` | `search.public_search` | Only `academic_calendar` |
| `app/features/notices/` | The package itself, so what `app/features/notices/__init__.py` offers | Everyone who may use it |
| `app/features/profile/` | `profiles`, `store` | Everyone who may use it |
| `app/features/student_portal/` | `container.catalog` | Only the research may use it |

The other features have no public modules.

A module whose name begins with `_` belongs to its package. Only tests may import it from outside. This holds in `app/tools/` too.

## Relations between features

There are few, and each has a reason. Some look odd. They are on purpose.

| Relation | Reason |
| --- | --- |
| `chat` uses `app/research/` | A question becomes a research run. The chat saves its goal, notes, searches, usage, and pictures. |
| `chat` uses `profile.store` | The saved profile goes along with each question. |
| `chat` uses `notices` | It must tell an attached notice that is gone from a site that does not answer. |
| `app/research/` uses `profile.profiles` | The AI is told which details a student can save, and which it may ask for. |
| `app/research/` uses the package `notices` | The search looks into the same boards. They are described once, in the notices. |
| `app/research/` uses `student_portal.container.catalog` | The AI is told which pages and forms the portal has, so it can offer the card. The catalog is in `container/` because the container needs it too. |
| `academic_calendar` uses `research.search.public_search` | It searches the web for the calendar of a year. |
| `app/core/browser/` uses `app/core/sessions/`, never the other way round | The display must check a session. A session exists without a browser, as for the timetable. |
| The shared display knows two steps of the student portal | In these steps, `THEIRS` in `app/core/sessions/visit.py`, the student has a page to themselves after the sign-in. The display must then stay open. No import from the card is needed for that. |

The four private cards never import each other. What two of them need is in `app/core/`.

Some things are handed over without an import. `app/main.py` puts them into `app.state`, and the receiver takes them from there. The commands of the student portal reach the chats and the profile in this way. The account gets `forget`, one function that deletes in every feature what is saved about a student.

## Folders with rules of their own

**`container/` folders.** Their files run in a Docker image. They may import only what that image holds, and the packages that are installed there.

| Folder | May import |
| --- | --- |
| `app/features/student_portal/container/` | Itself, `app/core/sessions/failures.py`, `app/core/personal_data.py` |
| `app/features/eclass/container/`, `app/features/library/container/` | Themselves, `app/core/browser/container/` |
| `app/core/browser/container/` | Itself |

There is one exception. `worker.py` of the student portal imports the made-up portal from `app/features/student_portal/demo/`. It does so only when it runs on this computer without `--live`, never in the image.

`tests/architecture/test_containers.py` compares the imports with the `COPY` lines of each Dockerfile. [The private browser](private-browser.md#the-images) describes the images.

**`app/tools/`.** Two kinds of tools are here.

- `document_reader`, `web_tools` and `reader_events` also run in the Python of the browser agent. That Python sees only the folder `app/tools/` and not `app`. So they import nothing from `app`, and everybody imports them by the bare name, for example `import web_tools`.
- All other tools run in the server. They are imported as `app.tools.<name>`.

A module that is found under two names is loaded twice, and an error of one copy is not caught by the other. The test therefore refuses the wrong name. It also refuses a tool with the name of a module of Python itself. [Bare tool names](../decisions/bare-tool-names.md) has the reasons.

## Change a rule

Look for a way without a new rule first.

- Two features need the same code. Move it to `app/core/`, or to `app/tools/` if it reads something.
- A feature needs an object of another one. Let `app/main.py` hand it over.

If the relation is right, change the rule on purpose.

1. For a new folder, add a row to `ALLOWED` in `tests/architecture/test_imports.py`. Without it the test fails.
2. For a new relation, add the target to the row of the part that imports.
3. Add the module that is used to `PUBLIC`. If only one part may use it, add it to `ALSO_PUBLIC`. Write the reason beside it.
4. Change the tables and the diagram on this page.
5. Run the test. It takes a few seconds.

   ```sh
   uv run pytest tests/architecture/test_imports.py
   ```

A failing test names the file, the line, and what may be used instead.
