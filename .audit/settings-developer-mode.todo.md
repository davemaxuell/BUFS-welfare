# Settings menu with a developer mode switch

Goal: a settings menu whose first switch is developer mode. On, the page shows what it shows today plus more of what
the backend does (traces and the rest). Off, the page serves students and families: the question and the answer only,
no process steps, token use or cost.

## Feature playbook

- [x] 1. `how` over the affected subsystem.
  Three explorers (page, backend, preferences). skip the explainer synthesis: the three reports agree on every fact,
  so there was nothing to reconcile. Condensed into scratchpad/settings/grounding.md.
- [x] 2. `architect` for parallel design exploration.
  Arena runners opus, fable, sonnet, haiku on grounding.md; rubric in scratchpad/settings/rubric.md; judge fable.
  Base: fable (judge and orchestrator agreed). Grafts from opus, sonnet, haiku. Contract: scratchpad/settings/design.md.
- [x] 3. Write the throughput checkpoint as four todo items. A dimension that genuinely does not apply (single file, no fan-out) keeps its item with `n/a: <reason>` rather than being dropped:
  - [x] **Blocking first steps.** Gates run before fan-out.
    The synthesized design, then a fresh read of index.html, playground.js and playground.css right before editing.
  - [x] **Independent workstreams.** Disjoint files, services, or layers parallelize. Shared writes serialize.
    Settings menu, student-mode gating and the developer trace all land in the same three files: serialize.
  - [x] **Shared mutable state.** Default to splitting the target (the **separate-before-serializing-shared-state** principle skill). Serialize only for real invariants.
    Other agents edit the same three files concurrently. Split: new feature code goes in its own new static files
    where it can, with small hooks in the shared files, applied as exact edits after a fresh read.
  - [x] **Smallest safe decomposition.** If one worker is best, name why.
    One worker: the three parts share the mode attribute and the same files, and no git worktree exists to isolate
    parallel writers.
- [x] 4. Delegate code-writing to a subagent using your configured feature model (default in poteto-mode's Models section) with a specific scope (file paths, named data shape and its organizing structure per **principle-model-the-domain**, a state machine over scattered booleans, a table/registry over branching, a typed model over repeated shape assumptions, chosen before the delegate writes logic, and success criteria). Pick each subagent's reasoning level for the job, per the Subagents section. When the implementation admits multiple valid shapes (error handling, abstraction layer, test structure), delegate via the **arena** skill instead so the runners surface the alternatives and the cross-judge guards the pick. Mandatory: no skip-with-reason escape, and Laziness Protocol does not override it (the gain is review separation, not lines saved). A subagent forbidden to spawn satisfies this by owning the diff directly with the same review separation. No "standing by" reply that waits on a nested agent. **Give every file-writing delegate its own worktree** (spawn it with `isolation: "worktree"`, or hand it an exclusive branch), and do not write files or run a suite in a worktree a delegate still holds. On Claude Code, `isolation: "worktree"` branches from the remote default branch unless the `worktree.baseRef` setting is `"head"`. When the delegate builds on commits the default branch lacks, commit them, create its worktree with `git worktree add <path> -b <delegate-branch> HEAD`, and name that base commit in the brief. Fencing a file in the brief's prose is not a lock (**principle-separate-before-serializing-shared-state**). Comments per **Comments**. Surgical edits, re-ground against the source for upstream-derived files. Port shared-primitive improvements to all consumers and verify each. Commit liberally.
  Sonnet delegate, edited in place (no git, so no worktree). Its checks: 575 pytest passed, browser-check 12 cases
  passed, answer-view 35/35, ruff clean. Deviations recorded in scratchpad/settings/design.md.
- [x] 5. Verify on the matching surface. "Inconclusive" or wrong-surface is not a pass. Flag it.
  Independent check (scratchpad/settings/verify/verify_settings.py, scripted driver, real page in Chrome): student
  and developer views live, mid-run, restored, error wording, theme in the menu, 320px and 390px. Live app on 7861:
  student by default, developer survives reload, no console errors. Screenshots read.
- [x] 7. skip: not contested; the cross-judge and the orchestrator picked the same base independently.
- [ ] 6. Rebase into small, ordered commits. Stack follow-ups.
  Use the **sequence-verifiable-units** principle skill, building, verifying, and committing each small unit before the next.
  skip: the project is not a git repository, so there is nothing to rebase or commit.
- [ ] 7. If the design is contested, `interrogate` before shipping.
- [ ] 8. Run **Opening a PR**.
  skip: not a git repository, no remote to open a pull request on.

## Task todos

- [ ] Inventory every process detail the page shows today (steps, traces, tokens, cost, model, timings).
- [ ] Inventory what the backend records that the page does not show yet (the "more details").
- [ ] Settings menu placement and the switch, saved across visits.
- [ ] Verify both modes in Chrome, desktop and phone width.
