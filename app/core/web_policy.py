"""What every address shares: who the browser is, which requests are accepted and what the page may load."""

import hashlib
import secrets
from pathlib import Path
from typing import Any
from uuid import UUID

from starlette.exceptions import HTTPException
from starlette.requests import HTTPConnection, Request
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.staticfiles import StaticFiles

from app import config

COOKIE = 'bufs_browser'
NO_STORE = {'Cache-Control': 'no-store'}
PAGE_POLICY = (
	"default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; font-src 'self'; connect-src 'self'; "
	"base-uri 'none'; form-action 'none'; frame-src 'self'; frame-ancestors 'none'"
)


def known(request: HTTPConnection) -> str | None:
	"""The hash of this browser's cookie. None without a cookie, and None once everything under it was deleted."""
	token = request.cookies.get(COOKIE)
	number = hashlib.sha256(token.encode()).hexdigest() if token else None
	return None if number in request.app.state.forgotten else number


def browser(request: HTTPConnection) -> str:
	"""This one browser. A private session belongs to it, so a sign-in on one device can never be reached from another."""
	if number := known(request):
		return number
	raise HTTPException(401, 'Open the assistant in this browser with cookies enabled.')


def owner(request: HTTPConnection) -> str:
	"""The student, to whom chats and the profile belong. There are no accounts yet, so every browser is a student of its own.

	Whoever saves something asks this right before, and not before waiting for the rest of a request or for another site. The
	student can delete everything in the meantime."""
	return browser(request)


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
		return JSONResponse(
			{'message': error.detail}, status_code=error.status_code, headers={**(error.headers or {}), **NO_STORE}
		)
	return JSONResponse({'message': 'Question not found.'}, status_code=404, headers=NO_STORE)


def page(request: Request, file: Path) -> Response:
	"""A page of the app, with what it may load. A new browser gets the cookie by which every later request knows it."""
	response = FileResponse(file, headers={'Content-Security-Policy': PAGE_POLICY, **NO_STORE})
	if not known(request):
		response.set_cookie(
			COOKIE,
			secrets.token_urlsafe(32),
			max_age=365 * 86400,
			httponly=True,
			samesite='lax',
			secure=bool(request.app.state.public_origin) or request.url.scheme == 'https',
		)
	return response


async def index(request: Request) -> Response:
	return page(request, config.FRONTEND / 'index.html')
