"""The inspector's local server: its page, saved evaluation files, and a read-only relay to the chat API.

Binds 127.0.0.1 only and writes nothing. The relay reaches three GET endpoints of the chat server with ids it parsed
itself, and sends the browser's own bufs_browser cookie so the chat server's owner scoping stays the only authority.
"""

import asyncio
import mimetypes
from collections.abc import Awaitable, Callable, Sequence
from contextlib import asynccontextmanager
from functools import wraps
from http.cookiejar import DefaultCookiePolicy
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from starlette.applications import Starlette
from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app import config

from .inspection import UnsupportedFile, load_file, load_live, sniff, to_json

HERE = Path(__file__).resolve().parent
# Written out here. An import from evaluation would load the key file into this process.
RECORDINGS = config.ROOT / 'evaluation' / 'recordings'
# New runs land in the first. The recorded runs come with the project, so that a fresh copy has something to show.
DEFAULT_ROOTS = (config.ROOT / 'output', RECORDINGS)
DEFAULT_CHAT = 'http://127.0.0.1:7861'
COOKIE = 'bufs_browser'
MAX_FILE_BYTES = 10 * 1024 * 1024
UPSTREAM_SECONDS = 10
LOOPBACK = ('127.0.0.1', 'localhost', '::1')
# The chat page's own policy (app.core.web_policy.PAGE_POLICY). A test compares the two strings.
PAGE_POLICY = (
	"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; "
	"base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
)
HEADERS = {
	'Cache-Control': 'no-store',
	'X-Content-Type-Options': 'nosniff',
	'Referrer-Policy': 'no-referrer',
	'Cross-Origin-Resource-Policy': 'same-origin',
}
# Served from app/frontend/ by exact name, so the inspector shares the chat page's tokens, fonts and safe Markdown
# renderer without copying them. Nothing else under that folder is reachable. Font files sit next to fonts.css here
# because the stylesheet names them relative to itself.
SHARED = {
	'tokens.css': config.FRONTEND / 'styles/tokens.css',
	'app.css': config.FRONTEND / 'styles/app.css',
	'answer-view.js': config.FRONTEND / 'features/chat/answer-view.js',
	'answer-view.css': config.FRONTEND / 'features/chat/answer-view.css',
	'fonts.css': config.FRONTEND / 'assets/fonts/fonts.css',
	'Pretendard-Regular.subset.woff2': config.FRONTEND / 'assets/fonts/Pretendard-Regular.subset.woff2',
	'Pretendard-Medium.subset.woff2': config.FRONTEND / 'assets/fonts/Pretendard-Medium.subset.woff2',
	'Pretendard-Bold.subset.woff2': config.FRONTEND / 'assets/fonts/Pretendard-Bold.subset.woff2',
}
NO_COOKIE = (
	'Open the assistant at http://127.0.0.1:7861 in this browser first. '
	'Use 127.0.0.1 for both pages, not localhost, so the browser sends the same cookie to both.'
)


class Refusal(Exception):
	def __init__(self, status: int, message: str):
		super().__init__(message)
		self.status, self.message = status, message


def loopback_chat(url: str) -> str:
	parts = urlsplit(url)
	if parts.scheme != 'http' or parts.hostname not in LOOPBACK or '@' in parts.netloc:
		raise ValueError(f'The chat server must be a plain http URL on 127.0.0.1, localhost or ::1, not {url!r}.')
	return f'http://{parts.netloc}'


class Headers:
	"""Pure ASGI middleware, so error pages and static files carry the same protective headers."""

	def __init__(self, app: ASGIApp):
		self.app = app

	async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
		if scope['type'] != 'http':
			return await self.app(scope, receive, send)

		async def stamped(message: Message) -> None:
			if message['type'] == 'http.response.start':
				MutableHeaders(scope=message).update(HEADERS)
			await send(message)

		await self.app(scope, receive, stamped)


class Catalog:
	"""*.json files anywhere under each root. A request names a file by its listed key; nothing is joined to a path."""

	def __init__(self, roots: Sequence[Path]):
		self.roots = tuple(Path(r) for r in roots)

	def paths(self) -> dict[str, Path]:
		"""Every *.json under the roots, readable by the inspector or not. Opening one that is not answers 422."""
		found: dict[str, Path] = {}
		labels: set[str] = set()
		for root in self.roots:
			label = root.name or 'root'
			while label in labels:
				label += '~'
			labels.add(label)
			if root.is_dir():
				for path in sorted(root.rglob('*.json')):
					if path.is_file() and not path.is_symlink():
						found[f'{label}/{path.relative_to(root).as_posix()}'] = path
		return found

	def listing(self) -> list[dict]:
		rows = []
		for key, path in self.paths().items():
			try:
				stat = path.stat()
				if stat.st_size > MAX_FILE_BYTES or sniff(path.read_bytes()) is None:
					continue
			except OSError:
				continue
			folder, _, name = key.rpartition('/')
			rows.append({'key': key, 'folder': folder, 'name': name, 'bytes': stat.st_size, 'modified': stat.st_mtime})
		return sorted(rows, key=lambda row: -row['modified'])


def guarded(handler: Callable[[Request], Awaitable[Response]]) -> Callable[[Request], Awaitable[Response]]:
	"""Inspector API routes answer same-origin page requests only. A page on another port of 127.0.0.1 is same-site, not
	same-origin, so it is refused; requests with no Sec-Fetch-Site header (curl, tests) pass."""

	@wraps(handler)
	async def wrapped(request: Request) -> Response:
		site = request.headers.get('sec-fetch-site')
		try:
			if site is not None and site != 'same-origin':
				raise Refusal(403, 'This route answers the inspector page only.')
			return await handler(request)
		except Refusal as refusal:
			return JSONResponse({'message': refusal.message}, status_code=refusal.status)

	return wrapped


class Relay:
	"""Read-only GET access to the chat server with the browser's own cookie."""

	def __init__(self, chat: str, client: httpx.AsyncClient):
		self.chat, self.client = chat, client

	async def get(self, request: Request, path: str) -> object:
		cookie = request.cookies.get(COOKIE)
		if not cookie:
			raise Refusal(401, NO_COOKIE)
		try:
			response = await self.client.get(self.chat + path, headers={'Cookie': f'{COOKIE}={cookie}'}, timeout=UPSTREAM_SECONDS)
		except httpx.TimeoutException:
			raise Refusal(502, f'The chat server at {self.chat} did not answer within {UPSTREAM_SECONDS} s.') from None
		except httpx.HTTPError:
			raise Refusal(502, f'The chat server is not reachable at {self.chat}.') from None
		if response.status_code == 401:
			raise Refusal(401, self.message(response) or NO_COOKIE)
		if response.status_code == 404:
			raise Refusal(404, self.message(response) or 'Not found.')
		if response.status_code != 200:
			raise Refusal(502, f'The chat server answered {response.status_code}.')
		return response.json()

	@staticmethod
	def message(response: httpx.Response) -> str | None:
		try:
			body = response.json()
		except ValueError:
			return None
		text = body.get('message') if isinstance(body, dict) else None
		return text if isinstance(text, str) else None


def build_app(
	*, chat: str = DEFAULT_CHAT, roots: Sequence[Path] = DEFAULT_ROOTS, client: httpx.AsyncClient | None = None
) -> Starlette:
	chat = loopback_chat(chat)
	catalog = Catalog(roots)
	own = client is None
	# The chat server is loopback only. trust_env=False keeps the browser's cookie away from any system or environment proxy.
	client = client or httpx.AsyncClient(trust_env=False)
	# The chat server only sets a cookie on pages this relay never requests. Refuse to keep any regardless.
	client.cookies.jar.set_policy(DefaultCookiePolicy(allowed_domains=[]))
	relay = Relay(chat, client)
	mimetypes.add_type('text/css', '.css')
	mimetypes.add_type('text/javascript', '.js')
	mimetypes.add_type('font/woff2', '.woff2')

	async def index(request: Request) -> Response:
		return FileResponse(HERE / 'static' / 'index.html', headers={'Content-Security-Policy': PAGE_POLICY})

	async def shared(request: Request) -> Response:
		path = SHARED.get(request.path_params['name'])
		if path is None:
			raise HTTPException(404)
		return FileResponse(path)

	@guarded
	async def files(request: Request) -> Response:
		return JSONResponse(catalog.listing())

	@guarded
	async def one_file(request: Request) -> Response:
		path = catalog.paths().get(request.path_params['key'])
		if path is None:
			raise Refusal(404, 'That file is not in the listed folders.')
		if path.stat().st_size > MAX_FILE_BYTES:
			raise Refusal(413, f'{path.name} is larger than {MAX_FILE_BYTES // 2**20} MiB.')
		try:
			return JSONResponse(to_json(load_file(path.read_bytes(), request.path_params['key'])))
		except UnsupportedFile as error:
			raise Refusal(422, str(error)) from error

	@guarded
	async def conversations(request: Request) -> Response:
		rows = await relay.get(request, '/api/conversations')
		if not isinstance(rows, list):
			raise Refusal(502, 'The chat server sent an unexpected conversation list.')
		keys = ('conversation_id', 'message_id', 'status', 'title')
		return JSONResponse([{k: row.get(k) for k in keys} for row in rows if isinstance(row, dict)])

	@guarded
	async def live(request: Request) -> Response:
		conversation = await relay.get(request, f'/api/messages/{request.path_params["message_id"]}')
		turns = conversation.get('turns') if isinstance(conversation, dict) else None
		if not isinstance(turns, list):
			raise Refusal(502, 'The chat server sent an unexpected conversation.')
		try:
			run_ids = [str(UUID(turn['run_id'])) for turn in turns]
		except (KeyError, TypeError, ValueError):
			raise Refusal(502, 'The chat server sent a turn without a valid run ID.') from None
		reports = await asyncio.gather(*(relay.get(request, f'/api/runs/{run_id}/research') for run_id in run_ids))
		try:
			return JSONResponse(to_json(load_live(conversation, dict(zip(run_ids, reports)))))
		except UnsupportedFile as error:
			raise Refusal(422, str(error)) from error

	@asynccontextmanager
	async def lifespan(app: Starlette):
		try:
			yield
		finally:
			if own:
				await client.aclose()

	return Starlette(
		routes=[
			Route('/', index),
			Route('/shared/{name}', shared),
			Route('/inspect/files', files),
			Route('/inspect/files/{key:path}', one_file),
			Route('/inspect/conversations', conversations),
			Route('/inspect/live/{message_id:uuid}', live),
			Mount('/static', StaticFiles(directory=HERE / 'static')),
		],
		middleware=[
			Middleware(Headers),
			# A page on a rebound DNS name reaches 127.0.0.1 too; its Host header gives it away.
			Middleware(TrustedHostMiddleware, allowed_hosts=['127.0.0.1', 'localhost']),
		],
		lifespan=lifespan,
	)
