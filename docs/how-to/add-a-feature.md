# Add a feature

This page adds one small feature from start to end. The home screen will show the next shuttle buses. The feature does not exist in the app. It is an example, its times are made up, and every step works when you type it in.

A feature has one name in these places. Only a few lines stand anywhere else.

| Place | Holds |
| --- | --- |
| `app/features/shuttle/` | The rules, the address and the data |
| `app/frontend/features/shuttle/` | The script and the style of its part of the page |
| `tests/features/shuttle/` | Tests of the rules and of the address |
| `tests/e2e/shuttle/` | Tests of the page in a hidden Chrome |
| `docs/features/shuttle.md` | One page that describes it |

If the name has two words, write it with an underscore in the folders and with a hyphen in the document, as `academic_calendar` and `academic-calendar.md` do.

## 1. Write the rules in one module

Create the folder `app/features/shuttle/`. Its `__init__.py` holds one line that says what the feature is.

```python
"""The next shuttle buses on the home screen. `times` holds the rule, `routes` the address."""
```

Put the times into `app/features/shuttle/times.json`.

```json
{"weekdays": ["08:20", "08:50", "09:20", "12:10", "17:40"]}
```

Write `app/features/shuttle/times.py`. It holds the rule and its limit, and it knows nothing about web requests.

```python
"""When the shuttle buses leave. A person copies the times into times.json when BUFS publishes new ones."""

import json
from datetime import datetime
from pathlib import Path

from app.core.clock import KST

SHOWN = 3
TIMES = json.loads(Path(__file__).with_name('times.json').read_text(encoding='utf-8'))


def coming(now: datetime) -> list[str]:
	"""The next departures of today in Korea. There are none on a weekend."""
	now = now.astimezone(KST)
	if now.weekday() >= 5:
		return []
	return [time for time in TIMES['weekdays'] if time > now.strftime('%H:%M')][:SHOWN]
```

`Path(__file__)` is allowed only for a file beside the module, such as `times.json`. Take every other folder from `app/config.py`. Data that the app saves belongs below `DATA` in that file, never into `app/`.

## 2. Give it an address

Write `app/features/shuttle/routes.py`. It only reads the request and writes the answer.

```python
"""The shuttle's address."""

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.clock import seoul_now
from app.core.web_policy import NO_STORE

from .times import coming


async def shuttle(request: Request) -> Response:
	return JSONResponse({'departures': coming(seoul_now())}, headers=NO_STORE)
```

If an address reads or changes something of one student, call `owner(request)` from `app/core/web_policy.py`. If it changes something, call `require_json(request)` first. `app/features/profile/routes.py` shows both.

## 3. Add the address to `app/main.py`

`build_app` in `app/main.py` lists every address of the server. Import the function with the other features.

```python
from app.features.shuttle.routes import shuttle
```

Then add its line to `routes`, above the line with `Mount('/static', ...)`.

```python
			Route('/api/shuttle', shuttle),
```

## 4. Decide about settings

A limit stays in the module that uses it, as `SHOWN` does here.

Use an environment variable only for something that differs from one computer to another, such as a folder or a key. Read it in one module. If the module reads it while it loads, use `env` from `app/config.py`, as `app/features/academic_calendar/academic.py` does for `CALENDAR_HOME`. A key also gets a line in `.env.example`.

List the variable, and a limit that somebody may want to change, in [Settings and limits](../architecture/settings-and-limits.md).

## 5. Show it on the page

Write `app/frontend/features/shuttle/shuttle.js`. All scripts of the page share one space of names, so choose a name that no other script has. `$` comes from `app/frontend/components/page.js`.

```js
'use strict';

/** The next shuttle buses, on the home screen. */
async function loadShuttle() {
  const response = await fetch('/api/shuttle');
  if (!response.ok) return;
  const { departures } = await response.json();
  $('#shuttle').toggleAttribute('data-empty', !departures.length);
  $('#shuttle p').textContent = departures.join(' · ');
}
```

Write `app/frontend/features/shuttle/shuttle.css`. Colours, spaces and text sizes have names in `app/frontend/styles/tokens.css`, and `app/frontend/styles/app.css` draws the [shared parts](../architecture/frontend.md#styles), such as the white box `card`. The parts of the home screen are ordered by the number in `order`. Without the first rule the section stands above the greeting.

```css
.shuttle { order: 1; margin-bottom: var(--x4); }
.shuttle p { margin: var(--x1) 0 0; }
.shuttle[data-empty] { display: none; }
```

Then connect them.

1. In `app/frontend/index.html`, add this section above the one with `id="closing-soon"`. `data-home` shows it on the home screen only. `data-t` takes its text from the words of the page.

   ```html
   <section class="shuttle card" id="shuttle" aria-labelledby="shuttle-title" data-home data-empty><h2 id="shuttle-title" data-t="shuttleTitle"></h2><p></p></section>
   ```

2. In the same file, add the stylesheet after the other stylesheets.

   ```html
   <link rel="stylesheet" href="/static/features/shuttle/shuttle.css">
   ```

3. Add the script above the line with `/static/start.js`.

   ```html
   <script fetchpriority="high" src="/static/features/shuttle/shuttle.js"></script>
   ```

4. In `app/frontend/components/words.js`, add the title to both languages of `WORDS`. The first line goes into `ko`, the second into `en`.

   ```js
       shuttleTitle: '다음 셔틀버스',
   ```

   ```js
       shuttleTitle: 'Next shuttle buses',
   ```

5. In `app/frontend/start.js`, call it after `loadNotices();`.

   ```js
   loadShuttle();
   ```

Text from a server reaches the page through `textContent` only. The content policy of the page refuses scripts and styles that stand inside the HTML, and every address of another site.

## 6. Test it

Create `tests/features/shuttle/test_shuttle.py`. Test the rule with fixed times, and the address through the app. The test folders need no `__init__.py`.

```python
from datetime import datetime

from starlette.testclient import TestClient

from app import main
from app.core.clock import KST
from app.features.shuttle.times import coming


def test_only_the_next_buses_of_a_weekday_are_shown():
	assert coming(datetime(2027, 3, 8, 8, 30, tzinfo=KST)) == ['08:50', '09:20', '12:10']
	assert coming(datetime(2027, 3, 8, 18, 0, tzinfo=KST)) == []
	assert coming(datetime(2027, 3, 13, 8, 30, tzinfo=KST)) == []


def test_the_page_can_ask_for_them(tmp_path):
	app = main.build_app(database=tmp_path / 'chat.sqlite')
	app.state.keepers = ()
	with TestClient(app, base_url='http://127.0.0.1') as client:
		assert set(client.get('/api/shuttle').json()) == {'departures'}
```

`app.state.keepers = ()` switches the background tasks off. Without it they start with the app. The notices, academic dates and active topic watches can make paid requests.

To test the page itself in a hidden Chrome, write `tests/e2e/shuttle/test_shuttle_ui.py`. `local_chat` starts the app without the background tasks. The mark keeps the file out of the [quick tests](check-a-change.md#choose-the-quick-ones).

```python
import pytest

from app.features.shuttle import routes
from tests.support.chat_page import idle_driver, local_chat, open_home, wait_for

pytestmark = pytest.mark.browser


def test_the_home_screen_shows_the_next_buses(chrome, tmp_path, monkeypatch):
	monkeypatch.setattr(routes, 'coming', lambda now: ['08:50', '09:20'])
	tab, _ = chrome
	with local_chat(tmp_path / 'chat.sqlite', idle_driver) as base:
		open_home(tab, base)
		wait_for(tab, "document.querySelector('#shuttle p').textContent === '08:50 · 09:20'")
		assert tab.js("document.querySelector('#shuttle').checkVisibility()")
		assert tab.js("document.querySelector('#shuttle h2').textContent") == 'Next shuttle buses'
```

## 7. Say what it may import

`tests/architecture/test_imports.py` holds the tables of who may import whom. Every feature needs a row in `ALLOWED`. Without one the test fails.

```python
	'shuttle': BASE,
```

`BASE` is what every feature may use: `app/config.py`, `app/core/`, `app/core/ai/` and `app/tools/`. If your feature uses the research or another feature, add its name, as the row of `notices` in `chat` does.

If another feature must use yours, two entries are needed. Add `shuttle` to the row of that feature in `ALLOWED`, and name the modules that it may use in `PUBLIC`. The shuttle needs no entry there.

## 8. Describe it

Write `docs/features/shuttle.md`. A test asks for this page and for the eight names of its table in this order. Write "None" where there is nothing to say.

```md
# Shuttle

The home screen shows a student the next three shuttle buses of today.

## At a glance

| | |
| --- | --- |
| Purpose | Shows the next departures without a question. |
| Entry points | `GET /api/shuttle`, received by `shuttle` in `app/features/shuttle/routes.py` |
| Source files | `app/features/shuttle/times.py` holds the rule.<br>`app/features/shuttle/times.json` holds the times. |
| Frontend files | `shuttle.js` and `shuttle.css` in `app/frontend/features/shuttle/` |
| Dependencies | `app/core/clock.py` and `app/core/web_policy.py` |
| Configuration | `SHOWN` in `app/features/shuttle/times.py` |
| Tests | `tests/features/shuttle/`, and `tests/e2e/shuttle/` with Chrome |
| Extension points | New times go into `app/features/shuttle/times.json`. |
```

Then add the feature to the pages that list all of them.

| Page | What to add |
| --- | --- |
| [Features](../features/README.md) | A row with the name, the folder and the page |
| [Overview](../architecture/overview.md) | Its folder in the table "The folders of `app/`" |
| [Boundaries](../architecture/boundaries.md) | What it may import |
| [The page](../architecture/frontend.md) | Its folder in the table "Features", if it has scripts or styles |
| [README](../../README.md#find-your-way) | Its folder in the list "Find your way" |
| [Server addresses](../architecture/http-api.md) | Its address |
| [Changelog](../../CHANGELOG.md) | One line, once the feature is in use |

If the feature saves something about a student, it must also be deleted with everything else. [Account](../features/account.md#save-something-new-about-a-student) has the steps.

## 9. Check it

```sh
uv run pytest -n 0 tests/features/shuttle tests/e2e/shuttle tests/architecture
uv run ruff check --no-fix app/features/shuttle tests/features/shuttle tests/e2e/shuttle
```

These commands are free and use no key. Then [run the app on this computer](run-locally.md) and look at the page, also in the other language, in dark and in a narrow window. After 17:40 and on a weekend the section stays hidden.

## Other kinds of features

The steps stay the same. These parts differ.

**It reads a public page**, for example the menus of the cafeteria. Add a module that reads the page and saves the result in a folder of its own below `DATA`, with `replace_file` and `read_file` from `app/core/saved_files.py`. The address then returns only what is saved, so a student never waits for the other site. Write an async function `keep()` that repeats the reading, and add it to `app.state.keepers` in `app/main.py`. `app/features/academic_calendar/holidays.py` does this without cost. `app/features/academic_calendar/academic.py` lets Gemini read a document, so each update is **paid** and has limits. The row in `ALLOWED` stays `BASE`. Describe the new file in [Saved data](../architecture/data-and-storage.md).

**It needs a private sign-in**, for example the services of the dormitory. First look at the [menus of the student portal](../features/student-portal-menus.md), because the portal card may already open the page. If it does not, follow [Add a sign-in card](add-a-sign-in-card.md). The name goes into `CARDS` in the import table, not into a row of its own.

**It works by itself in the background**, for example notifications. A function in `app.state.keepers` starts with the server and gets no arguments. If the work needs the database, create its class in `lifespan` in `app/main.py` instead, where `db` is open, and start and stop its task there. The class creates its own table, as `app/features/profile/store.py` does. If too many jobs could start at once, use `Queue` from `app/core/queue.py`. To read the notices, add `notices` to the row in `ALLOWED` and call `view()` of the package. Two things are missing today. The notices that a student saved are only in their browser, and the app has no way to reach a student who has closed the page.

**It adds another AI provider.** This is no feature folder. It goes into `app/core/ai/`.

- `app/core/ai/model.py` holds the name of the model, its prices, and `chat_model()`. That function makes the model for every public question, for the notices, the calendar and the pictures. Change the provider there.
- `app/core/ai/private_gemini.py` sends the private requests. The cards need an object with the function `structured`, and the timetable also needs `decide`. `build_app` takes such an object as `private_interpreter`.
- Another provider sees the students' questions and records, and it understands the prompts differently. Ask the owner first, and [run an evaluation](run-an-evaluation.md).

**It adds another university site for the research.** This is no feature folder either.

1. Add the name and the address to `links` and to a list in `sections` in `app/research/search/university-websites.json`. For an ordinary page this is all. The agents then see the name, and the page reader opens the address.
2. If a script draws the page, the page reader finds nothing on it. Write a reader in `app/tools/public_sites/`, as `syllabus.py` in that folder is one, and call it in `Library.open` in `app/tools/public_sites/sources.py`.
3. If addresses of the site belong to a signed-in student, add them to `STUDENT_ONLY` in the same file. The research then never opens them.
4. If the site has a search of its own, add it as a source in `app/research/search/public_search.py` and in `SearchOrder` in `app/research/search/leads.py`. Add its name to `SOURCES` in `app/frontend/features/chat/wait-progress.js`, or the page does not say where the search looks.

Run `uv run pytest tests/research tests/tools` after a change to the research.
