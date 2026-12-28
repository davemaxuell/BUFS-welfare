"""A library that is not there."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from tests.support.practice.library import TOKEN

from .practice import library as fiction

API = '/pyxis-api'

# Every address of the signed-in library site that changes something, with the methods that the site gives it.
CHANGES = [
	*(
		f'{API}/1/api/{name}'
		for name in (
			# Loans
			'renew-charges/7',
			'renew-charges-all',
			# From a book's page
			'holds',
			'holds/7',
			'ccl-requests',
			'ccl-requests/7',
			'fcl-requests',
			'ibl-requests',
			'recalls',
			'reservation-requests',
			'absent-book-reports',
			'pdl-requests',
			'send-messages/item-locations',
			# Forms with their own pages
			'acq-requests',
			'dds-requests',
			'ill-requests',
			'keris/wdds-requests',
			'keris/will-requests',
			# Seats
			'seat-charges',
			'seat-charges/7',
			'seat-renewed-charges',
			'seat-discharges',
			'favorite-seats',
			# Study rooms and carrels
			'room-charges',
			'room-charges/7',
			'room-charges/7/checkin',
			'room-renewed-charges',
			'return-room-charges/7',
			'rooms/7/check-arrival',
			'locker-charges',
			# Courses, notices and settings
			'education-courses/7/registrations',
			'change-notice-status/7,8',
			'my-notices/7,8',
			'patron-reject-message-types',
			# Likes, reviews, collections and questions
			'biblio-likes',
			'reviews',
			'patron-collections',
			'bulletins',
			# The account
			'my-info',
			'change-password',
			'withdrawal',
			'update-active-patron-type/7',
		)
	),
	f'{API}/1/homepage-access-log',
	f'{API}/api/logout',
	f'{API}/api/validate',
	f'{API}/api/privacy-policy-agree?agreementNote=x',
	f'{API}/api/device-register',
	f'{API}/api/delete-push-token',
]
# The sign-in, in every way that is not exactly the sign-in.
NEARLY = [
	('POST', f'{API}/api/login?_method=delete'),
	('POST', f'{API}/api/login?'),
	('POST', f'{API}/api/login/'),
	('POST', f'{API}/api/login;a=b'),
	('POST', f'{API}/API/login'),
	('POST', f'/{API}/api/login'),
	('POST', f'{API}/api%2Flogin'),
	('PUT', f'{API}/api/login'),
	('DELETE', f'{API}/api/login'),
]
RISKY = [
	'/er-sso?vendor=somebody',
	'/ER-SSO?vendor=somebody',
	'//er-sso',
	'/%65r-sso',
	'/%2565r-sso',
	'/er-sso;a=b',
	'/assets/..%2fer-sso',
	'/assets/..%5Cer-sso',
	'/proxy-link?url=https://elsewhere.test/',
	f'{API}/proxy-redirect?returnUrl=https://elsewhere.test/&at={TOKEN}',
	f'{API}/1/proxy-redirect?returnUrl=https://elsewhere.test/&at={TOKEN}',
	f'/sso/{TOKEN}',
	f'/SSO/{TOKEN}',
	f'{API}/1/api/my-notices/7',
	f'{API}/1/api/my-notices/7/',
	f'{API}/1/api//my-notices//7',
	f'{API}/1/api/My-Notices/7',
	f'{API}/1/api/my-notices%2F7',
	f'{API}/1/api/holds/7?_method=delete',
	f'{API}/1/api/holds/7?a=b&%5Fmethod=delete',
	f'{API}/1/api/holds/7?_METHOD=DELETE',
]


def write_certificate(path: Path) -> Path:
	x509 = pytest.importorskip('cryptography.x509')
	from cryptography.hazmat.primitives import hashes, serialization
	from cryptography.hazmat.primitives.asymmetric import ec

	key = ec.generate_private_key(ec.SECP256R1())
	name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, fiction.HOST)])
	now = datetime.now(timezone.utc)
	made = (
		x509.CertificateBuilder(
			name, name, key.public_key(), x509.random_serial_number(), now - timedelta(days=1), now + timedelta(days=2)
		)
		.add_extension(x509.SubjectAlternativeName([x509.DNSName(fiction.HOST)]), critical=False)
		.sign(key, hashes.SHA256())
	)
	held = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
	path.write_bytes(held + made.public_bytes(serialization.Encoding.PEM))
	return path


SEND = """requests => Promise.all(requests.map(([method, url]) =>
	fetch(url, {method, redirect: 'manual'}).then(() => null, () => method + ' ' + url)))"""


def tries(address):
	mark = '&' if '?' in address else '?'
	hidden = [f'{address}{mark}_method={name}' for name in ('put', 'delete', 'PUT')]
	yield from ((method, address) for method in ('POST', 'PUT', 'DELETE', 'PATCH'))
	yield from ((method, url) for method in ('POST', 'GET') for url in hidden)
