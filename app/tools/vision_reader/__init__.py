"""Reads images (posters, scanned pages, tables, screenshots) with Gemini into cited, never-guessed text."""

from ._reader import Block, Box, Gap, ImageSource, Reading, VisionError, VisionReader
from ._tool import AGENT_GUIDE, register_tools

__all__ = [
	'AGENT_GUIDE',
	'Block',
	'Box',
	'Gap',
	'ImageSource',
	'Reading',
	'VisionError',
	'VisionReader',
	'register_tools',
]
