# Research

A student gets an answer from public pages, with links to its sources. Several agents share the work for one question. Code schedules them, opens addresses, checks quotes and keeps the limits. There are no keyword lists and no rules for particular topics.

## At a glance

| | |
| --- | --- |
| Purpose | Find a public answer to one question and check what it may claim. |
| Entry points | `drive` in `app/research/run.py` takes one question from start to end. `app/main.py` gives it the limits, and `app/features/chat/runs.py` calls it.<br>`GET /api/runs/{id}/research` in `app/features/chat/routes.py` gives the record of a run to the page. |
| Source files | `app/research/run.py` starts the team, and the browser agent when it is needed.<br>`app/research/question.py` and `app/research/events.py` say what goes in and what comes out.<br>`app/research/limits.py` measures time and usage.<br>`app/research/agents/` understands the goal and does the work.<br>`app/research/search/` holds the searches, the numbered links and the source directory.<br>`app/research/memory/` keeps what was found.<br>`app/research/evidence/` checks the sources of an answer and its pictures. |
| Frontend files | `app/frontend/features/research/trace.js` and `trace.css` show the record under **Trace**. |
| Dependencies | `app/core/ai/model.py` and `app/core/clock.py`.<br>`app/tools/` reads pages, files and pictures.<br>`app/features/profile/` for the student's details, `app/features/notices/` for the boards to search, and the list of reports and forms in `app/features/student_portal/container/catalog.py`.<br>Outside services are Gemini, optional DeepSeek, public websites, the [list of scholarships](../decisions/outside-scholarships.md) at data.go.kr, optional [Tavily](../decisions/web-search.md) and our own optional [SearXNG](../decisions/searxng.md), which asks Google and DuckDuckGo. |
| Configuration | `GOOGLE_API_KEY` or `GEMINI_API_KEY`. For [public reading](../decisions/deepseek-first.md), `DEEPSEEK_API_KEY` is optional. `TAVILY_API_KEY` opens the web outside BUFS, and `SEARXNG_URL` [keeps it open](../how-to/set-up-searxng.md) when Tavily cannot answer.<br>`--max-seconds`, `--max-tokens`, `--max-usd` and `--no-scope-check` of `app/main.py`.<br>[Settings and limits](../architecture/settings-and-limits.md) lists the other numbers. |
| Tests | `tests/research/`, and `tests/tools/` for the readers.<br>`tests/integration/test_reader_integration.py` needs the browser agent's own Python, and some of its tests need Chrome.<br>[Run an evaluation](../how-to/run-an-evaluation.md) measures real answers and is **paid**. |
| Extension points | A public page to start from belongs in the [source directory](#source-directory).<br>A new kind of file belongs in a reader. See [Read a new document type](../how-to/read-a-new-document-type.md).<br>What an agent is told stands beside it in `app/research/agents/`.<br>To change a number, see [Change a limit](../how-to/change-a-limit.md). |

[Research workflow](../architecture/research-workflow.md) follows one question through the agents. [Why a team, and what was measured](../decisions/research-team.md) gives the reasons.

## Understand the goal

Intake can [ask one question](chat.md#before-a-search) when an unknown changes which sources to search. It uses the same call. The driver pauses before opening a source only for a public goal with an unknown and a usable question. Mixed scope, private records, missing profile fields, a reply to this question and retries bypass the pause. The question and suggestions stay out of the research assignment.

`app/research/agents/goals.py` asks Gemini Helium what the student wants to know. The answer holds an objective, numbered `checks`, constraints, missing context and a plan. Only requested answers become checks. Suggested extras stay in `optional_context`, and a follow-up can ask for them. Expand **Search goal** in the page to see all of it.

The same request picks the first links to open and the first searches to run. It can also say that the answer stands in the student's own records. Then a sign-in card opens instead of a web search. When `DEEPSEEK_API_KEY` is configured and the sanitized checks contain no personal identifiers, free-text profile note or student-pasted links, scouts and readers run on DeepSeek Flash while the lead stays on Gemini Helium.

The server can run with or without a scope check.

- **With the check.** This is the default of `uv run python -m app.main` and of `build_app()`. The model judges the scope and the goal together. A failed check stops the search.
- **Without the check.** `start.bat` runs like this on your own computer. The model gets a shorter prompt and no scope decision. Goals and searches still cost money.

Both modes try once more after a timeout, a network failure or a temporary service error. Only the mode with the check also tries again after malformed output. One attempt may take 12 seconds. See [Recovering missing information](../decisions/research-recovery.md).

| Decision | What happens |
| --- | --- |
| `answer` | Research the goal with the question and the earlier approved turns. |
| `answer_part` | Research only the approved goal and tell the student what was left out. |
| `greeting`, `refuse` | Return a fixed reply in Korean or English. No research. Three refusals can [block new questions](chat.md#after-three-refusals) for 24 hours. |

**A student who is not well is never an unrelated topic.** The instructions say so, because one of the two models refused messages like "I just want to disappear". The goal of such a question is to find who can help now. [Run an evaluation](../how-to/run-an-evaluation.md#check-one-part) says how to measure whom the check refuses.

A checked result carries `decision`, `reason` and up to three `dropped` reasons. An unchecked one carries `scope_checked: false`. It never enters the approved history when checks are switched on again.

## The team

`app/research/agents/team.py` runs the agents in parallel and records what they find.

| Agent | Input | Output |
| --- | --- | --- |
| Intake | The question, the history and the numbered [link directory](../../app/research/search/leads.py) | The checks, plus the first links to open and searches to run |
| Scout | The new results of up to four searches. Code opens up to three of them without asking a scout. | Up to five results to open, ten in a [thorough search](#a-thorough-search), or better searches |
| Reader | One whole source with its text, tables, attachments and pictures | Facts with exact quotes, and links worth following |
| Lead | Every finding, its source and any pictures behind it | The reply, another round for a named gap, or one page for the browser agent |
| Second look | A finished reply, with the findings and what nobody has read yet | What this student would still need and the reply leaves out, or nothing |
| Browser agent | The findings so far and one page to open | The reply |

- The server looks for each text quote in its source. A quote it cannot find becomes a lead, and a reply cannot cite a lead. The lead agent compares quotes from pictures with the picture.
- The server takes addresses out of a reply that nobody listed. A reply links a file by the page that offers it, because some sites refuse the file's own address.
- The lead agent lists what its reply takes for granted. The server sends a listed assumption back once, to look it up or to call it unconfirmed.

[Research workflow](../architecture/research-workflow.md) explains the numbers of the links, when a round ends and what counts as a step.

## Before the answer goes out

Two steps keep an answer from leaving something out. [The decision](../decisions/second-look.md) says what was measured.

- **Pages that are being read still count.** When readers have answered every check, the team opens nothing new. It waits up to 8 seconds for the pages that are already open, and the lead agent sees their facts too. A page that takes longer is named to the lead agent, so that it can wait for this page.
- **Another agent looks at the finished reply.** It lists what this student has to know to decide and act, and compares the reply with that list. The checks were written before anyone had read a source, so some needs show up only now, for example a second dormitory. A point that the reply calls unconfirmed also counts as missing, if a page that is still being read or a listed link is likely to state it. If something is missing, the lead agent gets the list. It sends the team out when a source is likely to have it, and then writes the reply again. What nobody finds is called unconfirmed.

There is one such look, and it may take 20 seconds. It is left out when the reply asks the student something, when the last round brought nothing new, and when only the time for the reply is left. If the look or anything after it fails, or if the new reply only asks the student something, the student gets the reply that was finished before.

## A thorough search

The student can switch on **꼼꼼하게 찾기** at the [chat box](chat.md#what-a-student-can-do), in English **Thorough search**. It is off at first.

| | Usual | Thorough |
| --- | --- | --- |
| Sources that are opened in one round | 8 | 16 |
| Results that one scout may choose | 5 | 10 |
| When readers have answered every check | The team opens nothing new | The team reads on |
| When the lead agent replies | As soon as the findings answer the checks | When no source is likely to add something that matters to this student |
| Looks at a finished reply | One | One after each further round, until nothing is missing |
| Rounds, seconds and the amount of the day | The same | The same |

`USUAL` and `THOROUGH` in `app/research/agents/team.py` hold the difference. The choice travels with the question as `thorough`, and the server does not save it.

## A question with a skill

A message can begin with [a skill](chat.md#skills). `Question.skill` in `app/research/question.py` finds it, and `app/research/skills.py` holds what it adds. What the agents usually get stays as it is.

| Who | What follows the usual instructions |
| --- | --- |
| Intake | What the student wants. A skill does not change what is in scope. |
| Lead agent, second look and browser agent | What helps the student most. With `/자격` also the saved details, without the name and the free note. |
| Scouts and readers | Nothing |

`@로드맵` is a skill too, but the lead agent, the second look and the browser agent do not work for it. It has [agents of its own](roadmap.md#who-does-the-work). The scope check then accepts a job, a career or further study in any field and country.

A message that begins with [a site](chat.md#sites-and-notices), such as `@e-Class`, is no question for the research. `card_of` in the same file finds the site, and `drive` offers its card at once and asks no model. With words behind `@도서관` or `@스터디룸` it is an ordinary question, because the library card cannot be asked anything.

## Reading sources

`app/tools/public_sites/sources.py` opens a public address without Chrome. It returns the page, its attachments and its pictures as one source for one reader. A long source is split among up to three readers. The server opens public web addresses only and checks every redirect. It names whatever it had to leave out.

The university library's site is a script, so `app/tools/public_sites/library.py` reads its public pages from the data behind them. Each book or other entry is quoted and linked by itself. `중앙도서관` is also a search source that leads to the catalogue's results. The page reader never requests the library's sign-in, account or paid-database addresses, or the thesis repository, whose robots.txt forbids programs.

The public course plans at sugang.bufs.ac.kr are drawn by a script too. `app/tools/public_sites/syllabus.py` reads them from the data behind them.

The dormitory's notices and weekly menu at dorm.bufs.ac.kr are drawn by a script as well. `app/tools/public_sites/dorm.py` reads them from the data behind them. The notice list shows the pinned and the newest notices of both dormitories, and each one is linked and can be opened with its pictures and files. The menu shows this week, and the next one when the site has it. The site answers these to a form POST, so the server posts to these three read addresses and to no other address, and follows no redirect of a POST. The page reader does not read the question board, because students write there under their own names, and the research says so. The browser agent is not kept from it.

Scholarships from outside BUFS come from a file that the Korea Student Aid Foundation (한국장학재단) publishes once a month at data.go.kr. `app/tools/public_sites/scholarships.py` reads it, and `교외장학금` is a search source that leads to the list. Any query gives the whole list, with every scholarship that is open or still to come, the next deadline first. Code leaves out only what has closed, and the agents judge what fits. Up to three readers share the list. Each one reports at most five scholarships of its share, and only these get into the record. The list also says who cannot apply and who must recommend the student. The page of an organisation adds the documents and how it chooses. Each scholarship is quoted and linked by itself, with the address of its organisation in the Foundation's own search, where a student can check the answer. The app answers these addresses from the file, which the server saves and renews by itself, so a question does not wait for it. It opens nothing else of that portal and keeps the browser agent from it. The list names its day, because it misses many newer scholarships. See [the decision](../decisions/outside-scholarships.md).

What a question reads in public stays in memory for 15 minutes, with its pictures and files. Another question, most often a follow-up in the same chat, then gets it without a request. An address from a student and whatever is found from there are never kept. Asking again loads everything anew. See [Copies of public pages](../decisions/copies-of-public-pages.md).

The browser agent reads the same kinds of source in its own workspace, with `app/tools/` and one tool of the server.

| Source | How the browser agent reads it |
| --- | --- |
| [Web page](../../app/tools/web_tools/README.md) | `wt.fetch_page` for static HTML, `wt.current_page` for the open tab, `wt.parse_page` for saved HTML |
| [Attachment](../../app/tools/document_reader/README.md) | `dr.fetch_document` for a link, `dr.read_document` for downloaded bytes |
| [Scan or poster](../../app/tools/vision_reader/README.md) | Save the picture in the workspace and call `read_image`. A follow-up can reuse a complete transcript when the image bytes, region and reader settings match. |

Its Python cells run in order. Up to three independent search and image calls can overlap. The server removes the workspace and the temporary files after each run. A small cache of transcripts stays in memory, private to the conversation, and is empty after a restart. Only the pictures chosen for the answer are saved.

## Source directory

`app/research/search/university-websites.json` lists public guides, the [notice boards of BUFS](https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_uni) and the [notice board of the Korea Student Aid Foundation](https://www.kosaf.go.kr/ko/notice.do). It started from the list of an earlier project of the owner.

To change it, add a name and an address under `links` and use the name in one or more `sections`. Names with the same address appear together. A `withheld` entry hides that address everywhere. Restart the server afterwards.

The intake and lead agents see every link by section and number. The browser agent sees the names of the sections and calls `bufs_sources(section, page=1)` for up to six links. It passes `next_page` as `page` for more. The lookup reads the local file, so it costs nothing.

The [university calendar](https://www.bufs.ac.kr/bbs/board.php?bo_table=gjb_schedule) shows a PDF in a viewer, and only the page's script names that PDF. The page reader treats a document named in a script as a file of the page, so the calendar is read with its page. The directory holds the board's address and not the post's, because BUFS replaces the post.

## Search formulation and history

The intake agent writes the first queries. A scout can replace a weak query, and the lead agent can order new ones for a gap. They can change language, borrow terms from a source and make a search broader or narrower, and they keep what the student asked for. The server never repeats a query on the same source in one run.

These tools belong to the browser agent, which works only when the lead agent hands it a page or gives no usable reply twice.

- `search_public(check_id, query, source, page)` searches BUFS or a named board. The source `Web` appears only when its key is set. Each attempt saves its query, page, source and outcome. A blocked or unreadable page is not the same as an empty result.
- `record_search` adds the agent's remark to a `search_id`. For a search made in Chrome itself, the agent supplies the query and the source. Such an entry carries `origin: browser`.
- `recall_research(check_id, searches=true)` returns three recent attempts at a time.

A search hit stays a lead until an agent has read the page behind it.

## Research memory

Each run starts with an empty `ResearchMemory` (`app/research/memory/notes.py`). Every note is saved in the chat database before an agent can use it. Check numbers start at 1, in the order of the goal's questions. Readers save each fact with its quote. The browser agent chooses which facts to save, with the tools below.

- It sends `check_updates` with `python`, `search_public`, `read_image` or `bufs_sources`. Each update gives a `check_id`, an earlier `read_id`, `coverage` and a short `content`. It sends `[]` when nothing changed. `app/research/memory/updates.py` saves valid findings before the action runs. An invalid update does not stop the action.
- `record_research` saves up to 10 findings, leads or failed attempts together. A finding needs a `read_id` or a source address. A finding or a failed attempt can close a lead through its `lead_id`.
- `recall_research` returns up to three notes for one check, newest first. Pass `next_before_id` as `before_id` for older ones. With `reads=true` it returns reading attempts.

What the browser opens by itself, and what its Python requests by itself, is not in this history. See [Research progress and follow-ups](../decisions/research-awareness.md).

## Deciding when to finish

Each check starts `open`. Only a finding linked to a usable read can mark it `supported`. The server works out the read when exactly one usable read matches the address. When several do, the agent must name the `read_id`.

Each later turn of the browser agent first asks the model to look at what was already read. It follows a lead for a missing fact that could change the answer, asks the student only for what it needs, or says what it could not verify. Once the required checks have support, it should finish.

The request shows how many turns remain and keeps the last one for the reply. `review_read_ids` lists up to three readable sources for each open check. Only `supporting_read_ids` name confirmed evidence. See [When to keep looking](../decisions/research-decisions.md).

## Assessing evidence

The model returns an `answer` and one `evidence` entry for each check in the same call. An entry has a `check_id`, a `verdict`, `read_ids` and a short `basis`. One read may support several checks.

| Verdict | Meaning |
| --- | --- |
| `supported` | The source answers the question for this student and term. |
| `open` | Evidence is missing or not enough. |
| `mismatch` | The guidance is for a different situation. |
| `conflict` | Sources that apply still disagree. |
| `needs_input` | Only the student can supply a necessary detail. |

The model judges meaning and authority. `app/research/evidence/checks.py` checks the references against the readers' log of this run. A failed or empty read, the list of a ZIP and an unreadable picture cannot support a check. A partial read can support a fact that is clearly visible.

- For a supported check, `read_ids: []` reuses its confirmed reads. To replace one, the agent gives new valid numbers and a short `replacement_reason`. A change without a reason raises `changed_source`.
- A mismatch or a conflict follows the source's address across pages for that check. A closer look can resolve it with a new finding and `coverage=supported`. The same source stays available for other checks.
- An invalid assessment gets one chance to be corrected within the step limit. If it stays invalid, the server keeps the supported summaries and any question to the student.
- The chat still receives `check_states` and `complete`, `partial` or `clarify`. A question to the student comes first.

## Application plans and source passages

The lead can include an optional application plan in its existing reply. It sees numbered findings and decides by meaning when a checklist would help. Each step cites one finding. A malformed suggestion drops out without asking the model again. The second look judges only the reply. When it sends the reply back, the lead gets the plan along with it and can give it again. A reply of the browser agent has no plan.

The schema for Gemini names no highest number of steps. Google copies an item for every place of a counted list and refuses a schema that grows too large, and the lead sends this one with every public question. The server alone enforces the limit.

`app/research/evidence/answer_sources.py` uses the final evidence review. Only a usable read for the same supported check can supply an entry. It looks for the words of a quote on the page, in the same order and with whole numbers, and shows them as the page writes them. Other marks between the words do not count, such as a list dash or a line break in a table cell. A gap is marked. Images have no text quote. Contacts in a passage are hidden. When there are more passages than the page shows, those of the plan come first. Then every page gets one before another gets its second, so that one long notice cannot crowd out the links to the others. The page receives selected passages and locations, never the lead's working notes in the answer.

Only a complete public reply without assumptions can carry a plan. A missing citation or a missing text passage drops the whole plan. So does a figure in an action that no passage of the answer states. It may be the passage of another step, because one step often joins two rules. Dates and hours are optional and checked against that step's own passage. An hour counts only for the day written right before it. The model still judges what an action means. Students can check the source themselves.

## Naming an office

When a reply stays `partial`, `whom_to_ask` in `app/research/agents/office.py` makes one more request to Gemini. It gets the question, what was confirmed, the reply and the list of contacts. It names a contact by its number on that list, or none, and writes the message. The office, the task, the room and the telephone number are then copied from the list, so the model cannot make up a contact. The list it sees has no telephone numbers.

`app/tools/public_sites/offices.py` reads the list from the [guide to the offices](https://www.bufs.ac.kr/bbs/board.php?bo_table=tmp_info_webzine) (기관안내) of BUFS, once a day and not for a question. So BUFS does not learn from it what somebody asked. The guide also names the staff. The reader takes only the task and the number of each row. The server saves the list in `data/public_sites/`, so it is there right after a restart. After a change in how the guide is read, the new list comes on the next day, or at the next start if you delete the file.

A failure never costs the reply. The student then gets the link to the guide. [The decision](../decisions/ask-the-office.md) has the reasons and the known gaps. `tests/research/test_office.py` and `tests/tools/test_offices.py` cover both parts.

## Limits

[Settings and limits](../architecture/settings-and-limits.md) lists every number with its owner. [Reliable student searches](research-reliability.md) explains what happens when a limit is reached. Turn on **Developer mode** in the settings to see live steps, tokens and estimated cost. A hosted server asks for [a login](account.md#developer-mode) first. Open **Trace** for goal, research and image usage.
