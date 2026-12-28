# Academic calendar in the menu (2026-12-22)

Goal: students see the university's academic dates in the collapsible menu, and an AI agent refreshes them on the 1st of every month. No keyword or topic rule.

- [x] 1. `how` over the affected subsystem. (read inline: notices package, server lifespan, menu markup, styles and tests)
- [x] 2. `architect`. (skip: the notices package already settled the shape, a state file with due-ness read from it; the calendar needs no lock because an update replaces whole years)
- [x] 3. Throughput checkpoint. (one owner: module, route and view share one small data shape; no shared mutable state beyond the state file)
- [x] 4. Delegate code-writing. (changed: the lead wrote it, having the whole context; review separation comes from an independent opus reviewer)
- [x] 5. Verify on the matching surface. (offline tests, headless screenshots, live page opening with a scripted model; no paid run of the agent)
- [x] 6. Commits. (skip: not a git repository; snapshot in scratchpad/before_menu)
- [x] 7. Independent review (opus), 13 of 15 findings fixed, 1 partly (misprinted weekday: the row is left out), 1 left (a fourth overlapping bar).
- [x] 8. Pull request. (skip: no repository)
