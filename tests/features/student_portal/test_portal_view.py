"""What a portal page may reveal to the model, and which of its controls the agent may use."""

import time

import pytest

from app.features.student_portal.container.catalog import FORMS, REPORTS, Access
from app.features.student_portal.container.view import (
	MAX_CONTROLS,
	PART_CHARS,
	checked_view,
	compose,
	destination,
	mask,
	mask_lines,
	names_in,
)

OPEN = next(key for key, report in REPORTS.items() if report.access is Access.OPEN and not report.public and not report.tabs)
FORM = next(key for key, report in REPORTS.items() if report.access is Access.FILL)
PUBLIC = next(key for key, report in REPORTS.items() if report.public)
HERE = 'https://m.bufs.ac.kr/GRAD/GRAD9999.ASPX?mc=1'


def raw(*lines, controls=(), identity=()):
	return {'lines': list(lines), 'controls': [{'at': 0, 'locked': False, **c} for c in controls], 'identity': list(identity)}


@pytest.mark.parametrize(
	'text,shown',
	[
		('성명(영문) KIM MINJI', '[개인정보]'),
		('성명 : 김민지 · 학년 4', '[개인정보] · 학년 4'),
		('생 년 월 일 · : 2004년 01월 02일 · 학년 4', '[개인정보] · 학년 4'),
		('학년 4 · 국적 베트남 · 평점 3.9', '학년 4 · [개인정보] · 평점 3.9'),
		('문의 010-1234-5678', '문의 [전화번호]'),
		('051.509.1234', '[전화번호]'),
		('aid@bufs.test 문의', '[이메일] 문의'),
		('입금 123-456-789012', '입금 [번호]'),
		('학번 20260001', '학번 [번호]'),
		('Minji kim, 김민지', '[본인], [본인]'),
		('학번 20040512', '학번 [본인]'),
		('주민번호 040102-4******', '주민번호 [번호]'),
		('국적 · (빈칸) · 주소 · 부산시 금정구', '[개인정보] · [개인정보]'),
		('국적 · 주소 · 부산시 금정구 · 학년 4', '[개인정보] · [개인정보] · 학년 4'),
		('여권번호 : · 주소 · 46234 · 부산시', '[개인정보] · [개인정보]'),
		('주소 · 46234 · 부산시 금정구 · 학년 4', '[개인정보] · 학년 4'),
		('주소 › 자택 › 기본주소(도로명) · 부산시 금정구 · 학년 4', '[개인정보] · 학년 4'),
		('인적사항 › 주소 · 부산시 금정구 · 학년 4', '인적사항 › [개인정보] · 학년 4'),
		('구분 › 주소 · 내용 부산시 금정구 · 비고 없음', '구분 › [개인정보] · 비고 없음'),
		('* 예금주 : 김철수 · 학년 4', '[개인정보] · 학년 4'),
		('주소 · 46234 · 보호자 › 성명 · 김철수', '[개인정보] [개인정보]'),
		('계좌번호 · 부산 101-20 › 성명 · 홍길동', '[개인정보] [개인정보]'),
		('계좌번호 · : (예금주 : 김철수)', '[개인정보]'),
		('생년월일 · : (성별 : 남)', '[개인정보]'),
		('* 주소 · 46234 · * 성명 · 김철수', '[개인정보] · [개인정보]'),
		('계좌번호 · 보호자 › 주소 · 부산시 금정구', '[개인정보] [개인정보]'),
		('주소 : › 기본주소 · 부산시 금정구 · 학년 4', '[개인정보] · 학년 4'),
		('장학명 성적우수 · 계좌번호 - · 신청상태 선정', '장학명 성적우수 · [개인정보] · 신청상태 선정'),
		('1. 주소 * · 부산시 금정구 · 학년 4', '[개인정보] · 학년 4'),
	],
)
def test_personal_details_are_hidden(text, shown):
	hidden = mask(text, identity=('김민지', 'MINJI KIM', '20040512'))
	assert hidden == shown and mask(hidden) == hidden


@pytest.mark.parametrize(
	'text',
	[
		'등록금 4,123,000원',
		'등록금 4123000원',
		'최종변동일자 2026-03-02',
		'취득학점 108 / 130',
		'국적별 통계 · 5',
		'주소지 변경 안내',
		'ENG101-02 · A+',
		'2026-1학기',
	],
)
def test_academic_facts_stay_readable(text):
	assert mask(text) == text


def test_compact_dates_are_not_mistaken_for_numbers_that_identify():
	assert mask('납부일 20260302') == '납부일 2026-03-02'


def test_public_guides_keep_office_contacts():
	line = '문의 051-509-1234 aid@bufs.test'
	assert mask(line, True, ('김민지',)) == line


def test_a_name_is_learned_from_its_caption_but_ordinary_words_are_not():
	assert names_in(['성명(영문) KIM MINJI', '성명 확인 바랍니다', '성명 | 학번', '이름 · 김민지']) == {'KIM MINJI'}
	assert names_in(['영문성명 › HONG GILDONG · 학과 컴퓨터']) == {'HONG GILDONG'}


def test_hiding_stays_quick_on_a_long_row_of_headings():
	row = '성명' + ' › 가' * 400 + ' · 나 · 다'
	started = time.perf_counter()
	assert mask_lines([row]) == ['[개인정보] · 다']
	assert time.perf_counter() - started < 1


def test_a_value_below_its_caption_is_hidden_too():
	assert mask_lines(['주소', '부산시 금정구', '학년 4']) == ['[개인정보]', '[개인정보]', '학년 4']
	assert mask_lines(['주소', '46234', '부산시 금정구', '학년 4']) == ['[개인정보]'] * 3 + ['학년 4']


def test_an_empty_place_to_type_does_not_hide_the_next_fact():
	assert mask_lines(['계좌번호 [입력칸]', '신청상태 · 승인']) == ['[개인정보]', '신청상태 · 승인']
	assert mask_lines(['주소', '46234 · 부산시 금정구', '학년 4']) == ['[개인정보]', '[개인정보]', '학년 4']


@pytest.mark.parametrize(
	'href,expected',
	[
		('https://m.bufs.ac.kr/GRAD/GRAD9999.ASPX?year=2025', ''),
		('https://m.bufs.ac.kr/GRAD/GRAD9998.ASPX', ''),
		('https://m.bufs.ac.kr' + REPORTS[PUBLIC].address, PUBLIC),
		('https://m.bufs.ac.kr' + REPORTS[OPEN].address, None),
		('https://m.bufs.ac.kr' + REPORTS['contact_details'].address, None),
		('https://m.bufs.ac.kr/OTHER/PAGE1.ASPX', None),
		('https://m.bufs.ac.kr/GRAD/%47RAD9998.ASPX', None),
		('https://m.bufs.ac.kr/GRAD/file.pdf', None),
		('https://m.bufs.ac.kr.other.test/GRAD/GRAD9998.ASPX', None),
		('http://m.bufs.ac.kr/GRAD/GRAD9998.ASPX', None),
		('javascript:go()', None),
		('https://[', None),
	],
)
def test_links_inside_a_page_never_widen_what_was_approved(href, expected):
	assert destination(href, HERE) == expected


@pytest.mark.parametrize('key,allowed', [(OPEN, True), (FORM, False)])
def test_only_lookup_pages_let_the_agent_press_and_type(key, allowed):
	controls = [
		{'kind': 'button', 'label': '조회'},
		{'kind': 'choice', 'label': '학년도', 'options': ['2025', '2026'], 'selected': 1},
		{'kind': 'field', 'label': '교과목명'},
	]
	view, _ = compose(raw(controls=[*controls, {'kind': 'tab', 'label': '안내', 'active': False}]), key, HERE)
	assert [item['usable'] for item in view['controls']] == [allowed] * 3 + [True]
	assert checked_view(view, key) == view
	forged = {**view, 'controls': [{**item, 'usable': True} for item in view['controls']]}
	assert (checked_view(forged, key) is not None) == allowed


def test_a_page_nobody_reviewed_can_only_be_read():
	"""An unlisted page beside an open one, such as a form to cancel an application."""
	controls = [{'kind': 'button', 'label': '신청 취소'}, {'kind': 'tab', 'label': '안내', 'active': False}]
	view, _ = compose(raw('문의 051-509-1234', controls=controls), PUBLIC, HERE, inner=True)
	assert [item['usable'] for item in view['controls']] == [False, True] and view['lines'] == ['문의 [전화번호]']
	assert checked_view(view, PUBLIC) == view
	forged = {**view, 'controls': [{**item, 'usable': True} for item in view['controls']]}
	assert checked_view(forged, PUBLIC) is None


def test_a_link_that_asks_an_application_page_to_do_something_stays_with_the_student():
	link = {'kind': 'link', 'label': '취소', 'href': HERE + '&cmd=cancel'}
	usable = {key: compose(raw(controls=[link]), key, HERE)[0]['controls'][0]['usable'] for key in (OPEN, FORM)}
	assert usable == {OPEN: True, FORM: False}


def test_the_trusted_side_hides_what_the_browser_missed():
	view, _ = compose(raw('평점 3.9', controls=[{'kind': 'button', 'label': '조회'}]), OPEN, HERE)
	leaked = {**view, 'lines': ['주소 · 부산시 금정구'], 'controls': [{**view['controls'][0], 'label': 'aid@bufs.test'}]}
	checked = checked_view(leaked, OPEN)
	assert checked['lines'] == ['[개인정보]'] and checked['controls'][0]['label'] == '[이메일]'


@pytest.mark.parametrize(
	'text,shown',
	[
		('가상계좌 · 부산은행 101-2345-6789-01', '가상계좌 · 부산은행 [번호]'),
		('납부계좌 · 농협 790 1234 5678 91', '납부계좌 · 농협 [번호]'),
		('국민은행 123456 - 78 - 901234 · 납부금액 3,468,000', '국민은행 [번호] · 납부금액 3,468,000'),
		('부산은행-101.2345.6789.01', '부산은행-[번호]'),
		('납부기한 2026-08-26 101 2345 6789 01', '납부기한 2026-08-26 [번호]'),
	],
)
def test_the_account_on_a_bill_is_hidden_however_it_is_written(text, shown):
	bills = [key for key, report in REPORTS.items() if report.accounts]
	assert {'tuition_bill', 'instalment_bill', 'dorm_bill'} <= set(bills)
	for key in bills:
		view, _ = compose(raw(text, controls=[{'kind': 'button', 'label': '출력', 'row': text}]), key, HERE)
		assert view['lines'] == [shown] and view['controls'][0]['row'] == shown
		leaked = {**view, 'lines': [text], 'notices': [text], 'controls': [{**view['controls'][0], 'label': text, 'row': text}]}
		safe = checked_view(leaked, key)
		assert safe['lines'] == safe['notices'] == [shown] and safe['controls'][0]['label'] == safe['controls'][0]['row'] == shown


@pytest.mark.parametrize(
	'text',
	[
		'납부기간 · 2026-08-24 10:00 ~ 2026-08-26 17:00',
		'납부기간 2026.08.24 2026.08.26',
		'수업료 3,468,000 학생회비 120,000 합계 3,588,000원',
		'2026학년도 2학기 · 1차 · 08.24.(월) ~ 08.26.(수)',
		'2026 2 1 3,468,000 500,000 2,968,000',
	],
)
def test_the_dates_and_amounts_of_a_bill_stay_readable(text):
	assert compose(raw(text), 'tuition_bill', HERE)[0]['lines'] == [text]


def test_a_lookup_touches_nothing_on_a_form():
	controls = [
		*({'kind': 'button', 'label': name} for name in ('등록신청', '신규', '조회')),
		{'kind': 'choice', 'label': '면제사유', 'options': ['선택', '교환학생'], 'selected': 0},
		{'kind': 'field', 'label': '교류기관'},
	]
	assert {'tuition_bill', 'degree_deferral', 'career_exemption', 'topik_application'} <= set(FORMS)
	for key in FORMS:
		view, _ = compose(raw('승인구분 · 대기', controls=controls), key, HERE)
		assert view['lines'] == ['승인구분 · 대기'] and len(view['controls']) == len(controls)
		assert not any(item['usable'] for item in view['controls'])
		helped, _ = compose(raw('승인구분 · 대기', controls=controls), key, HERE, filling=True)
		assert all(item['usable'] for item in helped['controls'])
		assert checked_view(helped, key, True) == helped and checked_view(helped, key) is None


@pytest.mark.parametrize('size', range(470, 500, 3))
def test_a_paragraph_cut_before_a_caption_is_still_a_page(size):
	view, _ = compose(raw('가' * size + ' 주소 확인 바랍니다. ' + '나' * 200), OPEN, HERE)
	assert checked_view(view, OPEN) == view


def test_only_approved_tabs_and_what_folds_open_inside_them_are_shown():
	key = next(key for key, report in REPORTS.items() if report.tabs)
	inside = {'kind': 'tab', 'label': '2025학년도 2학기', 'active': False, 'row': REPORTS[key].tabs[0]}
	view, _ = compose(raw(controls=[inside]), key, HERE)
	assert checked_view(view, key) == view
	assert checked_view({**view, 'controls': [{**view['controls'][0], 'row': '연락처'}]}, key) is None


def test_a_label_is_hidden_before_it_is_shortened():
	view, _ = compose(raw(controls=[{'kind': 'button', 'label': '가' * 72 + ' 010-1234-5678'}]), OPEN, HERE)
	assert '010' not in view['controls'][0]['label']


def test_a_long_page_is_split_without_losing_or_repeating_a_line():
	lines = [f'과목 {i} ' + '가' * 150 for i in range(400)]
	controls = [{'kind': 'button', 'label': '자세히', 'row': line[:80], 'at': i} for i, line in enumerate(lines)]
	seen, buttons, part = [], [], 0
	while True:
		view, items = compose(raw(*lines, controls=controls), OPEN, HERE, part=part)
		assert checked_view(view, OPEN) == view and sum(map(len, view['lines'])) <= PART_CHARS + 500
		seen += view['lines']
		buttons += [item for item in view['controls'] if item['kind'] == 'button']
		assert len(items) == len(view['controls'])
		if not any(item['kind'] == 'more' for item in view['controls']):
			break
		part += 1
	assert seen == lines and len(buttons) == len(lines) and part > 5


def test_buttons_left_out_of_a_crowded_page_are_admitted():
	controls = [{'kind': 'button', 'label': f'항목 {i}'} for i in range(MAX_CONTROLS + 5)]
	view, _ = compose(raw('목록', controls=controls), OPEN, HERE)
	assert len(view['controls']) == MAX_CONTROLS and f'{MAX_CONTROLS + 5}개 중 {MAX_CONTROLS}개' in view['notices'][0]


def test_a_later_part_keeps_the_heading_and_the_filter_it_belongs_to():
	lines = ['# 성적', *(f'과목 {i} · A' for i in range(150))]
	choice = {'kind': 'choice', 'label': '학년도', 'options': ['2025', '2026'], 'selected': 1, 'row': '학년도', 'at': 0}
	view, _ = compose(raw(*lines, controls=[choice]), OPEN, HERE, part=1)
	assert view['part'] == [2, 2] and view['lines'][:2] == ['# 성적', '과목 119 · A']
	assert view['controls'][0]['label'] == '학년도' and checked_view(view, OPEN) == view


def test_every_piece_of_a_line_keeps_the_reply_it_came_with():
	view, _ = compose(raw('# 성적', '가 ' * 400, '나'), OPEN, HERE, entry=3, turn=5, born=[3, 4, 5])
	assert view['born'] == [3, 4, 4, 5] and checked_view(view, OPEN) == view
