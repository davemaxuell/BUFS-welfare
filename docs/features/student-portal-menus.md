# BUFS student portal · What students can look up

What the pages of the portal show, for someone who works on the [student portal](student-portal.md) card. The review of the [portal](https://m.bufs.ac.kr/Default.aspx) took place from 20 to 22 Dec 2026 and only read.

The public page has academic guidance, deadlines, and announcements. Signing in through BUFS adds personal records. The tables below cover 27 screens from the first review and a follow-up check. The app knows 77 pages today. What it may open is set page by page in the [access list](student-portal-access.md). The headings describe the fields of a page. Actual results can depend on the student, the term, and the release date.

## How the agent knows the pages

An optional [prepared menu file](../decisions/deepseek-first.md#portal-menus) can resolve an exact catalog match locally. A different title, order or path goes to the private Gemini client as before. No live menu goes to DeepSeek.

Gemini does not read this document. It chooses from the catalog in `app/features/student_portal/container/catalog.py` by meaning. The notes in `app/features/student_portal/container/handbook.py` explain the fields of a page to it. Gemini finds its own way through the tabs, filters, and buttons that it sees. The browser checks the destination and the student's permission on each step. When a page of the portal changes, correct the note in the handbook too.

| Portal area | What to use it for |
| --- | --- |
| 학적 · 교육과정 · 제 2전공 | Student status, curriculum, equivalences and other majors |
| 수업 · 성적 · 졸업 | Registration, schedule, exams, results and degree progress |
| 장학 / 복지 · 등록 | Awards, work placements and tuition guidance |
| 교직 · 교류프로그램 | Teacher training, exchange and associated student services |

## Reading a graduation audit

1. Open **졸업 → 학업성적사정표**. Keep the university's prefilled **사정기준년도** and choose **조회** once.
2. Find **부족학점** under **총계**. Compare category gaps separately. The top rows contain identity details and stay out of the evidence.
3. Follow the **single right arrow** until the final sheet. The summary repeats. Course columns continue and the final sheet shows totals. Keep 신청학점 separate from 취득학점.
4. Use **졸업사정결과표** for a formal decision when authorized. A credit shortfall alone cannot establish eligibility.

[BUFS guidance](https://www.bufs.ac.kr/bbs/board.php?bo_table=german_board&wr_id=104) explains the entry year. The [student guide, page 43](https://www.bufs.ac.kr/data/file/icfle_edu/540811764_vAXcUChJ_77f8ef6dfbabcbbfdc1cefb0ef3b29af8cd9bc33.pdf#page=43) notes that registered courses can count before grades post and that missing course classifications can affect category totals.

### Automation checks

| Checked | Scope |
| --- | --- |
| Live portal, 22 Dec 2026 | The app's reader ran 조회 and read both sheets. |
| Isolated browser with fictional data | Tested the form postback, delayed pages, repeated totals, and a missing sheet. |
| Not verified when this was written | The same steps inside the Docker browser with a real sign-in. |

## Classes and grades

| Menu | What the page showed |
| --- | --- |
| 수업 → 개인시간표 조회 | Check 학기 and use 조회. Match Time to Mon through Sat. 시간표출력 is for printing. |
| 수업 → 시험강의실 조회 | Check 학기 and 시험구분 before 조회. Match course and section to building, room, weekday and period. |
| 수업 → 개인별 수강신청 조회 | Registered courses, credit category, section, instructor, class size and retake flag. |
| 수업 → 수업계획서 / 수업평가 결과 조회 | Course search, lecture times, credits, instructor, course rating and syllabus. |
| 수업 → 수업시간표 안내 | Timetable filters by year, semester, college and department. |
| 수업 → 폐강과목 조회 | Cancelled sections with codes, instructors, times, rooms and credits. |
| 수업 → 수업평가 우수강좌 | Highly rated courses, instructor, section and enrollment. |
| 성적 → 개인성적 조회 | Use 년도 and 학기 for 신청학점, 취득학점 and 평점평균. 상세보기 identifies course details and grades. |
| 성적 → 기말/계절 성적조회 | Attendance, midterm, final, quiz, assignment, discussion, presentation, other scores and grade. Attendance here is a score component. |
| 성적 → 중간고사 성적조회 | Page opened. No results table was visible during the visit. |
| 성적 → 이수구분별 학업성적내역조회 | Courses, terms, credits and grades grouped by credit category. |

## Academic progress

| Menu | What the page showed |
| --- | --- |
| 학적 → 통합학적부 | 12 tabs covering basic records, admission, tuition, status changes, awards and discipline, enrollment, grades, scholarships, exchange, major, graduation and teacher training. |
| 교육과정 → 개설교과목 조회 | Offered courses, department, major, year level, code, section, instructor, room, time and credits. |
| 교육과정 → 과목별 동일대체과목 조회 | Search for equivalent and substitute courses by course name. |
| 교육과정 → 개인별 동일대체과목 조회 | Personal course list with separate equivalents and substitutes. |
| 제 2전공 → 학생설계융합전공 조회 | Major, module, course, year, term, credits and subject area. |
| 졸업 → 졸업시험 결과조회 | Major, previous pass status, final result and remarks. |
| 졸업 → 학업성적사정표 | 조회 opens a paged audit with category requirements, earned credits, shortfalls, course details and totals. Two sheets were observed in this session. |
| 졸업 → 졸업사정결과표 | Year, 학기 and 조회. The contents of the resulting decision were not verified. |
| 졸업 → 졸업사정기준 면제현황 조회 | Exemption category, detail and remarks. |

## Status pages that also contain forms or sensitive fields

| Menu | What the page showed |
| --- | --- |
| 장학 / 복지 → 근로(국가근로) 신청/조회 | Application result, requested and assigned placement and hours. |
| 장학 / 복지 → 근로(인턴십) 신청/조회 | Application result, assigned workplace and hours. |
| 장학 / 복지 → 근로(대청교) 신청/조회 | Application date, result and work category. |
| 장학 / 복지 → 교내장학 신청/조회 | Required documents, scholarship type, application date and payment status. |
| 장학 / 복지 → 교외장학 신청/조회 | Page opened. No results table was visible during the visit. |
| 교류프로그램 → TOPIK장학금신청확인 | TOPIK level and acquisition date, scholarship payment status, amount and date. |
| 교류프로그램 → 지원서접수내역관리 | Dormitory application, acceptance status and assigned room. |

## Checking a class time

A question such as "Where is my next class?" needs more than one page. The timetable of the selected semester has to match the student's registered section and room, and the academic calendar has to be checked for breaks. Class times and exam rooms are different things. A student can also type in the meetings without a sign-in. That is the [timetable](timetable.md).

A [comparison with a real record](student-portal-privacy.md#before-a-student-trial-with-real-records) remains open.

## Limits of this review

Nobody applied, agreed, edited, paid, or issued a document. [e-Class](eclass.md) and course registration have separate links and were outside this review.
