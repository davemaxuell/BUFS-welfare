# Vision reader

`vision_reader` turns an image into cited text for the research agent. It reads posters, long notice images, scanned pages, tables, timetables and screenshots with the [selected model](../../../docs/decisions/deepseek-first.md). Each block of text carries its position in the original image. Text the model could not read is marked, never filled in. [DESIGN.md](DESIGN.md) explains why it works this way.

## Read an image from Python

```python
from app.tools.vision_reader import Box, ImageSource, VisionError, VisionReader

reader = VisionReader(cache_dir=Path('data/vision_cache'))
reading = await reader.read(image_bytes, ImageSource(url=notice_url, label='poster 2 of 3'))
closer = await reader.read(image_bytes, source, region=Box(top=600, left=0, bottom=700, right=900))
```

`VisionReader(cache_dir, model=None)` takes `chat_model()` from [`app/core/ai/model.py`](../../core/ai/model.py) on the first call when no model was supplied. A reader supports concurrent calls.

`read(image, source, region=None) -> Reading` transcribes everything visible in the image, or in `region`. It can retry validation twice. It reuses a transcript for the same model, bytes and region, under any source. It raises `VisionError` and never returns a partial `Reading` alongside it.

| Type | Fields |
| --- | --- |
| `ImageSource` | `url` (`HttpUrl`, the page or file a student can open), `label` (1 to 80 characters: `'poster 2 of 3'`, `'p.4 of 모집요강.pdf'`) |
| `Box` | `top`, `left`, `bottom`, `right` in original-image pixels after EXIF rotation, half-open |
| `Reading` | `source`, `width`, `height`, `region` (`None` for the whole image), `blocks`, `observations`, `gaps`, `uncertain`, `complete`, `str(reading)` |
| `Block` | `n`, `kind` (`heading`, `text`, `table`, `figure`), `under` (heading path joined by `' > '`), `text`, `legibility` (`clear`, `partial`, `unreadable`), `doubt`, `box`, `box_exact`, `location` |
| `Gap` | `box`, `reason` (`beyond_tile_limit`, `tile_returned_nothing`), `location` |
| `VisionError` | `kind`, `detail` |

`Block` and `Reading` guarantee the following:

- An `unreadable` block has empty `text`. The model's attempt is dropped.
- A block that contains `[?]` or has a `doubt` is never `clear`.
- `uncertain` lists every block that is not `clear`. `complete` is true only when nothing is uncertain and there are no gaps.
- `location` is at most 160 characters, the limit of `Note.location` in `app/research/memory/notes.py`. For example: `poster 2 of 3, block 4, rows 2400-3180 of 8000 px`.
- A table is a markdown table with merged cells repeated in every cell they cover.
- `observations` lists things that are not text, such as logos, stamps and QR codes.
- `str(reading)` is the only text rendering. It wraps everything in `<image-content>` and writes every `<` and `>` from the image as `‹` and `›`. The warning for an uncertain block is on that block's id line, with the `region=[...]` for a closer look.

| `VisionError.kind` | Cause | Retry |
| --- | --- | --- |
| `bad_input` | Undecodable bytes, over 20 MB or 60 megapixels, a region under 16 px a side, or provider HTTP 400 | No |
| `unusable` | The model answered, but the output failed validation after 2 retries | No |
| `service` | Provider unreachable, another HTTP error, or no answer within 180 s | Later |

`reader.cost_usd` estimates the spend of the calls that returned, priced by `model.estimate_cost`.

## Let the agent read images

The [server](../../research/run.py) registers the action for each run. The browser worker saves visuals in its workspace. The server tracks usage per run and removes temporary files when that run ends.

Follow-ups supply the current image bytes again. The same owner and conversation can reuse a complete text transcript when bytes, region, model and reader configuration match. Each reuse creates a fresh read ID with the current source and label. The read history marks it as `reused transcript`. Partial readings stay local to their original run.

Each conversation can retain 16 transcripts of up to 128 KiB each. The conversation store keeps up to eight such caches in memory and clears them on close.

```
read_image(path, source_url, label, region=None, check_id=None) -> str
```

- `path` is an image file inside the workspace, absolute or relative. `screenshot(full=True)` returns one. The agent saves a page image with `Path('downloads/poster1.png').write_bytes(http_get(url))`, because its Python runs in the workspace.
- `source_url` and `label` become the `ImageSource`.
- `region` is `[top, left, bottom, right]`, copied from an earlier result.
- `check_id` ties the read to one goal check in the run's research history.
- The action returns `str(reading)`. With the server's reader log, each usable result starts with its own `read_id`. Eligible whole-image exports also carry `Available for display.` so the agent can select them for [visual answers](../../../docs/features/answers.md#visual-answers). Failures return a message describing the problem.

The action never fetches a URL. Browser tools keep the fetch policy.

## Know the limits

- An image is cut into at most 12 parts. A 900 px wide image is covered to about 13,000 px tall. Rows past the limit come back as a `beyond_tile_limit` gap with a region to read next.
- Images are cut only horizontally. A very wide image is one part per strip, so small text in a wide image needs a `region` read.
- The model decides `legibility`. The structure guarantees that a declared doubt reaches the agent. Nothing can catch a digit that the model misreads and reports as `clear`.
- Only solid-color tiles are skipped. Faint text and different colors with matching grey levels reach the model. Noisy backgrounds can cost an extra image part.
- The cache matches exact bytes. A re-encoded or resized copy of a poster is read again.
- The server manages the cache folder of a run. Any other caller manages its own.
- The token counts below come from Gemini's free `countTokens` endpoint. The [live pilot](../../../docs/archive/evaluation/live-pilot.md) made 19 real image reads. How exactly Gemini reads BUFS posters was not measured apart from the answers.

## Test results

```
uv run pytest tests/tools/test_vision_reader.py
```

The tests draw images with Pillow and replace the provider with a pydantic-ai `FunctionModel`. The [review of the three readers](../../../docs/archive/evaluation/block-2b-review.md) records the offline results.

- Where cuts fall on white, coloured, gradient, JPEG and noisy backgrounds.
- That every row is covered.
- Faint and colored deadlines, horizontal lines and truly blank tiles.
- Mapping boxes to original pixels.
- The never-guess rules and the envelope.
- Cache hits across sources, readers and concurrent calls.
- `region` reads at ULTRA_HIGH, error mapping, and the action's path checks.

On a synthetic 900×8000 Korean poster drawn with Malgun Gothic, the tiler made 7 tiles and dropped 1 blank tile. No cut passed through a line of text. `countTokens` priced the request at 6,919 input tokens, about $0.010 at $1.50 per million.
