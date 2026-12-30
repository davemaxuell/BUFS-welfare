"""A made-up Google. It hands out codes and answers for them as strictly as the real one, and nothing leaves the computer."""

import base64
import json
import secrets
import time
from html import escape
from urllib.parse import parse_qs, parse_qsl, urlencode, urlsplit

import httpx
from starlette.applications import Starlette
from starlette.responses import HTMLResponse, JSONResponse
from starlette.routing import Route

from app.features.account.google import Google

CLIENT_ID, CLIENT_SECRET = 'made-up-app', 'made-up-secret'
ACCOUNTS = ('1001', '1002')


class MadeUpGoogle:
	def __init__(self):
		self.codes: dict[str, dict] = {}
		self.changes: dict = {}
		"""What the next answers say differently, for a test of an answer that must be refused."""
		self.app = Starlette(routes=[Route('/auth', self._choose), Route('/token', self._answer, methods=['POST'])])

	def client(self, base: str = 'https://google.test/') -> Google:
		"""The app as this Google knows it. Without `base` its answers come without a network."""
		transport = httpx.ASGITransport(self.app) if base == 'https://google.test/' else None
		return Google(CLIENT_ID, CLIENT_SECRET, asks_at=f'{base}auth', answers_at=f'{base}token', transport=transport)

	def agree(self, address: str, number: str) -> str:
		"""The student chooses this account on Google's page. Returns the address to which Google then sends them."""
		asked = {name: values[0] for name, values in parse_qs(urlsplit(address).query, strict_parsing=True).items()}
		assert asked['client_id'] == CLIENT_ID and asked['response_type'] == 'code' and asked['scope'] == 'openid'
		assert asked['state'] and asked['nonce']
		code = secrets.token_urlsafe(12)
		self.codes[code] = {'number': number, 'nonce': asked['nonce'], 'redirect_uri': asked['redirect_uri']}
		return f'{asked["redirect_uri"]}?{urlencode({"code": code, "state": asked["state"]})}'

	def refuse(self, address: str) -> str:
		asked = parse_qs(urlsplit(address).query)
		return f'{asked["redirect_uri"][0]}?{urlencode({"error": "access_denied", "state": asked["state"][0]})}'

	async def _choose(self, request):
		ways = [(f'account-{number}', self.agree(str(request.url), number)) for number in ACCOUNTS]
		ways.append(('cancel', self.refuse(str(request.url))))
		links = ''.join(f'<p><a id="{name}" href="{escape(address)}">{name}</a></p>' for name, address in ways)
		return HTMLResponse(f'<!doctype html><title>A made-up Google</title><h1>Choose an account</h1>{links}')

	async def _answer(self, request):
		form = dict(parse_qsl((await request.body()).decode()))
		if (form.get('client_id'), form.get('client_secret')) != (CLIENT_ID, CLIENT_SECRET):
			return JSONResponse({'error': 'invalid_client', 'error_description': 'Unauthorized'}, 401)
		# A code works once, and only with the return address for which it was made.
		code = self.codes.pop(form.get('code'), None)
		if form.get('grant_type') != 'authorization_code' or not code or code['redirect_uri'] != form.get('redirect_uri'):
			return JSONResponse({'error': 'invalid_grant', 'error_description': 'Malformed auth code.'}, 400)
		now = int(time.time())
		claims = {'iss': 'https://accounts.google.com', 'azp': CLIENT_ID, 'aud': CLIENT_ID, 'sub': code['number']}
		claims |= {'nonce': code['nonce'], 'iat': now, 'exp': now + 3600} | self.changes
		parts = [{'alg': 'RS256', 'typ': 'JWT'}, {name: value for name, value in claims.items() if value is not None}]
		token = '.'.join(base64.urlsafe_b64encode(json.dumps(part).encode()).decode().rstrip('=') for part in parts)
		return JSONResponse(
			{'access_token': 'x', 'expires_in': 3599, 'scope': 'openid', 'token_type': 'Bearer', 'id_token': f'{token}.signature'}
		)


def sign_in(client, google: MadeUpGoogle, number: str = ACCOUNTS[0], back: str = '/'):
	"""The whole way of a student: to Google, where they choose this account, and back. Returns the last answer of the app."""
	leaving = client.get('/account/google', params={'back': back}, follow_redirects=False)
	assert leaving.status_code == 303
	return client.get(google.agree(leaving.headers['location'], number), follow_redirects=False)
