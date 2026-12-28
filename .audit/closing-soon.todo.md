# Deadline strip on the home screen (2026-12-22)

Goal: students see what closes soon, from saved notices and the academic calendar, without opening the menu. "A missed scholarship deadline costs a student more than a slow answer."

- [x] 1. `how` over the affected subsystem. (read inline: notices view and state, saved notices, home layout)
- [x] 2. `architect`. (skip: one small list built from data the page already holds)
- [x] 3. Throughput checkpoint. (one owner; another session is editing notices/, so every edit reads the file fresh and is checked again at the end)
- [x] 4. Delegate code-writing. (changed: the lead wrote it, having the calendar and menu in context; an independent reviewer separates the roles)
- [x] 5. Verify on the matching surface.
- [x] 6. Commits. (skip: not a git repository; copies in scratchpad/before_strip)
- [x] 7. Independent review (opus), 11 findings; see .audit/multi-agent.tsv.
- [x] 8. Pull request. (skip: no repository)
