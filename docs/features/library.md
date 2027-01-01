# Library

A student finds the university library in three places of the app. The notice panel shows the library's notices. The chat answers questions about books, services, rules, and free seats. The library card shows the student's own loans and the free study rooms after a private sign-in. The app never borrows, extends, reserves, or books anything.

## At a glance

This table is about the library card. The other two parts belong to other features, and [How it works now](#how-it-works-now) names their files.

| | |
| --- | --- |
| Purpose | Show a student their loans, reservations, and sanctions, and the study rooms that are free. |
| Entry points | `POST /api/portal` with the operations `start_library` and `library`. `app/main.py` passes them to `COMMANDS` in `app/features/library/commands.py`.<br>`/api/portal/display`, the picture of the sign-in page, served by `app/core/browser/viewer.py`.<br>`/api/portal/own-chrome`, the line to the student's own Chrome, served by `app/core/browser/own_chrome.py`. |
| Source files | `app/features/library/flow.py` holds the steps of the card.<br>`app/features/library/bridge.py` is the server's side of the container, and of the student's own Chrome.<br>`app/features/library/demo.py` is a fictional student.<br>`app/features/library/container/window.py` and `app/features/library/container/policy.json` show the sign-in page and decide which requests may leave it.<br>`app/features/library/container/site.py` holds the fixed list of addresses and turns the library's replies into plain facts.<br>`app/features/library/container/shapes.py` holds the only facts that can leave the container.<br>`app/features/library/container/worker.py` takes the commands of the server. |
| Frontend files | `app/frontend/features/library/my-library.js` and `app/frontend/features/library/my-library.css`.<br>`app/frontend/components/sign_in/private-card.js` runs the steps that this card shares with the e-Class card. |
| Dependencies | `app/core/sessions/` and `app/core/browser/`.<br>`library.bufs.ac.kr` and Docker. The card itself never asks Gemini. |
| Configuration | `--portal-demo`, `--sample-records` or `BUFS_PORTAL_DEMO=1` uses the fictional student. `--own-chrome` reads [through the student's own Chrome](../architecture/private-browser.md#with-the-students-own-chrome).<br>The image name in `app/features/library/bridge.py`, and the image itself in `infrastructure/docker/library/Dockerfile`.<br>The limits of a session in `app/core/sessions/connections.py`. |
| Tests | `tests/features/library/`. Only `test_my_library_window.py` there needs Chrome.<br>`tests/e2e/library/test_library_ui.py` needs Chrome.<br>`tests/integration/test_my_library_container.py` needs Chrome and Docker.<br>Every student, book, and booking in the tests is fictional. |
| Extension points | For another list, add its address to `ADDRESSES`, its name to `SHELF` and its reader to `ROWS` in `app/features/library/container/site.py`, and its shape in `app/features/library/container/shapes.py`. Then add a made-up answer in `app/features/library/demo.py` and draw it in `app/frontend/features/library/my-library.js`. After that, [raise the tag of the image](../how-to/change-a-container.md).<br>For another public page, add a row to `READERS` in `app/tools/public_sites/library.py`.<br>For another university site, [add a sign-in card](../how-to/add-a-sign-in-card.md). This card is the smallest example. |

## How it works now

The [permission card](../how-to/change-the-permission-card.md) lists what the assistant can read about loans and study rooms. The library card sends none of that to the AI. **Deny** closes the card without opening the library.

| Part | What the student gets | Where the code is |
| --- | --- | --- |
| Notices | Up to five library notices on the notice panel, with the closing hour and later dates | `Pyxis` in `app/features/notices/_sources.py`. See [Notices](notices.md). |
| Public questions | An answer about books, online services, rules, or free seats, with links | `app/tools/public_sites/library.py`, used by [the research](research.md) as the source `중앙도서관` |
| Loans | The first tab of the library card. [`@도서관`](chat.md#sites-and-notices) opens it at once. | `app/features/library/` |
| Study rooms | The second tab of the library card. `@스터디룸` opens it at once. | `app/features/library/` |

**Which part answers.** Gemini decides by meaning. Whether a copy of a book is available is public. A student's own loans, and which study rooms are free, need a sign-in. The library shows free rooms only to signed-in visitors. The chat then offers the library card, and the card opens on the tab that fits.

**The card.** The student agrees and signs in on the real library page, which a browser in a container shows as a picture. The browser closes as soon as the sign-in is confirmed. From then on the app sends only GET requests to the eight addresses in `ADDRESSES`. Code writes the card from the replies. Each loan and each room links to the library's own page, where the student signs in again and presses the button.

**When something could not be read.** The card says so. It shows an empty list only when the library's own count agrees that the list is empty. If the library does not answer a refresh, the earlier list stays with its time.

**When the sign-in does not finish.** The library can ask for one more step after the password, such as a privacy agreement. The card then asks the student to do it once on the library's own site.

Three rules hold in every part. The AI chooses by meaning, so there is no keyword list. The student presses the last button. An answer the app could not read is reported as unread, never as "nothing found".

## How it was built

The four parts below were built one after another, from 2026-12-23 to 2026-12-24. A part started when the one before it had passed its evaluation. Each part records its goal, the decisions, the evaluation, and the result of that day. The facts about the site come from [a study of the library's site](../research/library-student-services.md).

## Part 1. Library notices in the 공지 panel

**Goal.** A student sees the library notices that matter, with the right closing hour and any later date they must keep, in their own language.

**What was there.** Before this part, `app/features/notices/` read seven boards of www.bufs.ac.kr. It let Gemini judge each new post from its text and pictures, and showed the best 10. A site is one reader class and one line in `BOARDS`.

**Decisions.**

- **One reader, `Pyxis`, in `app/features/notices/_sources.py`.** The list is `GET /pyxis-api/1/bulletin-boards/23/bulletins?offset=&max=20`. The post is `GET /pyxis-api/1/bulletins/<id>`. Students read it at `/library-guide/bulletins/notice/<id>`.
- **What the site answers was measured on 2026-12-23.** Every answer is HTTP 200, and `success` and `code` tell them apart. A list past its end is an empty list. A removed post is `error.idNotFound`. A hidden post is `warning.bulletin.privateBulletin`. Other failures, `error.authentication.needLogin` among them, are unreadable, not gone.
- **The post address also opens other boards, students' Q&A included.** A post written by a student has a `patron`. The reader answers GONE for it, so no student's question can enter the app through a made-up key. Names of writers and comments never leave the reader.
- **The library gets its own places on the panel.** The panel is a top 10 for the whole university, and a draw for 13 study rooms would never enter it. Each site has its own number of shown and kept notices: 10 and 15 for www, 5 and 8 for the library. They stand in `PLACES` in `app/features/notices/_state.py`. Gemini still ranks everything in one call.
- **A verdict may carry an hour and later dates.** `Digest` gains `closes_at` ("10:00") and `next_steps` (what someone who applied must still do, by when). The January 2027 carrel notice needs both: applications close on 28 December at 10:00, and a winner who has not registered by 30 December at 13:00 cannot apply for six months. All boards gain from it. Verdicts already stored have neither and read as before.
- **The server still closes a notice at the end of its day.** The page knows the hour and shows the notice as closed from then on.
- **A later date does not keep a closed notice on the panel.** After the deadline it stays in the student's saved list, the 곧 마감 strip and the calendar. Someone who applied but did not save it no longer sees it on the panel.

**Evaluation.** The reader is run against the real board, free of charge: every post of the last 30 days opens, and its pictures arrive. The tests of the notice service and the page pass once. The verdicts of the real Gemini on five library notices are compared with dates read by eye from the pictures. That last check is paid and waits for the owner's yes.

**Result, 2026-12-23.** On the real board, all 18 posts of the last 30 days opened, and all their pictures arrived within the size limits. A second pass found nothing new to do. A student's post asked for by key was refused. Tests passed: 81 for the service, 30 for the page after the last change. The paid check has not run.

## Part 2. Books, services and rules in the chat

**Goal.** "Is there a TOPIK book I can borrow today?" gets titles that fit, each with its floor, shelf number and loan state, a link to its page, and the time of the check. The same goes for online courses, library rules, free seats and a book the library does not own.

**What was there.** The team's agents have no tools to call. They choose searches and numbered links by meaning, and code opens them. A quote counts only if it stands in the text that was read. A library page is a script that shows nothing to the page reader, so before this part a reader was paid for "Please enable JavaScript".

**Decisions.**

- **The library is one more search source and a set of pages that can be opened.** Nothing looks at the student's words. `SearchOrder.source` gains `중앙도서관`, described by what it holds. `sources.Library.open` asks one module, `app/tools/public_sites/library.py`, before it reads a library address as a web page.
- **That module is one table.** Each row pairs the shape of a public page address with the function that reads the JSON behind it: catalogue results, one book, online services by type, a guide page, FAQ, notices, one notice, course reserves, new and popular books, free seats. An address with no row is read as before.
- **One Part per book.** A quote that joins the title of one book with the state of another then fails the check. Each Part carries the book's own link and the time of the check in Korea.
- **The loan state comes from `circulationState`.** A due date in the past reads as late, with no reliable return date. Closed-stack copies (보존서고) read "ask at the 2F desk", as the FAQ says. A copy on the 희망도서선반 reads as held for the person who asked for it, "ask the desk".
- **Nothing found is a fact with its own sentence, and an error is an error.** The site answers "no record" to a wrong parameter too, so the module sends only parameters it has tested. An inexact match says so and hides its total.
- **A book that is missing leads to the library's own request form.** A catalogue page adds one Part with the 희망도서 form, already filled in with the title that was searched. The student signs in and presses 신청 in their own browser. The filled form surviving the sign-in was tested on 2026-12-23.
- **A service whose description mentions a password is shown by name only.** One description exposes a shared login. Four of the 59 services fall under this today. The check sits where the answer is parsed, so no such text gets further.
- **Chrome stays away from the library.** The browser agent would see the exposed login on the services page, so the library and the repository are closed to it. Only the research team searches the library.
- **One book that fails does not cost the others.** Its state and call number still come from the search result, and the entry says that the room is unknown.
- **Never opened by the app.** `/er-sso`, `/proxy-link`, `/sso`, `/login`, anything under `/mylibrary` except its public 희망도서 guide, and `pufs.dcollection.net`, whose robots.txt forbids programs. Students' Q&A posts, reviews and writers' names are not read.

**Evaluation.** Replays of the team with scripted answers prove the path and the citations at no cost. A live comparison takes ten questions, reads the pages through the module and compares titles, floors, numbers and states with the library's own pages in a browser. Whether the real Gemini turns to the library by itself needs a few paid questions and the owner's yes.

**Result, 2026-12-24.** Installed. Ten searches ran through the app's own page opener in about a second each, Vietnamese and English ones among them. Three were compared with the library's own pages in a browser: totals 3 of 3, titles 24 of 24, copies 7 of 7 with state, floor and shelf number. One question ran through the whole team with a scripted AI and the real library, and its book link was right. 403 tests passed. The paid questions have not run.

**The library limits requests.** A burst of comparison runs from one computer was answered with HTTP 429 for more than nine and less than 40 minutes. All students share the server's address, so the reader is frugal. A search costs 12 requests: two for the lists and one each for the first ten books. The other ten show state and shelf number without the room. A page read within the last five minutes is shown again with its time. A refusal is reported as unread. Before many students use the app, ask 학술정보팀 to allow the server's address.

## Part 3. Loans, reservations and sanctions after a private sign-in

**Goal.** A student sees what they borrowed, when each book is due, what they reserved and whether they may borrow at all, and reaches the button for an extension in one step. A late book stops borrowing for as many days as it was late, times the number of late books.

**What was there.** The app had two private sign-ins before this part, for the student portal and for e-Class. The library is the third. All of them show the real sign-in page as a picture from a throwaway container, so the password never enters our page or the AI. After an e-Class sign-in the browser closes and only a fixed list of read addresses is left (`ADDRESSES` in `app/features/eclass/container/site.py`). The portal keeps its browser open, fills in forms, and stops every change until the student presses the last button.

**Decisions.**

- **Built like e-Class, not like the portal.** The browser closes right after the sign-in. From then on the app can only read a fixed list: `charges`, `holds`, `blocks`, and `my-activity-count` as a cross-check. Part 4 added the addresses of the study rooms, `room-charges` among them. No code in the app knows an address that changes something.
- **The guard is stricter than e-Class's.** e-Class signs in on a host of its own, so its guard lets every request to that host through. The library signs in and changes loans on the same host. During the sign-in the library's guard lets reads through and one POST, `/pyxis-api/api/login`. The survey signed in under the same limit. `/er-sso`, `/proxy-link`, `/proxy-redirect`, `/sso`, and single personal notices are blocked for reads too, and so is any address with `_method`, the site's way to send a change under another name.
- **The sign-in is recognised by its cookie, and the picture is cut when the page leaves `/login`.** The host never changes, so it cannot be the sign. The cookie holds the student's name and number, so it is read only inside the container and never leaves it.
- **Nothing goes to Gemini after the sign-in.** Dates and titles need no AI. Code writes the card.
- **Gemini still decides that the library is meant.** The intake already chooses between the portal and e-Class by meaning. The library is a third value there.
- **An unknown shape is "could not read", never "no loans".** The survey account had no loan, so no real row has been seen. The field names come from the site's own program. The library also answers "no record" to a wrong address. The count from `my-activity-count` must agree with the number of rows, or the card says that the list may be incomplete.
- **Extending and reserving happen on the library's page, in the student's own browser.** Each loan links to it and says what the button does: one extension per book, counted from the day it is pressed, so pressing early wastes days. "다시 확인" then reads the new date. The cost is a second sign-in there. Showing the button inside the private window is possible later, and is worth it only if that second sign-in turns out to bother students, because it would mean code that can change a loan.
- **Code shared, not copied a third time.** What the e-Class card and the library card have in common moves into one base, on the server and on the page.

**Evaluation.** A practice library, served locally, plays the sign-in and answers with invented loans, a late book, a sanction, an empty account, an unknown shape and a count that disagrees. Every address that the study found to change something is thrown at the guard and must be stopped. The container is tried with its real image, because two earlier mistakes showed only there. The real sign-in page is opened in it without signing in. A real sign-in is done by a student in the finished card.

**Result, 2026-12-24.** Installed. It is now `app/features/library/` and `app/frontend/features/library/my-library.js`. The base class that e-Class and the library share is `app/core/sessions/visit.py`, and on the page it is `app/frontend/components/sign_in/private-card.js`. 48 addresses that change something were tried in ten forms each, with 21 risky reads and nine near copies of the sign-in address, and none reached the practice library. In the real container, without a network, the sign-in was typed through the picture, the picture was gone before the page drew the student's name, and no password, name or loan title was left on disk. The library's real sign-in page opened in the container in 3.9 seconds, and nobody signed in.

**Open.** No real student has signed in through it yet. The guard is asked about every request, but not again when the library itself answers a read with a redirect. e-Class's guard works the same way. Borrowed appendix items (`supplement-charges`) are a list of their own that the card does not read.

## Part 4. Study rooms

**Goal.** A student who needs a room for four people tomorrow afternoon sees which rooms are free and when, and lands on the booking form of the right room and day.

**What was there.** 15 study rooms, today and the next seven days, one to three hours at a time. The free times need a sign-in. The booking form asks for the time, the purpose, and each companion's exact name and student number. It sends at once when 신청 is pressed, and a missed booking counts as a no-show.

**Decisions.**

- **A second tab of the library card, with more reads.** The rooms of one day come from `rooms?roomTypeId=1&hopeDate=`. Three more addresses give the days that can be booked, the student's own bookings, and their no-shows. The guard of Part 3 stays as it is.
- **The student narrows by day, number of people and length. Code lists the free rooms.** Free times are arithmetic, not a matter for an AI.
- **The link opens the form of that room and day in the student's own browser.** The student chooses the time, types the companions' details and presses 신청 there. Companions' names and numbers never enter the app.
- **The card says what the form will ask for and what a no-show costs**, with the student's own no-show count when the library gives one.

**Evaluation.** The free times computed from recorded answers are compared with a count by hand, including a day that has partly passed, a room that is closed and times after midnight. A test walks through every request the app can make for the library and shows that none of them can book.

**Result, 2026-12-24.** Installed as the second tab of the library card. The chat offers it as `study_rooms`, and the card then opens on that tab. A free time is a run of ten-minute slots whose `class` is empty and whose `selectable` is true, the same test the library's own form uses. The shape of the room list, the date list and the no-show count matches what was recorded from the real library on 2026-12-23. The booking link keeps the room and the day through the library's sign-in, checked signed out. The app sends only GET requests from a fixed table, and only a day the library has just offered is put into one.

**Open.** No real student has opened the tab yet. The format of the student's own bookings comes from the site's program alone. A booking in another format is listed without its time. After midnight, the hours that still belong to the previous day's booking day are not shown.
