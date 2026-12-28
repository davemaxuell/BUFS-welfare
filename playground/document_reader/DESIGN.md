# Document reader design (Block 2B.2)

[README](README.md) · [Vision reader](../vision_reader/README.md) · [Web tools](../web_tools/README.md)

## Problem

Notice posts on bufs.ac.kr attach the documents that hold the answers: HWP application forms, HWPX announcements, PDF plans and
manuals, XLSX course lists and ZIPs of forms. On 2026-12-19, 39 recent notices carried 22 files: 8 HWP, 6 PDF, 5 XLSX, 2 ZIP,
1 HWPX and no DOCX. The research agent needs their text in reading order, with structure and a location it can cite, and it needs
to know which parts only an image shows so it can pass them to `read_image` instead of guessing.

Constraints:

- No Python library reads BUFS HWP correctly. kordoc (npm, MIT, Node 20+) was the only engine that passed all real HWP and HWPX
  files, so this block depends on Node and on one exact kordoc version, 4.25.106. kordoc has one maintainer and published 409
  versions in nine months.
- kordoc drops what XLSX citations need: A1 coordinates, hidden flags and number formats. openpyxl keeps them.
- kordoc runs OCR by default and, on Windows, starts Hancom Office through COM for DRM and distribution documents. Both must stay off.
- The agent reads through `print()` in browser-use's REPL worker, where every character costs tokens. `web_tools` already taught it
  `print(p)`, `p.read(i, j)`, `p.find(w)` and `p.tables[i]`.
- `research_memory.Note.location` holds at most 160 characters. `vision_reader`'s `label` holds at most 80.
- `http_get` returns `str` when a body decodes as UTF-8, else `bytes`.
- Shared Python dependencies live in `browser-use/pyproject.toml`, which other blocks also edit. This block lists its own in
  `requirements.txt` and leaves that change to be coordinated.

## Usage (caller's view)

The agent, in a Python cell, after `p = wt.fetch_page(http_get, notice_url)`:

```python
import document_reader as dr

link = [l for l in p.links if l.file][0]
d = dr.read_document(http_get(link.url), link.url, link.text)
print(d)
```

```
<document-content>
2027년 제14회 재중구장학회 장학생 선발공고.hwpx · HWPX · 12 pages
url: https://www.bufs.ac.kr/bbs/download.php?bo_table=notice_sch&wr_id=828&no=0
Outline (print(d.read(i))):
  0  p.1  공고 제2026-961호
  1  p.1  2027년도 (재)중구장학회 장학생 선발 공고 > ① 신청접수
  2  p.2  2027년도 (재)중구장학회 장학생 선발 공고 > ② 신청자격
  ...
Tables 18 (d.tables[i]) · Links 2 (d.links) · Visuals 0
## 0 공고 제2026-961호 · p.1
...whole sections until 3,000 characters...
</document-content>
```

```python
print(d.read(2, 3))                  # whole sections, each headed by its location
print(d.find('지급액'))               # 'section 3 (p.2): ❍ 지 급 액 : ...'  spaces ignored when matching
d.sections[2].location               # '2027년 제14회 재중구장학회 장학생 선발공고.hwpx, p.2, 2027년도 ... > ② 신청자격'

c = dr.read_document(http_get(u), u, '[붙임1] 최종 개설 교과목 목록.xlsx')
print(c.tables[0])                   # row numbers and column letters, so each value has an A1 address
print(c.tables[0].read(41, 80))      # more rows, numbered as in the sheet

m = dr.read_document(http_get(u), u, '시스템매뉴얼멘토용.pdf')
print(m.visuals)                     # '8  pictures  p.9  ...' one line each, grouped by reason when long
path = m.visuals[8].save()           # 'downloads/visuals/3f9a1c22d0-p9.png'
# then the read_image action with path, m.visuals[8].source_url and m.visuals[8].label

z = dr.read_document(http_get(u), u, '제출서류 양식.zip')   # an Archive
print(z)
f = z.open(2)
```

Server or test code can read a visual directly:
`await reader.read(v.image_bytes(), ImageSource(url=v.source_url, label=v.label))`.

Every failure raises `dr.DocumentError` with `.kind` (`unsupported`, `encrypted`, `malformed`, `limit` or `engine`) and a `.detail`
that says what happened and what to do next.

## Shape

```
document_reader/
  __init__.py       read_document (the only routing), AGENT_GUIDE, exports
  _model.py         Loc, Block, Extract (internal); Section, Table, Link, Visual, Document, Member, Archive, DocumentError;
                    sectioning, rendering, location and label strings
  _sniff.py         format from bytes, OLE2 stream names, ZIP limits and cp949 names, macro note
  _kordoc.py        HWP, HWPX, DOCX and PDF text: one Node process per document; translate() turns kordoc JSON into an Extract
  _pdf.py           pypdfium2: page facts, classify(), link annotations, page rendering
  _xlsx.py          openpyxl: sheets with A1 coordinates, hidden flags, formats, merges, comments, links, pictures
  _pptx.py          standard library: slides in presentation order, shapes in reading order, tables, charts, notes, pictures
  node/             bridge.mjs, package.json, package-lock.json (kordoc 4.25.106 exactly)
  requirements.txt  openpyxl, pypdfium2: the only list of this block's Python dependencies
  fixtures/         real BUFS attachments and synthetic edge cases, with their sources in fixtures/README.md
```

**Data first.** Every engine returns the same `Extract`: blocks in reading order (`heading`, `text` or `table`), each with a `Loc`,
plus tables, links, visuals, notes and a page count. `Document.build` is the only place that cuts sections, fills heading paths,
renders tables and writes location strings, so those rules exist once (per model-the-domain). The agent's access patterns are all
derived from that list. A section is a slice of blocks, an XLSX sheet is a heading, and a visual is a numbered marker in the text.

**A section has exactly one location.** A new section starts at every heading, at every page change, at every sheet, and when the
text passes 2,500 characters. A table larger than that is split by whole rows with its first row repeated. So a citation is never a
range, and reading a page means reading the sections the outline lists for it. There is no separate page reader.

**`Loc.page` holds only a page the file stores.** It is set for every PDF page. For HWP and HWPX it is set only when kordoc reports
`metadata.pageMode == 'layout'`, which means Hancom's own layout cache gave the page. Otherwise the citation is the heading path and a
note says page numbers were not stored. DOCX never has pages. XLSX cites the sheet and the A1 range of the rows a section covers.

**Location and label strings are derived, with hard caps.** `str(Loc)` is `name, p.N, heading > path` or
`name, sheet S, A18:O45`, at most 160 characters. The file name is shortened in the middle, keeping its extension, and the heading
path loses its outer parts first. A visual's label is `p.4 of name`, `image 2 (p.1) of name` or `image 1 (sheet S, D4) of name`,
at most 80 characters.

**Format is sniffed from bytes before any parser runs** (per boundary-discipline). kordoc reads a plain ZIP as HWPX and an encrypted
DOCX as an unknown OLE2 file, so `_sniff.detect` decides first, and a kordoc `fileType` that disagrees becomes `malformed`.

- `%PDF-` in the first 1 KB is PDF.
- OLE2 (`D0 CF 11 E0`): stream names are stored as UTF-16LE in the directory, so a byte search is exact enough without olefile.
  `EncryptionInfo` or `EncryptedPackage` is an encrypted DOCX, XLSX or PPTX. `FileHeader` is HWP 5. `WordDocument`, `Workbook` or
  `PowerPoint Document` is a legacy Office file and `unsupported`, with advice to save it as DOCX, XLSX, PPTX or PDF.
- `HWP Document File` at the start is HWP 3, which kordoc reads.
- ZIP: declared sizes are checked first. A `mimetype` of `application/hwp+zip` is HWPX. `[Content_Types].xml` with
  `word/document.xml` is DOCX, with `xl/workbook.xml` is XLSX, with `ppt/presentation.xml`
  is PPTX. Anything else is an archive.
- PNG, JPEG, GIF, BMP and WebP magic is an image, which becomes a document with one visual.
- Anything else is `unsupported`, naming what the bytes look like, such as an HTML error page, plain text or an empty body.

**kordoc runs as one Node process per document,** through `node/bridge.mjs`, which reads raw bytes on stdin and writes one JSON object
on stdout. About 2 s of start-up buys no lifecycle code. A hang is a subprocess timeout, a memory blow-up hits
`--max-old-space-size`, and concurrent calls share nothing. The bridge pins the safety options in one place: `ocr: false`,
`hancomFallback: false`, `formulaOcr: false`, and `charts: true` so chart values come out as tables. Python starts it with a minimal
environment of `PATH`, `SYSTEMROOT`, `TEMP`, `TMP`, `KORDOC_OFFLINE=1` and `KORDOC_NO_HANCOM=1`, in a fresh temporary directory.
kordoc's library returns image bytes as `Uint8Array`, which `JSON.stringify` writes as `{"0":255,...}`, so the bridge base64-encodes
`images[].data`, deletes block `imageData`, and drops `markdown` and `pages` because Python renders from blocks.

`_kordoc.translate` is a pure function from kordoc's JSON to an `Extract`, and kordoc's wire format never leaves `_kordoc.py`.

- Heading, paragraph and list blocks become `Block`s. A list keeps its own label, such as `1.` or `가)`. `footnoteText` is appended as
  `[footnote: ...]`, and memos are attached after their `blockIndex` as `[memo: author: ...]`.
- A table becomes a `Table`. kordoc's grid has a cell per position with `''` under spans. The spanning cell's text is copied into
  every cell it covers, capped at 100,000 copied characters per table, and the spans are kept in `merges`. A nested table stays as the
  cell's flattened text.
- `![image](image_NNN.ext)` in any text, including cell text, becomes `[visual n]`. The matching `images[]` entry becomes a
  `Visual(reason='embedded_image')`. Pictures under 48 px on both sides are counted in a note instead.
- `[text](url)` in text becomes a `Link` at the block's location. kordoc's autolinker can swallow text after a bare URL
  (`http://lll.bsjunggu.go.kr%29에`), so a URL is cut at the first `%29` with no `%28` before it, or at the first non-ASCII character.
- Warnings become English notes with their page. Unknown codes appear as `kordoc CODE: message`. `NEEDS_OCR` and `pageQuality` are
  dropped, because `_pdf.classify` alone decides which PDF pages are visuals.

| kordoc code | `DocumentError.kind` |
| --- | --- |
| `ENCRYPTED`, `DRM_PROTECTED` | `encrypted` |
| `UNSUPPORTED_FORMAT` | `unsupported` |
| `PARSE_ERROR`, `CORRUPTED`, any unknown code | `malformed` |
| `ZIP_BOMB` | `limit` |

**The PDF visual unit is the page.** A screenshot manual page goes to vision with its captions and arrows. `_pdf.classify` is a pure
function of measured page facts:

| Facts | Reason |
| --- | --- |
| under 30 characters and no image or path objects | none: a blank page, counted in a note |
| under 30 characters | `no_text`: a scan, a screenshot page or a vector drawing |
| 30% or more of the characters are U+FFFD, private-use or control characters | `unreadable_text`: the text is extracted but wrong |
| image objects cover 30% or more of the page | `pictures`: the text is extracted, and the pictures may hold more |

A flagged page's text, if any, is still extracted. Smaller pictures on unflagged pages are counted per page in one note. A PDF where
no page in the range has any character never starts Node. Pages render only when `save()` or `image_bytes()` asks, at 2,400 px on the
long side, inside `vision_reader`'s 20 MB and 60 MP limits. `save()` names the file from the document's SHA-256 and the visual's
position, so saving twice writes the same file (per make-operations-idempotent).

**XLSX goes through openpyxl,** never in read-only mode, because read-only mode loses merged ranges. Each sheet becomes a level-1
heading block, titled with the sheet name plus `(hidden sheet)` when its state is `hidden` or `veryHidden`. The sheet's used range,
with fully empty edge rows and columns trimmed, becomes one table. The workbook loads twice. `data_only=False` finds formula cells and
`data_only=True` gives their cached values. A formula with no cached value shows its formula text with a note. Values appear as Excel
shows the common formats: ISO dates and times, percent formats as percent, `#,##0` with separators and whole floats without `.0`.
Other custom formats show the stored value. Merged ranges are filled across their cells. Hidden rows and columns are printed with
`(hidden)` and never dropped. Comments follow the table as `C5 (author): ...`, hyperlinks become links at their cell, and pictures
become visuals at their anchor cell. `keep_vba=False` and `keep_links=False`.

**PPTX is read with the standard library.** A slide is a page, numbered by `sldIdLst` in `ppt/presentation.xml`, not by file
name. Each slide starts with a level-1 heading, its title or `슬라이드 N`, so it never sits under the title of the slide before. The
other shapes follow from top to bottom, and those whose tops are within a quarter inch from left to right. A placeholder without a
position takes it from the layout or the master. Tables and cached chart values become `Table`s. The speaker's notes follow under
`[발표자 메모]`. A hidden slide is marked `(hidden slide)` and named in a note. A picture that is on more than half of the slides, and
on at least three, is taken for a logo and only counted. XML with a document type is refused, and any other failure to parse is
`malformed`.

**Printed text is fenced as untrusted.** Every string the agent prints is wrapped in `<document-content>`, with `<` and `>` from the
file written as `‹` and `›`, the convention `vision_reader` uses.

**Nothing in a file runs.** kordoc never runs HWP scripts. Every BUFS HWP carries `Scripts/DefaultJScript`, which Hancom writes on
every save, so it is not reported. openpyxl does not run VBA, and a `vbaProject.bin` part is reported in a note. pdfium opens without a
form environment, so PDF JavaScript never runs.

**Limits** are one constant each, next to its owner:

| Limit | Value | Owner |
| --- | --- | --- |
| Input size | 50 MB | `__init__` |
| PDF pages per call | 300; `read_document(..., pages=(first, last))` reads further | `__init__` |
| kordoc time, heap and output | 120 s, 1 GB, 64 MB | `_kordoc` |
| Embedded pictures | 50 per document, 40 MB in total | `_kordoc` |
| ZIP | 200 members, 200 MB declared, a ratio of 100 per member, one level | `_sniff` |
| XLSX | 200,000 non-empty cells | `_xlsx` |
| PPTX | 300 slides, 20 MB of XML in one part and 100 MB in all, 100,000 table or chart positions | `_pptx` |
| Section, print and table views | 2,500 characters, 3,000 characters, 40 rows | `_model` |
| `find` | 30 lines | `_model` |

A limit reached up front raises `limit`. A limit reached partway gives a note naming what was not read.

**Interface depth.** The agent learns one function, one result type with three reading methods (`read`, `find` and `str`), table
rows and `save()`. Behind it sit format sniffing, two engines, a Node subprocess, page classification, rendering, merge expansion,
number formatting, ZIP decoding and every limit. kordoc's JSON, pdfium objects and openpyxl cells never leave their modules. `pages=`
is the one exposed option, needed only past 300 PDF pages.

**What it does not do.** OCR or any image reading, relevance ranking or keyword filtering (`find` only locates lines), summaries,
passwords (the agent has none to give), `.doc`, `.xls` and `.ppt`, and a second ZIP level.

## Synthesis decision

Four runners sketched this design independently: Opus, Fable, Sonnet and Haiku. All four chose the same engines: kordoc for HWP,
HWPX, DOCX and PDF text, openpyxl for XLSX, pypdfium2 for PDF page facts and rendering, our own Node bridge with one process per
document, and our own small model in the `web_tools` style. That agreement settled the engine question.

The Opus sketch is the base. Its bridge is the only one that turned off `hancomFallback`, and it was the only sketch that measured the
`Uint8Array` image problem, which was confirmed afterwards. Its model and caller surface needed the fewest changes. The cross-judge
(Fable) preferred the Fable sketch for its private modules, single-location sections and Node-free mapping tests. Those three points
were grafted in:

- From Fable: underscore-private modules; one location per section, which removed `Document.page()` and page ranges in `Loc`; a PDF
  with no text layer never starts Node; `translate` as a pure function tested on hand-written kordoc JSON.
- From Haiku: the page-source idea, carried as the `pageMode == 'layout'` rule. No sketch read `pageMode`; the judge caught it.
- From Sonnet: a test that the Node process environment carries no secrets.

Rejected: Sonnet's separate `open_archive` (two ways to open a file), Haiku's string selectors such as `'p3-4'` and eager ZIP parsing,
Fable's per-format kordoc parsers (their option parity with `parse` is unverified), and the DOCTYPE pre-check, because openpyxl and
python's XML stack already refused XXE and billion-laughs files in the survey.

## Tradeoffs accepted

- We accept about 2 s of Node start-up per HWP, HWPX, DOCX or text PDF, in exchange for no worker lifecycle, no shared state and crash
  isolation. A resident worker can replace the subprocess inside `_kordoc.py` later without touching callers.
- We accept Node plus two Python dependencies in exchange for A1-citable spreadsheets and page-level vision handoff.
- We accept that PDF pictures are not handed over one by one. A page with a large picture is sent whole.
- We accept a byte search for OLE2 stream names instead of olefile.
- We accept loading an XLSX twice, so that an uncached formula shows as a formula instead of a blank.
- We accept that HWP pages without a layout cache, and all DOCX files, are cited by heading only.
- We accept full table grids with merged text repeated, which costs tokens on wide merges, in exchange for rows that read complete
  when printed alone.
- We accept that pypdfium2 and openpyxl run inside the agent's process, bounded by the size, page and cell caps but not by time.

## Alternatives considered

- kordoc for every format. One translation path, but hidden sheets appear without a flag, A1 addresses are lost and PDF pages cannot be
  rendered. Rejected on fidelity.
- A resident kordoc worker, through kordoc's PyPI SDK or our own server. 80 to 190 ms per call instead of 2 s, but it needs start-up,
  health checks, crash restarts and per-request timeouts in the agent's process. Not needed at one attachment per agent step.
- A thin wrapper that returns kordoc's blocks. Less code, but callers would learn kordoc's wire shape and XLSX facts would need a
  second shape. Rejected as information leakage.
- docling-core's `DoclingDocument` as the model. Rich provenance, but a large dependency and a surface the agent never uses.
- An all-Python stack with unhwp for HWP. No Node, but no HWP 3, no distribution documents and no page numbers.

## Implementation reconciliation

Accepted deviations from this design, each with its evidence from the implementation run on 2026-12-19.

- **`pypdfium2==5.15.0`, not 5.15.2.** `browser-use/pyproject.toml` freezes uploads at `exclude-newer = 2026-11-09T09:48:30Z`, and 5.15.2 was published at 15:32 UTC that day. uv refuses it and resolves 5.15.0. All results in the README were measured on 5.15.0.
- **kordoc keeps repeated header and footer lines.** The bridge passes `removeHeaderFooter: false`. kordoc's default removed every line of a generated three-page PDF whose pages each held one line at the same position (`HIDDEN_TEXT_FILTERED`, 3 elements). A footer can carry a date or a phone number, and dropping it breaks "preserve original information".
- **`PICTURE_COVER` is 0.15, not 0.30.** The per-page facts of doc15 (README) show screenshot pages with 33 to 48 characters at cover 0.18 to 0.25 (pages 14, 38, 68, 70) that 0.30 missed, and real text pages at cover 0.05 or less. 0.15 sits in that gap.
- **URL repair cuts only at `%29`.** The design also cut at the first non-ASCII character. The only measured failure is `%29` (doc20), and a non-ASCII cut would break a legitimate Korean path such as `https://x.kr/한글/파일.pdf`. When a link's text equals its target, the cut-off tail moves after the link as plain text.
- **kordoc's `SKIPPED_IMAGE` warnings are ignored for PDF.** doc15 produced 78 notes and doc14 15, one per screenshot, which the page-level visuals already say. The per-reason page notes of the design are dropped for the same reason: the printed header already groups visuals by reason and page range.
- **More failure codes.** kordoc's `ErrorCode` type (index.d.ts) also has `DECOMPRESSION_BOMB` and `OUTPUT_TOO_LARGE`, which map to `limit`, and `MISSING_DEPENDENCY`, which maps to `engine`. `EMPTY_INPUT` cannot arrive because `_sniff` rejects an empty body first.
- **The bridge does not call `process.exit`.** Node 24 on Windows aborted with a libuv assertion (`async.c`, `UV_HANDLE_CLOSING`) at exit on a DOCX when `process.exit(0)` ran in the write callback. Letting the process end by itself exits 0 on every fixture.
- **kordoc's picture limits apply to PDF only.** `maxImages` and `maxImageBytes` are PDF options, so the 50-picture and 40 MB caps for HWP, HWPX and DOCX are enforced in `translate`, and `_xlsx` shares the constants from `_model`.
- **Horizontal merges print blank.** `Table.cells` holds the merged text in every covered cell, as designed, but printed views repeat it only down a merge. Repeating a 15-column title row 15 times costs tokens and adds no completeness.
- **An XLSX table repeats its column letters, not its first row, when it splits.** A sheet's first row is usually a merged title, and the column letters are what a part needs to stay citable.
- **No `title` on `Document` or `Extract`; `sheets` added.** Metadata titles are template leftovers (doc21 says `법령안(일부개정_법률)`) and the file name is the title. A `sheets` tuple gives the header its sheet count and marks hidden sheets.
- **`Archive` holds an `_open` closure instead of `_data`,** and `Member.format` comes from the file name, so listing a ZIP reads no member. `open(i)` sniffs the bytes.
- **Headings in printed paths use `›`.** The fence writes every `>` from a file as `›`, so the outline uses it as its own separator. `Loc.__str__` keeps ` > `, because a location is a citation string and not a printed view.
- **Two headings in a row make one section.** `Section.path` is the last one's path and `Section.text` holds both. This is the rule of `web_tools` and it keeps a heading from standing alone.
- **A section without a heading takes its title from document text, never from a `[visual n]` marker.** A screenshot page's marker was its title, so `print(d)` showed it three times per page and the manual doc15 printed 5,607 characters. Its title is now the page's own text or empty, and doc15 prints 4,420.
- **`Link` and `Visual` carry a `block` index** so `Document.build` can give each the heading path of its block. It is internal and left out of `repr` and equality.

## Open questions and risks

- kordoc's HWP fidelity beyond the 9 HWP and HWPX files tested. Should a kordoc upgrade wait for a rerun of the 22-file BUFS check?
- The classification thresholds (30 characters, 15% picture cover, 30% garbled) are set from doc14, doc15, doc18 and doc19. The README
  reports the per-page numbers so they can be tuned.
- Who installs `node/node_modules` on a server? This block never installs anything. It fails with `engine` and prints the command.
- The server owner decides when to add `AGENT_GUIDE` to the agent's system prompt and `requirements.txt` to `browser-use/pyproject.toml`.

## Status

Implemented. [README.md](README.md) holds the interface, the integration steps, the limits and the test results of 2026-12-19.
