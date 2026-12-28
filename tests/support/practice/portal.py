"""A made-up student portal with one leave form. Nobody in it exists.

It runs inside the real container in place of the university. It keeps every request that could carry an answer, so a test can
say when the form was sent.
"""

import asyncio
import contextlib
import json
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

STUDENT, PASSWORD = '홍길동', 'practice-only'
HOME, LOGIN = 'https://m.bufs.ac.kr/Default.aspx', 'https://login.bufs.ac.kr/practice'
LIST, FORM = '/SAHJ/SAHJ1020.ASPX', '/SAHJ/SAHJ1021.ASPX'
SENT, PLACES = '/tmp/sent.json', '/tmp/places.json'

HEAD = f"""<!doctype html><html lang="ko"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<style>body {{ font: 16px/1.6 sans-serif }} th, td {{ height: 80px; text-align: left }} input, select {{ font: inherit }}</style>
<div id="divMember"><span>{STUDENT}</span> (<span id="lbl학번S">20990001</span>)</div><ul><li><a href="#">로그아웃</a></li></ul>"""
PAGES = {
	'/Default.aspx': f'<nav class="navbar-nav"><a href="{LIST}">온라인 휴·복학 신청</a></nav>',
	LIST: f'<div id="content"><h1>온라인 휴·복학 신청</h1><p><a href="{FORM}">휴학신청</a></p></div>',
	FORM: """<div id="content"><h1>휴학신청</h1><form method="post"><table>
<tr><th>휴학구분</th><td><select name="kind"><option value="">선택<option>일반휴학<option>군입대휴학</select></td></tr>
<tr><th>휴학사유</th><td><textarea name="why"></textarea></td></tr><tr><th>비상연락처</th><td><input name="phone"></td></tr>
<tr><th>환불계좌 예금주</th><td><input name="holder"></td></tr></table>
<p><label><input type="checkbox" name="agree" value="1"> 개인정보 이용에 동의합니다.</label></p>
<button name="send" value="1" onclick="return confirm('휴학을 신청하시겠습니까?')">신청</button></form></div>""",
}
ACCEPTED = '<div id="content"><h1>휴학신청</h1><p>휴학 신청이 접수되었습니다.</p></div><script>alert("접수되었습니다.")</script>'
SIGN_IN = f"""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><h1>통합로그인</h1>
<form onsubmit="event.preventDefault(); if (secret.value === '{PASSWORD}') location.href = '{HOME}'">
<p><input id="number"></p><p><input id="secret" type="password"></p><button>로그인</button></form>"""
WHERE = """() => Object.fromEntries([...document.querySelectorAll('input, select, textarea, button')].map(el => {
	const at = el.getBoundingClientRect(), k = devicePixelRatio;
	return [el.name || el.id, [at.x * k, at.y * k, at.width * k, at.height * k]];
}))"""


def keep(path, what):
	Path(path + '.new').write_text(json.dumps(what))
	Path(path + '.new').rename(path)


class Practice:
	def __init__(self):
		self.signed_in, self.sent = False, []
		keep(SENT, self.sent)

	async def answer(self, route):
		"""Every request of the browser ends here."""
		request, address = route.request, urlsplit(route.request.url)
		if request.url.startswith(LOGIN):
			self.signed_in, body = True, SIGN_IN
		elif address.path == '/Default.aspx' and not self.signed_in:
			body = f'<meta charset="utf-8"><button onclick="location.href = \'{LOGIN}\'">통합로그인</button>'
		else:
			body = HEAD + PAGES[address.path] if address.path in PAGES else ''
			if request.method != 'GET' or address.query or not body:
				values = parse_qs(request.post_data or address.query)
				self.sent.append([request.method, address.path, {name: value for name, (value, *_) in values.items()}])
				keep(SENT, self.sent)
				body = HEAD + ACCEPTED
		await route.fulfill(content_type='text/html; charset=utf-8', body=body)


async def run():
	"""The container's own program, with this portal in place of the network."""
	from app.features.student_portal.container import live, worker

	practice = Practice()

	class Window(live.UniversityPortal):
		async def prepare_context(self):
			await self.context.route('**/*', practice.answer)
			await super().prepare_context()
			self.noting = asyncio.create_task(self.keep_places())

		async def keep_places(self):
			"""Tells where each place stands in the picture, so that the test can press it like a person."""
			while True:
				with contextlib.suppress(Exception):
					async with asyncio.timeout(1):
						keep(PLACES, await (self.report or self.page).evaluate(WHERE))
				await asyncio.sleep(0.3)

	live.UniversityPortal = Window
	sys.argv = ['worker', '--live']
	await worker.run()
