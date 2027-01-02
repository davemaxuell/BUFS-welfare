# Answer presentation

This page is about how the chat draws an answer. In `app/frontend/features/chat/`, `answer-view.js` and `answer-view.css` draw the text and the pictures, and `turns.js` builds the card around them. `app/research/evidence/answer_images.py` prepares the pictures. `app/frontend/components/render.js` draws the whole page and asks `turns.js` for the cards.

These tests cover it. [Checks](#checks) says how to run them.

- `tests/features/chat/test_answer_view.py` runs the Node tests of the renderer and a browser check in Chrome.
- `tests/features/chat/test_answer_images.py` covers the pictures.
- `tests/e2e/chat/test_answer_integration.py` and `tests/e2e/chat/test_answer_actions_ui.py` use the whole page in Chrome.

The chat formats the server's `answer` and shows its `completion` in a small line at the bottom of the card. Live and reopened chats use the same renderer. Detailed evidence stays in the owner's research view. Rendering costs no model tokens.

Tables keep their column headings on a shaded row. On a phone, wide tables scroll sideways within the answer. Numbered citations link to the original.

## View evidence

Open **View evidence** under a public answer to see the passages the research team checked. Each entry links to the public source and names the page or part when available. A visual finding links to the original without presenting an AI description as a quote. A text finding whose words do not stand on the page in the same order also shows only the link and location. A telephone number, an email address or a similar number in a passage is hidden. The original shows it. A source button on an [application step](chat.md#application-plans) opens the list at that entry.

The page uses `app/frontend/features/chat/application-plans.js` and `application-plans.css`. It treats quotes as plain text, checks destinations with `AnswerView.safeHref` and opens the original in a separate tab. Earlier answers without the new fields still open as before.

## Whom to ask

An answer that stayed incomplete (`partial`) ends with a card that names one contact at BUFS. It shows what is still open, the office and its task, the room, a telephone number that a phone can dial, and a link to the office in the university's guide with the day it was read. Below that stands a short message in polite Korean with a button that copies it. A student who asked in another language also sees what it means. The student fills in `[이름]` and `[학번]`. The app sends nothing itself.

- If BUFS is the wrong place to ask, such as for a city bus, there is no card.
- If no contact could be chosen, the card has only the link to the [university's guide](https://www.bufs.ac.kr/bbs/board.php?bo_table=tmp_info_webzine). This also happens when time or money ran out, and in the first half minute after a start of the server.
- A complete answer, a question back to the student and a [roadmap](roadmap.md) have no card.

`app/frontend/features/chat/ask-office.js` and `ask-office.css` draw it from `result.raw.ask`, as plain text. The card is saved with the answer and keeps the number of that day. [Naming an office](research.md#naming-an-office) says where the contact comes from. `tests/e2e/chat/test_ask_office_ui.py` covers the card.

## Visual answers

[Desktop](../archive/answer-presentation/visual-desktop.png) · [Mobile](../archive/answer-presentation/visual-mobile.png) · [Enlarged view](../archive/answer-presentation/visual-mobile-viewer.png) · [Single poster](../archive/answer-presentation/visual-single.png)

The screenshots use a fictional exchange program. Gemini can keep the reply text-only or show one poster. When several are relevant, it is asked to show all of them. Selection happens during the existing answer call. Reading new images still uses the normal vision budget.

1. A reader of the [research team](research.md#the-team) that sees a whole picture makes it available for display. In the browser agent, the document reader exports an image or brochure page with `v.save()`. The vision tool then checks the source and file fingerprint, and marks eligible whole-image reads as available. A screenshot, failed read or crop alone cannot authorize a preview.
2. Gemini supplies `images` with a `read_id`, plain caption and `after_block` for each choice. Count top-level Markdown blocks from one. A list or table counts once. Zero or an unknown position places the image last.
3. The server (`app/research/evidence/answer_images.py`) keeps up to six distinct images cited by supported findings. Clarifications, rejected drafts and automatic fallback replies stay text-only. The chat groups images at the same position. Tap to enlarge, use the arrows to browse, and press Escape to return.

The browser requests previews from the local server with its own cookie. The source link opens the inspected public file. Reopening a chat requires no external fetch. The browser agent's Python records which address an exported picture came from. The server checks this record against the bytes it read, without independently downloading the source.

Each preview keeps the picture's own proportions and is never enlarged. A single picture fits within 320 by 240 px. Pictures in a group fit within 272 by 200 px, at least two to a row. A picture more than twice as tall as it is wide shows its top with a fade, and opens at reading width. The screenshots above predate this sizing.

Staging holds up to 48 MiB per run. Only selected JPEG copies survive cleanup. Each full view is limited to 3 MiB and each thumbnail to 320 KiB. At 128 MiB of stored image data, SQLite removes the oldest galleries first. The answer text stays available.

The offline tests use scripted model decisions. In the [recorded check](../archive/evaluation/evidence/evaluation-verification/5d1/summary.json) of 2026-12-20, the agent inspected three images and selected two while writing one reply. Live testing still needs to measure whether Gemini picks useful visuals and leaves decorative ones out.

## Integration points

| File | Part |
| --- | --- |
| `app/frontend/features/chat/answer-view.js` | `AnswerView.render(answer, { labels, icon, runId, images })` builds the reply. `runId` and `images` are optional. `AnswerView.stream(card)` reveals the finished card. |
| `app/frontend/features/chat/answer-view.css` | Styles the answer, preview groups, enlarged viewer, and stream. |
| `app/frontend/index.html` | Loads the renderer, stylesheet and viewer icons. |
| `app/frontend/features/chat/ask-office.js` | `AskOffice.render(ask)` builds the card that says [whom to ask](#whom-to-ask). |
| `app/frontend/features/chat/turns.js` | `buildCard` supplies Korean or English labels, the current run ID and retained image metadata, and adds the status line. `paintTurn` streams live replies. |
| `app/frontend/styles/student-page.css` | Styles the status line (`.answer-foot`, `.answer-status`) and the fallback text. |

If the renderer fails to load, `.answer-text` in `app/frontend/styles/student-page.css` keeps the original line breaks. Older replies with incomplete usage data omit the stats line.

## States

`buildCard` reads `result.completion` of a run that ended normally. It puts a small, muted line at the bottom right of the card.

| `completion` | Status line |
| --- | --- |
| `complete` | "결과" or "Result", without an icon (class `confirmed`). |
| `partial` | The warning icon and "일부만 확인했어요" or "Partial answer" (class `conflicts`). |
| `clarify` | The info icon and "추가로 확인할 내용이 있어요" or "A question for you" (class `asks`). |
| none | "결과" or "Result". The class comes from the saved success flag, and a failed reply gets the warning icon. A reply without a flag stays neutral. |

A one-paragraph answer keeps the `.statement` look it had. Longer answers use body type with headings, lists and tables.

An answer that arrives while the student watches is shown as a fast stream. The server sends it once, after the evidence check, so the page plays the checked text in document order, at least 1,000 characters a second and within 1.2 seconds. Elements appear when the text reaches them. While it plays, the page follows the growing text without moving the card's top under the bar, until the student scrolls. A click, a key press or a selection inside the card shows it whole. Reopened chats, rebuilt cards and reduced motion show it whole at once. The card carries `aria-busy` while it plays.

A wide table scrolls inside the card and never widens the page. On a phone its columns keep their natural width, up to 18em, so a date such as `2026. 10. 30.(금)` stays on one line. The edge with hidden columns fades, and a table that fits has no fade.

An early clarification has a plain question and up to three editable replies. The page hides the choices on earlier turns. See [Before a search](chat.md#before-a-search).

## Link policy

One table in `answer-view.js` (`SCHEMES`). A destination is linked only when `safeHref` accepts it, and it is written to `href` unchanged, in one place.

| Accepted | Rejected (shown as its full source text) |
| --- | --- |
| `http://` and `https://` with `://`, a host and no username or password | `javascript:`, `data:`, `vbscript:`, `file:` and any other scheme, in any letter case |
| `mailto:` and `tel:` | Relative paths, `//host`, `www.…` and bare domains (adding a scheme would invent a destination) |
| | Whitespace or control characters in the destination, `https://user@host/` |

`http(s)` links open with `target="_blank"` and `rel="noopener noreferrer"`, carry the page's external icon and a visually hidden "(새 탭에서 열림)". `mailto:` and `tel:` stay in the tab. Citation markers such as `[1]` hide the icon and keep the spoken label. Nothing reads the host, so the page makes no claim about which source is trustworthy.

The renderer links Markdown destinations, autolinks, bare web addresses and a web address alone in backticks. Other code stays literal. A citation such as `[1]` needs its own definition in the answer. Private read IDs never supply URLs.

## How the parser differs from CommonMark

It is a small hand-written subset, chosen so saved plain-text answers and Korean text draw correctly.

- A single newline is a line break, and a line back at the margin ends a list. Four-space indentation is not code.
- `_` is never emphasis. `*` and `**` pair by position (the next run of the same length on the same line), so `**“…”**이라고` is bold. `5 * 3 = 15 * 2` stays text.
- `12. 20.(일) 마감` is text, not list item 12. `1. 2026. 10. 30.(금)` is a list item.
- A link that fails the policy, or any `<…>` that is not a valid autolink, is text and is not scanned again.
- A literal `<br>` is a line break. This is common inside table cells.
- An answer's shallowest heading becomes `h3`. Deeper ones follow, down to `h6`.
- Setext headings, footnotes, task lists, nested tables and full reference links `[text][ref]` appear as written. Markdown image syntax draws a link. Only retained image slots can load pictures.

Model text never becomes markup. The tree built from the answer has no HTML node, text reaches the page through `createTextNode`, and the module uses no API that parses a string as HTML. An answer over 200,000 characters, or any error while drawing, falls back to the old pre-wrapped text.

## Limitations

- Bare URLs have ambiguous boundaries. The renderer keeps `/2026학년도` and `sca=TOPIK장학금`, trims the particle in `wr_id=804에서`, and can include a particle in `stx=휴학을`. Explicit Markdown links preserve their destinations.
- A Markdown link whose text hides its address shows nothing extra on touch screens.
- Every table is a focus stop, even one that does not overflow.
- Link titles (`[x](url "title")`) are dropped.
- Italic Hangul is slanted by the browser, because the page font has no italic.
- The table edge fade needs CSS scroll-driven animations (Chrome and Edge 115+, Safari 26). Other browsers still scroll the table but show no fade.

## Checks

`tests/e2e/chat/test_answer_integration.py` runs the real server, temporary SQLite and Chrome with scripted research. It covers a clarification, follow-up, invalid evidence, older replies, a missing renderer and the stream. For the stream it checks the pace, history, reduced motion, a click, and scrolling at three window sizes.

The [offline replay](../archive/evaluation/evidence/answer-integration/replay.json) checked ten saved Gemini runs on synthetic pages. All 15 URLs matched in streamed and reopened answers at 390 and 1280 pixels. [Korean mobile reply](../archive/answer-integration/partial-390.png) · [Conflicting notices on mobile](../archive/answer-integration/conflict-390.png) · [Desktop comparison](../archive/answer-integration/conflict-1280.png)

From the project folder:

```powershell
node --test tests/features/chat/answer_view/answer-view.test.cjs
node tests/features/chat/answer_view/browser-check.mjs --shots output/answer-presentation
uv run pytest tests/features/chat/test_answer_view.py
```

The Node tests cover the synthetic cases in `tests/features/chat/answer_view/cases.json`, four saved Gemini answers (`corpus.json`), the link policy, URL boundaries, a seeded fuzz and hostile-input timing. The browser check serves the real `index.html`, scripts and stylesheets with the content security policy read from `app/core/web_policy.py`, replaces only the backend, replays each case as a saved conversation (and one through the live stream), and asserts links, `target` and `rel`, violations of the policy, overflow at 390 px, contrast, focus rings and a real click that opens a tab with no opener. It also checks the settings menu and the trace. It needs Chrome and makes no network request and no Gemini call. `pytest` runs both and the Node tests of the wait card, and skips each when Node or Chrome is missing.

## Screenshots

[`docs/archive/answer-presentation/`](../archive/answer-presentation/index.html) holds each case in four looks: light and dark at 1280 px, light at 390 px, and dark at 390 px with the English interface. The live stream has one look. The four pictures under [Visual answers](#visual-answers) are in the same folder. All were made before the pictures in an answer got their current size. To see the page as it is now, run the browser check above. It writes new screenshots to the folder after `--shots`.
