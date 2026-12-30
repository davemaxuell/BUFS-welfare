"""Signing in with Google. The student's browser goes to Google and comes back with a code that works once. The server shows Google
the code and learns the number of the account. No password passes here, and the app asks for no name and no email.

Google describes the steps in https://developers.google.com/identity/openid-connect/openid-connect.
"""

import base64
import json
import re
import time
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, Field

SECONDS = 10


class SignInFailed(Exception):
	"""Google did not say who the student is. The text goes into the log, so it never quotes a code, a token or a number."""


class Answer(BaseModel):
	"""What Google sends for a code. The app needs only the ID token in it."""

	id_token: str


class Claims(BaseModel):
	"""What the app reads in the ID token. It does not look at anything else in there."""

	iss: Literal['https://accounts.google.com', 'accounts.google.com']
	aud: str
	exp: float
	nonce: str
	sub: str = Field(min_length=1, max_length=255)


@dataclass(frozen=True)
class Google:
	"""This app as Google knows it. The two addresses are Google's own. A test puts a made-up Google in their place."""

	client_id: str
	client_secret: str = field(repr=False)
	asks_at: str = 'https://accounts.google.com/o/oauth2/v2/auth'
	answers_at: str = 'https://oauth2.googleapis.com/token'
	transport: httpx.AsyncBaseTransport | None = None

	def address(self, come_back_to: str, state: str, nonce: str) -> str:
		"""Where the student signs in. The scope `openid` alone is the least that Google offers: the number of the account."""
		return f'{self.asks_at}?' + urlencode(
			{
				'client_id': self.client_id,
				'redirect_uri': come_back_to,
				'response_type': 'code',
				'scope': 'openid',
				'state': state,
				'nonce': nonce,
				# On a shared computer somebody else can still be signed in to Google.
				'prompt': 'select_account',
			}
		)

	async def number(self, code: str, come_back_to: str, nonce: str) -> str:
		"""Google's number for the account that came back with this code. It never changes and never goes to somebody else."""
		form = {
			'grant_type': 'authorization_code',
			'code': code,
			'redirect_uri': come_back_to,
			'client_id': self.client_id,
			'client_secret': self.client_secret,
		}
		try:
			async with httpx.AsyncClient(
				trust_env=False, follow_redirects=False, transport=self.transport, timeout=SECONDS
			) as client:
				answer = await client.post(self.answers_at, data=form)
		except httpx.HTTPError as error:
			raise SignInFailed(f'Google cannot be reached ({type(error).__name__})') from None
		if answer.status_code != 200:
			raise SignInFailed(f'Google refused the code ({answer.status_code} {_short(answer)})')
		try:
			claims = Claims.model_validate(_read(Answer.model_validate_json(answer.content).id_token))
		except ValueError:
			raise SignInFailed('Google answered in a form that the app does not know') from None
		# Google itself sent this over HTTPS, in answer to the secret of this app. So its signature needs no check, says the page above.
		if claims.aud != self.client_id or claims.nonce != nonce:
			raise SignInFailed('the answer belongs to another sign-in')
		if claims.exp <= time.time():
			raise SignInFailed('the answer is too old. Is the clock of this computer right?')
		return claims.sub


def google_client(client_id: str, client_secret: str) -> Google | None:
	"""None without the two settings. Then the server has no accounts."""
	if bool(client_id) != bool(client_secret):
		raise ValueError('Set both GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET, or neither of them.')
	return Google(client_id, client_secret) if client_id else None


def _short(answer: httpx.Response) -> str:
	"""Google's own word for what is wrong, such as invalid_client. It tells the owner which setting to correct."""
	try:
		word = answer.json()['error']
	except (ValueError, KeyError, TypeError):
		return 'no reason'
	return word if isinstance(word, str) and re.fullmatch('[a-z_]{1,40}', word) else 'no reason'


def _read(token: str) -> dict:
	"""The middle one of the three parts of an ID token."""
	_, middle, _ = token.split('.')
	return json.loads(base64.urlsafe_b64decode(middle + '=' * (-len(middle) % 4)))
