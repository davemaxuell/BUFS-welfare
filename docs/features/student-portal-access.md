# Student portal · Which menus the agent may use

This page records what the project owner decided for every menu of the portal, and how help with forms follows from it. It belongs to the [student portal](student-portal.md) card.

The decisions were made menu by menu with the project owner while signed in to the [portal](https://m.bufs.ac.kr/Default.aspx), starting 22 Dec 2026. The signed-in menu lists 78 pages. The settings for 77 of them are in `app/features/student_portal/container/catalog.py`. The last one, 서식자료, is a public board that the web search reads.

Access is one setting per page. It limits where the agent can go. Gemini still chooses the page by meaning, with no keywords or per-question rules.

To change a setting, change the catalog, write the decision here, and [raise the tag of the image](../how-to/change-a-container.md).

| Access | The agent may |
| --- | --- |
| Open | Open the page, read it and explain it. |
| Open in part | Do the same for the named sections or columns only. |
| Fill in | For a plain question, open the page, explain it and say whether applications are open. When the student asks for help with the form, also fill it in with their own answers. The student checks the real page and sends it. |
| Closed | Open the page for the student alone. The agent never reads it. |

Today 47 pages are Open, 2 are Open in part, 26 are Fill in, and 2 are Closed. The catalog has no value of its own for "Open in part". Such a page is `OPEN` with a list of `tabs` or `columns`.

**Every application page is a Fill in page since 23 Dec 2026.** The project owner asked for an agent that is as active as possible without crossing the lines below. Until then most of these pages could only be explained.

**Final step · decided:** the student always reviews the form and presses the final 신청 or 저장. The form opens for that in a browser window of its own, in front of the chat. Bank account and family details are typed by the student on the BUFS page and never reach Gemini.

**Any page can be opened for the student alone**, also a closed one. See [A page for the student alone](#a-page-for-the-student-alone).

## 학적 · decided

| Page | Access | Seen on 22 Dec 2026 |
| --- | --- | --- |
| 통합학적부 | Open in part | 12 tabs. Academic sections only. Never 주소, 연락처, 계좌 or 징계. |
| 개인정보 변경 | Closed | Edit form with bank account and guardian details. The student can change them in the window that the app opens. |
| 학적변동 안내 | Open | General rules, no personal data. |
| 온라인 휴·복학 신청 | Fill in | Two links, 휴학신청 and 복학신청. Both outside the application period. |
| 전부(과) 신청 | Fill in | Outside the application period. |
| 희망전공 신청 | Fill in | Outside the application period. |
| 전공관리 | Fill in | Outside the period. |

## 장학 / 복지 · decided, everything allowed

| Page | Access | Seen on 22 Dec 2026 |
| --- | --- | --- |
| 장학금 안내 | Open | Eligibility, amounts and grade conditions for campus and national scholarships. |
| 근로(국가근로) 신청/조회 | Fill in | Form with 신규 and 신청, plus the application list. |
| 근로(인턴십) 신청/조회 | Fill in | Form fields include a bank account. No submit button visible. |
| 근로(대청교) 신청/조회 | Fill in | Form fields for the host organisation. No submit button visible. |
| 교내장학 신청/조회 | Fill in | 2027-1 form with 신규 and 신청. Asks for a bank account and family details. |
| 교외장학 신청/조회 | Fill in | Outside the application period. |
| 근로결과등록 | Fill in | Work log with date, periods and description, saved with 저장. Has approval columns. |
| 사물함추첨신청 | Fill in | Rules, an agreement box and 확인. |
| 행사참여(공무결석) 확인서 출력 | Open | List of events with a print column. |
| 장학금지급확인서 | Open | Printed list of awards by year and term, read in full by the app. |
| 장학금비수혜증명서 출력 | Open | Year, term and 조회, then the same viewer. Contents not seen. |

## 교육과정 · decided

| Page | Access | Seen on 22 Dec 2026 |
| --- | --- | --- |
| 연도별 교육과정 안내 | Open | 10 tabs by entry year. The years 2013 to 2024 are PDF files of up to 266 pages, and the agent reads and searches them. |
| 자유학기제 안내 | Open | 4 tabs, one per programme type. |
| 개설교과목 조회 | Open | Filters for year, term, college and department, then 조회. The unfiltered list is very long. |
| 과목별 동일대체과목 조회 | Open | Search box for a course name, then 조회. |
| 개인별 동일대체과목 조회 | Open | Personal course list. Each of the 55 rows has a 자세히 button. |

## 제 2전공 · decided

| Page | Access | Seen on 22 Dec 2026 |
| --- | --- | --- |
| 복수전공 안내 | Open | Credits and degree by entry year. |
| 부전공 안내 | Open | Credits by entry year. |
| 학생설계융합전공 안내 | Open | 3 tabs. |
| 마이크로전공 안내 | Open | 3 tabs, with 보기 links and 선택 buttons by college inside. |
| 학생설계융합전공 조회 | Open | Five subject filters, then 조회. |
| 제 2전공 신청 | Fill in | Outside the application period. A portal notice gives 11 to 22 Jan 2027 for entry years up to 2023. |

## 수업 · confirmed 22 Dec 2026

| Page | Access | Seen on 22 Dec 2026 |
| --- | --- | --- |
| 개인시간표 조회, 시험강의실 조회, 개인별 수강신청 조회 | Open | Already in the app. |
| 수업계획서 / 수업평가 결과 조회 | Open | About 1,560 classes per term. The name search accepts part of a name. There is no professor filter. 보기 opens the syllabus in a window of its own, 6 to 8 printed sheets. |
| 수업시간표 안내 | Open | Filters by year, term, college and department. |
| 수강신청 안내 | Open | Public. Registration days by year, 장바구니, credit limits by entry year, retake and cancellation rules. |
| 폐강과목 조회 | Open | Cancelled sections with professor, time, room and credits. |
| 전자출결 안내 | Open | Public. App setup, mostly as pictures the agent cannot read. Lateness and absence rules are text. |
| 수업평가 우수강좌 | Open | The university's own list, with professor, section and class size. Reported as listed, never ranked. |
| 공인결석계 신청 | Fill in | Contents not seen yet. The student fills in and submits the request. A reason can be about health or family, so it is left out unless asked. |

### Finding a class from a vague question

1. Class questions go to the portal, because only the portal lists classes and syllabuses. Gemini decides by meaning whether a question is about a class.
2. Gemini searches the list. **Find** looks through every part of a long page, like Ctrl+F. Gemini chooses the words, so it can try 마이클 when the student wrote Michael.
3. One clear match opens straight away. If several fit, the student sees them as choices, taps one or answers in their own words. With too many matches, Gemini asks for a detail first. It asks at most three times per question.
4. Gemini opens 보기 and answers the original question. The answer names the class and the term.

Every choice is a row of the real list. A short name that contains anything else is replaced by the full row. Before one of several similar rows is opened, a second Gemini check asks whether the student really means that row. Details of two classes are kept apart by class, year and semester.

The syllabus window is the only extra window the agent may open, only from this page, and only for reading. Staff type their contacts there by hand, so this window has stricter hiding than other pages: everything beside 연락처 and E-mail, and anything elsewhere that looks like a phone number, extension, email or messenger name. A number written out in words can still pass. A blank cell leaves no trace in a printed table, so each figure is named after the heading above it.

## 성적 · decided 23 Dec 2026

| Page | Access | Seen |
| --- | --- | --- |
| 개인성적, 중간고사, 기말/계절, 이수구분별 성적 | Open | Already in the app. |
| 성적처리기준 | Open | Public. Grade scale, GPA and percentage table, 학사경고. The attendance table is a PDF, which the agent reads. |
| 성적표 출력 | Open | Contents not seen yet. |
| 이수구분변경 신청/조회 | Fill in | Contents not seen yet. |
| 성적포기신청 | Fill in | Contents not seen yet. A public notice limits it to 6 credits a term and 24 in all. |
| 성적선택제 신청 | Fill in | Contents not seen yet. |
| 수업평가 입력 | Fill in | Contents not seen yet. |

### Filling in a form together

1. The student asks for help with a form, or presses **신청서 함께 작성하기** below an answer about how to apply. Gemini decides by meaning whether a question is about something one of these forms is for. Asking how it works, or whether it is done, stays a plain lookup that touches nothing.
2. The agent opens the form and asks for the missing answers. The chat shows each question and its options as the page words them, with the conditions and the deadline that matter to this student. The student answers in their own words.
3. A second Gemini check decides for every entry whether the student really said it. Anything else stays empty. Agreements, files, contact, bank and family details are left to the student.
4. A window with the real BUFS page opens by itself, large on a computer and over the whole screen on a phone. Everything is filled in, and a list beside the page says what the agent entered. The student checks it, adds what only they may enter and presses the final button there. Changes can be asked for in the chat.
5. With **결과 확인하기** the student gives the page back, and the agent reads what it says now. It never claims that a form was saved when the page does not show it.

The app knows for certain when nothing at all has left the page during the student's turn. If the student asks for the result then, the form comes back once with the note that nothing was sent yet. If they ask again, the agent looks at the page and says what is missing. Once something has left the page, the app no longer says that nothing was sent, not even after a change to the form or at the end.

A session ends after 15 minutes without use and after one hour in all. The window says so five minutes before, and so does the chat while the student is writing an answer there. Working on the page counts as use. If the session ends anyway, text that the student had not sent yet comes back in the message field. It goes nowhere until they send it.

The student can ask something else at any point. A general question is answered beside the form, and the form stays as it is. For anything that needs the portal, the app first says that the form has to be closed and what is lost. What the student said in the chat is kept, and a button leads back to the form later. That form then starts empty and is filled in again.

**The places a form can have.** The agent fills in text, dates and times, numbers, dropdowns, radio buttons, tick boxes, and the drawn versions of these that many pages use, such as a calendar or a list made of links. It reads what stands in a place afterwards. A place that did not take the answer is put back and named to the student. In a frame inside a form the agent never presses a button.

Each place gets its name from the words around it. When several tick boxes share one line and the page does not say which words belong to which box, the agent gets the whole line with the box marked as [이 칸], such as 등록금 [이 칸] 생활비 □ (택1). Gemini reads the line and decides.

Once an answer is in a form, or the student has had it, the agent cannot use any button or link of that page, whatever it is called. It can only load the page afresh, which empties the form. The portal accepts a save only while the student has the page, and a confirmation question the agent meets is always answered no.

Choosing or typing never sends anything on these pages. If a page tries to send itself when a place is filled in, that place is put back and left to the student. If a page tries it a few seconds later, the student gets an empty form instead, with a note on what to enter.

**While any place to fill in is open, a button that the agent presses can only load a list.** Gemini says whether the button is a lookup such as 조회. Every other button sends nothing, whatever it is called and however the page would send it. One gate covers the page itself, its tabs and every window it opens. If the page could not be loaded afresh without losing something, such a button is not even pressed, so that it still works for the student. This also counts places that are not shown at the moment, such as an earlier step. When such a button is needed first, for example 신규 for a new form, the agent hands the page over, asks the student to press it, and carries on afterwards.

수업평가 입력 and 설문조사 are the exception, because their list may open a form with a button that sends the page. There one press may open a form. After that, or as soon as something other than a dropdown can be filled in, nothing but a lookup is sent. While a rating or a comment box is open, not even a lookup is.

After the student's turn, the page they reached is read as it stands. It is never loaded again, so nothing is sent twice. Another portal page that is drawn inside the form is taken out first, because it has an access setting of its own.

The app itself never makes a page send anything. Before the student gets the page, the agent leaves the place it typed in last, while the gate is still closed. When the app closes a page, a frame or a window, it first empties it, so that a page that saves on its way out saves nothing.

The list of what was filled in comes from the page at the moment the student gets it. It shows only what the agent entered and what is still there. Text that the student types or changes on the page is never read, also in windows, frames and editors that the form opens. The isolated browser remembers it and hides it wherever the portal shows it later, such as the name on a bank account in the list after saving. Numbers and dates are recognised in other ways of writing them, also a date typed in three separate places. A name in another order is not, and neither is a number written with dots between its groups. Words that the page already showed stay readable, and so do terms, credits and other short numbers with their unit. An ordinary word or a date that the student typed can therefore be hidden later in the same session. A choice from a list, such as the name of the bank, can still be seen.

Tick boxes are read only while the agent helps with a form. Radio buttons are also read on Open pages, where they work as a filter, such as the choice of dormitory on a bill. An unlisted page that opens from one of these forms follows the same rules as the form.

**Files.** The agent only names the place for a file. When the student presses the file button of the page in the window, their own device asks which file to use. It goes through the app's server into the isolated browser and from there only into the BUFS page. Gemini never gets the file, its name, or its content, and nothing of it is kept. One press of a file button takes up to 10 files with 50 MB together. All files on one opened page may take 100 MB.

**A plain question on a form page.** The agent may set the year or another filter there and press the lookup button, for example to see whether a request was approved. The page is opened behind the same gate for that, so nothing but a lookup is ever sent.

Known limit: Gemini alone decides whether a button is a lookup. If it took a save button for one, and the page asked no confirmation question, a form made only of dropdowns or tick boxes could be sent as it was loaded.

Known limit: a page can open an empty window, write a form into it and send that form at once. Such a form can leave before the gate covers the new window. `test_nothing_leaves_while_the_agent_fills_in` in `tests/features/student_portal/test_portal_network.py` tries this way. On 29 December 2026 it failed in 33 of 56 runs under heavy load, and also in 3 of 12 runs on a computer in ordinary use. Whether a page of the real portal does this is not known.

**In the student's own Chrome.** With `--own-chrome` the page is in the lent window, and the list of what was filled in stands in the chat. The rules above hold there too. While the student has the page, everything works as in any other window of Chrome. They pick files from their own computer without our limits, the page may print, and windows of other companies open. While the agent has it, Chrome itself blocks a form that the page writes into a new window.

### A page for the student alone

The student can ask for any page, for example 개인정보 변경 to correct an address, or press **학생포털 화면으로 보기** below an answer. The page opens in the same window. From then on neither the agent nor Gemini sees it. The app only learns that the student is done.

- Whatever the student saves or applies for there really happens. The window says so.
- Lines of a closed page are never asked for in the chat either.
- Windows that the page opens itself appear inside the same picture, with a way back. Windows of other companies stay blocked: address search, identity check and payment. Such a step needs the BUFS portal in the student's own browser. With `--own-chrome` they work.

### What can I apply for now?

For such a question the agent opens the application pages one by one, only reads them, and lists which are open, with the deadline as the page words it. Nothing is entered. The student picks one, and the agent fills it in with them. Looking at all of them takes a few minutes.

### Taking a document home

When a lookup ends on a printed document, such as 등록금납부확인서, a button below the answer makes a PDF of it. The document goes from the isolated browser straight to the student's own browser. Gemini gets the lines with the student's name hidden, never the file. The student's own print button on the page does the same in the window.

## 등록 · decided 23 Dec 2026

| Page | Access | Seen |
| --- | --- | --- |
| 등록금 납부 안내 | Open | Public. 6 tabs: payment periods, instalments, 9th semester and later, 0원 students, tuition by major group, refund after the 2026 cut. |
| 등록금 반환 기준 | Open | Public. Share returned after 자퇴, by day of the semester, and for students on leave. |
| 분할납부 신청 | Fill in | Closed on 22 Dec 2026, so the form was not seen. |
| 등록금고지서 출력 | Fill in | "Not eligible" on 22 Dec 2026. The payment guide says that a student with a 0원 bill ticks 자동등록 and presses 등록신청 here. |
| 분납고지서 출력 | Open | "Not eligible" on 22 Dec 2026. |
| 등록금납부확인서 출력, Korean and English | Open | Year and term, then 조회 and a printed document. Contents not seen. |
| 교육비납입증명서 출력 | Open | Year, then 조회 and a printed document. Contents not seen. |
| 기숙사납부고지서 출력, 기숙사납부영수증 출력 | Open | A choice of three dormitories, then 조회. "Not eligible" for 학생기숙사. |

- **Registering with a 0원 bill and asking for instalments are confirmed by the student.** The agent can prepare the page and says what follows from it. Both commit them to something. The guide says that missing the first payment cancels the instalment plan, and that 휴학 is not possible until everything is paid.
- **The account to pay into never reaches Gemini.** On the bill pages every long number is hidden, also when it is written with spaces or dots. Dates and amounts stay. The student sees the account on the BUFS page.
- **Payment dates belong to one semester** and mostly have no year. The agent compares them with today and says when they are over.
- **"Not eligible" is not "paid".** The agent only reports what the page says.

## 졸업 · decided 23 Dec 2026

| Page | Access | Seen on 22 Dec 2026 |
| --- | --- | --- |
| 학업성적사정표, 졸업사정결과표, 졸업시험 결과조회, 졸업사정기준 면제현황 조회 | Open | Already in the app. |
| 졸업 안내 | Open | Public. 3 tabs: graduating early, postponing the degree, credits per year by entry year. |
| 조기졸업 신청/조회 | Fill in | Outside the application period. |
| 학사학위취득유예 신청 | Fill in | One message for two reasons: fewer than 7 semesters, or outside the period. |
| 취업커뮤니티면제 신청 | Fill in | The form was open: year, semester, exchange dates and institution, semesters to be excused, reason. Below it is the list of requests with 승인구분 and 반려사유. No button was visible. |
| 마이크로전공 이수증 발급 | Open | Table of micro majors with 이수총학점 and a print column. It was empty, so the print button was not seen. |

- **The student decides and sends.** 졸업 안내 says that a request to postpone the degree cannot be cancelled, and that leave is not possible during it. The agent points to these rules when a student plans to apply.
- **General rules are not a verdict.** Whether this student can graduate comes from 졸업사정결과표 and 학업성적사정표 only.
- **The guide gives two credit totals.** Graduating early lists 130 credits for everyone, while the table by entry year has 120 for 2023 and later. The agent names both and advises the student to confirm.
- **The certificate is printed by the student.** If it opens in a window of its own, the agent cannot read it, because only the syllabus window is allowed.

## 교직 and 교류프로그램 · decided 23 Dec 2026

| Page | Access | Seen on 22 Dec 2026 |
| --- | --- | --- |
| 교직과정 안내 | Open | Public. 4 tabs: overview, certificate requirements, course tables, basic courses per year. The last tab only links PDF files for 2012 to 2021, which the agent reads. |
| 국내교류 프로그램 소개 | Open | Public. Conditions, documents and partner universities. |
| 해외교류 프로그램 소개 | Open | Public. 5 tabs: dual degree, exchange semesters, English semesters, short programmes, selection dates with office phone numbers. |
| 교류신청 | Fill in | Year, semester and 조회. No application on this account. |
| TOPIK장학금신청 | Fill in | Outside the application period. |
| TOPIK장학금신청확인 | Open in part | Table with year, semester, TOPIK level and date, payment status, amount and date, bank, account number, account holder and remark. No row on this account. |
| 기숙사입사지원서접수 | Fill in | Outside the application period. |
| 지원서접수내역관리 | Closed | Refund account, roommates and consent to sensitive data, with 지원서수정 and 지원취소. |

### Bank details on the TOPIK page

- **Only eight columns are read:** 년도, 학기, TOPIK등급, TOPIK취득일, 지급여부, 지급금액, 지급날짜 and 비고. Name, student number, bank, account number and account holder never leave the browser.
- **Unclear rows are left out.** If the page draws a row without column titles, the agent reads nothing from it. It then cannot answer, but it reveals nothing either.
- The older row reader does not know about columns, so it is switched off for this page.
- **Limit:** a detail that staff type into 비고 by hand can still be read. Long numbers in it are hidden.

A filled-in table has not been seen, because the account used for the review has no TOPIK scholarship. The two closed application forms should be looked at again when they open.

## Buttons inside a page

Many pages hide details behind a second level. The app's first reader offered Gemini no tabs, detail buttons or filters. On 통합학적부, 장학금 안내 and 학적변동 안내 it showed none of the 19 tabs.

Gemini now sees each page as numbered lines and numbered controls and makes one move at a time. The access setting is the only limit on what it may use.

| Inner control | Open page | Fill in page, plain question |
| --- | --- | --- |
| Tab | Agent | Agent |
| Link to a page beside this one, or to a public guide | Agent | Agent |
| Filter, 조회, detail button | Agent. Before a button or link is used, Gemini judges by meaning whether it only shows something. | Agent, behind the gate. Only a lookup gets through. |
| 신청, 저장, 취소 | Student, also while the agent helps with a form. Gemini is told never to use them, a second Gemini check stops a button that may change something, and a confirmation question is always answered no. | Student |
| Page beside this one that is not in the list | Read only | Read only |
| Link to another personal page | Needs its own approval | Needs its own approval |
| PDF, HWP, HWPX, DOCX, XLSX or PPTX file on a public guide page | Agent | Agent |
| Any other file | Named, not opened | Named, not opened |

### Files

A file opens like one more page. Gemini reads it part by part, searches all of it, or goes straight to a page number. Every page starts with the name of the file and its page, so an answer can say where it comes from. Blank table cells are written as (빈칸), so that no figure moves under another heading.

The app downloads the file itself, without the student's sign-in. So a file is read only when anyone could open it. A file on a personal page is never opened, because the app could not hide the student's name inside it. Gemini is not told the name of such a file either. No such file was seen on any of the 78 pages.

All 18 PDF files on the public guide pages were found on 23 Dec 2026: seven yearly curricula, ten lists of basic courses for teachers, and the attendance table. The reader was tried on seven of them and on the three real pages that link to them, without a sign-in and without Gemini. A long file takes 5 to 20 seconds the first time, and longer on a busy computer. After that it is ready for everyone for six hours.

### Checked on the live portal, 22 Dec 2026

No application was submitted. A local stand-in chose the moves, so no record was sent to Gemini.

| Page | Result |
| --- | --- |
| 학업성적사정표 | 조회, then both printed sheets read. The earlier reader failed here every time. |
| 통합학적부 | Only the 10 allowed tabs shown. 성적, 등록 and 장학 opened. |
| 장학금 안내 | 교내장학금 and 국가장학금 both read. |
| 개설교과목 조회 | Choosing 아시아대학 and 조회 cut the list from 28 parts to 4. |
| 온라인 휴·복학 신청 | 휴학신청 opened, the closed period read, then back. |

### Whose details are hidden

The student's own name and number are hidden by their value, everywhere, for the whole session. Phone numbers, emails and long numbers are hidden by their shape. A short list of captions covers details such as nationality and address. A detail under an unusual caption can still pass, so the access setting stays the main protection. 연락처, 주소 and 계좌 pages stay closed.

## 서식자료 and 설문조사 · decided 23 Dec 2026

| Page | Access | Seen on 22 Dec 2026 |
| --- | --- | --- |
| 서식자료 | Web search, no sign-in | A public board of application forms. Each post has instructions and files. A file starts only with a click on the post, so the student gets the link to the post. |
| 설문조사 | Fill in | Year, semester and 조회. No survey on this account. |

The public guides 등록금 납부 안내, 교직과정 안내, 해외교류 프로그램 소개, 마이크로전공 안내, 학생설계융합전공 안내, 자유학기제 안내 and 전자출결 안내 were added to the list that the web search uses, `app/research/search/university-websites.json`. So these questions need no sign-in.

Every menu has now been reviewed.

## How this is tested

The tests throw made-up pages, forms, and class lists at the rules above. No real record, form, or student is in them. `tests/features/student_portal/test_portal_form_safety.py` and `tests/features/student_portal/test_portal_network.py` check that nothing is sent without the student. They need Chrome. `tests/integration/test_portal_container.py` tries the window in the real container and needs Docker too. The [table of the feature](student-portal.md#at-a-glance) lists the rest.

## What is still missing

- Form help was built and tried on made-up pages only. No real form has been filled in yet. Most forms were closed during the review, so look at each one when it opens.
- Gemini was tried on made-up forms on 23 December 2026: a course evaluation, two leave requests, an excused absence and a closed page. After one fix, all five ended correctly, and nothing was sent before the student's own press. In a separate check of 35 button names, none of the 25 that save or send was taken for a lookup. These are few runs, so watch the first real ones.
- A page that starts sending something in the background only after the first press may be handed over empty. No such page has been seen.
- While the agent fills in a form, two unusual ways of sending are not stopped: a download link that the page presses itself, and an address with the answer in its path. No such page has been seen.
- A page that sends something by itself every few seconds counts as sent, although the student has not pressed the button. The app then only stops saying that nothing was sent.
- A long text that the student typed can stay readable where a printed document continues it on a second sheet.
- A place in the middle of a sentence gets a name that may leave out part of the sentence. The agent also sees the sentence itself.
- Six application or grade pages were never opened: 수업평가 입력, 이수구분변경, 성적표 출력, 성적포기신청, 성적선택제 and 공인결석계 신청. Their notes rest on public notices.
- The window, the files, the PDF of a document and the page for the student alone were tried on a made-up portal in the real container, on a computer and on a phone. No real form has been opened in the window yet.
- An address search, an identity check or a payment that opens a window of another company does not work inside the window. The agent cannot know this before the student presses the button.
- On a phone the round buttons for the keyboard and for pasting lie over the upper right corner of the page.
- Pages of a PDF that are only a picture cannot be read. The 2024 curriculum has 62 of them, mostly the course roadmap of each major. The agent sees that a picture is there and on which page. The courses themselves are in tables that it can read.
- A PDF table that runs over several pages is kept whole on the page where it begins. The heading says 40쪽부터 when that is certain. Otherwise the page number can be one too low. In the curricula of 2022 and 2024 that is the case for 13 of 303 tables.
- The normal chat, outside the portal, reads only about the first 60,000 characters of a long PDF.
- Gemini had not been tried on these files when this was written.
- Gemini's own choices are tested on made-up pages only, including a made-up class list. On 22 Dec 2026, 39 of 40 runs ended as they should, and no 신청, 저장 or 취소 button was pressed. Real records have not been sent to Gemini.
- General questions go to the web first, because that needs no login. When the web leaves something open and Gemini judged that a portal page could explain it, a button under the answer offers to look in the portal. A web answer that looks complete gets no such button, even if the portal says more.
- When a result is still blank, the student only sees a general message.
