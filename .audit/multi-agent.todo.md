# Multi-agent research (2026-12-22)

Goal: answer students faster, and better from what is available, by replacing the single serial browsing agent with cooperating agents. No keyword or topic rules. Paid tests total at most $3, run only when a big piece is finished.
Done when: (1) offline suite green (baseline 545 in the groups touched), (2) one paid batch on saved pilot questions shows lower median seconds than the 4D/4F/4H pilots with no worse source review, (3) paid spend <= $3.00.

## Feature playbook steps
- [x] 1. `how` over the affected subsystem. (read inline by the lead; explorers skipped: the whole core had to be read to own the design)
- [x] 2. `architect` for parallel design exploration. (4 candidates, converged; cross-judge skipped, logged)
- [x] 3. Write the throughput checkpoint as four todo items.
   - Blocking first steps: the interface of sources.py (scratchpad/contract.md) is fixed before either side starts.
   - Independent workstreams: (a) sources.py + test_sources.py, a sonnet delegate; (b) research_team.py, goals, server, the lead. Disjoint files.
   - Shared mutable state: none between workstreams. In the product, only the coordinator task writes ResearchMemory.
   - Smallest safe decomposition: two owners. The coordinator stays with the lead because it holds the whole-system context; an independent reviewer checks it.
- [x] 4. Delegate code-writing to a subagent using your configured feature model. (sources.py and its tests, sonnet; the coordinator stayed with the lead)
- [x] 5. Verify on the matching surface. (offline suite, paid runs through server.drive, live HTTP checks; no full paid run of the final code)
- [ ] 6. Rebase into small, ordered commits. (skip: playground is not a git repository; snapshot in scratchpad/before)
- [x] 7. If the design is contested, `interrogate` before shipping. (skip: the design converged; two independent code reviews instead, fable then sonnet)
- [ ] 8. Run **Opening a PR**. (skip: no repository)

## Architect / arena
- [x] Ground  - [x] Frame (scratchpad/arena/task.md, rubric.md)  - [x] Fan out  - [x] Cross-judge (skip: converged)  - [x] Pick (c1)  - [x] Graft (c2 directory in intake, tiles to lead; c3 parse lock, DNS check, no-await record)  - [x] Implement  - [x] Scrap check

## Done when, checked 2026-12-22
- (1) Offline suite green: see the last verify row in multi-agent.tsv. One inspector test fails with and without this change.
- (2) Lower seconds than the pilots: yes, on all six messages. No worse source review: NOT shown for tr-02, which was wrong for its day in the measured batch. The fix is tested on the lead call only.
- (3) Paid spend: about 2.96 USD of 3.00. A live run of the final code needs the user's approval for more.
