"""Portal pages in a real browser that never leaves this computer."""

from pathlib import Path

from app import config
from app.features.student_portal.container.window import BrowserPortal

ROOT = 'https://m.bufs.ac.kr'
# A redirect leaves Playwright's routing, so the browser itself must not be able to find any site.
OFFLINE = ['--host-resolver-rules=MAP * ~NOTFOUND']
PAGES = config.ROOT / 'app/features/student_portal/demo/pages'  # the portal of `--portal-demo`
PRACTICE = Path(__file__).with_name('practice') / 'pages'  # pages that only tests open
LOGIN = 'https://login.bufs.ac.kr/fixture'

ICON_LOGOUT = '<a href="#"><i class="material-icons">lock_open</i> 로그아웃</a>'


async def connected(api, serve):
	"""A reader with a confirmed fictional session. Every request goes to the given handler."""
	portal = BrowserPortal()
	portal.driver = await api.async_playwright().start()
	portal.browser = await portal.driver.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True, args=OFFLINE)
	portal.context = await portal.browser.new_context(service_workers='block')
	await portal.context.route('**/*', serve)
	portal.page = await portal.context.new_page()
	portal.page.on('framenavigated', portal._navigated)
	await portal.page.goto(LOGIN)
	return portal


def pick(view, label):
	"""The 1-based number of the one control with this label."""
	(number,) = [i for i, item in enumerate(view['controls'], 1) if item['label'] == label]
	return number


def campus(*links):
	return ICON_LOGOUT + '<div class="navbar-nav">' + ''.join(f'<a href="{url}">{title}</a>' for url, title in links) + '</div>'
