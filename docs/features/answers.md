# Answer presentation

The chat formats the server’s `answer` and uses its `completion` for the heading. Live and reopened chats use the same renderer. Detailed evidence stays in the owner’s research view. Rendering costs no model tokens.

## Visual answers

[Desktop](answer-presentation/visual-desktop.png) · [Mobile](answer-presentation/visual-mobile.png) · [Enlarged view](answer-presentation/visual-mobile-viewer.png) · [Single poster](answer-presentation/visual-single.png)

The screenshots use a fictional exchange program. Gemini can keep the reply text-only or show one poster. When several are relevant, it is asked to show all of them. Selection happens during the existing answer call. Reading new images still uses the normal vision budget.

1. The document reader exports an image or brochure page with `v.save()`. The vision tool checks the source and file fingerprint, then marks eligible whole-image reads as available for display. A screenshot, failed read or crop alone cannot authorize a preview.
2. Gemini supplies `images` with a `read_id`, plain caption and `after_block` for each choice. Count top-level Markdown blocks from one. A list or table counts once. Zero or an unknown position places the image last.
3. The [server](../playground/answer_images.py) keeps up to six distinct images cited by supported findings. Clarifications, rejected drafts and automatic fallback replies stay text-only. The chat groups images at the same position. Tap to enlarge, use the arrows to browse, and press Escape to return.

The browser requests previews from the local server with its own cookie. The source link opens the inspected public file. Reopening a chat requires no external fetch. The worker records the association between a URL and an export. The server checks this record against the bytes it read, without independently downloading the source.

Each preview keeps the picture's own proportions and is never enlarged. A single picture fits within 320 by 240 px. Pictures in a group fit within 272 by 200 px, at least two to a row. A picture more than twice as tall as it is wide shows its top with a fade, and opens at reading width. The screenshots above predate this sizing.

Staging holds up to 48 MiB per run. Only selected JPEG copies survive cleanup. Each full view is limited to 3 MiB and each thumbnail to 320 KiB. At 128 MiB of stored image data, SQLite removes the oldest galleries first. The answer text stays available.

The [offline tests](../playground/test_answer_images.py) use scripted model decisions. In the [recorded check](../output/evaluation-verification/5d1/summary.json), the agent inspected three images and selected two while writing one reply. Live testing still needs to measure whether Gemini picks useful visuals and leaves decorative ones out.

## Integration points

| File | Change |
| --- | --- |
| `playground/static/answer-view.js` | `AnswerView.render(answer, { labels, icon, runId, images })` builds the reply. `runId` and `images` are optional. `AnswerView.stream(card)` reveals the finished card. |
| `playground/static/answer-view.css` | Styles the answer, preview groups, enlarged viewer, and stream. |
| `playground/static/index.html` | Loads the renderer, stylesheet and viewer icons. |
| `playground/static/playground.js` | `buildCard` supplies Korean or English labels, the current run ID and retained image metadata. `paintTurn` streams live replies. |
| `playground/README.md` | A short "Answer presentation" section. |

If the renderer fails to load, `.answer-text` in `playground.css` keeps the original line breaks. Older replies with incomplete usage data omit the stats line.

## States

`buildCard` reads `result.completion` as before.

| `completion` | Heading |
| --- | --- |
| `complete` | Green dot and "결과" / "Result" (class `confirmed`). |
| `partial` | Warning strip with the warning icon and "일부만 확인했어요" (class `conflicts`). |
| `clarify` | Info icon in the link colour and "추가로 확인할 내용이 있어요" (class `asks`). It no longer borrows the green dot. |
| none | Use the saved status and success flag. A reply with neither stays neutral. |

A one-paragraph answer keeps the `.statement` look it had. Longer answers use body type with headings, lists and tables.

An answer that arrives while the student watches is shown as a fast stream. The server sends it once, after the evidence check, so the page plays the checked text in document order, at least 1,000 characters a second and within 1.2 seconds. Elements appear when the text reaches them. While it plays, the page follows the growing text without moving the card's top under the bar, until the student scrolls. A click, a key press or a selection inside the card shows it whole. Reopened chats, rebuilt cards and reduced motion show it whole at once. The card carries `aria-busy` while it plays.

A wide table scrolls inside the card and never widens the page. On a phone its columns keep their natural width, up to 18em, so a date such as `2026. 10. 30.(금)` stays on one line. The edge with hidden columns fades, and a table that fits has no fade.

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
- An answer's shallowest heading becomes `h3`, under the card's `h2`.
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

The [integration test](../playground/test_answer_integration.py) runs the real server, temporary SQLite and Chrome with scripted research. It covers a clarification, follow-up, invalid evidence, older replies, a missing renderer, and the stream: its pace, history and reduced motion, a click, and scrolling at three window sizes.

The [offline replay](../output/answer-integration/replay.json) checked ten saved Gemini runs on synthetic pages. All 15 URLs matched in streamed and reopened answers at 390 and 1280 pixels. [Korean mobile reply](../output/answer-integration/partial-390.png) · [Conflicting notices on mobile](../output/answer-integration/conflict-390.png) · [Desktop comparison](../output/answer-integration/conflict-1280.png)

From `playground/`:

```powershell
node --test answer_view_tests/answer-view.test.cjs
node answer_view_tests/browser-check.mjs --shots ../design/answer-presentation
uv run --project ../browser-use --no-sync python -m pytest -q
```

The Node tests cover the synthetic cases in `answer_view_tests/cases.json`, four saved Gemini answers (`corpus.json`), the link policy, URL boundaries, a seeded fuzz and hostile-input timing. The browser check serves the real `index.html`, `playground.js` and stylesheets with the CSP read from `server.py`, replaces only the backend, replays each case as a saved conversation (and one through the live stream), and asserts links, `target`/`rel`, CSP violations, overflow at 390 px, contrast, focus rings and a real click that opens a tab with no opener. It needs Chrome and makes no network request and no Gemini call. `pytest` runs both, skipping each when Node or Chrome is missing.

## Screenshots

`design/answer-presentation/` holds each case in four looks: light and dark at 1280 px, light at 390 px, and dark at 390 px with the English interface. `index.html` there is a contact sheet.
