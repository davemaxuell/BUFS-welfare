"""Report metadata, separate from intent selection. No student-to-topic or query-to-URL rules."""

from dataclasses import dataclass
from enum import StrEnum

HOME = 'https://m.bufs.ac.kr/Default.aspx'


@dataclass(frozen=True, slots=True)
class Guide:
	title: str
	url: str
	en: str
	ko: str

	def display(self, lang: str) -> dict:
		return {'title': self.title, 'url': self.url, 'text': self.ko if lang == 'ko' else self.en}


CREDIT_GUIDE = Guide(
	'BUFS · 학업성적사정표',
	'https://www.bufs.ac.kr/data/file/icfle_edu/540811764_vAXcUChJ_77f8ef6dfbabcbbfdc1cefb0ef3b29af8cd9bc33.pdf#page=43',
	'Use the assessment for your entry year. Check the reported shortfall and each credit category. Courses in progress and unassigned categories need separate review.',
	'입학년도 기준의 부족학점과 이수구분별 요건을 확인하세요. 수강 중인 과목과 이수구분 미지정 과목은 따로 확인해야 해요.',
)
AUDIT_GUIDE = Guide(
	'BUFS · 졸업사정 자가진단',
	'https://www.bufs.ac.kr/bbs/board.php?bo_table=dcp_board&wr_id=203',
	'Check the graduation assessment result. If a previous exam pass is missing during assessment, compare the individual academic report.',
	'졸업사정결과표를 확인하세요. 사정 기간 중 이전 졸업시험 합격 내역이 보이지 않으면 학업성적사정표와 비교하세요.',
)
IT_GUIDE = Guide(
	'BUFS · IT Services',
	'https://oiaglobal.bufs.ac.kr/it',
	'The student portal provides personal schedules and academic results. Check the selected year and semester.',
	'학생포털에서 개인시간표와 성적을 확인할 수 있어요. 선택한 학년도와 학기를 확인하세요.',
)


class Access(StrEnum):
	"""What the agent may do on a page. Decided page by page in docs/features/student-portal-access.md."""

	OPEN = 'open'  # Read it and use any control on it.
	FILL = 'fill'  # Read it. Only when asked to, fill in its form with the student, who presses the final button.
	CLOSED = 'closed'  # Only the student opens it.


@dataclass(frozen=True, slots=True)
class Report:
	group: str
	title: str
	en: str
	description: str
	address: str
	guide: Guide | None = None
	access: Access = Access.OPEN
	# When set, only these tabs of the page exist for the agent.
	tabs: tuple[str, ...] = ()
	# When set, only these columns of its tables exist for the agent. A row without column headings is left out.
	columns: tuple[str, ...] = ()
	# A public guide holds no personal data, so office phone numbers stay readable.
	public: bool = False
	# Printed documents that this page opens in a window of their own. They are only read.
	windows: tuple[str, ...] = ()
	# Captions in those documents whose value is how to reach a member of staff, always hidden, and the captions after it.
	contacts: tuple[str, ...] = ()
	after_contacts: tuple[str, ...] = ()
	# It can print the account to pay into, whose digits are hidden however they are written.
	accounts: bool = False
	# A list whose button has to send the page to open a form, where a wrong save would bind nobody to anything.
	# On any other form page the agent may send a lookup only, for as long as a place to fill in stands open.
	opens_by_sending: bool = False

	@property
	def path(self):
		return self.title if self.group == self.title else f'{self.group} → {self.title}'

	@property
	def readable(self):
		return self.access is not Access.CLOSED


# Gemini picks a page from these descriptions by meaning. They are never search terms.
REPORTS = {
	'credit_audit': Report(
		'졸업',
		'학업성적사정표',
		'Graduation credits',
		'Graduation credit shortfall, overall and by major or category. Includes required and earned credits. 졸업 부족학점·취득학점·기준학점',
		'/GRAD/GRAD4010.ASPX',
		CREDIT_GUIDE,
	),
	'graduation_result': Report(
		'졸업',
		'졸업사정결과표',
		'Graduation assessment',
		'Overall graduation assessment and outstanding degree conditions. 졸업 가능 여부',
		'/GRAD/GRAD4050.ASPX',
		AUDIT_GUIDE,
	),
	'degree_exam': Report(
		'졸업',
		'졸업시험 결과조회',
		'Graduation exam',
		'Graduation exam pass and final result',
		'/GRAD/GRAD2010.ASPX',
		AUDIT_GUIDE,
	),
	'exemptions': Report(
		'졸업',
		'졸업사정기준 면제현황 조회',
		'Graduation exemptions',
		'Granted exemptions and remarks',
		'/GRAD/GRAD4030.ASPX',
		AUDIT_GUIDE,
	),
	'graduation_guide': Report(
		'졸업',
		'졸업 안내',
		'Graduation guide',
		'General rules for graduating: what everyone has to meet, graduating early, postponing the degree, and the credits needed to complete each year by entry year. 졸업 요건·조기졸업 기준·학사학위취득유예·수료학점',
		'/Information/GRAD2020.aspx',
		public=True,
	),
	'early_graduation': Report(
		'졸업',
		'조기졸업 신청/조회',
		'Early graduation application',
		'Whether applications to graduate early are open now, and the student’s own application. 조기졸업 신청 가능 여부·신청 내역',
		'/GRAD/GRAD3010.ASPX',
		access=Access.FILL,
	),
	'degree_deferral': Report(
		'졸업',
		'학사학위취득유예 신청',
		'Postponing the degree',
		'Whether applications to postpone the degree by a semester are open now, and the student’s own application. 졸업유예 신청 가능 여부·신청 내역',
		'/GRAD/GRAD3020.ASPX',
		access=Access.FILL,
	),
	'career_exemption': Report(
		'졸업',
		'취업커뮤니티면제 신청',
		'Career community exemption',
		'Requests to be excused from the 취업커뮤니티 career course in certain semesters, such as during an exchange, with their approval or refusal. 취업커뮤니티 면제 신청·승인 상태',
		'/GRAD/GRAD3030.ASPX',
		access=Access.FILL,
	),
	'micro_major_certificate': Report(
		'졸업',
		'마이크로전공 이수증 발급',
		'Micro major certificate',
		'The student’s own micro majors with the credits completed, and where to print the certificate. 마이크로전공 이수학점·이수증',
		'/GRAD/GRAD4060.ASPX',
	),
	'grades': Report(
		'성적',
		'개인성적 조회',
		'Grades and GPA',
		'GPA, course grades, attempted and earned credits by semester. 평점·성적',
		'/SCRO/SCRO2010.ASPX',
		IT_GUIDE,
	),
	'credit_categories': Report(
		'성적',
		'이수구분별 학업성적내역조회',
		'Credits by category',
		'Past completed courses and credits earned in each category. 전공·교양별 취득내역',
		'/SCRO/SCRO3020.ASPX',
		IT_GUIDE,
	),
	'assessments': Report(
		'성적',
		'기말/계절 성적조회',
		'Exam and assessment scores',
		'Final, quiz, assignment and course score components',
		'/SCRO/SCRO2060.ASPX',
		IT_GUIDE,
	),
	'midterm': Report(
		'성적',
		'중간고사 성적조회',
		'Midterm scores',
		'Individual midterm results',
		'/SCRO/SCRO2020.ASPX',
		IT_GUIDE,
	),
	'grade_rules': Report(
		'성적',
		'성적처리기준',
		'Grading rules',
		'Letter grades and grade points, GPA and percentage conversion, academic warnings, and points for attendance. 성적 평가 기준·백분위 환산·학사경고',
		'/Information/SCRO1010.ASPX',
		public=True,
	),
	'transcript': Report(
		'성적',
		'성적표 출력',
		'Grade report',
		'The student’s own printable grade report. 성적표',
		'/SCRO/SCRO3030.ASPX',
		IT_GUIDE,
	),
	'category_change': Report(
		'성적',
		'이수구분변경 신청/조회',
		'Course category change',
		'Requests to change the category that a completed course counts toward, such as major or general education, with their status. 이수구분 변경 신청·처리 상태',
		'/SCRO/SCRO3010.ASPX',
		access=Access.FILL,
	),
	'grade_withdrawal': Report(
		'성적',
		'성적포기신청',
		'Giving up a grade',
		'How to give up a grade already received, whether requests are open, and the student’s own requests. 성적포기 신청 기간·내역',
		'/SCRO/SCRO3040.ASPX',
		access=Access.FILL,
	),
	'grading_option': Report(
		'성적',
		'성적선택제 신청',
		'Choice of grading',
		'How to choose the way a course is graded, whether requests are open, and the student’s own choices. 성적 평가 선택제 신청 기간·내역',
		'/SCRO/SCRO3050.ASPX',
		access=Access.FILL,
	),
	'course_evaluation': Report(
		'성적',
		'수업평가 입력',
		'Course evaluation',
		'The evaluation forms the student fills in for their own courses, and which of them are done. 수업평가·강의평가 입력 여부',
		'/SCRO/SCRO2040.ASPX',
		access=Access.FILL,
		opens_by_sending=True,
	),
	'timetable': Report(
		'수업',
		'개인시간표 조회',
		'Class timetable',
		'Personal weekly class times and rooms',
		'/LESN/LESN7010.ASPX',
		IT_GUIDE,
	),
	'exam_room': Report(
		'수업',
		'시험강의실 조회',
		'Exam room',
		'Location, date and time of course exams',
		'/LESN/LESN7020.ASPX',
		IT_GUIDE,
	),
	'enrolment': Report(
		'수업',
		'개인별 수강신청 조회',
		'Registered courses',
		'Current course registrations, credits, sections and retakes',
		'/LESN/LESN6030.ASPX',
		IT_GUIDE,
	),
	'equivalences': Report(
		'교육과정',
		'개인별 동일대체과목 조회',
		'Equivalent courses',
		'Individual equivalent or replacement courses',
		'/LESN/LESN5030.ASPX',
	),
	'student_record': Report(
		'학적',
		'통합학적부',
		'Student record',
		'Own programme record: tuition paid by term, leave and status changes, courses per term, GPA and class rank, scholarships received, majors, exchange, teacher training. 납부내역·학적변동·석차·장학 수혜',
		'/SAHJ/A/SAHJA0010S.aspx',
		tabs=('입학', '등록', '학적변동', '수강', '성적', '장학', '국제교류', '전공', '졸업', '교직'),
	),
	'scholarship': Report(
		'장학 / 복지',
		'교내장학 신청/조회',
		'Campus scholarship',
		'General campus aid applications and results. 교내장학 내역',
		'/SAJH/SAJH2020.ASPX',
		access=Access.FILL,
		accounts=True,
	),
	'external_aid': Report(
		'장학 / 복지',
		'교외장학 신청/조회',
		'External scholarship',
		'External scholarship application status',
		'/SAJH/SAJH2021.ASPX',
		access=Access.FILL,
		accounts=True,
	),
	'work_study': Report(
		'장학 / 복지',
		'근로(국가근로) 신청/조회',
		'Work-study placement',
		'National work-study allocation and hours',
		'/SAJH/SAJH2010.ASPX',
		access=Access.FILL,
		accounts=True,
	),
	'internship': Report(
		'장학 / 복지',
		'근로(인턴십) 신청/조회',
		'Internship placement',
		'Internship allocation and assigned hours',
		'/SAJH/SAJH2011.ASPX',
		access=Access.FILL,
		accounts=True,
	),
	'teaching_guide': Report(
		'교직',
		'교직과정 안내',
		'Teacher training guide',
		'How to become a certified school teacher: selection for the teacher training course, credits, teaching practice, volunteering, tests, the certificate and giving the course up. 교직과정 선발·이수학점·교육실습·교원자격증·교직 포기',
		'/Information/LESN5050.ASPX',
		public=True,
	),
	'domestic_exchange_guide': Report(
		'교류프로그램',
		'국내교류 프로그램 소개',
		'Exchange within Korea',
		'Studying for a term at another Korean university: who can apply, how, credit limits, tuition and the partner universities. 국내대학 학점교류 지원자격·방법·교류대학',
		'/Information/IAGG1010.ASPX',
		public=True,
	),
	'overseas_exchange_guide': Report(
		'교류프로그램',
		'해외교류 프로그램 소개',
		'Exchange abroad',
		'Dual degrees, exchange semesters, English semesters and short programmes abroad, with countries, grade and language conditions, tuition support and when students are selected. 해외교환학생·복수학위·SAP·선발 일정',
		'/Information/IAGG1020.ASPX',
		public=True,
	),
	'exchange_application': Report(
		'교류프로그램',
		'교류신청',
		'Exchange application',
		'The student’s own applications for an exchange in a given year and semester. 교류신청 내역',
		'/IAGG/IAGG1030.ASPX',
		access=Access.FILL,
	),
	'topik_application': Report(
		'교류프로그램',
		'TOPIK장학금신청',
		'TOPIK scholarship application',
		'Whether applications for the TOPIK scholarship are open now, and the application page. TOPIK장학금 신청 가능 여부',
		'/IAGG/B/IAGGB0010U.aspx',
		access=Access.FILL,
		accounts=True,
	),
	'topik': Report(
		'교류프로그램',
		'TOPIK장학금신청확인',
		'TOPIK scholarship',
		'TOPIK scholarship payment status, amount and date. 한국어능력시험 장학금 지급 여부',
		'/IAGG/B/IAGGB0020U.aspx',
		columns=('년도', '학기', 'TOPIK등급', 'TOPIK취득일', '지급여부', '지급금액', '지급날짜', '비고'),
		accounts=True,
	),
	'dorm_application': Report(
		'교류프로그램',
		'기숙사입사지원서접수',
		'Dormitory application',
		'Whether applications to live in the dormitory are open now, and the application page. 기숙사 입사 지원 가능 여부',
		'/IAGG/C/IAGGC0010U.aspx',
		access=Access.FILL,
		accounts=True,
	),
	'dorm': Report(
		'교류프로그램',
		'지원서접수내역관리',
		'Exchange housing',
		'The student’s own dormitory application after it was sent: acceptance and room, changing or cancelling it, and the refund account. 기숙사 지원 내역·합격·호실 배정·지원서 수정·지원 취소·환불 계좌',
		'/IAGG/C/IAGGC0020U.aspx',
		access=Access.CLOSED,
	),
	'status_guide': Report(
		'학적',
		'학적변동 안내',
		'Leave and status rules',
		'Rules for leave of absence, return, changing department, readmission and withdrawal. 휴학·복학·전과·재입학·자퇴 기준',
		'/Information/SAHJ1010.aspx',
		public=True,
	),
	'leave': Report(
		'학적',
		'온라인 휴·복학 신청',
		'Leave or return application',
		'Whether leave or return applications are open now and the application page. 휴학·복학 신청 가능 여부',
		'/SAHJ/SAHJ1020.ASPX',
		access=Access.FILL,
	),
	'transfer': Report(
		'학적',
		'전부(과) 신청',
		'Department change application',
		'Whether department change applications are open now. 전과 신청 가능 여부',
		'/SAHJ/SAHJ1050.ASPX',
		access=Access.FILL,
	),
	'intended_major': Report(
		'학적',
		'희망전공 신청',
		'Intended major application',
		'Whether intended major applications are open now. 희망전공 신청 가능 여부',
		'/SAHJ/SAHJ1090.ASPX',
		access=Access.FILL,
	),
	'major_plan': Report(
		'학적',
		'전공관리',
		'Major management',
		'Managing the courses of a declared major, when open',
		'/SAHJ/SAHJ1100.ASPX',
		access=Access.FILL,
	),
	'contact_details': Report(
		'학적',
		'개인정보 변경',
		'Personal details',
		'Where the student changes their own address, phone, email or bank account',
		'/SAHJ/SAHJ1030.ASPX',
		access=Access.CLOSED,
	),
	'scholarship_guide': Report(
		'장학 / 복지',
		'장학금 안내',
		'Scholarship guide',
		'Campus and national scholarships with eligibility, grade conditions and amounts. 장학금 종류·지급조건·소득분위',
		'/Information/SAJH1020.ASPX',
		public=True,
	),
	'mentoring_work': Report(
		'장학 / 복지',
		'근로(대청교) 신청/조회',
		'Mentoring work-study',
		'University student mentoring work-study application and result',
		'/SAJH/SAJH2012.ASPX',
		access=Access.FILL,
		accounts=True,
	),
	'work_log': Report(
		'장학 / 복지',
		'근로결과등록',
		'Work-study hours',
		'Work-study hours the student logged and whether they were approved. 근로시간·승인여부',
		'/SAJH/SAJH2030.ASPX',
		access=Access.FILL,
		accounts=True,
	),
	'locker': Report(
		'장학 / 복지',
		'사물함추첨신청',
		'Locker draw',
		'Locker rules and the draw application',
		'/SAHJ/SAHJ1060.ASPX',
		access=Access.FILL,
	),
	'event_absence': Report(
		'장학 / 복지',
		'행사참여(공무결석) 확인서 출력',
		'Event absence confirmation',
		'Official events the student took part in, used for excused absence',
		'/SAJH/SAJH2050.ASPX',
	),
	'aid_confirmation': Report(
		'장학 / 복지',
		'장학금지급확인서',
		'Scholarship payment confirmation',
		'Printable confirmation of scholarships paid',
		'/SAJH/SAJH2070.ASPX',
	),
	'no_aid_certificate': Report(
		'장학 / 복지',
		'장학금비수혜증명서 출력',
		'Certificate of no scholarship',
		'Printable certificate that no scholarship was received in a term',
		'/SAJH/SAJH2080.ASPX',
	),
	'curriculum_guide': Report(
		'교육과정',
		'연도별 교육과정 안내',
		'Curriculum by entry year',
		'Required credits by category for each entry year. 학번별 기본이수표',
		'/Information/LESN5010.ASPX',
		public=True,
	),
	'free_semester_guide': Report(
		'교육과정',
		'자유학기제 안내',
		'Free semester programmes',
		'Career exploration, field placement, job skills and overseas semesters with credits and application periods',
		'/Information/LESN5120.ASPX',
		public=True,
	),
	'syllabus': Report(
		'수업',
		'수업계획서 / 수업평가 결과 조회',
		'Syllabus and course ratings',
		'Every class of a semester with its professor, time and rating. The 보기 button of a class opens its syllabus with the outline, goals, office hours, grading, textbook and weekly plan',
		'/LESN/LESN2010.ASPX',
		windows=('/MRD/LESN/LESN2010P_RD.ASPX',),
		contacts=('연락처', 'E-mail'),
		after_contacts=('상담안내', '(Office Hours)'),
	),
	'class_timetable': Report(
		'수업',
		'수업시간표 안내',
		'Timetable of all classes',
		'Weekly timetable of the classes the university runs in a term, by college and department. Not the personal schedule. 단과대학·학과별 수업시간표',
		'/LESN/LESN7030.ASPX',
	),
	'enrolment_guide': Report(
		'수업',
		'수강신청 안내',
		'Course registration guide',
		'How and when to register for courses: days by year, wish list, credit limits by entry year, retakes and dropping a course. 수강신청 방법·장바구니·최대 학점·재수강·취소',
		'/Information/LESN6020.ASPX',
		public=True,
	),
	'cancelled_classes': Report(
		'수업',
		'폐강과목 조회',
		'Cancelled classes',
		'Class sections the university cancelled in a term, with professor, time, room and credits. 폐강 여부',
		'/LESN/LESN7040.ASPX',
	),
	'attendance_guide': Report(
		'수업',
		'전자출결 안내',
		'Electronic attendance guide',
		'How to set up and use the attendance app, and when lateness or leaving early counts as an absence. 전자출결 이용 방법·지각·조퇴 기준',
		'/Information/LESN7050.ASPX',
		public=True,
	),
	'excused_absence': Report(
		'수업',
		'공인결석계 신청',
		'Excused absence request',
		'How to request an excused absence, and the requests the student already made with their status. 공인결석 신청 방법·처리 상태',
		'/ENRL/ENRL6010.ASPX',
		access=Access.FILL,
	),
	'top_rated_classes': Report(
		'수업',
		'수업평가 우수강좌',
		'Highly rated classes',
		'The list of highly rated classes that the university itself publishes, with professor, section and class size. 우수강좌 목록',
		'/LESN/LESN2020.ASPX',
	),
	'offered_courses': Report(
		'교육과정',
		'개설교과목 조회',
		'Courses offered',
		'Courses offered in a term by college and department, with instructor, time, room and credits',
		'/LESN/LESN6010.ASPX',
	),
	'course_equivalents': Report(
		'교육과정',
		'과목별 동일대체과목 조회',
		'Equivalents of a course',
		'Search any course name for its equivalent or substitute courses',
		'/LESN/LESN5020.ASPX',
	),
	'double_major_guide': Report(
		'제 2전공',
		'복수전공 안내',
		'Double major guide',
		'Double major credits and degree by entry year',
		'/Information/INFO1000.ASPX',
		public=True,
	),
	'minor_guide': Report(
		'제 2전공',
		'부전공 안내',
		'Minor guide',
		'Minor credits by entry year',
		'/Information/LESN5130.ASPX',
		public=True,
	),
	'designed_major_guide': Report(
		'제 2전공',
		'학생설계융합전공 안내',
		'Self-designed major guide',
		'Self-designed convergence major types, credits and how to apply',
		'/Information/LESN5110.ASPX',
		public=True,
	),
	'micro_major_guide': Report(
		'제 2전공',
		'마이크로전공 안내',
		'Micro major guide',
		'Micro majors offered, credits and how to apply',
		'/Information/LESN5100.ASPX',
		public=True,
	),
	'designed_major_courses': Report(
		'제 2전공',
		'학생설계융합전공 조회',
		'Self-designed major courses',
		'Courses that count towards each area of a self-designed convergence major',
		'/LESN/LESN5090.ASPX',
	),
	'second_major': Report(
		'제 2전공',
		'제 2전공 신청',
		'Second major application',
		'Whether double major, minor or micro major applications are open now. 제2전공 신청 가능 여부',
		'/SAHJ/SAHJ1040.ASPX',
		access=Access.FILL,
	),
	'tuition_guide': Report(
		'등록',
		'등록금 납부 안내',
		'Paying tuition',
		'When, where and how tuition is paid: payment periods, banks, instalments, a semester beyond the regular ones, registering with a bill of 0 won, tuition by major group, and the refund after tuition was lowered. 등록금 납부기간·분할납부 기준·초과학기 등록금·0원 등록·전공별 등록금',
		'/Information/REGI1010.ASPX',
		public=True,
	),
	'refund_rules': Report(
		'등록',
		'등록금 반환 기준',
		'Tuition refund rules',
		'What share of tuition is returned after withdrawing, depending on the day of the semester and on whether the student was on leave. 자퇴 시 등록금 반환 비율',
		'/Information/REGI1020.ASPX',
		public=True,
	),
	'instalment_plan': Report(
		'등록',
		'분할납부 신청',
		'Paying in instalments',
		'Whether requests to pay tuition in instalments are open now, and the request page. 분할납부 신청 가능 여부',
		'/REGI/REGI2010.ASPX',
		access=Access.FILL,
		accounts=True,
	),
	'tuition_bill': Report(
		'등록',
		'등록금고지서 출력',
		'Tuition bill',
		'The student’s own tuition bill and how much they have to pay. With a bill of 0 won the student registers here. 등록금 고지 금액·0원 등록신청',
		'/REGI/REGI2020.ASPX',
		access=Access.FILL,
		accounts=True,
	),
	'instalment_bill': Report(
		'등록',
		'분납고지서 출력',
		'Instalment bill',
		'The student’s own bill for each instalment, after a request to pay in instalments. 분할납부 회차별 고지 금액',
		'/REGI/REGI2070.ASPX',
		accounts=True,
	),
	'tuition_receipt': Report(
		'등록',
		'등록금납부확인서 출력',
		'Tuition payment confirmation',
		'Whether and how much tuition the student paid in one semester, as a printable confirmation. 등록금 납부 여부·납부 금액',
		'/REGI/REGI2030.ASPX',
	),
	'tuition_receipt_en': Report(
		'등록',
		'등록금납부확인서(영문) 출력',
		'Tuition payment confirmation in English',
		'The same confirmation of paid tuition as an English document. 영문 등록금 납부확인서',
		'/REGI/REGI2080.ASPX',
	),
	'education_costs': Report(
		'등록',
		'교육비납입증명서 출력',
		'Certificate of education costs',
		'Certificate of the education costs paid in one year, such as for a tax return. 연간 교육비 납입액',
		'/REGI/REGI2060.ASPX',
	),
	'dorm_bill': Report(
		'등록',
		'기숙사납부고지서 출력',
		'Dormitory bill',
		'The student’s own dormitory bill for 외성생활관, 거성경원아파트 or 학생기숙사. 기숙사비 고지 금액',
		'/REGI/REGI2040.ASPX',
		accounts=True,
	),
	'dorm_receipt': Report(
		'등록',
		'기숙사납부영수증 출력',
		'Dormitory receipt',
		'The student’s own receipt for a paid dormitory fee, by dormitory. 기숙사비 납부 여부·납부 금액',
		'/REGI/REGI2050.ASPX',
		accounts=True,
	),
	'surveys': Report(
		'설문조사',
		'설문조사',
		'Surveys',
		'Surveys the university asks this student to answer in a given year and semester, and which are open or done. 설문조사 목록·참여 여부',
		'/CMMT/Q/CMMTQ1010.ASPX',
		access=Access.FILL,
		opens_by_sending=True,
	),
}


# Forms the agent may fill in together with the student.
FORMS = tuple(key for key, report in REPORTS.items() if report.access is Access.FILL)

_BY_ADDRESS = {report.address.lower(): key for key, report in REPORTS.items()}


def page_at(address: str) -> str | None:
	return _BY_ADDRESS.get(address.lower())


def describe(key: str) -> dict:
	report = REPORTS[key]
	return {'id': key, 'path': report.path, 'en': report.en, 'automatic': report.readable}


def guides(keys: list[str], lang: str) -> list[dict]:
	return [source.display(lang) for source in dict.fromkeys(REPORTS[key].guide for key in keys) if source]


def public_question(key: str, lang: str) -> str:
	"""Generated exclusively from a published menu label before any records are read."""
	report = REPORTS[key]
	if lang == 'ko':
		return f'부산외대 학생포털의 {report.path} 항목을 해석하는 방법과 적용 기준을 공개된 공식 안내에서 확인해 주세요. 출처와 적용 범위를 알려 주세요.'
	return f'Find official public BUFS guidance on interpreting {report.path} ({report.en}). Explain the applicable requirements, scope and limitations with sources.'
