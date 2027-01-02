# Change a limit

Each limit stands in the module that uses it. A few have a copy in the page. [Settings and limits](../architecture/settings-and-limits.md) lists the main ones with their file and value.

1. Find the limit in that list. If it is not there, look at the top of the module that uses it.
2. If the list says that it has an option, try the new value with the option first. For example, `uv run python -m app.main --max-seconds 300`.
3. Change the number in its file. Read the comment beside it, because it often says what was measured.
4. Check the limits that belong together.

   | If you change | Look also at |
   | --- | --- |
   | `max_seconds` in `app/research/limits.py` | `BROWSER_SECONDS` and `DELIVERY_SECONDS` in `app/research/agents/team.py`, and `GOAL_TIMEOUT` in `app/research/agents/goals.py`. They are parts of the same time. |
   | `STEPS_LIMIT` or `DEFAULT_STEPS` in `app/research/limits.py` | `MAX_STEPS` in `app/frontend/features/chat/send.js`. The page sends it with every question. |
   | `USUAL` or `THOROUGH` in `app/research/agents/team.py` | The cost of a question, and the table in [A thorough search](../features/research.md#a-thorough-search), which names the numbers. |
   | `SETTLED_GRACE` or `LOOK_SECONDS` in `app/research/agents/team.py` | How long a student waits. Both come on top of the search, and [Before the answer goes out](../features/research.md#before-the-answer-goes-out) names them. |
   | `ROADMAP_SECONDS` in `app/research/limits.py` | `PLANNING_SECONDS` in `app/research/agents/roadmap.py`, which is a part of it, and the minutes that [Roadmap](../features/roadmap.md#limits) names. |
   | `SHARE_TILES` in `app/tools/public_sites/sources.py` | The price. One tile of a picture costs about 1,154 input tokens. |
   | `MAX_NOTICES` in `app/features/chat/routes.py` | `MAX_ATTACHED` in `app/frontend/features/chat/send.js` |
   | `MAX_BYTES` in `app/tools/document_reader/__init__.py` | `MAX_FILE_BYTES` in `app/tools/public_sites/sources.py`, which stops a download earlier |
   | `IDLE_SECONDS` in `app/core/sessions/connections.py` | The 15 minutes in the calls of `expiry` in `app/frontend/components/sign_in/private-card.js`, `app/frontend/features/timetable/timetable.js` and `app/frontend/features/student_portal/student-records.js`. The student also reads the number, in `consent` in `app/frontend/features/eclass/eclass.js` and in `app/frontend/features/library/my-library.js`, and in [student records](student-records.md) |
   | `MAX_SECONDS` in `app/core/sessions/connections.py` | The `3600s` in the last line of the Dockerfiles of the student portal, e-Class and the library in `infrastructure/docker/`, and the text in [student records](student-records.md). A new number there needs a new tag. |
   | `UNDATED_DAYS` in `app/features/notices/_state.py` | `UNDATED` in `app/frontend/features/home/closing-soon.js` |
   | What a question costs, with another model, price or number of searches | `USUAL_USD` in `app/core/spending.py`. [The bar at the chat box](../features/chat.md#what-is-left-today) tells students a number of questions from it. |
   | `REFUSALS` or `DAY` in `app/core/misuse.py` | The texts `refused` and `limitMisuse` in `app/frontend/components/words.js`, and [the privacy page](../features/account.md#the-privacy-page). They name both numbers. |
   | `DEVELOPER_SECONDS` or `WRONG_SECONDS` in `app/core/developer.py` | [The privacy page](../features/account.md#the-privacy-page), which names the 30 days, and the text `developerTooMany` in `app/frontend/components/words.js`, which names the 10 minutes. |
   | A number in a `container/` folder | The tag of the image. See [Change a container](change-a-container.md). |

5. Update the list in [Settings and limits](../architecture/settings-and-limits.md).
6. Run the tests of that folder. [Check a change](check-a-change.md) names them. A test that fails may hold the old number on purpose. Read why before you change it.

More steps, sources or seconds cost more money for every question. The daily limit of the notice service is `DAILY_BUDGET_USD` in `app/features/notices/_state.py`. `--daily-usd-per-student` and `--daily-usd` limit what students can cost in a day, `--daily-roadmaps-per-student` and `--daily-usd-roadmaps` limit their [roadmaps](../features/roadmap.md#limits), and `--max-usd` limits one question. Without a public address all of them are off. In [developer mode](../features/account.md#developer-mode) only the last one holds.
