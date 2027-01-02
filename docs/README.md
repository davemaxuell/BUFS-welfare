# Documents

Start with [Architecture](architecture/overview.md) to learn how the project works, or with [AGENTS.md](../AGENTS.md) to find the place of a change.

## Understand it

| Page | Answers |
| --- | --- |
| [Architecture](architecture/overview.md) | Which parts are there, and which module owns which rule? |
| [Start of the server](architecture/startup.md) | What happens between `start.bat` and the first page? |
| [A request and its answer](architecture/request-lifecycle.md) | How does a question reach the AI, and how does the answer come back? |
| [The research](architecture/research-workflow.md) | How does the AI find a public answer, and how is it checked? |
| [Saved data](architecture/data-and-storage.md) | What is stored where, and for how long? |
| [The private browser](architecture/private-browser.md) | How does a student sign in without giving us a password? |
| [Boundaries](architecture/boundaries.md) | Who may import whom? |
| [The page](architecture/frontend.md) | How are the scripts and styles of the page put together? |
| [Server addresses](architecture/http-api.md) | What does each address take and return? |
| [Settings and limits](architecture/settings-and-limits.md) | Which names, options and limits are there? |

Each feature has [a page of its own](features/README.md). The [decisions](decisions/README.md) say why something is as it is.

## Do something

| Task | Page |
| --- | --- |
| Add something | [A feature](how-to/add-a-feature.md), [a notice board](how-to/add-a-notice-board.md), [a sign-in card](how-to/add-a-sign-in-card.md), [a profile field](how-to/add-a-profile-field.md), [a document type](how-to/read-a-new-document-type.md) |
| Change something | [A limit](how-to/change-a-limit.md), [what is hidden](how-to/hide-personal-data.md), [a container](how-to/change-a-container.md), [the permission card](how-to/change-the-permission-card.md) |
| Test something | [A change](how-to/check-a-change.md), [the quality of the answers](how-to/run-an-evaluation.md) |
| Run it | [On this computer](how-to/run-locally.md), [on a server](how-to/host.md), [on Railway with fictional records](how-to/railway.md), and [SearXNG beside it for more web searches](how-to/set-up-searxng.md) |
| Open it to students | [Let students sign in with Google](how-to/sign-in-with-google.md), and [with their own Chrome](how-to/sign-in-with-own-chrome.md) at the student portal, e-Class and the library |
| Use it as a student | [Check a student record in web chat](how-to/student-records.md) |

## Look back

[Research](research/README.md) holds studies of the university's systems. The [archive](archive/README.md) holds plans, measurements and designs of earlier days, and the record of the restructuring of December 2026.

## Keep the pages true

- A page describes today. When the code changes, the page changes in the same commit.
- A page in `docs/archive/` is never updated, except for a broken link.
- `uv run pytest tests/architecture/test_documents.py` follows every link and every named path. It takes a few seconds.
