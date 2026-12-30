# How the notice service was designed

Decided 2026-12-19 from four designs that were compared. [How the service works today](../features/notices.md).

## Problem

The side panel shows the 10 notices that matter most to BUFS students, judged and ranked by Gemini. The owner will host it on an always-on cloud service and asked for the right triggers, including a check of each kept notice for edits. Before this design one module, `notices.py`, ran a daily check inside the web server. That had several problems:

- **The schedule belonged to the web process.** N replicas would have meant N checkers, and a host that scales to zero would have had none.
- **Nothing stopped two writers.** The CLI and the server could both write `notices.json`, and the last writer won.
- **The cursor assumed too much.** It was one high-water `wr_id` per board, read from page 1 only. It assumed a single gnuboard site, skipped posts when more than a page arrived, and lost a post that failed to open.
- **The ranking could delete notices.** Any notice that Gemini left out of a ranking was gone.
- **One Gemini error failed the whole check.** The check was then retried hourly at full cost.
- **An outage looked like a check.** `checked_at` moved even when every board failed to load.

Constraints kept:

- the `/api/notices` JSON;
- the judge prompts;
- a check with nothing new costs no Gemini call;
- no new infrastructure;
- no cloud vendor assumed;
- `start.bat` still works.

## Synthesis decision

Four AI models each made a design. A fifth run, by the model Fable, compared them and gave them 24, 21, 20 and 17 points. It is called the judge below.

- Candidate 1 (Opus) was a pure step and event reducer over a JSON ledger.
- Candidate 2 (Fable) was State methods with `Writer.apply` and an OS lock.
- Candidate 3 (Sonnet) was a SQLite ledger with a fenced lease and stages.
- Candidate 4 (Haiku) was a separate worker with a lease file.

**Base: candidate 2's shape.** It has the smallest public surface, a pure `due()` and an OS lock that cannot go stale. Its State methods give the same single-path-to-change as candidate 1's 15 event types and 8 step types, without the two parallel unions. The judge recommended "candidate 1, simplified with candidate 2's Writer.apply shape", which lands on the same design.

Grafts:

- **From candidate 1.**
  - The cursor as membership with a date window, replacing candidate 2's numeric cursor, which assumed increasing ids.
  - Errors split into "Gemini down" and "this post is unusable".
  - `extra='forbid'`.
  - `checked_at` as the oldest good read.
- **From candidate 2's own sketch, through the judge's review.** An edit or "not for students" verdict removes or replaces the old pick (`State.judged`, `same_standing`). This fixes candidate 1's hole where an edited notice judged not for students stayed shown.
- **From candidate 3.** A list that comes back empty after having rows counts as a failure. The shown and standby watch tiers.
- **From candidate 4.** Labels and URLs looked up from the registry at read time, not copied into the state.

Rejected, each because it adds machinery that no current need requires:

- **Candidate 3's SQLite and lease.** A second schema for about 20 KB of state.
- **Candidate 3's 20-minute settle delay.** A rule plus latency to save a rare double judgment.
- **Candidate 4's separate worker.** Two processes in `start.bat`.
- **Candidate 1's version-1 migration.** One cold start costs about $0.21 (the earlier fresh check, measured), less than the code.

Holes the judge found, and how this design closes them:

- **Candidate 2 dropped waiting leads after 3 days, even when only Gemini was down.** Leads now leave only when their post is older than 30 days.
- **Candidate 2 took the new fingerprint before re-judging an edit.** The fingerprint now changes only on a verdict, or after 2 unusable answers.
- **Candidate 4's seen set was pruned by "still listed".** It is now pruned by date.
- **Candidate 3 ended posts after a Gemini outage.** An outage now charges no post.

## Tradeoffs accepted

- We accept about 300 polite GETs a day to www.bufs.ac.kr (7 boards hourly at the time, plus the watches), up from about 22, in exchange for new posts within about an hour and edits within about 2 hours. This is computed from the cadences, not measured. Since 30 December 2026 the checks are less frequent: boards every 3 hours, shown notices every 4 and standbys every 12. With the 8 boards of today that is about 170 requests a day instead of about 400, also computed. New posts and edits arrive later in exchange.
- We accept more, smaller Gemini batches than one each morning, in exchange for same-hour notices. The $1 daily cap bounds the worst day.
- We accept one cold start at the switch, which costs about $0.21. The old `notices.json` is not read.
- We accept a whole-file commit per change, a few dozen in a busy tick, in exchange for never paying twice after a crash.
- We accept that one "removed" page drops a kept notice. The site's removal text is explicit, not a transient error.
- We accept that a post which appears on a list more than 30 days after its posted date is never offered.
- We accept that a notice the ranking leaves out can still fill slot 10 when fewer than 10 others are open, in exchange for a panel no model answer can empty.

## Alternatives considered

- **A long-lived worker holding the state in memory, with timers.** It loses because the CLI then needs an IPC channel or a second write path, and catch-up after downtime still needs due-from-state.
- **One cron line per trigger.** It loses because the cadences live in host config, a list hand-synced with the code. Windows has no cron, and jobs overlap, so the lock is needed anyway.
- **Per-trigger state files merged at read.** It loses because the ranking needs every input and a paid call, so no read-time merge exists. It would become a pipeline of handoff files.
- **SQLite** (candidate 3). It is transactional, but it adds a schema for about 20 KB with one writer, and it has the same one-machine limit.

## Implementation reconciliation

The orchestrator accepted each deviation below in review on 2026-12-19. None of them changes a public name or the JSON.

- **The `LINK` regex accepts `&amp;page=N` after `wr_id`.** Measured: a list page fetched with `page=N` carries it, and the regex moved verbatim matched 0 rows.
- **`Web.get` sends `params=None` when it has none.** Measured: httpx 0.28 drops a URL's own query string when given an empty dict, so every `open()` fetched the list instead of the post.
- **`tick(home, *, force, now=None)`.** It takes a clock for tests and replays, as `view` already did.
- **Board lookups go through `_sources.BY_ID` at call time.** The exception is `_keeper`, which also imports `BOARDS` by name. This is so tests can swap the registry. The registry is still the one list.
- **Spend is committed after every paid call**, not once at the end, so the daily budget can stop a batch midway. The ranking also waits for the budget.
- **`swept` keeps an old lead when it is an edit of a notice still in the lineup.** Without this, a long-deadline notice edited after day 30 would lose its re-judge.
- **`parse_post(page, site)` returns `Page` or `GONE`.** `Gnuboard.open` turns its ValueError into `Unreadable`.
- **Usage is counted only for calls that return.** pydantic_ai reports none for a call that raises, so a few failed calls can take a day past the $1 cap. Inferred, not measured.
- **`view()` filters unknown boards before taking 10**, so a stray pick can't leave the panel short.

Integration:

- **[`app/main.py`](../../app/main.py) keeps the loop in `app.state.keepers`**, beside the academic calendar's, with `view` imported directly. Tests set `keepers` to `()`, so they never start a paid update.
- **Ruff's import sort** (the browser-use config sets `fix = true`) also re-sorted the server's import block, so `browser_use` now imports before `model`. Measured as harmless: browser_use reads the key when a model is built, not at import.
- **The cross-process lock test now waits up to 5 s.** Windows frees a dead process's lock soon, not at once. The test was 1 failure in 5 runs before the change and 0 in 6 after.

Verification, 2026-12-19:

- **Tests.** 58 tests pass, 52 for notices plus the conversation suite. 14 of 15 hand-made code mutations were caught. The survivor was the skipped write of an unchanged state.
- **Live cold tick on the seven boards.** 136 posts found, 12 judged, $0.2168, 76 s.
- **Immediate tick.** `idle`.
- **`--now`.** It re-read every board and every kept notice in 15.7 s, with no Gemini call.
- **Simulated edit.** One notice was re-judged for $0.0122, with no ranking call.
- **Panel in Chrome.** It rendered at 1280, 1024 and 390 wide, in ko and en, light and dark, with no errors.

## Open questions and risks

- Should the keeper rest overnight?
- Will the cloud host give one machine with a persistent disk? The lock covers one machine only.
- Should the local `start.bat` app keep its own checker, or show the cloud's list?
- Which of dorm and OIA should be added, and in what order?
- Serving from the cloud has not been tried. See [Host the service](../how-to/host.md) for the settings that it needs.

## Next implementation step

The library is in. Next: decide whether to add the dorm, which serves JSON with no login. It is one reader class in `_sources.py` and its lines in `BOARDS`. Confirm what each site returns for a removed post before shipping its reader.
