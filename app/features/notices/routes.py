"""The notices' addresses."""

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.web_policy import NO_STORE, owner

from . import view as view_notices


async def notices(request: Request) -> Response:
	return JSONResponse(view_notices(), headers={'Cache-Control': 'no-store'})


async def fitting_notices(request: Request) -> Response:
	state, who = request.app.state, owner(request)
	with state.spending.by(who):
		labels = await state.matcher.labels(state.profiles.get(who).facts(), ask=not state.spending.reached(who))
	return JSONResponse({'labels': labels}, headers=NO_STORE)
