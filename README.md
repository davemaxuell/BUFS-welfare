# BUFS Student Assistant · Web app

[Service architecture](../design/architecture.md) · [Student records](../design/student-records.md) · [Interactive walkthrough](../design/architecture.html)

Students open the site in a browser. The server reads public sources over HTTP and uses [Gemini](model.py) for AI requests. It opens headless Chromium only for a page that needs a click. Research, notices and private questions can incur charges.

## Run the web server

From `playground`, configure a server-side `GOOGLE_API_KEY` or `GEMINI_API_KEY`. For development, the server also loads `../browser-use/.env`. Install `uv`, Chrome or Chromium and the [document reader dependencies](document_reader/README.md) on the server.

- On Windows, start the Docker Linux engine and run [`start.bat`](start.bat) to build the private browser and open the development site. It skips scope checks during development.
- On any supported server, run `uv run --project ../browser-use python server.py`. It listens on [127.0.0.1:7861](http://127.0.0.1:7861/) by default with scope checks enabled.
- Use **Recent chats** to reopen a conversation. **Stop** cancels a search.

## Hosting

Students only need a web browser. To self-host on the server, start Docker and run these commands from `playground`.

```sh
docker build -t bufs-portal:11 student_portal/records
docker build -t bufs-eclass:2 eclass
docker build -t bufs-library:2 my_library
uv run --project ../browser-use python server.py
```

- For a network deployment set `BUFS_PUBLIC_ORIGIN` to the exact external HTTPS origin, such as `https://assistant.example.edu`. Set `PORT` if needed. Restrict access to the backend port. The HTTPS proxy must preserve Host and Origin, stream events and support WebSocket upgrades on `/api/portal/display` and `/api/portal/files`. Allow eight minutes for a private request. Disable payload logging and session replay.
- Use a single server process. Active runs and private sessions live in memory. Keep `data`, the [notice store](../design/notices.md) and the [calendar](#academic-calendar) on persistent storage.
- This is a supervised setup. Use a trusted server and keep the Docker engine private. Before public access, isolate the public research worker from Docker, set usage limits and [verify live reports](../design/block-6-access.md).

## Student records

Ask **How many credits do I have left to graduate?** Review the proposed reports and choose **Sign in and check my records**. Complete BUFS sign-in inside the chat. The display closes after sign-in and the agent checks the approved reports. **Sign in only** pauses before reading. **Disconnect** ends the browser session.

The initial question is saved. The text of the approved pages the agent opens and private follow-ups can go to Gemini. Names, student numbers and contact details are hidden first. Private calls are billed separately from public research. Entering report lines manually is optional.

[How it works](../design/block-6g.md) · [Student guide](../design/student-records.md) · [Report dictionary](../design/student-portal.md)

## e-Class

Ask **Which lectures and assignments do I still need to finish on e-Class?** and choose **Sign in to e-Class**. Complete the sign-in on the real page inside the chat. The card then lists the deadlines, lecture videos, coming classes, notices, unread messages and attendance of every class, and what the course plans say for this week and the next one. In the same box, ask about anything else that e-Class holds for these classes, such as the course plan, a class file, a page that the professor wrote, a board, a message or a score.

The app only reads. It never hands in work or plays a video. Right after sign-in, up to 24 recent notices and the parts of the course plans that write a date go to Gemini. Each question sends the lines it needs, and the files and pictures it opens. The student's name, student number and contact details are hidden first, except inside a picture. These requests are billed separately from public research.

A link to a public course plan at `sugang.bufs.ac.kr` also works in a normal question, without a sign-in.

[How it works and what it does not read](../design/eclass.md)

## Library loans

Ask **When do I have to return my library books?** and choose **Sign in to the library**. Complete the sign-in on the real page inside the chat. The card then lists the student's loans with their due dates, reservations and sanctions. **Check again** reads them once more.

The app only reads. To extend a loan, the student follows the link to the library's own page and signs in there. The sign-in window lets one change through, the sign-in itself, and closes as soon as it is confirmed. Nothing about the loans goes to Gemini or to disk. If the library asks for its privacy agreement first, the student finishes that on the library's site.

The image builds on `bufs-eclass:2`, so build that one first.

The card's second tab shows the free study rooms. Ask **Is a study room free for four people tomorrow?** to open the card on that tab. The student narrows the list by day, number of people and length, and a link opens the library's booking form for that room and day. The app cannot book.

[How it works](../design/library.md)

## Web handoff tests

For an optional fictional account, prepare the headless browser once and enable the demo on a test server.

```sh
uv run --no-project --with-requirements student_portal/records/requirements.txt python -m playwright install chromium
uv run --project ../browser-use python server.py --portal-demo
```

Choose **Continue as demo student** to test automatic navigation. The [demo](../design/block-6g.md) uses bundled pages, with networking disabled for the portal browser. It is off by default. The chat still calls Gemini.

The following checks use scripted responses and fictional records. Build the image first to include the offline Docker test. It exercises the sign-in view with two fictional challenges.

```sh
uv run --project ../browser-use --with-requirements document_reader/requirements.txt --with-requirements student_portal/records/requirements.txt python -m pytest -q test_private_api.py test_private_records.py test_portal_view.py test_record_window.py test_portal_research.py test_portal_page.py test_portal_overview.py test_portal_answers.py test_class_lookup.py test_portal_files.py test_private_ui.py test_record_ui.py test_web_handoff.py test_eclass_flow.py
```

These check the help with forms and the window in which the student sends one. `test_portal_network.py` answers for the university on this computer and notes whatever truly leaves the browser. `test_form_picture.py`, `test_portal_typing.py` and `test_portal_container.py` also use the image, without a network. The last one goes through a whole form, from the first question to the student's own press.

```sh
uv run --project ../browser-use --with-requirements document_reader/requirements.txt --with-requirements student_portal/records/requirements.txt python -m pytest -q test_portal_forms.py test_portal_form_safety.py test_portal_form_records.py test_portal_controls.py test_portal_dialogue.py test_portal_network.py test_portal_typed.py test_portal_typing.py test_portal_hatch.py test_portal_card.py test_portal_container.py test_form_window.py test_form_picture.py
```

The e-Class connection builds on the same bridge, so its flow test belongs here too.

The e-Class checks use a fictional student and need Chrome, but no image.

```sh
uv run --project ../browser-use --with-requirements document_reader/requirements.txt --with-requirements student_portal/records/requirements.txt python -m pytest -q test_eclass_assistant.py test_eclass_board.py test_eclass_dates.py test_eclass_flow.py test_eclass_inside.py test_eclass_papers.py test_eclass_site.py test_eclass_ui.py test_eclass_window.py test_syllabus_site.py
```

The library checks use a fictional student and a practice library on this computer. They send every address that changes something and check that none arrives. The container test needs `bufs-library:2` and runs without a network.

```sh
uv run --project ../browser-use --with-requirements document_reader/requirements.txt --with-requirements student_portal/records/requirements.txt python -m pytest -q test_my_library_site.py test_my_library_flow.py test_my_library_window.py test_my_library_container.py test_library_ui.py
```

See the [workflow and trial notes](../design/block-6.md). The **paid** fictional checks `evaluation.portal_research`, `evaluation.records`, `evaluation.portal_menus` and `evaluation.timetable` all require `--threshold-usd` and `--max-requests`. Run `uv run --project ../browser-use --offline --no-sync python -m evaluation.records --help` for options. `--offline` controls dependency resolution only. The runner checks estimated spending between requests, so the final call may exceed the threshold.

## Question links

| ID | Created by | Purpose |
| --- | --- | --- |
| `message_id` | Browser, once per send | Identifies the question at `/t/{message_id}`. A retry uses the same UUID. |
| `conversation_id` | Server, on the first question | Groups the ordered messages and answers. |
| `run_id` | Server, on accepting a new message | Identifies the browser job, its progress and its terminal result. |

Question links require the original browser cookie. The server keeps questions, step logs and results in `data/conversations.sqlite3`. The tab keeps an unacknowledged send in session storage until it gets a receipt. Avoid submitting personal details.

A student can save a profile (name, major, entry year, year of study, domestic or international, an international student's nationality, interests, the languages they speak and want to learn, and a short note) without an account. The same cookie guards it, deleting chats keeps it, and clearing it removes the stored row. The page sends only the fields that changed, so an older tab cannot put old details back over newer ones. A chat keeps a copy of the details its answers used until that chat is deleted. The research goal request receives every saved field except the name, which no model sees.

The choices live in `static/profile-choices.js`: BUFS's majors, 198 countries and 83 languages, in Korean and English. `static/picker.js` is the searchable field that offers them, in the profile window and under an answer. The flags are one picture, `static/assets/flags.webp`, in the order of the countries. BUFS changes its majors from year to year. To compare the list with the college pages, run `uv run --project ../browser-use python check_majors.py`. It costs nothing and changes nothing.

Interests, languages and the note never decide what a rule or a date is. The intake uses them when a student asks for a recommendation.

That request also names the fields it relied on (`profile_used`) and the ones the answer depends on but nobody gave (`profile_missing`). The server drops a name that does not fit the profile and stores the used values with the turn. Under the answer the page shows them, for example **영어학부 · 2023학번 기준**, and opens the profile when tapped. Under the newest answer it offers the choices for each missing field. A choice is saved to the profile, and once none is missing the question runs again as a new paid search. Any other missing detail (`unknowns`) appears as text to reply with.

The page marks a notice **나에게 해당** when it is for a group the student is in, and **관심 분야** when it offers something the student said they want. Both come from one request. [Gemini compares](notices/_match.py) the saved fields, again without the name, with the audience it wrote down when it judged the notice. It is asked once for each notice and set of details, and the answers stay in memory, so a restart asks again. The list and its order are the same for everyone.

The list holds up to 10 notices of the university's boards and up to 5 of the [library's board](../design/library.md), so that a small library notice is not crowded out.

A filter button beside the notice tabs narrows both lists to **나에게 맞는 공지** (either label), **곧 마감** (seven days or less) or one board. It only hides cards, so the list the server picks stays the same for everyone. The choice lasts until the browser tab closes, and a notice it hides is not counted as seen.

## Understand the goal

Expand **Search goal** to review the objective, checks, constraints, missing context and plan. Only requested answers get numbered `checks`. Suggested extras in `optional_context` stay out of the browser task. A follow-up can request them explicitly.

**Local development** · Without `BUFS_PUBLIC_ORIGIN`, `start.bat` disables the scope check. Gemini gets the smaller goal prompt and schema without a scope decision. Live goal extraction and browsing still use tokens. The offline test suite uses no paid model calls.

**Guarded mode** · Restart the server without `--no-scope-check` to restore scope checks. This is the default for `server.py` and `build_app()`. Gemini evaluates scope and the goal together. A failed check stops the search.

Both modes allow one retry for a timeout, network interruption or temporary service error, subject to the [search limits](#search-limits). Only guarded mode retries malformed output. Each attempt has a 12-second limit and uses the same history and scope setting. See [Block 4G](../design/research-recovery.md).

| Decision | Behavior |
| --- | --- |
| `answer` | Research the goal with the question and previously approved full turns. |
| `answer_part` | Send only the approved goal to the browser and tell the student what was left out. |
| `greeting`, `refuse` | Return a fixed Korean or English reply without opening Chrome. |

The interface sends its language in `Accept-Language`. Guarded results include `decision`, `reason` and up to three distinct `dropped` reason codes. Unchecked development results carry `scope_checked: false` and stay out of approved browser history when checks resume.

## Research team

Several Gemini agents share the public research for one question. [The team](research_team.py) runs them in parallel and records what they find. [The design note](../design/research-team.md) explains the choices and the measured results.

| Agent | Input | Output |
| --- | --- | --- |
| Intake | The question, history and the numbered [link directory](leads.py) | The checks, plus the first links to open and searches to run |
| Scout | The results of up to four searches | Up to five results to open, or better searches |
| Reader | One whole source with its text, tables, attachments and pictures | Facts with exact quotes, and links worth following |
| Lead | Every finding, its source and any pictures behind it | The reply, another round for a named gap, or one page for the browser agent |
| Browser agent | The findings so far and one page to open | The reply |

- Agents name a link by its number, so they cannot open an address that nobody listed.
- The server looks for each text quote in its source. A quote it cannot find becomes a lead, and a reply cannot cite a lead. The lead agent compares quotes from pictures with the picture.
- A reply links a file by the page that offers it, because some sites refuse the file's own address.
- The lead agent lists what its reply takes for granted. The server sends a listed assumption back once, to look it up or to call it unconfirmed.
- A round ends when nothing is left to read, when readers have settled every check, or when the time kept for the reply begins.
- One step is one turn of the lead agent. Readers and scouts work within a step.

The next sections describe the shared memory and evidence rules. `python`, `record_research`, `recall_research`, `read_image` and the other tools named there belong to the browser agent.

## Research memory

Each run starts with empty notes in SQLite. Check IDs start at 1 in the order of the goal's questions.

- While continuing, Gemini sends `check_updates` with `python`, `search_public`, `read_image` or `bufs_sources`. Each update gives a `check_id`, an earlier `read_id`, `coverage` and a short `content` summary. Use `[]` when unchanged. The [model wrapper](research_updates.py) saves valid findings before the action runs. Invalid updates leave the action available.
- `record_research` saves up to 10 findings, leads or failed attempts together. A finding needs a `read_id` or source URL. Include a page or section when available. A finding or failed attempt can close a lead by referencing its `lead_id`.
- `recall_research` returns up to three notes for one check, newest first. Pass `next_before_id` as `before_id` to read older notes.

Readers save each fact with its quote. The browser agent chooses which facts to save. Search and reader tools record attempts automatically. A follow-up gets fresh checks and citations. [Block 4E](../design/research-awareness.md) covers the offline comparison.

## Deciding when to finish

Each check starts `open`. A note can update `coverage`. Only a finding linked to a usable read can mark a check `supported`. The server infers an ID when exactly one usable read matches the URL. When several reads share a URL, use the exact `read_id` from the image result or reader history.

Each subsequent turn asks Gemini to check existing reads first. It follows a promising lead for a missing fact that could change an answer, asks only for necessary student input or states what it could not verify. Once the required checks have support, it should finish unless new evidence changes the answer.

The current request shows the remaining research turns, reserving the final turn for delivery. The latest `read_id` tracks activity. Live `review_read_ids` list up to three readable sources per open check awaiting assessment. Only `supporting_read_ids` identify confirmed evidence. Ambiguous `candidate_read_ids` need an explicit choice. The progress snapshot stays out of replayed history. Chat and evaluation disable the separate Browser Use judge.

## Assessing evidence

Gemini delivers an `answer` and one `evidence` entry per goal check in the same call. Each entry has a `check_id`, a `verdict`, `read_ids` and a short `basis` giving the relevant fact or gap. A single read may support several checks. Direct answers need no separate note.

| Verdict | Meaning |
| --- | --- |
| `supported` | The source answers the question for this student and term. |
| `open` | Evidence is missing or insufficient. |
| `mismatch` | Guidance applies to a different situation. |
| `conflict` | Applicable sources still disagree. |
| `needs_input` | Only the student can supply a necessary detail. |

Gemini assesses meaning and authority. The [server](evidence.py) verifies references against this run's reader log. Failed or empty reads, ZIP listings, visual placeholders and unreadable images cannot establish support. A partial read can support a clearly visible fact.

For a supported check, `read_ids: []` reuses its confirmed reads. Replacing any of them requires valid new IDs and a short `replacement_reason`. An unexplained change raises `changed_source`. The owner can inspect source changes in the research view.

A mismatch or conflict follows the source URL across pages for that check. If closer inspection resolves it, record the new finding with `coverage=supported`. The same source remains available for other checks.

An invalid assessment gets one correction opportunity within the existing step limit. If it remains invalid, the server keeps the supported summaries and any clarification question. The chat still receives `check_states` and `complete`, `partial` or `clarify`. Mismatches and conflicts stay open. Clarification takes priority.

## Source directory

The intake and lead agents see every link by section and number. The browser agent sees section names and can call `bufs_sources(section, page=1)` for up to six starting links. Pass `next_page` as `page` for more. Lookup reads local data and makes no network or model request. The agent can also go directly to other public sources.

[The directory](university-websites.json) started with the previous BUFS project's `src/sites/university-websites.json`. It includes public guides, [BUFS notice boards](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_uni) and the [Korea Student Aid Foundation notice board](https://www.kosaf.go.kr/ko/notice.do). To update it, add a name and URL under `links` and reference the name in one or more `sections`. Names sharing a URL appear together. A `withheld` entry hides that URL everywhere. Restart after edits.

The [university calendar](https://www.bufs.ac.kr/bbs/board.php?bo_table=gjb_schedule) shows a PDF in a viewer, and only the page's script names that PDF. The page reader treats a document named in a script as a file of the page, so the calendar is read with its page. The directory holds the board's address because BUFS replaces the post: `wr_id=1` is gone and the board now forwards to `wr_id=2`. That PDF covers March 2027 to February 2028.

## Academic calendar

The calendar is the last section of the side menu. It is open at first on a wide screen, and the browser remembers when a student folds it. The menu scrolls as a whole, so an open section is never squeezed. Only the recent chats scroll inside themselves, at up to 40% of the menu beside another open section. The calendar shows two sources together. [One module](academic_calendar.py) keeps the university's academic dates through an agent. [Another](korean_holidays.py) keeps Korea's public holidays and observances.

- **Schedule.** The server looks every ten minutes. An update is due when none has succeeded since 00:00 on the 1st of the month in Korea, so a server that was off on the 1st catches up when it starts. After a failure or a restart in the middle of an update it tries again in ten minutes, then waits twice as long each time, up to a day. The saved dates stay on screen.
- **Agent.** Gemini gets the current calendar pages with their pictures and files. It can search BUFS or Naver, open a result, and return the dates of the running school year and any later one.
- **Checks.** Code compares each date with the weekday printed beside it. It refuses a source outside `bufs.ac.kr` or one that the agent was not shown. A saved date of a year that was read again stays until the agent reports that BUFS moved or dropped it.
- **Saved years.** An update replaces only the years it found and never a finished one. BUFS takes down a year's page when it posts the next one.
- **Moved dates.** BUFS does not correct the yearly calendar when a notice moves a date. An entry that follows a notice keeps that address in `notice`, and every update shows the notice to the agent again. When a saved date is missing from an answer, code asks the agent about it once, even if the agent says it is gone. The agent then decides.
- **Undo.** When an update changes anything, `previous-YYYY-MM-DD.json` keeps the calendar from before it. To go back, run `uv run --project ../browser-use python academic_calendar.py previous-2027-01-01.json` with that file's name. It costs nothing, and the next update waits for the next month.
- **Kinds.** The agent also says what each date is: `class`, `exam`, `registration`, `break`, `ceremony` or `holiday`. Each kind has a colour in [the stylesheet](static/academic-calendar.css), and `observance` has a seventh. Any two kinds can meet on one day, so the colours were chosen to stay distinct in every pair, also with red- or green-blind vision.
- **Public holidays.** The server reads them once a day, free and without a key. [holidays-kr](https://github.com/hyunbinseo/holidays-kr) alone decides the days off, because it republishes the government's almanac (월력요항) with substitute and election days. Google's public calendar adds English names and observances such as 어버이날. A holiday that the university lists too appears once. The almanac for a year comes out during the year before, and until then the calendar says that the holidays are not announced yet. A feed that fails or lacks a year it had before changes nothing.
- **Saved notices.** The page adds the deadline of each notice that the student saved. It is a dot beside the day's number and not a bar, because only three bars fit under a day and a deadline must never be the one left out. The list links to the notice.

`GET /api/calendar` returns the dates and `holidays`. They live in `state.json` and `holidays.json` in `data/calendar`, or in the folder that `CALENDAR_HOME` names. To update the holidays by hand, run `uv run --project ../browser-use python korean_holidays.py` from this directory. The same command with `academic_calendar.py` updates the academic dates and makes **paid** requests.

## Closing soon

The home screen's **곧 마감** strip lists what closes or begins within 14 days. [One script](static/closing-soon.js) builds it from the saved notices and the calendar already in the page, so it makes no request of its own.

- **Hours and later dates.** When a notice names the hour it closes, the line shows it and leaves once that hour has passed in Korea. What someone who applied must still do later, such as paying or registering, is a line of its own that starts with **신청했다면**.
- **What it shows.** The nearest day comes first, and a saved notice comes before a calendar date on the same day. Holidays are left out.
- **Nothing is dropped quietly.** Everything due within three days is always in sight. A button says how many later items there are. A note says how many recent saved notices have no known deadline, and whether the calendar failed to load.
- **Days are Korean days**, wherever the student is. A page left open turns the day within a minute.
- **Moved deadlines.** `GET /api/notices` also sends `standby`, the notices that the server still rechecks although they are not on the panel. The page copies their deadlines to the student's saved notices. A saved notice that the server no longer follows keeps the last deadline the page saw, marked **확인 필요**.
- **Dismissal.** The close button hides the strip for the rest of the day in Korea and keeps that choice across reloads and tabs. It comes back on the next Korean day, or sooner if a new or moved deadline, a new undated saved notice, or a calendar load error appears.

## Search formulation and history

The intake agent writes the first queries. A scout can replace a weak query, and the lead agent can order new ones for a gap. They can change language, borrow terms from a source and broaden or narrow a search while keeping the student's constraints. The server never repeats a query on the same source in one run. The tools below belong to the browser agent.

- `search_public(check_id, query, source, page)` searches BUFS or a named board. Naver appears only when both local credentials are set. Each completed attempt saves its query, page, source and outcome. A blocked or unreadable page stays distinct from an empty result.
- `record_search` adds the agent's observation to a `search_id`. For searches run directly in Chrome, the agent supplies the query and source. Those entries carry `origin: browser`.
- `recall_research(check_id, searches=true)` retrieves three recent attempts at a time. Search hits remain leads until the agent reads the underlying sources. A new run starts with empty history.

See the [search baseline](../design/search-evaluation.md) and [live reader evaluation](../design/research-evaluation.md). From this directory, `uv run --project ../browser-use --no-sync python evaluate_search.py` lists the cases without contacting Gemini. Add `--live work` to run one paid case in a temporary workspace. The `empty` case simulates a first round with no BUFS matches.

The evaluation reports requested actions, actual reads, notes with citations and checks still missing a finding. `--steps 8 --timeout 210` gives the browser eight steps and 210 seconds. The final step is for delivery and may have one repair attempt. These flags and the optional `--focused` instruction affect only the evaluation.

## Recovery evaluation

The [Block 3B report](../design/recovery-evaluation.md) compares real Gemini decisions on synthetic pages. From `playground`, rescore saved runs offline with no API calls.

```powershell
uv run --project ../browser-use --offline --no-sync python evaluate_recovery.py --replay ../output/recovery-evaluation.json
```

For a **paid** run, replace `--replay ../output/recovery-evaluation.json` with `--live retry --save ../tmp/new-retry.json`. Choose an unused output path. The `empty` case allows a directory shortcut. The `retry` case removes it. Use `--trial` to test the optional stopping instruction. The runner uses a temporary local site and headless Chrome. Saved links use `campus.test` to identify the fixtures.

The scorer checks expected values, links, usable source reads and the final decision. A response that also mentions a competing value goes to review. Later searches and repeat counts are diagnostics. Search and read counts cover instrumented tools only.

## Evaluation engine

[Block 4B.1](evaluation/README.md) validates student conversations, records isolated runs, resumes interrupted batches and compares independently reviewed results. Preview the dataset with `uv run --project ../browser-use --offline --no-sync python evaluate.py validate`. Only `run --live` and `resume --live` in this tool use Gemini.

## Answer presentation

The chat renders `answer` as Markdown and uses `completion` for the complete, partial or clarification heading. It makes no extra model call. See [answer presentation](../design/answer-presentation.md) for the link policy, limits and screenshots.

Gemini can select up to six distinct images in its existing answer turn. It supplies a read ID, a short caption and the position in the answer. The server checks each selection against the inspected document and the reviewed evidence. [Visual answers](../design/answer-presentation.md#visual-answers) covers placement, privacy, storage limits and screenshots.

Run `uv run --project ../browser-use --no-sync --with-requirements document_reader/requirements.txt python -m pytest -q test_answer_view.py test_answer_integration.py test_answer_images.py` for the renderer checks and a local Chrome conversation through the chat API. The tests use scripted replies and a temporary database.

## Reading sources

[`sources.py`](sources.py) opens a public address without Chrome. It returns the page, its attachments and its pictures as one source for one reader. A long source is split among up to three readers. The server opens public web addresses only and checks every redirect. It names whatever it had to leave out.

The university library's site is a script, so [`library_site.py`](library_site.py) reads its public pages from the data behind them, and each book or other entry is quoted and linked by itself. `중앙도서관` is also a search source that leads to the catalogue's results. The page reader never requests the library's sign-in, account or paid-database addresses, or the thesis repository, whose robots.txt forbids programs.

The browser agent reads the same kinds of source in its own workspace. Its Python cells run in order. Up to three independent search and image calls can overlap, subject to the [search limits](#search-limits).

| Source | How the browser agent reads it |
| --- | --- |
| [Web page](web_tools/README.md) | `wt.fetch_page` for static HTML, `wt.current_page` for the open tab, `wt.parse_page` for saved HTML |
| [Attachment](document_reader/README.md) | `dr.fetch_document` for a link, `dr.read_document` for downloaded bytes |
| [Scan or poster](vision_reader/README.md) | Save a visual in the workspace and call `read_image`. A follow-up can reuse a complete transcript when the image bytes, region and reader settings match. |

`recall_research(check_id, reads=true)` returns up to three reader attempts, newest first, including unassigned reads. Each entry records the source when available, an outcome and a short description. Raw browser navigation and arbitrary Python requests are outside this history. Only a saved finding changes `without_findings`.

The server removes the workspace and temporary files after each run. A bounded in-memory transcript cache is private to the conversation and clears on restart. Only selected display copies persist in SQLite. When image calls use tokens, the result includes `vision_tokens` as a breakdown of the total `tokens` and estimated cost.

The launcher installs Python dependencies. For Korean documents, Word files and PDF text, install Node.js 20+ and run `npm ci --omit=optional --ignore-scripts` once in `document_reader/node`. The [offline integration test](test_reader_integration.py) uses local Chrome and a scripted model.

## Search limits

[Block 5 workflow and checks](../design/run-reliability.md) · **Developer mode** shows live steps, tokens and estimated cost. Open **Trace** for goal, research and image usage.

| Server option | Default | Applies to |
| --- | --- | --- |
| `--max-seconds` | 210 | Active time per message, starting with goal extraction |
| `--max-tokens` | Unset | Input plus output, counting cached input once |
| `--max-usd` | Unset | Estimated cost per message at the [configured prices](model.py) |
| `--workers` | 2 | Concurrent chat jobs in one server process, one per browser cookie |
| `--queue-size` | 8 | Waiting jobs before the server returns HTTP 429 |

Set options on `server.py` and keep `--no-scope-check` for local development. Token and dollar thresholds are checked **between model requests**. One request can cross a threshold. With either threshold set, each paid call waits for the preceding receipt, so readers work one after another and replies take longer. Missing usage stops further calls. The background notice service and evaluation batches have separate settings.

## API

- `POST /api/messages` accepts JSON with a UUIDv4 `message_id`, `task`, optional `max_steps` and optional `parent_id`. Use the latest message ID as the parent for a follow-up. Omit it for a new conversation. `notice_keys` lists up to 5 notices. It may name a notice the student saved earlier that is no longer in the panel. The server opens it through its own board. When a notice's page is gone, the response is 400 with `reason` set to `gone` and `notice_keys` naming every such notice. When the BUFS site does not answer, it is 503 with `reason` set to `unreachable`. To ask the latest answer again, send `retry_of` with the same value as `parent_id` and a new `message_id`. The server repeats that turn's question and notices, so `task` and `notice_keys` can be omitted, and the turn's `retry` is true. A turn still being researched returns 409. The response includes all three IDs and the question URL.
- A new message returns 201. A retry returns 200 with the original IDs. A changed payload under the same ID or a stale parent returns 409. A full queue returns 429 with `Retry-After`, preserving the current search and the draft.
- `GET /api/messages/{message_id}` returns the full conversation, including each turn's `goal` (or `null`), saved progress and result. `GET /api/conversations` lists this browser's chats (`conversation_id`, `message_id`, `status`, `title`, `renamed`, `pinned`, `updated_at`): every pinned chat first, newest pin first, then the 50 most recently updated. With `?q=` (up to 100 characters) it lists up to 50 chats whose own title or any question contains the text, ignoring case. `PATCH /api/conversations/{conversation_id}` takes `title` (1 to 80 characters, or `null` to go back to the first question) and `pinned`, and answers with the updated item. `DELETE /api/conversations/{conversation_id}` (JSON content type, no body) deletes every message of that chat for this browser and answers 204, also when nothing matched. `DELETE /api/conversations` does that for every chat. A queued or running search in them is stopped.
- `GET /api/runs/{run_id}/research` returns the goal, notes, searches, reads, progress, evidence, completion, open leads, step counts and latest usage for this browser.
- `GET /api/runs/{run_id}/images/{slot}` returns a retained JPEG for the owning browser. Add `?size=preview` for the thumbnail. The completed reply and conversation snapshot include `images` only when copies exist.
- `GET /api/runs/{run_id}/events?after=0` streams newline-delimited JSON. Resume with the last step number. Queue position, goal and live `usage` snapshots replay independently of steps. `POST /api/runs/{run_id}/stop` takes an empty JSON object.
- Terminal results separate `queue_seconds` from active `seconds`. A budget stop can return `completion: partial` and a `limit_reason`. With `usage_incomplete`, totals cover only received usage.

The oldest eligible message starts when a slot opens. An accepted follow-up supersedes its parent and starts a fresh browser with the prior messages and answers. The worker waits for cleanup before releasing the slot. Restarting marks unfinished jobs interrupted and never resubmits them.

From this directory, run the offline tests with `uv run --project ../browser-use --no-sync python -m pytest -q`.
