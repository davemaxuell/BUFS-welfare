# Add a notice board

The app reads the boards from one list, `BOARDS` at the end of [`app/features/notices/_sources.py`](../../app/features/notices/_sources.py). The notice panel, the prompts and the filter on the page use it. How the service works is in [Notices](../features/notices.md).

Two other files name the boards too, and nothing connects them with the list.

| File | What it does with the names |
| --- | --- |
| `app/frontend/features/chat/wait-progress.js` | While a student waits, `SOURCES` gives the display names of the places that the search looks at. |
| `app/research/search/university-websites.json` | It tells the search agents which addresses they can open. |

## Before you start

- Check that the board is for students. Hiring and tender boards are left out on purpose.
- Check that the board opens without a sign-in.
- Find out what the site answers for a post that was removed. The reader must tell "removed" apart from "could not be read".

## Add a board of www.bufs.ac.kr

1. Open the board in a browser and take the name after `bo_table=` in its address.
2. Add one line to `BOARDS`. The three values are that name, the Korean label and the English label.

   ```python
   	_gnuboard('notice_uni', '일반공지', 'General'),
   ```

3. Add the Korean label and its two display names to `SOURCES` in `app/frontend/features/chat/wait-progress.js`. The page shows only names that it knows.
4. Add the name and the address of the board to `links` in `app/research/search/university-websites.json`, and the name to the list `notices` in `sections`. A test fails if a link is in no section.

The new board becomes a search source by itself. `BOARDS_BY_NAME` in [`app/research/search/public_search.py`](../../app/research/search/public_search.py) picks out every board of www.bufs.ac.kr. Its name then stands in the prompt of the search agents, so a new board can change which searches they choose.

## Add a board of another site

1. Write a reader class in `app/features/notices/_sources.py`. It has the four functions of `Reader`.

   | Function | What it returns |
   | --- | --- |
   | `listing(web, page, today)` | The rows of one page of the list |
   | `open(web, native_id)` | The post, or `GONE` when the site says that it was removed |
   | `url(native_id)` | The address that a student can open |
   | `well_formed(native_id)` | Whether a key can belong to this site |

   `Gnuboard` and `Pyxis` in the same file are examples. Use `web` for every request, because it sets the limits and waits between requests. Raise `Unreadable` when the site did not answer as expected.

2. Add a `Board` with a new id, the two labels and your reader to `BOARDS`. An id starts with the site, such as `library.notice`, and holds no colon.
3. Decide how many notices of the site the panel shows and keeps. A site without a row in `PLACES` in [`app/features/notices/_state.py`](../../app/features/notices/_state.py) gets 10 and 15.
4. Add the name and the address of the board to `app/research/search/university-websites.json`, as in step 4 above.

A board of another site is not a search source by itself. The search agents see only its link. So it needs no line in `wait-progress.js`.

## Check it

1. Add a saved page of the new site to `tests/features/notices/test_notices.py`, with a normal post, a removed post and a page that cannot be read.
2. Run the tests. They use saved pages, so they are free and offline.

   ```sh
   uv run pytest tests/features/notices tests/e2e/notices tests/research tests/e2e/academic_calendar
   ```

3. To try the real board, run `uv run python -m app.features.notices`. This is **paid**. Gemini judges the new posts, up to the limit of `DAILY_BUDGET_USD` a day. A new board brings the posts of the last 30 days at once.
4. Add the board to [Notices](../features/notices.md).
