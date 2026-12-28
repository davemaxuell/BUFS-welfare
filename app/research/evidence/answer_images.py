"""Optional student-facing copies of inspected public visuals. One collector per chat run."""

import hashlib
import io
import logging
from dataclasses import dataclass, field
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, HttpUrl

if TYPE_CHECKING:
	from app.research.memory.notes import ResearchMemory

MAX_IMAGES = 6
MAX_STAGED_BYTES = 48 * 1024 * 1024
MAX_IMAGE_BYTES = 3 * 1024 * 1024
MAX_PREVIEW_BYTES = 320 * 1024


class ImageChoice(BaseModel):
	"""The agent can reference existing reads. It cannot choose file paths, URLs or markup."""

	model_config = ConfigDict(extra='forbid', strict=True, str_strip_whitespace=True)
	read_id: int = Field(gt=0)
	caption: str = Field(min_length=1, max_length=160, description='Short plain-text description in the answer language.')
	after_block: int = Field(
		default=0,
		ge=0,
		le=10000,
		description='Place after this 1-based top-level Markdown block. A list or table counts as one. 0 = end.',
	)


@dataclass(frozen=True)
class AnswerImage:
	source_url: str
	caption: str
	after_block: int
	width: int
	height: int
	preview: bytes = field(repr=False)
	full: bytes = field(repr=False)


def _public(raw: str) -> str | None:
	# Reuse the page reader's policy. Never send a request to an address from a model or a worker.
	from web_tools.page import PageError, check_public

	try:
		url = str(HttpUrl(raw))
		check_public(url)
		host = (urlsplit(url).hostname or '').rstrip('.')
		if '.' in host and not host.endswith(('.local', '.internal', '.lan')):
			return url
	except (ValueError, PageError):
		pass
	return None


def _copies(data: bytes, choice: ImageChoice, source: str) -> AnswerImage | None:
	"""Use the vision reader's upright, flattened frame. No hidden frames, EXIF, markup or original file contents."""
	from app.tools.vision_reader.tiles import decode

	pixels = decode(data)
	pixels.info.clear()
	pixels.thumbnail((3200, 12000))
	# Keep small print readable on tall brochures while bounding the expanded image.
	if pixels.width * pixels.height > 12_000_000:
		scale = (12_000_000 / (pixels.width * pixels.height)) ** 0.5
		pixels.thumbnail((int(pixels.width * scale), int(pixels.height * scale)))
	width, height = pixels.size
	full, preview = io.BytesIO(), io.BytesIO()
	pixels.save(full, 'JPEG', quality=92)
	if full.tell() > MAX_IMAGE_BYTES:
		return None
	# The chat shows only the top of a very tall poster (isTall in answer-view.js). Cut it first so that part stays sharp.
	if height > width * 2:
		pixels = pixels.crop((0, 0, width, width * 2))
	pixels.thumbnail((800, 800))
	pixels.save(preview, 'JPEG', quality=86)
	if preview.tell() > MAX_PREVIEW_BYTES:
		return None
	return AnswerImage(source, choice.caption, choice.after_block, width, height, preview.getvalue(), full.getvalue())


class AnswerImages:
	"""Match the document export to the exact bytes consumed by the server's vision tool, even on transcript reuse."""

	def __init__(self):
		self._exports: set[tuple[str, str]] = set()
		self._bytes: dict[str, bytes] = {}
		self._reads: dict[int, tuple[str, str]] = {}
		self.selected: list[AnswerImage] = []

	def exported(self, url: str, fingerprint: str) -> None:
		if len(fingerprint) == 64 and (source := _public(url)):
			self._exports.add((source, fingerprint))

	def capture(self, read_id: int, source: str, data: bytes) -> bool:
		digest = hashlib.sha256(data).hexdigest()
		if (source, digest) not in self._exports:
			return False
		if digest not in self._bytes:
			if sum(map(len, self._bytes.values())) + len(data) > MAX_STAGED_BYTES:
				return False
			self._bytes[digest] = data
		self._reads[read_id] = (source, digest)
		return True

	def take_selected(self) -> list[AnswerImage]:
		"""Drop staging buffers even if a tool or callback outlives the job."""
		self._bytes = {}
		self._reads = {}
		self._exports.clear()
		selected, self.selected = self.selected, []
		return selected

	def select(self, choices: list[ImageChoice], memory: 'ResearchMemory', delivery: dict) -> list[AnswerImage]:
		"""Only reviewed findings can contribute visuals. Unchecked drafts, clarifications and fallback text stand alone."""
		rows = delivery.get('evidence', [])
		if delivery.get('completion') not in ('complete', 'partial') or any('issue' in row for row in rows):
			return []
		supported = {i for row in rows if row['verdict'] == 'supported' for i in row['read_ids']}
		# Use stable references while encoding off the event loop. A concurrent Stop can release the collector.
		reads, data = self._reads, self._bytes
		used: set[str] = set()
		selected = []
		for choice in choices:
			read_id = choice.read_id
			if read_id not in supported or read_id not in reads or not memory.usable(read_id):
				continue
			read = memory.reads[read_id - 1]
			source, digest = reads[read_id]
			if read.kind != 'image' or read.id != read_id or str(read.source_url) != source or digest in used:
				continue
			used.add(digest)
			try:
				image = _copies(data[digest], choice, source)
			except Exception as error:
				# A damaged image or encoder failure must leave the verified answer and other visuals available.
				logging.getLogger(__name__).warning('Preview unavailable (%s)', type(error).__name__)
				continue
			if image:
				selected.append(image)
			if len(selected) == MAX_IMAGES:
				break
		return selected
