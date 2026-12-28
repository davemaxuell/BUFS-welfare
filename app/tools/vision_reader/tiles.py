"""Where to cut an image so Gemini can read small text, and the cutting. Pure Pillow: no model, no I/O.

Gemini charges a fixed token count per image part whatever its pixels (1,154 at HIGH), so a tall poster sent whole is
shrunk to a thumbnail. Resolution is bought by sending several parts, cut at blank rows so no line of text is split.
"""

from __future__ import annotations

import io
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from PIL import Image, ImageChops, ImageOps

TILE_PIXELS = 1_000_000  # pixel budget of one part: a 1,000-px-wide image gets 1,000-row parts
MIN_TILE_H = 600
MAX_TILES = 12
MIN_GAP = 4  # rows of blank that count as a place to cut
# Mean horizontal change per row, 0-255. Measured on drawn fixtures: flat rows are 0 (JPEG round trips of white, blue and
# gradient backgrounds stay 0), +-2 sensor noise is 2, +-4 is 3; rows of text-like bars are 6-17 (grey on grey 110 levels apart
# is 6; 40 levels is 3; under about 25 levels counts as blank). A higher value would cut through faint text; a lower one
# would stop finding gaps in noisy scans.
BLANK = 2  # Used only to choose a cut. Even a low-contrast tile can contain a deadline.
OVERLAP = 0.08  # of the part height, only where no blank rows exist to cut at
MIN_SIDE = 16  # smallest region side worth reading
MAX_BYTES = 20_000_000
MAX_PIXELS = 60_000_000  # decompression-bomb guard, checked from the header before decoding
MAX_TILE_BYTES = 1_000_000
JPEG_QUALITY = 92

CONSTANTS = (TILE_PIXELS, MIN_TILE_H, MAX_TILES, MIN_GAP, BLANK, 'uniform-rgb', OVERLAP, MAX_TILE_BYTES, JPEG_QUALITY)


class VisionError(Exception):
	"""The one failure type of the vision reader. No partial Reading is ever returned alongside it.

	bad_input: undecodable bytes, over MAX_BYTES or MAX_PIXELS, an empty or invalid region, or Gemini answered HTTP 400.
	           Retrying the same input will not help.
	unusable:  Gemini answered, but the output failed validation after the retries.
	service:   Gemini could not be reached, timed out or refused service. Retrying later may help.
	"""

	def __init__(self, kind: Literal['bad_input', 'unusable', 'service'], detail: str) -> None:
		super().__init__(f'{kind}: {detail}')
		self.kind = kind
		self.detail = detail


@dataclass(frozen=True)
class Box:
	"""Pixels of the upright original image (after EXIF rotation), half-open: rows [top, bottom), columns [left, right)."""

	top: int
	left: int
	bottom: int
	right: int

	@property
	def width(self) -> int:
		return self.right - self.left

	@property
	def height(self) -> int:
		return self.bottom - self.top


@dataclass(frozen=True)
class TilePlan:
	area: Box  # the region clamped to the image, or the whole image
	tiles: tuple[Box, ...]  # top to bottom; consecutive tiles overlap only where no blank rows were found to cut at
	unread: Box | None  # what lies below tile MAX_TILES
	zoom: bool  # a region was asked for


def decode(data: bytes) -> Image.Image:
	"""Bytes to an upright RGB image. Pillow sniffs the format; an animation gives its first frame. Raises bad_input."""
	if len(data) > MAX_BYTES:
		raise VisionError('bad_input', f'the image is {len(data):,} bytes; the limit is {MAX_BYTES:,}')
	try:
		with Image.open(io.BytesIO(data)) as probe:
			if probe.width * probe.height > MAX_PIXELS:
				raise VisionError(
					'bad_input', f'the image is {probe.width}x{probe.height} px; the limit is {MAX_PIXELS:,} pixels'
				)
			probe.seek(0)
			probe.load()
			img = ImageOps.exif_transpose(probe)
			if img.mode in ('RGBA', 'LA', 'PA') or 'transparency' in img.info:
				rgba = img.convert('RGBA')
				flat = Image.new('RGBA', rgba.size, (255, 255, 255, 255))
				img = Image.alpha_composite(flat, rgba)
			return img.convert('RGB')
	except VisionError:
		raise
	except Exception as e:
		# Pillow raises OSError, ValueError, SyntaxError, EOFError, struct.error and DecompressionBombError for bad bytes.
		raise VisionError('bad_input', f'not a readable image: {type(e).__name__}: {e}') from None


def _edges(img: Image.Image) -> Image.Image | None:
	"""Greyscale change between each pixel and its left neighbour; None for an image under 2 px wide."""
	grey = img.convert('L')
	w, h = grey.size
	return ImageChops.difference(grey.crop((1, 0, w, h)), grey.crop((0, 0, w - 1, h))) if w >= 2 else None


def _row_profile(img: Image.Image) -> bytes:
	"""One value per row: the mean change between horizontal neighbours. A flat row scores 0 whatever its colour."""
	edges = _edges(img)
	return edges.resize((1, edges.height), Image.Resampling.BOX).tobytes() if edges else bytes(img.height)


def blank(img: Image.Image, box: Box) -> bool:
	"""Skip only a single solid color. Different colors can have identical grey levels."""
	tile = img.crop((box.left, box.top, box.right, box.bottom))
	return tile.getcolors(maxcolors=1) is not None


def _cut_row(profile: bytes, lo: int, hi: int) -> int | None:
	"""The middle of the longest run of blank rows in [lo, hi) when the run is at least MIN_GAP long."""
	best_start, best_len, start = 0, 0, None
	for y in range(lo, hi + 1):
		if y < hi and profile[y] <= BLANK:
			if start is None:
				start = y
			continue
		if start is not None and y - start > best_len:
			best_start, best_len = start, y - start
		start = None
	return best_start + best_len // 2 if best_len >= MIN_GAP else None


def plan(img: Image.Image, region: Box | None) -> TilePlan:
	"""Where to cut. Tiles plus `unread` cover every row of the area; a consecutive pair never leaves a row out."""
	width, height = img.size
	if region is None:
		area = Box(0, 0, height, width)
	else:
		area = Box(max(0, region.top), max(0, region.left), min(height, region.bottom), min(width, region.right))
		if area.height < MIN_SIDE or area.width < MIN_SIDE:
			raise VisionError(
				'bad_input',
				f'region [{region.top}, {region.left}, {region.bottom}, {region.right}] leaves under {MIN_SIDE} px '
				f'inside the {width}x{height} image',
			)
	zoom = region is not None
	tile_h = max(MIN_TILE_H, TILE_PIXELS // area.width)
	if zoom:
		tile_h = max(MIN_TILE_H // 2, tile_h // 2)

	def tile(top: int, bottom: int) -> Box:
		return Box(area.top + top, area.left, area.top + bottom, area.right)

	if area.height <= 1.25 * tile_h:
		return TilePlan(area, (area,), None, zoom)

	profile = _row_profile(img.crop((area.left, area.top, area.right, area.bottom)))
	tiles: list[Box] = []
	y = 0
	while True:
		if len(tiles) == MAX_TILES:
			return TilePlan(area, tuple(tiles), tile(y, area.height), zoom)
		if area.height - y <= 1.25 * tile_h:
			tiles.append(tile(y, area.height))
			return TilePlan(area, tuple(tiles), None, zoom)
		cut = _cut_row(profile, y + int(0.75 * tile_h), y + int(1.25 * tile_h))
		if cut is not None:
			tiles.append(tile(y, cut))
			y = cut
		else:
			tiles.append(tile(y, y + tile_h))
			y += tile_h - int(OVERLAP * tile_h)


def cut(img: Image.Image, tiles: Sequence[Box]) -> list[tuple[bytes, str]]:
	"""Each tile cropped from the original pixels (no resizing: Gemini charges per part, not per pixel). PNG, or JPEG
	when the PNG is over MAX_TILE_BYTES so the request stays far below Gemini's 20 MB inline limit."""
	parts = []
	for box in tiles:
		crop = img.crop((box.left, box.top, box.right, box.bottom))
		buffer = io.BytesIO()
		crop.save(buffer, 'PNG')
		if buffer.tell() <= MAX_TILE_BYTES:
			parts.append((buffer.getvalue(), 'image/png'))
			continue
		buffer = io.BytesIO()
		crop.save(buffer, 'JPEG', quality=JPEG_QUALITY)
		parts.append((buffer.getvalue(), 'image/jpeg'))
	return parts
