# Notices

The 공지 panel in the side menu shows the notices that matter most to BUFS students. A background task reads the notice boards, and the [public model](../decisions/deepseek-first.md) judges and ranks what is new. Matching a notice to one student's profile always uses Gemini Helium.

## At a glance

| | |
| --- | --- |
| Purpose | Find the notices that students need, keep them current and show them in order of importance. |
| Entry points | `GET /api/notices` calls `notices` and `GET /api/notices/mine` calls `fitting_notices`, both in `app/features/notices/routes.py`.<br>The server runs `keep` in the background.<br>`uv run python -m app.features.notices` runs `app/features/notices/__main__.py`. |
| Source files | `app/features/notices/__init__.py` holds `view` and the public names.<br>`_keeper.py` holds the schedule (`due`) and the triggers.<br>`_sources.py` holds the boards, their readers and the requests to the sites.<br>`_judge.py` asks the public model to screen, judge and rank.<br>`_state.py` holds the data, every legal change and the writer.<br>`_match.py` finds the notices that fit one student.<br>`watches.py` checks saved topics and records matches.<br>`routes.py` answers the page. |
| Frontend files | `app/frontend/features/notices/notices.js` draws the panel, the filter and change history.<br>`watches.js` and `watches.css` show topic watches under My tasks.<br>`app/frontend/features/notices/stored.js` keeps saved notices in the browser, 100 at most.<br>`app/frontend/features/home/closing-soon.js` and `closing-soon.css` draw the 곧 마감 strip.<br>`app/frontend/features/home/dates.js` notices when a day or an hour has passed. |
| Dependencies | `app/core/ai/model.py`, `app/core/clock.py` and `app/core/web_policy.py`.<br>The labels for one student use the saved [profile](profile.md), which `app/main.py` connects.<br>Outside services are www.bufs.ac.kr, library.bufs.ac.kr, Gemini and optionally DeepSeek. |
| Configuration | `NOTICES_HOME` names the folder of `state.json` and `writer.lock`. Without it they are in `data/notices`.<br>`GOOGLE_API_KEY` or `GEMINI_API_KEY` and optionally `DEEPSEEK_API_KEY`.<br>Times, counts and the daily budget are at the top of `_keeper.py`, `_judge.py` and `_state.py`. [Settings and limits](../architecture/settings-and-limits.md) lists them. |
| Tests | `tests/features/notices/`.<br>`tests/e2e/notices/` needs Chrome. |
| Extension points | [Add a notice board](../how-to/add-a-notice-board.md). A board is one entry of `BOARDS` in `app/features/notices/_sources.py`.<br>What makes a notice important is in the instructions in `app/features/notices/_judge.py`. |

[Why it is built this way](../decisions/notice-service.md).

## What the student sees

- The panel holds up to 10 notices of the university's boards and up to 5 of the [library's board](library.md), so that a small library notice is not crowded out.
- **나에게 해당** marks a notice for a group the student is in. **관심 분야** marks one that offers something the student said they want. The list and its order are the same for everyone.
- A filter button beside the tabs narrows both lists to **나에게 맞는 공지** (either label), **곧 마감** (seven days or less) or one board. It only hides cards. The choice lasts until the browser tab closes, and a notice it hides is not counted as seen.
- A student can save a notice and attach up to five to a question. [`@`](chat.md#sites-and-notices) in the chat box finds both the notices on the panel and the saved ones.
- A short title takes one line. Longer titles get up to three lines. Each card grows to fit its own dates and actions. A label counts the days until a deadline and turns pale red for the last three. A dark outline marks a notice attached to the question. The question box shows up to two lines of each attached title.

### Saved notice changes

The [My tasks dashboard](chat.md#my-tasks-dashboard) links directly to each unread change. It also lists new matches for active watches. Opening the dashboard leaves both kinds of alerts unread. A [tracked plan](chat.md#when-a-deadline-moves) can also use a notice's new deadline after review.

When a saved notice is on the panel or standing by, each refresh compares its Korean title, closing date and hour, and the days and hours of later steps with the last version in this browser. A dot on **Saved** marks changes. The other words come from the AI, which can phrase the same facts anew, so a new wording is no change. Neither is an hour or a step that this browser had never stored. Open **What changed** on a notice to compare the old and new values and clear its dot. The date is when this browser saw the change. It can miss intervening edits.

Up to five earlier versions stay with each bookmark. Removing the bookmark removes its history. If a notice leaves the lineup, its saved details stay as last seen.

### Topic watches

In **My tasks**, describe an opportunity in your own words. Leave out personal information. Choose 7, 30 or 90 days including today in Korea and press **Start watch**. Up to five topics can run at a time. **New** counts unread matches in the app. Open the original notice, bookmark a match, mark the matches as read or stop the watch. Bookmarks stay when you stop a watch. There is no email or push delivery.

`app/features/notices/watches.py` checks the current public lineup, including notices standing by. Coverage depends on which notices the notice service keeps. It uses the interest judgment in `_match.py` with the topic alone. Gemini sees the topic and each notice's key, audience and title. A match suggests relevance. Check eligibility and deadlines in the original.

The server checks when a watch starts and every ten minutes, even with the page closed. It asks Gemini only about new titles or audiences for that watch. Successful comparisons survive a restart. After a failure the topic waits 10 minutes, then twice as long each time, up to 6 hours. The wait survives a restart. A failed check counts one cent, any other check what Gemini reports. No check starts once half of the student's or of the common daily amount is used, so the other half stays for questions. A match stays listed while its corrected notice waits for a check. Stopping a watch or deleting everything removes the topic and results. Expired watches disappear at midnight in Korea and are deleted on the next check.

### The 곧 마감 strip

The home screen's **곧 마감** strip lists what closes or begins within 14 days. `app/frontend/features/home/closing-soon.js` builds it from the saved notices and the calendar already in the page, so it makes no request of its own.

- **Hours and later dates.** When a notice names the hour it closes, the line shows it and leaves once that hour has passed in Korea. What someone who applied must still do later, such as paying or registering, is a line of its own that starts with **신청했다면**.
- **What it shows.** The nearest day comes first, and a saved notice comes before a calendar date on the same day. Holidays are left out.
- **Nothing is dropped quietly.** Everything due within three days is always in sight. A button says how many later items there are. A note says how many recent saved notices have no known deadline, and whether the calendar failed to load.
- **Days are Korean days**, wherever the student is. A page left open turns the day within a minute.
- **Moved deadlines.** `GET /api/notices` also sends `standby`, the notices that the server still rechecks although they are not on the panel. The page copies their deadlines to the student's saved notices. A saved notice that the server no longer follows keeps the last deadline the page saw, marked **확인 필요**.
- **Dismissal.** The close button hides the strip for the rest of the day in Korea and keeps that choice across reloads and tabs. It comes back on the next Korean day, or sooner if a new or moved deadline, a new undated saved notice, or a calendar load error appears.

## Use it from Python or by hand

```python
from app.features import notices
notices.view()          # GET /api/notices. Reads state.json, writes nothing. `items` is the panel; `standby` keeps saved copies current.
await notices.tick()    # does what is due, once. One file read when nothing is.
await notices.keep()    # ticks every 10 min, forever. The server's lifespan runs it.
```

```
uv run python -m app.features.notices         # what is due, by hand
uv run python -m app.features.notices --now   # every board and kept notice now
uv run python -m app.features.notices keep    # a worker process
*/10 * * * * uv run python -m app.features.notices   # or a host's cron, from the project folder
```

Every deployment runs the same code and differs only in who calls `tick()`:

- The web server runs the checker in the background by default.
- **In the cloud**, run one process with `NOTICES_HOME` on a persistent disk. The web server can tick, or a worker or cron can, or any mix of them. The lock makes the mix safe. If the server may sleep, something has to wake it. See [Let it sleep](../how-to/railway.md#let-it-sleep).

To add a board, see [Add a notice board](../how-to/add-a-notice-board.md).

## How it works

A trigger runs through `_keeper.py`, then `_sources.py` or `_judge.py`, then `_state.py`.

**Data** (`_state.py`). `State` is one JSON file. It holds five things:

- `boards`: per-board marks (last good read, failures).
- `seen`: the cursor.
- `inbox`: leads waiting for the judge.
- `lineup`: judged picks, most important first.
- `judge`: rest, spend and the daily cap.

Unknown keys are refused (`extra='forbid'`), so the old `notices.json` can never parse as an empty state. Every change is a pure method on `State`. `await writer.apply(State.took, ...)` is the only write, and it takes a step, never a finished state, so a stale copy cannot be written back. A thread waits for the disk, one save after another, and the server goes on meanwhile.

**The cursor is `seen`, a set of keys with their posted dates.** A post is new when its key is not in `seen` and it was posted within 30 days.
- A key enters `seen` in the same commit that puts its lead in the inbox, so a crash leaves both or neither, and no post is skipped or repeated.
- Each read pages back until rows are older than 30 days (at most 3 pages).
- A key is forgotten once its post is older than 30 days, when it can never be new again.
- No source has to number its posts in order.

**One writer, by structure.** `writing(home)` takes an OS lock on `writer.lock` (`msvcrt.locking` or `fcntl.flock`) without waiting. A second tick in any process gets `busy`. The OS drops the lock when the process dies, so nothing goes stale. The triggers run one after another inside a tick, so they never contend. `checking` is `working_since` in the file, so every process sees the same value.

**Triggers.** Due-ness is read from the state (`due()` is pure), so a missed run becomes overdue work that runs once.

| Trigger | Cadence | Work | Cost when nothing changed | Guarantee |
|---|---|---|---|---|
| Tick | every 10 min (`keep`), cron, or by hand | Read state.json. If anything is due, take the lock and run the rows below in order. | One file read. No lock, HTTP or model call. | Nothing is scheduled, so nothing is missed. The first tick after sleep, a crash or a deploy does what is overdue, once. |
| New posts | each board every 3 h. After failures the wait doubles, up to 6 h. | Read list pages back to 30 days. New posts become leads and enter `seen` in one commit. | One to three list pages for each of the 8 boards. The library board also asks once for its pinned posts. No model call. | Every post listed while its board reads is offered to the judge exactly once. A board that lists nothing after having posts counts as a failure, not as quiet. |
| Kept notices | each shown notice every 4 h, each standby every 12 h | Open its page. If it is gone, it leaves. If its fingerprint changed, it becomes a shortlisted lead, the new title shows at once, and the old verdict stays until the new one. | One GET per due notice. No model call. | An edit or removal of a shown notice reaches the panel within about 4 h 10 min. A failed re-judge never loses the edit. |
| Judge | no clock. It runs in the same tick when the inbox holds work or a pick is unplaced. | Screen new leads by title (1 call). Judge each shortlisted lead with its text, the names of its files and up to 3 of its images (1 call each, 4 at a time). The model sees only the names of files. Rank if a pick is unplaced (1 call). | It does not run. $0. | Each answer is committed before the next call, so a crash re-pays at most the calls in flight. The judge errors are split by blame: <ul><li>Provider down, or its screening or ranking cannot be used: rest 10 min, doubling to 6 h, with nothing charged.</li><li>Unusable answer for one post: that post is charged, and given up after 2 tries.</li><li>Page won't open: retry with backoff, free.</li></ul> Spending stops for the day at $1. |
| Deadline | exact, at 00:00 KST | None. `view()` leaves out closed notices on every read, and the next standby moves up. | $0, and no process needed. | A notice closes on time even if nothing has run for days. |

**The ranking orders the lineup and cannot delete from it** (`State.reordered`). Keys that the model names come first. The other open picks stay below them. Each site keeps a fixed number, 15 for www and 8 for the library (`PLACES`). A notice leaves only by closing, by being removed from the site, by a verdict that it is not for students, or by falling past its site's number.

**A new verdict that keeps the notice where it stands is not re-ranked.** That means the same for_students, importance, audience and deadline (`Pick.same_standing`).

**A source** is a `Board`: an id, a `{ko, en}` label and a reader that answers `listing`, `open` and `url`. Readers return `Post`, `Page` or `GONE` and raise `Unreadable`. No regex, URL shape or httpx type leaves `_sources.py`. `BOARDS` is the only list. The prompts, the panel labels and the URLs all read it at use time.

**What other code may use.** `__all__` in `app/features/notices/__init__.py` lists the public names. Modules whose names start with `_` are private to the folder. `tick` and `keep` hide the schedule, the lock, the paging, the waiting times, the budget and the way each site works.

**What it does not do.** There is no history. There are no replicas on separate disks: the lock covers one machine. There is no HTTP trigger and no data of a student in `state.json`.

## Marking the notices for one student

Added 2026-12-22. `app/features/notices/_match.py` answers `GET /api/notices/mine` with the keys of the open notices that are for a group this student is in (**나에게 해당**) and of those that offer something the student said they want (**관심 분야**). The page marks those cards and changes nothing else, so the lineup stays one list for everyone.

- **The model decides.** It gets the saved profile without the name, and the key, audience and title of each open notice, the ones on standby too. No code compares a department, a year or a country.
- **It marks only what it can tell.** When both marks fit, **나에게 해당** wins. A notice for all students is not marked. Neither is one that also depends on something the profile does not say, such as income.
- **It asks once.** One request gives both marks. `Matcher` keeps each answer in memory by details, key, audience and title. A new or reworded notice is asked about alone. A restart forgets.
- **It fails quietly.** When Gemini does not answer, those cards stay unmarked and the next load asks again. The same happens when [the amount for one day](research-reliability.md#the-amount-for-one-day) is used up.
- **The student pays for it** out of that amount. It does not count toward the $1 a day of the notice service, which only the state's writer can update.

## Source survey (2026-12-19)

- **dorm.bufs.ac.kr: worth adding.** It serves JSON over POST with no login.
  - List: `POST /bbs/getBbsList.do` with `cPage, rows, bbs_locgbn=BU, bbs_id=notice, sebu_gubun=happy|whesung`.
  - Post: `POST /bbs/getBbsView.do`.
- **library.bufs.ac.kr: added on 2026-12-23.** See [the library design](library.md). It brought places per site (10 shown and 15 kept for www, 5 and 8 for the library), an hour for a deadline (`closes_at`) and later dates for those who applied (`next_steps`).
- **oiaglobal.bufs.ac.kr: maybe.** It is gnuboard 5 with another skin (`/notice`, `/notice/{id}`, `bo_v_subject`), so it needs its own reader.
- **sugang and eclass: not possible.** Both need a login.
- **m.bufs.ac.kr: not needed.** It only links to the student portal, www and OIA.
- **Deleted posts on dorm and OIA: unconfirmed.** Each reader must map removal to `GONE`, never to `Unreadable`.
