# Document reader

`document_reader` turns a downloaded attachment into cited, structured text for the research agent. It reads PDF, HWP, HWPX, DOCX, XLSX and PPTX files, and ZIPs of them. It keeps headings, lists, tables, links and reading order, and every section carries a place the agent can cite: a page, a sheet and cell range, or a heading path. Pages and pictures that only an image can show are marked and handed to `vision_reader`. The reader makes no model calls, summarizes nothing and filters nothing by keyword. [DESIGN.md](DESIGN.md) explains why it works this way.

## Read a document from Python

```python
import document_reader as dr

link = next(link for link in p.links if link.file)   # p = wt.fetch_page(http_get, notice_url, check_id=1)
d = dr.fetch_document(http_get, link.url, link.text, referer=p.url, check_id=1)
print(d)                                            # outline, counts, notes, first 3,000 characters
print(d.read(2, 3))                                 # whole sections, each headed by its place in the file
print(d.find('지급액'))                              # lines that contain it, spaces ignored
d.sections[2].location                              # '2027년 ... 선발공고.hwpx, p.2, 2027년도 ... > ② 신청자격'

c = dr.read_document(http_get(u), u, '[붙임1] 최종 개설 교과목 목록.xlsx')
print(c.tables[0].read(41, 80))                     # rows numbered as in the sheet, columns lettered

path = d.visuals[8].save()                          # 'downloads/visuals/3f9a1c22d0-p9.png'
```

`fetch_document(http_get, url, name=None, *, check_id=None, referer=None, pages=None)` downloads and reads an attachment. A same-origin notice can supply the referrer. If the worker receives HTML, it checks whether the public notice sets a session cookie and retries the file once in that anonymous session. The retry follows no redirects, respects worker domain restrictions and discards cookies afterward. The playground records the HTML failure and any recovered file under the goal check.

`read_document(data, url, name=None, *, pages=None, check_id=None)` accepts bytes or a UTF-8 string already in hand. The name defaults to the last segment of the URL. The bytes determine the format. Use `pages=(first, last)` for a PDF range. A call reads up to 300 pages and reports any pages left.

A ZIP returns an `Archive`. `print(a)` lists its files, and `a.open(i)` reads one as a `Document` named `<zip>/<member>`.

| Type | Fields and methods |
| --- | --- |
| `Document` | `name`, `url`, `format` (`pdf`, `hwp`, `hwpx`, `docx`, `xlsx`, `pptx`, `image`), `page_count` (`None` when the file has no stored pages), `sheets`, `sections`, `tables`, `links`, `visuals`, `notes`, `text`, `read(*i)`, `find(words)`, `str(d)` |
| `Section` | `n`, `title`, `path` (heading path, outermost first), `text`, `loc`, `location` |
| `Table` | `n`, `cells`, `merges`, `location`, `read(first, last=None)`, `str(table)`. XLSX tables also have `first_row`, `first_col`, `hidden_rows`, `hidden_cols` |
| `Link` | `text`, `url`, `location` |
| `Visual` | `n`, `reason`, `label`, `source_url`, `mime`, `location`, `save(folder='downloads/visuals')`, `image_bytes()` |
| `Archive` | `name`, `url`, `members`, `notes`, `open(i)`. A `Member` has `n`, `name`, `size`, `format`, `note` |
| `DocumentError` | `kind`, `detail` |

`Document`, `Section` and `Table` guarantee the following:

- A section has exactly one location. A new section starts at every heading, at every page change, at every sheet, and when the text passes 2,500 characters. A table that does not fit is cut by whole rows, and each part repeats the table's header.
- A page appears in a location only when the file stores it. Every PDF page has one. An HWP or HWPX file has pages when Hancom saved its layout cache (`pageMode` is `layout`), and its sections are cited by heading otherwise, with a note. A DOCX has no pages. A PPTX page is the slide's number in the order of the presentation. An XLSX cites `sheet S, A18:O45`.
- `location` is at most 160 characters, the limit of `research_memory.Note.location`. The file name is shortened in the middle and keeps its extension, and the heading path loses its outer parts first. A visual's `label` is at most 80 characters, the limit of `vision_reader`.
- A merged cell's text is repeated in every cell it covers. Printed views repeat it down a merge but not across it, which would only cost tokens. `cells` always holds the full grid.
- XLSX rows and columns that are hidden are printed with `(hidden)` and never dropped. So are hidden sheets. A formula with no stored result shows its formula, with a note.
- `str(d)`, `d.read(...)`, `str(table)`, `table.read(...)`, `d.find(...)` and `print(d.visuals)` are the printable views. Each is wrapped in `<document-content>`, and every `<` and `>` from the file is written `‹` and `›`, the convention of `vision_reader`. `d.text` is raw and for code.
- `find` only locates. It returns at most 30 lines as `section 4 (p.2): ...`, ignores spaces and case, and never ranks, drops or rewrites anything.

`Visual.reason` says why a picture needs vision.

| `reason` | Meaning |
| --- | --- |
| `no_text` | A PDF page with under 30 characters and something drawn: a scan, a screenshot page or a vector drawing |
| `unreadable_text` | A PDF page where 30% or more of the characters are U+FFFD, private-use or control characters: the text is extracted but wrong |
| `pictures` | A PDF page where images cover 15% or more of the page: the text is extracted, and the pictures may hold more |
| `embedded_image` | A picture inside an HWP, HWPX, DOCX, XLSX or PPTX file, at least 48 px on a side |
| `image_file` | The attachment is an image file |

A PDF visual is the whole page, so the reader sees captions and arrows with the screenshot. The page text, if any, is still extracted, and `[visual n: p.9, no text layer]` marks the page in the text. In other formats `[visual n]` marks the place of the picture, even inside a table cell.

| `DocumentError.kind` | Cause |
| --- | --- |
| `unsupported` | A format that is not read: `.doc`, `.xls`, `.ppt`, ODF, an HTML error page, plain text, an empty body |
| `encrypted` | A password-protected PDF, HWP, HWPX, DOCX, XLSX or PPTX, or a DRM document. The agent has no password |
| `malformed` | A damaged or truncated file, or one whose bytes disagree with their own format |
| `limit` | Over 50 MB, a ZIP bomb or a ZIP over 200 MB declared, a read that took over 120 s or 1 GB of memory, an output over 64 MB |
| `engine` | Node.js or kordoc is missing or failed. The detail holds the install command |

## Supported formats

| Format | Engine | What it keeps | What it does not |
| --- | --- | --- | --- |
| HWP 5 and HWP 3 | kordoc | Headings, lists, tables with merges, footnotes, memos, links, embedded pictures, pages from the layout cache, distribution documents | OCR, text inside pictures, scripts (never run) |
| HWPX | kordoc | The same, and page numbers from the layout cache | The same |
| DOCX | kordoc | Headings from outline levels, list labels such as `1.` and `가)`, tables with merges, links, footnotes, comments, text boxes, tracked insertions, embedded pictures | Page numbers (Word stores none), macros (reported, never run) |
| PDF | pypdfium2 for pages, kordoc for text | Text in reading order, headings, tables with merges, link annotations, a page number on every block, whole pages as visuals | Text in scans and screenshots, which goes to vision |
| XLSX | openpyxl | A1 addresses, merges, hidden sheets, rows and columns, dates, percent and thousands formats, formula results, comments, links, pictures | Charts and chart data, other custom number formats (shows the stored value), macros |
| PPTX | the standard library | Slides in presentation order, the title first and then shapes from top to bottom and left to right, groups, bullets and numbers, tables with merges, chart values, SmartArt text, links, speaker's notes, hidden slides (marked), pictures | Review comments, video, sound, embedded objects, EMF and WMF pictures, text on the layout or master, macros |
| ZIP | zipfile | A list of its files, with names decoded from cp949 or UTF-8, then each file opened on request | A ZIP inside a ZIP |
| PNG, JPEG, GIF, BMP, WebP | none | One `image_file` visual | Reading it |

kordoc runs with OCR, formula OCR and the Hancom Office fallback off, and `KORDOC_OFFLINE=1`, so it makes no network call and starts no program. A scanned PDF never starts Node.

## Let the agent read documents

The launcher installs the Python dependencies from `browser-use/uv.lock`. The server makes the reader importable in the browser worker.

1. **Install the Node package once per checkout.** Node.js 20 or later must be on `PATH`, then run this in `playground/document_reader/node`:

   ```
   npm ci --omit=optional --ignore-scripts
   ```

   `package-lock.json` pins kordoc 4.25.106 and its dependencies. The install is about 71 MB. If Node or the package is missing, `read_document` raises `engine` and prints this command.
2. **Verify from playground.** Run the offline tests below. The Python project pins `openpyxl==3.1.5` and `pypdfium2==5.15.0`.

The agent's Python worker keeps `PATH`, so `node` is found. The Node child process gets only `PATH`, `SYSTEMROOT`, `TEMP`, `TMP`, `KORDOC_OFFLINE` and `KORDOC_NO_HANCOM`, so no key or token reaches it.

**How a visual reaches `read_image`.** The worker's working directory is the run workspace. `v.save()` writes a PNG or JPEG under `downloads/visuals/` there and returns the relative path. The name is the first 10 hex digits of the document's SHA-256 plus the page or picture, so saving twice writes one file. The agent then calls `read_image(path, v.source_url, v.label)`. Server or test code can skip the file: `await reader.read(v.image_bytes(), ImageSource(url=v.source_url, label=v.label))`. A rendered page is at most 2,400 px on the long side, which is 0.1 to 1.5 MB on the real files and far inside `vision_reader`'s 20 MB and 60 MP limits. `vision_reader`'s own decoder and tiler accepted a rendered PDF page (4 tiles) and an embedded HWP picture.

## Know the limits

| Limit | Value |
| --- | --- |
| Input size | 50 MB |
| PDF pages per call | 300 (`pages=(first, last)` reads further) |
| kordoc time, heap and output | 120 s, 1 GB, 64 MB |
| Embedded pictures per document | 50, and 40 MB in total |
| ZIP | 200 files listed, 200 MB declared, a ratio of 100 for a file over 1 MB, one level |
| XLSX | 200,000 non-empty cells, 1,000,000 table positions per sheet |
| PPTX | 300 slides, 20 MB of XML in one part and 100 MB in all, 100,000 positions in a table or chart |
| `print(d)` | 3,000 characters of text, 40 outline lines, 12 notes |

A limit reached before reading raises `limit`. A limit reached partway gives a note that names what was not read.

## Know what it does not do

- **Pictures are not read.** The reader makes no OCR and no vision call. A scan, a screenshot page and a picture are handed to `read_image`. Small pictures on PDF pages that have text are counted in a note and not handed over, and a page below the 15% cover threshold is not flagged even if a picture on it matters.
- **Page numbers have gaps.** An HWP file saved without a layout cache has none, so it is cited by heading. kordoc can join text across a page break into one block, and that block is cited on its first page. This happened on a generated three-page PDF with one line per page, and not on any real file. A heading at the foot of a page and the text on the next page form one section, cited on the page of the text.
- **HWP symbol bullets stay as they are.** Circled numbers drawn with Hancom's symbol font arrive as private-use characters, so a heading can read `󰊱 신청접수` where the page shows `①`. The words are intact. The reader does not guess the mapping.
- **A bad link target is repaired in one known case.** kordoc can swallow the text after a bare URL. A target that holds `%29` with no `%28` before it is cut there, so a URL that legitimately ends with an encoded parenthesis loses it. Non-ASCII characters are never cut, because a URL may hold a Korean path.
- **XLSX shows stored values for other custom formats.** Dates, percent, `#,##0` and `0.00` are formatted as Excel shows them. A format such as `0.0"명"` shows the number without its unit.
- **Charts are not read.** A sheet's chart count is in a note. Chart data in HWP, HWPX and DOCX files comes out as tables through kordoc.
- **Passwords are not tried.** The agent has none, so an encrypted file raises `encrypted`.
- **Legacy formats and ODF are not read.** `.doc`, `.xls`, `.ppt` and ODF raise `unsupported` with advice to save them as DOCX, XLSX, PPTX, HWPX or PDF.
- **A slide is read, not drawn.** The order of its text comes from shape positions. Arrows, colors and layout are lost, and a diagram drawn from separate shapes arrives as their words.
- **Node costs about 1 to 2.5 s per HWP, HWPX, DOCX or text PDF.** XLSX, PPTX, scanned PDFs and images do not start Node. Each call is its own process, so calls share nothing.
- **kordoc has one maintainer.** The version is pinned to 4.25.106. A new version needs a rerun of the 22-file check below.
- **pypdfium2 and openpyxl run in the agent's process.** They are bounded by the size, page and cell limits but not by time.
- **Some paths are untested end to end.** No file has `unreadable_text` (the classification is unit tested on measured facts only). No real HWP with a password is committed. The `encrypted` result for password HWP, HWPX and HWP 3 files, and the read of a distribution HWP, were checked once on probe files whose provenance is unrecorded, so they are not committed. The mapping is also tested on hand-written kordoc JSON.

## Test results

Run the offline tests from `playground`:

```
uv run --project ../browser-use --locked python -m pytest -q test_document_reader.py
```

The tests use ten committed fixtures and generated files. They run offline and require Node and kordoc. The [Block 2B review](../../design/block-2b-review.md) records results across all three readers.

- Each real file's key content and location: HWP merges and layout pages, HWPX headings and the repaired link, PDF table merges and pages, the XLSX `C18:C45` merge repeated with sheet row numbers, a picture saved twice to one file, and cp949 ZIP names.
- A scanned PDF becoming `no_text` visuals while `PATH` has no Node, a PDF with a picture page and a link annotation, `pages=`, and `str` input equal to `bytes` input.
- A ZIP with an uncompressed PDF first. The outer ZIP signature takes priority so the remaining files stay accessible.
- DOCX headings, list labels, link, footnote and comment, and XLSX hidden sheet, row and column, formula notes, formats, comments, links, pictures, macros, the cell limit and entity attacks.
- Every error kind, and that no printed view leaves its fence, budget or location limit.
- `translate` on hand-written kordoc JSON: every failure code, page rules, picture limits, link repair, merges, footnotes, memos and warnings.
- That the Node child's environment carries no variable matching `KEY|TOKEN|SECRET|PASSW|CREDENTIAL|AUTH`.

### The 22 real attachments

Run on 2026-12-19 over the 22 files from 39 recent notices, with `read_document` and the file's original name. The scanned PDFs and ZIPs took 0.01 s. Node files took 0.9 to 2.5 s on a quiet machine and up to 6 s while other jobs ran. `str(d)` was at most 4,420 characters, for the 110-page manual, whose 40-line outline of screenshot pages sits on top of the 3,000-character text budget. Every other file printed under 3,750.

| file | format | result | sections | tables | links | visuals | notes |
| --- | --- | --- | --- | --- | --- | --- | --- |
| doc01.xlsx | xlsx | ok | 2 | 1 | 0 | none | 0 |
| doc02.xlsx | xlsx | ok | 6 | 3 | 0 | none | 0 |
| doc03.xlsx | xlsx | ok | 6 | 3 | 0 | none | 0 |
| doc04.xlsx | xlsx | ok | 3 | 2 | 0 | none | 0 |
| doc05.hwp | hwp | ok | 1 | 3 | 0 | none | 0 |
| doc06.hwp | hwp | ok | 2 | 1 | 0 | none | 0 |
| doc07.xlsx | xlsx | ok | 5 | 2 | 0 | none | 0 |
| doc08.zip | zip | ok, 4 HWP files, each opened | 3, 1, 1, 2 | 5, 1, 2, 0 | 0 | none | 0 |
| doc09.pdf | pdf | ok | 5 | 2 | 0 | none | 0 |
| doc10.pdf | pdf | ok | 1 | 1 | 0 | none | 0 |
| doc11.hwp | hwp | ok | 1 | 1 | 0 | 1 embedded_image | 0 |
| doc12.hwp | hwp | ok | 1 | 1 | 0 | 1 embedded_image | 0 |
| doc13.hwp | hwp | ok | 1 | 1 | 0 | 1 embedded_image | 0 |
| doc14.pdf | pdf | ok | 23 | 0 | 0 | 22 no_text | 0 |
| doc15.pdf | pdf | ok | 118 | 2 | 0 | 76 no_text, 25 pictures | 2 |
| doc16.hwp | hwp | ok | 1 | 1 | 0 | none | 0 |
| doc17.hwp | hwp | ok | 1 | 2 | 0 | none | 0 |
| doc18.pdf | pdf | ok | 4 | 0 | 0 | 4 no_text | 0 |
| doc19.pdf | pdf | ok | 4 | 0 | 0 | 4 no_text | 0 |
| doc20.hwpx | hwpx | ok | 27 | 18 | 1 | none | 0 |
| doc21.hwp | hwp | ok | 9 | 10 | 0 | none | 0 |
| doc22.zip | zip | ok, 4 JPG files, each opened | 0 | 0 | 0 | 4 image_file | 0 |

All 22 read without an error. The two notes on doc15 say that page 104 has hidden text left out by kordoc, and that small pictures on eight text pages were not handed to vision. The 2,500-character section cut gives doc15 118 sections for 110 pages, because a page with a table or a long text splits.

### Per-page facts behind the PDF visuals

`_pdf.facts` and `_pdf.classify` on the three PDFs that need vision. Characters are non-space characters in the text layer. Cover is the clipped sum of image boxes over the page area. doc19 matches doc18.

| doc14.pdf (23 pages) | | | | |
| --- | --- | --- | --- | --- |
| **pages** | **reason** | **characters** | **picture cover** | **picture objects** |
| 1 | no_text | 0 | 0.01 | 1 |
| 2 | none (text) | 267 | 0.00 | 0 |
| 3 to 23 | no_text | 0 | 0.00 to 0.73 | 0 to 2 |

| doc18.pdf and doc19.pdf (4 pages each) | | | | |
| --- | --- | --- | --- | --- |
| **pages** | **reason** | **characters** | **picture cover** | **picture objects** |
| 1 to 4 | no_text | 0 | 0.71 | 1 |

| doc15.pdf (110 pages) | | | | |
| --- | --- | --- | --- | --- |
| **pages** | **reason** | **characters** | **picture cover** | **picture objects** |
| 1 to 9, 15 to 18, 20 to 29, 32, 35 to 37, 40 to 43, 46 to 64, 66, 75, 78 to 96, 99, 104, 108 to 110 | no_text (76 pages) | 0 to 29 | 0.01 to 0.61 | 2 to 13 |
| 10 to 14, 19, 30, 31, 33, 34, 38, 39, 44, 45, 65, 67 to 74, 76, 77 | pictures (25 pages) | 31 to 219 | 0.18 to 0.63 | 7 to 16 |
| 97, 98, 100 to 103, 105 to 107 | none (real text) | 53 to 241 | 0.00 to 0.05 | 0 to 12 |

The 15% threshold sits in the gap between the screenshot pages (at least 0.18) and the text pages (at most 0.05). With the first design value of 30%, pages 14, 38, 68 and 70 of doc15 (33 to 48 characters, cover 0.18 to 0.25, 7 to 14 pictures each) were not flagged. Every page of doc14 and doc15 that has under 30 characters is flagged `no_text`, including doc15 pages 99, 104 and 108 to 110, where a few characters sit beside small drawings. Those pages are cheap to send and cheap to ignore.
