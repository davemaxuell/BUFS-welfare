# Block 2B review

19 December 2026 · [Reproducible checks](../output/block_2b_checks.py) · [Earlier search evaluation](search-evaluation.md)

**363 offline checks passed.** The 12 targeted cases now pass alongside 351 playground tests, including five reader integration tests.

| Priority | Reader | Original failure | Verified change |
| --- | --- | --- | --- |
| High | [2B.3 · Images](../playground/vision_reader/_tiles.py#L114) | Colored and faint deadlines were skipped and marked complete. | Only solid-color tiles are skipped. Missing model output leaves a gap. Old cache entries no longer match. |
| High | [2B.1 · Web pages](../playground/web_tools/text.py#L70) | The reader omitted `/image.php?id=20` and cut off `공고(1).png`. | Original URLs survive text extraction, including Chrome's selected image. |
| Medium | [2B.2 · Documents](../playground/document_reader/_sniff.py#L47) | A ZIP starting with an uncompressed PDF could hide the other files. | The reader checks the outer signature first and opens both attachments. |
| Low | [2B.1 · Attachments](../playground/web_tools/links.py#L118) | `/countdown` looked like a download. | File hints rely on metadata and explicit download actions. |

## Verification

The original review found six failures in 12 targeted cases. The [server](../playground/server.py) now supplies the reader import path to the worker. The [locked environment](../browser-use/pyproject.toml) includes the spreadsheet and PDF dependencies.

In headless Chrome, a scripted agent read a local Korean notice, found both posters, opened real HWP and PDF fixtures and saved a page 2 citation. The test temporarily registered the image action. Reading the embedded HWP image twice made one simulated model call. Live OCR accuracy remains untested.

## Integration · Block 2C.3a

The [server](../playground/server.py) now connects all three readers. The [five-step offline test](../playground/test_reader_integration.py) follows a local work-study notice into a scanned PDF, reads the scan twice with one simulated model call and saves a citation. It also checks that the read history survives a restart.

The [live reader evaluation](research-evaluation.md) documents how Gemini handled the real notice, posters and attachment.

## Repeat offline

From `playground` with the [document dependencies](../playground/document_reader/README.md#let-the-agent-read-documents) available locally, run the existing suite and the separate review cases.

```powershell
uv run --project ../browser-use --offline --no-sync python -m pytest -q . ../output/block_2b_checks.py
```
