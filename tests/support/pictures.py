"""Drawn pictures and a Gemini that reads them."""

import io
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageDraw
from pydantic_ai.messages import BinaryContent, ModelRequest, ModelResponse, ToolCallPart, UserPromptPart
from pydantic_ai.models.function import FunctionModel

from app.tools.vision_reader import ImageSource

SOURCE = ImageSource(url='https://www.bufs.ac.kr/bbs/board.php?bo_table=notice_aca&wr_id=1170', label='poster 1 of 2')
WHITE, BLACK = (255, 255, 255), (0, 0, 0)


# ───────────────────────────────────────────────────────────────────────────────────────────── images


def poster(
	width: int,
	bands: list[tuple[str, int]],
	bg: tuple[int, int, int] = WHITE,
	ink: tuple[int, int, int] = BLACK,
	base: Image.Image | None = None,
) -> Image.Image:
	"""'text' bands hold lines of text-like bars (24 rows each); 'gap' bands are flat background (or `base` when given)."""
	rnd = random.Random(7)
	img = base.copy() if base else Image.new('RGB', (width, sum(h for _, h in bands)), bg)
	draw = ImageDraw.Draw(img)
	y = 0
	for kind, h in bands:
		if kind == 'text':
			for line in range(0, h - 20, 24):
				x = 20
				while x < width - 60:
					w = rnd.randint(4, 40)
					draw.rectangle([x, y + line + 4, x + w, y + line + 17], fill=ink)
					x += w + rnd.randint(6, 14)
		y += h
	return img


def encode(img: Image.Image, fmt: str = 'PNG', **kw: Any) -> bytes:
	buffer = io.BytesIO()
	img.save(buffer, fmt, **kw)
	return buffer.getvalue()


# ───────────────────────────────────────────────────────────────────────────────────────────── the fake Gemini


@dataclass
class Call:
	images: list[tuple[str, str]]  # (media type, media_resolution level) per image part
	labels: list[str]  # the 'Part i of n, original rows a-b of h:' strings
	texts: list[str]  # every text the model was sent, instructions included


def block(
	part: int = 1,
	text: str = 'text',
	box: list[int] | None = None,
	kind: str = 'text',
	legibility: str = 'clear',
	doubt: str = '',
	under: str = '',
) -> dict[str, Any]:
	return {
		'part': part,
		'box_2d': [0, 0, 1000, 1000] if box is None else box,
		'kind': kind,
		'under': under,
		'text': text,
		'legibility': legibility,
		'doubt': doubt,
	}


def page(*blocks: dict[str, Any], observations: tuple[str, ...] = ()) -> dict[str, Any]:
	return {'blocks': list(blocks), 'observations': list(observations)}


def one_block_per_part(call: Call) -> dict[str, Any]:
	return page(*(block(i, f'text of part {i}') for i in range(1, len(call.images) + 1)))


@dataclass
class Gemini:
	reply: Callable[[Call], dict[str, Any] | Exception] | dict[str, Any] | Exception = one_block_per_part
	name: str = 'fake-gemini'
	calls: list[Call] = field(default_factory=list)

	@property
	def model(self) -> FunctionModel:
		return FunctionModel(self._respond, model_name=self.name)

	def _respond(self, messages: list[Any], info: Any) -> ModelResponse:
		request = next(m for m in messages if isinstance(m, ModelRequest))
		content = next(p.content for p in request.parts if isinstance(p, UserPromptPart))
		images = [(c.media_type, c.vendor_metadata['media_resolution']['level']) for c in content if isinstance(c, BinaryContent)]
		texts = [c for c in content if isinstance(c, str)]
		call = Call(images, [t for t in texts if t.startswith('Part ')], [info.instructions or '', *texts])
		self.calls.append(call)
		answer = self.reply(call) if callable(self.reply) else self.reply
		if isinstance(answer, Exception):
			raise answer
		return ModelResponse(parts=[ToolCallPart(info.output_tools[0].name, answer)])
