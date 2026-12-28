"""Exercise the actual reader against isolated, fictional documents. No BUFS traffic."""

import asyncio
from pathlib import Path

import pytest

from student_portal.records.bridge import PortalBridge, environment
from student_portal.records.catalog import HOME, REPORTS, Access
from student_portal.records.window import MENU as MENU_READER
from student_portal.records.window import NAVIGATOR, BrowserPortal, on_portal

ROOT = 'https://m.bufs.ac.kr'
# A redirect leaves Playwright's routing, so the browser itself must not be able to find any site.
OFFLINE = ['--host-resolver-rules=MAP * ~NOTFOUND']
PAGES = Path(__file__).parent / 'evaluation/fixtures/portal'
LOGIN = 'https://login.bufs.ac.kr/fixture'
MENU = """
<button>로그아웃</button>
<nav>
<button onmouseover="document.querySelector('nav a').style.display='block'">졸업</button>
<a href="/report" style="display:none">학업 성적 사정표</a>
<a href="/other">졸업사정결과표</a></nav>
"""
REPORT = """
<header>student-secret</header>
<main>
<h2>학업성적사정표</h2>
<table>
<tr><th>졸업기준학점</th><th>취득학점</th><th>부족학점</th></tr>
<tr><td>130</td><td>108</td><td>22</td></tr>
<tr hidden><td>hidden-secret</td></tr>
<tr><td>name@university.test</td></tr>
<tr><td>010-0000-0000</td></tr>
<tr><td>12345678</td></tr>
<tr><td>identifier <input value="input-secret"></td></tr>
<tr><td>pay <button>Submit</button></td></tr>
</table>
</main>
<aside><table><tr><td>another-report-secret</td></tr></table></aside>
"""
EXPECTED = {'state': 'review', 'rows': ['졸업기준학점 130 · 취득학점 108 · 부족학점 22']}
ICON_LOGOUT = '<a href="#"><i class="material-icons">lock_open</i> 로그아웃</a>'
ACCORDION = """
<form id="form1" method="post"><div class="navbar-nav">
  <a href="#" data-toggle="collapse" data-target="#degree" aria-expanded="false">
    <i class="material-icons">school</i> 졸 업
  </a>
  <div id="degree" class="collapse" style="display:none">
    <a href="/report"><span aria-hidden="true">arrow</span>학업 성적 사정표</a>
  </div>
</div></form>"""


@pytest.mark.parametrize(
	'address',
	[
		'https://login.bufs.ac.kr/',
		'https://m.bufs.ac.kr.bad.test/',
		'https://m.bufs.ac.kr@bad.test/',
		'https://other@m.bufs.ac.kr/',
		'http://m.bufs.ac.kr/',
		'data:text/html,fake',
		'https://m.bufs.ac.kr:80/',
		'https://[',
		'javascript:alert(1)',
		'file:///private/test',
	],
)
def test_portal_origin_is_exact(address):
	assert on_portal(HOME) and not on_portal(address)


@pytest.mark.asyncio
@pytest.mark.parametrize('signed_in', [MENU, ICON_LOGOUT + ACCORDION], ids=['hover', 'icon-accordion'])
async def test_auto_open_and_return_never_read_sign_in_or_an_unrelated_report(monkeypatch, signed_in):
	api = pytest.importorskip('playwright.async_api')
	portal = BrowserPortal()
	visited = []
	sso = LOGIN
	pages = {
		HOME: f'<button onclick="setTimeout(() => location.href=\'{sso}\', 150)">통합로그인</button>',
		# Even a visible logout marker on a different domain has no authority.
		sso: MENU + REPORT,
		ROOT + '/signed-in': signed_in,
		ROOT + '/report': REPORT,
	}

	async def serve(route):
		request = route.request
		visited.append((request.method, request.url))
		if request.url not in pages:
			return await route.abort()
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=pages[request.url])

	launch, context = api.BrowserType.launch, api.Browser.new_context

	async def headless(driver, **options):
		options['headless'] = True
		return await launch(driver, **options)

	async def isolated(browser, **options):
		session = await context(browser, **options)
		await session.route('**/*', serve)
		return session

	monkeypatch.setattr(api.BrowserType, 'launch', headless)
	monkeypatch.setattr(api.Browser, 'new_context', isolated)
	monkeypatch.setattr(portal, 'prepare_context', lambda: asyncio.sleep(0))
	try:
		await portal.open()
		assert portal.page.url == sso
		assert not await portal.verify()
		assert await portal.read('credit_audit', True) == {'state': 'expired'}
		assert visited == [('GET', HOME), ('GET', sso)]
		await portal.page.goto(ROOT + '/signed-in', timeout=15000)
		assert await portal.verify()
		await portal.page.evaluate("""() => {
			window.events = [];
			for (const type of ['click', 'submit']) document.addEventListener(type, e => {
				window.events.push(type);
				e.preventDefault();
			});
		}""")
		assert await portal.read('credit_audit', True) == {**EXPECTED, 'targeted': True}
		assert await portal.page.evaluate('window.events') == []
		# Two matching tables require a human choice. A new heading ends the approved scope.
		pages[ROOT + '/report'] = REPORT.replace(
			'</main>',
			"""
			<table><tr><td>Review this</td></tr></table>
			<h2>Another report</h2><table><tr><td>out-of-scope</td></tr></table></main>""",
		)
		preview = await portal.read('credit_audit', True)
		assert not preview.get('targeted')
		assert preview['rows'] == [*EXPECTED['rows'], 'Review this']
		assert all(method == 'GET' for method, _ in visited)
		# The original tab still shows logout. Opening a new login elsewhere
		# in this private browser must nevertheless invalidate the old grant.
		second = await portal.context.new_page()
		await second.goto(LOGIN)
		assert not await portal.valid() and portal.failure == 'signed_out'
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_browser_checks_consent_menu_and_dom_scope(monkeypatch):
	api = pytest.importorskip('playwright.async_api')
	portal = BrowserPortal()
	visited = []
	pages = {HOME: '<button>통합로그인</button>', ROOT + '/report': REPORT}

	async def serve(route):
		request = route.request
		visited.append((request.method, request.url))
		await route.fulfill(
			status=200, content_type='text/html; charset=utf-8', body=pages.get(request.url, '<button>로그아웃</button>')
		)

	launch, context = api.BrowserType.launch, api.Browser.new_context

	async def test_launch(driver, **options):
		assert options['headless'] is True and options['chromium_sandbox']
		options['headless'] = True
		return await launch(driver, **options)

	async def test_context(browser, **options):
		assert options['service_workers'] == 'block' and not options['accept_downloads']
		session = await context(browser, **options)
		await session.route('**/*', serve)
		return session

	monkeypatch.setattr(api.BrowserType, 'launch', test_launch)
	monkeypatch.setattr(api.Browser, 'new_context', test_context)
	monkeypatch.setattr(portal, 'prepare_context', lambda: asyncio.sleep(0))
	try:
		await portal.open()
		main = portal.page
		await main.wait_for_load_state()
		assert portal.marker is None and portal.current_report is None
		await main.set_content(MENU)
		assert not await portal.verify()
		assert not await portal.verify(refresh=True)
		assert await portal.read('credit_audit', True) == {'state': 'expired'}
		await main.goto(LOGIN)
		assert not await portal.verify()
		assert not await portal.verify(refresh=True)
		await main.goto(HOME)
		await main.set_content(MENU + '<input type="password">')
		assert not await portal.verify()
		for body in [
			'<input type="text" value="로그아웃">',
			'<input type="submit" value="로그아웃" hidden>',
			'<input type="submit" value="로그아웃" disabled>',
			'<a href="#"><i class="material-icons">logout</i></a>',
			'<a href="#">lock_open 로그아웃</a>',
			'<button><i class="material-icons">lock_open</i> 로그아웃 방법</button>',
			'<a href="#"><span style="display:none">로그아웃</span></a>',
			'<div style="opacity:0">' + ICON_LOGOUT + '</div>',
			'<input type="password">' + ICON_LOGOUT,
			'<input id="btnSSOLogin" type="submit" value="통합로그인">' + ICON_LOGOUT,
			'<input id="btnSSOLogin" type="submit" value="통합로그인">' + MENU,
		]:
			await main.set_content(body)
			assert not await portal.verify(refresh=True)
		await main.set_content(MENU.replace('<button>로그아웃</button>', '<input type="submit" value="통합 로그아웃">'))
		portal.returned = False
		assert not await portal.verify()
		assert await portal.verify(refresh=True)
		assert visited == [('GET', HOME), ('GET', LOGIN), ('GET', HOME)]
		assert await portal.read('credit_audit', True) == {**EXPECTED, 'targeted': True}
		assert visited[-1] == ('GET', ROOT + '/report')
		assert await portal.read('credit_audit') == EXPECTED
		assert await portal.read('grades') == {'state': 'expired'}
		# A dynamically rendered report grid in a visible same-origin frame.
		pages[ROOT + '/grid'] = """
		<main><div role="grid" aria-label="학업성적사정표">
		<div role="row"><span role="columnheader">전공 부족학점</span></div>
		<div role="row"><span role="gridcell">6</span></div>
		<div hidden role="row"><span role="gridcell">hidden-canary</span></div>
		</div></main>"""
		await portal.report.set_content('<iframe hidden src="/grid"></iframe>')
		assert await portal.read('credit_audit') == {'state': 'manual'}
		await portal.report.locator('iframe').evaluate('el=>el.hidden=false')
		assert await portal.read('credit_audit') == {'state': 'review', 'rows': ['전공 부족학점 6']}
		# A replaced sign-out control (including a different login) cannot revive the old grant.
		await main.set_content(MENU)
		assert not await portal.valid()
		assert await portal.read('credit_audit') == {'state': 'expired'}
		assert not await portal.verify()
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_recheck_keeps_the_original_logout_element_and_only_follows_the_associated_report():
	api = pytest.importorskip('playwright.async_api')
	portal = BrowserPortal()
	visited = []

	async def serve(route):
		visited.append((route.request.method, route.request.url))
		body = ICON_LOGOUT + '<main></main>' if route.request.url == HOME else '<p>Sign in</p>'
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=body)

	try:
		portal.driver = await api.async_playwright().start()
		portal.browser = await portal.driver.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True, args=OFFLINE)
		portal.context = await portal.browser.new_context(service_workers='block')
		await portal.context.route('**/*', serve)
		main = portal.page = await portal.context.new_page()
		main.on('framenavigated', portal._navigated)
		await main.goto(LOGIN)
		await main.goto(HOME)
		portal.returned = False
		assert not await portal.verify()
		assert await portal.verify(refresh=True)
		assert await main.locator('i.material-icons').inner_text() == 'lock_open'

		async def menu(html):
			await main.locator('main').evaluate('(node, html) => node.innerHTML = html', html)
			return await portal._target('credit_audit')

		assert await menu(ACCORDION) == ROOT + '/report'
		# A page-level shortcut with the same name cannot override the
		# report bound to the approved menu's own disclosure.
		await menu(ACCORDION + '<a href="/outside">학업성적사정표</a>')
		args = {'group': '졸업', 'title': '학업성적사정표', 'path': []}
		top = await portal.page.evaluate(NAVIGATOR + '.inspect', args)
		assert top == {'kind': 'branches', 'options': [{'label': '졸 업'}]}
		args['path'] = ['졸 업']
		link = await portal.page.evaluate(NAVIGATOR + '.inspect', args)
		assert link['options'] == [{'label': '학업성적사정표', 'url': ROOT + '/report'}]
		assert await main.evaluate(MENU_READER + '.groups', '') == ['졸 업']
		assert await main.evaluate(MENU_READER + '.groups', '졸업') == []
		assert await menu(ACCORDION.replace('degree', 'next-term')) == ROOT + '/report'
		assert await menu(ACCORDION.replace('data-target="#degree"', 'aria-controls="degree"')) == ROOT + '/report'
		for invalid in [
			ACCORDION.replace('id="degree"', 'id="unrelated"'),
			ACCORDION.replace('href="#"', 'href="/account"'),
			ACCORDION.replace('href="/report"', 'href="/report" onclick="return false"'),
			ACCORDION.replace('href="/report"', 'href="https://other.example.test/report"'),
			ACCORDION.replace('href="/report"', 'href="#"'),
			ACCORDION.replace('href="/report"', 'hidden href="/report"'),
			ACCORDION.replace('href="/report"', 'style="display:none" href="/report"'),
			ACCORDION.replace('href="/report"', 'aria-disabled="true" href="/report"'),
			ACCORDION.replace('</a>\n  </div>', '</a><a href="/different">학업성적사정표</a>\n  </div>'),
			ACCORDION.replace('학업 성적 사정표', '다른 표') + '<a href="/outside">학업성적사정표</a>',
			ACCORDION + '<div id="degree"></div>',
		]:
			assert await menu(invalid) is None
		assert visited == [('GET', LOGIN), ('GET', HOME)]
		await main.locator('body > a').evaluate('el => el.replaceWith(el.cloneNode(true))')
		assert not await portal.valid()
		assert not await portal.verify(refresh=True)
	finally:
		await portal.close()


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


def came(view, line):
	"""Which reply brought this line: the one that opened the page, the latest one, or none that is known."""
	born = view['born'][view['lines'].index(line)]
	return 'unknown' if born == -1 else 'opened' if born == view['entry'] else 'latest' if born == view['turn'] else 'earlier'


@pytest.mark.asyncio
async def test_agent_walks_real_menus_rejects_changes_and_follows_links_inside_the_page():
	api = pytest.importorskip('playwright.async_api')
	log = []
	files = {
		HOME: 'journey.html',
		ROOT + '/audit.html?year=2024': 'period.html',
		ROOT + '/audit.html?year=2025': 'period-result.html',
		ROOT + '/audit.html?year=2026': 'sections.html',
		ROOT + '/assessment.html': 'assessment.html',
	}

	async def serve(route):
		log.append((route.request.method, route.request.url))
		if route.request.url == ROOT + '/gone.html':
			return await route.fulfill(status=410, content_type='text/html; charset=utf-8', body='<h2>error-canary</h2>')
		path = files.get(route.request.url)
		body = (PAGES / path).read_text(encoding='utf-8') if path else '<p>Fixture</p>'
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=body)

	portal = await connected(api, serve)
	try:
		main = portal.page
		key = 'credit_audit'
		assert await portal.navigate('survey', key) == {'state': 'expired'}
		await main.goto(HOME)
		assert await portal.verify()

		async def choose(view, i):
			return await portal.navigate('follow', key, view['cursor'], i)

		async def use(view, label, **extra):
			return await portal.navigate('use', key, view['cursor'], pick(view, label), **extra)

		assert await portal.navigate('survey', 'contact_details') == {'state': 'expired'}
		key = 'degree_exam'
		exam = await portal.navigate('survey', key)
		gone = await choose(await choose(exam, 1), 1)
		assert gone['state'] == 'branches' and not gone['options'] and await portal.valid()
		assert 'error-canary' not in str(gone)
		assert (await portal.navigate('back', key, gone['cursor']))['options'] == exam['options']
		assert log.pop() == ('GET', ROOT + '/gone.html')
		key = 'credit_audit'
		view = await portal.navigate('survey', key)
		assert view['options'] == ['학사 자료', '학위 및 졸업 심사']
		dead = await choose(view, 1)
		assert dead['options'] == []
		root = await portal.navigate('back', key, dead['cursor'])
		link = await choose(await choose(root, 2), 1)
		assert link['state'] == 'link'
		elem = main.locator('#audit a').first
		await elem.evaluate("a => a.setAttribute('href','/changed')")
		assert await choose(link, 1) == {'state': 'changed'}
		assert await choose(link, 1) == {'state': 'expired'}
		await elem.evaluate("a => a.setAttribute('href','/audit.html?year=2024')")
		assert log == [('GET', LOGIN), ('GET', HOME)]
		link = await choose(await choose(await portal.navigate('survey', key), 2), 1)
		first = await choose(link, 1)
		assert any('취득학점 108' in line for line in first['lines'])
		assert 'http' not in str(first)
		last = await use(first, '2025')
		assert any('학년도 2025 · 전체 부족학점 17' in line for line in last['lines'])
		assert 'canary' not in str(last).replace('another-canary', '')
		again = await use(last, '이전 화면으로 돌아가기')
		assert again['lines'] == first['lines'] and not any(item['kind'] == 'back' for item in again['controls'])
		tables = await use(again, '2026')
		assert '과목별 이수 내역' in tables['lines'] and '학년도 2026 · 전체 부족학점 11' in tables['lines']
		await portal.report.evaluate("document.querySelector('h2').textContent = 'Something else'")
		assert await use(tables, '2024') == {'state': 'changed'}
		assert 'Something else' in str(await portal.navigate('look', key))
		assert await use(again, '2026') == {'state': 'expired'}
		assert log == [
			('GET', url)
			for url in [
				LOGIN,
				HOME,
				ROOT + '/audit.html?year=2024',
				ROOT + '/audit.html?year=2025',
				ROOT + '/audit.html?year=2024',
				ROOT + '/audit.html?year=2026',
			]
		]
		assert await portal.assist('graduation_result') == {'state': 'expired'}
		assert await portal.assist(key) == {'state': 'manual'}
	finally:
		await portal.close()


def campus(*links):
	return ICON_LOGOUT + '<div class="navbar-nav">' + ''.join(f'<a href="{url}">{title}</a>' for url, title in links) + '</div>'


async def explorer(api, key, log):
	"""The fictional page behind a real catalog address, opened through its direct menu link."""
	report = REPORTS[key]
	body = (PAGES / 'explorer.html').read_text(encoding='utf-8')

	async def serve(route):
		request = route.request
		log.append((request.method, request.url.removeprefix(ROOT)))
		if request.method == 'POST':
			text = '국가장학금 HONG GILDONG'
		elif request.url == HOME:
			text = campus((report.address, report.title))
		else:
			text = body if request.url == ROOT + report.address else '<div id="content"><p>세부 기준입니다</p></div>'
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=text)

	portal = await connected(api, serve)
	await portal.page.goto(HOME)
	assert await portal.verify()
	link = await portal.navigate('survey', key)
	assert link['state'] == 'link' and link['options'] == [report.title]
	log.clear()
	return portal, await portal.navigate('follow', key, link['cursor'], 1)


@pytest.mark.asyncio
async def test_page_view_shows_lines_and_controls_but_never_who_the_student_is():
	api = pytest.importorskip('playwright.async_api')
	portal, view = await explorer(api, 'aid_confirmation', [])
	try:
		assert view['lines'] == [
			'# 교내장학 안내',
			'[본인] ([본인]) 학생의 장학 내역입니다. 문의 [전화번호], [이메일]',
			'[개인정보]',
			'최종변동일자 2026-03-02',
			'전체학점(취득/기준) · 108/130',
			'최종합격여부 · (빈칸)',
		]
		assert [(c['kind'], c['label'], c['active']) for c in view['controls']] == [
			('tab', '교내장학금', True),
			('tab', '국가장학금', False),
		]
		assert 'canary' not in str(view)
		other = await portal.navigate('use', 'aid_confirmation', view['cursor'], 2)
		assert '학기 2026-1 · 장학금 근로 [본인] · 금액 500,000' in other['lines']
		assert 'hong' not in str([view, other]).lower() and 'canary' not in str(other)
		assert {c['label']: c['usable'] for c in other['controls'] if c['kind'] == 'link'} == {'세부 안내': True, '외부': False}
		field = other['controls'][pick(other, '교과목명') - 1]
		assert field == {'kind': 'field', 'label': '교과목명', 'usable': True, 'row': '학년도 · [입력칸] · 교과목명 · [입력칸]'}
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_press_sends_at_most_one_post_and_a_question_is_always_declined():
	api = pytest.importorskip('playwright.async_api')
	key, log = 'aid_confirmation', []
	portal, view = await explorer(api, key, log)
	try:

		async def use(view, label, **extra):
			return await portal.navigate('use', key, view['cursor'], pick(view, label), **extra)

		view = await use(view, '국가장학금')
		assert view['turn'] == view['entry'] and view['born'][-1] == -1
		view = await use(view, '학년도', option=0)
		assert view['controls'][pick(view, '학년도') - 1]['selected'] == 0 and view['turn'] == view['entry']
		view = await use(view, '교과목명', text='영어')
		assert log == [('GET', REPORTS[key].address)]
		view = await use(view, '조회')
		assert view['turn'] == view['entry'] + 1 == view['born'][-1]
		assert any('학기 2025-2 · 장학금 국가장학금' in line and '금액 2' in line for line in view['lines'])
		assert log == [('GET', REPORTS[key].address), ('POST', REPORTS[key].address)]
		assert view['controls'][pick(view, '자세히') - 1]['row'].startswith('학기 2025-2')
		view = await use(view, '저장')
		assert view['notices'] == ['기간이 아닙니다. [본인]', '저장하시겠습니까?'] and 'saved' not in str(view['lines'])
		view = await use(view, '세부 안내')
		assert view['lines'] == ['세부 기준입니다'] and view['page'] == key
		view = await use(view, '이전 화면으로 돌아가기')
		assert view['lines'][0] == '# 교내장학 안내'
		assert [entry for entry in log if entry[0] != 'GET'] == [('POST', REPORTS[key].address)]
		assert await use({**view, 'cursor': '0' * 32}, '국가장학금') == {'state': 'expired'}
	finally:
		await portal.close()


DORMS = ('외성생활관', '거성경원아파트', '학생기숙사')


@pytest.mark.asyncio
@pytest.mark.parametrize('sends', [False, True], ids=['waits for the lookup button', 'loads when chosen'])
async def test_the_agent_can_choose_which_dormitory_a_bill_is_for(sends):
	api = pytest.importorskip('playwright.async_api')
	report, log = REPORTS['dorm_bill'], []
	submit = ' onclick="this.form.submit()"'

	def page(chosen, looked_up):
		marks = ''.join(
			f'<input type="radio" name="dorm" id="d{i}" value="{i}"{" checked" * (i == chosen)}{submit * sends}>'
			f'<label for="d{i}">{name}</label>'
			for i, name in enumerate(DORMS)
		)
		bill = f'<table><tr><th>구분</th><td>{DORMS[chosen]}</td></tr><tr><th>가상계좌</th><td>부산은행 101 2345 6789 01</td></tr><tr><th>납부금액</th><td>912,000</td></tr></table>'
		shown = bill if looked_up and chosen == 1 else f'<h4>[ {DORMS[chosen]} ] 출력 가능한 대상자가 아닙니다.</h4>'
		return (
			f'{ICON_LOGOUT}<div id="content"><h3>기숙사납부고지서 출력</h3><form method="post">{marks}'
			f'<input type="checkbox" id="agree"><label for="agree">동의</label><button>조회</button></form>{shown}</div>'
		)

	async def serve(route):
		request = route.request
		log.append((request.method, request.url.removeprefix(ROOT)))
		if request.url == HOME:
			text = campus((report.address, report.title))
		else:
			text = page(int(request.post_data.split('=')[1]) if request.method == 'POST' else 2, request.method == 'POST')
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=text)

	portal = await connected(api, serve)
	try:
		await portal.page.goto(HOME)
		assert await portal.verify()
		link = await portal.navigate('survey', 'dorm_bill')
		view = await portal.navigate('follow', 'dorm_bill', link['cursor'], 1)
		assert '# [ 학생기숙사 ] 출력 가능한 대상자가 아닙니다.' in view['lines']
		(dorm,) = [item for item in view['controls'] if item['kind'] == 'choice']
		assert dorm['options'] == list(DORMS) and dorm['selected'] == 2 and dorm['usable']
		view = await portal.navigate('use', 'dorm_bill', view['cursor'], view['controls'].index(dorm) + 1, option=1)
		assert next(item for item in view['controls'] if item['kind'] == 'choice')['selected'] == 1
		if not sends:
			assert [method for method, _ in log if method == 'POST'] == []
			view = await portal.navigate('use', 'dorm_bill', view['cursor'], pick(view, '조회'))
		assert view['lines'][-3:] == ['구분 · 거성경원아파트', '가상계좌 · 부산은행 [번호]', '납부금액 · 912,000']
		assert [entry for entry in log if entry[0] == 'POST'] == [('POST', report.address)]
	finally:
		await portal.close()


TITLES = (
	'년도(Year)|학기(Semester)|학번(Student ID)|성명(Name)|TOPIK등급(TOPIK Grade)|TOPIK취득일(TOPIK Acquisition Date)|지급여부(Payment status)'
	'|지급금액(Scholarship Amount)|지급날짜(Scholarship Payment Date)|은행(BankName)|계좌번호(Account Number)|예금주(Account Name)|비고(Remark)'
).split('|')
AID = '2026|1|20231234|NGUYEN LAN|4급|2026-05-20|지급완료|400,000|2026-06-30|부산은행|10-2345-67|TRAN MINH|1차'.split('|')
_HEADS, _CELLS = (''.join(f'<{tag}>{text}</{tag}>' for text in texts) for tag, texts in (('th', TITLES), ('td', AID)))
PAID = '년도(Year) 2026 · 학기(Semester) 1 · TOPIK등급(TOPIK Grade) 4급 · TOPIK취득일(TOPIK Acquisition Date) 2026-05-20 · 지급여부(Payment status) 지급완료 · 지급금액(Scholarship Amount) 400,000 · 지급날짜(Scholarship Payment Date) 2026-06-30 · 비고(Remark) 1차'


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'table,shown',
	[
		(f'<table><tr>{_HEADS}</tr><tr>{_CELLS}</tr></table>', [PAID]),
		(f'<table><tr>{_HEADS}</tr></table><table><tr>{_CELLS}</tr></table>', []),
		(f'<table><tr><td><table><tr>{_HEADS}</tr><tr>{_CELLS}</tr></table></td></tr></table>', []),
		(f'<table><tr>{_HEADS}</tr><tr><td>신규</td>{_CELLS}</tr></table>', []),
		(f'<table><tr>{_HEADS}</tr><tr><td colspan="13">신청한 내역이 없습니다.</td></tr></table>', ['신청한 내역이 없습니다.']),
	],
	ids=['as expected', 'titles in a table of their own', 'inside another table', 'one more cell than titles', 'nothing yet'],
)
async def test_bank_details_beside_a_scholarship_are_never_read(table, shown):
	api = pytest.importorskip('playwright.async_api')
	key = 'topik'
	report = REPORTS[key]
	filters = '<table><tr><th>년도(Year) :</th><td><input type="number" value="2026"></td><th>성명(Name) :</th><td><input value="NGUYEN LAN" disabled></td></tr></table>'

	async def serve(route):
		body = (
			campus((report.address, report.title))
			if route.request.url == HOME
			else f'{ICON_LOGOUT}<div id="content"><h3>장학금신청목록</h3>{filters}<button type="button">Reference</button>{table}</div>'
		)
		await route.fulfill(
			status=200, content_type='text/html; charset=utf-8', body='<!doctype html><meta charset="utf-8">' + body
		)

	portal = await connected(api, serve)
	try:
		await portal.page.goto(HOME)
		assert await portal.verify()
		link = await portal.navigate('survey', key)
		view = await portal.navigate('follow', key, link['cursor'], 1)
		assert [line for line in view['lines'] if not line.startswith('#') and ' | ' not in line] == shown
		assert not any(word in str(view) for word in ('부산은행', '10-2345-67', 'TRAN', 'NGUYEN', '20231234'))
		assert [item['label'] for item in view['controls'] if item['usable']] == ['년도(Year) :', 'Reference']
		assert await portal.read(key, True) == {'state': 'manual'}
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_application_pages_can_be_read_but_only_the_student_can_fill_them_in():
	api = pytest.importorskip('playwright.async_api')
	key, log = 'scholarship', []
	assert REPORTS[key].access is Access.FILL
	portal, view = await explorer(api, key, log)
	try:
		view = await portal.navigate('use', key, view['cursor'], 2)
		usable = {item['label']: item['usable'] for item in view['controls']}
		assert usable == {
			'교내장학금': True,
			'국가장학금': True,
			'학년도': False,
			'교과목명': False,
			'조회': False,
			'저장': False,
			'세부 안내': True,
			'외부': False,
		}
		assert await portal.navigate('use', key, view['cursor'], pick(view, '저장')) == {'state': 'expired'}
		assert log == [('GET', REPORTS[key].address)]
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_recheck_in_the_same_portal_document_and_explicit_stop_conditions():
	api = pytest.importorskip('playwright.async_api')
	visits = []

	async def serve(route):
		visits.append(route.request.url)
		body = {HOME: (PAGES / 'redraw.html').read_text(encoding='utf-8'), LOGIN: '<p>Login</p>', ROOT + '/report.html': REPORT}[
			route.request.url
		]
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=body)

	async with api.async_playwright() as driver:
		browser = await driver.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True, args=OFFLINE)

		async def connect():
			portal = BrowserPortal()
			portal.context = await browser.new_context(service_workers='block')
			await portal.context.route('**/*', serve)
			main = portal.page = await portal.context.new_page()
			main.on('framenavigated', portal._navigated)
			await main.goto(LOGIN)
			await main.goto(HOME)
			assert await portal.verify()
			return portal

		portal = await connect()
		await portal.page.locator('header a').evaluate('el => el.replaceWith(el.cloneNode(true))')
		assert await portal.probe() == 'uncertain'
		assert await portal.valid()
		key = 'credit_audit'
		menu = await portal.navigate('survey', key)
		link = await portal.navigate('follow', key, cursor=menu['cursor'], choice=2)
		assert link['state'] == 'link'
		result = await portal.navigate('follow', key, cursor=link['cursor'], choice=1)
		assert result['state'] == 'page' and '22' in str(result['lines'])
		assert visits == [LOGIN, HOME, ROOT + '/report.html']
		await portal.close()

		for mutation, expected in [
			('el.remove()', 'unconfirmed'),
			('el.parentElement.replaceWith(el.parentElement.cloneNode(true))', 'unconfirmed'),
			('el.previousSibling.textContent = "different"', 'unconfirmed'),
			('el.previousSibling.textContent = "different"; el.replaceWith(el.cloneNode(true))', 'unconfirmed'),
			('const next = el.cloneNode(true); next.href = "/other"; el.replaceWith(next)', 'unconfirmed'),
			('const field = document.createElement("input"); field.type = "password"; document.body.append(field)', 'signed_out'),
		]:
			portal = await connect()
			await portal.page.locator('header a').evaluate('el => {' + mutation + '}')
			assert not await asyncio.wait_for(portal.valid(), 6)
			assert portal.failure == expected and not await portal.verify(refresh=True)
			assert await portal.navigate('survey', key) == {'state': 'expired'}
			await portal.close()
		assert visits.count(ROOT + '/report.html') == 1
		await browser.close()


@pytest.mark.asyncio
async def test_student_controls_forms_and_non_link_reports():
	api = pytest.importorskip('playwright.async_api')
	portal = BrowserPortal()
	visited = []

	async def serve(route):
		visited.append(route.request.url)
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=MENU + REPORT)

	try:
		portal.driver = await api.async_playwright().start()
		portal.browser = await portal.driver.chromium.launch(channel='chrome', headless=True, chromium_sandbox=True, args=OFFLINE)
		portal.context = await portal.browser.new_context(service_workers='block')
		await portal.context.route('**/*', serve)
		main = portal.page = await portal.context.new_page()
		await main.goto('https://wrong.test/')
		assert not await portal.verify()
		main.on('framenavigated', portal._navigated)
		await main.goto(LOGIN)
		await main.goto(HOME)
		await main.set_content("""<button>로그아웃</button><nav>
			<a href="javascript:throw 1" onmouseover="document.body.dataset.report='shown'" onclick="document.body.remove()">학업성적사정표</a>
			<a href="https://wrong.test/grades">개인성적 조회</a>
			<a href="/private">개인정보 변경</a><a href="/post" onclick="return false">중간고사 성적조회</a>
			<a download href="/download">시험강의실 조회</a>
			</nav><h3>Wrong report</h3><table><tr><td>secret</td></tr></table>""")
		assert await portal.verify()
		for key in ['grades', 'contact_details', 'midterm', 'exam_room', 'credit_audit']:
			assert await portal.read(key, True) == {'state': 'manual'}
		assert await main.locator('body').get_attribute('data-report') == 'shown'
		assert visited == ['https://wrong.test/', LOGIN, HOME]
		tab = await portal.context.new_page()
		await tab.goto('https://wrong.test/another')
		assert await portal.read('credit_audit') == {'state': 'manual'}
		await tab.goto(ROOT + '/manual')
		assert await portal.read('credit_audit') == EXPECTED
		await tab.set_content(REPORT + '<input type=password>')
		assert await portal.read('credit_audit') == {'state': 'manual'}
		await main.reload()
		assert not await portal.valid()
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_worker_pipe_without_launching_or_contacting_a_site(monkeypatch):
	pytest.importorskip('playwright')
	monkeypatch.setenv('GEMINI_API_KEY', 'never-forward')
	monkeypatch.setenv('DEBUG', 'never-forward')
	assert 'never-forward' not in environment().values()
	worker = PortalBridge()
	process = worker.process = await worker._spawn()
	try:
		assert not await worker.verify() and not await worker.valid()
		with pytest.raises(ValueError):
			await worker.read('https://wrong.test/')
	finally:
		await worker.close()
	assert process.returncode == 0 and not await worker.valid()


@pytest.mark.asyncio
@pytest.mark.parametrize('broken', [False, True], ids=['every-sheet', 'missing-sheet'])
async def test_a_printed_document_is_read_whole_or_not_at_all(broken):
	api = pytest.importorskip('playwright.async_api')
	key = 'credit_audit'
	path = REPORTS[key].address
	visited = []

	async def serve(route):
		request = route.request
		visited.append((request.method, request.url))
		if request.url == HOME:
			body = campus((path, REPORTS[key].title))
		elif request.url == ROOT + path:
			body = (PAGES / ('printed.html' if request.method == 'POST' else 'inquiry.html')).read_text(encoding='utf-8')
			if broken:
				body = body.replace('next.onclick = () => show(second);', '')
		else:
			assert request.url == LOGIN
			body = '<p>Fictional challenge</p>'
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=body)

	portal = await connected(api, serve)
	try:
		await portal.page.goto(HOME)
		assert await portal.verify()
		link = await portal.navigate('survey', key)
		form = await portal.navigate('follow', key, link['cursor'], 1)
		assert 'canary' not in str(form) and form['controls'][pick(form, '조회') - 1]['usable']
		sheet = await portal.navigate('use', key, form['cursor'], pick(form, '조회'))
		if broken:
			assert '부족학점' not in str(sheet['lines']) and '끝까지 읽지 못해' in sheet['notices'][0]
		else:
			assert not sheet['notices']
			for line in [
				'전공 · 졸업(기준) 40 · 취득학점 35 · 부족학점 5',
				'총계 · 졸업(기준) 130 · 취득학점 108 · 부족학점 22',
				'[본인] · 학업 성적',
				'영어회화 · 3 · A+',
				'한국사 · 2 · B+',
			]:
				assert line in sheet['lines']
		assert '홍길동' not in str(sheet)
		assert visited == [('GET', LOGIN), ('GET', HOME), ('GET', ROOT + path), ('POST', ROOT + path)]
		assert await portal.navigate('use', key, form['cursor'], 1) == {'state': 'expired'}
	finally:
		await portal.close()


NOTICE = """<div id="content"><h1>안내</h1>
<label for="year">학년도</label><select id="year"><option>2025</option><option selected>2026</option></select>
<label for="college">단과대학</label><select id="college"><option>전체</option><option>아시아대학</option></select>
<button type="button" id="find">조회</button>
<button type="button" onclick="location.href='/SAJH/SAJH9999.ASPX?no=3'">상세</button>
<button type="button" onclick="location.href='/other'">다른 메뉴</button>
<button type="button" onclick="window.open('/SAJH/SAJH9999.ASPX?no=4')">새 창</button>
<button type="button" onclick="document.forms[0].submit()">이동</button><form method="post"></form>
<a href="#" onclick="document.querySelector('#shown').textContent='펼친 자료'">펼치기</a>
<a href="/SAJH/SAJH9999.ASPX?no=5#list">목록 위치</a>
<iframe src="/SAHJ/SAHJ1030.ASPX" style="width:300px;height:100px"></iframe>
<a href="/SAJH/SAJH9996.ASPX">표 안내</a>
<a href="/SAJH/SAJH9998.ASPX">없는 안내</a><a href="/SAJH/SAJH9997.ASPX">옮겨진 안내</a>
<p id="shown">2026 자료</p>
<iframe id="viewer" style="width:600px;height:300px"></iframe></div>
<script>
  const sheets = { 2025: ['2025 지급액 300,000원', '2025 합계 300,000원'], 2026: ['2026 지급액 900,000원', '2026 합계 900,000원'] };
  const draw = year => {
    const doc = document.querySelector('#viewer').contentDocument;
    let at = 0;
    const show = () => {
      doc.body.innerHTML = `<p>${sheets[year][at]}</p><button title="앞 페이지로 이동">‹</button><button title="뒷 페이지로 이동">›</button>`;
      const [back, next] = doc.querySelectorAll('button');
      back.disabled = at === 0; next.disabled = at === 1;
      back.onclick = () => { at--; show(); }; next.onclick = () => { at++; show(); };
    };
    show();
  };
  draw(2026);
  document.querySelector('#college').onchange = () => fetch(location.href, { method: 'POST' });
  document.querySelector('#find').onclick = async () => {
    await fetch(location.href, { method: 'POST' });
    setTimeout(() => draw(document.querySelector('#year').value), 300);
  };
</script>"""
TABLES = """<div id="content">
<table><tr><th rowspan="3">주소</th><td>46234</td></tr><tr><td>부산시 금정구</td></tr><tr><td>101동 1202호</td></tr></table>
<table><tr><th rowspan="2">주소</th><th>우편번호</th><td>46234</td></tr><tr><th>기본주소</th><td>부산시 금정구</td></tr></table>
<table><tr><th rowspan="2">인적사항</th><th>주소</th><td>부산시 금정구</td></tr><tr><th>학년</th><td>4</td></tr></table>
<table><tr><td>국적</td><td><span></span></td><td>주소</td><td>부산시 금정구</td></tr></table>
<table><tr><th>주소</th></tr><tr><td>46234</td><td>부산시 금정구</td></tr></table>
<table><tr><th rowspan="2">학년도</th><th colspan="2">성적</th></tr><tr><th>과목</th><th>등급</th></tr>
<tr><td rowspan="2">2026</td><td>영어</td><td>A</td></tr><tr><td>한국사</td><td>B</td></tr></table>
<table><tr><td>계좌번호</td><td><input type="text"></td></tr><tr><td>신청상태</td><td>승인</td></tr></table></div>"""
DETAIL = '<div id="content"><p>세부 기준입니다</p><button type="button">신청 취소</button><a href="/SAJH/SAJH9999.ASPX?cmd=1">다시</a></div>'


def led_to(address, body='<p>다른 화면</p>'):
	"""What is left in the browser after the portal redirected it. A real redirect would leave the fixture."""
	return f'<!doctype html><meta charset="utf-8"><script>history.replaceState(null, "", "{address}")</script>{body}'


async def notice(api, key, reply=200, delay=0, posted='', opened=''):
	"""A lookup page with a print viewer, buttons that lead elsewhere, and two dead links."""
	report = REPORTS[key]
	away = [opened] if opened else []

	async def serve(route):
		request = route.request
		path = request.url.removeprefix(ROOT)
		if request.method == 'POST':
			await asyncio.sleep(delay)
			if posted:
				return await route.fulfill(content_type='text/html; charset=utf-8', body=led_to(posted))
			return await route.fulfill(status=reply, body='')
		assert path != REPORTS['contact_details'].address, 'a closed page was requested'
		if path == report.address and away:
			return await route.fulfill(content_type='text/html; charset=utf-8', body=away.pop())
		if path.startswith('/SAJH/SAJH9998'):
			return await route.fulfill(status=404, body='gone')
		if path.startswith('/SAJH/SAJH9997'):
			return await route.fulfill(status=302, headers={'location': 'https://elsewhere.test/'})
		body = (
			campus((report.address, report.title))
			if request.url == HOME
			else NOTICE
			if path == report.address
			else TABLES
			if 'SAJH9996' in path
			else DETAIL
		)
		await route.fulfill(
			status=200, content_type='text/html; charset=utf-8', body='<!doctype html><meta charset="utf-8">' + body
		)

	portal = await connected(api, serve)
	await portal.page.goto(HOME)
	assert await portal.verify()
	link = await portal.navigate('survey', key)
	return portal, await portal.navigate('follow', key, link['cursor'], 1)


@pytest.mark.asyncio
async def test_a_page_that_sends_the_visitor_away_once_is_opened_on_the_next_try():
	api = pytest.importorskip('playwright.async_api')
	key = 'aid_confirmation'
	portal, view = await notice(api, key, opened=led_to('/Default.aspx'))
	try:
		assert view == {'state': 'temporary'}
		link = await portal.navigate('survey', key)
		assert (await portal.navigate('follow', key, link['cursor'], 1))['lines'][0] == '# 안내'
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_page_that_leads_back_to_the_sign_in_button_ends_the_session():
	api = pytest.importorskip('playwright.async_api')
	portal, view = await notice(
		api, 'aid_confirmation', opened=led_to('/Default.aspx', '<button id="btnSSOLogin">통합로그인</button>')
	)
	try:
		assert view == {'state': 'expired'} and portal.failure == 'signed_out'
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('posted', ['/SAJH/SAJH9999.ASPX?no=6', '/other'], ids=['beside', 'closed'])
async def test_a_reply_that_redirects_opens_like_a_link_or_leaves_the_session_alone(posted):
	api = pytest.importorskip('playwright.async_api')
	key = 'aid_confirmation'
	portal, view = await notice(api, key, posted=posted)
	try:
		view = await portal.navigate('use', key, view['cursor'], pick(view, '이동'))
		if posted == '/other':
			assert view == {'state': 'temporary'} and await portal.navigate('look', key) == {'state': 'temporary'}
		else:
			assert view['lines'] == ['세부 기준입니다', '다시'] and view['inner']
		assert (await portal.navigate('survey', key))['state'] == 'link'
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_cell_that_spans_rows_is_read_with_each_of_them():
	api = pytest.importorskip('playwright.async_api')
	key = 'aid_confirmation'
	portal, view = await notice(api, key)
	try:
		view = await portal.navigate('use', key, view['cursor'], pick(view, '표 안내'))
		assert view['lines'] == [
			*['[개인정보]'] * 5,
			'인적사항 › [개인정보]',
			'인적사항 › 학년 · 4',
			'[개인정보] · [개인정보]',
			*['[개인정보]'] * 2,
			'학년도 | 성적',
			'학년도 | 과목 | 등급',
			'학년도 2026 · 과목 영어 · 등급 A',
			'학년도 2026 · 과목 한국사 · 등급 B',
			'[개인정보]',
			'신청상태 · 승인',
		]
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_page_that_closes_itself_does_not_end_the_session():
	api = pytest.importorskip('playwright.async_api')
	key = 'aid_confirmation'
	portal, view = await notice(api, key)
	try:
		await portal.report.close()
		assert await portal.navigate('look', key) == {'state': 'temporary'}
		assert (await portal.navigate('survey', key))['state'] == 'link'
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_mark_in_the_address_is_still_the_same_page():
	api = pytest.importorskip('playwright.async_api')
	key = 'aid_confirmation'
	portal, view = await notice(api, key)
	try:
		view = await portal.navigate('use', key, view['cursor'], pick(view, '펼치기'))
		assert '펼친 자료' in view['lines']
		view = await portal.navigate('use', key, view['cursor'], pick(view, '목록 위치'))
		assert view['lines'] == ['세부 기준입니다', '다시']
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('reply', [200, 500])
async def test_a_new_lookup_replaces_the_printed_document_that_was_already_read(reply):
	api = pytest.importorskip('playwright.async_api')
	key = 'aid_confirmation'
	portal, view = await notice(api, key, reply)
	try:
		assert {'2026 지급액 900,000원', '2026 합계 900,000원'} <= set(view['lines'])
		view = await portal.navigate('use', key, view['cursor'], pick(view, '학년도'), option=0)
		assert came(view, '2026 지급액 900,000원') == 'opened' and view['turn'] == view['entry']
		view = await portal.navigate('look', key)
		assert came(view, '2026 지급액 900,000원') == 'opened' and view['turn'] == view['entry']
		view = await portal.navigate('use', key, view['cursor'], pick(view, '조회'))
		assert {'2025 지급액 300,000원', '2025 합계 300,000원'} <= set(view['lines']) and '2026 지급액' not in str(view)
		# Only a real reply from the portal says which year the page now shows.
		assert came(view, '2025 지급액 300,000원') == ('latest' if reply == 200 else 'unknown')
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_filter_that_only_refills_the_next_filter_has_not_loaded_anything():
	api = pytest.importorskip('playwright.async_api')
	key = 'aid_confirmation'
	portal, view = await notice(api, key)
	try:
		view = await portal.navigate('use', key, view['cursor'], pick(view, '단과대학'), option=1)
		assert came(view, '2026 지급액 900,000원') == 'opened'
		view = await portal.navigate('use', key, view['cursor'], pick(view, '학년도'), option=0)
		view = await portal.navigate('use', key, view['cursor'], pick(view, '조회'))
		assert came(view, '2025 지급액 300,000원') == 'latest'
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_page_is_never_shown_as_the_result_while_its_lookup_is_still_running():
	api = pytest.importorskip('playwright.async_api')
	key = 'aid_confirmation'
	portal, view = await notice(api, key, delay=17)
	try:
		view = await portal.navigate('use', key, view['cursor'], pick(view, '학년도'), option=0)
		assert await portal.navigate('use', key, view['cursor'], pick(view, '조회')) == {'state': 'temporary'}
		view = await portal.navigate('look', key)
		assert came(view, '2025 지급액 300,000원') == 'latest'
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('label', ['없는 안내', '옮겨진 안내'])
async def test_a_dead_link_does_not_end_the_session(label):
	api = pytest.importorskip('playwright.async_api')
	key = 'aid_confirmation'
	portal, view = await notice(api, key)
	try:
		assert await portal.navigate('use', key, view['cursor'], pick(view, label)) == {'state': 'temporary'}
		assert await portal.navigate('look', key) == {'state': 'temporary'}
		link = await portal.navigate('survey', key)
		assert (await portal.navigate('follow', key, link['cursor'], 1))['lines'][0] == '# 안내'
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('label', ['상세', '새 창'])
async def test_a_button_that_leads_to_a_page_beside_this_one_opens_it_for_reading(label):
	api = pytest.importorskip('playwright.async_api')
	key = 'aid_confirmation'
	portal, view = await notice(api, key)
	try:
		view = await portal.navigate('use', key, view['cursor'], pick(view, label))
		assert view['lines'] == ['세부 기준입니다', '다시'] and view['inner']
		assert {c['label']: c['usable'] for c in view['controls']} == {
			'신청 취소': False,
			'다시': False,
			'이전 화면으로 돌아가기': True,
		}
		view = await portal.navigate('use', key, view['cursor'], pick(view, '이전 화면으로 돌아가기'))
		assert view['lines'][0] == '# 안내' and not view['inner'] and view['turn'] == view['entry']
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_button_that_leads_to_a_closed_page_leaves_this_page_open():
	api = pytest.importorskip('playwright.async_api')
	key = 'aid_confirmation'
	portal, view = await notice(api, key)
	try:
		view = await portal.navigate('use', key, view['cursor'], pick(view, '다른 메뉴'))
		assert view['lines'][0] == '# 안내' and '열 수 없는 다른 화면' in view['notices'][0]
		assert (await portal.navigate('look', key))['lines'] == view['lines']
	finally:
		await portal.close()
