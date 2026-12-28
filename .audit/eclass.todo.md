# e-Class helper

Goal: a student signs in to e-Class once, privately, and sees what is due, what was missed and what each class announced, then asks questions the assistant answers by looking around e-Class. It never does coursework or watches videos.

## Feature playbook, steps verbatim

- [x] 1. `how` over the affected subsystem. Read the student portal block directly, because the new block copies its shape.
- [ ] 2. `architect` for parallel design exploration. skip: the shape follows the existing portal block (consent card, private container, one private channel).
- [x] 3. Write the throughput checkpoint as four todo items.
  - [x] **Blocking first steps.** Exploring the real site came first, because the safe addresses decide the whole design.
  - [x] **Independent workstreams.** The container was built by a helper. Reader, board, answers and card were built here.
  - [x] **Shared mutable state.** Two other sessions edited the same live files, so all work was done in a scratch copy and merged file by file before the install.
  - [x] **Smallest safe decomposition.** One package `playground/eclass`, one script, one stylesheet, and small edits in 13 existing files.
- [x] 4. Delegate code-writing to a subagent using your configured feature model with a specific scope. The sign-in container only.
- [x] 5. Verify on the matching surface. Real container against the real sign-in page, real reading with 20 classes during exploration, browser tests of the card. Not verified: a typed sign-in on the real site, and Gemini with these prompts.
- [ ] 6. Rebase into small, ordered commits. Stack follow-ups. skip: the project is not a git repository.
- [x] 7. If the design is contested, `interrogate` before shipping. Three independent reviews instead: sign-in and privacy, what the student is told, and the fixes after both.
- [ ] 8. Run **Opening a PR**. skip: no repository, so the independent reviews stand in for it.

## Task items

- [x] Explore e-Class signed in as the user, without changing anything there.
- [x] Tell the user what was found, including their own closed 폭력예방교육.
- [ ] Ask before any real e-Class record goes to Gemini, and before any paid test.
- [x] Install without undoing the other sessions' edits. Installed 2026-12-22, 20:57.
- [x] Delete the scratch cookies, records and screenshots at the end.
