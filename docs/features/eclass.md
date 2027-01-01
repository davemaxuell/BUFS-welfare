# e-Class

A student signs in to [e-Class](https://eclass.bufs.ac.kr/) once, inside the chat. They see what is due, what they can still save, what they missed and what each class announced. Then they can ask about anything that e-Class holds for their classes: the course plan, a file, a board, a message, a score. The app only reads. It never does coursework, plays a video or changes anything on e-Class.

## At a glance

| | |
| --- | --- |
| Purpose | Show a student what their classes ask of them, and answer questions about those classes. |
| Entry points | `POST /api/portal` with the operations `start_eclass`, `eclass`, and `eclass_notes`. `app/main.py` passes them to `COMMANDS` in `app/features/eclass/commands.py`.<br>`/api/portal/display`, the picture of the sign-in page, served by `app/core/browser/viewer.py`.<br>`/api/portal/own-chrome`, the line to the student's own Chrome, served by `app/core/browser/own_chrome.py`. |
| Source files | On the server:<br>`app/features/eclass/flow.py` holds the steps of the card.<br>`app/features/eclass/bridge.py` is the server's side of the container, and of the student's own Chrome.<br>`app/features/eclass/board.py` sorts everything by e-Class's own dates.<br>`app/features/eclass/dates.py` reads the days, hours, and numbers in a text, and finds those in an answer that no line states.<br>`app/features/eclass/rooms.py` and `app/features/eclass/words.py` turn the facts into lines that a reply can cite, in Korean and English.<br>`app/features/eclass/papers.py` opens what a line leads to, and turns a file or a picture into lines.<br>`app/features/eclass/hiding.py` decides what Gemini never reads.<br>`app/features/eclass/assistant.py` holds the prompts and Gemini's work on notices and questions.<br>`app/features/eclass/demo.py` is a fictional student.<br>In the container:<br>`app/features/eclass/container/window.py`, `app/features/eclass/container/worker.py`, and `app/features/eclass/container/policy.json` show the sign-in page, close the browser, and then read.<br>`app/features/eclass/container/site.py` reads what the overview needs and turns e-Class's replies into plain facts.<br>`app/features/eclass/container/inside.py` reads what only a question needs.<br>`app/features/eclass/container/markup.py` turns a text on e-Class into plain words with its files.<br>`app/features/eclass/container/own.py` finds the student's name, number, and email in a text.<br>`app/features/eclass/container/shapes.py` holds the only facts that can leave the container. Both sides check them. |
| Frontend files | `app/frontend/features/eclass/eclass.js` and `app/frontend/features/eclass/eclass.css`.<br>`app/frontend/components/sign_in/private-card.js` runs the steps that this card shares with the library card. |
| Dependencies | `app/core/sessions/`, `app/core/browser/`, and `app/core/ai/private_gemini.py`.<br>`app/tools/document_lines.py` and `app/tools/document_reader/` for files and pictures, and `app/tools/public_sites/syllabus.py` for the school's course plans.<br>`eclass.bufs.ac.kr`, `canvas.bufs.ac.kr`, `commons.bufs.ac.kr`, `sugang.bufs.ac.kr`, Gemini, and Docker. |
| Configuration | `GOOGLE_API_KEY`, or `GEMINI_API_KEY` when the first is missing.<br>`--portal-demo`, `--sample-records` or `BUFS_PORTAL_DEMO=1` uses the fictional student. `--own-chrome` reads [through the student's own Chrome](../architecture/private-browser.md#with-the-students-own-chrome). Gemini still costs money then.<br>The image name in `app/features/eclass/bridge.py`, and the image itself in `infrastructure/docker/eclass/Dockerfile`.<br>Limits for one question in `app/features/eclass/assistant.py` and `app/features/eclass/papers.py`, for one list in `app/features/eclass/container/site.py`, and for one session in `app/core/sessions/connections.py`. |
| Tests | `tests/features/eclass/`. Only `test_eclass_window.py` there needs Chrome.<br>`tests/e2e/eclass/test_eclass_ui.py` needs Chrome.<br>No test starts the real e-Class image, so none needs Docker.<br>Every student, class, and message in the tests is fictional. |
| Extension points | For another kind of fact, add its address to `ADDRESSES` in `app/features/eclass/container/site.py`, its shape in `app/features/eclass/container/shapes.py`, and its room in `app/features/eclass/rooms.py`. Read [what reading leaves behind](#what-reading-leaves-behind-on-e-class) first.<br>After a change in the container, [raise the tag of the image](../how-to/change-a-container.md).<br>To hide something else, see [Hide personal data](../how-to/hide-personal-data.md). |

The sign-in itself works as in [the private browser](../architecture/private-browser.md). A visit has the same time limits as the other cards. It ends after 15 minutes without use or after one hour, and the student has five minutes to sign in.

## What the student gets

The [permission card](../how-to/change-the-permission-card.md) explains what Gemini reads, when it reads it and the limits of hiding personal details. **Deny** closes the card before e-Class opens. **Sign in to e-Class** starts the usual sign-in. [`@e-Class`](chat.md#sites-and-notices) in front of a message opens the card at once.

| Part | Source | Who decides |
| --- | --- | --- |
| Work to do now, late work that still counts, missed work, work that opens soon, work without a deadline | The dates on e-Class | Code |
| The classes of the next seven days with their hours, a class that was moved to another day, and the lessons of a week that have no day | The timetable of each class on e-Class | Code |
| The semester classes for which e-Class names no day, because they can never come up in the days ahead | The timetable of each class on e-Class | Code |
| The days that a notice or a course plan names, such as an exam, a make-up class or an event to attend | The text of the notice or the plan | Gemini finds the days by their meaning. Code keeps a day only when the text writes it, and the card says when it dropped one. |
| What the course plans say for this week and the next one, with the exam periods of the school calendar | The school's course plans | Code |
| Messages of the last 30 days that the student has not opened | The inbox on e-Class | Code |
| Attendance for each class, with the week and lesson of every absence and late mark | The attendance record that e-Class counts from | Code |
| Notices of every class, with the ones that need action first | The text of the notice | Gemini judges each notice by its meaning and writes one sentence. A second request compares that sentence with the notice. |
| Answers to questions, each with its source lines and links | The classes, rooms, files and messages that Gemini chooses | Gemini writes the answer. A second request checks it against the cited lines. |

Every item links to its own page on e-Class. The student opens it in their own browser and does the work there.

## Why the browser closes after sign-in

On the student portal, the agent has to move through menus in a browser. e-Class builds its pages from lists that a signed-in student can read directly. So the browser only handles the sign-in and then closes.

- **Reading does not count as activity.** Opening a lesson can start attendance, and opening a message marks it as read. A list does neither. The reader knows a fixed set of addresses and has no code that sends anything. The next section says which addresses needed care.
- **One reading covers every class.** e-Class itself shows at most five items per class in its to-do list, and leaves out training that runs outside a semester. Mandatory training is often outside a semester.
- **One reading takes seconds.** For a real account with 20 classes, the card stood about ten seconds after the sign-in. Each kind of list has its own line of three requests, so that one slow address cannot hold up the others.

e-Class gives at most 50 rows at a time, whatever the address asks for. Only the `Link` header of a reply names the next page, so `app/features/eclass/container/window.py` follows that header, and takes only the page name from it. Some lists, such as the student's submissions, ignore a page number that the app makes up. They would give the same rows again.

## What reading leaves behind on e-Class

e-Class is Canvas with an add-on named LearningX. The effects below come from the public source code of Canvas, read on 2026-12-24. BUFS may run another version.

| What is read | How it stays without effect |
| --- | --- |
| A file | The address carries `preview=1`. Without it, Canvas logs the view and marks the file as viewed in its lesson. If Canvas hands the file on to another server, the app follows at most three such steps. Canvas drops the option on the way to a file server of its own, so the app adds it again. It sends no token along and never follows a step to the video server. |
| A message | The address carries `auto_mark_as_read=false`. Without it, the message is marked as read. |
| The answers in a discussion | Canvas keeps them unread. It only logs that the page was read, as it does for every page. |
| A page that a professor wrote | The text comes from the history of the page, `revisions/latest`. The normal address of a page marks it as viewed, and so does the list of pages when it is asked for the texts. The history does not check whether a page is locked. So the app asks only for a page that e-Class calls open to the student, in the list of pages or in the item of its lesson. |
| A class document on `commons.bufs.ac.kr` | The server reads it without the student's sign-in. That server gives a document to anyone who has its content number, and it does not learn who asked. |

A document that counts for attendance still has to be opened on e-Class by the student. The answer says so.

## How an answer is found

Gemini works the way a person clicks through a site. It chooses by meaning, and no list of keywords decides anything.

1. Gemini gets the question and an index: the student's classes, each with a number, and the rooms of a class, such as `syllabus`, `files`, `timetable` or `messages`. It picks up to eight places.
2. The app reads those places and gives them to Gemini as numbered lines. Some lines lead to something that is not open yet, such as a file, a page that a professor wrote, a message thread or one part of a long document.
3. Gemini answers, or asks for more places or for some of those lines. This can go on for six rounds and 110 seconds, and the last round opens nothing new. After 50 seconds the app starts to read no further class, and the card names the classes it skipped.
4. Code checks that every day, hour and number in the answer stands in the cited lines. A second request to Gemini checks the meaning. If one of them finds a fault, Gemini gets its answer back with the fault and mends it.

Gemini sometimes breaks off in the middle of a reply. The app then sends the same request once more.

On the real account a question cost 0.03 to 0.15 dollars and took 7 to 25 seconds. Every round sends all lines again, so a question with many rounds costs the most.

Gemini never sees an address and cannot give one. It names a line, and the app knows what the line leads to. So a text on e-Class that tries to give Gemini an order can at most make it open another of the student's own files.

### The course plan

The **수업계획서** page of a class is usually only a button. The button leads to the school's own plan at `sugang.bufs.ac.kr`, which is public and draws the plan as a picture in a viewer. `app/tools/public_sites/syllabus.py` reads the data behind that picture and labels it the way the form does. The professor's phone number and email are left out.

The same reader works for a plan link that a student pastes into the chat. That needs no sign-in.

The app reads the plans of all classes right after the sign-in, because some days stand nowhere else. On the real account, the plan of one class named two events that everyone has to attend, and no notice did. The school has two forms for a plan. Practical classes use other fields for their weeks and their exam, and the same module reads both.

### Files and messages that no lesson shows

A professor can put a file only into the **파일** menu of a class. The app lists that menu where e-Class opens it to the student.

The newest 50 messages are lines of their own. Older ones become one line for each class, with the number of messages and the first and last day. Gemini opens the class it needs. A real inbox had 914 messages, and reading all of them took ten seconds.

### Lessons, pages and assignments

The lessons of a class hold its videos, documents and files, and the pages that its professor wrote. Gemini opens a page by its line, like a file. A file that is linked on the page gets a line of its own.

An assignment comes with its instructions and dates, its points, the types of file it takes, how often this student can hand it in, and its grading table with what each level stands for. The answer tells the student what is asked for. A second request to Gemini rejects an answer that does the work.

### Files and pictures

The app reads PDF, Word, Excel, PowerPoint (PPTX) and Hangul files up to 20 MB, also inside a ZIP file. It reads plain text files too. A long file becomes an outline first, and Gemini opens the parts it needs.

Gemini reads a picture, and a file that holds only pictures, by looking at it. In a file that also has text, each page with pictures gets a line of its own, and Gemini opens the ones it needs. The app cuts a tall picture into parts. One look covers 12 parts and one question 48. Pictures that did not fit into a look get a line of their own, so Gemini can go on with them. The source line says that it was read from a picture, because such a reading can hold a mistake.

## What the card says when it does not know

A missing deadline looks like free time, so the card names every part it could not check.

- If e-Class does not return a part of a class, a warning above the list names the class and the part. One unreadable item counts as such a part, and so does a list that has not arrived after 45 seconds. Everything that did arrive still appears.
- If e-Class has closed a class to its students by date, the card gives the number of such classes.
- If Gemini names a day that the course plan does not write, the app drops the day, and a warning asks the student to look at the plan. The same warning appears when nobody checked the plan.
- If a course plan or the inbox did not arrive, a line says so.
- Gemini judges the 24 newest notices. Any notice without its verdict has the label **미확인**. A line above the notices counts them, and the newest three stay in sight.
- If a text on e-Class is longer than 6,000 characters, the rest is left out. A page that a professor wrote may have 60,000. The notice and any answer that uses the text say so. Such a notice is never folded away as unneeded, because nobody has read its end.
- If something that was opened for an answer was not read in full, a warning below the answer names it.
- If a file cannot be read, the warning gives the reason: its format, its size, a password, no text inside, or more pictures than one question covers.
- If the page of a class was not read, the card names its course plan, its professors and its total as unread. It does not say that they are missing.
- If no open work has a deadline ahead, the card says exactly that. It never says that everything is done, because work without a deadline can still wait further down.
- If e-Class does not answer a refresh, the earlier list stays with its time.

A question asked more than five minutes after the last reading reads e-Class again first.

## Dates

`app/features/eclass/dates.py` reads how a text writes its days and hours, such as `10. 20.(화) ~ 22.(목)`, `11/17~18`, `June 12` or `오후 2시 반`. A day counts only as a whole. When a notice names April 20 and May 13, an answer with April 13 is refused, although both numbers stand in the notice. A year that stands beside a day has to be the right one.

Some writing can be read in two ways. "1. 10월 20일까지" is the first item of a list and not January 10. On the page every way to read it counts, because a refused right answer hides a deadline and a second request to Gemini still looks at what passes. In an answer, only what can be nothing but a day or a time has to stand on the page.

The timetable gives a date only to lessons that meet. Most lessons without a date are watched online in their week, and nothing on e-Class reminds a student of them. The app places such a lesson by the nearest week of its class that has a date. The lesson stands beside the class of that week. After that class is over, or when the week has none, the lesson stands alone until e-Class records it or the week ends.

Some professors enter no day at all for a class. Such a class would only be missing from the coming days, which looks like a free day. The card and every answer about coming classes name it instead, until all its lessons are recorded.

A lecture video can have four dates. It opens, it is due, it still counts as late, and it closes. After the late period it can still play without counting, and the card says so. e-Class still accepts an assignment after its due date until the assignment closes. A closing date that comes before the due date takes its place, because nothing can be handed in after it.

Attendance counts lessons, not videos. Several videos of one lesson with the same dates are therefore one line. A lesson that is already marked present, late or excused is done, even if a video was not played to the end.

e-Class cannot tell whether a student took an exam on paper or came to class. Once the date of such an item has passed, an answer gives only the date. e-Class can also give missing work a score by itself. That score does not make the work done.

Items that ended more than 30 days ago are folded away. An item without a date stays in the list, because e-Class still shows it as open.

Five kinds of items are not in the list: documents, pages and links in a lesson, videos that have no due date and do not count for attendance, score columns, and paper work without a date. e-Class does not ask for them there, and the score of a paper exam looks the same as paper homework. Gemini sees them when a question is about them.

## Privacy

- The student types the password on the real e-Class page inside a container that is destroyed afterwards. The server passes on the picture and the keys, and does not store them.
- The container's browser reaches only `eclass.bufs.ac.kr` and `canvas.bufs.ac.kr`. It can send nothing to Canvas except the sign-in, and only to the addresses that `app/features/eclass/container/window.py` lists for it. The picture stops as soon as the browser leaves the sign-in page.
- The **일반로그인** button at the bottom of the sign-in page does nothing here. It leads to a second form for accounts that do not belong to students. The window knows the sign-in page by its address. If e-Class shows the form at another address after a wrong password, the button ends the visit with a message.
- The container replaces the student's name, student number and email with `[본인]` in every text that it sends out. It finds them in the forms that the points below describe. The server never learns the name.
- A file or a picture leaves the container unchanged. The server reads it in memory and does not store it. The text of the file, and the question itself, go back into the container for the same replacement before Gemini gets them.
- A Korean name of two syllables is replaced only where it stands alone, because it can be part of another word. `이준 학생` becomes `[본인] 학생`, and `이준이` stays.
- A name in Latin letters is replaced in any order, with or without its accents, joined as in `FinalMinaTest.pdf`, and in syllables such as `Kim Min-ji` for KIM MINJI. Three parts of it that stand together always count. Two parts count when they have six letters or when both have their capital. So `hoa nguyen` is replaced for NGUYEN THI HOA, and `do an` stays for DO VAN AN. The full name counts in small letters too, unless it is short and joined into one word, as in `like` for LI KE.
- One part alone stays, such as a given name without the family name, because many of them are ordinary words. A name of one word that e-Class shows beside the full name counts only with its capital. An initial, as in `Nguyen T. Hoa`, is not recognised, and neither is a second name that e-Class shows in brackets behind the first. In the classes seen so far, only student numbers stand there. The card says before sign-in that a name written differently stays visible.
- Right after sign-in, Gemini gets up to 24 of the newest notices and those parts of the course plans that write a date. For a question, it gets the question, the lines it asked for and the files it opened. The card says this before sign-in.
- `app/features/eclass/hiding.py` replaces links, emails, phone numbers and numbers of seven or more digits before a request to Gemini. This covers the question, earlier questions and everything that was read. Dates stay. The student sees the originals below the answer.
- `app/features/eclass/hiding.py` also replaces the names of other students who wrote a post, share a team or are in a message thread with the student, with or without the spaces in them. A name of two syllables is replaced only where it stands alone. Gemini reads `[이름 A]`, and the student reads the name. The professors of the student's own classes keep their names. e-Class does not mark a professor of an earlier class, so that name is replaced too. A classmate is known only after the class was read, so a name that the student types in a first question reaches Gemini.
- Eight digits can be a date, as in `20261130`, or a student number. They stay readable only when they are a day between a month ago and 200 days ahead.
- `app/features/eclass/hiding.py` knows only the usual forms. It does not recognise a chat ID, a four-digit extension or an address written as `kim at bufs.ac.kr`. A name that stands only inside a notice or a file is not hidden, because nothing marks it as the name of a student.
- Gemini gets a picture as it is. A name or a phone number that is drawn in it cannot be hidden.
- Nothing is saved. When a visit ends, everything that was read is dropped. The first question is saved in the chat like any other question.

## What the app does not read

| Part of e-Class | Reason |
| --- | --- |
| The questions of a quiz, a submission form, a video | Opening one can count as an attempt or as attendance. |
| A page that is still locked | e-Class does not show it to the student yet. The answer gives the title and the link. |
| Comments below a post on a class board, and files attached to it | Their address is not known. The answer gives their number and the link. |
| Another student's secret post on a class board, and what answers it | They are meant for someone else. The answer gives only the title, the board and the date, and not who wrote it. |
| The answers in a discussion that shows them only after the student's own | e-Class does not hand them over before. The answer gives their number and says why. |
| Old PowerPoint files (`.ppt`), and files above 20 MB | There is no reader for them. |
| Embedded pages and links to other sites | They lie outside e-Class. The school's own course plan is the exception. |
| A class that e-Class has closed to its students by date | e-Class returns no name and no content for it. |
| The notices and assignments of a class that has ended | e-Class refuses them. Its messages stay in the inbox, and the app reads those. |

## What was checked on a real account

One student account was read twice on 2026-12-25, after the last class of the semester. The sign-in, all lists of 20 classes, the inbox and the file menus worked. The marks on e-Class were compared before and after, and none had changed. The number of unread messages was the same as e-Class's own count.

The account held no calendar event, no quiz, no notice for the whole school and no moved class. The code for these four is tested only with made-up data. The timetable of a running week was tested with the recorded data and an earlier clock.
