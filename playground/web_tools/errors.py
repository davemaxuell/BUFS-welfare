from typing import Literal

Kind = Literal['blocked', 'http', 'network', 'not_html', 'empty', 'browser', 'frame', 'needs_browser']


class PageError(Exception):
	"""A page could not be read. kind says why; detail says what to do next."""

	def __init__(self, kind: Kind, url: str, detail: str, status: int | None = None) -> None:
		super().__init__(f'{kind}: {detail}' + (f' [{url}]' if url else ''))
		self.kind = kind
		self.url = url
		self.detail = detail
		self.status = status
