"""What a student types on the page themselves never reaches Gemini, wherever they type it and however the portal shows it
again. Every page is fictional."""

import asyncio
import json

import pytest

from app.features.student_portal.container.catalog import REPORTS
from app.features.student_portal.container.view import concealed, personal, withhold
from app.features.student_portal.container.window import BrowserPortal
from tests.support.portal_forms import CHECK, ESSAY, HEAD, HOLDER, SHOWN, STOPS, WHY, Helper, api_of, drawn, helping, typed
from tests.support.portal_pages import ROOT

NEXT, THIRD = ROOT + '/SAHJ/SAHJ1021.ASPX', ROOT + '/SAHJ/SAHJ1022.ASPX'


@pytest.mark.parametrize(
	'entry,line',
	[
		('42000000', '가구 연소득 42,000,000원'),
		('42,000,000', '가구 연소득 42,000,000원'),
		('42,000,000', '가구 연소득 42000000원'),
		('150,000', '월세 150,000원'),
		('1968-03-04', '보호자 출생일 1968년 03월 04일'),
		('19680304', '보호자 출생일 1968년 3월 4일'),
		('1968-03-04', '보호자 출생일 1968/3/4'),
		('110123456789', '계좌 110) 123 456789'),
		('110123456789', '계좌 110 · 123 · 456789'),
		('01012345678', '휴대폰 010 · 1234 · 5678'),
	],
)
def test_a_number_is_hidden_however_the_portal_groups_it(entry, line):
	shown = concealed(line, {entry})
	assert '[개인정보]' in shown and not any(map(str.isdigit, shown)), shown


def test_other_numbers_stay_readable():
	line = '2026학년도 · 1학기 · 3학점 · 수강인원 40'
	assert concealed(line, {'42,000,000', '1968-03-04', '01012345678'}) == line


def kept(*entries):
	"""What is remembered after the student typed these, one place after the other."""
	portal = BrowserPortal()
	portal._keep_own(list(entries))
	return portal.own


@pytest.mark.parametrize('line', ['보호자 출생 1968-01-24', '보호자 출생 1968년 1월 24일', '보호자 출생 1968년 01월 24일'])
def test_a_date_typed_in_three_places_is_hidden(line):
	assert '24' not in concealed(line, kept('1968', '1', '24'))


@pytest.mark.parametrize('entries', [('3학점',), ('2026학년도 2학기 복학 예정',), ('2026', '1'), ('2026-1',)], ids=str)
def test_terms_and_credits_stay_readable_after_the_student_typed_some(entries):
	rows = [
		'학년도 2026 · 학기 1 · 학점 3 · 성적 A+',
		'2026학년도 1학기 등록금 3,500,000원',
		'2026-1학기 납부 완료',
		'총 이수 학점 98',
	]
	assert [concealed(row, kept(*entries)) for row in rows] == rows


@pytest.mark.parametrize('entry', ['01012345678김영희', '김영희 010-1234-5678', '김영희(모)'])
def test_a_name_is_hidden_whatever_was_typed_beside_it(entry):
	assert '김영희' not in concealed('보호자 김영희', kept(entry))


@pytest.mark.parametrize(
	'text,shown',
	[
		('신한 110 123 456789 로 넣어 줘', '신한 [번호] 로 넣어 줘'),
		('카드 1234 5678 9012 3456', '카드 [번호]'),
		('계좌 110-123-456789, 10만 원', '계좌 [번호], 10만 원'),
		('신한 110 123 456789, 예금주는 저예요', '신한 [번호], 예금주는 저예요'),
		('신한 110–123–456789 로', '신한 [번호] 로'),
		('카드 1234 5678 9012 3456, 만료 12/28', '카드 [번호], 만료 12/28'),
		('카드 1234-5678 9012-3456', '카드 [번호]'),
		('3333 01 2345678 이에요. 전화는 010 1234 5678', '[번호] 이에요. 전화는 [전화번호]'),
	],
)
def test_an_account_in_the_chat_is_taken_out(text, shown):
	assert withhold(text) == withhold(text, amount=True) == shown


@pytest.mark.parametrize(
	'text',
	[
		'2024-2 2025-1 성적 비교해 줘',
		'2024 2025 2026 학년도 성적',
		'3 4 3 4 3 4 3 4 3 4 학점씩',
		'2027-03-01부터 2027-06-30까지',
		'2026-1 205-1001 수업계획서 알려줘',
		'205-1001 205-1002 중에 뭐가 나아?',
		'등록금 3,500,000원, 장학금 500,000원',
	],
)
def test_terms_and_credits_in_a_row_are_no_account(text):
	assert withhold(text) == text


def test_an_amount_or_a_date_in_figures_is_no_personal_detail():
	assert not personal('20270301') and not personal('1500000', amount=True)
	assert not personal('20261228-20270105')
	assert personal('1500000') and personal('010-1234-5678', amount=True)
	# The same account that is taken out of a message does not go into a place either.
	assert personal('신한 110 123 456789 로 환불') and personal('110 123 456789', amount=True)


COMMAS = " oninput=\"this.value = this.value.replace(/\\D/g, '').replace(/\\B(?=(\\d{3})+$)/g, ',')\""


@pytest.mark.browser
@pytest.mark.asyncio
@pytest.mark.parametrize(
	'extra,entry,line',
	[(COMMAS, '42350000', '가구 연소득 42,350,000원'), (' type="date"', '1968-03-04', '보호자 출생 1968년 03월 04일')],
	ids=['amount', 'date'],
)
async def test_the_result_page_writes_a_number_in_its_own_way(extra, entry, line):
	async def student(page):
		await (page.type if extra == COMMAS else page.fill)('#holder', entry)
		await page.click('button')
		await page.wait_for_selector('text=접수')

	body = f'<form method="post">{HOLDER.format(extra)}<button>신청</button></form>'
	seen = await typed(body, student, posted=f'<p>접수</p><p>{line}</p>', key='scholarship')
	assert line.split()[0] in seen and line not in seen


@pytest.mark.browser
@pytest.mark.asyncio
@pytest.mark.parametrize('sends', [True, False])
@pytest.mark.parametrize('on', ["ed.contentDocument.designMode = 'on'", "ed.contentDocument.body.contentEditable = 'true'"])
async def test_what_is_written_in_an_editor(on, sends):
	body = f"""<form method="post"><p>신청 사유</p><iframe id="ed" width="400" height="120"></iframe><p id="copy"></p><button>신청</button></form>
		<script>{on}; ed.contentDocument.body.addEventListener('input', () => {{ copy.textContent = '미리보기 ' + ed.contentDocument.body.innerText }})</script>"""

	async def student(page):
		await page.frame_locator('#ed').locator('body').click()
		await page.keyboard.type('Mother Tran Lan has cancer')
		if sends:
			await page.click('button')
			await page.wait_for_selector('text=접수')

	seen = await typed(body, student, posted=SHOWN.format('Mother Tran Lan has cancer'))
	assert ('접수' if sends else '미리보기') in seen and 'tran lan' not in seen


async def given_back(body, student, others=(), slow=None):
	"""What Gemini got after the student did this with the leave form, the open windows, and the remembered entries."""
	portal = await drawn(api_of(), f'<form method="post">{WHY}{body}</form>', [], dict(others), 'leave')
	if slow:
		address, page = slow

		async def late(route):
			await asyncio.sleep(0.05)
			await route.fulfill(status=200, content_type='text/html; charset=utf-8', body=HEAD + page + '</div>')

		await portal.context.route(address, late)
	agent = helping(portal, model := Helper(CHECK, *STOPS), 'leave')
	try:
		assert (await agent.run()).handover
		await student(portal.report)
		await asyncio.sleep(0.6)
		await agent.give_back()
		return json.dumps(model.inputs, ensure_ascii=False).casefold(), [page.url for page in portal.context.pages]
	finally:
		await portal.close()


@pytest.mark.browser
@pytest.mark.asyncio
async def test_what_is_typed_into_a_question_of_the_page():
	add = "kin.insertAdjacentHTML('beforeend', '<li>가족 ' + prompt('가족 이름') + '</li>')"

	async def student(page):
		page.on('dialog', lambda box: box.accept('Tran Minh'))
		await page.click('text=추가')

	seen, _ = await given_back(f'<ul id="kin"></ul><button type="button" onclick="{add}">추가</button>', student)
	assert '가족' in seen and 'tran minh' not in seen


@pytest.mark.browser
@pytest.mark.asyncio
async def test_what_is_typed_in_a_window_that_another_window_opened():
	first = f'<p>가족 찾기</p><button onclick="window.open(\'{THIRD}\')">새로 입력</button>'
	second = '<input id="name"> <button onclick="opener.opener.kin.textContent = document.querySelector(\'#name\').value">확인</button>'

	async def student(page):
		async with page.expect_popup() as opened:
			await page.click('text=가족 추가')
		one = await opened.value
		async with one.expect_popup() as opened:
			await one.click('text=새로 입력')
		two = await opened.value
		await two.type('#name', 'Tran Minh')
		await two.click('text=확인')

	body = f'<p>가족 <span id="kin"></span></p><button type="button" onclick="window.open(\'{NEXT}\')">가족 추가</button>'
	seen, left = await given_back(body, student, {NEXT: first, THIRD: second})
	assert 'tran minh' not in seen
	# With the student's turn every one of these windows is over.
	assert not {NEXT, THIRD} & set(left)


@pytest.mark.browser
@pytest.mark.asyncio
async def test_what_is_typed_in_a_frame_of_a_window():
	inner = '<input id="name"> <button onclick="top.opener.kin.textContent = document.querySelector(\'#name\').value; top.close()">확인</button>'

	async def student(page):
		async with page.expect_popup() as opened:
			await page.click('text=찾기')
		frame = (await opened.value).frame_locator('iframe')
		await frame.locator('#name').type('Tran Minh')
		await frame.locator('button').click()

	body = f'<p>주소지 <span id="kin"></span></p><button type="button" onclick="window.open(\'{NEXT}\')">찾기</button>'
	outer = f'<p>주소 찾기</p><iframe src="{THIRD}" width="300" height="200"></iframe>'
	assert 'tran minh' not in (await given_back(body, student, {NEXT: outer}, slow=(THIRD, inner)))[0]


@pytest.mark.browser
@pytest.mark.asyncio
async def test_a_page_closed_to_the_assistant_is_not_read_in_a_frame_of_the_form():
	"""The student may open it there during their own turn."""
	closed = ROOT + REPORTS['contact_details'].address
	inside = '<p>비상연락 관계 모 Tran Lan</p><p><label for="z">휴대폰</label> <input id="z" value="x"></p>'
	show = f"layer.innerHTML = '<iframe width=600 height=300 src={closed}></iframe>'"

	async def student(page):
		await page.click('text=연락처 확인')
		await page.frame_locator('iframe').locator('text=비상연락').wait_for()

	body = f'<button type="button" onclick="{show}">연락처 확인</button><div id="layer"></div>'
	seen, _ = await given_back(body, student, {closed: inside})
	assert '연락처 확인' in seen and 'tran lan' not in seen and '비상연락' not in seen


@pytest.mark.browser
@pytest.mark.asyncio
@pytest.mark.parametrize('essay', [ESSAY, '어머니 암 투병으로 간병이 필요하여 휴학을 신청합니다'], ids=['long', 'short'])
async def test_a_printed_document_breaks_a_text_into_lines(essay):
	lines = ['']
	for word in essay.split():
		if len(lines[-1]) + len(word) > 20:
			lines.append('')
		lines[-1] = (lines[-1] + ' ' + word).strip()
	drawn_at = ''.join(
		f'<div style=position:absolute;left:20px;top:{40 + 24 * i}px>{text}</div>'
		for i, text in enumerate(['휴학 신청서', *lines])
	)

	async def student(page):
		await page.fill('#holder', essay)
		await page.click('button')
		await page.wait_for_selector('text=신청되었습니다')
		await asyncio.sleep(1)

	posted = f'<p>신청되었습니다.</p><iframe width=700 height=500 srcdoc="{drawn_at}"></iframe>'
	seen = await typed(f'<form method="post">{HOLDER.format("")}<button>신청</button></form>', student, posted=posted)
	assert '휴학 신청서' in seen
	assert [line for line in lines if line.casefold() in seen] == []


@pytest.mark.browser
@pytest.mark.asyncio
async def test_a_place_that_sends_the_form_while_it_is_typed():
	auto = ' oninput="if (this.value.length === 9) this.form.submit()"'

	async def student(page):
		await page.type('#holder', 'Tran Minh')
		await page.wait_for_selector('text=접수')

	body = f'<form method="post">{HOLDER.format(auto)}<button>신청</button></form>'
	assert 'tran minh' not in await typed(body, student, posted=SHOWN.format('Tran Minh'))


@pytest.mark.browser
@pytest.mark.asyncio
async def test_a_birth_date_in_three_places_and_a_term_on_the_result_page():
	async def student(page):
		for name, value in (('y', '1968'), ('m', '1'), ('d', '24'), ('holder', '2026학년도 2학기 복학 예정, 3학점')):
			await page.type(f'#{name}', value)
		await page.click('button')
		await page.wait_for_selector('text=접수')

	places = ''.join(
		f'<input id="{name}" name="{name}" size="4">{unit} ' for name, unit in (('y', '년'), ('m', '월'), ('d', '일'))
	)
	table = '<table><tr><th>학년도</th><th>학점</th></tr><tr><td>2025</td><td>18</td></tr></table>'
	body = f'<form method="post"><p>보호자 출생일 {places}</p>{HOLDER.format("")}<button>신청</button></form>'
	seen = await typed(body, student, posted=f'<p>접수</p><p>보호자 출생 1968년 1월 24일</p><p>2025학년도 등록금</p>{table}')
	assert '1968년 1월 24일' not in seen and '2025학년도 등록금' in seen and '학점 18' in seen
