"""The addresses that concern a student as a whole."""

from browser_use.config import CONFIG
from starlette.requests import Request
from starlette.responses import HTMLResponse, Response

from app.core.web_policy import COOKIE, NO_STORE, PAGE_POLICY, browser, known, owner, require_json
from web_tools.search import credentials

from .privacy import privacy_page


async def privacy(request: Request) -> Response:
	"""Reading it leaves no cookie."""
	true_here = {
		'naver': credentials() is not None,
		'deepseek': request.app.state.public_questions,
		'helium-only': not request.app.state.public_questions,
		'usage-data': CONFIG.ANONYMIZED_TELEMETRY,
	}
	page = privacy_page(true_here, request.app.state.contact)
	return HTMLResponse(page, headers={'Content-Security-Policy': PAGE_POLICY, **NO_STORE})


async def forget_me(request: Request) -> Response:
	"""Deletes everything that the app has saved about this student. For a browser that the app does not know, that is nothing.
	So whoever asks twice gets the same answer."""
	require_json(request)
	if known(request):
		await request.app.state.forget(browser(request), owner(request))
	response = Response(status_code=204, headers=NO_STORE)
	response.delete_cookie(COOKIE, httponly=True)
	return response
