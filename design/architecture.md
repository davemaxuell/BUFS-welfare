# BUFS Welfare architecture

[Interactive walkthrough](architecture.html) · [Student portal](architecture.html#timetable) · [Public workflow PDF, 20 Dec, single agent](../output/pdf/BUFS-welfare-workflow.pdf) · [Editable SVG](service-workflow.svg) · [Build history](build-history.md)

**A [team of Gemini agents](research-team.md) researches each question.** Readers work in parallel, one per source. A lead agent answers from their quoted findings or sends the team out for a named gap. The server manages the queue, checks references and enforces limits. No agent follows topic-specific search rules.

![A student question becomes a set of checks. Agents read sources in parallel, pursue gaps and submit citations for validation. The reply can be complete, partial or a clarification.](service-workflow.svg)

## Where decisions happen

| Component | Responsibility |
| --- | --- |
| [Chat](../playground/server.py) and [queue](../playground/runs.py) | [SQLite](../playground/conversations.py) links conversation, message and run IDs. Retrying the same message reuses its run. Each browser cookie gets one active slot. |
| [Goal](../playground/goals.py) | Gemini creates a check for each requested fact and picks the first links and searches. With scope checks enabled, mixed requests keep the allowed goal. Greetings and refusals skip Chrome. |
| [Research team](research-team.md) | Open [attached notices](notices.md), [directory links](../playground/source_directory.py) and search results in parallel. Each reader reports quoted facts from one source. The [browser agent](../playground/research_progress.py) takes over a page that needs a click. Follow-ups get fresh checks. |
| [Evidence](../playground/evidence.py) | Gemini judges relevance. The server finds each text quote in its source and checks cited reads against recorded findings. A valid reference alone cannot prove a claim. |
| [Visual answers](answer-presentation.md#visual-answers) | Gemini can place complementary posters and brochure pages beside the answer. The server retains selected images linked to supported evidence. |
| [Notices](notices.md) and [academic calendar](../playground/README.md#academic-calendar) | Two background agents keep the menu current. Gemini ranks new notices as they appear. It rereads the university calendar on the 1st of every month. Public holidays come from a free feed once a day, with no AI. |
| [Limits](run-reliability.md) | Goal, research and image calls share a budget. If a limit interrupts delivery, the server rechecks saved facts and reports gaps without another model call. |

## What we learned

- **The [locker replay](architecture.html#locker) shows persistence in action.** Both runs reached the dorm guide. 4F missed the parcel tab. 4H opened it and cited that read for both location and fees.
- **[Four live pilots](architecture.html#results) covered only six distinct messages in 19 attempts.** All three [4H replies](live-pilot-4h.md) passed answer and source review. The median wait was 65.6 seconds.
- **[Working in parallel](research-team.md#measured-on-the-pilot-questions) cut the median wait to 28.3 seconds.** The six messages also cost less in total. Each question ran once, and one reply was wrong for the day it was asked.
- **[Block 5 passed 647 offline tests](../output/evaluation-verification/5abc/summary.json).** Sixteen simulated clients produced 16 unique runs after retries. A [focused rerun](../output/evaluation-verification/architecture-review.json) passed all 242 checks.

## Block 6 · Student portal

One [web service](block-6g.md) serves chat, public research and private questions. [Gemini](../playground/goals.py) proposes a report by meaning. The student approves the scope and signs in on BUFS through a temporary browser in the chat. The [agent](block-6i.md) takes over that session and returns a cited answer.

The official BUFS sign-in page was reached. [End-to-end checks](../playground/test_web_handoff.py) used fictional records. A signed-in comparison with a real student remains pending.

The [e-Class helper](eclass.md) uses the same private channel and sign-in display. It closes the browser after sign-in, reads all classes of the student at once and sorts them by the dates on e-Class. Gemini judges the notices and answers questions about them.

## Before inviting students

The pilots allowed eight steps per message. Verify the current 30-step chat, the [research team](research-team.md) and shared limits together in one live check. Isolate the [Python worker](../playground/web_tools/README.md) from private files and secrets, enable scope checks and set [spending thresholds](../playground/README.md#search-limits).

Explain the [history settings](../playground/README.md) to students. Use fictional records for the first web trial. Ask whether students could act on the answer and whether it was worth the wait.
