# Student portal

Formerly Block 6.

A student asks in the chat about something that only their own student portal can answer, such as "How many credits do I still need?". They sign in to the real BUFS page inside a private card. The app reads the pages it may read, answers with the lines it used, and can fill in an application form together with the student. The student always presses the last button.

With `--own-chrome` the sign-in and the pages are in a window of the student's own Chrome instead of a container. The questions, the rules and the answers are the same.

## At a glance

| | |
| --- | --- |
| Purpose | Answer questions from a student's own portal records, and prepare application forms with them. |
| Entry points | `POST /api/portal` with the operations `start_records` and `records`. `app/main.py` passes them to `COMMANDS` in `app/features/student_portal/commands.py`.<br>`/api/portal/display`, the picture of the private browser, served by `app/core/browser/viewer.py`.<br>`/api/portal/own-chrome`, the line to the student's own Chrome, served by `app/core/browser/own_chrome.py`.<br>`/api/portal/files`, the student's own files, served by `private_files` in `app/features/student_portal/routes.py`.<br>`/portal/sign-in`, the page inside the card that shows the picture. |
| Source files | `app/features/student_portal/workflow.py` holds the steps of the card.<br>`app/features/student_portal/reasoning.py` holds the prompts and what Gemini decides.<br>`app/features/student_portal/research.py` goes from page to page and fills in forms.<br>`app/features/student_portal/overview.py` finds the applications that are open now.<br>`app/features/student_portal/files.py` reads files that public guide pages link to.<br>`app/features/student_portal/bridge.py` is the server's side of the private browser, and of the student's own Chrome.<br>`app/features/student_portal/own_chrome.py` is the reader for a window of that Chrome.<br>`app/features/student_portal/container/` runs inside the container. `catalog.py` there lists every page and what is allowed on it.<br>`app/features/student_portal/demo/` is a fictional portal. |
| Frontend files | `app/frontend/features/student_portal/` draws the card, the window for forms, and the file buttons.<br>`app/frontend/components/sign_in/` opens the right card and shows the sign-in. All private cards share it. |
| Dependencies | `app/core/sessions/`, `app/core/browser/`, `app/core/ai/private_gemini.py`, and `app/core/personal_data.py`.<br>`app/tools/document_lines.py` and `app/tools/public_sites/` for files on public guide pages.<br>The student portal at `m.bufs.ac.kr`, its sign-in at `login.bufs.ac.kr`, Gemini, and Docker. |
| Configuration | `GOOGLE_API_KEY`, or `GEMINI_API_KEY` when the first is missing.<br>`--portal-demo` or `BUFS_PORTAL_DEMO=1` uses the fictional portal. `--sample-records` offers the example rows in `app/features/student_portal/demo/examples.py`. It accepts no sign-in or pasted report excerpt. `--own-chrome` works [in a window of the student's own Chrome](../architecture/private-browser.md#a-window-for-the-student-portal). All three options still use Gemini.<br>The image name in `app/features/student_portal/bridge.py`.<br>Limits for one question in `app/features/student_portal/research.py`, and limits for one session in `app/core/sessions/connections.py`. |
| Tests | `tests/features/student_portal/`. Ten of its 20 files need Chrome for some or all tests.<br>`tests/e2e/student_portal/`. All of it needs Chrome.<br>`tests/integration/test_portal_container.py` and `tests/integration/test_web_handoff.py` need Chrome and Docker.<br>`tests/integration/test_portal_typing.py` needs Chrome, and one of its tests needs Docker.<br>`tests/integration/test_own_chrome_portal.py` goes the whole way through our extension and needs Chrome.<br>One test of `tests/integration/test_form_picture.py` needs Docker.<br>Every student, record, and form in them is fictional. |
| Extension points | To change what the agent may do on a page, change `app/features/student_portal/container/catalog.py` and write the decision into [the access list](student-portal-access.md).<br>To explain a page to Gemini, add a note in `app/features/student_portal/container/handbook.py`.<br>Both files are part of the image. [Change a container](../how-to/change-a-container.md) says what to do after a change.<br>For another university site, [add a sign-in card](../how-to/add-a-sign-in-card.md). |

## From the question to the answer

The [permission card](../how-to/change-the-permission-card.md) describes the requested action. **Sign in only** pauses before the lookup. **Review rows first** lets the student choose which rows Gemini sees. Changing either choice updates the explanation before the student agrees. The card goes away while the lookup runs, and **Disconnect** at the top ends it. A page opened for the student alone keeps its own button.

1. The chat sends the first question to the public research. When Gemini judges that it needs the student's own records, the answer offers this card. [`@학생포털`](chat.md#sites-and-notices) in front of the question opens it without that step. The chat keeps that first question. It does not keep what follows in the card.
2. Gemini reads the question again, now for the portal. It decides by meaning whether the student wants a record, a class, a form, a list of open applications, or a page for themselves. The card hands a question about e-Class or the library on to the [e-Class](eclass.md) or [library](library.md) card.
3. The card names the pages that the agent wants to read. The student agrees and signs in on the real BUFS page. A browser in a container that is destroyed afterwards shows that page as a picture. Gemini sees nothing of the sign-in.
4. The picture stops when the browser leaves the sign-in page. The app checks that the portal has a signed-in session.
5. The agent opens an approved page. Gemini gets the page as numbered lines and controls, and makes one move at a time. It keeps the lines that help.
6. Gemini writes an answer from the kept lines. Code checks the line numbers and the figures. A second request to Gemini checks the meaning.
7. The card shows the answer with its lines. The student can ask on, take a printed document home as a PDF, or fill in a form.
8. **Disconnect** or the end of the time destroys the browser and everything that was read.

On a form, the agent enters only what the student said. The student then gets the real page in a window, checks it, and sends it. [Filling in a form together](student-portal-access.md#filling-in-a-form-together) has the details.

## The pages about it

| Page | What it says |
| --- | --- |
| [Sign-in](student-portal-sign-in.md) | How the private browser opens inside the chat, and which part does what |
| [Lookup](student-portal-lookup.md) | How the agent finds an answer, and where it stops |
| [Menus](student-portal-menus.md) | What the pages of the portal show, and how to read a graduation audit |
| [Access](student-portal-access.md) | What the agent may do on each page, as decided with the project owner, and how form help works |
| [Privacy](student-portal-privacy.md) | What is protected and how, and what has to happen before a trial with real records |
| [Recovery](student-portal-recovery.md) | What happens when the connection, a page, or a reply is lost |

For students there is [Check a student record in web chat](../how-to/student-records.md). [The private browser](../architecture/private-browser.md) explains the parts that all private cards share. A timetable that a student types in needs no sign-in and is [a feature of its own](timetable.md).

## What has not been proven

The app's reader read a real graduation audit on 22 December 2026, in a signed-in Chrome on a computer. No answer of the complete chain, with the container and Gemini, had been compared with a real record when these pages were written. No real form has been filled in. Nobody has tried it on the real portal in a window of the student's own Chrome. [What is still missing](student-portal-access.md#what-is-still-missing) lists the open points.
