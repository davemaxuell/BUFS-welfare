# Profile without accounts (2026-12-22)

Goal: a student says who they are once, and answers fit them, although there is no login yet.

Feature playbook
- [x] 1. `how` over the affected subsystem. skip: read directly (server, conversations, goals, research_team, page).
- [x] 2. `architect` for parallel design exploration. skip: the owner cookie, the settings popover and the intake prompt already set the shape.
- [x] 3. Throughput checkpoint
  - Blocking first steps: the profile's shape and its one route (done, in the brief).
  - Independent workstreams: build (delegate) and an independent browser check (lead).
  - Shared mutable state: no git here and the live server serves static/ as is, so the build happens in a scratch copy.
  - Smallest safe decomposition: one worker, since the page and the route share one small shape.
- [x] 4. Delegate code-writing (sonnet). Built in a scratch copy, merged by hand with the calendar and colour edits made meanwhile.
- [x] 5. Verify on the matching surface. Independent headless check 26/26 on the live files. Not tried with a paid Gemini call.
- [x] 6. Rebase into small, ordered commits. skip: not a git repository.
- [x] 7. If the design is contested, `interrogate`. skip: not contested.
- [x] 8. Opening a PR. skip: not a git repository.
