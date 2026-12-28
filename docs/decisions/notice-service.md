# Notice service: architecture

Status: synthesized 2026-12-19 from a four-way design arena (pstack architect). Code: `playground/notices/`.

## Problem

The side panel shows the 10 notices that matter most to BUFS students, judged and ranked by Gemini. The owner will host it on an always-on cloud service and asked for the right triggers, including a check of each kept notice for edits. Today one module, `notices.py`, runs a daily check inside the web server. That design has several problems:

- **The schedule belongs to the web process.** N replicas would mean N checkers, and a host that scales to zero would have none.
- **Nothing stops two writers.** The CLI and the server can both write `notices.json`, and the last writer wins.
- **The cursor assumes too much.** It is one high-water `wr_id` per board, read from page 1 only. It assumes a single gnuboard site, skips posts when more than a page arrives, and loses a post that fails to open.
- **The ranking can delete notices.** Any notice that Gemini leaves out of a ranking is gone.
- **One Gemini error fails the whole check.** The check is then retried hourly at full cost.
- **An outage looks like a check.** `checked_at` moves even when every board failed to load.

Constraints kept:

- the `/api/notices` JSON;
- the judge prompts;
- a check with nothing new costs no Gemini call;
- no new infrastructure;
- no cloud vendor assumed;
- `start.bat` still works.

## Usage (caller's view)

```python
import notices
notices.view()          # GET /api/notices. Reads state.json, writes nothing. `items` is the panel; `standby` keeps saved copies current.
await notices.tick()    # does what is due, once. One file read when nothing is.
await notices.keep()    # ticks every 10 min, forever. The server's lifespan runs it.
```

```
uv run --project ../browser-use python -m notices         # what is due, by hand
uv run --project ../browser-use python -m notices --now   # every board and kept notice now
uv run --project ../browser-use python -m notices keep    # a worker process
*/10 * * * * python -m notices                            # or a host's cron
```

Every deployment runs the same code and differs only in who calls `tick()`:

- The web server runs the checker in the background by default.
- **In the cloud**, run one process with `NOTICES_HOME` on a persistent disk. The web server can tick, or a worker or cron can, or any mix of them. The lock makes the mix safe.

Adding a board on www.bufs.ac.kr is one line in `notices/_sources.py`. Adding a site is one reader class in the same file.

## Shape

**Module map.** `__init__.py` holds `view` and the public names. `_keeper.py` holds the schedule (`due`) and the triggers. `_state.py` holds the data, every legal change and the writer. `_sources.py` holds the boards, their readers and polite HTTP. `_judge.py` holds Gemini. A trigger traces through `_keeper`, then `_sources` or `_judge`, then `_state`.

**Data** (`_state.py`). `State` is one JSON file. It holds five things:

- `boards`: per-board marks (last good read, failures).
- `seen`: the cursor.
- `inbox`: leads waiting for the judge.
- `lineup`: judged picks, most important first.
- `judge`: rest, spend and the daily cap.

Unknown keys are refused (`extra='forbid'`), so the old `notices.json` can never parse as an empty state. Every change is a pure method on `State`, per model-the-domain. `Writer.apply(State.took, ...)` is the only write, and it takes a step, never a finished state, so a stale copy cannot be written back.

**The cursor is `seen`, a set of keys with their posted dates.** A post is new when its key is not in `seen` and it was posted within 30 days.
- A key enters `seen` in the same commit that puts its lead in the inbox, so a crash leaves both or neither, and no post is skipped or repeated.
- Each read pages back until rows are older than 30 days (at most 3 pages).
- A key is forgotten once its post is older than 30 days, when it can never be new again.
- No source has to number its posts in order.

**One writer, by structure.** `writing(home)` takes an OS lock on `writer.lock` (`msvcrt.locking` or `fcntl.flock`) without waiting. A second tick in any process gets `busy`. The OS drops the lock when the process dies, so nothing goes stale, per separate-before-serializing-shared-state. The triggers run one after another inside a tick, so they never contend. `checking` is `working_since` in the file, so every process sees the same value.

**Triggers.** Due-ness is read from the state (`due()` is pure), so a missed run is just overdue work that runs once, per make-operations-idempotent.

| Trigger | Cadence | Work | Cost when nothing changed | Guarantee |
|---|---|---|---|---|
| Tick | every 10 min (`keep`), cron, or by hand | Read state.json. If anything is due, take the lock and run the rows below in order. | One file read. No lock, HTTP or Gemini. | Nothing is scheduled, so nothing is missed. The first tick after sleep, a crash or a deploy does what is overdue, once. |
| New posts | each board hourly. After failures the wait doubles, up to 6 h. | Read list pages back to 30 days. New posts become leads and enter `seen` in one commit. | 7 list GETs. No Gemini. | Every post listed while its board reads is offered to the judge exactly once. A board that lists nothing after having posts counts as a failure, not as quiet. |
| Kept notices | each shown notice every 2 h, each standby every 6 h | Open its page. If it is gone, it leaves. If its fingerprint changed, it becomes a shortlisted lead, the new title shows at once, and the old verdict stays until the new one. | One GET per due notice. No Gemini. | An edit or removal of a shown notice reaches the panel within about 2 h 10 min. A failed re-judge never loses the edit. |
| Judge | no clock. It runs in the same tick when the inbox holds work or a pick is unplaced. | Screen new leads by title (1 call). Judge each shortlisted lead with its text, files and images (1 call each, 4 at a time). Rank if a pick is unplaced (1 call). | It does not run. $0. | Each answer is committed before the next call, so a crash re-pays at most the calls in flight. The judge errors are split by blame: <ul><li>Gemini down: rest 10 min, doubling to 6 h, with nothing charged.</li><li>Unusable answer for one post: that post is charged, and given up after 2 tries.</li><li>Page won't open: retry with backoff, free.</li></ul> Spending stops for the day at $1. |
| Deadline | exact, at 00:00 KST | None. `view()` leaves out closed notices on every read, and the next standby moves up. | $0, and no process needed. | A notice closes on time even if nothing has run for days. |

**The ranking orders the lineup and cannot delete from it** (`State.reordered`). Keys that Gemini names come first. The other open picks stay below them, cut at 15. A notice leaves only by closing, by being removed from the site, by a verdict that it is not for students, or by falling past 15.

**A new verdict that keeps the notice where it stands is not re-ranked.** That means the same for_students, importance, audience and deadline (`Pick.same_standing`).

**A source** is a `Board`: an id, a `{ko, en}` label and a reader that answers `listing`, `open` and `url`. Readers return `Post`, `Page` or `GONE` and raise `Unreadable`. No regex, URL shape or httpx type leaves `_sources.py`, per boundary-discipline. `BOARDS` is the only list. The prompts, the panel labels and the URLs all read it at use time.

**Interface depth.** The public surface is `view`, `tick`, `keep`, `HOME` and `Report`. Behind it sit:

- the cadences and catch-up;
- cross-process exclusion and commit-per-change;
- paging and the cursor;
- backoff, the budget and the prompts;
- every site's protocol.

**What it does not do.** There is no history. There are no replicas on separate disks: the lock covers one machine. There is no HTTP trigger and no per-user state in `state.json`.

## Marking the notices for one student

Added 2026-12-22. `_match.py` answers `GET /api/notices/mine` with the keys of the open notices that are for a group this student is in. The page marks those cards and changes nothing else, so the lineup stays one list for everyone.

- **The model decides.** It gets the saved profile without the name, and each open notice's key, audience and title. No code compares a department, a year or a country.
- **It marks only what it can tell.** A notice for all students is not marked. Neither is one that also depends on something the profile does not say, such as income.
- **It asks once.** `Matcher` keeps each answer in memory by details, key, audience and title. A new or reworded notice is asked about alone. A restart forgets.
- **It fails quietly.** When Gemini does not answer, those cards stay unmarked and the next load asks again.
- **Its spend is logged but does not count toward the $1 daily cap**, which only the state's writer can update.

## Synthesis decision

The arena had four runners. The cross-judge (Fable) scored them 24, 21, 20 and 17.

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

- We accept about 300 polite GETs a day to www.bufs.ac.kr (7 boards hourly, plus the watches), up from about 22, in exchange for new posts within about an hour and edits within about 2 hours. This is computed from the cadences, not measured.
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

## Source survey (2026-12-19)

- **dorm.bufs.ac.kr: worth adding.** It serves JSON over POST with no login.
  - List: `POST /bbs/getBbsList.do` with `cPage, rows, bbs_locgbn=BU, bbs_id=notice, sebu_gubun=happy|whesung`.
  - Post: `POST /bbs/getBbsView.do`.
- **library.bufs.ac.kr: added on 2026-12-23.** See [the library design](library.md). It brought places per site (10 shown and 15 kept for www, 5 and 8 for the library), an hour for a deadline (`closes_at`) and later dates for those who applied (`next_steps`).
- **oiaglobal.bufs.ac.kr: maybe.** It is gnuboard 5 with another skin (`/notice`, `/notice/{id}`, `bo_v_subject`), so it needs its own reader.
- **sugang and eclass: not possible.** Both need a login.
- **m.bufs.ac.kr: not needed.** It only links to the student portal, www and OIA.
- **Deleted posts on dorm and OIA: unconfirmed.** Each reader must map removal to `GONE`, never to `Unreadable`.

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

- **`server.py` keeps the loop in `app.state.keepers`**, beside the academic calendar's, with `view` imported directly. Tests set `keepers` to `()`, so they never start a paid update.
- **Ruff's import sort** (the browser-use config sets `fix = true`) also re-sorted `server.py`'s import block, so `browser_use` now imports before `model`. Measured as harmless: browser_use reads the key when a model is built, not at import.
- **The cross-process lock test now waits up to 5 s.** Windows frees a dead process's lock soon, not at once. The test was 1 failure in 5 runs before the change and 0 in 6 after.

Verification, 2026-12-19:

- **Tests.** 58 tests pass, 52 for notices plus the conversation suite. 14 of 15 hand-made code mutations were caught. The survivor was the skipped write of an unchanged state.
- **Live cold tick on the seven boards.** 136 posts found, 12 judged, $0.2168, 76 s.
- **Immediate tick.** `idle`.
- **`--now`.** It re-read every board and every kept notice in 15.7 s, with no Gemini call.
- **Simulated edit.** One notice was re-judged for $0.0122, with no ranking call.
- **Panel in Chrome.** It rendered at 1280, 1024 and 390 wide, in ko and en, light and dark, with no errors.

## Open questions and risks

- Is hourly the right scan rate for the university's site? Should the keeper rest overnight?
- Will the cloud host give one machine with a persistent disk? The lock covers one machine only.
- Should the local `start.bat` app keep its own checker, or show the cloud's list?
- Which of dorm and OIA should be added, and in what order?
- What is not covered yet: cloud serving itself. `server.py` binds 127.0.0.1, the key comes from `../browser-use/.env`, and `/api/run` needs a headed Chrome.

## Next implementation step

The library is in. Next: decide whether to add the dorm, which serves JSON with no login. It is one reader class in `_sources.py` and its lines in `BOARDS`. Confirm what each site returns for a removed post before shipping its reader.
