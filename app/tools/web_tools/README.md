# web_tools

`web_tools` is the page reader. It turns a page into a short outline, sections, images, links, attachment hints, tables, search forms, pagination, frames and popups. The server has its own `search_public` action, which also keeps track of the searches.

It reads public pages only and never writes. It knows no sites, topics or keywords. Every decision comes from page structure.

## Interface for the agent

The agent imports the package in a Python cell. The worker supplies `js` and `http_get`. All three readers accept `check_id` to associate the attempt with a goal check of the research.

```python
import web_tools as wt

p = wt.current_page(js, check_id=1)                 # the open tab after wait_for_load()
p = wt.fetch_page(http_get, url, check_id=1)        # a static page without JavaScript
p = wt.parse_page(html_or_bytes, url, check_id=1)   # HTML already in hand

print(p)                                    # outline, counts, notes, and up to 3,000 characters of text
print(p.read(2, 3))                         # whole sections
print(p.find('휴학'))                        # matching lines with their section numbers
```

`print(p)` is the cheap first look. It shows the title, the URL, dates the page states, the outline of the main text, counts of everything else, notes, and as many whole sections as fit in 3,000 characters. A long page prints as an outline, so the agent reads only the sections it needs.

### Page attributes

| Attribute | What it holds |
|---|---|
| `p.sections` | The main text split at headings. A section over 2,500 characters is cut into parts named `title (1/3)`. A data table the main text left out is added as sections named `Table i` (see below). |
| `p.text`, `p.read(*i)` | The whole main text as markdown, or the named sections. |
| `p.find(words)` | Lines containing `words`, any case, as `section i: line`. |
| `p.links` | Every link once: `text`, absolute `url`, `area` (`main`, `nav`, `footer` or `page`) and `file` (an attachment). A document that only a script names, such as the PDF in a page's viewer, is a file with no `text`. |
| `p.tables` | Data tables with merged cells filled in: `caption`, `header`, `rows`, `records()`, `area`. `print(p.tables[i])` shows up to 40 rows. `records()` names a repeated header `기간`, `기간 (2)`. |
| `p.images` | Pictures in the main text, numbered like the `[image i]` markers in it: `alt` and `url`. |
| `p.forms` | The page's search forms. `p.forms[i].url('query', field=value)` builds the result URL in the page's own character set. |
| `p.pager` | Numbered list pages: `current`, `last`, `next`, `url(n)` and `pages`. |
| `p.frames`, `p.frame(i)` | Iframes and frames, and the page inside one when it was read along with this page. |
| `p.overlays` | Popups and dialogs drawn over the page (browser reads only): text, buttons and a CSS selector. |
| `p.panels` | Tabs, expandable sections and native details. The page preview shows up to 12 labels with their indices, state and whether content needs the browser. |
| `p.panel(i, check_id=n)` | A separate Page for one panel, with its own read ID and the parent URL. Reuse its images, links, tables and sections as usual. |
| `p.meta` | `description`, `type`, `site_name`, `published`, `modified`, `canonical`, `lang`, as the page writes them. |
| `p.notes` | Warnings: an HTTP error status, a frameset, a login form, a fallback extraction, an empty body, a page that only forwards elsewhere (with the target), a picture-only post, a popup. |

Every list prints as numbered lines, at most 50, and link text prints at most 100 characters, so printing `p.links` on a page with 300 links stays short.

### Reading a panel

Read the relevant panel from the saved page first. If the panel needs JavaScript, check its index on the open browser page. Pass `js` only for a public tab or disclosure.

```python
p = wt.current_page(js, check_id=n)
print(p.panels)
part = p.panel(i, check_id=n, js=js)
print(part)
```

Stored content takes no click. For an unloaded panel, the reader verifies the page address and a single matching same-page control, then waits up to 1.5 seconds for content. Ambiguous controls and form submissions are skipped. A page with an unread panel can still be incomplete. Cite the read ID for the panel that supplies the fact.

### Errors

Every failure raises `wt.PageError`. `kind` says what went wrong and `detail` says what to do next.

| `kind` | Meaning |
|---|---|
| `blocked` | Not a public `http` or `https` address (localhost, a private IP), a malformed URL, or the browser-use domain policy refused it. Checked before any request. |
| `http` | The server answered with an error status (`status` holds it). |
| `network` | No answer: DNS, timeout, refused connection, or a Chrome error page. |
| `not_html` | The URL is a file (PDF, HWP, Office, ZIP, image). Document extraction is another block. |
| `empty` | No document, such as `about:blank`. |
| `browser` | The browser call failed. |
| `frame` | That frame was not read with the page. `detail` names the call that reads it. |
| `needs_browser` | The step needs a real click: a POST or script search form, or a pager driven by JavaScript. |

## Interface for the server

`web_tools.register_tools(tools)` registers one action on a browser-use `Tools` object:

```
web_search(query: str (1 to 200 chars)) -> str
```

It calls the Tavily Search API (`api.tavily.com/search`) from the server process and returns ten results as plain text: title, URL and snippet per hit. Failures come back as text the model can act on, such as `Web search failed (rate_limited): ...`. The function returns `False` and registers nothing when `TAVILY_API_KEY` is not set. Error messages never repeat the key.

The key is not in the REPL worker's environment, because the worker inherits only an allowlist of variables. The worker can still read files, and `.env` in the project folder holds this key next to the Gemini key. Nothing in this package keeps agent code away from that file. See [Host the service](../../../docs/how-to/host.md#before-you-invite-students).

1,000 searches a month are free. After that they fail with the kind `used_up` until the next month. See [the decision](../../../docs/decisions/web-search.md).

## Integration

The worker starts with `python -P`. [`app/research/run.py`](../../research/run.py) puts `app/tools/` on the worker's `PYTHONPATH` before it starts the agent. The worker finds the readers there, and it does not find `app`. Each run keeps its own working directory.

[Public search](../../research/search/public_search.py) already searches the web when `TAVILY_API_KEY` is set. It takes what Tavily cannot answer to our own SearXNG server, through `searxng_search` in [searxng.py](searxng.py). See [the decision](../../../docs/decisions/searxng.md). Registering the standalone `web_search` action here would duplicate that route and bypass the search history.

### Dependencies

`pyproject.toml` pins two packages for this reader:

| Package | Use | License |
|---|---|---|
| `trafilatura==2.3.1` | Main text as markdown. Brings `lxml` and `courlan`. | Apache-2.0 |
| `w3lib==2.6.0` | Character sets the way browsers detect them, cp949 included. Brings `frostwork`. | BSD-3-Clause |

`tables.py` adapts the merged-cell algorithm of html-table-takeout 1.1.2 (MIT, notice kept in the file) to lxml. `httpx` and `lxml` are pinned there too.

## How pages are read

**Character sets.** Bytes decode by BOM, HTTP header, `<meta>`, valid UTF-8, then a guess from the bytes and the domain, as Firefox does. An undeclared page on a `.kr` site decodes as cp949. Search URLs encode the query in the page's character set, so a cp949 board receives cp949.

**Main text.** trafilatura picks the content and writes markdown with headings, lists, bold labels and tables. Before that, links become absolute and merged table cells are copied into every cell they cover, so a row reads complete.

**Tables the main text leaves out.** trafilatura sometimes discards a list page's table. The real `notice_aca` board lost its whole 50-row list this way. Every data table outside navigation and footers whose words are not already in the main text is added after it as `Table i` sections. Each section holds whole rows and repeats the header. `i` is the index in `p.tables`.

**Pictures.** The reader preserves original HTML image addresses and inserts `[image i]` markers in article order. Chrome supplies its selected image for responsive pictures. URLs can contain parentheses or have no file extension. Short posts with pictures flag `p.images` for further reading.

**Layout tables.** Older pages lay out the whole page with `<table>`. A table that wraps other tables, has `role="presentation"`, or holds headings, menus, forms or iframes without any `<th>` or caption is treated as layout. It is read as plain blocks, so its headings and lists stay headings and lists, and it is not listed in `p.tables`.

**Merged cells.** Copies of merged cells stop at 100,000 characters per table. Past that, a table keeps its spans unexpanded, so a few hostile `rowspan="0" colspan="50"` cells cannot grow an 11 KB page into megabytes.

**URLs.** Every URL is percent-encoded as a browser sends it: the path in UTF-8, the query in the page's character set. A file named `장학금 신청서.hwp` and a cp949 query such as `?sca=장학` both open. `fetch_page` encodes a URL typed with Korean or spaces the same way.

**Links.** The reader labels links by their location on the page. The `file` flag is a hint based on a filename, `download` attribute or explicit download action. The document reader verifies the downloaded bytes. Script links retain their `javascript:` call, including calls found in `onclick`.

**Pager.** Numbered links are compared: the URL pattern whose number matches the link text on at least two links becomes `url(n)`. Text beside the number, such as gnuboard's hidden `페이지`, is ignored. This covers query parameters, path segments and `javascript:fn_page(3)` calls. The current page comes from `aria-current`, an `on`/`active`/`current` class, the unlinked number, or the URL. It is looked for only inside the first run of page links, so a second pager for phones or a numbered list beside it cannot be mistaken for it.

**Search forms.** A form qualifies when it has exactly one visible text field and nothing that writes data (no password, file or textarea). Hidden fields, selected options and checked boxes keep their values. A search box outside any form, and a form whose action is a `javascript:` call, are listed as `script` forms.

**Popups and frames.** In the browser, `current_page` also records frames and elements drawn over the page that cover at least 4% of the viewport. A same-origin frame comes with its HTML and its current address, which differs from its `src` after navigation inside it. A frame that was not read says how to read it: `fetch_page` for the same site, `iframe_target` for another site.

**Damaged input.** A page in UTF-16 decodes. A half emoji left by page script becomes U+FFFD instead of an error.

## Limitations

- `fetch_page` uses the worker's `http_get`, which returns only the body. After a redirect, links resolve against the URL that was asked for, not where the server sent it. `current_page` has no such problem.
- `fetch_page` refuses local and private addresses in the URL it is given, but `http_get` follows redirects without checking them unless the server sets a browser-use domain policy, and the browser itself can open local addresses. The real guard is a domain policy that refuses `localhost` and private ranges for both the browser and `http_get`. The server does not set one today. `app/research/run.py` gives the browser a list of forbidden sites (`NOT_FOR_BROWSER`), and that list names no local address.
- trafilatura can drop a page's first heading when a long list follows it. This happens with plain `<div>` pages too.
- trafilatura's time grows with page size: a 1 MB page of 40,000 paragraphs takes about 13 s. BUFS pages are 30 to 90 KB and read in about a second.
- Lists that are not tables, such as card grids, can still be dropped from the main text. Their links remain in `p.links` with `area='page'`.
- Words inside images and attachments are not read here. The image and document blocks own those. `fetch_page` refuses files with `not_html`.
- A static read cannot see CSS. Text of a popup that CSS hides can appear in the main text, such as `팝업닫기` on BUFS pages. Collapsed accordion content is kept on purpose, because it is often the answer.
- "Load more" buttons, infinite scroll, POST search forms and script-driven pagers need the browser: click, then `current_page(js)` again.
- Cross-origin iframes are read through their own target: `wt.current_page(js, target_id=iframe_target(...))`.
- Section sizes count characters, not tokens. Korean text costs roughly one token for one to two characters.
- Dates stay as the page writes them. Nothing reinterprets `26-12-01`.
- Login pages get a note and nothing else. Content behind a login is out of scope.
- `web_search` gives the ten best pages that Tavily finds. There is no second page.

## Tests

```
uv run pytest tests/tools/test_web_tools.py
```

The offline tests use local HTML fixtures and mocked Tavily responses. Seven tests run in headless Chrome against a local HTTP server, including a check of the browser's selected image. See the [review of the three readers](../../../docs/archive/evaluation/block-2b-review.md) for results.

An independent review of the code reported 15 problems. Thirteen are fixed, each with a regression test except the frame address, which only a navigation inside a live frame shows: URL encoding, merged-cell size, three slow paths (table checks, section splitting, a markup regex), the pager's current page with two pagers, repeated table headers, `javascript:` search forms, half emoji, frame advice and frame addresses, layout tables, output caps, forwarding pages, and UTF-16. The two redirect problems are listed under Limitations, because their fix belongs in `http_get` and the server's domain policy.

The tools were also checked by hand against the live public site, read-only. The `notice_aca` board read as 5 sections with all 50 posts, 51 main links, 2 search forms and a pager to page 23. A picture-only post produced the picture note and 4 image URLs. A text post read in 2 sections with its PDF attachment marked as a file. Headless Chrome through `current_page` gave the same results.
