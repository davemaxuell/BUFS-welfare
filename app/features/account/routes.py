"""The addresses that concern a student as a whole."""

import logging
import re
import secrets
from dataclasses import asdict

from browser_use.config import CONFIG
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from app.core.developer import WRONG_SECONDS, TooManyTries, WrongLogin
from app.core.web_policy import (
	COOKIE,
	NO_STORE,
	PAGE_POLICY,
	NotSignedIn,
	account,
	browser,
	known,
	marked,
	name_browser,
	only_https,
	owner,
	require_json,
	with_fingerprints,
)
from web_tools.search import credentials
from web_tools.searxng import searxng_address

from .accounts import account_of
from .google import Google, SignInFailed
from .privacy import privacy_page

TO_GOOGLE = '/account/google'
FROM_GOOGLE = '/account/google/done'
# What this browser took along to Google. Only a sign-in that began here may end here.
LUGGAGE = 'bufs_google'
LUGGAGE_SECONDS = 600
# The pages of this app to which a student can come back. With any other address a link could lead them to another site.
PAGES = re.compile(r'/(?:privacy#(?:ko|en)-delete|t/[0-9a-f-]{36})?')
# The chat page then opens the sign-in again and says that it did not work.
FAILED = '#sign-in-failed'

logger = logging.getLogger('account')


async def privacy(request: Request) -> Response:
	"""Reading it leaves no cookie."""
	accounts = request.app.state.google is not None
	must_sign_in = accounts and not account(request)
	true_here = {
		'web-search': credentials() is not None,
		'second-search': credentials() is not None and searxng_address() is not None,
		'deepseek': request.app.state.deepseek,
		'helium-only': not request.app.state.deepseek,
		'usage-data': CONFIG.ANONYMIZED_TELEMETRY,
		'own-chrome': request.app.state.own_chrome,
		'container': not request.app.state.own_chrome,
		'accounts': accounts,
		'no-accounts': not accounts,
		'must-sign-in': must_sign_in,
		'can-delete': not must_sign_in,
		'developer-login': request.app.state.developer_login is not None,
	}
	page = marked(request, with_fingerprints(privacy_page(true_here, request.app.state.contact)))
	return HTMLResponse(page, headers={'Content-Security-Policy': PAGE_POLICY, **NO_STORE})


async def forget_me(request: Request) -> Response:
	"""Deletes everything that the app has saved about this student. For a browser that the app does not know, that is nothing.
	So whoever asks twice gets the same answer. With accounts the student must be signed in. Otherwise they would read that
	everything is gone, while their chats are still there."""
	require_json(request)
	if request.app.state.google and not account(request):
		raise NotSignedIn
	if known(request):
		await request.app.state.forget(browser(request), owner(request))
	response = Response(status_code=204, headers=NO_STORE)
	response.delete_cookie(COOKIE, httponly=True)
	return response


async def sign_out(request: Request) -> Response:
	"""Nobody who uses this browser next can see the chats, and a private card that is open here ends. The account keeps all."""
	require_json(request)
	response = Response(status_code=204, headers=NO_STORE)
	if account(request):
		request.app.state.private_sessions.clear(browser(request))
		request.app.state.accounts.sign_out(browser(request))
		response.delete_cookie(COOKIE, httponly=True)
	return response


class SentLogin(BaseModel):
	username: str = Field(max_length=200)
	password: str = Field(max_length=200)


async def developer_mode(request: Request) -> Response:
	"""Turns developer mode on for whoever knows the login of this server, or off again. The answer has all that it changes on the
	page, so an open card can stay open."""
	require_json(request)
	state = request.app.state
	if state.developer_login is None:
		raise HTTPException(404, 'This server has no login for developer mode.')
	if request.method == 'DELETE':
		state.developers.turn_off(owner(request))
	else:
		try:
			sent = SentLogin.model_validate_json(await request.body())
			state.developers.turn_on(owner(request), sent.username, sent.password)
		except WrongLogin:
			raise HTTPException(403, 'Wrong username or password.') from None
		except TooManyTries:
			wait = {'Retry-After': str(WRONG_SECONDS)}
			raise HTTPException(429, 'Too many wrong logins. Try again later.', headers=wait) from None
		except ValueError:
			# A validation error quotes what was sent, so it goes no further.
			raise HTTPException(400, 'Send a username and a password.') from None
	student = owner(request)
	left = state.spending.left(student)
	answer = {
		'on': student in state.developers,
		'left': asdict(left) if left else None,
		'blocked_until': state.misuse.until(student),
	}
	return JSONResponse(answer, headers=NO_STORE)


async def to_google(request: Request) -> Response:
	google = _google(request)
	back = request.query_params.get('back', '')
	state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
	response = RedirectResponse(google.address(_return_address(request), state, nonce), 303, headers=NO_STORE)
	response.set_cookie(
		LUGGAGE,
		f'{state}.{nonce}.{back if PAGES.fullmatch(back) else "/"}',
		max_age=LUGGAGE_SECONDS,
		path=TO_GOOGLE,
		httponly=True,
		samesite='lax',
		secure=only_https(request),
	)
	return response


async def from_google(request: Request) -> Response:
	"""The student is back, from here on signed in. If they changed their mind at Google, they are only back."""
	google = _google(request)
	state, nonce, back = (request.cookies.get(LUGGAGE, '').split('.') + ['', '', ''])[:3]
	if not PAGES.fullmatch(back):
		back = '/'
	number = None
	answer = request.query_params
	if answer.get('error') != 'access_denied':
		try:
			if not state or not secrets.compare_digest(state.encode(), answer.get('state', '').encode()):
				raise SignInFailed('a browser came back that had not left from here')
			if 'code' not in answer:
				raise SignInFailed('Google sent no code')
			number = await google.number(answer['code'], _return_address(request), nonce)
		except SignInFailed as error:
			logger.warning('Google sign-in: %s.', error)
			# The privacy page shows by itself that nobody is signed in.
			back = back if '#' in back else back + FAILED
	response = RedirectResponse(back, 303, headers=NO_STORE)
	response.delete_cookie(LUGGAGE, path=TO_GOOGLE, httponly=True)
	if number:
		# A new cookie, so that somebody who knew the old one is not signed in as well.
		before, now = known(request), name_browser(request, response)
		request.app.state.sign_in(before, now, account_of(number))
	return response


def _google(request: Request) -> Google:
	if google := request.app.state.google:
		return google
	raise HTTPException(404, 'This server has no accounts.')


def _return_address(request: Request) -> str:
	"""Google sends the student only to an address that the owner has registered there, letter by letter."""
	return (request.app.state.public_origin or str(request.base_url).rstrip('/')) + FROM_GOOGLE
