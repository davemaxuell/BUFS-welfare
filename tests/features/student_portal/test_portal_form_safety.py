"""Ways in which a form could be sent, or what the student typed could be read, without them. Every page is fictional."""

import asyncio
import json
import time

import pytest

import test_private_api
from student_portal.records.catalog import HOME, REPORTS
from student_portal.records.view import concealed
from student_portal.records.window import UNSENT
from test_portal_forms import CHECK, COMMENT, HEAD, SAVED, Helper, drawn, entry, fill, helping, rating
from test_portal_research import press
from test_record_window import ROOT, campus, connected, pick

client = test_private_api.client

ESSAY = '어머니가 암 투병 중이셔서 제가 간병을 해야 하고 가계 소득이 없어 등록금을 마련하기 어려운 형편이라 휴학을 신청합니다'
GUARD = 'if (this.dataset.busy) return false; this.dataset.busy = 1; this.form.submit()'
HERE = ROOT + REPORTS['leave'].address
NEXT = ROOT + '/SAHJ/SAHJ1021.ASPX'
PLAN = ROOT + '/MRD/LESN/LESN2010P_RD.ASPX?no=1'


def api_of():
	return pytest.importorskip('playwright.async_api')


WHY = '<p><label for="why">휴학사유</label> <select id="why" name="why"><option value="">선택<option value="M" selected>군 입대</select></p>'
STOPS = ({'move': 'stop'}, {'move': 'stop'})


async def pressed(body, key, words, *, effect='Shows', others=(), moves=(), **more):
	"""What the portal received after the agent pressed one button that Gemini took for a harmless one."""
	sent = []
	portal = await drawn(api_of(), body, sent, others, key)
	model = Helper(press(words), *moves, *STOPS, effects=[effect] * 4, **more)
	try:
		result = await helping(portal, model, key).run()
		return sent, result, model
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'opening,button',
	[
		('<form method="get">', '<button>확인</button>'),
		('<form>', '<input type="submit" value="확인">'),
		('<form method="get" action="/SAHJ/SAHJ1021.ASPX">', '<button>확인</button>'),
		('<form method="post">', '<button type="button" onclick="location.href = \'?mode=save&why=\' + why.value">확인</button>'),
		('<form method="post">', '<a href="?mode=save&why=M">확인</a>'),
		('<form method="post">', '<button type="button" onclick="fetch(\'/SAHJ/save.ashx?why=\' + why.value)">확인</button>'),
	],
	ids=['get', 'default-method', 'beside', 'script', 'link', 'fetch'],
)
async def test_a_held_button_does_not_send_the_form_by_get(opening, button):
	kind = 'link' if button.startswith('<a') else 'button'
	sent, _, _ = await pressed(f'{opening}{WHY}{button}</form>', 'leave', f'{kind} 확인')
	assert not sent


@pytest.mark.asyncio
async def test_a_saved_rating_is_not_sent_by_get():
	marks = rating(1, '목표').replace('value="5"', 'value="5" checked')
	sent, _, _ = await pressed(
		f'<form method="get"><table>{marks}</table><button>확인</button></form>', 'course_evaluation', 'button 확인'
	)
	assert not sent


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'key,places',
	[
		(
			'surveys',
			'<p><input type="checkbox" name="a" id="a" checked><label for="a">도서관</label> <input type="checkbox" name="b" id="b"><label for="b">식당</label></p>',
		),
		('surveys', '<p><label for="q">의견</label> <input id="q" name="q" value="지난번에 저장한 의견"></p>'),
		('excused_absence', '<p><label for="d">결석일</label> <input id="d" name="d" type="date" value="2026-12-01"></p>'),
		(
			'work_log',
			'<p><label for="d">근로일</label> <input id="d" name="d" readonly value="2026-12-01"> <label for="t">시작</label> <input id="t" name="t" type="time" value="09:00"></p>',
		),
		('leave', '<p><label for="t">보호자 연락처</label> <input id="t" name="t" type="tel" value="010"></p>'),
		('leave', '<p>휴학사유 <input name="why" value="군 입대"></p>'),
	],
	ids=['survey-ticks', 'survey-text', 'date', 'date-picker', 'tel', 'no-caption'],
)
async def test_a_button_sends_nothing_while_any_place_stands_open(key, places):
	sent, _, _ = await pressed(f'<form method="post">{places}<button>확인</button></form>', key, 'button 확인')
	assert not sent


@pytest.mark.asyncio
async def test_the_last_step_of_a_form_with_its_places_hidden_is_not_sent():
	body = f"""<form method="post"><div id="one">{WHY}<button type="button" onclick="one.hidden = true; two.hidden = false">다음</button></div>
		<div id="two" hidden><p>휴학사유 군 입대</p><button>확인</button></div></form>"""
	sent, _, _ = await pressed(body, 'leave', 'button 다음', moves=[press('button 확인')])
	assert not sent


@pytest.mark.asyncio
async def test_a_lookup_button_does_not_vouch_for_the_same_word_on_the_form_it_opened():
	term = '<p><label for="t">학기</label> <select id="t" name="t"><option>1학기<option>2학기</select></p>'
	sent = []
	opened = f'<h2>휴학 신청서</h2><form method="post">{WHY}<button>확인</button></form>'
	portal = await drawn(api_of(), f'<form method="post">{term}<button>확인</button></form>', sent, {'POST': opened}, 'leave')
	model = Helper(press('button 확인'), press('button 확인'), *STOPS, effects=['Search', 'Changes'])
	try:
		await helping(portal, model, 'leave').run()
		assert len(sent) == 1 and len(model.given('Effect')) == 2
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('tried', [False, True])
async def test_a_blocked_press_leaves_the_button_working_for_the_student(tried):
	"""The button guards against a double press. The agent used up that one press."""
	sent, guard = (
		[],
		"if (this.dataset.busy) return false; this.dataset.busy = 1; this.textContent = '처리 중'; this.form.submit()",
	)
	body = f'<form method="post">{WHY}<button type="button" id="new" onclick="{guard}">신규</button></form>'
	portal = await drawn(api_of(), body, sent, key='leave')
	model = Helper(*([press('button 신규')] if tried else []), {'move': 'hand', 'text': '신규를 눌러 주세요.'}, effects=['Shows'])
	try:
		assert (await helping(portal, model, 'leave').run()).handover and not sent
		await portal.report.click('#new')
		await asyncio.sleep(1)
		assert len(sent) == 1
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_form_the_student_sent_by_get_is_not_sent_again_when_the_page_is_given_back():
	sent = []
	portal = await drawn(api_of(), f'<form method="get">{WHY}<button>신청</button></form>', sent, key='leave')
	agent = helping(portal, Helper(CHECK, *STOPS), 'leave')
	try:
		await agent.run()
		await portal.report.click('button')
		await portal.report.wait_for_url('**why=M*')
		assert len(sent) == 1
		await agent.give_back()
		assert len(sent) == 1
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('how', ['typed only', 'declined', 'sent', 'fetched', 'window', 'asked a picture'])
async def test_nothing_was_sent_is_only_said_when_nothing_at_all_left_the_page(how):
	buttons = f"""<button id="send">신청</button>
		<button type="button" id="ask" onclick="fetch('/SAHJ/save.ashx')">중복 확인</button>
		<button type="button" id="open" onclick="window.open('{NEXT}')">찾기</button>
		<button type="button" id="picture" onclick="new Image().src = '/save.gif?why=M'">미리보기</button>"""
	guard = "return confirm('신청하시겠습니까?')" if how == 'declined' else ''
	body = f'<form method="post" onsubmit="{guard}">{WHY}{HOLDER.format("")}{buttons}</form>'
	portal = await drawn(api_of(), body, sent := [], {'POST': '<p>접수되었습니다.</p>', NEXT: '<p>x</p>'}, 'leave')
	model = Helper(CHECK, *STOPS)
	agent = helping(portal, model, 'leave')
	try:
		assert (await agent.run()).handover and not portal.sent
		await portal.report.fill('#holder', '김하늘')
		if how == 'declined':
			await portal.report.evaluate('() => { setTimeout(() => document.querySelector("#send").click()) }')
		elif how != 'typed only':
			await portal.report.click({'sent': '#send', 'fetched': '#ask', 'window': '#open'}.get(how, '#picture'))
		await asyncio.sleep(0.8)
		quiet = how in ('typed only', 'declined')
		assert portal.sent == (not quiet)
		await agent.give_back()
		assert (UNSENT in str(model.given('Offered')[-1]['messages'])) == quiet
		assert len(sent) == (how in ('sent', 'asked a picture'))
	finally:
		await portal.close()


HOLDER = '<p><label for="holder">신청인</label> <input id="holder" name="holder"{0}></p>'
SHOWN = '<p>접수 {0}</p>'


async def typed(body, student, *, posted='', key='leave', others=()):
	"""Everything Gemini got after the student did this with the form."""
	sent = []
	portal = await drawn(api_of(), body, sent, {**dict(others), **({'POST': posted} if posted else {})}, key)
	model = Helper(CHECK, *STOPS)
	agent = helping(portal, model, key)
	try:
		assert (await agent.run()).handover
		portal.report.on('dialog', lambda box: box.accept())
		await student(portal.report)
		await asyncio.sleep(0.5)
		await agent.give_back()
		return json.dumps(model.inputs, ensure_ascii=False).casefold()
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_value_sent_with_the_enter_key_is_hidden():
	enter = ' onkeydown="if (event.key === \'Enter\') { event.preventDefault(); this.form.submit() }"'

	async def student(page):
		await page.type('#holder', 'Tran Minh')
		await page.keyboard.press('Enter')
		await page.wait_for_selector('text=접수')

	assert 'tran minh' not in await typed(
		f'<form method="post">{HOLDER.format(enter)}<button>신청</button></form>', student, posted=SHOWN.format('Tran Minh')
	)


@pytest.mark.asyncio
async def test_a_family_member_added_with_the_enter_key_is_hidden():
	add = " onkeydown=\"if (event.key === 'Enter') { event.preventDefault(); kin.insertAdjacentHTML('beforeend', '<li>' + this.value + '</li>'); this.value = '' }\""

	async def student(page):
		await page.type('#holder', 'Tran Minh')
		await page.keyboard.press('Enter')

	assert 'tran minh' not in await typed(
		f'<form method="post">{HOLDER.format(add)}<ul id="kin"></ul><button>신청</button></form>', student
	)


@pytest.mark.asyncio
async def test_a_value_the_page_repeats_while_it_is_typed_is_hidden():
	async def student(page):
		await page.type('#holder', 'Tran Minh')

	echo = ' oninput="echo.textContent = this.value"'
	assert 'tran minh' not in await typed(
		f'<form method="post">{HOLDER.format(echo)}<p>입금 <span id="echo"></span></p><button>신청</button></form>', student
	)


@pytest.mark.asyncio
async def test_what_is_typed_in_a_window_the_form_opened_is_hidden():
	popup = ROOT + '/SAHJ/SAHJ1021.ASPX'
	inside = '<input id="name"> <button onclick="opener.kin.textContent = document.querySelector(\'#name\').value; close()">확인</button>'

	async def student(page):
		async with page.expect_popup() as opened:
			await page.click('text=가족 추가')
		window = await opened.value
		await window.type('#name', 'Tran Minh')
		await window.click('text=확인')

	body = '<form method="post"><p>가족 <span id="kin"></span></p><button type="button" onclick="window.open(\'/SAHJ/SAHJ1021.ASPX\')">가족 추가</button></form>'
	assert 'tran minh' not in await typed(body, student, others={popup: inside})


@pytest.mark.asyncio
async def test_a_page_that_writes_its_next_step_anew_is_still_watched():
	step = f'<form method=post>{HOLDER.format("")}<button>신청</button></form>'.replace('"', '')
	head = '<div id=divMember><span class=name>홍길동</span></div>'
	body = f'<button id="next" onclick="document.open(); document.write(\'{head}<div id=content>{step}</div>\'); document.close()">다음</button>'

	async def student(page):
		await page.click('#next')
		await asyncio.sleep(1)
		await page.type('#holder', 'Tran Minh')
		await page.click('button')
		await page.wait_for_selector('text=접수')

	assert 'tran minh' not in await typed(body, student, posted=SHOWN.format('Tran Minh'))


@pytest.mark.asyncio
async def test_the_result_page_the_student_reached_is_read_and_not_loaded_afresh():
	sent, result = [], ROOT + '/SAHJ/SAHJ1021.ASPX'

	async def serve(route):
		request = route.request
		text = campus((REPORTS['leave'].address, REPORTS['leave'].title))
		if request.url == ROOT + REPORTS['leave'].address:
			text = f'<div id="content"><form method="post" action="{result}">{WHY}<button>신청</button></form></div>'
		elif request.url == result:
			sent.append(request.method)
			text = (
				f'<div id="content"><p>{"신청이 접수되었습니다" if request.method == "POST" else "잘못된 접근입니다"}</p></div>'
			)
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=text)

	portal = await connected(api_of(), serve)
	await portal.page.goto(HOME)
	assert await portal.verify()
	model = Helper(CHECK, *STOPS)
	agent = helping(portal, model, 'leave')
	try:
		await agent.run()
		await portal.report.click('button')
		await portal.report.wait_for_url(result)
		await agent.give_back()
		assert '신청이 접수되었습니다' in str(model.given('Offered')[-1]['lines']) and sent == ['POST']
	finally:
		await portal.close()


@pytest.mark.parametrize(
	'typed_as,shown_as',
	[
		('홍 길순', '홍길순'),
		('홍길순', '홍 길 순'),
		('Tran Van Minh', 'TRANVANMINH'),
		('Tran, Minh', 'TRAN MINH'),
		('3333-01-12(카카오)', '33330112'),
		('Nguye\u0302\u0303n', 'Nguy\u1ec5n'),
	],
)
def test_a_typed_value_is_hidden_however_the_portal_spaces_it(typed_as, shown_as):
	assert shown_as not in concealed(f'접수 {shown_as}', {typed_as})


@pytest.mark.parametrize(
	'typed_as,line,shown',
	[
		('2034-5678', '자택 2034-5678', '자택 [개인정보]'),
		('110/234/56789', '계좌 110-234-56789', '계좌 [개인정보]'),
		('2025-11-03', '자녀 출생일 2025.11.03', '자녀 출생일 [개인정보]'),
		('김영희(모)', '보호자 김영희', '보호자 [개인정보]'),
		('김영희 010-1234-5678', '김영희 님', '[개인정보] 님'),
		(ESSAY, f'사유 {ESSAY[:30]}… · 접수', '사유 [개인정보]… · 접수'),
		(ESSAY, f'사유 {ESSAY[:30]} · 접수', '사유 [개인정보]· 접수'),
		('입원하셔서 간병·' + ESSAY, f'사유 입원하셔서 간병·{ESSAY}', '사유 [개인정보]'),
		('허준(부)', '보호자 허준', '보호자 [개인정보]'),
		('어머니 병간호로 인한 휴학', '학기 2 · 사유 어머니 병간호로…', '학기 2 · 사유 [개인정보]…'),
		('어머니 병간호로 인한 휴학', '사유 어머니회 행사...', '사유 어머니회 행사...'),
	],
)
def test_a_typed_value_is_hidden_in_the_other_ways_a_portal_shows_it(typed_as, line, shown):
	assert concealed(line, {typed_as}) == shown


def test_a_part_of_another_word_stays_readable():
	line = '과목명 대학영어 · 학점 3 · 2026학년도 · 이 정보는 참고용입니다'
	assert concealed(line, {'영어', '3', '2026', '이정'}) == line


@pytest.mark.asyncio
async def test_a_word_the_page_already_showed_is_not_taken_for_a_secret():
	portal = await drawn(
		api_of(),
		f'<form method="post">{HOLDER.format("")}<button>저장</button></form>',
		[],
		{'POST': SAVED + '<p>접수</p>'},
		'leave',
	)
	agent = helping(portal, model := Helper(CHECK, *STOPS), 'leave')
	try:
		assert (await agent.run()).handover
		page = portal.report
		page.on('dialog', lambda box: box.accept())
		await page.fill('input', '저장')
		await page.click('button')
		await page.wait_for_selector('text=접수')
		await agent.give_back()
		assert '저장되었습니다.' in str(model.given('Offered')[-1]['messages'])
	finally:
		await portal.close()


def test_hiding_a_long_essay_takes_no_time():
	"""Every click tells the essay as it stands then, so each version of each paragraph is kept."""
	paragraphs = [f'저는 {n}번째 이유로 장학금을 신청합니다. ' + '성실하게 공부하고 봉사하겠습니다. ' * 6 for n in range(25)]
	own = {'\n'.join(paragraphs[: n % 25 + 1]) + f' 끝{n}' for n in range(60)}
	lines = [f'과목 {n} · 3학점 · A+' for n in range(300)]
	start = time.perf_counter()
	for line in lines:
		concealed(line, own)
	took = time.perf_counter() - start
	print('seconds', took)
	assert took < 2


def test_odd_input_is_hidden_without_failing():
	for value in (
		'(((',
		'[a-z]+$',
		'\\',
		'.' * 5000,
		'-' * 5000,
		'1' * 5000,
		'a ' * 3000,
		'\x00\x07',
		'😀😀',
		'[개인정보]',
		'１２３４５６７',
	):
		start = time.perf_counter()
		concealed(value * 3, {value})
		concealed('1 ' * 5000 + 'a' * 5000, {value})
		assert time.perf_counter() - start < 5, value[:20]


@pytest.mark.asyncio
async def test_a_later_plain_reading_of_a_page_hides_it_too():
	"""The way of reading behind 'lookup' and 'scan', which sends every row of the one table it finds."""
	sent, key = [], 'leave'
	portal = await drawn(
		api_of(),
		f'<form method="post">{HOLDER.format("")}<button>신청</button></form>',
		sent,
		{'POST': SHOWN.format('Tran Minh')},
		key,
	)
	agent = helping(portal, Helper(CHECK, *STOPS), key)
	try:
		await agent.run()
		await portal.report.fill('#holder', 'Tran Minh')
		await portal.report.click('button')
		await portal.report.wait_for_selector('text=접수')
		await agent.give_back()
		assert portal.own == {'Tran Minh'}
		page = campus((REPORTS['tuition_receipt'].address, REPORTS['tuition_receipt'].title))
		table = (
			f'<main><h1>{REPORTS["tuition_receipt"].title}</h1><table><tr><th>납부자</th><td>Tran Minh</td></tr></table></main>'
		)

		async def serve(route):
			body = table if route.request.url == ROOT + REPORTS['tuition_receipt'].address else page
			await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=body)

		await portal.context.unroute_all()
		await portal.context.route('**/*', serve)
		await portal.page.evaluate('html => { document.querySelector(".navbar-nav").innerHTML += html }', page)
		reply = await portal.read('tuition_receipt', navigate=True)
		assert reply['state'] == 'review' and 'Tran' not in str(reply)
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_the_list_of_entries_hides_it_too():
	two = '<h2>Tran Minh</h2><p><label for="a">사유</label> <input id="a" name="a"></p><h2>기타</h2><p><label for="b">사유</label> <input id="b" name="b"></p>'
	sent = []
	portal = await drawn(
		api_of(), f'<form method="post">{HOLDER.format("")}<button>신청</button></form>', sent, {'POST': two}, 'leave'
	)
	model = Helper(CHECK, fill(entry('사유', text='군 입대')), CHECK, origins=[['Said']])
	agent = helping(portal, model, 'leave')
	try:
		await agent.run()
		await portal.report.fill('#holder', 'Tran Minh')
		await portal.report.click('button')
		await portal.report.wait_for_selector('text=기타')
		result = await agent.give_back('사유는 군 입대')
		assert result.handover.filled and 'Tran' not in str(result.handover.filled)
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_year_the_student_typed_about_their_family_is_hidden():
	async def student(page):
		await page.fill('#holder', '1968')
		await page.click('h1')

	assert '1968' not in await typed(
		f'<form method="post">{HOLDER.format("").replace("신청인", "보호자 출생연도")}<button>신청</button></form>', student
	)


@pytest.mark.asyncio
async def test_a_question_left_open_still_tells_what_was_typed():
	sent = []
	body = f'<form method="post" onsubmit="return confirm(\'저장할까요?\')">{HOLDER.format("")}<button>신청</button></form>'
	portal = await drawn(api_of(), body, sent, key='leave')
	agent = helping(portal, Helper(CHECK, *STOPS), 'leave')
	try:
		await agent.run()
		await portal.report.fill('#holder', 'Tran Minh')
		await portal.report.evaluate('() => { setTimeout(() => document.querySelector("button").click()) }')
		await asyncio.sleep(0.5)
		assert portal.boxes
		await agent.give_back()
		assert portal.own == {'Tran Minh'} and not sent
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_what_is_typed_in_a_frame_of_the_form_is_hidden():
	inside = ROOT + '/SAHJ/SAHJ1021.ASPX'

	async def student(page):
		frame = page.frame_locator('iframe')
		await frame.locator('#name').fill('Tran Minh')
		await frame.locator('button').click()

	body = '<form method="post"><p>가족 <span id="kin"></span></p><button>신청</button></form><iframe src="/SAHJ/SAHJ1021.ASPX"></iframe>'
	others = {
		inside: '<input id="name"> <button onclick="parent.kin.textContent = document.querySelector(\'#name\').value">확인</button>'
	}
	assert 'tran minh' not in await typed(body, student, others=others)


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'frame',
	[
		'<iframe src="https://ads.example/x"></iframe>',
		'<iframe sandbox srcdoc="<p>안내</p>"></iframe>',
		'<iframe src="/SAHJ/slow.aspx"></iframe>',
		'<iframe src="about:blank"></iframe>',
	],
	ids=['foreign', 'sandbox', 'slow', 'blank'],
)
async def test_a_frame_does_not_keep_the_form_from_being_handed_over(frame):
	portal = await drawn(api_of(), f'<form method="post">{WHY}<button>신청</button></form>{frame}', [], key='leave')

	async def slow(route):
		await asyncio.sleep(60)

	await portal.context.route('**/slow.aspx', slow)
	try:
		start = time.monotonic()
		result = await asyncio.wait_for(helping(portal, Helper(CHECK), 'leave').run(), 60)
		assert result.handover and time.monotonic() - start < 25
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('key', ['category_change', 'leave'])
async def test_a_link_that_cancels_is_not_followed_in_a_plain_lookup(key):
	folder = REPORTS[key].address.rsplit('/', 1)[0]
	sent = []
	portal = await drawn(api_of(), f'<p>경영학원론 <a href="{folder}/DELETE1.ASPX?no=3">신청취소</a></p>', sent, key=key)
	model = Helper(press('link 신청취소'), *STOPS, effects=['Changes'])
	try:
		await helping(portal, model, key, filling=False).run()
		assert not sent
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_press_that_sends_a_little_later_is_not_carried_out_during_the_students_turn():
	sent = []
	body = f'<form method="post">{WHY}<button type="button" onclick="setTimeout(() => this.form.submit(), 2500)">확인</button></form>'
	portal = await drawn(api_of(), body, sent, key='leave')
	try:
		result = await helping(portal, Helper(press('button 확인'), CHECK, *STOPS, effects=['Shows']), 'leave').run()
		await asyncio.sleep(3)
		assert result.handover and not sent
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_the_sign_in_page_is_not_watched_when_the_session_ran_out_during_the_students_turn():
	"""A redirect by the portal passes the routes of the page. It is played here by taking them away."""
	portal = await drawn(api_of(), f'<form method="post">{WHY}<button>신청</button></form>', [], key='leave')
	try:
		assert (await helping(portal, Helper(CHECK), 'leave').run()).handover
		await portal.report.unroute_all()
		await portal.report.goto('https://login.bufs.ac.kr/fixture')
		assert await portal.report.evaluate('() => !window.bufsWatchesTyping')
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'place',
	[
		'<select name="q"><option value="5">매우 만족<option value="1">불만족</select>',
		'<label><input type="checkbox" name="q" checked>도서관</label>',
	],
	ids=['dropdown', 'ticks'],
)
async def test_a_survey_opened_from_its_list_is_not_sent(place):
	sent = []
	listed = '<form method="post"><p><label for="t">학기</label> <select id="t" name="t"><option>1학기</select></p><table><tr><td>도서관 설문</td><td><button name="open" value="1">참여</button></td></tr></table></form>'
	survey = (
		f'<h2>도서관 설문</h2><form method="post"><p><label>만족도</label> {place}</p><button name="next">다음</button></form>'
	)
	portal = await drawn(api_of(), listed, sent, {'POST': survey}, 'surveys')
	try:
		await helping(
			portal, Helper(press('button 참여'), press('button 다음'), *STOPS, effects=['Shows', 'Shows']), 'surveys'
		).run()
		assert len(sent) == 1
	finally:
		await portal.close()


@pytest.mark.parametrize('kind', ['button', 'choice', 'field'])
def test_the_trusted_side_refuses_what_a_lookup_may_not_use(kind):
	from student_portal.records.boundary import checked_reply
	from test_portal_research import control, page

	extra = {'choice': {'options': ['a'], 'selected': 0}}.get(kind, {})
	reply = page('줄', key='leave', controls=[control(kind, '신청', **extra)])
	assert checked_reply('look', reply, 'leave') == {'state': 'expired'}
	assert checked_reply('look', reply, 'leave', True)['state'] == 'page'
	reply = page('줄', key='leave', controls=[control('field', '사유', False, value='군 입대')])
	assert checked_reply('look', reply, 'leave') == {'state': 'expired'}


@pytest.mark.parametrize('intent,stage', [('Own', 'consent'), ('Unclear', 'clarify'), ('Forbidden', 'unsupported')])
def test_the_offer_allows_nothing_but_a_general_question_to_become_a_form(client, intent, stage):
	from test_portal_research import Planner
	from test_private_records import Browser

	b = Browser(client)
	model = client.app.state.private_interpreter = Planner()
	model.intent, model.source = intent, 'leave'
	assert 'filling' not in b.act('plan', stage, text='휴학 신청', helping=True)


@pytest.mark.asyncio
async def test_a_dead_button_on_a_form_reached_by_a_postback():
	"""List -> the agent's lookup posts back -> the form -> a held press with a guard -> the student's own press."""
	sent = []
	term = '<p><label for="t">학기</label> <select id="t" name="t"><option>1학기<option>2학기</select></p>'
	opened = f'<h2>휴학 신청서</h2><form method="post">{WHY}<button type="button" id="new" onclick="{GUARD}">신규</button></form>'
	portal = await drawn(api_of(), f'<form method="post">{term}<button>조회</button></form>', sent, {'POST': opened}, 'leave')
	model = Helper(press('button 조회'), press('button 신규'), CHECK, *STOPS, effects=['Search', 'Shows'])
	try:
		result = await helping(portal, model, 'leave').run()
		assert result.handover and len(sent) == 1
		await portal.report.click('#new')
		await asyncio.sleep(1)
		assert len(sent) == 2
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'shows',
	["window.open('?mode=save&why=' + why.value)", "this.form.target = '_blank'; this.form.method = 'get'; this.form.submit()"],
)
async def test_a_held_press_through_a_window_of_its_own(shows):
	sent, result, model = await pressed(
		f'<form method="post">{WHY}<button type="button" onclick="{shows}">확인</button></form>', 'leave', 'button 확인'
	)
	assert not sent


@pytest.mark.asyncio
async def test_a_tab_that_submits_its_form_by_get():
	body = f'<form method="get">{WHY}<button aria-controls="next">다음</button></form><div id="next" hidden>둘째</div>'
	sent, _, _ = await pressed(body, 'leave', 'tab 다음')
	assert not sent


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'listed',
	[
		'<a href="/CMMT/Q/CMMTQ1011.ASPX?id=3">참여</a>',
		'<button type="button" onclick="location.href = \'/CMMT/Q/CMMTQ1011.ASPX?id=3\'">참여</button>',
	],
	ids=['link', 'script'],
)
async def test_a_dropdown_survey_opened_from_its_list_at_another_address(listed):
	sent = []
	survey = '<h2>도서관 설문</h2><form method="post"><p><label>만족도</label> <select name="q"><option value="5">매우 만족<option value="1">불만족</select></p><button name="next">다음</button></form>'

	async def serve(route):
		request, page = route.request, campus((REPORTS['surveys'].address, REPORTS['surveys'].title))
		head = '<!doctype html><meta charset="utf-8"><div id="divMember"><span class="name">홍길동</span></div><div id="content">'
		if request.method == 'POST':
			sent.append(request.post_data)
			page = head + '<p>감사합니다</p></div>'
		elif 'CMMTQ1011' in request.url:
			page = head + survey + '</div>'
		elif request.url == ROOT + REPORTS['surveys'].address:
			page = head + f'<table><tr><td>도서관 설문</td><td>{listed}</td></tr></table></div>'
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=page)

	portal = await connected(api_of(), serve)
	await portal.page.goto(HOME)
	assert await portal.verify()
	kind = 'link' if listed.startswith('<a') else 'button'
	model = Helper(press(f'{kind} 참여'), press('button 다음'), *STOPS, effects=['Shows', 'Shows'])
	try:
		await helping(portal, model, 'surveys').run()
		assert not sent
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_name_that_is_a_part_of_a_word_on_the_page():
	async def student(page):
		await page.fill('#holder', '이수정')
		await page.click('button')
		await page.wait_for_selector('text=접수')

	form = f'<h2>이수정보</h2><form method="post">{HOLDER.format("").replace("신청인", "보호자")}<button>신청</button></form>'
	assert '보호자 이수정' not in await typed(form, student, posted='<p>접수 보호자 이수정</p>')


async def served(answer, key='leave'):
	async def serve(route):
		request = route.request
		page = await answer(request)
		if page is None:
			page = campus((REPORTS[key].address, REPORTS[key].title))
		elif not page.startswith('raw:'):
			page = HEAD + page + '</div>'
		await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=page.removeprefix('raw:'))

	portal = await connected(api_of(), serve)
	await portal.page.goto(HOME)
	assert await portal.verify()
	return portal


@pytest.mark.asyncio
async def test_a_late_guarded_press_still_works_for_the_student():
	sent = []
	late = 'if (this.dataset.busy) return; this.dataset.busy = 1; setTimeout(() => this.form.submit(), 2000)'
	portal = await drawn(
		api_of(),
		f'<form method="post">{WHY}<button type="button" id="new" onclick="{late}">신규</button></form>',
		sent,
		key='leave',
	)
	try:
		assert (await helping(portal, Helper(press('button 신규'), CHECK, effects=['Shows']), 'leave').run()).handover
		await portal.report.click('#new')
		await asyncio.sleep(3)
		assert len(sent) == 1
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('poll', ['', "setInterval(() => fetch('/alive.ashx?_=' + Date.now()), 60)"], ids=['quiet', 'poll'])
async def test_a_step_opens_beside_a_background_get(poll):
	body = f'<div id="one">{WHY}<button type="button" onclick="one.hidden = true; two.hidden = false">다음</button></div><div id="two" hidden><p>둘째 단계 안내</p></div><script>{poll}</script>'

	async def answer(request):
		return 'raw:ok' if 'alive' in request.url else body if request.url == HERE else None

	portal = await served(answer)
	model = Helper(press('button 다음'), *STOPS, effects=['Shows'] * 3)
	try:
		await helping(portal, model, 'leave').run()
		assert '둘째 단계 안내' in str(model.given('Offered')[-1]['lines'])
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_result_still_loading_when_the_page_is_given_back():
	async def answer(request):
		if 'rows' in request.url:
			await asyncio.sleep(3)
			return 'raw:신청이 접수되었습니다'
		if request.url == NEXT:
			return "<h2>신청 결과</h2><p id=r></p><script>fetch('/SAHJ/rows.ashx').then(a => a.text()).then(t => r.textContent = t)</script>"
		return f'<form method="post" action="{NEXT}">{WHY}<button>신청</button></form>' if request.url == HERE else None

	portal = await served(answer)
	agent = helping(portal, model := Helper(CHECK, *STOPS), 'leave')
	try:
		await agent.run()
		await portal.report.click('button')
		await portal.report.wait_for_url(NEXT)
		await agent.give_back()
		last = model.given('Offered')[1]
		assert '접수되었습니다' in str(last['lines']) or '불러오는 중' in str(last['messages'])
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_place_that_sends_itself_while_it_is_typed():
	async def student(page):
		await page.type('#holder', '680302')
		await page.wait_for_selector('text=접수')

	auto = ' maxlength="6" oninput="if (this.value.length == 6) this.form.submit()"'
	form = f'<form method="post">{HOLDER.format(auto).replace("신청인", "보호자 생일")}<button>확인</button></form>'
	assert '680302' not in await typed(form, student, posted='<p>접수 보호자 680302</p>')


@pytest.mark.asyncio
async def test_what_is_typed_in_an_editor():
	async def student(page):
		await page.click('#why2')
		await page.keyboard.type('Tran Minh')
		await page.click('button')
		await page.wait_for_selector('text=접수')

	form = '<form method="post" onsubmit="body2.value = why2.innerHTML"><div id="why2" contenteditable style="min-height:60px;border:1px solid"></div><input type="hidden" id="body2" name="body2"><button>신청</button></form>'
	assert 'tran minh' not in await typed(form, student, posted='<p>접수 Tran Minh</p>')


@pytest.mark.asyncio
async def test_going_back_does_not_send_a_form_again():
	"""The student sends by GET and gives back, then has the page again and goes on to the list."""
	log = []

	async def answer(request):
		if '?why' in request.url:
			log.append(request.url)
			return '<p>신청이 접수되었습니다</p><a href="/SAHJ/SAHJ1021.ASPX" id="list">내역</a>'
		if request.url == NEXT:
			return '<h2>신청 내역</h2><p>휴학 1건</p>'
		return f'<form method="get">{WHY}<button>신청</button></form>' if request.url == HERE else None

	portal = await served(answer)
	agent = helping(portal, model := Helper(CHECK, CHECK, press('back'), *STOPS), 'leave')
	try:
		await agent.run()
		await portal.report.click('button')
		await portal.report.wait_for_url('**why=M*')
		await agent.give_back()
		assert len(log) == 1
		await portal.report.click('#list')
		await portal.report.wait_for_url(NEXT)
		await agent.give_back()
		assert len(log) == 1
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_value_the_page_sets_itself_is_not_taken_for_typing():
	async def answer(request):
		if request.url == NEXT:
			return "<h2>2단계</h2><p><label for=d>전공</label> <input id=d></p><button type=button>확인</button><script>setTimeout(() => { d.value = '경영학과' }, 300)</script>"
		return f'<form method="post" action="{NEXT}">{WHY}<button>다음</button></form>' if request.url == HERE else None

	portal = await served(answer)
	agent = helping(portal, Helper(CHECK, *STOPS), 'leave')
	try:
		await agent.run()
		await portal.report.click('button')
		await portal.report.wait_for_url(NEXT)
		await asyncio.sleep(0.8)
		await portal.report.click('button')
		await agent.give_back()
		assert not portal.own
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_choice_that_saves_itself_by_get():
	saved = []

	async def answer(request):
		if 'save' in request.url:
			saved.append(request.url)
			return 'raw:ok'
		return (
			'<p><label for="kind">휴학구분</label> <select id="kind" onchange="fetch(\'/SAHJ/save.ashx?kind=\' + this.value)"><option value="">선택<option value="M">군 휴학</select></p><button>신청</button>'
			if request.url == HERE
			else None
		)

	portal = await served(answer)
	model = Helper(fill(entry('휴학구분', 2)), CHECK, *STOPS, origins=[['Said']])
	try:
		result = await helping(portal, model, 'leave').run()
		assert not saved
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_lookup_held_beside_a_comment_still_works_for_the_student():
	sent = []
	body = f'<form method="post"><p><label for="t">학기</label> <select id="t" name="t"><option>1학기<option>2학기</select></p>{COMMENT}<button type="button" id="go" onclick="{GUARD}">조회</button></form>'
	portal = await drawn(api_of(), body, sent)
	model = Helper(fill(entry('학기', 2)), press('button 조회'), CHECK, *STOPS, origins=[['Filter']], effects=['Search'])
	try:
		result = await helping(portal, model).run()
		assert result.handover and not sent
		await portal.report.click('#go')
		await asyncio.sleep(1)
		assert len(sent) == 1
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_page_that_cannot_be_watched_is_not_handed_over_and_the_session_goes_on():
	from playwright.async_api import Error

	portal = await drawn(api_of(), f'<form method="post">{WHY}<button>신청</button></form>', [], key='leave')
	watch = portal._watch_typing

	async def once():
		portal._watch_typing = watch
		raise Error('Frame was detached')

	portal._watch_typing = once
	try:
		model = Helper(CHECK, fill(entry('휴학사유', 1)), CHECK, origins=[['Said']])
		assert (await helping(portal, model, 'leave').run()).handover
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_name_and_a_number_split_over_several_places_are_hidden():
	places = ''.join(f'<input id="{name}">' for name in ('family', 'given', 'one', 'two', 'three'))

	async def student(page):
		for name, value in {'family': '김', 'given': '영희', 'one': '110', 'two': '234', 'three': '5678'}.items():
			await page.fill(f'#{name}', value)
		await page.click('button')
		await page.wait_for_selector('text=접수')

	seen = await typed(f'<form method="post">{places}<button>신청</button></form>', student, posted='<p>접수 김영희 110-234</p>')
	assert '김영희' not in seen and '110-234' not in seen


@pytest.mark.asyncio
@pytest.mark.parametrize('loads', [0, 2])
async def test_one_address_for_everything_does_not_leave_a_dead_button(loads):
	"""The page loads its lists from the same handler that later saves. The button guards against a second press."""
	saved = []

	async def answer(request):
		if 'handler' in request.url:
			if 'save' in request.url:
				saved.append(request.method)
			return 'raw:ok'
		guard = "if (this.dataset.busy) return; this.dataset.busy = 1; fetch('/SAHJ/handler.ashx?cmd=save&why=' + why.value, {method: 'POST'})"
		first = ''.join(f"fetch('/SAHJ/handler.ashx?cmd=list{n}');" for n in 'ab'[:loads])
		return (
			f'<form>{WHY}<button type="button" id="new" onclick="{guard}">신규</button></form><script>{first}</script>'
			if request.url == HERE
			else None
		)

	portal = await served(answer)
	model = Helper(press('button 신규'), CHECK, effects=['Shows'])
	try:
		assert (await helping(portal, model, 'leave').run()).handover and not saved
		await portal.report.click('#new')
		await asyncio.sleep(1)
		assert len(saved) == 1
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_tab_that_loads_once_still_loads_for_the_student():
	async def answer(request):
		if 'rows' in request.url:
			return 'raw:휴학 가능 기간 안내'
		once = "if (!this.dataset.done) { this.dataset.done = 1; fetch('/SAHJ/rows.ashx?tab=2').then(a => a.text()).then(t => two.textContent = t) }"
		return (
			f'<form>{WHY}<button type="button" id="tab" aria-controls="two" onclick="{once}">안내</button><div id="two">-</div><button>신청</button></form>'
			if request.url == HERE
			else None
		)

	portal = await served(answer)
	model = Helper(press('tab 안내'), CHECK)
	try:
		assert (await helping(portal, model, 'leave').run()).handover
		await portal.report.click('#tab')
		await asyncio.sleep(1)
		shown = await portal.report.inner_text('#two')
		assert '가능 기간' in shown
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_handing_over_an_adopted_page_does_not_send_it_again():
	log = []

	class Slow(Helper):
		async def structured(self, *args, **kwargs):
			await asyncio.sleep(1.5)
			return await super().structured(*args, **kwargs)

	async def answer(request):
		if '?why' in request.url:
			log.append(request.url)
			late = "setTimeout(() => fetch('/SAHJ/rows.ashx?tab=2'), 2000)"
			return f'<p>신청이 접수되었습니다</p>{WHY}<button type="button" aria-controls="two" onclick="{late}">내역</button><div id="two">-</div>'
		if 'rows' in request.url:
			return 'raw:ok'
		return f'<form method="get">{WHY}<button>신청</button></form>' if request.url == HERE else None

	portal = await served(answer)
	agent = helping(portal, Slow(CHECK, press('tab 내역'), CHECK, *STOPS), 'leave')
	try:
		await agent.run()
		await portal.report.click('button')
		await portal.report.wait_for_url('**why=M*')
		assert (await agent.give_back()).handover
		assert len(log) == 1
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_list_that_reloads_after_the_message_is_closed():
	"""The student leaves "sent" standing on the screen and gives the page back."""

	async def answer(request):
		if 'list' in request.url:
			return 'raw:휴학 신청 1건 · 접수'
		if 'save' in request.url:
			return 'raw:ok'
		send = "fetch('/SAHJ/save.ashx', {method: 'POST'}).then(() => { alert('신청되었습니다.'); return fetch('/SAHJ/list.ashx?year=2026') }).then(a => a.text()).then(t => rows.textContent = t)"
		return (
			f'<form><p><label for="kind">휴학구분</label> <select id="kind"><option value="">선택<option value="M">군 휴학</select></p><p id="rows">내역 없음</p><button type="button" id="go" onclick="{send}">신청</button></form>'
			if request.url == HERE
			else None
		)

	portal = await served(answer)
	model = Helper(fill(entry('휴학구분', 2)), CHECK, *STOPS, origins=[['Said']])
	agent = helping(portal, model, 'leave')
	try:
		assert (await agent.run()).handover
		await portal.report.evaluate('() => { setTimeout(() => go.click()) }')
		await asyncio.sleep(1)
		assert portal.boxes
		await agent.give_back()
		last = model.given('Offered')[2]
		assert '1건' in str(last['lines'])
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_what_the_result_page_says_survives_a_typed_reason():
	async def answer(request):
		if request.method == 'POST':
			return '<h2>휴학신청 결과</h2><p>휴학을 신청한 내역이 접수되었습니다</p>'
		return (
			f'<form method="post">{HOLDER.format("").replace("신청인", "사유")}<button>신청</button></form>'
			if request.url == HERE
			else None
		)

	portal = await served(answer)
	model = Helper(CHECK, *STOPS)
	agent = helping(portal, model, 'leave')
	try:
		await agent.run()
		await portal.report.type('#holder', '휴학을 하고 어머니를 돌보려고 합니다')
		await portal.report.click('button')
		await portal.report.wait_for_selector('text=접수되었습니다')
		await agent.give_back()
		last = model.given('Offered')[1]
		assert '휴학신청 결과' in str(last['lines'])
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_phone_number_in_three_boxes():
	async def answer(request):
		if request.method == 'POST':
			return '<p>보호자 연락처 010-1234-5678</p>'
		boxes = ''.join(f'<input id="p{n}" name="p{n}">' for n in range(3))
		return f'<form method="post"><p>보호자 연락처 {boxes}</p><button>신청</button></form>' if request.url == HERE else None

	portal = await served(answer)
	model = Helper(CHECK, *STOPS)
	agent = helping(portal, model, 'leave')
	try:
		await agent.run()
		for n, text in enumerate(('010', '1234', '5678')):
			await portal.report.fill(f'#p{n}', text)
		await portal.report.click('button')
		await portal.report.wait_for_selector('text=010-1234')
		await agent.give_back()
		last = model.given('Offered')[1]
		assert '5678' not in str(last['lines'])
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'opens',
	[f"window.open('{PLAN}')", f"window.open('{PLAN}', 'plan', 'width=700,height=700,noopener')"],
	ids=['plain', 'noopener'],
)
async def test_the_syllabus_window_of_a_plain_lookup(opens):
	seen = []

	async def answer(request):
		if 'RD.ASPX' in request.url:
			seen.append(request.url)
			return '<p>수업목표 말하기</p>'
		return (
			f'<table><tr><td>대학영어</td><td><button type="button" onclick="{opens}">보기</button></td></tr></table>'
			if request.url == ROOT + REPORTS['syllabus'].address
			else None
		)

	portal = await served(answer, 'syllabus')
	try:
		await portal.navigate('survey', 'syllabus')
		view = await portal.navigate('follow', 'syllabus', portal.cursor, 1)
		view = await portal.navigate('use', 'syllabus', view['cursor'], pick(view, '보기'))
		assert seen == [PLAN] and view['inner']
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_windows_in_the_students_turn_and_the_pages_after_it():
	seen, search = [], ROOT + '/SAHJ/SAHJ1021.ASPX'

	async def answer(request):
		if request.url.startswith(search):
			seen.append(request.url)
			return '<p>우편번호 찾기</p>'
		return (
			f'{WHY}<button type="button" id="find" onclick="window.open(\'{search}?q=\' + why.value)">찾기</button><a href="{search}">내역</a>'
			if request.url == HERE
			else None
		)

	portal = await served(answer)
	agent = helping(
		portal, model := Helper(CHECK, {'move': 'open', 'page': 'leave'}, press('link 내역'), *STOPS, effects=['Shows']), 'leave'
	)
	try:
		assert (await agent.run()).handover
		async with portal.report.expect_popup() as opened:
			await portal.report.click('#find')
		window = await opened.value
		assert '우편번호' in await window.inner_text('body')
		await agent.give_back()
		assert '우편번호 찾기' in str(model.given('Offered')[-1]['lines'])
	finally:
		await portal.close()


TERM = '<p><label for="y">학년도</label> <select id="y" name="y"><option>2026<option>2025</select></p>'
PAST = '<table><tr><th>과목<th>상태<tr><td>영어회화<td>승인</table>'


async def asked_about(body, *moves, effects=(), others=(), key='excused_absence'):
	"""What the portal received while a plain question about a form page was looked into."""
	sent = []
	portal = await drawn(api_of(), body, sent, others, key)
	model = Helper(*moves, *STOPS, effects=list(effects))
	try:
		result = await helping(portal, model, key, filling=False).run()
		assert await portal.present(key) == {'state': 'expired'}
		return sent, result, model
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_question_may_search_the_list_of_a_form_page():
	body = f'<form method="post">{TERM}<button>조회</button> <button name="go" value="1">신청</button></form>'
	moves = {**press('choice 학년도'), 'option': 2}, press('button 조회'), {'move': 'answer', 'keep': [1, 2, 3, 4]}
	sent, result, _ = await asked_about(body, *moves, effects=['Search'], others={'POST': body + PAST})
	assert sent == [{'y': ['2025']}]
	assert any('영어회화' in row.text for row in result.rows), result


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'body,words',
	[
		(f'<form method="post">{TERM}<button>확인</button></form>', 'button 확인'),
		('<form method="post"><button>확인</button></form>', 'button 확인'),
		('<p><a href="?mode=cancel&no=3">3</a></p>', 'link 3'),
		('<button onclick="fetch(\'/SAHJ/cancel.ashx?no=3\')">확인</button>', 'button 확인'),
	],
	ids=['beside-a-filter', 'alone', 'link', 'fetch'],
)
async def test_a_question_sends_nothing_from_a_form_page_but_its_search(body, words):
	# Gemini took the control for a harmless one.
	sent, _, model = await asked_about(body, press(words), effects=['Shows'] * 3)
	assert not sent
	assert not any('fill' in str(schema) for schema in model.given('Offered')[-1].get('moves', []))


LOOSE = (
	'<form method="post">'
	+ WHY
	+ '<p><label for="note">세부 사유</label> <input id="note" name="note" autocomplete="off"></p><button id="send">신청</button></form>'
)


@pytest.mark.asyncio
async def test_what_the_student_still_writes_in_the_chat_never_reaches_the_form():
	"""The page can come up while they write. An Enter in the place that was used last would send the form."""
	sent = []
	portal = await drawn(api_of(), LOOSE, sent, key='leave')
	model = Helper(fill(entry('세부 사유', text='입대')), CHECK, CHECK, *STOPS, origins=[['Said']] * 3)
	agent = helping(portal, model, 'leave')
	try:
		for said in (None, '다시 보여 줘'):
			assert (await (agent.give_back(said) if said else agent.run())).handover
			await portal.report.keyboard.type('and my account')
			await portal.report.keyboard.press('Enter')
			await asyncio.sleep(0.5)
			assert not sent
			await portal.report.click('#note')
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_form_that_was_sent_in_an_earlier_turn_is_never_called_unsent():
	sent = []
	portal = await drawn(api_of(), LOOSE, sent, key='leave')
	model = Helper(CHECK, fill(entry('세부 사유', text='입영 통지서를 받았다')), CHECK, *STOPS, origins=[['Said']])
	agent = helping(portal, model, 'leave')
	try:
		assert (await agent.run()).handover
		await portal.report.click('#send')
		await asyncio.sleep(0.5)
		assert len(sent) == 1
		assert (await agent.give_back('세부 사유에 입영 통지서를 받았다고 적어 줘')).handover
		# The student looks at the change and leaves it at what they sent before.
		await agent.give_back()
		assert UNSENT not in str(model.given('Offered')[-1]['messages'])
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize('place', ['fixed', 'absolute'])
async def test_a_page_that_covers_itself_while_it_sends_can_still_be_used(place):
	"""The agent's choice is not sent, so nothing would ever take the cover away again."""
	sent = []
	body = f"""<form method="post"><p><label for="kind">구분</label>
		<select id="kind" name="kind" onchange="wait.hidden = false; this.form.submit()"><option value="">선택<option value="M">군 입대</select></p>
		{COMMENT}<button id="send">신청</button></form>
		<div id="wait" style="position:{place};inset:0;background:#0008" hidden>처리 중입니다</div>"""
	portal = await drawn(api_of(), body, sent, key='leave')
	model = Helper(fill(entry('구분', 2)), CHECK, *STOPS, origins=[['Said']])
	try:
		assert (await helping(portal, model, 'leave').run()).handover and not sent
		await portal.report.click('#send', timeout=5000)
		await asyncio.sleep(0.5)
		assert len(sent) == 1
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_menu_with_the_same_word_is_not_taken_for_a_suggestion():
	menu = '<ul style="position:fixed;top:0;right:0"><li><a href="/GRAD/GRAD9999.ASPX">취업</a></li></ul>'
	portal = await drawn(api_of(), menu + LOOSE, [], key='leave')
	model = Helper(fill(entry('세부 사유', text='취업')), CHECK, *STOPS, origins=[['Said']])
	try:
		assert (await helping(portal, model, 'leave').run()).handover
		assert await portal.report.input_value('#note') == '취업'
	finally:
		await portal.close()
