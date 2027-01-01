# Features

Each row is one part of the service. Start with its page, then open its folder.

| Feature | What the student gets | Folder | Page |
| --- | --- | --- | --- |
| Chat | An answer to a question, [skills](chat.md#skills) behind `/`, [sites and notices](chat.md#sites-and-notices) behind `@`, and the same conversation again later | `app/features/chat/` | [Chat](chat.md), [Answer presentation](answers.md) |
| Notices | The university and library notices that matter now, and what closes soon | `app/features/notices/` | [Notices](notices.md) |
| Academic calendar | The university's dates and Korea's public holidays in one calendar | `app/features/academic_calendar/` | [Academic calendar](academic-calendar.md) |
| Profile | Answers and notice labels that fit the student's major, year and interests | `app/features/profile/` | [Student profile](profile.md) |
| Account | One sign-in with Google for all their devices, a page that says what is saved, and one button that deletes it | `app/features/account/` | [Account](account.md) |
| Timetable | The next class and the week, from a timetable that the student types in | `app/features/timetable/` | [Timetable](timetable.md) |
| Student portal | Their own records from the university's portal, and help with its application forms | `app/features/student_portal/` | [Student portal](student-portal.md) |
| e-Class | Their coursework, deadlines and class announcements, and answers about them | `app/features/eclass/` | [e-Class helper](eclass.md) |
| Library | Their own loans, and answers about books and the library | `app/features/library/` | [Library](library.md) |
| Roadmap | The way to a job or another goal, by semester, behind `@로드맵` | `app/research/`, `app/frontend/features/chat/` | [Roadmap](roadmap.md) |
| Research | A checked answer from public pages, with its sources | `app/research/` | [Research](research.md), [Reliable student searches](research-reliability.md) |
| Readers | Answers that also use attachments, tables, scans and posters | `app/tools/` | [Web pages](../../app/tools/web_tools/README.md), [documents](../../app/tools/document_reader/README.md), [pictures](../../app/tools/vision_reader/README.md) |

The page scripts of a feature are in the folder with the same name in `app/frontend/features/`. The home screen has a folder there too, `app/frontend/features/home/`.

## How these pages are built

A feature's main page has the name of its folder, with a hyphen for each underscore. It says first what the student gets, and then answers the same eight questions in a table called "At a glance". The rest of the page explains only what the table and the code do not show. `tests/architecture/test_documents.py` checks that every folder in `app/features/` and the research have such a page with a complete table. It also checks that every link and every named path exists.

To add a feature, follow [Add a feature](../how-to/add-a-feature.md).
