"""The notices' addresses."""

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.web_policy import NO_STORE, owner

from . import view as view_notices


async def notices(request: Request) -> Response:
	return JSONResponse(view_notices(), headers={'Cache-Control': 'no-store'})


async def fitting_notices(request: Request) -> Response:
	profile = request.app.state.profiles.get(owner(request))
	return JSONResponse({'labels': await request.app.state.matcher.labels(profile.facts())}, headers=NO_STORE)
