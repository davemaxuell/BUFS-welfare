"""What every address shares: who the browser is, which requests are accepted and what the page may load."""

import hashlib
import html
import json
import math
import secrets
from base64 import b64encode
from dataclasses import asdict
from typing import Any
from uuid import UUID

from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import HTTPConnection, Request
from starlette.responses import HTMLResponse, JSONResponse, PlainTextResponse, Response
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from app import config
from app.core.spending import DailyLimits

COOKIE = 'bufs_browser'
NO_STORE = {'Cache-Control': 'no-store'}
PAGE_POLICY = (
	"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; "
	"base-uri 'none'; form-action 'none'; frame-src 'self'; frame-ancestors 'none'"
)
HEALTH_PATH = '/healthz'


class ServiceHosts(TrustedHostMiddleware):
	"""Railway probes the running app with its own Host. That host must never reach a student page."""

	async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
		if (
			scope['type'] == 'http'
			and scope['method'] == 'GET'
			and scope['path'] == HEALTH_PATH
			and scope['app'].state.public_origin
			and HTTPConnection(scope).headers.get('host', '').partition(':')[0] == 'healthcheck.railway.app'
		):
			await self.app(scope, receive, send)
			return
		await super().__call__(scope, receive, send)


class TrialAccess:
	"""One shared HTTPS challenge for testers. The cookie still separates each tester's records."""

	def __init__(self, app: ASGIApp, *, expected: bytes):
		self.app = app
		self.expected = expected

	@staticmethod
	def credential(username: str, password: str) -> bytes:
		# Basic authentication uses the first colon to separate the username from the password.
		if not username.strip() or not username.isascii() or not username.isprintable() or ':' in username:
			raise ValueError('Set a printable ASCII staging username without a colon.')
		if not password.strip() or not password.isascii() or not password.isprintable():
			raise ValueError('Set a printable ASCII staging password.')
		return hashlib.sha256(b64encode(f'{username}:{password}'.encode('ascii'))).digest()

	async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
		if scope['type'] == 'lifespan' or (scope['type'] == 'http' and scope['method'] == 'GET' and scope['path'] == HEALTH_PATH):
			await self.app(scope, receive, send)
			return
		header = HTTPConnection(scope).headers.get('authorization', '')
		scheme, _, token = header.partition(' ')
		if scheme.lower() == 'basic' and secrets.compare_digest(hashlib.sha256(token.encode('latin-1')).digest(), self.expected):
			await self.app(scope, receive, send)
		elif scope['type'] == 'websocket':
			await send({'type': 'websocket.close', 'code': 1008})
		else:
			headers = {**NO_STORE, 'WWW-Authenticate': 'Basic realm="BUFS staging"'}
			await PlainTextResponse('Sign in to the trial.', status_code=401, headers=headers)(scope, receive, send)


async def health(request: Request) -> Response:
	"""Uvicorn starts accepting requests only after the database and session manager are ready."""
	return PlainTextResponse('ok', headers=NO_STORE)


def known(request: HTTPConnection) -> str | None:
	"""The hash of this browser's cookie. None without a cookie, and None once everything under it was deleted."""
	token = request.cookies.get(COOKIE)
	number = _scrambled(token) if token else None
	return None if number in request.app.state.forgotten else number


def browser(request: HTTPConnection) -> str:
	"""This one browser. A private session belongs to it, so a sign-in on one device can never be reached from another."""
	if number := known(request):
		return number
	raise HTTPException(401, 'Open the assistant in this browser with cookies enabled.')


class NotSignedIn(HTTPException):
	"""A server with accounts saves nothing for somebody it does not know. The page then offers the sign-in with Google."""

	def __init__(self):
		super().__init__(401, 'Sign in with Google first.')


def account(request: HTTPConnection) -> str | None:
	"""The account that is signed in here. None for a browser that has not signed in, so for all of them where there are no accounts."""
	number = known(request)
	return request.app.state.accounts.of(number) if number else None


def owner(request: HTTPConnection) -> str:
	"""The student, to whom chats and the profile belong. With accounts this is the account that is signed in. Without them every
	browser is a student of its own.

	Whoever saves something asks this right before, and not before waiting for the rest of a request or for another site. The
	student can delete everything in the meantime, or sign out."""
	student = account(request)
	if student is None and request.app.state.google:
		raise NotSignedIn
	return student or browser(request)


def parse_id(value: Any) -> str:
	parsed = UUID(value) if isinstance(value, str) else None
	if parsed is None or parsed.version != 4:
		raise ValueError('Expected a UUID for the message ID.')
	return str(parsed)


def require_json(request: Request):
	origin = request.app.state.public_origin
	if origin and request.headers.get('origin') != origin:
		raise HTTPException(403, 'Use this site to send requests.')
	if request.headers.get('content-type', '').split(';')[0].strip() != 'application/json':
		raise HTTPException(415, 'Send the request as application/json.')


class FreshStatic(StaticFiles):
	"""Static files the browser checks for a newer copy on every use, so an update shows on a plain reload. An unchanged
	file still answers 304 from its ETag."""

	def file_response(self, *args, **kwargs) -> Response:
		response = super().file_response(*args, **kwargs)
		response.headers['Cache-Control'] = 'no-cache'
		return response


async def error_response(request: Request, error: Exception) -> Response:
	if isinstance(error, HTTPException):
		body = {'message': error.detail}
		if isinstance(error, NotSignedIn):
			body['reason'] = 'sign_in'
		return JSONResponse(body, status_code=error.status_code, headers={**(error.headers or {}), **NO_STORE})
	return JSONResponse({'message': 'Question not found.'}, status_code=404, headers=NO_STORE)


async def index(request: Request) -> Response:
	"""The page, with what it may load. A new browser gets the cookie by which every later request knows it."""
	page = await run_in_threadpool((config.FRONTEND / 'index.html').read_text, 'utf-8')
	student = account(request) if request.app.state.google else known(request)
	page = marked(request, counted(request, page, student))
	if request.app.state.own_chrome:
		page = page.replace('<html ', '<html data-own-chrome ', 1)
	for name in request.app.state.offers:
		page = page.replace('<html ', f'<html data-{name} ', 1)
	if student and (until := request.app.state.misuse.until(student)):
		# The page shows at once that it takes no question, also after it was closed and opened again.
		page = page.replace('<html ', f'<html data-blocked-until="{math.ceil(until)}" ', 1)
	response = HTMLResponse(page, headers={'Content-Security-Policy': PAGE_POLICY, **NO_STORE})
	if not known(request):
		name_browser(request, response)
	return response


def counted(request: Request, page: str, student: str | None) -> str:
	"""The page with what is left of the day in its first tag, so the bar at the chat box is there at once and nothing below it moves.
	With accounts only a student who is signed in has an amount. Without them a browser that is new here has spent nothing."""
	if request.app.state.daily_limits == DailyLimits() or (request.app.state.google and not student):
		return page
	left = request.app.state.spending.left(student or '')
	return page.replace('<html ', f'<html data-daily-limit="{html.escape(json.dumps(asdict(left)))}" ', 1) if left else page


def marked(request: Request, page: str) -> str:
	"""The page with a word in its first tag that says who is signed in. It is `out` for nobody and another one for each account. So
	the right buttons show at once, and an open tab notices when somebody else signs in. A server without accounts adds nothing."""
	if not request.app.state.google:
		return page
	student = account(request)
	return page.replace('<html ', f'<html data-account="{_scrambled(student)[:16] if student else "out"}" ', 1)


def name_browser(request: Request, response: Response) -> str:
	"""Gives this browser a new random cookie. Returns the hash by which the server knows the browser from then on."""
	token = secrets.token_urlsafe(32)
	response.set_cookie(COOKIE, token, max_age=365 * 86400, httponly=True, samesite='lax', secure=only_https(request))
	return _scrambled(token)


def only_https(request: Request) -> bool:
	"""Whether a cookie may travel only over HTTPS. On the owner's own computer there is none."""
	return bool(request.app.state.public_origin) or request.url.scheme == 'https'


def _scrambled(token: str) -> str:
	return hashlib.sha256(token.encode()).hexdigest()
