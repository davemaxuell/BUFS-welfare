# One application with a folder for each feature

29 December 2026. In force.

## Situation

The service grew in one folder called playground/. On 28 December it held 29 Python modules and 95 test files side by side, next to the packages. All page scripts and styles lay in one folder, static/. The project had no `pyproject.toml` of its own. It ran in the environment of a browser-use checkout.

Three things made changes hard. A new developer could not see where a feature began or ended. e-Class and the library borrowed the container code of the student portal. The chat server module held the addresses, the research run and the start of the server together.

## Decision

The service is **one Python application** in `app/`, started as one process.

- Each student service has one folder in `app/features/`, and the same name in `app/frontend/features/` and `tests/features/`.
- What several features need and no feature owns is in `app/core/`.
- The AI research is in `app/research/`. It is not one of the services. The chat and the academic calendar both use it.
- The readers of pages, documents and pictures are in `app/tools/`.
- `app/main.py` is the only place where all parts meet.

`tests/architecture/test_imports.py` holds two tables, who may import whom and which modules of a feature are public. A wrong import fails the test, and the message says what to do. [Boundaries](../architecture/boundaries.md) explains the tables.

## What was considered

- **Microservices.** The service runs on one server. Running questions and private sessions live in the memory of that process. Several services would add a network between parts that call each other today.
- **A new framework.** Starlette already does what the service needs. A change of framework and a move of every file at the same time could not be checked one by one.
- **A plugin system.** Features that register themselves would hide what is active. The list in `app/main.py` shows every address and every background task in one place.
- **Folders by layer**, with all routes together and all models together. One change to the library would then touch every folder.
- **Everything of a feature in its own folder**, with its page scripts, tests and documents. The page is one document with one order of scripts, and the server publishes its whole folder. Tests and documents must not lie in there.

## What it costs

- Paths and import lines are longer.
- Moving a file means changing the paths in Dockerfiles, documents and tests. Tests in `tests/architecture/` find most of what was forgotten.
- A few relations between features stay. The chat uses the profile and the notices. The research uses three features, as the table below says.

## What would make us change it

One part needs another computer, for example because the private browsers need more memory than the server has. That part can then leave, because its borders are known.

## Where the structure differs from what one might expect

| What you see | Why |
| --- | --- |
| `app/core/database.py` and `app/core/queue.py` are files, not folders | The first is one function. The second is one class with its error and the check of its size. The tables belong to the features that save in them. |
| `timetable` is a feature of its own | It works on rows that the student types in or on an example. It uses the private sessions, but it needs no container and no sign-in at the university. Before, it shared a package with the student portal. |
| `clock.py`, `figures.py`, `dates.py`, `personal_data.py` and `web_policy.py` stand alone in `app/core/` | A folder called utils says nothing about its content. Here the name of the file does. `personal_data.py` is also copied alone into the image of the student portal. |
| `public_sites/` and `document_lines.py` are in `app/tools/` | The research, the calendar, e-Class and the portal use the first, and e-Class and the portal the second. Both use the document reader, and `app/core/` may not use the tools. |
| `reader_events.py` is in `app/tools/` | The two readers of the browser agent write with it, and the research reads what they wrote. It must stand where the agent's Python can import it. No feature uses it. |
| `container/` stands beside the feature, and the Dockerfile in `infrastructure/docker/` | The code in it and `policy.json` say what the browser may open. That is a rule of the feature. The server also imports some of these modules. Docker gets only `app/` to build from, so keys and saved chats cannot enter an image. The portal has its own `requirements.txt`. e-Class and the library use the one in `app/core/browser/container/`. |
| Features have no README | [Features](../features/README.md) has one page for each. A page also covers the scripts, styles and tests, which lie outside the folder of the feature. The first lines of each package say what its files do. Three readers in `app/tools/` do have a README. Each is a library with an interface of its own, used by the research and by features. |
| `docs/how-to/` exists | Steps for a change cross several features. They do not fit on the page of one. |
| `tests/` has `architecture/`, `evaluation/`, `scripts/` and `support/` too | The first checks the project itself. The next two test the folders of the same name outside `app/`. The last holds shared helpers and no tests. |
| `app/research/` imports three features | From the notices it takes the list of boards, so that the search and the panel know the same ones. From the portal it takes the list of pages and forms, so that Gemini knows when to offer the card. From the profile it takes the details that make an answer fit the student. A copy of any of these would soon differ. |
| The shared viewer knows two steps of the student portal | `THEIRS` in `app/core/sessions/visit.py` names the steps in which the student has a page of the portal to themselves. `app/core/browser/viewer.py` reads it to decide who may see the browser after the sign-in. One guard decides for every card, and only the portal has such steps today. When a second card needs them, let each card bring its own. |
