# Folding calendar in the side menu, with public holidays, colours and a gliding choice (2026-12-22)

Goal: the calendar is the last section of the side menu and folds; no section is squeezed and the menu scrolls as one; correct public holidays, a colour for each kind of date, a smooth choice of a day.

Follow-up (2026-12-22, evening): monthly update rehearsed once with Gemini and hardened; saved notices put a dot on their closing day. Reviewed by opus, all code findings fixed, full suite run.

- [x] 1. `how` over the affected subsystem. (read inline: calendar module, page script, menu layout)
- [x] 2. `architect`. (skip: one new feed module beside the existing calendar module, same file and keeper pattern)
- [x] 3. Throughput checkpoint. (one owner; built in a scratch copy because the running server serves static/ live)
- [x] 4. Delegate code-writing. (changed: the lead wrote it, having the calendar and menu in context; an independent reviewer separates the roles)
- [x] 5. Verify on the matching surface. (headless Chrome: 9 menu tests, 11 calendar tests, pictures at wide and phone sizes; full suite run)
- [x] 6. Commits. (skip: not a git repository; copies in scratchpad/before_panel)
- [x] 7. Independent review, findings fixed. (two opus reviews, 8 findings each)
- [x] 8. Pull request. (skip: no repository)
