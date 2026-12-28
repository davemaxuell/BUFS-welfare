# Start the library helper without sign-in

Build the part that needs no sign-in first. Without signing in, a BUFS student can search 795,855 library records, see whether a book can be borrowed right now and on which floor it stands, look through 59 online services, and read the rules and notices. After signing in, the student also gets their own loans, renewals, reservations, book requests, seats and study rooms. Your app can help with almost all of this, in two different ways. It can read and explain the open part freely. For the personal part it can only prepare things, and the student presses the last button. The most urgent gap is the library's notices: **five deadlines are open now**, most dates sit inside pictures, and none of the 300 notice titles we read is written in English. The recommended order is notices and book search first, then loans and due dates, then renewing and reserving, and study rooms last. Before wide use, ask the library for permission, and tell its 학술정보팀 (academic information team) about a shared login that one of its public pages exposes.

*How sure we are.* This report uses four labels. **Tested**: we called the public address on 23 December 2026 and read the answer. **Seen**: we saw it while signed in with one undergraduate account, and submitted nothing. **Code**: we read it in the website's own program and did not try it. **Inferred**: our conclusion. No renewal, reservation, request or booking has been tried.

## Most of the library is open without sign-in, but in Korean

### Signed out: books, online services, rules and notices

One search covers printed books, e-books, journals, DVDs and theses. It works in Korean, English, Vietnamese, Chinese, Japanese, Russian, Arabic and Thai, and it forgives typing errors (tested). The misspelt "vegetarain" still put Han Kang's *The Vegetarian* on top. This suits your standard of no keyword rules. The library's own search does the matching, so the AI only chooses the words and reads the titles.

A second call shows every copy of a book: room, floor, shelf number, loan state, due date and how many people are waiting ([example](https://library.bufs.ac.kr/pyxis-api/1/biblios/1479345/items)). On the evening of 23 December 2026, **116 of 146 printed records matching 토픽 (TOPIK) could be borrowed** ([search](https://library.bufs.ac.kr/pyxis-api/1/collections/2/search?facet=false&offset=0&max=200&all=k%7Ca%7C%ED%86%A0%ED%94%BD)). There are also 744 Korean reading textbooks for foreigners on the second floor ([collections](https://library.bufs.ac.kr/pyxis-api/1/special-collections/89)) and 3,364 printed books in Vietnamese ([search](https://library.bufs.ac.kr/pyxis-api/1/collections/2/search?facet=false&max=2&offset=0&LANGUAGE=457)). 지정도서 (books set aside for courses) are listed by major only, so the app must never say "this is the book for your course" ([list](https://library.bufs.ac.kr/pyxis-api/1/special-collections/10)).

The online services include 해커스 (TOEIC, TOEFL, HSK, JLPT), 에듀윌 (civil service and job courses) and ITGO (IT certificates) ([course list](https://library.bufs.ac.kr/pyxis-api/1/er-sources?erSourceTypeId=6)). Anyone can read the list. To use a service from home, the student first signs in on the library site ([guide](https://library.bufs.ac.kr/library-services/access-guide)).

The rules are public too. An undergraduate borrows 10 books for 14 days, a graduate student 20 for 30 days ([대출반납, loans and returns](https://library.bufs.ac.kr/library-guide/circulation)). Two books that are three days late mean six days without loans, or a fee of 600 won that lifts the stop. Certificates are blocked until the books are back ([FAQ](https://library.bufs.ac.kr/pyxis-api/1/bulletins/168)).

**Language is the biggest gap.** We compared 28 guide texts on the Korean and [English](https://library.bufs.ac.kr/en/) sites. Only 3 of the 28 are in English. The menus are translated, but the rules and forms behind them are not.

### Signed in: the student's own books, requests and rooms

The [personal dashboard](https://library.bufs.ac.kr/mylibrary/dashboard) shows loans, reservations, overdue books, the seat or room in use, and the state of requests (seen). Other pages show sanctions and personal notices. From there a student can:

| Service | What it does |
|---|---|
| 연장 | Renew a loan, once per book |
| 예약 | Reserve a book when every copy is on loan |
| 희망도서 | Ask the library to buy a book |
| 스터디룸 | Book a study room for 2 to 8 people |
| 좌석 | Take a seat for the same day |
| 캐럴 | Apply for a private study room, by monthly draw, 20,000 won a month |
| 원문복사 | Order paper copies of articles from other libraries, usually for a fee |
| 상호대차 | Borrow a book from another library, for a parcel fee |

The one free book we checked had no request button. The student takes it from the shelf (seen). Book delivery on campus is only for staff and for disabled students ([guide](https://library.bufs.ac.kr/library-services/pdl-guide)).

The library's own phone app already has the entry card, book search, seats and rooms ([guide](https://library.bufs.ac.kr/library-services/mobile-guide)). There is little value in rebuilding those screens. Your app adds what that app does not offer: a question in the student's own words, an answer in their language, and the rule or deadline that goes with it.

## Public reading is tested, acting is not

| Possible help | What the student gets | Sign-in | Last button | Main risk | How sure |
|---|---|---|---|---|---|
| Library notices | Deadlines read from pictures, explained in their language | No | None in the app | A misread date, or a missed second date | Notices tested. Your app's reading of them not tried |
| Find a book | A fitting book, its floor, and whether it is free now | No | None | A technical mistake looks like "no such book" | Tested |
| Online services | The right course, e-book or database, with a link | Only to use it | Student | Trial services end. One description exposes a login | List tested. Links to the services not tested |
| Rules and hours | A plain answer with its source | No | None | Library pages disagree | Tested |
| Free seats, closed days | Free seats per reading room | No | None | The numbers may not match the real room | Address tested. Meaning unsure |
| 희망도서 request | A form with the book already filled in | Yes | Student: 신청 | It can send at once. 20 books from March to December | Filled form tested, also when the student signs in first. Sending not tried |
| Loans, due dates, sanctions | What is due, what is late, what to do | Yes | None | Reading history is private | Pages seen. A real loan row not seen |
| 연장 (renew) | Whether and when to renew | Yes | Student: 연장 | One chance per book, no undo found | Button seen. Action from code |
| 예약 (reserve) | A place in line for a borrowed book | Yes | Student: 예약 | Must be collected within 3 days | A "예" icon seen, inferred to be 예약. Action from code |
| 스터디룸 (study room) | A free room and time that fits | Yes | Student: 신청 | Other people's details, no-shows | Free times and form seen. Booking not tried |
| 원문복사, 상호대차 | Which service fits, cost and waiting time | Only to order | Student | Costs money. Forms show phone and e-mail | Rules tested. Forms from code |

Two rows need a warning.

**Free seats are weaker than they look.** The public count showed 3 seats in use out of 797 ([data](https://library.bufs.ac.kr/pyxis-api/1/seat-rooms?smufMethodCode=PC&branchId=1)). That was late on a vacation evening, so it proves little. Check it on a busy day in term before you give it a place on the screen.

**Renewal is a question of timing.** The new period counts from the day of renewal, so renewing early wastes days. Waiting has a cost too: if someone else reserves the book, renewal is refused ([rules](https://library.bufs.ac.kr/library-guide/circulation)). Explaining this choice helps more than a faster button.

## Build in four steps, with the book request early

**Step 1: library notices.** This is the smallest step with the most urgent benefit. Your notice service was designed so that a new site needs one new reader, and its AI already reads the pictures in a notice ([design of the notice service](../decisions/notice-service.md)). Four things need care.

**Two deadlines in one notice.** The design keeps one deadline per notice and closes it at midnight (inferred from the design note). The January carrel notice closes at 10:00 and has a second deadline two days later. A winner who misses the second one cannot apply again for six months. So the card must show the hour and the second date.

**Old posts.** The check ignores posts older than 30 days. The long-loan notice seems to date from 27 November 2026 or earlier (inferred from its number). If the library is added after about 27 December 2026, the check will probably skip that notice. Add it by hand once.

**A wrong heading.** The picture for the January 2027 carrels is headed "2026년 1월" (January 2026). A reader that trusts the heading would treat it as expired. This notice is a good first test for the picture reader.

**Removed posts.** We do not know yet what the library returns for a deleted notice. Check this before the reader goes live.

**Step 2: a few general reading tools for the research agents.** Five are enough: search the catalogue, read one book, list collections and online services, read a guide page or FAQ, and read seats and closed days. The AI chooses among them by meaning. It can also use the interests and languages in the student profile to suggest books. No keyword lists are needed. The app should check its own search settings, because the library answers "no record" to a wrong setting as well as to a missing book. A short search takes about 0.1 seconds and one book about 0.2 seconds (tested), so live answers are practical.

**The pre-filled 희망도서 link belongs here too, not after a private sign-in window.** The library's own form fills itself from the web address. We saw the title and author appear and nothing was sent. So the app can prepare a link, and the student signs in and presses 신청 in their own browser. The app never touches the account. The filled fields survive the sign-in too: we opened the link signed out, signed in on the library's own page, and landed on the form with the title, author and ISBN still there (tested, not submitted). Do not rush it for this year. Requests after 31 December 2026 wait for the 2027 budget ([notice](https://library.bufs.ac.kr/library-guide/bulletins/notice/5492)).

**Step 3: private sign-in for loans.** Start with reading only: loans, due dates, reservations and sanctions. Copy the e-Class design, where the browser closes after sign-in and the app reads a short list of known addresses. Then add renewing and reserving in the way the student portal forms work: the agent opens the right place, explains the result, and the student presses.

One could argue for doing this step first, because late books cost students money and block certificates. Three facts speak against it. The library already sends its own due-date notices (seen). No real loan row has been checked yet. And this step carries the most private data.

**Step 4: study rooms.** Free times for 15 rooms over 8 days are easy to read after sign-in ([page](https://library.bufs.ac.kr/library-services/room/reservation/rooms), seen). The booking is the hard part. Every booking needs at least one companion, whose name must match the university's records exactly. The form warns that using someone's details without consent can mean **at least six months without library use** (seen). The student must also confirm arrival at the library, normally in the phone app (code). So the app finds the room and time, and the student types the companions into the real form. A reminder to press 반납 (give back) at the end would help, because forgetting it is counted separately (seen).

Leave carrel applications, 원문복사 and 상호대차 at explaining for now. The carrel page stayed blank in our look, and the other two cost money.

## Lines the app must never cross

**There is no read-only sign-in.** Signing in creates one key that can do everything the student can do ([code](https://library.bufs.ac.kr/main.875fd9ece4794689.js)). "Look but do not touch" has to be enforced by your own window. It should allow a short list of reading addresses and stop everything else until the student takes over. We blocked changes this way during the signed-in look, and the main personal pages still loaded.

**Many buttons act without a second question.** The 희망도서 신청 button sends at once if the library does not own the book ([code](https://library.bufs.ac.kr/47.1ad7436ac3576b6b.js)). A study room is booked after one tick box ([code](https://library.bufs.ac.kr/252.aaeb6437f81c7095.js)). Seats and carrels have no extra question either, and renewing and reserving ask once (code). So a confirmation box is not a safety net, and the app must warn the student before the button.

**The student acts, not the app.** The app must never press the last button for 신청, 연장, 예약, 취소 or 반납. It must never confirm arrival or send a location. It must never accept a privacy agreement or change a password or personal details. It must not open a single personal notice without telling the student, because the code suggests that this marks it as read. And it must never say that something worked unless the page shows it.

**Private details stay out of the AI.** The app must never store the password. It must never give Gemini the sign-in key, name, student number, phone, e-mail, entry card code or carrel door code. It must not take companions' names or numbers in the chat. It must not look up who has borrowed a book, or use reader reviews with the writer's details attached. The library's links to outside services can carry the sign-in key. The app should give such a link to the student and not open it in the private window.

**Some public things are off limits too.** The theses site forbids reading by programs ([robots.txt](https://pufs.dcollection.net/robots.txt)). The app may find a thesis in the library catalogue and give its link, but not read that site. One FAQ explains how first passwords are made. The app must not repeat it, and should send students to 비밀번호 찾기 (password reset). It must not use the library's own access keys for outside services.

**The exposed login.** One public service description on the library site shows a shared login, visible without signing in. This report does not name the service or link to the list that contains it. The 학술정보팀 should be told directly. Until it is removed, raw service descriptions must not reach Gemini or students. A safe way is to use short descriptions that a person has checked, and to read only names, types and links live.

## Five deadlines are open now, and some pages mislead

| Deadline | What | Good to know |
|---|---|---|
| Monday 28 December 2026, 10:00 | [캐럴 for January](https://library.bufs.ac.kr/library-guide/bulletins/notice/5506) | Draw result after 13:00 the same day. Winners pay 20,000 won and register by Wednesday 30 December 2026, 13:00 |
| Thursday 31 December 2026 | [희망도서 for 2026](https://library.bufs.ac.kr/library-guide/bulletins/notice/5492) | Later requests wait for the 2027 budget |
| Thursday 31 December 2026, 18:00 | [KSDC data contest](https://library.bufs.ac.kr/library-guide/bulletins/notice/5469) | Vouchers worth 1.2 million won in total. Run by KSDC, not the library |
| Tuesday 12 January 2027, 13:00 online and 15:00 in person | [Thesis for February graduation](https://library.bufs.ac.kr/library-guide/bulletins/notice/5503) | Opens 28 December 2026. Upload first, then go to 4F (H402). Nothing is accepted later |
| Friday 15 January 2027, 16:00 | [장기대출 (long vacation loan)](https://library.bufs.ac.kr/library-guide/bulletins/notice/5471) | Books borrowed since 1 December 2026 are due after the new term starts. Books already on loan must be returned and borrowed again the next day. Expected graduates get a different date |

Of the 41 notices we opened, 37 contain pictures and only 5 are complete as text. Dates also move from year to year, so the app must never reuse last year's. The library posts about 15 notices a month ([list](https://library.bufs.ac.kr/library-guide/bulletins/notice)).

The site also contradicts itself. These cases could mislead a student:

| Topic | One place says | Another says | The app should say |
|---|---|---|---|
| Is it open? | [Regulation](https://library.bufs.ac.kr/library-guide/regulation): 09:00 to 21:00. [Closed-day data](https://library.bufs.ac.kr/pyxis-api/branches/1/close-days?year=2026&month=12): weekends closed | [Hours page](https://library.bufs.ac.kr/library-guide/time): 24 hours. [Vacation notice](https://library.bufs.ac.kr/library-guide/bulletins/notice/5490): staff on weekdays 10:00 to 16:00 until 26 February 2027 | Two answers: the building, and the staffed desk |
| 정독실 (5F study hall) | [Hours page](https://library.bufs.ac.kr/library-guide/time): 24 hours | [Vacation notice](https://library.bufs.ac.kr/library-guide/bulletins/notice/5490): closed | Closed this vacation |
| 보존서고 (closed stacks) | [Catalogue](https://library.bufs.ac.kr/pyxis-api/1/biblios/1278563/items): cannot be borrowed | [FAQ](https://library.bufs.ac.kr/pyxis-api/1/bulletins/176): ask at the 2F desk and borrow at once | Ask at the 2F desk |
| Late books | [Loan guide](https://library.bufs.ac.kr/library-guide/circulation): a loan stop only | [FAQ](https://library.bufs.ac.kr/pyxis-api/1/bulletins/168): 100 won per book per day lifts it | Both choices |
| CDs and DVDs | [Loan guide](https://library.bufs.ac.kr/library-guide/circulation): not for loan | [Regulation](https://library.bufs.ac.kr/library-guide/regulation): 5 for 7 days | Ask at the 2F desk |
| Thesis desk | [August 2026 notice](https://library.bufs.ac.kr/library-guide/bulletins/notice/5295): 3F, 509-5143 | [Newest notice](https://library.bufs.ac.kr/library-guide/bulletins/notice/5503): 4F, 509-5142 | The newest notice |
| Arrival alert for reserved books | [Loan guide](https://library.bufs.ac.kr/library-guide/circulation): switch on the alert, a text message comes | [Settings in the code](https://library.bufs.ac.kr/main.875fd9ece4794689.js): only e-mail and app push are shown | Check e-mail and app push |

One general principle covers most of these: trust the newest dated notice first, then the FAQ and guide pages, then the regulation. The AI can apply that by judgment, without a rule per topic. A due date in the past is another trap. It means the copy is late (inferred), so the app should say that there is no reliable return date.

## Permission and a few facts are still missing

**We have no permission yet.** The addresses behind these answers are internal and undocumented. They can change without notice, so the app needs an honest "I could not read the library" answer. Several hundred paced requests were answered without a block, but that is not consent. We found no published terms on automated use. If the library says no, the app can still give students links that open a ready-made search on the library's own page ([example](https://library.bufs.ac.kr/search/collections?ALL=k%7Ca%7C%ED%86%A0%ED%94%BD&PUBLISH_YEAR=2024), tested).

**The library can answer several open questions.** What do the closed days mean? Do the seat numbers reflect real use? May a student borrow a book marked 희망도서선반, which is probably held for the person who asked for it? How many missed bookings are allowed, and how long does the ban last? The public pages do not say, although a counter and its limit appear after sign-in.

**Other questions need a careful look later.** We have not seen how a real loan, reservation or sanction appears. We do not know how long the sign-in key stays valid on the library's side, or whether some students face a second identity check. We have not tested whether the outside services open from home, or how arrival at a study room is checked.

## Conclusion

The library turns out to be less a sign-in problem than a language and attention problem. Most of what students miss is already public, but it sits in pictures, in Korean, and across pages that disagree. That is the kind of work your AI, picture reader and notice panel were built for, and it carries little risk to anyone's account.

The best next move costs no code: **one message to the 학술정보팀**. It can report the exposed login, ask for permission, and ask the open questions above. Reporting the login first also shows the library that the project is careful with its systems. Steps 1 and 2 can be built and tried on a small scale while you wait for the answer.
