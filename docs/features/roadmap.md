# Roadmap

A student names a goal, for example `@로드맵 일본에서 마케터` or `@roadmap AI engineer in Korea`. They get the way there, by semester and vacation, from today on.

## At a glance

| | |
| --- | --- |
| Purpose | Find out what a goal asks for, find what BUFS offers for it, and put both into a calendar that fits this student. |
| Entry points | A message that begins with `@로드맵` or `@roadmap`. `wants_roadmap` in `app/research/question.py` finds the name, and `drive` in `app/research/run.py` calls `make_roadmap`. |
| Source files | `app/research/agents/roadmap.py` holds the agents, what they are told and their order.<br>`app/research/evidence/roadmap_check.py` checks figures, days and periods and writes the text version.<br>`ROADMAP` in `app/research/skills.py` tells the intake what the student wants. |
| Frontend files | In `app/frontend/features/chat/`:<br>`roadmap.js` and `roadmap.css` draw the road and its marks.<br>`application-plans.js` draws the first steps for My tasks.<br>`skills.js` offers the name behind `@`.<br>`wait-progress.js` says which part is under way. |
| Dependencies | The [research team](research.md#the-team) with its readers, and [Tavily](../decisions/web-search.md) for everything outside BUFS, with [SearXNG](../decisions/searxng.md) behind it.<br>`app/core/dates.py` reads the days and figures of a text.<br>`app/core/spending.py` for the limits of the day, `app/features/chat/runs.py` for the queue. |
| Configuration | `TAVILY_API_KEY` switches it on. `SEARXNG_URL` [keeps it going](../how-to/set-up-searxng.md) when the searches of the month are used up.<br>`--daily-roadmaps-per-student` and `--daily-usd-roadmaps` of `app/main.py`.<br>[Settings and limits](../architecture/settings-and-limits.md#roadmaps) lists the other numbers. |
| Tests | `tests/research/test_roadmap.py` plays the whole way with scripted agents.<br>`tests/e2e/chat/test_roadmap_ui.py` needs Chrome. |
| Extension points | A new kind of step is a new `Lane` in `app/research/evidence/roadmap_check.py`, with its words there and in `roadmap.js`.<br>What an agent is told stands in `app/research/agents/roadmap.py`. |

Without the key for the web search nothing of this is there. The list behind `@` does not show the name, and a message that begins with it is an ordinary question. Pages of BUFS do not say what a job asks for.

## What a student sees

- **A road of semesters and vacations.** It begins today. On a wide screen it runs from left to right, with a row each for courses, BUFS programmes, skills, experience and applying. On a phone it runs from top to bottom. Paper gets the same order as a phone.
- **Every step says why it is there** and what it covers. A filled step has a source, with a link. A step with a dashed edge is a **suggestion** and says so, because nobody found a page for it.
- **What the goal asks for**, in two lists: what is a must, and what helps as well. Each entry has its source.
- **Whether the time is enough.** If not, the roadmap says so and names a smaller first goal or a longer way.
- **What was assumed**, for example the month of graduation. The student can correct it.
- **Other options** that were found and did not fit.

Before the search, the assistant can [ask one question](chat.md#before-a-search). It does so if neither the message nor the [profile](profile.md) says how far the student is in their studies.

A date is a deadline only if its source names the day with its year and the day is still to come. Every other day is shown as the usual time, for example "보통 4월 10일쯤 마감". The source can write the day in Korean, English, Japanese or Chinese. From a page in another language the roadmap names no day. The roadmap says that courses and programmes can change, and asks the student to look again when they register.

## Change a roadmap

- **이미 했어요** and **안 맞아요** on a step, in English **Already done** and **Not for me**, write a sentence into the chat box. This sentence is the mark. The student can change it, delete it or add words, and then sends it. Nothing goes out by itself. The newest roadmap of a chat has these buttons, also after other questions.
- A message such as `@로드맵 휴학을 한 학기 할 거예요` in the same chat changes the roadmap too.
- A change needs no new search. Only the planner works, with everything that was found before. So it is quick, and it does not use up the roadmap of the day.
- Another goal in the same chat is a new roadmap.
- Without the name, a message is an ordinary question. The assistant knows the roadmap as part of the chat and can explain it, but it does not draw it again.

The first steps, from now to the end of the next period, can be kept in [My tasks](chat.md#application-plans).

## Who does the work

```mermaid
flowchart TD
  message["@roadmap and a goal"] --> intake["Intake: reads the message and the profile,<br>and asks if something important is missing"]
  intake --> needs["First team: what the goal asks for,<br>in the wider web"]
  needs --> courses["Second team: courses"]
  needs --> programmes["Third team: programmes"]
  courses --> planner["Planner: puts everything into the calendar"]
  programmes --> planner
  planner --> check["Code checks figures, days and periods.<br>Another agent asks: can this work?"]
  check -->|once, if something is wrong| planner
  check --> road["The roadmap"]
```

- **The three teams never learn who asks.** They get the goal as the intake wrote it, with a job, a country and conditions such as a year and a major. The second and the third also get the list of needs. None of them gets the student's message, the profile or the chat.
- **The planner and the last look know the student.** Both are Gemini. They get the message, and the profile without the name and the free note.
- **DeepSeek can read sources here as in any other search**, under [the same rules](../decisions/deepseek-first.md).
- **There is no list of jobs and no template.** The agents decide by meaning what a goal asks for.

| Code checks | An agent judges |
| --- | --- |
| Every figure and every day in a step stands in one of its sources, or the student said it. If not, the step loses its sources and becomes a suggestion. | What the goal asks for, and which pages can be trusted |
| A sentence outside the steps, where no source is shown, goes if nobody gives its figure. | Whether the plan says openly what stays missing |
| A deadline stands in a source. | Which offers are open to this student |
| Each step stands in a period that exists. | Whether the steps come in an order that works |
| A source is a page that a reader has opened. | Whether a semester is too full, and whether the time is enough |

If something fails, the student gets what is there.

| What fails | What the student gets |
| --- | --- |
| Nothing proves what the goal asks for | No roadmap, and the reason |
| The [free web searches of the month](../decisions/web-search.md) are used up | The roadmap as usual, if [SearXNG](../how-to/set-up-searxng.md) is set up. Without it no new roadmap, and the reason. One that the chat holds can still be changed |
| One of the two BUFS teams | The roadmap, with a word about what could not be looked up |
| The plan | The list of what the goal asks for |
| The last look or the correction | The plan as it was before |
| A change | The earlier roadmap stays, and the student can send the message again |

## Limits

- **Time.** A roadmap has 6 minutes, and an ordinary question has 3 and a half. We expect 3 to 5 minutes. Nobody has measured it yet.
- **Money.** We expect about 50 cents, about three times an ordinary answer. It counts toward [the amount for one day](research-reliability.md#the-amount-for-one-day).
- **How many.** On a server with a public address each student can have one new roadmap a day, and all roadmaps together can cost 2.50 dollars a day. A roadmap counts for the day on which it begins. One that led to nothing does not use up the student's own. A student who has used theirs can still change it and ask everything else. Neither of the two holds in [developer mode](account.md#developer-mode).
- **The queue.** Roadmaps have a queue of their own. One is made at a time and four can wait. No other question waits for them.

## What it does not know

- **Grades and finished courses.** They stand in the student portal, which the public research never sees. The student can say what they have done, or tap **이미 했어요**.
- **Whether a course runs next semester.** BUFS publishes its timetable shortly before. The roadmap names the year and the semester of the course list.
