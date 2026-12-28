"""The calendar's address."""

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.web_policy import NO_STORE

from . import academic, holidays


async def calendar(request: Request) -> Response:
	return JSONResponse(academic.view() | {'holidays': holidays.view()}, headers=NO_STORE)
