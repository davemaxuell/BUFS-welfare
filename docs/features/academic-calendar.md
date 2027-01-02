# Academic calendar

The calendar is the last section of the side menu. It shows the university's academic dates and Korea's public holidays together.

## At a glance

| | |
| --- | --- |
| Purpose | Keep two sets of dates up to date and show them in one month view. |
| Entry points | `GET /api/calendar` calls `calendar` in `app/features/academic_calendar/routes.py`.<br>The server runs `academic.keep` and `holidays.keep` in the background.<br>The [commands below](#update-it-by-hand) do one update by hand. |
| Source files | `app/features/academic_calendar/academic.py` keeps the academic dates through a [public research agent](../decisions/deepseek-first.md).<br>`app/features/academic_calendar/holidays.py` keeps the public holidays and observances, free and without AI.<br>`app/features/academic_calendar/routes.py` joins the two for the page. |
| Frontend files | `app/frontend/features/academic_calendar/academic-calendar.js` and `academic-calendar.css`. |
| Dependencies | `app/core/ai/model.py` and `app/core/clock.py`.<br>`app/research/search/public_search.py` to search, and `app/tools/public_sites/sources.py` to open pages.<br>Outside services are www.bufs.ac.kr, Tavily when its key is set and our own [SearXNG](../decisions/searxng.md) behind it, Gemini or DeepSeek, holidays-kr and Google's public calendar. |
| Configuration | `CALENDAR_HOME` names the folder of the dates. Without it they are in `data/calendar`.<br>`GOOGLE_API_KEY` or `GEMINI_API_KEY` and optionally `DEEPSEEK_API_KEY` for the academic dates.<br>The times and the limits of one update are at the top of each module. |
| Tests | `tests/features/academic_calendar/`.<br>`tests/e2e/academic_calendar/` needs Chrome. |
| Extension points | Another page to start from belongs in `START` in `app/features/academic_calendar/academic.py`.<br>A new kind of date needs a name in `Kind` in the same file, a colour `--kind-…` in `app/frontend/styles/tokens.css` and a rule in `academic-calendar.css`.<br>Another source of holidays belongs in `app/features/academic_calendar/holidays.py`. |

This calendar is not the one that the [timetable](timetable.md) uses. The timetable has its own reviewed file of terms.

The section is open at first on a wide screen, and the browser remembers when a student folds it. The menu scrolls as a whole, so an open section is never squeezed. Only the recent chats scroll inside themselves.

The event name has its own line below the date. Today is a gold disc, and the day that the student chose is a dark one. If they choose today, it stays gold and gets a dark ring.

## Academic dates

- **Schedule.** The server looks every ten minutes. An update is due when none has succeeded since 00:00 on the 1st of the month in Korea, so a server that was off on the 1st catches up when it starts. After a failure it tries again in ten minutes, then waits twice as long each time, up to a day. The saved dates stay on screen.
- **Agent.** With a DeepSeek key the calendar uses Flash at high effort. Otherwise it uses Gemini Helium. The agent gets the current calendar pages with their pictures and files. It can search BUFS, one of its notice boards or the wider web, open a result, and return the dates of the running school year and any later one.
- **Checks.** Code compares each date with the weekday printed beside it. It refuses a source outside `bufs.ac.kr` or one that the agent was not shown. A saved date of a year that was read again stays until the agent reports that BUFS moved or dropped it.
- **Saved years.** An update replaces only the years it found and never a finished one. BUFS takes down a year's page when it posts the next one.
- **Moved dates.** BUFS does not correct the yearly calendar when a notice moves a date. An entry that follows a notice keeps that address in `notice`, and every update shows the notice to the agent again. When a saved date is missing from an answer, code asks the agent about it once. The agent then decides.
- **Kinds.** The agent also says what each date is: `class`, `exam`, `registration`, `break`, `ceremony` or `holiday`. Each kind has a colour in `app/frontend/styles/tokens.css`. Observances and the deadlines of saved notices have colours of their own. Any two kinds can meet on one day, so the colours were chosen to stay apart in every pair, also for people who do not see red or green well.

## Public holidays

The server reads them once a day. After a failure it tries again within the hour. [holidays-kr](https://github.com/hyunbinseo/holidays-kr) alone decides the days off, because it repeats the government's almanac (월력요항) with substitute and election days. Google's public calendar adds English names and observances such as 어버이날. A holiday that the university lists too appears once.

The almanac for a year comes out during the year before. Until then the calendar says that the holidays are not announced yet. A feed that fails, or lacks a year it had before, changes nothing.

## Saved notices

The page adds the deadline of each notice that the student saved. It is a dot beside the day's number and not a bar, because only three bars fit under a day and a deadline must never be the one left out. The list links to the notice.

## Calendar export

In the [My tasks dashboard](chat.md#my-tasks-dashboard), choose deadlines from unfinished steps and notices that are still checked. Later dates on a notice say when they apply. Past deadlines and plan changes that wait for the student stay out. A plan deadline that could not be confirmed has a warning beside it. The same source and time appear once.

**Download calendar file** creates a file in the browser. Import it into a calendar such as Google Calendar or Apple Calendar. A day without an hour becomes an all-day event. A stated Korean time becomes the same instant in UTC. The file has no chat links or account identifiers. Future edits and deletions do not sync. A deadline of a notice keeps the same event name in every file, so importing a new file can replace the old date.

`app/frontend/features/home/deadline-calendar.js` writes [iCalendar](https://www.rfc-editor.org/rfc/rfc5545.html). It escapes text and folds long lines at character boundaries so Korean titles survive the download.

## Update it by hand

The dates live in `state.json` and `holidays.json` in `data/calendar`, or in the folder that `CALENDAR_HOME` names.

| Command | What it does | Cost |
| --- | --- | --- |
| `uv run python -m app.features.academic_calendar.holidays` | Read the public holidays now | Free. It uses the network. |
| `uv run python -m app.features.academic_calendar.academic` | Read the academic dates now | **Paid** |
| `uv run python -m app.features.academic_calendar.academic previous-2027-01-01.json` | Go back to the calendar of that file. The next update waits for the next month. | Free |

When an update changes anything, `previous-YYYY-MM-DD.json` in the same folder keeps the calendar from before it. A second change on the same day does not replace that file.
