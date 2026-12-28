# Timetable

A student types in a weekly timetable and asks where the next class is, what they have today, or how the week looks. The app forgets the timetable when the student disconnects.

![A fictional weekly timetable and calendar check in chat.](../assets/private-lookup.svg)

## At a glance

| | |
| --- | --- |
| Purpose | Answer questions about one timetable with the real dates of the term, without signing in anywhere. |
| Entry points | `POST /api/portal` with `op` set to `start`, `confirm` or `ask`. `COMMANDS` in `app/features/timetable/commands.py` receives them, and `app/main.py` joins it with the commands of the other cards.<br>`app/core/sessions/api.py` answers `status` and `disconnect` for all cards. |
| Source files | `app/features/timetable/commands.py` receives a choice, its confirmation and each question.<br>`access.py` checks the entered rows and opens a sample or a typed timetable.<br>`timetable.py` joins courses, times and rooms.<br>`answers.py` finds the answer for a day or the week.<br>`calendars.py` and `calendars.json` hold the reviewed terms.<br>`language.py` asks Gemini which view a question means.<br>`demo.py` holds the two samples and their clock. |
| Frontend files | `app/frontend/features/timetable/` draws the card. `app/frontend/components/sign_in/portal.js` opens the window around it.<br>`app/frontend/features/student_portal/student-records.js` shows the button that opens it. |
| Dependencies | `app/core/sessions/` for the private session, `app/core/ai/private_gemini.py` for Gemini and `app/core/clock.py` for the time in Korea.<br>It needs no container and no other feature. |
| Configuration | `GOOGLE_API_KEY` or `GEMINI_API_KEY` for typed questions. The buttons work without it.<br>The limits of a session are in `app/core/sessions/connections.py`, and those of a typed row in `app/features/timetable/access.py`. |
| Tests | `tests/features/timetable/`, and `tests/core/test_private_api.py` and `test_private_sessions.py` for the session.<br>`tests/e2e/timetable/test_private_ui.py` needs Chrome. |
| Extension points | A new term belongs in `app/features/timetable/calendars.json`.<br>A new view needs an `Action` in `app/features/timetable/answers.py`, a line in the instructions in `language.py` and a button in `app/frontend/features/timetable/timetable.js`.<br>To get a timetable from somewhere else, write another `Reader`, the protocol in `app/features/timetable/timetable.py`. |

[Interactive walkthrough](../archive/architecture.html#timetable). [Access and privacy](student-portal-privacy.md) explains what holds for every private card.

## What a student does

1. They open the card. It is offered as **내 시간표 직접 입력** when the student portal card proposes the timetable report, and when that card cannot reach the portal.
2. They choose a source.
   - **예시** is one of two fictional timetables. Its clock stands still at 09:15 on Tuesday, 15 September 2026 in Korea.
   - **내 시간표 입력** takes a year, a term and 1 to 48 classes. Each has a name, a weekday and a start time. The room is optional, and a class can be marked as online.
3. They press a button for the next class, today, tomorrow, the week or one weekday, or type a question of up to 500 characters.
4. They can change the rows until they disconnect.

## How an answer is made

The names 6A to 6F are the ones that older documents use for these steps.

| Step | File | What it does |
| --- | --- | --- |
| 6A · Select | `app/features/timetable/access.py` | Binds one sample or one entered term to this session. It never signs in at BUFS. |
| 6B · Connect | `app/core/sessions/connections.py` | Asks for one confirmation. It refuses a replay, another tab and a late result. The session ends after 15 idle minutes, one hour in total or 60 questions. |
| 6C · Match | `app/features/timetable/timetable.py` | Matches the term, course, section and start. It shows classes that start together, online classes and missing rooms as what they are. |
| 6D · Check dates | `app/features/timetable/calendars.json` | Uses the time in Korea and the reviewed terms. Exams and days off are separate from class days. |
| 6E · Ask | `app/features/timetable/language.py` | Gemini picks the view that a typed question means. The buttons skip Gemini and can replace a slow question. |
| 6F · Evaluate | `evaluation/timetable.py` | Measures Gemini with fictional questions. |

**Rooms.** The student's own rows win. A room from a course listing is added only for exactly the same section and start. When two sources disagree, the room is unknown. Only the samples have course listings today, because a typed timetable has none.

**Dates.** `calendars.json` holds eight terms, from spring 2026 to winter 2027. A person checked them on 2026-12-20 against the calendars that BUFS published. No program updates this file, and it has nothing to do with the [academic calendar](academic-calendar.md) in the menu. The app names a date for a class only on a confirmed class day of the chosen term. Days that BUFS did not settle are listed under `uncertain`.

**Without a confirmed date** the card shows the weekly rows and says that the date is not confirmed. It also offers a public search for the dates of the term. The proposed question holds only the year and the term. The search is an ordinary **paid** question in the chat, and it starts only when the student presses the button.

**What Gemini sees.** `GeminiInterpreter` sends the typed question and the name of the view before it. It never sends the rows. Gemini chooses one view, or says that the question asks to repeat the last answer, asks about the portal menu or an exam, is unclear, or is about something else. Code finds the answer. If Gemini does not reply within 30 seconds, the card says so and the buttons still work. The other private cards use the same object for their own requests, through `structured`.

## What was measured

- **Offline check, 2026-12-20.** 106 tests of this block passed with fictional data. They covered every day of the eight terms and the days around them, 511 in all. [Record](../archive/evaluation/evidence/evaluation-verification/block-6/summary.json).
- **Questions, 2026-12-20.** 68 of 72 were understood correctly, and 67 had the exact label. [Scores](../archive/evaluation/evidence/evaluation-verification/block-6/intent-final.json). The model was qwen2.5 on this computer, before the switch to Gemini.

To measure Gemini, run `uv run python -m evaluation.timetable` with a limit for the money and the requests, as `--help` shows. It is **paid**. It asks the 36 cases of `evaluation/timetable_intents.jsonl` in Korean and in English. 24 cases are for development and 12 are held out.

## What is not proven

- How well Gemini understands these questions. The scores above belong to another model.
- Reading a timetable from the portal into this card. The card never does it, and nobody has compared its answers with a real timetable. The [student portal](student-portal.md) reads reports in a different way.
