"""The addresses that concern a student as a whole."""

from browser_use.config import CONFIG
from pydantic import BaseModel, ConfigDict
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import HTMLResponse, Response

from app.core.web_policy import COOKIE, NO_STORE, PAGE_POLICY, browser, owner, require_json
from web_tools.search import credentials

from .invitation import SECONDS, TooManyTries
from .privacy import privacy_page

MAX_BODY = 1000


class Given(BaseModel):
	model_config = ConfigDict(extra='forbid', strict=True)

	code: str


async def enter(request: Request) -> Response:
	"""The invitation code. This is the one address where somebody without an invitation can send something."""
	require_json(request)
	who = owner(request)
	body = bytearray()
	async for chunk in request.stream():
		body.extend(chunk)
		if len(body) > MAX_BODY:
			raise HTTPException(413, 'That is too long for an invitation code.')
	try:
		welcome = request.app.state.invitations.accept(who, Given.model_validate_json(body).code)
	except ValueError as error:
		raise HTTPException(400, 'Send the invitation code.') from error
	except TooManyTries as error:
		raise HTTPException(429, 'Too many wrong codes. Try again in a minute.', {'Retry-After': str(SECONDS)}) from error
	if not welcome:
		raise HTTPException(403, 'That is not the invitation code.')
	return Response(status_code=204, headers=NO_STORE)


async def privacy(request: Request) -> Response:
	"""Reading it needs no invitation and leaves no cookie."""
	true_here = {
		'invitation': request.app.state.invitations.code is not None,
		'naver': credentials() is not None,
		'usage-data': CONFIG.ANONYMIZED_TELEMETRY,
	}
	page = privacy_page(true_here, request.app.state.contact)
	return HTMLResponse(page, headers={'Content-Security-Policy': PAGE_POLICY, **NO_STORE})


async def forget_me(request: Request) -> Response:
	"""Deletes everything that the app has saved about this student. For a browser that the app does not know, that is nothing.
	So whoever asks twice gets the same answer."""
	require_json(request)
	if request.cookies.get(COOKIE):
		await request.app.state.forget(browser(request), owner(request))
	response = Response(status_code=204, headers=NO_STORE)
	response.delete_cookie(COOKIE, httponly=True)
	return response
