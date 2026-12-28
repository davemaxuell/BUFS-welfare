# Fixtures

Ten small files that `tests/tools/test_document_reader.py` reads. The tests generate every other input (scanned and text PDFs, workbooks, ZIPs, a ZIP bomb, truncated copies, a password-protected PDF) so no binary edge case is committed.

## Real BUFS attachments

Public notice attachments, downloaded from bufs.ac.kr on 2026-12-19. The university states no license for them. They are kept as test inputs only, and the project owner decides whether they may stay in a public repository. Each text was checked for personal data. They hold only the names of university staff and officials and the office phone numbers that the notices publish, and blank application forms.

| File | Original name | Source URL | What it exercises |
| --- | --- | --- | --- |
| `doc03.xlsx` | `[붙임1] 2026학년도 동계 계절학기 최종 개설 교과목 목록.xlsx` | `https://www.bufs.ac.kr/bbs/download.php?bo_table=notice_aca&wr_id=1172&no=0` | Three sheets, merged title rows, vertical merges `C18:C45`, a cell comment |
| `doc06.hwp` | `[붙임4]계절학기수강취소신청서.hwp` | `https://www.bufs.ac.kr/bbs/download.php?bo_table=notice_aca&wr_id=1172&no=3` | A form that is one table with merged cells |
| `doc08.zip` | `제출서류 양식지원서, 추천서, 학업계획서 및 지원자 확인서.zip` | `https://www.bufs.ac.kr/bbs/download.php?bo_table=notice_aca&wr_id=1179&no=0` | Four HWP forms in a folder, member names stored as cp949 |
| `doc09.pdf` | `2027학년도 1학기 일반대학원 학석사연계과정 모집안.pdf` | `https://www.bufs.ac.kr/bbs/download.php?bo_table=notice_aca&wr_id=1179&no=1` | A three-page text PDF with headings and tables |
| `doc10.pdf` | `소망이음장학금 점수기준표.pdf` | `https://www.bufs.ac.kr/bbs/download.php?bo_table=notice_sch&wr_id=818&no=0` | A scoring table with row spans |
| `doc11.hwp` | `소망이음장학금 신청서.hwp` | `https://www.bufs.ac.kr/bbs/download.php?bo_table=notice_sch&wr_id=818&no=1` | A form with an embedded picture |
| `doc20.hwpx` | `2027년 제14회 재중구장학회 장학생 선발공고.hwpx` | `https://www.bufs.ac.kr/bbs/download.php?bo_table=notice_sch&wr_id=828&no=0` | A 12-page announcement: headings, 18 tables, a link whose target kordoc swallows |
| `doc21.hwp` | `2.2026 교내외 행사 신고서안전점검용 양식최종.hwp` | `https://www.bufs.ac.kr/bbs/download.php?bo_table=notice_stu&wr_id=1&no=0` | Five pages with page numbers from Hancom's layout cache |

The other 14 attachments of the same sample were read in the 22-file check in `README.md` but are not committed. They were too large, or repeated a shape already covered. No file was dropped for personal data.

## Generated

| File | Source | License |
| --- | --- | --- |
| `korean.docx` | Written by hand as WordprocessingML parts and zipped, for this project. It has a Korean heading, an outline-level heading, a custom style, a list with `1.` and `가)` labels, a table with row and column merges and a nested table, a link, a 4x4 picture, a text box, a footnote, a tracked insertion and deletion, a comment and a header | Created for this project, no third-party content |
| `enc_korean.docx` | `korean.docx` encrypted with msoffcrypto-tool 5's `OOXMLFile.encrypt` using the throwaway password `pw` (agile encryption) | Created for this project |

kordoc 4.25.106 (MIT) reads these files at test time. It is not part of the fixtures.

## Not committed

HWP files with a password, a distribution (배포용) document and an HWP 3 file were read once from probe samples whose provenance is unrecorded. They are not committed. The `encrypted` mapping for them is tested on hand-written kordoc JSON in the same test file.
