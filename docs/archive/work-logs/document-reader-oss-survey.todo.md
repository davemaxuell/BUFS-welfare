# Block 2B.2 OSS survey (Investigation playbook)

- [ ] 1. Route through the **how** skill. For motivation questions, also route through the **why** skill.
  skip: how explores this repo's code; the question is which external projects to reuse. Fan out web research instead.
- [x] 2. Throughput checkpoint stays one line: `throughput checkpoint: n/a, read-only investigation`.
- [x] 3. Produce the `how`-shaped output (Overview / Key Concepts / How It Works / Where Things Live / Gotchas), or a recommendation with a tradeoffs table if the request is a decision between alternatives.
- [x] 4. Apply the **unslop** skill to the reply.

## Task
- [x] HWP/HWPX survey (agent A): kordoc first (Node), unhwp fallback, python-hwpx for HWPX-only
- [x] PDF survey (agent B): pypdfium2 + pdfplumber + pypdf; ODL optional (JVM)
- [x] Unified frameworks survey (agent C): no framework reads BUFS HWP; borrow docling-core model shape
- [x] DOCX/XLSX survey (agent D): openpyxl (+calamine); python-docx + lxml walk; docling-slim alt
- [x] Sample real attachments: 39 recent posts, 22 files = 8 HWP, 6 PDF, 5 XLSX, 2 ZIP (HWP forms; JPG leaflets, cp949 names), 1 HWPX, 0 DOCX. Files in scratchpad/bufs-docs, index in scratchpad/bufs-docs-index.tsv
- [x] Verify load-bearing claims myself: PyPI licenses/dates match; Node 24 + Java 26 present; kordoc npm = 409 versions since 2026-03-28, single maintainer; kordoc doc20 output read
- [x] Write recommendation + tradeoffs table
