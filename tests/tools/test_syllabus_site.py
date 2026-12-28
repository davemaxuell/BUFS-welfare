"""app/tools/public_sites/syllabus.py against a made-up class in the form of the school's data. Every name and number is invented."""

import asyncio
from datetime import date

import pytest

from app.tools.public_sites import syllabus

SITE = 'https://sugang.bufs.ac.kr/MRD'
QUERY = 'year=2031&hakgi=1&gyogwamokCd=XYZT101&bunban=02&gyosuCd='
PAGE = f'{SITE}/EnrollTotalLectureSchedule_RD.aspx?{QUERY}'
DATA = f'{SITE}/EnrollTotalLectureSchedule_RD_XML.aspx?{QUERY}'
PLAN = {
	'제목': '2031학년도 1학기 수업계획서',
	'GYOGWAMOK_CD': 'XYZT101',
	'BUNBAN': '02',
	'GYOGWAMOK_NM': '구름관측입문',
	'GYOSU_CD': '90000001',
	'GYOSU_NM': '하늘봄',
	'BIGO_TIME': '화3',
	'BIGO_HOSIL': 'Z101',
	'HAKJEOM': '2.0',
	'SANGDAM_PL': '화: 13시-14시\nZ동 9호\n010-0000-1234, sky@example.com',
	'강좌구분': '이론(O)  이론과 실험실습(  )  실습(  )',
	'학습형태': '문제중심학습(PBL)(O)  플립1(  )  서비스러닝(  )',
	'수업유형': '캡스톤디자인(  )  기타(  )',
	'성적평가구분': '상대평가',
	'CHULSEOK': '20',
	'중간고사': '30',
	'GIMAL': '50',
	'GWAJE': '0',
	'TOTAL': '100',
	'GWAJE1': '구름 사진 일지',
	'GWAJE2': '',
	'GANGJWA_MOKJEOK': '구름의 종류를 안다.',
	'CHAMGO_SAHANG': '',
	'MIX_SUEOP': 'N',
	'VIRTUAL_GANGJWA': 'N',
	'PSC_H1': '100',
	'PSC_H2': '0',
	'EMAIL': 'hidden@example.com',
	'TEL_NO': '010-0000-9999',
	'BOOK_NM_01': '구름 도감',
	'BOOK_AUTHOR_01': '김바람',
	'BOOK_ISBN_01': '9791100000000',
	'BOOK_NM_02': '',
	'주차1기간': '2031-03-03~2031-03-09',
	'주차1학사일정': '3/5(수) 수강신청 확인',
	'F_JUCHA1': '구름이란 무엇인가',
	'F_JUCHA1_BANGBEOP': '- 강의\n- 관측 실습',
	'F_JUCHA1_BIGO': '',
	'주차2기간': '2031-03-10~2031-03-16',
	'F_JUCHA2': '',
}


def xml(fields: dict[str, str]) -> bytes:
	row = ''.join(f'<{tag}>{value}</{tag}>' for tag, value in fields.items())
	return f'<Table><row>{row}</row></Table>'.encode()


def viewer(data: str = DATA) -> bytes:
	call = f"viewer.openFile('{SITE}/PLAN.mrd','/rfn [{data}]');"
	return f'<html><script>window.onload = function(){{ {call} }};</script></html>'.encode()


class School:
	def __init__(self, data: bytes, page: bytes | None = None) -> None:
		self.answers = {PAGE: viewer() if page is None else page, DATA: data}
		self.asked: list[str] = []

	async def __call__(self, url: str) -> bytes:
		self.asked.append(url)
		return self.answers[url]


def read(school: School, url: str = PAGE) -> syllabus.Syllabus:
	return asyncio.run(syllabus.read(school, url))


def test_a_plan_is_read_as_labelled_lines_key_facts_first_and_weeks_last():
	school = School(xml(PLAN))
	found = read(school, PAGE.replace('https:', 'http:'))
	assert school.asked == [PAGE, DATA] and found.url == PAGE
	assert found.title == '2031학년도 1학기 수업계획서 · 구름관측입문 (XYZT101-02)'
	assert found.lines == (
		'과목명: 구름관측입문 · 과목번호(분반): XYZT101(02)',
		'담당교수: 하늘봄',
		'수업시간: 화3',
		'강의실: Z101',
		'학점: 2.0',
		'상담안내: 화: 13시-14시\nZ동 9호\n[전화번호], [이메일]',
		'성적평가 방법: 상대평가 · 성적평가 비율: 출석 20%, 중간고사 30%, 기말고사 50% (계 100%)',
		'과제1: 구름 사진 일지',
		'교과목 개요: 구름의 종류를 안다.',
		'교과목 유형: 이론, 문제중심학습(PBL)',
		'개발 역량 반영비율: P(문제발견·해결) 100%',
		'교재 및 참고자료 1: 서명 구름 도감 · 저자명 김바람 · ISBN 9791100000000',
		'제1주 (2031-03-03~2031-03-09)\n수업내용 및 학습 목표: 구름이란 무엇인가\n'
		'방법 및 과제물: - 강의\n- 관측 실습\n학사일정: 3/5(수) 수강신청 확인',
	)


PRACTICAL = {tag: text for tag, text in PLAN.items() if not tag.startswith('F_JUCHA')} | {
	'SIHEOM': '중간고사 기간: 관측 발표\n문의 010-0000-1234',
	'J_JUCHA_01': '1',
	'J_JUCHA_NM_01': '제1주',
	'J_GANGUI_CONTENTS_01': '?[안내] 구름을 보는 법',
	'J_GANGUI_BANGBEOP_01': '?- 관측 실습\n- 관측회 3/7(금), 모두 참석',
	'J_BIGO_01': '관측 일지',
	'J_JUCHA_02': '2',
	'J_GANGUI_CONTENTS_02': '구름 이름',
}


def test_the_form_for_practical_classes_keeps_its_weeks_and_its_exam():
	found = read(School(xml(PRACTICAL)))
	assert found.lines[-2:] == (
		'제1주 (2031-03-03~2031-03-09)\n강의내용: [안내] 구름을 보는 법\n강의방법: - 관측 실습\n- 관측회 3/7(금), 모두 참석\n'
		'비고: 관측 일지\n학사일정: 3/5(수) 수강신청 확인',
		'제2주 (2031-03-10~2031-03-16)\n강의내용: 구름 이름',
	)
	assert found.grading[1:] == ('시험: 중간고사 기간: 관측 발표\n문의 [전화번호]',) and set(found.grading) < set(found.lines)


def test_a_week_knows_its_days_what_is_planned_and_what_the_school_calendar_names():
	first, second = read(School(xml(PRACTICAL))).weeks
	assert (first.name, first.first, first.last, first.event) == (
		'제1주',
		date(2031, 3, 3),
		date(2031, 3, 9),
		'3/5(수) 수강신청 확인',
	)
	assert first.said[0] == ('강의내용', '[안내] 구름을 보는 법') and [label for label, _ in first.said] == [
		'강의내용',
		'강의방법',
		'비고',
	]
	assert first.text.endswith('비고: 관측 일지') and '학사일정' in first.lines[0]
	assert (second.event, second.text) == ('', '강의내용: 구름 이름')
	# A week without real days is still among the lines.
	odd = read(School(xml(PRACTICAL | {'주차2기간': '2031-02-30~2031-03-16'})))
	assert [week.name for week in odd.weeks] == ['제1주'] and odd.lines[-1].endswith('구름 이름')
	spaced = read(School(xml(PRACTICAL | {'주차2기간': '2031-03-10 ~ 2031-03-16'})))
	assert spaced.weeks[1].first == date(2031, 3, 10)
	# Nor is one lost that has only a remark, or only a method.
	bare = read(School(xml(PRACTICAL | {'J_BIGO_03': '휴강', 'F_JUCHA4_BANGBEOP': '발표'})))
	assert bare.lines[-2:] == ('제3주\n비고: 휴강', '제4주\n방법 및 과제물: 발표')


def test_a_plan_without_any_weekly_text_says_so():
	bare = {tag: text for tag, text in PLAN.items() if not tag.startswith('F_JUCHA')}
	assert read(School(xml(bare))).lines[-2:] == (
		'주차별 수업내용: 이 계획서에서 찾지 못했어요',
		'제1주 (2031-03-03~2031-03-09)\n학사일정: 3/5(수) 수강신청 확인',
	)


def test_long_text_becomes_several_lines_that_repeat_the_label():
	goals = '\n'.join(f'- 목표 {n}: ' + '구름을 오래 바라본다. ' * 12 for n in range(8))
	found = read(School(xml(PLAN | {'GANGJWA_GOAL': goals, 'F_JUCHA2': '관측 ' * 300})))
	goal_lines = [line for line in found.lines if line.startswith('수업 목표: ')]
	week_lines = [line for line in found.lines if line.startswith('제2주 (2031-03-10~2031-03-16) 수업내용 및 학습 목표: ')]
	assert len(goal_lines) > 1 and len(week_lines) > 1
	assert max(map(len, found.lines)) <= 600
	assert ''.join(goal_lines).count('- 목표 ') == 8 and ''.join(week_lines).count('관측') >= 300


@pytest.mark.parametrize(
	'school',
	[
		School(xml({tag: '' for tag in PLAN} | {'TOTAL': '0'})),
		School(b'<Table></Table>'),
		School(b'<html>error'),
		School(b'<!DOCTYPE t [<!ENTITY a "aaaa">]><Table><row><GYOGWAMOK_NM>&a;</GYOGWAMOK_NM></row></Table>'),
		School(xml(PLAN), page=b'<html>no viewer here</html>'),
		School(xml(PLAN), page=viewer('https://elsewhere.example.com/plan.xml')),
		School(xml(PLAN), page=viewer(DATA.replace('https:', 'http:'))),
	],
)
def test_what_is_not_a_plan_is_unreadable(school):
	with pytest.raises(syllabus.Unreadable):
		read(school)
	assert set(school.asked) <= {PAGE, DATA}


@pytest.mark.parametrize(
	'url, accepted',
	[
		(PAGE, True),
		(PAGE.replace('https:', 'http:'), True),
		(PAGE.replace('XYZT101', ''), False),
		(DATA, False),
		(PAGE.replace('sugang.bufs.ac.kr', 'sugang.bufs.ac.kr.example.com'), False),
		(PAGE.replace('sugang.bufs.ac.kr', 'someone@sugang.bufs.ac.kr'), False),
		(PAGE.replace('https:', 'ftp:'), False),
		('https://[', False),
	],
)
def test_which_addresses_are_read(url, accepted):
	assert syllabus.reads(url) is accepted


@pytest.mark.parametrize(
	'text',
	[
		f'수업계획서 보기 ({PAGE.replace("https:", "http:")})',
		f'계획서는 {PAGE}에서 확인하세요.',
		f'링크: {PAGE}.\n다음 줄',
	],
)
def test_the_address_is_found_in_a_text(text):
	assert syllabus.find(text) == PAGE


def test_a_text_without_one_has_none():
	assert syllabus.find('계획서는 https://sugang.bufs.ac.kr/ 에 있습니다.') is None
