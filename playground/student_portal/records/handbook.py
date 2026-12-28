"""What the values on a report mean. Looked up by report ID, never by words in a question."""

from dataclasses import dataclass

from .catalog import REPORTS


@dataclass(frozen=True, slots=True)
class Entry:
	interpret: str
	# Drawn by a print viewer instead of the page itself.
	matrix: bool = False


# Cautions about what a value means. How to reach it is up to the agent, which sees the page.
BOOK = {
	'credit_audit': Entry(
		'Read the 부족학점 row under 총계 for the overall gap. Keep 졸업기준, 취득학점, 신청학점 and each major or category separate. The summary repeats on later sheets. Never sum repeated rows, assume every optional track applies, or infer untaken courses from absence. Check category gaps separately. Before grades are posted the portal may count registrations. Describe the reported gap without calling in-progress courses completed.',
		matrix=True,
	),
	'graduation_result': Entry(
		'Prefer the explicit assessment verdict. An unposted result is unknown. A missing previous exam pass may need the academic audit or exam result.',
	),
	'degree_exam': Entry(
		'Distinguish a prior pass from the final decision and an exemption. A blank is not a fail.',
	),
	'exemptions': Entry(
		'Only an explicit exemption applies. A blank list does not establish a pass or a graduation decision.',
	),
	'graduation_guide': Entry(
		'These are general rules. They do not show whether this student can graduate. Limits depend on the entry year, so match it before you state one. The credits named for early graduation and those in the table by entry year can differ. When they do, give both with the place they stand in, and advise the student to confirm with the university.',
	),
	'early_graduation': Entry(
		'A closed period says nothing about the next one, or about whether the student qualifies. Keep an application that was sent apart from one that was approved or refused.',
	),
	'degree_deferral': Entry(
		'One message can cover two reasons, too few semesters or a closed period. Give both and never pick one. Keep an application that was sent apart from one that was approved or refused. 졸업 안내 says that an application cannot be cancelled and that leave is not possible while the degree is postponed.',
	),
	'career_exemption': Entry(
		'The form at the top is empty or filled in beforehand, so it is not a request. Only a row in the list of requests is one. Keep a request that was sent apart from one that was approved or refused. An approval covers the semesters it names, not graduation. A reason can be personal, so leave it out unless the student asks for it.',
	),
	'micro_major_certificate': Entry(
		'The credits listed are those of one micro major. An empty list does not show that a micro major was never applied for or completed.',
	),
	'grades': Entry(
		'Keep semester and cumulative GPA separate. Distinguish attempted, earned and registered credits.',
	),
	'transcript': Entry(
		'Keep the results of a semester apart from the cumulative ones. A semester that is missing may not be posted yet.',
	),
	'grade_rules': Entry(
		'These are general rules. They do not show how this student stands. Several depend on the entry year or on the kind of course, so match those before you state one.',
	),
	'grading_option': Entry(
		'Keep a request that was sent apart from one that was approved or refused. A choice is about one course in one term. A closed period says nothing about the next one.',
	),
	'credit_categories': Entry(
		'These are classified course results. Missing requirements need the academic audit. Do not count a retake twice.',
	),
	'assessments': Entry(
		'Distinguish attendance points, quizzes, assignments, exam scores and the final grade. Attendance points are not absences.',
	),
	'midterm': Entry(
		'An empty or unreleased result is unknown, never zero. Keep midterm and final scores separate.',
	),
	'timetable': Entry(
		'Match day, period, course, section and room together. A weekly timetable alone cannot establish a holiday or exam room.',
	),
	'exam_room': Entry(
		'Read the exam day, period, building and room together. The normal classroom may differ.',
	),
	'syllabus': Entry(
		'The list has one row per section, so the same class can appear several times. A rating is the average that students gave. Report it as listed, treat a blank as not posted, and never rank or judge a professor. A syllabus is a plan. In its printed form a caption can stand beside the middle line of its text, so the lines just above and below a caption may both belong to it. A phone number or an email is hidden on purpose, and the student can see it by opening the syllabus in the portal.',
	),
	'class_timetable': Entry(
		'These are classes the university runs, not the student’s own schedule. Match year, term, college and department before you read a time or a room.',
	),
	'offered_courses': Entry(
		'These are the courses offered in the chosen year and term, not the student’s own. The same course can have several sections. An empty list is about the chosen filters only.',
	),
	'enrolment_guide': Entry(
		'The dates belong to one term. Compare them with today, and never carry a date over to another term. Credit limits depend on the entry year, so match it before you state one.',
	),
	'attendance_guide': Entry(
		'These are general rules about lateness, absence and the app. They do not show the student’s own attendance. Much of the setup is explained in pictures.',
	),
	'cancelled_classes': Entry(
		'A listed section was cancelled. Check year, term and section. A class that is not listed was not in this list when it was read, which does not promise that it will run.',
	),
	'top_rated_classes': Entry(
		'The university chose and published this list. Report it as listed for its term, and never rank or judge a professor yourself.',
	),
	'excused_absence': Entry(
		'Keep a request that was sent apart from one that was approved or refused. A reason can be about health or family, so leave it out unless the student asks for it.',
	),
	'category_change': Entry(
		'Keep a request that was sent apart from one that was approved or refused. The category a course has now and the one asked for are different columns.',
	),
	'grade_withdrawal': Entry(
		'This gives up a grade already received, which cannot be undone lightly. It is not the same as dropping a course that is running now.',
	),
	'course_evaluation': Entry(
		'This is about whether the student has filled in an evaluation. Never tell or judge what they or others wrote about a professor.',
	),
	'enrolment': Entry(
		'Registered credits are not earned credits. Distinguish section size from a credit value.',
	),
	'curriculum_guide': Entry(
		'Match the entry year and the department before you name a course or a number of credits. A curriculum is a plan. It does not show what runs this term or what this student has taken.',
	),
	'free_semester_guide': Entry(
		'These are general rules. Each tab is another kind of programme with its own conditions. Dates and places come from the notice of that term.',
	),
	'course_equivalents': Entry(
		'Preserve the direction of a replacement. The list is about one course, and does not show that this student completed it.',
	),
	'equivalences': Entry(
		'Preserve the direction of a replacement. An equivalence listing does not establish completion.',
	),
	'student_record': Entry(
		'Use the dated status for the requested period, not a different tab or a previous programme.',
	),
	'status_guide': Entry(
		'These are general rules. They do not show whether this student may take leave, return or withdraw. Their status now stands in 통합학적부. Several rules depend on the entry year, the number of semesters or the kind of leave, so match those first.',
	),
	'leave': Entry(
		'Leave and return are two applications, each with a period of its own. A closed period says nothing about the next one. Keep an application that was sent apart from one that was approved. The status now stands in 통합학적부. A reason can be personal, so leave it out unless the student asks for it.',
	),
	'transfer': Entry(
		'Keep an application that was sent apart from being accepted. A closed period says nothing about the next one, or about whether the student qualifies.',
	),
	'intended_major': Entry(
		'What was asked for here is not yet the student’s major, which stands in 통합학적부. A closed period says nothing about the next one.',
	),
	'major_plan': Entry(
		'Keep what the student asked for apart from what was approved and from the major they have now, which stands in 통합학적부. A closed period says nothing about the next one.',
	),
	'double_major_guide': Entry(
		'These are general rules. The credits and the degree depend on the entry year, so match it first. They do not show whether this student applied or was accepted.',
	),
	'minor_guide': Entry(
		'These are general rules. The credits depend on the entry year, so match it first. They do not show whether this student applied or was accepted.',
	),
	'designed_major_guide': Entry(
		'These are general rules. They do not show whether this student applied or was accepted.',
	),
	'micro_major_guide': Entry(
		'These are general rules. Each micro major has its own courses and credits, so keep them apart. They do not show whether this student applied or completed one.',
	),
	'designed_major_courses': Entry(
		'These are the courses of the chosen major. The list does not show that this student belongs to it or completed a course. An empty list is about the chosen filters only.',
	),
	'second_major': Entry(
		'Keep an application that was sent apart from being accepted. The second major a student has now stands in 통합학적부. A closed period says nothing about the next one, and the period can differ by entry year.',
	),
	'scholarship': Entry(
		'Distinguish documents requested, selection, payment status and payment date.',
	),
	'scholarship_guide': Entry(
		'These are general rules and amounts. They do not show whether this student meets them or was selected. Every scholarship has its own conditions, so keep them apart.',
	),
	'aid_confirmation': Entry(
		'Match the year and the semester. A scholarship that is missing may not be posted yet. Never sum repeated lines.',
	),
	'no_aid_certificate': Entry(
		'This confirms that no scholarship was received in the chosen year and semester. A message that nothing can be printed does not show by itself that one was received.',
	),
	'external_aid': Entry(
		'No visible result is not a denial. Keep university and sponsor decisions separate.',
	),
	'work_study': Entry(
		'Requested workplace, approved assignment, allocated hours and actual worked hours differ.',
	),
	'mentoring_work': Entry(
		'Requested workplace, approved assignment and actual worked hours differ. Keep an application that was sent apart from one that was approved or refused.',
	),
	'work_log': Entry(
		'Hours that were entered, hours that were approved and hours that were paid are three different things. Only the student knows when they worked.',
	),
	'locker': Entry(
		'This is a draw, so an application is not yet a locker. A closed period says nothing about the next one.',
	),
	'event_absence': Entry(
		'An event that is missing may not be registered yet. The confirmation does not show whether a class excused the absence.',
	),
	'internship': Entry(
		'Distinguish assigned hours from worked hours or pay. Do not mix with national work-study.',
	),
	'tuition_guide': Entry(
		'The dates belong to one semester and are often written without a year. Compare them with today. When they have passed, say that they were for that semester and are over, and that newer dates are not shown on this page yet. Never carry a date over to another semester. Each section is for a different group of students.',
	),
	'refund_rules': Entry(
		'The days count from the first day of the semester. A student who was enrolled and one who was on leave have different tables. State the share, not an amount of money.',
	),
	'instalment_plan': Entry(
		'Keep a request that was sent apart from one that was approved or cancelled. A closed period says nothing about the next one.',
	),
	'tuition_bill': Entry(
		'A message that no bill can be printed does not show that tuition was paid or that nothing is owed. A bill of 0 won does not show that the student is registered. The account to pay into is hidden on purpose, and the student can see it on this page of the portal.',
	),
	'instalment_bill': Entry(
		'Each instalment has its own amount and period. A message that no bill can be printed does not show that everything was paid. The account to pay into is hidden on purpose, and the student can see it on this page of the portal.',
	),
	'tuition_receipt': Entry(
		'Match the year, the semester and the round. A payment appears here from the day after it was made, so an empty confirmation does not prove that nothing was paid.',
	),
	'tuition_receipt_en': Entry(
		'Match the year and the semester. A payment appears here from the day after it was made, so an empty confirmation does not prove that nothing was paid.',
	),
	'education_costs': Entry(
		'Match the year. A total for a year is not the tuition of one semester.',
	),
	'dorm_bill': Entry(
		'Every dormitory has its own bill, so match the one that is chosen. A message that nothing can be printed is about that dormitory only, and does not show that the fee was paid. The account to pay into is hidden on purpose, and the student can see it on this page of the portal.',
	),
	'dorm_receipt': Entry(
		'Every dormitory has its own receipt, so match the one that is chosen. A message that nothing can be printed is about that dormitory only.',
	),
	'teaching_guide': Entry(
		'These are general rules. They do not show whether this student was selected or meets them. Several depend on the entry year and on the subject to be taught, so match both. When two tables give different credits for a course, give both with the place they stand in. The basic courses of each year stand in files on this page.',
	),
	'domestic_exchange_guide': Entry(
		'These are general rules. Each partner university recruits separately, so the notice of that term decides.',
	),
	'overseas_exchange_guide': Entry(
		'These are general rules. Conditions and places change every term, so the recruitment notice of that term decides. Every programme and country has its own grade and language conditions. Costs are for orientation, and a selection month is not a deadline.',
	),
	'exchange_application': Entry(
		'An empty list is about the year and semester shown. Keep an application that was sent apart from being selected.',
	),
	'topik_application': Entry(
		'A closed period says nothing about the next one, or about whether the student qualifies. Applications already sent are in TOPIK장학금신청확인.',
	),
	'surveys': Entry(
		'An empty list is about the year and semester shown. Every answer is the student’s own opinion, so never suggest one.',
	),
	'topik': Entry(
		'Only a payment status, amount or date explicitly shown is evidence of payment. A blank one is not a refusal. The bank, the account and its holder are left out on purpose, and the student can see them on this page of the portal.',
	),
	'dorm_application': Entry(
		'A closed period says nothing about the next one. Whether an application was accepted and which room was given stand in 지원서접수내역관리, which only the student opens.',
	),
}


# The totals of a printed audit, read by row and column name.
# A blank cell would otherwise shift a figure into the wrong column.
CREDIT_MATRIX = {
	'rows': ['졸업(기준)', '졸업기준', '졸업기준학점', '취득학점', '부족학점'],
	'columns': ['교양', '전공', '일반', '일반선택', '다전공', '주전공', '부전공', '복수전공', '총계'],
	'measure': '부족학점',
	'total': '총계',
}


def reading_guide(keys) -> dict[str, str]:
	return {REPORTS[key].path: BOOK[key].interpret for key in dict.fromkeys(keys) if key in BOOK}
