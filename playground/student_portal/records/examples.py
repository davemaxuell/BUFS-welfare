"""Fictional rows for exercising the same review and reasoning steps without a login."""

SAMPLES = {
	'credit_audit': (
		'졸업기준학점 · 130',
		'취득학점 · 108',
		'전체 부족학점 · 22',
		'전공 영역 부족학점 · 6',
		'이번 학기 수강신청 학점 · 15',
	),
	'graduation_result': ('졸업사정 결과 · 미충족', '졸업시험 · 통과', '총 부족학점 · 22'),
	'degree_exam': ('졸업시험 최종 결과 · 합격',),
	'exemptions': ('졸업시험 면제 · 해당 없음',),
	'grades': ('누적 평점평균 · 3.84', '취득학점 · 108', '이번 학기 평점평균 · 3.92'),
	'credit_categories': ('전공 취득학점 · 48', '교양 취득학점 · 38', '기타 취득학점 · 22'),
	'assessments': ('한국어 회화 · 기말고사 · 91점',),
	'midterm': ('한국어 회화 · 중간고사 · 87점',),
	'timetable': ('한국어 회화 · 월요일 10:00 · B201',),
	'exam_room': ('한국어 회화 · 시험강의실 · C201',),
	'enrolment': ('한국어 회화 · 3학점 · 수강신청 완료',),
	'equivalences': ('한국어 회화 · 대체과목 · 한국어 말하기',),
	'student_record': ('학적 상태 · 재학',),
	'scholarship': ('교내장학 · 지급완료 · 500,000원',),
	'external_aid': ('교외장학 · 선발 결과 · 심사 중',),
	'work_study': ('국가근로 · 도서관 · 주당 8시간',),
	'internship': ('인턴십 · 배정 시간 · 120시간',),
	'topik': ('TOPIK장학금 지급여부 · 지급완료', 'TOPIK장학금 지급액 · 400,000원'),
	'dorm': ('교환학생 기숙사 · 선발 완료',),
}
