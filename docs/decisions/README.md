# Decisions

A decision record says why the project is built the way it is. Read the record before you undo something that looks odd. How a part works today stands in [Architecture](../architecture/overview.md) and [Features](../features/README.md), not here.

## The records

| Record | Date | What was decided |
| --- | --- | --- |
| [SearXNG when Tavily cannot answer](searxng.md) | 3 Jan 2027 | A free search server of our own goes on when the searches of the month are used up. It is off until its address is set, and Google has not agreed to it |
| [A login for developer mode only](login-for-developer-mode.md) | 2 Jan 2027 | Everybody can open the hosted site. The password of the trial now turns on developer mode, where no limit of the day holds |
| [The look follows SEED Design](seed-design.md) | 2 Jan 2027 | One file for the values, one set of parts and the gold of BUFS, without SEED's React packages. A test keeps it |
| [Copies of public pages for a quarter of an hour](copies-of-public-pages.md) | 2 Jan 2027 | Questions share the public pages that they read, and their connections. What a student pasted stays out, and asking again loads everything anew |
| [Saves that do not wait for the disk](saves-without-a-wait.md) | 2 Jan 2027 | A save no longer stops the whole server. A power cut can undo the last seconds, but never what a student deleted |
| [Whom to ask when an answer is incomplete](ask-the-office.md) | 2 Jan 2027 | The model chooses a contact by its number on the university's own list and writes a short Korean message. Code supplies the office and its telephone number |
| [A page that answers at once](fast-page.md) | 2 Jan 2027 | A question and another chat appear without a wait, and the browser keeps each file until it changes |
| [Scholarships from outside BUFS](outside-scholarships.md) | 2 Jan 2027 | The free monthly file of the Korea Student Aid Foundation is a source of the search. Code leaves out what has closed, and the agents judge the rest |
| [A roadmap behind an at sign](roadmap.md) | 1 Jan 2027 | Three teams, one planner and a check draw the way to a goal. It has its own limits, and a step without a source is called a suggestion |
| [Tavily for the wider web](web-search.md) | 1 Jan 2027 | One free search in place of Naver. It is off without a key. When the searches of the month are used up, [SearXNG](searxng.md) can go on |
| [Sites and notices behind an at sign](at-sign.md) | 1 Jan 2027 | `/` says what to do and `@` says what to use. A name opens a card, a title attaches a notice, and nothing is guessed |
| [Skills behind a slash](skills.md) | 1 Jan 2027 | A name at the start of a message and a few sentences for the model. No keywords and no rules for topics |
| [Keeping a student's deadlines current](student-deadlines.md) | 31 Dec 2026 | Ask once before an ambiguous search, propose date changes and export selected dates on the device |
| [The permission card](permission-card.md) | 31 Dec 2026 | Build the one React component locally and ship its assets with the page |
| [A window of the student's own Chrome for the student portal](lent-chrome-window.md) | 31 Dec 2026 | Our extension lends the server one window, and the reader of the container works in it |
| [A second look before the answer goes out](second-look.md) | 31 Dec 2026 | Open pages still count, another agent names what a finished reply leaves out, and a switch allows a thorough search |
| [Following public answers and notices](following-public-answers.md) | 31 Dec 2026 | Keep checklists with answers, revisions with bookmarks and opt-in watches with the student |
| [Signing in with the student's own Chrome](own-chrome-extension.md) | 30 Dec 2026 | Our own extension reads e-Class and the library where the server has no Docker |
| [A day without new questions after three refusals](misuse-block.md) | 30 Dec 2026 | Three requests that are misuse block a student for 24 hours, after two warnings and a measurement of the check |
| [Students sign in with Google](google-accounts.md) | 30 Dec 2026 | Google says who a student is, only the number of the account is kept, and two settings switch it on |
| [What stands before accounts](before-accounts.md) | 29 Dec 2026 | An amount for each day, one button that deletes everything, and private sign-ins that stay on their device |
| [A trial on Railway](railway-trial.md) | 29 Dec 2026 | One service, one volume and fictional records with no sign-in browser |
| [How we choose the model](deepseek-first.md) | 30 Dec 2026 | Optional DeepSeek Flash for public work and Gemini Helium for personal work and reviews |
| [One application with a folder for each feature](modular-monolith.md) | 29 Dec 2026 | One Python application, clear borders between its parts, and a test that keeps them |
| [The project owns its environment](own-project.md) | 29 Dec 2026 | Its own `pyproject.toml` and `uv.lock`, with browser-use fixed to one commit |
| [One database file](one-database-file.md) | 29 Dec 2026 | SQLite, one connection and one server process |
| [A private browser in a container](private-browser-in-a-container.md) | 29 Dec 2026 | The student signs in on the real page, in a browser that is thrown away |
| [A page without a build step](page-without-a-build-step.md) | 29 Dec 2026 | Classic scripts and a prebuilt browser viewer. The [permission card](permission-card.md) came later. |
| [Bare names for three tools](bare-tool-names.md) | 29 Dec 2026 | The browser agent's Python finds the readers and never the app |
| [Tests by kind](tests-by-kind.md) | 29 Dec 2026 | Folders say what a test is about, marks say what it needs |
| [Why a team of agents](research-team.md) | 22 Dec 2026 | Several agents share the research that one browser agent did alone |
| [Shorter student replies](answer-quality.md) | 20 Dec 2026 | The expanded writing instructions were refused, and the mandatory closing line was removed |
| [Recovering missing information](research-recovery.md) | 20 Dec 2026 | Tabs and closed sections are listed, and a failed goal is tried once more |
| [Research progress and follow-ups](research-awareness.md) | 20 Dec 2026 | The agent sees which questions are open and how many turns remain |
| [When to keep looking](research-decisions.md) | 20 Dec 2026 | Gemini follows a lead only if the missing fact could change the answer |
| [How the notice service was designed](notice-service.md) | 19 Dec 2026 | One writer, one state file, and what is due is read from that file |

[A second look](second-look.md) is about answers that leave something out. The records about signing in, accounts, the trial, the login for developer mode and the block after three refusals are about opening the service to students. The other records of 29 December describe the restructuring and older choices that nobody had written down. The three research records of 20 December were made for the single browser agent. The team replaced it for most questions two days later.

## Write a new record

Write one when a choice is hard to undo, or when a reader would ask "why not the usual way?". A small choice belongs in a comment beside the code.

Name the file after the choice, for example `one-database-file.md`, and add a line to the table above. Use this form.

1. **Date and status.** The status is "in force", or "replaced by" with a link.
2. **Situation.** What was true before, and what was wrong with it.
3. **Decision.** What the project does now.
4. **Reasons**, with the other choices and why they were not taken.
5. **What it costs.**
6. **What would make us change it.**

The six records before 29 December are older than this form and keep their own.

A record stays as it was decided. Correct a link or the name of a file that moved. If the decision itself changes, write a new record and change the status of the old one.
