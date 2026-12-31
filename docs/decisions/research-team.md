# Why a team of agents

22 December 2026 KST · [How it works today](../features/research.md) · [Code](../../app/research/agents/team.py) · [What changed about the early finish](second-look.md)

**Several Gemini agents now share the research that one browser agent did alone.** On six saved messages the median wait fell from 95.8 to 28.3 seconds. The estimated cost of all six fell from $1.56 to $0.96. Every message was faster than its best earlier run.

Two cautions belong next to those numbers. One of the six replies was wrong for the day it was asked. The final code has also changed since that batch, and a question that triggers the new assumption check takes longer.

```mermaid
flowchart LR
  Q[Question] --> I[Intake agent]
  I -->|links to open| R[Readers, one per source]
  I -->|searches| S[Scout agent]
  S -->|best results| R
  R -->|links worth following| R
  R -->|facts with quotes| L[Lead agent]
  L -->|a named gap| R
  L -->|a named gap| S
  L --> A[Checked reply]
  L -.->|a page that needs a click| B[Browser agent] -.-> A
```

## Why one agent was slow

The old agent took one step at a time. Each step waited for Gemini, and each source waited for the step before it. Most BUFS pages, attachments and posters can be read over plain HTTP, so Chrome was rarely needed.

The team splits work by source, because sources are independent. Eight readers can work at once, and each sees one whole notice with its attachments and pictures. Splitting by question part would have read a shared notice twice.

The browser agent is still there for pages that need a click. No run in the final batch needed it.

## Who decides what

Agents judge meaning. Code schedules them and checks what can be checked. There are no keyword lists and no rules for particular topics.

- **Links have numbers.** An agent picks from numbered links, so it cannot open an address it made up. The server also removes any address from the reply that nobody listed.
- **Text quotes must exist.** Code looks for each quoted text in its source. A reply cannot cite a fact from text without a matching quote.
- **Pictures need a second look.** Code cannot check a quote from a poster. The lead agent gets the picture, and is told which pictures it was not given. A reply cut short by a limit lists picture facts as unchecked.
- **Files are linked by their page.** BUFS shows an error page to a student who opens an attachment's own address first.
- **Assumptions are declared.** The lead agent lists what its answer takes for granted. Code sends a listed assumption back once, to look it up or to call it unconfirmed.
- **Early finish.** When readers have settled every check, the lead agent starts after a grace of three seconds. A reader that has already sent its request finishes in the background, because that request is paid for.

## Measured on the pilot questions

The [4D](../archive/evaluation/live-pilot-4d.md), [4F](../archive/evaluation/live-pilot-4f.md) and [4H](../archive/evaluation/live-pilot-4h.md) pilots asked the same questions on 20 December. The team ran once per question on 22 December, two questions at a time.

| Question and saved run | Earlier seconds | Team seconds | Earlier median USD | Team USD | Reply |
| --- | --- | ---: | ---: | ---: | --- |
| [Dorm locker](../archive/evaluation/evidence/evaluations/team-d-dc02/runs/71d62bef-0086-4183-aa70-e14d9e65a920.json) | 59.5, 76.5, 97.3 | 21.5 | 0.115 | 0.131 | Correct place, free period, fee and cap. It omits the code sent to the phone. |
| [Course cancellation](../archive/evaluation/evidence/evaluations/team-d-nt02/runs/362623e4-e3b6-43d4-a564-e1d49f8f53e2.json) | 90.5, 99.8, 114.6 | 36.8 | 0.300 | 0.237 | Correct form, office, professor check and refund bands. It says early February, although the latest notice lets the date vary. Its direct link to the form opened an error page. |
| [Form and refund follow-up](../archive/evaluation/evidence/evaluations/team-d-nt02/runs/dc978e3e-0f6b-4256-a066-093763c4f03a.json) | 65.6, 118.1 | 32.1 | 0.233 | 0.158 | Correct file, amount and dates. The line breaks were missing, and its direct link had the same fault. |
| [Winter work-study](../archive/evaluation/evidence/evaluations/team-d-sc03/runs/07085376-f27d-4b11-9cb2-69f9a19ccd60.json) | 142.5, 153.1 | 30.3 | 0.480 | 0.222 | Correct round, deadline hour and eligibility. |
| [Free village bus](../archive/evaluation/evidence/evaluations/team-d-tr02/runs/528330b3-d7e9-4c1b-801c-31f599c784dc.json) | 88.7, 148.7 | 25.9 | 0.305 | 0.116 | **Wrong for that day.** The rule and the ID are correct. The reply says the student must pay now, but the winter session had started on 21 December, so weekday rides were free. |
| [Direct bus rumour](../archive/evaluation/evidence/evaluations/team-d-tr05/runs/0f3691d5-dc9b-4219-aafe-6a7cfc44ed45.json) | 73.0, 105.5 | 26.3 | 0.125 | 0.097 | Correctly unconfirmed, with the current buses. |

The table leaves out the 4F follow-up that failed after 12.1 seconds. The author of the change compared the replies with the reference notes and saved quotes. A second model checked them and found the bus and link errors. No person has reviewed them. The dorm locker question cost slightly more than before.

**These errors led to later changes.** The lead agent now returns a list of blocks, which code joins with line breaks. Files are linked by their page. The lead agent also declares its assumptions. A [trial that put today's date in the check](../archive/evaluation/evidence/evaluations/team-f-tr02/runs/97896c18-59ab-4ba6-a2bf-9a5c682eb524.json) repeated the wrong bus answer with more confidence, so that trial was dropped. When the lead call was replayed on both saved bus runs, it asked for the winter session dates instead of guessing.

## Limits

- **The final code has no full live run.** The assumption check was tested on the lead call alone, and the later fixes were tested offline. A question that triggers it needs another round. Earlier two-round runs of the bus question took 42.6 and 54.8 seconds.
- **One run per question is a small sample.** Network and Gemini speed vary between days.
- **A token or dollar limit slows the team.** The server then sends one request at a time, because it must know each cost before the next.
- **A quote proves that words exist, not that a summary of them is right.** The lead agent sees both, and the reply links to the source.
- **The pilots are six messages.** They do not cover pages that need a click, or many students at once.

Two other models reviewed the code. The first found six defects before the final batch, and the second found six more after it. All are fixed, with tests in [`test_research_team.py`](../../tests/research/test_research_team.py) and [`test_sources.py`](../../tests/tools/test_sources.py). All paid checks for this change cost about $2.96.
