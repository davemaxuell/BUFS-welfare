# BUFS Student Assistant

A web service that answers questions of students of Busan University of Foreign Studies (BUFS). It reads the university's public pages and notices, links every source, and says what it could not confirm. After a student signs in, it can also look at their student portal, e-Class and library records with them.

Two rules hold for every feature:

- The student sends every form. The app is built to submit nothing to a university site by itself, and [two gaps in that protection](docs/features/student-portal-access.md#filling-in-a-form-together) are known.
- The AI never gets a password. The student types it on the university's own sign-in page.

## Set it up

Install these on the computer that runs the server.

| Program | Needed for |
| --- | --- |
| [`uv`](https://docs.astral.sh/uv/) | Python 3.12 and all Python packages |
| [Git](https://git-scm.com/) | One Python package, browser-use, comes from a Git address |
| Node.js 20 or later | Korean documents (HWP, HWPX), Word files and the text of PDFs |
| Chrome or Chromium | Public pages that need a click, and the browser tests |
| Docker with the Linux engine | Private sign-ins only. Public questions work without it. |

Then run these commands in the project folder.

```sh
uv sync
npm ci --omit=optional --ignore-scripts --prefix app/tools/document_reader/node
```

Copy `.env.example` to `.env` and put your `GOOGLE_API_KEY` into it. Both model providers **cost money**. Add `DEEPSEEK_API_KEY` only to enable [DeepSeek for public work](docs/decisions/deepseek-first.md). Leave it blank to use Gemini Helium for everything. `.env` stays on your computer.

## Run it

On Windows, run `start.bat`. It builds the images for private sign-ins and opens the page.

Anywhere else, run `uv run python -m app.main` and open <http://127.0.0.1:7861/>. The option `--help` lists the settings.

[Run it on this computer](docs/how-to/run-locally.md) explains the difference and what costs money. [Host the service](docs/how-to/host.md) is for a server that other people can reach.

For a small trial with fictional records, see [Test on Railway](docs/how-to/railway.md). One web service keeps its SQLite database on a volume. The project can stay in local Git.

## Find your way

```
app/                    the web service
  main.py                builds the app, lists every address, starts the server
  config.py              where the folders and files are
  core/                  what several features need: database, queue, sign-in sessions, private browser, AI model
  features/              one folder for each service. A new feature goes here
    chat/                  questions, answers and saved conversations
    notices/               the notice panel and the check of the notice boards
    academic_calendar/     academic dates and public holidays
    profile/               what a student saved about themselves
    account/               the sign-in with Google, the privacy page, and deleting everything
    timetable/             a timetable that the student types in
    student_portal/        records and application forms of the student portal
    eclass/                e-Class
    library/               library loans and study rooms
  research/              how the AI finds and checks a public answer
  tools/                 the readers of documents, pictures and web pages
  frontend/              what the student's browser loads, with the same feature names
components/             React and Tailwind sources for the private permission card
tests/                  automated tests. They are free and need no key
evaluation/             measures how good the AI's answers are. Live runs cost money
scripts/                tools for developers
infrastructure/docker/  the private browsers and the Railway trial image
docs/                   architecture, features, how-to pages, decisions and history
third_party/            copies of other projects. The app does not use them
start.bat               builds the images and starts the server on Windows
```

The app and its tools make two more folders. `data/` holds saved chats, profiles, notices and dates. `output/` holds the results of evaluations. Neither ever enters Git.

## Configure it

| Name | Where | Meaning |
| --- | --- | --- |
| `GOOGLE_API_KEY` | `.env` | The key for Gemini Helium. Required. |
| `DEEPSEEK_API_KEY` | `.env` | Optional. Enables DeepSeek Flash for public source readers, notice processing and academic calendar updates while keeping conversations on Gemini Helium. |
| `TAVILY_API_KEY` | `.env` | Optional. Searches the web outside BUFS through [Tavily](docs/decisions/web-search.md). 1,000 searches a month are free. |
| `SEARXNG_URL` | `.env` | Optional, together with `TAVILY_API_KEY`. The address of [our own SearXNG server](docs/how-to/set-up-searxng.md), which goes on when Tavily cannot answer. |
| `BUFS_PUBLIC_ORIGIN`, `PORT` | The environment | The public address and the port of a server for other people |
| `BUFS_CONTACT` | `.env` | Whom a student can ask about their data. Optional. |

[Settings and limits](docs/architecture/settings-and-limits.md) lists every name, every option of the command line and the main limits.

## Test it

```sh
uv run pytest -n 6 -m "not browser and not docker"
```

These quick tests take about a minute. No test uses a key, saved chats or the network outside your computer. [Check a change](docs/how-to/check-a-change.md) says which tests belong to which change, and what the browser and container tests need.

## Change it

1. Read [Architecture](docs/architecture/overview.md). It is one page.
2. Find the place of your change in the table [Where a change goes](AGENTS.md#where-a-change-goes).
3. Follow [Contributing](CONTRIBUTING.md), or [Add a feature](docs/how-to/add-a-feature.md) if it is a new one.

AI coding agents read [AGENTS.md](AGENTS.md) first.

## Read more

| Folder | What you find |
| --- | --- |
| [Architecture](docs/architecture/overview.md) | How the parts work together, from the start of the server to the answer |
| [Features](docs/features/README.md) | One page for each feature with its files, settings, tests and extension points |
| [How-to pages](docs/README.md#do-something) | Steps for the common tasks, from a new notice board to hosting |
| [Decisions](docs/decisions/README.md) | Why it is built like this |
| [Archive](docs/archive/README.md) | Plans, measurements and designs of earlier days |
| [Changelog](CHANGELOG.md) | What changed, newest first |

For students: [Check a student record in web chat](docs/how-to/student-records.md).
