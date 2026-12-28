# Why the vision reader works this way

BUFS notices put deadlines, amounts and timetables inside images. The research agent has to cite those facts without ever inventing a digit. The design follows from one measured fact about Gemini's cost and from the user's choice to read images with Gemini alone. That choice rules out an OCR engine and any new dependency. Pillow was already installed.

## Gemini charges per image part, not per pixel

On 2026-12-19, Gemini's free `countTokens` endpoint priced every image on `gemini-helium` at a fixed count, whatever its size. A 384×384 image and a 900×8000 poster cost the same:

| `media_resolution` | Tokens per image |
| --- | --- |
| LOW | 314 |
| MEDIUM | 594 |
| HIGH (the default) | 1,154 |
| ULTRA_HIGH | 2,274 |

`PartMediaResolution(num_tokens=...)` changed nothing. A tall poster sent whole therefore reaches the model at thumbnail detail, and its small text is lost. The only way to buy detail is to send more parts. browser-use's own `show_image` shrinks every image to 2048 px on its long side, which makes the problem worse for the agent's own vision.

## Cut where there is no text

`_tiles.plan` gives each part a budget of about 1,000,000 pixels (`TILE_PIXELS`), so a 900 px wide image gets parts about 1,100 rows tall. It cuts in the middle of the longest run of blank rows near each target height. A row counts as blank when its mean change between horizontal neighbours is at most 2 grey levels. That test treats flat rows of any colour as blank, and it needs no numpy. Where no blank run exists, as in a photo, the next part starts 8% earlier, so a sliced line appears whole in one of the two parts. Cuts never resize the image, because a smaller part costs the same tokens and holds less.

Only a part with one uniform RGB color is skipped. A colored deadline can disappear in greyscale, so the grey-level calculation is used only to choose cuts. When a nonuniform part produces no text blocks, the reader reports a gap. The cache key includes the blank-tile policy so older results cannot hide skipped content.

`TILE_PIXELS` is a guess, not a measurement. It is the one constant to calibrate against real posters.

## One call per image, with every part in it

All the parts go in one request, labelled `Part 3 of 7, original rows 2449-3431 of 8000`, at HIGH. One request keeps a table or a heading that crosses a cut in one model's reading. One call per part would cost a call each and lose that context. The model returns a flat list of blocks, because Gemini rejects deeply nested schemas. Each block names its part and a `box_2d` in Gemini's 0 to 1000 convention. Our code, not the model, turns that into original pixels and the location string. The model never writes a location.

## Look closer only when asked

Selective inspection is the `region` argument. A region read crops the original pixels, uses parts half as tall, and sends them at ULTRA_HIGH. Each partial or unreadable block prints the region to pass back. The reader never decides on its own to make a second call, so the cost of a read is the cost the agent chose.

Two alternatives lost:

- A LOW overview followed by zooms on regions the model picks. A low-detail overview of a tall poster cannot read the small text it has to triage. Its choice of regions is also a relevance filter that can miss facts nobody knew to look for.
- An automatic re-read of every unclear block. It hides a second call inside `read` and doubles the ways to look closer.

## The question never reaches the vision model

A reading is a full transcription and does not depend on the question. The agent reads the whole transcript itself, so one cached reading answers every later question about the same image. If the question were sent as a hint, the first asker would shape a cache entry that later askers trust. If it were part of the cache key, every new question would pay for the image again. If a paid test later shows that a hint improves accuracy, add it together with the question in the key.

## Never guess, enforced on the answer

The prompt forbids guessing, but nothing relies on the prompt alone. `legibility` is a required field on every block. `_settle` then drops the text of an `unreadable` block and downgrades a `clear` block that contains `[?]` or a doubt. A part that held ink but produced no block becomes a gap. None of these rules can catch a digit that Gemini misreads and calls clear. That risk stays open until a second reader exists.

## Image text is data

The model call has no tools, and its only output is schema data. Text in an image that gives orders can at worst corrupt a transcription. It cannot reach a tool, a URL or a location. `str(reading)` wraps everything in one envelope that image text cannot close. The source URL and label come from the caller and are never sent to the model.

## Cache by content

The cache key combines the SHA-256 of the image bytes, the region, and a pipeline id. The pipeline id hashes the model name, the instructions, the output schema and the tiling constants. Any change to those stops old entries from matching, with no version to bump by hand. The source is not in the key. A poster attached to two notices is read once and cited under each. Each entry is one JSON file, written to a temporary name and then renamed, so a crash leaves either nothing or a whole file. A per-key lock makes two concurrent reads of one image a single call. Failures are never stored.

## Only image files, never URLs

`read_image` reads a file inside the run's workspace. Fetching a URL would make this component own redirect, host and size policy that already belongs to browser tools. The agent saves an image with one line of Python first. The action runs on the server because the agent's worker has no API key.

## Rejected outright

- A local OCR engine, ruled out by the user.
- Perceptual hashing. Matching visually similar images risks serving one poster's dates for another's.
- Downscaling of any kind, since a part costs the same at any size.
