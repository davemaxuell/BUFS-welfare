"""Reading layer for the browser agent: compact, sectioned views of web pages, plus public web search.

The agent imports this inside its Python cells (browser-use gives it js and http_get); the server registers search.
"""

from .errors import PageError
from .forms import SearchForm
from .links import Link, Pager
from .page import Frame, Overlay, Page, current_page, fetch_page, parse_page
from .panels import Panel
from .search import SearchError, SearchResults, register_tools, tavily_search
from .tables import Table
from .text import Image, Section

AGENT_GUIDE = """\
Reading pages: `import web_tools as wt` in python. Prefer it to writing your own extraction JavaScript.
- `p = wt.current_page(js, check_id=n)` reads the open tab after wait_for_load(). `p = wt.fetch_page(http_get, url, check_id=n)` \
reads a static page without the browser: cheaper, but no JavaScript runs, and after a redirect its links resolve \
against the URL you gave, so read addresses that redirect (short links, a site's root) in the browser.
- `print(p)` shows the title, URL, stated dates, an outline of the main text, counts of links, tables, search forms \
and pages, notes, and up to 3,000 characters of the main text. Then `print(p.read(i, j))` for sections and \
`print(p.find('word'))` to locate lines. Never print whole pages or raw HTML.
- `p.links` items have text, url, area (main, nav, footer, page) and file (attachments). Filter before printing, \
e.g. `print([l for l in p.links if l.file])`.
- `print(p.tables[i])` shows one table with merged cells filled in; `.header`, `.rows` and `.records()` hold the data. \
A list table the main text leaves out (a board's post list) is added to it as sections named `Table i`.
- `[image i]` in the text marks a picture; `p.images[i].url` is its address. When a post is mostly pictures, the \
note says so: its words are only in the images.
- `p.forms[i].url('query')` builds a site's own search URL. `p.pager.next` and `p.pager.url(n)` step through numbered \
list pages. Run a `javascript:` URL with `js(url[11:])` instead of opening it.
- `p.frames`, `p.frame(i)` read iframes; `p.overlays` lists popups drawn over the page.
- `p.panels` lists tabs and disclosures. For a relevant one use `part = p.panel(i, check_id=n); print(part)`. \
It returns a Page with its own read ID. If empty, use p = wt.current_page(js, check_id=n) and pass js=js to \
p.panel on the verified public page. A label alone cannot confirm a fact.
- Failures raise `wt.PageError`: `.kind` is blocked, http, network, not_html, empty, browser, frame or needs_browser, \
and `.detail` says what to do next.
"""

__all__ = [
	'AGENT_GUIDE',
	'Frame',
	'Image',
	'Link',
	'Overlay',
	'Page',
	'PageError',
	'Panel',
	'Pager',
	'SearchError',
	'SearchForm',
	'SearchResults',
	'Section',
	'Table',
	'current_page',
	'fetch_page',
	'parse_page',
	'register_tools',
	'tavily_search',
]
