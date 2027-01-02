# The research

This page shows how the AI finds and checks a public answer, for somebody who must change it. [Research](../features/research.md) has the details of each part and the measurements. [Settings and limits](settings-and-limits.md#research) has the numbers.

Agents decide what things mean. Code decides what may run, opens addresses, and checks references. There are no lists of keywords.

## The steps

```mermaid
flowchart TB
  drive["drive()<br>run.py"] --> goal["understand_goal()<br>agents/goals.py"]
  goal -->|greeting or refuse| fixed["scope_message()<br>agents/scope_replies.py"]
  goal -->|only private records can answer| offer["PRIVATE_LOOKUP and an offer<br>agents/scope_replies.py"]
  goal -->|Goal with checks| wave["Team.wave()<br>agents/team.py"]
  wave --> search["Team.search()<br>search/public_search.py"]
  search -->|many results| scout["scout<br>picks links"]
  search -->|few results| open
  scout --> open["Team.open()<br>public_sites/sources.py"]
  wave --> open
  open --> read["Team.read()<br>one reader for each source"]
  read --> record["Team.record()<br>checks each quote"]
  read -->|links worth following| open
  record --> lead["Team.lead()"]
  lead -->|NextMoves| wave
  lead -->|one page needs a click| browse["_browse() in run.py<br>browser agent in Chrome"]
  lead -->|Reply| look["Team.second_look()<br>is something missing?"]
  look -->|yes| lead
  look -->|no| delivery["ResearchAnswer.delivery()<br>agents/progress.py"]
  browse --> delivery
  delivery --> review["review()<br>evidence/checks.py"]
  review --> finish["finish()<br>the result"]
  fixed --> finish
  offer --> finish
  limit["A limit is reached"] --> limited["limited_delivery()<br>agents/progress.py"]
  limited --> finish
```

Paths in the picture start in `app/research/`, except `public_sites/sources.py`, which is in `app/tools/`.

`Team.wave` starts searches and readers at the same time. A round ends when nothing is left to read, when readers have settled every check and the pages that are already open have had 8 more seconds, or when the time kept for the reply begins. In a [thorough search](../features/research.md#a-thorough-search) a settled check does not end the round. Then the lead sees all findings together. One **step** is one turn of the lead, whatever its team did in between.

## The agents and their prompts

| Agent | Started by | It may | It may not |
| --- | --- | --- | --- |
| Intake | `understand_goal` | Decide the scope, write the checks, name the first links and searches, say that a private card is needed | Research or answer |
| Scout | `Team.search` | Choose up to five search results, ten in a thorough search, or ask for one or two better searches | Read a page |
| Reader | `Team.read` | Report facts with quotes from one whole source, and name up to three links to follow. From a long list, report up to five entries that fit | See other sources or the findings of others |
| Lead | `Team.lead` | Answer, send the team out again, or hand one page to the browser agent | Open anything itself |
| Second look | `Team.second_look` | Name what this student would still need and a finished reply leaves out | Search, or change the reply |
| Browser agent | `_browse` | Use Chrome and Python in a folder of its own, search, read pictures, take notes, answer | Sign in or send a form. The instructions forbid it. Code only keeps it away from the sites in `NOT_FOR_BROWSER`. If the lead hands it a page of them, a reader opens that page instead. |
| Image reader | The tool `read_image` of the browser agent | Transcribe a picture | Decide what it means |
| The agents of a roadmap | `make_roadmap` | [Draw the way to a goal](../features/roadmap.md#who-does-the-work). Their teams use the scout and the reader of this table. | Use the browser agent |

All of them use the model named in `app/core/ai/model.py`. The scout, the readers, the lead and the second look each make one request without tools. `Team.ask` tries once more after a failure, except for the second look.

| Prompt | File |
| --- | --- |
| `SCOPE_INSTRUCTIONS`, `GOAL_ONLY_INSTRUCTIONS`, `GOAL_INSTRUCTIONS` for the intake | `app/research/agents/goals.py` |
| `SCOUT_INSTRUCTIONS`, `READER_INSTRUCTIONS`, `LIST_INSTRUCTIONS` for the reader of a long list, `LEAD_INSTRUCTIONS` with `MAY_ASK` or `MUST_REPLY` | `app/research/agents/team.py` |
| `REPLY_SOON` and `REPLY_LATER`, when the lead replies in a usual and in a thorough search | `app/research/agents/team.py` |
| `LOOK_INSTRUCTIONS` for the second look, `SENT_BACK` and `LOOK_FOR_IT` for the lead after it | `app/research/agents/team.py` |
| `BROWSER_INSTRUCTIONS` | `app/research/agents/goals.py` |
| `ANSWER_INSTRUCTIONS`, the tone and form of an answer, for the lead and the browser agent | `app/research/agents/goals.py` |
| `SKILLS` and `ROADMAP`, what a [skill](../features/research.md#a-question-with-a-skill) adds for the intake, the lead, the second look and the browser agent | `app/research/skills.py` |
| The tasks and instructions of the three teams, the planner and the last look of a [roadmap](../features/roadmap.md) | `app/research/agents/roadmap.py` |
| `next_step`, the short advice before each turn of the browser agent | `app/research/agents/progress.py` |
| `AGENT_GUIDE`, how the browser agent reads pages and documents | `app/tools/web_tools/__init__.py`, `app/tools/document_reader/__init__.py` |
| `INSTRUCTIONS` of the image reader | `app/tools/vision_reader/_reader.py` |

**The descriptions of the fields are prompts too.** Gemini gets the schema of `Goal`, `Moves`, `Reading`, `Reply`, `NextMoves` and `SecondLook` with every `description` in it. Changing one changes the behavior.

`GOAL_INSTRUCTIONS` also lists the pages and forms of the student portal. It takes them from `app/features/student_portal/container/catalog.py`, so a new portal page reaches the intake without a change here.

The fixed sentences that a student gets without an answer are in `app/research/agents/scope_replies.py` and `app/research/agents/progress.py`.

## Where a question leaves the public path

The intake sets fields of `Goal`, and `drive` turns them into an `offer`. An offer suggests a private card. It never starts a sign-in.

| The intake says | Research | `offer` | On the page |
| --- | --- | --- | --- |
| `records` is `only` | None | `student_records`, `eclass`, `library` or `study_rooms`, from `records_on` | The card opens by itself. |
| `records` is `also` | Only the public part | The same | The card opens by itself below the answer. |
| `form_may_help` | All | `portal_form` | A button below the answer |
| `portal_may_help` | All | `portal_guide`, only if the answer is `partial` | A button below the answer |

A result has one offer. The first row that fits wins. A card opens by itself only for a question that was sent a moment ago. In a chat that is opened again, there is a button.

With `also`, the agents get the goal and not the student's own words, so the private part does not reach a public search. `app/features/chat/conversations.py` keeps private turns out of later questions.

## Search, open, quote

**Search.** `search` in `app/research/search/public_search.py` asks one of these sources: the whole site `BUFS`, one of its notice boards by name, `Web` for everything else, the library's catalogue `중앙도서관`, or the list of [scholarships from outside BUFS](../decisions/outside-scholarships.md) `교외장학금`. `Web` needs the key of [Tavily](../decisions/web-search.md). Our own [SearXNG](../decisions/searxng.md) answers what Tavily cannot. Without it, `Web` is closed while the searches of the month are used up. A search of the web names the language of the pages it wants. A failed search is an outcome and never an error. The browser agent cannot search the last two.

**Link numbers.** `LinkBook` in `app/research/search/leads.py` gives each known address a number. It begins with the list in `app/research/search/university-websites.json`, then takes attached notices, addresses from the conversation, and links found on the way. The intake, the scout, the readers and the lead name a link by its number, so they cannot open an address that nobody listed. The browser agent is not bound to these numbers. The lead and the second look see 25 of the links that nobody has opened. Those that an agent chose come first, then what the latest round of searches found. In a round, the best result of every search comes before the second best of any.

**Open.** `Library.open` in `app/tools/public_sites/sources.py` returns a page with its tabs, attachments and pictures. It opens public addresses only and checks every redirect. The library's site, the course plans, the dormitory's notices and menu and the outside scholarships have readers of their own, `app/tools/public_sites/library.py`, `app/tools/public_sites/syllabus.py`, `app/tools/public_sites/dorm.py` and `app/tools/public_sites/scholarships.py`. What it could not include is named, and the lead sees that.

**Quote.** A reader gives a quote with every fact. `quoted` in `app/research/agents/team.py` looks for the quote in the text that the reader saw. If it is not there, the fact is saved with the kind `lead`. That is only a hint, and no answer can cite it. Code cannot check a quote from a picture, so the lead gets the picture too.

**The browser agent** gets the same readers as Python modules. Only `app/tools/` is on the path of its Python, which cannot import `app`. That is why `web_tools`, `document_reader` and `reader_events` are imported by their bare names. See [Bare tool names](../decisions/bare-tool-names.md). It reports each read in a file, and `ReaderLog` in `app/research/evidence/reader_log.py` checks and numbers these reports.

## How a reply is checked

1. `problem`, inside `Team.lead`, looks for wrong references, for addresses that are not listed, and for facts that the lead took for granted. The lead gets one chance to correct them.
2. `Team.credit` drops every read without a checked finding. It also notes that the lead chose the others, so a page that confirms the same check later cannot take the reply back. `_without` removes addresses that are still not listed.
3. `Team.second_look` asks another agent what the reply leaves out. If it names something, the lead gets the reply and the list, and may send the team out before it writes again. The new reply passes steps 1 and 2 too.
4. `review` in `app/research/evidence/checks.py` makes one row for each check. A `supported` check needs a usable read that nobody disputed.
5. `ResearchAnswer.delivery` in `app/research/agents/progress.py` decides the outcome. If a row still has an issue, it does not send the free text. The student gets the short facts of the supported checks and a sentence that the rest could not be confirmed.
6. `AnswerImages.select` in `app/research/evidence/answer_images.py` keeps pictures only from reads that support the answer.

The browser agent sends its reply through the same steps 4 to 6. `ResearchModel.answer_schema` returns a wrong reference to it once.

| `completion` | When |
| --- | --- |
| `clarify` | A check needs a detail that only the student knows. |
| `partial` | A check is open, or a limit ended the run. |
| `complete` | Every check is supported. |

These checks show that a source was read and that its words are quoted correctly. They do not prove that the agent understood it.

## What is remembered

**Within a run**, `ResearchMemory` in `app/research/memory/notes.py` holds the notes, reads and searches. `Team` and the browser agent write to the same one. Each entry goes to `on_step` and from there into the database, so the page can show the trace later.

**For the next question**, `Conversations.question` in `app/features/chat/conversations.py` builds a `Question`.

| The next run gets | Used by |
| --- | --- |
| The earlier questions and answers, without private turns | The intake |
| The turns that the scope check approved | The later agents, if this question is approved as a whole |
| The addresses in earlier turns, and their notices | `LinkBook`, so that a follow-up can return to a page |
| Transcripts of pictures, for the 8 conversations used last, until a restart | The image reader |
| The saved profile | The intake only. It writes what matters into the goal. With the skill `/자격` the agents that write the reply or look at it get it too, without the note. So do the planner of a roadmap and the last look at it. |
| The latest roadmap of the chat with its sources | The planner, if the message changes that roadmap |
| The messages that a reply to our question or a retry goes on with | `Question.skill`, so that a skill stays |

The notes and reads of an earlier run are not passed on. A follow-up reads its sources again. Public pages from the last 15 minutes [come from memory](../decisions/copies-of-public-pages.md) then. Without the scope check no turn counts as approved, and the later agents get the whole history.

## How limits end a run

`RunLimits` in `app/research/limits.py` holds the limits, and one `RunMeter` counts for the whole run.

- **Before each request to Gemini**, `MeteredModel` asks whether a limit is reached. A request that has begun can go past a limit for tokens or dollars.
- **Before each turn of the lead**, `RunMeter.reserve` asks whether another round and a reply still fit. It keeps the last 30 seconds, and at least twice the size of the latest request. If they do not fit, the lead gets `MUST_REPLY` and can only answer.
- **At the time limit**, `drive` cancels everything.

If a limit ends the run without a checked reply, `limited_delivery` writes one without Gemini. It lists the confirmed facts with their addresses, and then the facts that were found but not fully checked, marked as such. The result is `partial` and has a `limit_reason`. [Reliable student searches](../features/research-reliability.md) has the tests of this.

If the lead gives no usable output twice, the browser agent takes over with the findings so far. It also gets a reply that the second look sent back, with what was missing.

A reply that stays `partial` gets one more step, `whom_to_ask` in `app/research/agents/office.py`. It [names an office](../features/research.md#naming-an-office) for the rest. With too little time left, the student gets a link to the guide instead.

After a second look there is a finished reply already. The student gets that one if anything fails later. `Team.run` sends it, and `drive` does so at the time limit.

## Where to change what

| Change | Place | Tests |
| --- | --- | --- |
| Which questions are in scope, what goes to a private card | `app/research/agents/goals.py` | `tests/research/test_goals.py`, `tests/research/test_private_offer.py` |
| How far a usual and a thorough search go | `USUAL` and `THOROUGH` in `app/research/agents/team.py` | `tests/research/test_research_team.py` |
| How the team works, what a quote must match | `app/research/agents/team.py` | `tests/research/test_research_team.py` |
| The tone of an answer | `ANSWER_INSTRUCTIONS` in `app/research/agents/goals.py` | Read some answers |
| What a skill asks for | `app/research/skills.py` | `tests/research/test_skills.py`, and read some answers |
| Which site a name opens | `SITES` in `app/research/skills.py` | `tests/research/test_skills.py` |
| How a roadmap is made and checked | `app/research/agents/roadmap.py`, `app/research/evidence/roadmap_check.py` | `tests/research/test_roadmap.py`, and read some roadmaps |
| A website in the list | `app/research/search/university-websites.json` | `tests/research/test_source_directory.py` |
| A search source | `app/research/search/public_search.py` | `tests/research/test_public_search.py` |
| How an address is opened | `app/tools/public_sites/sources.py` | `tests/tools/test_sources.py` |
| What counts as evidence | `app/research/evidence/checks.py` | `tests/research/test_evidence.py` |
| A limit | `app/research/limits.py`, or the constants in `app/research/agents/team.py` | `tests/research/test_run_limits.py` |

The tests use scripted replies and are free. They cannot tell whether a new prompt gives better answers. [Check a prompt](../how-to/check-a-change.md#check-a-prompt) and [Run an evaluation](../how-to/run-an-evaluation.md) say how to find out. New runs cost money.

[One picture of the whole service](../assets/service-workflow.svg) was drawn on 22 December 2026. Its research path is still right. Its notice box is older than the code. A student can attach up to five notices, and the library has five places of its own beside the ten of the university.
