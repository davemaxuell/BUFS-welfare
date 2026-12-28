"""Fictional web handoff. Every document is bundled and the browser stays offline."""

from pathlib import Path

from app.features.student_portal.container.catalog import HOME
from app.features.student_portal.container.window import BrowserPortal

PAGES = Path(__file__).with_name('pages')
_CAMPUS = 'https://m.bufs.ac.kr'
_LOGIN = 'https://login.bufs.ac.kr/fictional'


class FictionalPortal(BrowserPortal):
	"""The web card starts a simulated student session. There are no login fields or live requests."""

	def __init__(self, *, nested=False):
		super().__init__()
		self.nested = nested
		self._returned = False

	async def prepare_context(self):
		# Use the reader's normal origin checks without reaching the network.
		# A missing fixture, blocked method or unknown URL can never fall through.
		await self.context.set_offline(True)
		await self.context.route('**/*', self._serve)

	async def _serve(self, route):
		request = route.request
		if request.method != 'GET':
			return await route.abort()
		url = request.url
		if url == HOME and not self._returned:
			body = f"""<!doctype html><meta charset="utf-8">
				<button onclick="location.replace('{_LOGIN}')">통합로그인</button>"""
		elif url == _LOGIN:
			self._returned = True
			body = f"""<!doctype html><p>Fictional student</p>
				<script>setTimeout(() => location.replace('{HOME}'), 800)</script>"""
		else:
			file = {
				HOME: 'journey.html' if self.nested else 'home.html',
				_CAMPUS + '/report.html': 'report.html',
				_CAMPUS + '/classes.html': 'classes.html',
				_CAMPUS + '/assessment.html': 'assessment.html',
				_CAMPUS + '/audit.html?year=2024': 'period.html',
				_CAMPUS + '/audit.html?year=2025': 'period-result.html',
				_CAMPUS + '/audit.html?year=2026': 'sections.html',
			}.get(url)
			if not file or not self._returned:
				return await route.fulfill(status=404, body='')
			body = (PAGES / file).read_text(encoding='utf-8')
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=body)
