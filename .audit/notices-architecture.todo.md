# Notices architecture (architect run, 2026-12-19)

Goal: the notice checker ready for an always-on cloud service. Correct triggers, sources that can grow past the www.bufs.ac.kr boards, one writer of the list and a server that only reads it.

## Architect phases
- [x] 1. Ground (code grounding + source survey in scratchpad)
- [x] 2. Sketch (synthesis: scratchpad/impl/notices/, design/notices.md)
- [x] 3. Agree (skip: no checkpoint asked for; default proceeds)
- [x] 4. Implement (sonnet delegate in staging; reviewed; moved into playground/notices/)
- [x] 5. Scrap (skip: no repeated structural deviations; 9 local deviations recorded in design/notices.md)

## Arena phases (inside Sketch)
- [x] Frame (arena/task.md, arena/rubric.md)
- [x] Fan out (candidates 1-4: opus, fable, sonnet, haiku; no dropouts)
- [x] Cross-judge (fable: 24/21/20/17, base C1 simplified to C2 shape)
- [x] Pick (C2 shape; same landing as the judge)
- [x] Graft (C1 cursor, error split, forbid; C3 empty-list rule, tiers; C4 registry labels)
- [x] Verify (58 tests; live cold/idle/force/edit ticks; panel in Chrome)

## Feature playbook steps
- [x] 1. `how` over the affected subsystem.
- [x] 2. `architect` for parallel design exploration.
- [x] 3. Write the throughput checkpoint as four todo items.
   - Blocking first steps: the synthesized sketch (done) is the contract; the package must pass its tests in staging before anything moves into playground.
   - Independent workstreams: (a) the notices package + tests, all new files, in the staging folder scratchpad/impl/; (b) server.py, playground.js and notices.py removal, which touch files another actor is editing right now.
   - Shared mutable state: server.py and static/playground.js are being edited by an unknown actor (conversations feature, 15:52-16:01). Default to splitting: the delegate never touches playground/; I make the integration edits myself, small exact Edits after a fresh read, in one step at the end. The package is staged outside playground because a notices/ package would shadow notices.py and break `from notices import Keeper` for the other actor's server and tests.
   - Smallest safe decomposition: one delegate (code-coupled package, one owner), then me for integration and live verification. Arena for the implementation is not needed: the architect arena already fixed the shapes; the delegate implements a contract with no open shape choices.
- [x] 4. Delegate code-writing to a subagent using your configured feature model.
- [x] 5. Verify on the matching surface.
- [x] 6. Rebase into small, ordered commits. (skip: playground is not a git repository)
- [x] 7. If the design is contested, `interrogate` before shipping. (skip: not contested; the cross-judge and the picker landed on the same synthesis)
- [x] 8. Run **Opening a PR**. (skip: no git repository, nothing to open a PR against)

## Incident
- 16:39 moved data/notices.json while the other actor's 7861 server (old Keeper in memory) was running; it ran a cold check at 16:39:45 for $0.2175 and rewrote the file. Left in place (deleting again would trigger another paid check). Not stopping 7861: not mine.
