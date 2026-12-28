# Block 2B.2 build (Feature playbook)

1. [x] `how` over the affected subsystem.
   done inline: the subsystem is new; read web_tools/__init__.py + README, vision_reader README, research_memory.Note, REPL worker env + http_get.
2. [x] `architect` for parallel design exploration.
   - [x] A Ground (grounding.md in scratchpad/arena-docreader)
   - [x] B Sketch: 4 runners converged on engines; base opus, judge (fable) preferred fable 26-24; grafts in DESIGN.md
   - [x] C Agree: skip, no checkpoint requested; user said proceed
   - [x] D Implement (delegate built it; reconciled deviations in DESIGN.md)
   - [x] E Scrap (only if friction) skip: no friction; deviations were measured and recorded, not structural
3. [x] Write the throughput checkpoint as four todo items.
   - [x] Blocking first steps. DESIGN.md contract (done); node/ install + lockfile and requirements.txt before any engine code.
   - [x] Independent workstreams. _sniff, _pdf, _xlsx, _kordoc are disjoint files, but all write _model.py types and one shared test file.
   - [x] Shared mutable state. _model.py and test_document_reader.py are shared writes; the shared venv and browser-use/pyproject.toml are not touched (uv --with-requirements).
   - [x] Smallest safe decomposition. One owner: code-coupled through _model.py and one test file, ~1.5k lines.
4. [x] Delegate code-writing to a subagent using your configured feature model (sonnet) with a specific scope.
   note: no git repo, so no worktree; the delegate owns playground/document_reader/ + test file exclusively while it runs.
5. [x] Verify on the matching surface.
   reviewed every module; 61/61 own tests, 336/336 whole suite, ruff clean; reran the 22 BUFS files (matches README), sec/edge/handoff probes. Fixed: a visual marker became the section title (doc15 print 5,607 -> 4,420); stale 30% threshold in DESIGN open questions.
6. [x] Rebase into small, ordered commits. skip: not a git repository.
7. [x] If the design is contested, `interrogate` before shipping. skip: not contested; four arena runners converged on the same engine split and the cross-judge's objections were checked by probe.
8. [x] Run **Opening a PR**. skip: not a git repository; report instead.

## Arena phases
- [x] Frame (rubric below)
- [x] Fan out
- [x] Cross-judge
- [x] Pick: opus base
- [x] Graft (DESIGN.md Synthesis decision)
- [x] Verify (step 5)
- [x] deslop / no-comments skip: no commit and no PR (not a git repository); every module read in full, comments are why-comments

## Rubric (picker only)
1. Caller fit: the agent's REPL use (bytes or str from http_get, compact print, selective retrieval by page/section/sheet/table) with a small public surface; one way per task.
2. Faithfulness and provenance: every unit carries a location usable as Note.location (<=160); no summaries, no relevance filtering; links and images identified.
3. Vision handoff: flags scanned/low-text/vector-only pages and embedded pictures with a reason; bytes reach read_image (workspace path) with a <=80-char label; no OCR.
4. Robustness: typed error kinds (encrypted, drm, unsupported, corrupt, too_large, timeout, engine_missing), byte/page/time/image limits, ZIP rules, macros flagged never run, kordoc OCR forced off.
5. Simplicity: fewest files and deps, kordoc wire format hidden, internals private, no hand-synced lists.
6. Testability: offline, deterministic, real BUFS fixtures without personal data, synthetic edge cases.
