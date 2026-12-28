"""Kinds of places a form can have: what the agent sees, what the page holds afterwards, and that nothing is sent.

Every page is made up. The calendar and the boxes in place of a drop-down behave like the common libraries.
"""

import asyncio

import pytest

from app.features.student_portal.container.window import HELD, NOT_TAKEN, SENDS
from app.features.student_portal.research import FORM, Given
from tests.support.portal import notes
from tests.support.portal_forms import CHECK, Helper, drawn, entry, fill, helping
from tests.support.portal_pages import ROOT, pick

pytestmark = pytest.mark.browser

KEY = 'leave'
TICKS = ['선택 안 함', '선택함']


async def opened(body, sent, others=()):
	portal = await drawn(pytest.importorskip('playwright.async_api'), f'<form method="post">{body}</form>', sent, others, KEY)
	link = await portal.navigate('survey', KEY, filling=True)
	return portal, await portal.navigate('follow', KEY, link['cursor'], 1, filling=True)


async def put(portal, view, label, answer=None):
	"""One answer: the words of an option, a text, or a press."""
	number = pick(view, label)
	item = view['controls'][number - 1]
	assert item['usable'], label
	extra = {'option': item['options'].index(answer)} if item['kind'] == 'choice' else {} if answer is None else {'text': answer}
	view = await portal.navigate('use', KEY, view['cursor'], number, filling=True, **extra)
	assert view['state'] == 'page', label
	return view


def labels(view):
	return [item['label'] for item in view['controls'] if item['kind'] in ('choice', 'field')]


async def filled_in(body, *answers, holds):
	"""Fill a page in, read back what it really holds, and hand it over. Returns the list for the student and the last view."""
	sent = []
	portal, view = await opened(body + '<button>신청</button>', sent)
	try:
		for label, answer in answers:
			view = await put(portal, view, label, answer)
		held = await portal.report.evaluate(f'() => {holds}')
		shown = await portal.present(KEY)
		assert shown['state'] == 'shown' and not sent
		return held, {item['label']: item['value'] for item in shown['filled']}, view
	finally:
		await portal.close()


# A calendar tied to a read-only place, as jQuery UI and others do it: it opens when the place gets the focus, turns by
# its arrows, writes the date in its own way, and offers no day before the earliest one.
CALENDAR = """<style>.cal { position: absolute; background: white } .cal a, .cal td { cursor: pointer }</style><script>
window.jQuery = { hasData: el => !!el.tool, data: el => el.tool };
function calendar(el, first = '2000-01-01', picked = () => {}) {
	el.tool = { datepicker: { input: el } };
	const box = document.body.appendChild(document.createElement('div'));
	let year = 2026, month = 11;
	box.className = 'cal';
	box.hidden = true;
	const draw = () => {
		const days = Array.from({ length: new Date(year, month + 1, 0).getDate() }, (_, i) => i + 1);
		const cells = [...Array(new Date(year, month, 1).getDay()).fill(''), ...days];
		const rows = [];
		while (cells.length) rows.push('<tr>' + cells.splice(0, 7).map(d => `<td>${d}</td>`).join('') + '</tr>');
		box.innerHTML = `<div><a>◀</a> <span>${year}년 ${month + 1}월</span> <a>▶</a></div><table>${rows.join('')}</table>`;
		const [back, on] = box.querySelectorAll('a');
		back.onclick = () => { month--; if (month < 0) { month = 11; year--; } draw(); };
		on.onclick = () => { month++; if (month > 11) { month = 0; year++; } draw(); };
		box.querySelector('table').onclick = event => {
			const day = event.target.textContent, two = n => String(n).padStart(2, '0');
			if (!day || `${year}-${two(month + 1)}-${two(day)}` < first) return;
			el.value = `${year}.${two(month + 1)}.${two(day)}`;
			box.hidden = true;
			picked();
		};
	};
	el.addEventListener('focus', () => { draw(); box.hidden = false; });
	document.addEventListener('mousedown', event => { if (event.target !== el && !box.contains(event.target)) box.hidden = true; });
}
</script>"""


@pytest.mark.asyncio
async def test_a_date_is_picked_in_the_calendar_of_a_place_that_cannot_be_typed_into():
	body = (
		CALENDAR
		+ '<table><tr><th>휴학기간</th><td><input id="a" readonly> ~ <input id="b" readonly></td></tr></table>'
		+ "<script>calendar(a); calendar(b, '2027-02-09')</script>"
	)
	start, end = '휴학기간 (YYYY-MM-DD) (1/2)', '휴학기간 (YYYY-MM-DD) (2/2)'
	held, listed, view = await filled_in(
		body, (start, '2027-02-08'), (end, '2028-02-29'), (end, '2027-01-31'), (end, '내일'), holds='[a.value, b.value]'
	)
	# A day the calendar does not offer changes nothing, and neither does a word that is no date.
	assert held == ['2027.02.08', '2028.02.29'] and listed == {start: '2027.02.08', end: '2028.02.29'}


@pytest.mark.asyncio
async def test_a_place_that_cannot_be_typed_into_stays_locked_without_a_calendar():
	portal, view = await opened('<p><label for="d">변경학과</label> <input id="d" readonly></p>', [])
	try:
		assert not view['controls'][pick(view, '변경학과') - 1]['usable']
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_date_whose_calendar_sends_the_form_is_put_back():
	sent = []
	body = (
		CALENDAR
		+ '<p><label for="a">휴학시작일</label> <input id="a" readonly></p><script>calendar(a, undefined, () => a.form.submit())</script>'
	)
	portal, view = await opened(body, sent)
	try:
		view = await put(portal, view, '휴학시작일 (YYYY-MM-DD)', '2027-02-08')
		assert view['notices'] == [SENDS] and not sent and await portal.report.input_value('#a') == ''
	finally:
		await portal.close()


# A box in place of a hidden drop-down. One kind follows the real one, the other listens only to presses on itself.
COVER = """<style>.box { display: inline-block; border: 1px solid; min-width: 90px } .box ul { position: absolute; background: white }</style><script>
function cover(el, follows) {
	const box = document.createElement('div');
	el.style.display = 'none';
	el.after(box);
	box.className = 'box';
	box.innerHTML = '<a tabindex="0"></a><ul hidden></ul>';
	const [face, list] = box.children, show = () => { face.textContent = el.selectedOptions[0].text; };
	show();
	if (follows) el.addEventListener('change', show);
	face.onclick = () => {
		list.hidden = !list.hidden;
		list.innerHTML = [...el.options].map(o => `<li>${o.text}</li>`).join('');
		[...list.children].forEach((li, i) => { li.onclick = () => { el.selectedIndex = i; list.hidden = true; show(); el.dispatchEvent(new Event('change', { bubbles: true })); }; });
	};
}
</script>"""
MAJORS = '<option value="">선택<option value="E">영어학부<option value="J">일본어학부'


@pytest.mark.asyncio
@pytest.mark.parametrize('follows', ['true', 'false'])
async def test_a_choice_behind_a_box_of_the_page_is_made_and_seen(follows):
	body = f'{COVER}<table><tr><th>변경학과</th><td><select id="d">{MAJORS}</select></td></tr></table><script>cover(d, {follows})</script>'
	held, listed, view = await filled_in(
		body, ('변경학과', '일본어학부'), holds='[d.value, document.querySelector(".box a").textContent]'
	)
	assert held == ['J', '일본어학부'] and listed == {'변경학과': '일본어학부'}
	assert view['lines'][-1] == '변경학과 · [입력칸]'


@pytest.mark.asyncio
@pytest.mark.parametrize('follows', ['true', 'false'])
async def test_a_box_shows_the_old_choice_again_when_the_new_one_would_be_sent(follows):
	sent = []
	body = f'{COVER}<p><label>변경학과</label> <select id="d" onchange="this.form.submit()">{MAJORS}</select></p><script>cover(d, {follows})</script>'
	portal, view = await opened(body, sent)
	try:
		view = await put(portal, view, '변경학과', '일본어학부')
		assert SENDS in view['notices'] and not sent
		assert await portal.report.evaluate('() => [d.value, document.querySelector(".box a").textContent]') == ['', '선택']
		assert (await portal.present(KEY))['state'] == 'shown'
		await asyncio.sleep(0.5)
		assert not sent
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_drop_down_the_page_hides_for_good_is_not_offered():
	body = f'<table><tr><th>학과</th><td><span>선택</span><select id="d" style="display:none">{MAJORS}</select></td></tr></table>'
	portal, view = await opened(body, [])
	try:
		assert not labels(view) and '학과 · 선택' in view['lines']
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_what_follows_a_hidden_drop_down_is_never_taken_for_its_box():
	"""It shows the chosen words and can be used, but it is the form itself."""
	body = """<p><select id="d" style="display:none"><option>영어학부</select></p>
		<table><tr><td>영어학부</td><td><input id="a"> <button type="button">학과검색</button></td></tr></table>
		<p><select id="e" style="display:none"><option>학기</select></p><p>학기 <input id="b"></p>"""
	portal, view = await opened(body, [])
	try:
		assert labels(view) == ['영어학부', '학기'] and view['lines'][-2:] == ['영어학부 · [입력칸]', '학기 [입력칸]']
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_every_place_of_a_form_has_a_name_of_its_own():
	body = """<table><tr><th>과목명</th><th>결석일</th><th>사유</th></tr>
		<tr><td>대학영어</td><td><input id="a"></td><td><input id="b"></td></tr>
		<tr><td>회계원리</td><td><input id="c"></td><td><input id="d"></td></tr></table>
		<table><tr><th>근로시간</th><td><input id="e">시 <input id="f">분 ~ <input id="g">시 <input id="h">분</td></tr></table>
		<table><tr><td>제목</td><td>신청금액</td></tr><tr><td><input id="i"></td><td><input id="j">원</td></tr></table>
		<div><label>학업계획</label><div><input id="k" placeholder="예: 졸업 후 취업"></div></div>
		<p><input id="l" type="tel" title="비상연락처"></p><p><input name="m"></p>"""
	portal, view = await opened(body, [])
	try:
		assert labels(view) == [
			*('대학영어 · 결석일', '대학영어 · 사유', '회계원리 · 결석일', '회계원리 · 사유'),
			*('근로시간 · 시 (1/2)', '근로시간 · 분 (1/2)', '근로시간 · 시 (2/2)', '근로시간 · 분 (2/2)'),
			*('제목', '신청금액', '학업계획', '비상연락처', ''),
		]
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_row_of_a_list_is_chosen_by_its_words():
	rows = ''.join(
		f'<tr><td><input type="radio" name="r" value="{n}"></td><td>{name}</td><td>{sum_}</td></tr>'
		for n, (name, sum_) in enumerate((('성적우수장학', '100만원'), ('교내근로장학', '50만원')))
	)
	held, listed, _ = await filled_in(
		f'<table><tr><th>선택</th><th>장학명</th><th>금액</th></tr>{rows}</table>',
		('선택', '교내근로장학 · 50만원'),
		holds='document.querySelector(":checked").value',
	)
	assert held == '1' and listed == {'선택': '교내근로장학 · 50만원'}


@pytest.mark.asyncio
async def test_several_entries_of_one_list_can_hold_and_a_closed_one_is_marked():
	body = """<p><label for="m">관심분야</label> <select id="m" multiple><option>영어<option>일본어<option>무역</select></p>
		<p><label for="s">학과</label> <select id="s"><option>선택<optgroup label="아시아대학"><option disabled>몽골어과<option>태국어과</optgroup></select></p>"""
	held, listed, view = await filled_in(
		body,
		('관심분야 · 영어', '선택함'),
		('관심분야 · 무역', '선택함'),
		('학과', '아시아대학 › 몽골어과 (선택할 수 없음)'),
		holds='[[...m.selectedOptions].map(o => o.text), s.value]',
	)
	assert held == [['영어', '무역'], '선택'] and listed == {'관심분야 · 영어': '선택함', '관심분야 · 무역': '선택함'}


@pytest.mark.asyncio
async def test_the_end_of_a_very_long_list_can_be_chosen():
	majors = ''.join(f'<option>전공{n}' for n in range(200))
	held, listed, _ = await filled_in(
		f'<p><label for="c">희망학과</label> <select id="c">{majors}</select></p>', ('희망학과 (2/2)', '전공150'), holds='c.value'
	)
	assert held == '전공150' and listed == {'희망학과 (2/2)': '전공150'}


@pytest.mark.asyncio
async def test_a_tick_that_only_its_drawing_shows_is_set():
	"""The real box is see-through. The page takes a press on it back, and listens to the layer over it."""
	body = """<style>.t { position: relative; display: inline-block; width: 20px; height: 20px; border: 1px solid } .t input { opacity: 0 }
		.t ins { position: absolute; inset: 0 } .on { background: blue }</style>
		<p><span class="t"><input type="checkbox" id="c"><ins></ins></span> 기숙사 거주</p><script>
		c.onclick = () => false;
		document.querySelector('ins').onclick = () => { c.checked = !c.checked; c.parentElement.classList.toggle('on', c.checked); };</script>"""
	held, listed, _ = await filled_in(
		body, ('기숙사 거주', '선택함'), holds='[c.checked, document.querySelectorAll(".on").length]'
	)
	assert held == [True, 1] and listed == {'기숙사 거주': '선택함'}


@pytest.mark.asyncio
async def test_a_text_is_written_into_an_editor_of_the_page_and_into_one_in_a_frame():
	frames = """<iframe id="f" title="편집기" style="width:300px;height:120px" srcdoc="<div role=toolbar><button>굵게</button></div>
		<iframe style='height:60px' srcdoc='<body style=height:40px></body>' onload='this.contentDocument.designMode = &quot;on&quot;'></iframe>"></iframe>"""
	body = f"""<table><tr><th>신청사유</th><td><div role="toolbar"><button type="button">굵게</button></div>
		<div id="e" contenteditable oninput="h.value = this.innerText"></div><input type="hidden" id="h"></td></tr>
		<tr><th>자기소개</th><td>{frames}</td></tr></table>"""
	held, listed, view = await filled_in(
		body,
		('신청사유', '군 입대로 쉽니다'),
		('자기소개', '안녕하세요'),
		holds='[h.value, f.contentDocument.querySelector("iframe").contentDocument.body.innerText]',
	)
	assert held == ['군 입대로 쉽니다', '안녕하세요'] and listed == {'신청사유': '군 입대로 쉽니다', '자기소개': '안녕하세요'}
	assert '굵게' not in str(view['controls'])


@pytest.mark.asyncio
async def test_a_form_in_a_frame_is_filled_in_and_none_of_its_buttons_sends_it():
	sent, inner = [], ROOT + '/SAHJ/SAHJ1099.ASPX'
	form = '<form method="post"><p><label for="w">휴학사유</label> <input id="w" name="w"></p><button>신청</button></form>'
	portal, view = await opened(
		'<iframe src="/SAHJ/SAHJ1099.ASPX" style="width:500px;height:200px"></iframe>', sent, {inner: form}
	)
	try:
		view = await put(portal, view, '신청')
		assert HELD in view['notices'] and not sent
		view = await put(portal, view, '휴학사유', '군 입대')
		assert (await portal.present(KEY))['filled'] == [{'label': '휴학사유', 'value': '군 입대'}]
		assert await portal.report.frames[1].input_value('#w') == '군 입대' and not sent
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_window_drawn_outside_the_content_is_read_and_its_button_is_held():
	sent = []
	window = """<div id="m" role="dialog" style="display:none"><h5>휴학 신청</h5><form method="post">
		<p><label for="w">사유</label> <input id="w" name="w"></p><button>확인</button></form></div>"""
	body = f"""<button type="button" onclick="m.style.display = ''">신청하기</button><template id="t">{window}</template>
		<script>document.body.append(t.content.cloneNode(true))</script>"""
	portal, view = await opened(body, sent)
	try:
		view = await put(portal, view, '신청하기')
		assert '# 휴학 신청' in view['lines']
		view = await put(portal, view, '확인')
		assert HELD in view['notices'] and not sent
		view = await put(portal, view, '신청하기')
		view = await put(portal, view, '사유', '군 입대')
		assert view['controls'][pick(view, '사유') - 1]['value'] == '군 입대'
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'place',
	[
		'<div contenteditable>지난번에 저장한 글</div>',
		'<div role="checkbox" aria-checked="true" tabindex="0">동의합니다</div>',
		'<iframe srcdoc="<body contenteditable>지난 글</body>"></iframe>',
	],
	ids=['editor', 'drawn-tick', 'editor-in-a-frame'],
)
async def test_a_form_without_any_ordinary_place_is_not_sent_by_a_press(place):
	sent = []
	portal, view = await opened(f'{place}<input type="hidden" name="h" value="1"><button>확인</button>', sent)
	try:
		view = await put(portal, view, '확인')
		assert HELD in view['notices'] and not sent
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_what_a_page_does_when_a_place_is_left_belongs_to_that_place():
	body = """<p><label for="a">신청학점</label> <input id="a" onblur="if (!/^\\d+$/.test(value)) { alert('숫자만 입력하세요'); value = '' }"></p>
		<p><label for="b">신청금액</label> <input id="b" onkeyup="value = value.replace(/\\B(?=(\\d{3})+$)/g, ',')"></p>
		<p><label for="c">수강학점</label> <input id="c" onkeyup="e.textContent = value > 18 ? '18학점까지예요' : ''"> <span id="e"></span></p>"""
	sent = []
	portal, view = await opened(body, sent)
	try:
		view = await put(portal, view, '신청학점', '열둘')
		assert view['notices'] == ['숫자만 입력하세요', NOT_TAKEN] and 'value' not in view['controls'][0]
		view = await put(portal, view, '신청금액', '500000')
		assert view['controls'][1]['value'] == '500,000'
		view = await put(portal, view, '수강학점', '20')
		assert '18학점까지예요' in str(view['lines'])
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_place_that_sends_when_it_is_left_is_put_back_and_the_next_one_stays():
	sent = []
	body = """<p><label for="a">학점</label> <input id="a" name="a" onchange="form.submit()"></p>
		<p><label for="b">사유</label> <input id="b" name="b"></p>"""
	portal, view = await opened(body, sent)
	try:
		view = await put(portal, view, '학점', '3')
		assert SENDS in view['notices']
		view = await put(portal, view, '사유', '군 입대')
		assert not view['notices']
		shown = await portal.present(KEY)
		assert shown['filled'] == [{'label': '사유', 'value': '군 입대'}] and not sent
		assert await portal.report.input_value('#a') == ''
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_what_was_saved_before_is_named_as_filled_and_never_told():
	"""Not even when the page refuses the new answer and keeps the old one."""
	body = """<table><tr><th>입대일</th><td><input id="a" type="date" value="2025-03-04"></td></tr>
		<tr><th>학점</th><td><input id="b" type="number" value="17"></td></tr>
		<tr><th>비고</th><td><input id="c" value="예전 글" onchange="value = '예전 글'"></td></tr>
		<tr><th>끝자리</th><td><input id="d" type="tel" value="2012"></td></tr></table>"""
	portal, view = await opened(body, [])
	seen = [view]
	try:
		for label, answer in (('입대일 (YYYY-MM-DD)', '내일'), ('학점', '열둘'), ('비고', '새 글')):
			seen.append(view := await put(portal, view, label, answer))
		assert view['lines'][-4:] == [f'{name} · [이미 적힌 칸]' for name in ('입대일', '학점', '비고', '끝자리')]
		assert not any(old in str(seen) for old in ('2025-03-04', "'17'", '예전 글', '2012'))
		assert (await portal.present(KEY))['filled'] == []
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_place_that_must_be_filled_says_so_however_the_page_marks_it():
	body = """<style>.must::after { content: '*' }</style><table><tr><th class="must">사유</th><td><input id="a"></td></tr>
		<tr><th>학기</th><td><select required><option>1학기</select></td></tr><tr><th>비고 *</th><td><input id="c" required></td></tr></table>"""
	portal, view = await opened(body, [])
	try:
		assert labels(view) == ['사유 (필수)', '학기 (필수)', '비고 *']
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_suggestion_with_the_same_words_is_taken_so_that_its_hidden_code_is_there():
	body = """<p><label for="a">학과</label> <input id="a" autocomplete="off"><input type="hidden" id="h"></p>
		<ul id="u" style="position:absolute;margin:0" hidden><li>영어학부</li><li>영어학부 (야간)</li></ul><script>
		a.oninput = () => { u.hidden = !a.value; };
		u.onclick = event => { a.value = event.target.textContent; h.value = 'E1'; u.hidden = true; };</script>"""
	held, listed, _ = await filled_in(body, ('학과', '영어학부'), holds='[a.value, h.value]')
	assert held == ['영어학부', 'E1'] and listed == {'학과': '영어학부'}


def yes_no(name):
	return f'<input type="radio" name="{name}" value="Y">예 <input type="radio" name="{name}" value="N">아니오'


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'row,names',
	[
		(f'<tr><th>장애여부<td>{yes_no("a")}<th>보훈여부<td>{yes_no("b")}', ['장애여부', '보훈여부']),
		(f'<tr><th>휴학구분<td><select><option>일반<option>군</select><th>학기<td>{yes_no("a")}', ['휴학구분', '학기']),
		('<tr><td>1<td><input type="checkbox"><td>개인정보 수집에 동의', ['1 · 개인정보 수집에 동의']),
		(f'<tr><td>2<td>{yes_no("a")}<td>장학금을 받고 있다', ['2 · 장학금을 받고 있다']),
	],
	ids=['two questions', 'beside a list', 'numbered tick', 'numbered question'],
)
async def test_every_question_in_a_row_keeps_its_own_name(row, names):
	portal, view = await opened(f'<table>{row}</table>', [])
	try:
		assert labels(view) == names
	finally:
		await portal.close()


def ticks(words, kind='checkbox'):
	"""Words with a tick for every mark, none of which has a label."""
	for i in range(words.count('□')):
		words = words.replace('□', f'<input type="{kind}" name="t" value="{i}">', 1)
	return words


def cells(text, tag='td'):
	return ''.join(f'<{tag}>{words}</{tag}>' for words in text.split(' | '))


def wishes(row, second=''):
	return ''.join(f'<tr>{row.format(n)}</tr>' + second for n in (1, 2))


PLACE = '<td><input></td>'
# How the places of a form can stand among its words, and the name of each. Where nobody can tell from the outside which words
# belong to a tick, its name is the line itself, with the place of the tick in it.
LAYOUTS = {
	'words after ticks': (f'<table><tr><th>항목</th>{cells(ticks("□ 등록금 □ 생활비"))}</table>', ['등록금', '생활비']),
	'words before ticks': (f'<table><tr><th>항목</th>{cells(ticks("등록금 □ 생활비 □"))}</table>', ['등록금', '생활비']),
	'a caption in the line': (f'<p>{ticks("항목 □ 등록금 □ 생활비")}</p>', ['등록금', '생활비']),
	'the last tick has a place': (
		f'<p>{ticks("항목 □ 등록금 □ 생활비 □ ")}<input id="etc"></p>',
		['등록금', '생활비', '[입력칸]'],
	),
	'the last tick has a link': (
		f'<p>{ticks("약관 □ 이용약관 □ ")}<a href="#">개인정보 동의</a></p>',
		['이용약관', '개인정보 동의'],
	),
	'one tick': (f'<p>{ticks("위 내용에 동의합니다 □")}</p>', ['위 내용에 동의합니다']),
	'lines': (f'<p>{ticks("항목<br>□ 등록금 □ 생활비<br>□ 기타")}</p>', ['등록금', '생활비', '기타']),
	'a tick per cell': (
		f'<table><tr><th>항목</th>{cells(ticks("□ | 등록금 | □ | 생활비"))}</table>',
		['항목 [이 칸] 등록금 □ 생활비', '항목 □ 등록금 [이 칸] 생활비'],
	),
	'a tick per cell after its words': (
		f'<table><tr><th>항목</th>{cells(ticks("등록금 | □ | 생활비 | □"))}</table>',
		['항목 등록금', '생활비'],
	),
	'a note at the end': (
		f'<table><tr><th>항목</th>{cells(ticks("등록금 | □ | 생활비 | □ | (택1)"))}</table>',
		['항목 등록금 [이 칸] 생활비 □ (택1)', '항목 등록금 □ 생활비 [이 칸] (택1)'],
	),
	'words behind their question': (
		f'<table><tr>{cells(yes_no("a") + " | 장애가 있습니다 | " + yes_no("b") + " | 보훈 대상입니다")}</table>',
		['장애가 있습니다', '보훈 대상입니다'],
	),
	'the question in the same cell': (f'<table><tr>{cells(ticks("성별 □ 남 □ 여", "radio"))}</table>', ['성별']),
	'buttons over two rows': (
		f'<table><tr><th>복학예정</th><td>2027년</td></tr><tr><th rowspan="2">휴학구분</th>{cells(ticks("□일반 □군입대", "radio"))}</tr><tr>{cells(ticks("□육아", "radio"))}</tr></table>',
		['휴학구분'],
	),
	'two wishes in a row each': (
		f'<table>{wishes("<th>{0}지망</th><th>대학</th>" + PLACE + "<th>학과</th>" + PLACE)}</table>',
		['1지망 › 대학', '1지망 › 학과', '2지망 › 대학', '2지망 › 학과'],
	),
	'two wishes in two rows each': (
		f'<table>{wishes("<td rowspan=2>{0}지망</td><td>대학</td>" + PLACE, f"<tr><td>기숙사</td>{PLACE}</tr>")}</table>',
		['1지망 › 대학', '1지망 › 기숙사', '2지망 › 대학', '2지망 › 기숙사'],
	),
	'headings on both sides': (
		f'<table><tr>{cells("항목 | 기간 | 금액", "th")}</tr><tr><th>등록금</th>{PLACE * 2}</tr><tr><th>생활비</th>{PLACE * 2}</tr></table>',
		['등록금 · 기간', '등록금 · 금액', '생활비 · 기간', '생활비 · 금액'],
	),
	'one place in a row': (f'<table><tr>{cells("항목 | 내용", "th")}</tr><tr><th>사유</th>{PLACE}</tr></table>', ['사유']),
}


@pytest.mark.asyncio
async def test_every_place_has_a_name_of_its_own_wherever_it_stands():
	portal, _ = await opened('<p></p>', [])
	try:
		found = {}
		for name, (body, _) in LAYOUTS.items():
			await portal.report.evaluate('body => { document.forms[0].innerHTML = body }', body)
			found[name] = [item['label'] for item in (await portal._look())['controls'] if item['kind'] in ('choice', 'field')]
		wanted = {name: names for name, (_, names) in LAYOUTS.items()}
		if 'the last tick has a place' in found:
			# The place itself comes last.
			found['the last tick has a place'].pop()
		assert found == wanted
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'line,name,value',
	[
		('일반 | □ | 군입대 | □ | (택1)', '일반 □ 군입대 [이 칸] (택1)', '1'),
		('□ | 일반 | □ | 군입대', '□ 일반 [이 칸] 군입대', '1'),
		('일반 □ 군입대 □ (택1)', '일반 □ 군입대 [이 칸] (택1)', '1'),
	],
)
async def test_a_button_whose_words_nobody_can_tell_apart_shows_its_place(line, name, value):
	portal, view = await opened(f'<table><tr><th>구분</th>{cells(ticks(line, "radio"))}</tr></table>', [])
	try:
		options = view['controls'][0]['options']
		(at,) = [i for i, option in enumerate(options) if option.endswith(name)]
		await portal.navigate('use', KEY, view['cursor'], 1, filling=True, option=at)
		assert await portal.report.evaluate('document.querySelector(":checked").value') == value, options
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_cell_that_reaches_over_several_rows_or_columns_moves_no_name():
	days = """<table><tr><th>과목명</th><th colspan="2">기간</th><th>사유</th></tr>
		<tr><td rowspan="2">대학영어</td><td><input id="a"></td><td><input id="b"></td><td><input id="c"></td></tr>
		<tr><td><input id="d"></td><td><input id="e"></td><td><input id="f"></td></tr></table>"""
	wishes = ''.join(
		f'<tr><th rowspan="2">{n}지망</th><th>대학</th><td><input></td></tr><tr><th>학과</th><td><input></td></tr>'
		for n in (1, 2)
	)
	portal, view = await opened(f'{days}<table>{wishes}</table>', [])
	try:
		found = labels(view)
		assert '과목명' not in found[3] and len(set(found[6:])) == 4, found
	finally:
		await portal.close()


CHOICE = '<input type="radio" name="a" value="{}">'


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'words',
	[
		'구분 : 일반 {0} 군입대 {1}',
		'구분 : <b>일반</b> {0} <b>군입대</b> {1}',
		'{0} 일반 {1} <b>군입대</b>',
		'구분 {0} 일반 {1} <b>군입대</b>',
	],
)
async def test_a_button_is_chosen_by_its_own_words_wherever_they_stand(words):
	portal, view = await opened(f'<p>{words.format(CHOICE.format(1), CHOICE.format(2))}</p>', [])
	try:
		options = view['controls'][0]['options']
		(at,) = [i for i, option in enumerate(options) if '군입대' in option]
		await portal.navigate('use', KEY, view['cursor'], 1, filling=True, option=at)
		assert await portal.report.evaluate('document.querySelector(":checked").value') == '2', options
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'body',
	[
		'<fieldset disabled><p><label for="s">학과</label> <select id="s"><option value="">선택<option>영어학부</select></p></fieldset>',
		'<p><label for="s">학과</label> <select id="s"><option value="">선택<option style="display:none">영어학부</select></p>',
	],
	ids=['switched off', 'hidden'],
)
async def test_what_the_page_does_not_offer_is_not_chosen(body):
	portal, view = await opened(body, [])
	try:
		await portal.navigate('use', KEY, view['cursor'], 1, filling=True, option=1)
		assert not await portal.report.evaluate('s.selectedIndex')
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_table_of_places_without_names_does_not_stop_the_reader():
	head = ''.join(f'<td>{n}월</td>' for n in range(1, 13))
	row = '<tr>' + '<td><input>~<input></td>' * 12 + '</tr>'
	async with asyncio.timeout(60):
		portal, view = await opened(f'<table><tr>{head}</tr>{row * 5}</table>', [])
	try:
		assert view['state'] == 'page'
	finally:
		await portal.close()


async def agent_on(body, *moves, **more):
	portal = await drawn(
		pytest.importorskip('playwright.async_api'), f'<form method="post">{body}<button>신청</button></form>', [], (), KEY
	)
	model = Helper(*moves, **more)
	return portal, model, helping(portal, model, KEY)


def asking(*places):
	return {'move': 'ask', 'text': '알려 주세요.', 'fields': list(places)}


@pytest.mark.asyncio
async def test_a_long_text_stays_whole_when_its_place_is_shown_again():
	"""The card writes back every place that is not empty, so it never shows a part of a text."""
	essay = '\n'.join(f'{i}번째 문단입니다. 졸업 후에는 무역 회사에서 일하며 배운 언어를 쓰고 싶습니다.' for i in range(1, 25))
	body = (
		'<p><label for="t">학업계획</label> <textarea id="t"></textarea></p><p><label for="p">희망학기</label> <input id="p"></p>'
	)
	portal, _, agent = await agent_on(body, asking('학업계획'), asking('학업계획', '희망학기'), CHECK)
	try:
		await agent.run()
		fields = (await agent.resume('네', given=(Given(0, text=essay),))).question.fields
		assert await portal.report.input_value('#t') == essay
		given = tuple(Given(i, text=text) for i, text in enumerate((fields[0]['value'], '1학기')) if text)
		await agent.resume('네', given=given)
		assert await portal.report.evaluate('[t.value, p.value]') == [essay, '1학기']
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_long_question_reaches_the_student_to_its_end():
	question = '교수님은 강의계획서에 안내한 수업 목표와 평가 기준에 따라 수업을 진행하였고 과제와 시험에 대한 의견을 충분히 들려주었으며 질문에도 성실하게 답하였다고 생각하지 않습니까?'
	portal, _, agent = await agent_on(f'<table><tr><th>{question}</th><td>{yes_no("a")}</td></tr></table>', asking('교수님은'))
	try:
		(place,) = (await agent.run()).question.fields
		assert place['label'] == question
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_date_and_an_amount_in_figures_go_in():
	body = """<p><label for="d">휴학시작일</label> <input id="d"></p><p><label for="m">신청금액</label> <input id="m" type="number"></p>
		<p><label for="n">환불금액</label> <input id="n"> 원</p><p><label for="p">희망학기</label> <input id="p"></p>"""
	first, held = asking('휴학시작일', '신청금액', '환불금액'), '[d, m, n, p].map(place => place.value)'
	portal, _, agent = await agent_on(body, first, asking(*first['fields'], '희망학기'), CHECK)
	try:
		await agent.run()
		answers = '20270301', '1500000', '2400000'
		fields = (await agent.resume('네', given=tuple(Given(i, text=text) for i, text in enumerate(answers)))).question.fields
		assert await portal.report.evaluate(held) == [*answers, '']
		# The card shows them again, in another notation, and sends back every place that holds something.
		again = tuple(Given(i, text=text) for i, text in enumerate((*(field['value'] for field in fields[:3]), '1학기')) if text)
		filled = (await agent.resume('네', given=again)).handover.filled
		assert await portal.report.evaluate(held) == [*answers, '1학기']
		assert [item['value'] for item in filled] == [*answers, '1학기']
	finally:
		await portal.close()


@pytest.mark.asyncio
@pytest.mark.parametrize(
	'rule,first,second,taken',
	[
		("if (value > 18) value = '15'", '15', '20', False),
		("value = Number(value.replace(/,/g, '')).toLocaleString('en')", '1500', '1500', True),
		('', '졸업 후에는 무역 회사에서 일하고 싶습니다. ' * 40, '졸업 후에는 무역 회사에서 일하고 싶습니다. ' * 40, True),
	],
	ids=['refused', 'written with commas', 'the same long text'],
)
async def test_only_a_correction_that_the_page_refuses_is_reported(rule, first, second, taken):
	tag = 'textarea' if len(first) > 99 else 'input'
	body = f'<p><label for="a">신청내용</label> <{tag} id="a" onchange="{rule}"></{tag}></p>'
	entries = [fill(entry('신청내용', text=text.strip())) for text in (first, second)]
	portal, model, agent = await agent_on(body, *entries, CHECK, origins=[['Said'], ['Said']])
	try:
		await agent.run()
		told = notes(model.given('Offered')[-1])
		assert ('did not take that entry' not in told) == taken, told
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_place_that_already_holds_something_is_marked_and_the_mark_explained():
	portal, model, agent = await agent_on('<p><label for="a">연수기관</label> <input id="a" value="부산대학교"></p>', CHECK)
	try:
		await agent.run()
		seen = str(model.given('Offered')[0])
		assert '[이미 적힌 칸]' in seen and '부산대학교' not in seen and '[이미 적힌 칸]' in FORM
	finally:
		await portal.close()


@pytest.mark.asyncio
async def test_a_calendar_that_also_turns_by_years_is_used_the_same_way():
	arrows = "const [back, on] = box.querySelectorAll('a');"
	years = "const [less, back, on, more] = box.querySelectorAll('a'); less.onclick = () => { year--; draw(); }; more.onclick = () => { year++; draw(); };"
	assert arrows in CALENDAR
	calendar = CALENDAR.replace('<a>◀</a> <span>', '<a>«</a> <a>◀</a> <span>').replace(
		'<a>▶</a></div>', '<a>▶</a> <a>»</a></div>'
	)
	held, listed, _ = await filled_in(
		calendar.replace(arrows, years)
		+ '<p><label for="a">휴학시작일</label> <input id="a" readonly></p><script>calendar(a)</script>',
		('휴학시작일 (YYYY-MM-DD)', '2027-02-08'),
		holds='a.value',
	)
	assert held == '2027.02.08' and list(listed.values()) == [held]
