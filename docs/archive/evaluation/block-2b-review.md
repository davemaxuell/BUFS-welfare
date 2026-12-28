# Review of the three readers

Formerly Block 2B.

19 December 2026 · Reproducible checks · [Earlier search evaluation](search-evaluation.md)

**363 offline checks passed.** The 12 targeted cases now pass alongside 351 playground tests, including five reader integration tests.

| Priority | Reader | Original failure | Verified change |
| --- | --- | --- | --- |
| High | [2B.3 · Images](../../../app/tools/vision_reader/tiles.py), `blank` | Colored and faint deadlines were skipped and marked complete. | Only solid-color tiles are skipped. Missing model output leaves a gap. Old cache entries no longer match. |
| High | [2B.1 · Web pages](../../../app/tools/web_tools/text.py), `_place_images` | The reader omitted `/image.php?id=20` and cut off `공고(1).png`. | Original URLs survive text extraction, including Chrome's selected image. |
| Medium | [2B.2 · Documents](../../../app/tools/document_reader/_sniff.py), `detect` | A ZIP starting with an uncompressed PDF could hide the other files. | The reader checks the outer signature first and opens both attachments. |
| Low | [2B.1 · Attachments](../../../app/tools/web_tools/links.py), `_is_file` | `/countdown` looked like a download. | File hints rely on metadata and explicit download actions. |

## Verification

The original review found six failures in 12 targeted cases. The [server](../../../app/research/run.py) now supplies the reader import path to the worker. The [locked environment](../../../pyproject.toml) includes the spreadsheet and PDF dependencies.

In headless Chrome, a scripted agent read a local Korean notice, found both posters, opened real HWP and PDF fixtures and saved a page 2 citation. The test temporarily registered the image action. Reading the embedded HWP image twice made one simulated model call. Live OCR accuracy had not been tested then. The [live pilot](live-pilot.md) made the first real image reads.

## Integration · Block 2C.3a

The [server](../../../app/research/run.py) now connects all three readers. The [five-step offline test](../../../tests/integration/test_reader_integration.py) follows a local work-study notice into a scanned PDF, reads the scan twice with one simulated model call and saves a citation. It also checks that the read history survives a restart.

The [live reader evaluation](research-evaluation.md) documents how Gemini handled the real notice, posters and attachment.

## Repeat offline

Install the [document dependencies](../../../app/tools/document_reader/README.md#let-the-agent-read-documents) first. Then run the tests of the three readers from the project folder.

```powershell
uv run pytest tests/tools tests/tools/test_vision_reader.py tests/integration/test_reader_integration.py
```

The 12 separate review cases stood in `block_2b_checks.py`, which was not kept.
