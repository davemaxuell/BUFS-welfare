# Changelog

What changed for students, for the owner and for developers, newest first. The project has no version numbers. Each part has the day on which the change was installed.

Write one line for each change under the day, in one of the groups Added, Changed, Fixed and Removed. Say what is different now, and link the page that explains it. A change that nobody notices belongs into the commit message only.

## 2027-01-03

### Added

- **Developer mode works on a hosted server.** The switch is back in the settings there and asks for the username and the password of the owner. While it is on, no limit of the day holds, and its cost takes nothing from the students. It lasts 30 days, or until the password changes. See [Developer mode](docs/features/account.md#developer-mode).
- **The wider web can stay open after the free searches of the month.** A small SearXNG server beside the app answers when Tavily is used up or does not respond, and roadmaps go on too. Its searches are free and have no monthly limit. But its results come mostly from Google, which has not agreed to this and can stop it. It is off until `SEARXNG_URL` is set. See [Set up SearXNG](docs/how-to/set-up-searxng.md) and [the decision](docs/decisions/searxng.md).

### Changed

- **A hosted server no longer asks everybody for a password.** Whoever knows the address can open the page and ask, within the limits of the day. `BUFS_STAGING_USERNAME` and `BUFS_STAGING_PASSWORD` now only turn on developer mode. The Railway image also starts without them. See [the decision](docs/decisions/login-for-developer-mode.md).
- The [welcome tour](docs/features/chat.md#home-screen) brings back the blue-to-yellow gradient behind the examples. The description sits a little higher on desktop, and **Back** and **Next** are the same size.
- The [campus drawing](docs/features/chat.md#home-screen), the My tasks heading and students’ own questions now share the tour’s sky colours in light and dark mode.

## 2027-01-02

### Added

- **[A tour of the BUFS assistant](docs/features/chat.md#home-screen)** opens on every visit or refresh. The greeting and six questions appear in sequence. The previews fade into each other without labels above them. Four slides lead to one demo you can pause or explore with a slider. Choose **오늘 그만 보기** to hide the tour until midnight in Korea. Settings can reopen it at any time.
- **Whom to ask when an answer is incomplete.** If the app could not confirm everything, the answer now names the BUFS office for the rest, with its task, room and telephone number. Below it stands a short Korean message that the student can copy, say on the phone or show at the desk, and what it means in the student's language. The contacts come from the university's own guide. See [Whom to ask](docs/features/answers.md#whom-to-ask).
- **Scholarships from outside BUFS.** A question such as `지금 신청할 수 있는 교외 장학금 있어?` can now be answered from a list of the Korea Student Aid Foundation. It has what each scholarship pays, who can apply, who must recommend the student, the deadline and a link. The list comes out once a month and misses many newer ones. The source under the answer shows its day, and the link leads to the newest list. See [Reading sources](docs/features/research.md#reading-sources) and [the decision](docs/decisions/outside-scholarships.md).
- **A bar under the chat box shows how much of today is left.** It says about how many more questions a student can ask, and it gets shorter with each answer. At two or fewer it changes its colour. When nothing is left, it says when it fills up again. It appears only on a server with a limit for the day. See [What is left today](docs/features/chat.md#what-is-left-today).

### Changed

- **A new look on every screen.** It follows the foundations of [SEED Design](https://seed-design.io/foundations) with the gold of BUFS: white and grey surfaces, larger text, and one kind of button, label, card, field and icon everywhere, in light and dark. At most one button in a view is gold, and that is the next step. See [the decision](docs/decisions/seed-design.md).
- **On a phone, an open section of the menu fills the screen.** Chats, Tasks, Notices and Calendar used to share it with the chat. See [Home screen](docs/features/chat.md#home-screen).
- **Lists show their shape while they load.** When a list is empty or does not come, it says what the student can do, and a button asks again.
- **Days and hours look the same everywhere**, such as `1월 5일 (화) 오후 5:00` and `Tue, Jan 5 at 5:00 PM`. The year shows only if it is another one.
- **Phones and Macs load no font any more.** They use their own, which saves 500 KB on the first visit. Other computers load Pretendard.
- The app speaks in one friendly tone in both languages, and the campus drawing on the home screen moves for two seconds and then rests.
- For developers, colours, sizes and times have names in `app/frontend/styles/tokens.css`, and a test refuses others. See [Styles](docs/architecture/frontend.md#styles).
- **Hosted student polish.** Hosted servers (`BUFS_PUBLIC_ORIGIN`) hide **Developer mode** in settings and omit extension-only examples on mobile or browsers without the extension. The page title now reads **BUFS 학생 도우미** / **BUFS Student Assistant**, internal token/cost/quota/queue/extension jargon is replaced with plain student wording across chat, notices, [calendar export](docs/features/academic-calendar.md#calendar-export), [topic watches](docs/features/notices.md#topic-watches), and private cards, and the unused **Unread** badge on the usage note is removed.
- **A restart keeps the offices of BUFS and the scholarships from outside.** Both are saved now. Until now an answer could not name an office in the first half minute after every start, and the first question about scholarships waited two seconds. BUFS also gets fewer requests, because the guide to its offices is read once a day and no longer at every start. See [Saved data](docs/architecture/data-and-storage.md).
- **A follow-up question opens its pages faster.** Public pages that were read in the last 15 minutes come from memory, in the middle after 0.06 seconds instead of 0.6. A notice with long scans took 2.4 seconds instead of 9.8. Asking again still loads everything anew, and what a student pasted is never kept. See [the decision](docs/decisions/copies-of-public-pages.md).
- **Saving no longer holds up other students.** One question saves about a hundred times. The whole server stood still each time until the disk was done, in all about 2 seconds for each question and up to 28 on a busy disk. Now it is about 0.05 seconds. A power cut can undo the last seconds, but what a student deleted stays deleted. See [the decision](docs/decisions/saves-without-a-wait.md).
- **The page answers at once.** A sent question stands in the chat right after the tap, and **Stop** works from that moment. Another chat, a new chat and the browser's Back button no longer load the page again. See [Chat](docs/features/chat.md#what-a-student-can-do).
- **The page loads faster.** The browser keeps scripts, styles and fonts until they change. With a slow connection in a test, the first visit was ready after 0.6 seconds instead of 1.8, and the next one after 0.3 instead of 1.7. See [the decision](docs/decisions/fast-page.md).
- **Everything shows that it is pressed.** A button, a link or a row changes its colour the moment a finger or the mouse is down. Before, about half of them only shrank a little, and the rest showed nothing. See [Styles](docs/architecture/frontend.md#styles).
- **Menus, lists and windows open and close faster.** They take 0.2 seconds at most, and closing is quicker than opening. The lists behind `/` and `@` and the menu at the side took 0.3 seconds.
- Typing and a change of the language react faster, most of all on phones. The campus drawing on the [home screen](docs/features/chat.md#home-screen) no longer keeps the processor busy.

### Fixed

- **The chat box stays in its place when the first question of a chat is refused at once.** It used to jump up for a moment, and a quick tap on **Send** could miss it.
- **The words in the sign-in window can be read while it connects.** They were dark on a dark ground. This and the button to connect again now look like the rest of the page.
- Removed the "The calendar is being prepared." notice from the [academic calendar](docs/features/academic-calendar.md) when no university dates are loaded yet, and fixed e-Class and library `--own-chrome` error messages that still referred to a private server browser.
- In the [profile](docs/features/profile.md), **Major** and **Double major / minor** open across both columns on wide screens and stack college and division labels below each option name so English entries no longer wrap into narrow vertical columns.
- **No wait for a page that the browser agent may not open.** The lead could hand it a page of the library, and Chrome then refused the address. Now a reader opens the page, or the answer comes right away from what was found.
- **A long address is no title.** After a follow-up question about a linked page, the source under the answer could begin with its address. Now it has the title of the page.
- **Every page behind an answer gets its link.** An answer shows up to 24 passages. One long notice could take so many of them that other pages had none. See [Application plans and source passages](docs/features/research.md#application-plans-and-source-passages).
- A click on a [recent chat](docs/features/chat.md#what-a-student-can-do) in the first moments after a load is no longer ignored.

## 2027-01-01

### Added

- **A roadmap to a goal behind `@로드맵`.** `@로드맵 일본에서 마케터` or `@roadmap Marketer in Japan` shows the way by semester and vacation: BUFS courses and programmes, skills, experience and applying, with what the job asks for and its sources. **이미 했어요** and **안 맞아요** change it, and the first steps can go into My tasks. It takes some minutes and needs the key for Tavily. On a server with a public address each student can make one new roadmap a day. See [Roadmap](docs/features/roadmap.md).
- **Sites and notices behind `@`.** `@` anywhere in a message, or the new button **@** beside **스킬**, lists the university sites with a sign-in and the notices. `@학생포털`, `@e-Class`, `@도서관` and `@스터디룸` open their card at once. A notice is attached to the question. See [Sites and notices](docs/features/chat.md#sites-and-notices).
- **Six skills behind a slash.** A message can begin with `/요약`, `/자격`, `/준비`, `/과제`, `/도서관` or `/마감`, in English `/summary`, `/eligible`, `/checklist`, `/eclass`, `/library` or `/deadlines`. `/` or the new button **스킬** at the chat box shows the list. The first three help with a notice, the next two open their card at once, and the last one opens My tasks. See [Skills](docs/features/chat.md#skills).

### Changed

- **Tavily takes the place of Naver** for pages outside BUFS. It needs the new key `TAVILY_API_KEY`, and 1,000 searches a month are free. Without the key, or when they are used up, the app searches BUFS, its boards and the library only. The two Naver keys are no longer read. See [the decision](docs/decisions/web-search.md).
- **The trial on Railway runs in the US and no longer in Singapore.** BUFS does not answer servers in Singapore, so the trial had no notices and no term dates. See [the decision](docs/decisions/railway-trial.md#decision).
- The list of tracked plans under **My tasks** is called **Plans**, because it can now hold the first steps of a roadmap as well.
- The list behind `/` holds only what the assistant should do. `/과제` and `/도서관` moved to [`@e-Class` and `@도서관`](docs/features/chat.md#sites-and-notices). The old names still work when a student types them, and saved chats keep working.
- The lists behind `/` and `@` [fold smoothly](docs/features/chat.md#skills) out of the chat box and back into it. They used to appear and disappear at once.
- The [home screen](docs/features/chat.md#home-screen) rotates through 30 greeting subtitles in Korean and English, showing a different one on each visit.
- The [question box](docs/features/chat.md#home-screen) uses a single warm outline when typing. Tabs, forms, permission prompts and dialogs share the same [colours and motion](docs/architecture/frontend.md#styles).
- Changing the theme updates other open chat and [privacy tabs](docs/features/account.md#the-privacy-page) on the same browser.

### Fixed

- **The notice checker goes on after an error of the AI.** A single busy or interrupted answer while it judged a notice stopped it until the next start of the server, and nothing in the log said so. See [Notices](docs/features/notices.md#how-it-works).
- The [e-Class card](docs/features/eclass.md#dates) reads days in Japanese and Chinese notices, such as `6月12日`. An answer that names such a day is no longer refused.
- Opening a long list behind `@` on the [home screen](docs/features/chat.md#skills) of a computer no longer makes the whole page jump up.
- Opening and closing the list of [skills](docs/features/chat.md#skills) with its button no longer removes the skill that stands in the message.
- On phones, switching between [Chats, Tasks, Notices and Calendar](docs/features/chat.md#home-screen) keeps the previous panel from covering the next one. Keyboard users can see focus on the top bar and example questions again.

## 2026-12-31

### Added

- `python -m evaluation.clarify` measures [when the assistant asks for a missing detail](docs/how-to/run-an-evaluation.md#check-one-part) and what it does after the reply. It is paid only with `--live`.
- A [tracked plan can propose a new deadline](docs/features/chat.md#when-a-deadline-moves) when the same public notice changes. Students approve each update and keep their progress.
- The [My tasks dashboard](docs/features/chat.md#my-tasks-dashboard) brings together upcoming deadlines, unfinished applications, saved notice changes and unread topic matches.
- Students can [download selected deadlines](docs/features/academic-calendar.md#calendar-export) for their calendar.
- For an ambiguous public question, students can [answer one short question or skip it](docs/features/chat.md#before-a-search) before research begins.
- A [permission card](docs/how-to/change-the-permission-card.md) shows what the student portal, e-Class and library can read, what stays out of reach and when access ends. Students can decline before sign-in.
- Students can [track an application plan](docs/features/chat.md#application-plans) from a public answer, check steps and return to the next deadline under **My tasks**.
- [Saved notices](docs/features/notices.md#saved-notice-changes) show previous titles, deadlines and follow-up dates beside their replacements.
- [Topic watches](docs/features/notices.md#topic-watches) flag matching open notices in the app for 7, 30 or 90 days. Active checks can use up to half of the student's daily AI allowance.
- [View evidence](docs/features/answers.md#view-evidence) opens the source passages behind a checked answer.
- **The student portal works in the student's own Chrome too.** After the sign-in, our extension lends the assistant this one window. It reads there and fills in forms, and the student checks the form in the same window and sends it. The server then needs no Docker for the portal either. The extension has the new version 0.2.0 and needs more rights, and a bar at the top of Chrome says so as long as the window is lent. See [the decision](docs/decisions/lent-chrome-window.md).
- **Students can sign in to e-Class and the library in their own Chrome.** The server then needs no Docker for these two cards. A small window with the real sign-in page opens and closes by itself, and no password reaches the server. It needs our Chrome extension and a computer, and it is off without the new option `--own-chrome`. See [Let students sign in with their own Chrome](docs/how-to/sign-in-with-own-chrome.md).
- **A switch for a thorough search.** With **꼼꼼하게 찾기** at the chat box a question takes longer and leaves less out. The app opens up to 16 pages in one round instead of 8, and it goes on while something is missing. The switch is off at first. A thorough search uses more of a student's amount for the day. See [A thorough search](docs/features/research.md#a-thorough-search).
- **The assistant reads the dormitory's notices and weekly menu.** Until now it saw only a heading and a sign-in link on these pages. See [Reading sources](docs/features/research.md#reading-sources).

### Changed

- The [phone menu](docs/features/chat.md#home-screen) fits on one row. [Notices](docs/features/notices.md#what-the-student-sees) show more of each title and [calendar events](docs/features/academic-calendar.md) have a separate line for the name.
- [Chat](docs/features/chat.md) shows longer progress messages and attached titles. [Answers](docs/features/answers.md#view-evidence) separate evidence from the main text.
- Settings puts language first. The [profile](docs/features/profile.md) groups study details and languages. Private cards give keyboard focus a visible outline and common controls more room.
- On the [home screen](docs/features/chat.md#home-screen), the question box comes before examples on phones, campus links show their names and short notices take less space.
- **The trial on Railway shows real records.** Testers sign in to the student portal, e-Class and the library with their own Chrome and our extension. Without the extension, the three cards ask for it and no longer show made-up records. See [Use it on Railway](docs/how-to/sign-in-with-own-chrome.md#use-it-on-railway).
- **The app checks each answer for gaps before it goes out.** It waits up to 8 seconds, not 3, for pages that are already open. Then another agent looks at the finished reply once. If something is missing, the app searches for it or says that it could not confirm it. Each answer takes some seconds longer and needs one more request to Gemini. See [the decision](docs/decisions/second-look.md).
- **The card that a student sees while waiting says when the app is checking for anything missing.** It used to say that everything was found, even when pages were still being read. See [Chat](docs/features/chat.md#what-a-student-can-do).

### Fixed

- **An evaluation keeps answers that show sources, an application plan or a question for the student.** It saved each of them as an error, so the paid result was lost. See [Run an evaluation](docs/how-to/run-an-evaluation.md).
- **A finished answer no longer turns into "I couldn't confirm".** It happened when another page confirmed the same point while the app checked the answer for gaps, or when a new search found such a page and no better answer came. See [Research workflow](docs/architecture/research-workflow.md).
- **Answers use what stands in pictures again.** Since 30 December, Gemini got no picture from the public search, because its client refused a setting that is meant for DeepSeek. The answer then came from the slower browser agent, which did not see the picture. See [How we choose the model](docs/decisions/deepseek-first.md).
- **The lead agent sees the best results of its latest searches.** It is shown 25 links that nobody has opened. The oldest came first, so the results of a later search often fell off the list. Now the latest round comes first, and every search gets a turn. See [Research workflow](docs/architecture/research-workflow.md).

## 2026-12-30

### Added

- **Students can sign in with Google.** They then have the same chats and the same profile on every device. Only a question, the chats, the profile and the private cards need the sign-in. The notices and the calendar stay open to everybody. The app keeps no name, no email address and no password. Two settings switch it on, and without them nothing changes. See [Let students sign in with Google](docs/how-to/sign-in-with-google.md).
- **Optional DeepSeek Flash for public work.** Students can ask a new question without their profile. Public notices and academic dates can use Flash too. Personal work stays on Gemini Helium. See [How we choose the model](docs/decisions/deepseek-first.md).

- **More details and avatar styling in the student profile.** Students can save a double major or minor, expected graduation term, enrollment status, academic track, housing and commute mode, current semester focus, target countries, language test levels (presets with flags plus custom scores), an international student's visa type alongside nationality, and a UI-only avatar colour and icon. Chosen nationalities tag the avatar with their flag, and both language pickers show flags. See [Student profile](docs/features/profile.md).
- **Three refused requests block new questions for 24 hours.** Only what the assistant is not for counts, for example homework, code or topics that have nothing to do with BUFS. A student reads a warning below the first and the second one. Notices, the calendar and saved chats stay open, and the chat box opens again by itself. `start.bat` refuses nothing, so nobody is blocked there. See [After three refusals](docs/features/chat.md#after-three-refusals).
- **Instructions to let the Railway trial sleep.** A small cron job wakes the server once an hour, so that the notices stay current. It is not set up on Railway yet. See [Let it sleep](docs/how-to/railway.md#let-it-sleep).

### Changed

- **DeepSeek runs automatically behind the scenes for public source reading.** Removed the manual "Public question" checkbox from the chat box. When `DEEPSEEK_API_KEY` is set, Gemini Helium handles intake, scope checks, student context, and final answers, while DeepSeek Flash reads public BUFS pages, documents, and images using anonymized research checks (falling back to Gemini if identifiers, free-text profile notes, or pasted links are involved). See [How we choose the model](docs/decisions/deepseek-first.md).
- **The sign-in window and main-page hints are shorter.** The sign-in window drops its extra intro and password blurbs when opened directly, and long usage, settings, and delivery notices are trimmed in both Korean and English.
- **The profile window is cleaner and better organized.** Interests sit in an even icon grid with a live selection count, nationality and visa open directly above year of study, a live summary bar tracks completeness, quick-fill chips and a character counter help with the note, and the intro hint and note disclaimer were removed.
- **The notice boards are checked less often.** A new notice appears within about 3 hours instead of 1, and a changed one within about 4 hours instead of 2. This means fewer requests to the university. See [Notices](docs/features/notices.md#how-it-works).
- **A student who writes that they are not well gets help and no refusal.** One of the two models took messages like "I just want to disappear" for an unrelated topic. The instructions now say that such a message is in scope even if it asks for nothing. See [Research](docs/features/research.md#understand-the-goal).

## 2026-12-29

### Changed

- **The project has a new structure.** The app is one Python application with a folder for each feature. Nothing changes for students. [The restructuring](docs/archive/restructuring/README.md) says what moved where, and [the decision](docs/decisions/modular-monolith.md) says why.
- The app has its own `pyproject.toml` and `uv.lock`. It takes browser-use from Git at one fixed commit and no longer needs a copy of it. See [the decision](docs/decisions/own-project.md).
- Keys are in `.env` in the project folder. Saved chats, notices and dates are in `data/`. The data was moved and nothing was lost. The keys were copied. The old copy is still in `third_party/browser-use/.env`, so change it too when you change a key, or delete it.
- The server starts with `uv run python -m app.main`. `start.bat` stands in the project folder and works as before.
- **The package browser-use no longer sends usage data to its makers.** Until now, whenever its browser agent had worked on a question, it told them which pages it opened, its errors and the text of the answer. `ANONYMIZED_TELEMETRY=true` in `.env` allows it again.
- The images have the names `bufs-portal:12`, `bufs-browser:1`, `bufs-eclass:3` and `bufs-library:3`. Their programs are the same.

### Fixed

- **Deleted text leaves the database file.** Until now the text of a deleted chat or profile stayed readable in the file. [Deleted text](docs/architecture/data-and-storage.md#deleted-text) says how to clean an older file.
- **The log of the server no longer shows what a student asked.** The package browser-use wrote every question into it, also in the window of `start.bat`. Its warnings still appear. See [what the log holds](docs/features/account.md#what-the-log-holds).

### Added

- **A limit for what a day may cost.** One amount for each student and one for all together. A server with a public address starts with 1 and 5 dollars. At the limit the page says when the next question is possible, and everything that needs no Gemini goes on. See [the amount for one day](docs/features/research-reliability.md#the-amount-for-one-day).
- **A privacy page with one button that deletes everything.** It says what is saved, who receives it and what stays on the device, in Korean and in English. The settings and the usage note link it. See [Account](docs/features/account.md).
- A [Railway trial setup](docs/how-to/railway.md) with a configurable shared username and password, one persistent SQLite volume, a health check and fictional records. The new `--sample-records` option lets testers review example rows without a university sign-in.
- Tests that check the structure: who imports whom, what each image holds, whether every address of the page exists, and whether every link in the documents works.
- [AGENTS.md](AGENTS.md), [CONTRIBUTING.md](CONTRIBUTING.md), this page, a page for each feature, and pages about the architecture.
- A local Git repository.

## 2026-12-25

### Added

- The student portal shows the filled-in form in a window over the chat. The student checks it and presses the last button. See [which menus the agent may use](docs/features/student-portal-access.md).
- A list of the applications that are open for the student now, and any portal page opened for the student alone.
- e-Class answers from course plans, files and pictures. See [e-Class](docs/features/eclass.md).
- The chat reads PowerPoint files.

## 2026-12-24

### Added

- The chat searches the library for books, online services and rules. See [Library](docs/features/library.md).
- The library card shows loans, reservations and free study rooms after a private sign-in.
- The portal card reads the PDF files of public portal pages.

## 2026-12-23

### Added

- Library notices in the notice panel.
- The student portal card covers all menus. It can fill in application forms together with the student.

## 2026-12-22

### Added

- [e-Class](docs/features/eclass.md) card with everything that is due.
- [Academic calendar](docs/features/academic-calendar.md) with public holidays, and the strip with what closes soon.
- [Student profile](docs/features/profile.md) without an account.
- The agent moves through the pages of the student portal and searches for classes.

### Changed

- A [team of agents](docs/features/research.md) reads several sources at the same time. The median wait on the pilot questions fell from 95.8 to 28.3 seconds.

## 2026-12-19 to 2026-12-21

### Added

- The chat with saved conversations, linked sources and pictures in the answers.
- The [notice panel](docs/features/notices.md).
- The first [student records](docs/features/student-portal.md) and the [timetable](docs/features/timetable.md).
- The [evaluation](evaluation/README.md) and the research inspector.

[Build history](docs/archive/build-history.md) describes these first days.
