# Old and new places

Where each file of the project stood before 29 December 2026, and where it is now. A program followed every file through the steps of the restructuring. A row with a folder means that everything in it moved together under the same names. A file with several new places was taken apart.

The old layout had one folder `playground/` with the server, the page and the tests, a folder `design/` with the documents, and a checkout of browser-use whose settings the app used.

## The most important ones

| Before | Now |
| --- | --- |
| `playground/start.bat` | `start.bat` |
| `playground/server.py` | `app/main.py` (addresses, start), `app/core/web_policy.py` (cookie, origin, content policy), `app/research/run.py` (one question from start to end), `app/features/chat/routes.py`, and `routes.py` of notices, academic calendar and profile |
| `playground/runs.py`, `playground/conversations.py` | `app/features/chat/`, with the queue in `app/core/queue.py` and the database in `app/core/database.py` |
| `playground/research_*.py`, `playground/goals.py`, `playground/evidence.py` | `app/research/` |
| `playground/notices/` | `app/features/notices/` |
| `playground/student_portal/` | `app/features/student_portal/`, `app/features/timetable/`, `app/core/sessions/`, `app/core/browser/` |
| `playground/eclass/` | `app/features/eclass/` |
| `playground/my_library/` | `app/features/library/` |
| `playground/document_reader/`, `web_tools/`, `vision_reader/` | `app/tools/` |
| `playground/static/` | `app/frontend/` |
| `playground/test_*.py` | `tests/` |
| `playground/evaluation/`, `playground/evaluate*.py` | `evaluation/` |
| `design/` | `docs/` |
| `browser-use/.env` | `.env` |
| `playground/data/` | `data/` |
| `browser-use/` | `third_party/browser-use/`. The app does not need it any more. |

## The start commands

| Before | Now |
| --- | --- |
| `playground\start.bat` | `start.bat` |
| `uv run --project ..\browser-use python server.py`, in `playground/` | `uv run python -m app.main`, in the project folder |
| `python -m notices` | `uv run python -m app.features.notices` |
| `python -m evaluation`, `evaluate.py`, `evaluate_search.py`, `evaluate_recovery.py` | `uv run python -m evaluation`, `uv run python -m evaluation.search`, `uv run python -m evaluation.recovery` |
| `python -m research_inspector` | `uv run python -m scripts.research_inspector` |
| `python check_majors.py` | `uv run python -m scripts.check_majors` |

## The server

| Before | Now |
| --- | --- |
| `playground/.gitignore` | `.gitignore` |
| `playground/README.md` | `README.md`, `docs/how-to/run-locally.md`, `docs/how-to/host.md`, `docs/architecture/http-api.md`, `docs/architecture/settings-and-limits.md` |
| `playground/academic_calendar.py` | `app/features/academic_calendar/academic.py` |
| `playground/answer_images.py` | `app/research/evidence/answer_images.py` |
| `playground/conversations.py` | `app/features/chat/conversations.py`, `app/research/question.py`, `app/features/profile/store.py`, `app/core/database.py` |
| `playground/document_reader/.gitignore` | `app/tools/document_reader/.gitignore` |
| `playground/document_reader/DESIGN.md` | `app/tools/document_reader/DESIGN.md` |
| `playground/document_reader/README.md` | `app/tools/document_reader/README.md` |
| `playground/document_reader/__init__.py` | `app/tools/document_reader/__init__.py` |
| `playground/document_reader/_kordoc.py` | `app/tools/document_reader/_kordoc.py` |
| `playground/document_reader/_model.py` | `app/tools/document_reader/_model.py` |
| `playground/document_reader/_pdf.py` | `app/tools/document_reader/_pdf.py` |
| `playground/document_reader/_pptx.py` | `app/tools/document_reader/_pptx.py` |
| `playground/document_reader/_sniff.py` | `app/tools/document_reader/_sniff.py` |
| `playground/document_reader/_xlsx.py` | `app/tools/document_reader/_xlsx.py` |
| `playground/document_reader/node/` | `app/tools/document_reader/node/` |
| `playground/document_reader/requirements.txt` | `pyproject.toml` |
| `playground/eclass/.dockerignore` | `infrastructure/docker/eclass/Dockerfile.dockerignore` |
| `playground/eclass/Dockerfile` | `infrastructure/docker/browser/Dockerfile` (the common base) and `infrastructure/docker/eclass/Dockerfile` |
| `playground/eclass/__init__.py` | `app/features/eclass/__init__.py` |
| `playground/eclass/assistant.py` | `app/features/eclass/assistant.py` |
| `playground/eclass/board.py` | `app/features/eclass/board.py` |
| `playground/eclass/bridge.py` | `app/features/eclass/bridge.py` |
| `playground/eclass/dates.py` | `app/features/eclass/dates.py` |
| `playground/eclass/demo.py` | `app/features/eclass/demo.py` |
| `playground/eclass/flow.py` | `app/features/eclass/flow.py` |
| `playground/eclass/hiding.py` | `app/features/eclass/hiding.py` |
| `playground/eclass/inside.py` | `app/features/eclass/container/inside.py` |
| `playground/eclass/markup.py` | `app/features/eclass/container/markup.py` |
| `playground/eclass/own.py` | `app/features/eclass/container/own.py` |
| `playground/eclass/papers.py` | `app/features/eclass/papers.py` |
| `playground/eclass/policy.json` | `app/features/eclass/container/policy.json` |
| `playground/eclass/requirements.txt` | `app/core/browser/container/requirements.txt` |
| `playground/eclass/rooms.py` | `app/features/eclass/rooms.py` |
| `playground/eclass/shapes.py` | `app/features/eclass/container/shapes.py` |
| `playground/eclass/site.py` | `app/features/eclass/container/site.py` and `app/core/browser/container/reads.py` |
| `playground/eclass/window.py` | `app/features/eclass/container/window.py` and `app/core/browser/container/window.py` |
| `playground/eclass/words.py` | `app/features/eclass/words.py` |
| `playground/eclass/worker.py` | `app/features/eclass/container/worker.py` |
| `playground/evidence.py` | `app/research/evidence/checks.py` |
| `playground/goals.py` | `app/research/agents/goals.py` |
| `playground/korean_holidays.py` | `app/features/academic_calendar/holidays.py` |
| `playground/leads.py` | `app/research/search/leads.py` |
| `playground/library_site.py` | `app/tools/public_sites/library.py` |
| `playground/model.py` | `app/core/ai/model.py` |
| `playground/my_library/Dockerfile` | `infrastructure/docker/library/Dockerfile`, written again on the common base image |
| `playground/my_library/__init__.py` | `app/features/library/__init__.py` |
| `playground/my_library/bridge.py` | `app/features/library/bridge.py` |
| `playground/my_library/demo.py` | `app/features/library/demo.py` |
| `playground/my_library/flow.py` | `app/features/library/flow.py` |
| `playground/my_library/policy.json` | `app/features/library/container/policy.json` |
| `playground/my_library/shapes.py` | `app/features/library/container/shapes.py` |
| `playground/my_library/site.py` | `app/features/library/container/site.py` |
| `playground/my_library/window.py` | `app/features/library/container/window.py` |
| `playground/my_library/worker.py` | `app/features/library/container/worker.py` |
| `playground/notices/` | `app/features/notices/` |
| `playground/profiles.py` | `app/features/profile/profiles.py` |
| `playground/public_search.py` | `app/research/search/public_search.py` |
| `playground/reader_events.py` | `app/tools/reader_events.py` (what the agent's Python writes) and `app/research/evidence/reader_log.py` (what the server reads) |
| `playground/research_memory.py` | `app/research/memory/notes.py` |
| `playground/research_progress.py` | `app/research/agents/progress.py` |
| `playground/research_team.py` | `app/research/agents/team.py` |
| `playground/research_updates.py` | `app/research/memory/updates.py` |
| `playground/resources.py` | `app/research/limits.py` |
| `playground/runs.py` | `app/features/chat/runs.py`, `app/core/queue.py`, `app/research/events.py` |
| `playground/scope_replies.py` | `app/research/agents/scope_replies.py` |
| `playground/server.py` | `app/main.py` (addresses, start), `app/core/web_policy.py` (cookie, origin, content policy), `app/research/run.py` (one question from start to end), `app/features/chat/routes.py`, and `routes.py` of notices, academic calendar and profile |
| `playground/source_directory.py` | `app/research/search/source_directory.py` |
| `playground/sources.py` | `app/tools/public_sites/sources.py` |
| `playground/start.bat` | `start.bat` |
| `playground/student_portal/__init__.py` | `app/features/student_portal/__init__.py` |
| `playground/student_portal/access.py` | `app/features/timetable/access.py` and `app/core/sessions/wire.py` |
| `playground/student_portal/answers.py` | `app/features/timetable/answers.py` |
| `playground/student_portal/api.py` | `app/core/sessions/api.py`, `app/features/timetable/commands.py`, `app/features/student_portal/commands.py` |
| `playground/student_portal/calendars.json` | `app/features/timetable/calendars.json` |
| `playground/student_portal/calendars.py` | `app/features/timetable/calendars.py` |
| `playground/student_portal/demo.py` | `app/features/timetable/demo.py` |
| `playground/student_portal/language.py` | `app/features/timetable/language.py` and `app/core/ai/private_gemini.py` |
| `playground/student_portal/records/.dockerignore` | `infrastructure/docker/student_portal/Dockerfile.dockerignore` |
| `playground/student_portal/records/Dockerfile` | `infrastructure/docker/student_portal/Dockerfile` |
| `playground/student_portal/records/__init__.py` | `app/features/student_portal/container/__init__.py` |
| `playground/student_portal/records/boundary.py` | `app/features/student_portal/container/boundary.py` and `app/core/sessions/failures.py` |
| `playground/student_portal/records/bridge.py` | `app/features/student_portal/bridge.py` and `app/core/browser/bridge.py` |
| `playground/student_portal/records/catalog.py` | `app/features/student_portal/container/catalog.py` |
| `playground/student_portal/records/display/.gitignore` | `app/core/browser/display/.gitignore` |
| `playground/student_portal/records/display/index.html` | `app/core/browser/display/index.html` |
| `playground/student_portal/records/display/package-lock.json` | `app/core/browser/display/package-lock.json` |
| `playground/student_portal/records/display/package.json` | `app/core/browser/display/package.json` |
| `playground/student_portal/records/display/policy.json` | `app/features/student_portal/container/policy.json` |
| `playground/student_portal/records/display/seccomp.json` | `infrastructure/docker/seccomp.json` |
| `playground/student_portal/records/display/touch.js` | `app/core/browser/display/touch.js` |
| `playground/student_portal/records/display/typing.js` | `app/core/browser/display/typing.js` |
| `playground/student_portal/records/display/viewer.js` | `app/core/browser/display/viewer.js` |
| `playground/student_portal/records/dom/` | `app/features/student_portal/container/dom/` |
| `playground/student_portal/records/examples.py` | `app/features/student_portal/demo/examples.py` |
| `playground/student_portal/records/figures.py` | `app/core/figures.py` |
| `playground/student_portal/records/files.py` | `app/features/student_portal/files.py` and `app/tools/document_lines.py` |
| `playground/student_portal/records/handbook.py` | `app/features/student_portal/container/handbook.py` |
| `playground/student_portal/records/hands.py` | `app/features/student_portal/container/hands.py` |
| `playground/student_portal/records/hatch.py` | `app/features/student_portal/container/hatch.py` |
| `playground/student_portal/records/live.py` | `app/features/student_portal/container/live.py` and `app/core/browser/container/window.py` |
| `playground/student_portal/records/overview.py` | `app/features/student_portal/overview.py` |
| `playground/student_portal/records/reasoning.py` | `app/features/student_portal/reasoning.py` |
| `playground/student_portal/records/requirements.txt` | `app/features/student_portal/container/requirements.txt` |
| `playground/student_portal/records/research.py` | `app/features/student_portal/research.py` |
| `playground/student_portal/records/screen.py` | `app/features/student_portal/container/screen.py` |
| `playground/student_portal/records/simulation.py` | `app/features/student_portal/demo/simulation.py` |
| `playground/student_portal/records/view.py` | `app/features/student_portal/container/view.py` and `app/core/personal_data.py` |
| `playground/student_portal/records/viewer.py` | `app/core/browser/viewer.py` and `app/features/student_portal/routes.py` |
| `playground/student_portal/records/window.py` | `app/features/student_portal/container/window.py` |
| `playground/student_portal/records/worker.py` | `app/features/student_portal/container/worker.py` |
| `playground/student_portal/records/workflow.py` | `app/features/student_portal/workflow.py` |
| `playground/student_portal/sessions.py` | `app/core/sessions/connections.py` |
| `playground/student_portal/timetable.py` | `app/features/timetable/timetable.py` and `app/core/clock.py` |
| `playground/student_portal/visit.py` | `app/core/sessions/visit.py` |
| `playground/syllabus_site.py` | `app/tools/public_sites/syllabus.py` |
| `playground/university-websites.json` | `app/research/search/university-websites.json` |
| `playground/vision_reader/DESIGN.md` | `app/tools/vision_reader/DESIGN.md` |
| `playground/vision_reader/README.md` | `app/tools/vision_reader/README.md` |
| `playground/vision_reader/__init__.py` | `app/tools/vision_reader/__init__.py` |
| `playground/vision_reader/_reader.py` | `app/tools/vision_reader/_reader.py` |
| `playground/vision_reader/_tiles.py` | `app/tools/vision_reader/tiles.py` |
| `playground/vision_reader/_tool.py` | `app/tools/vision_reader/_tool.py` |
| `playground/web_tools/` | `app/tools/web_tools/` |

## The page

| Before | Now |
| --- | --- |
| `playground/static/academic-calendar.css` | `app/frontend/features/academic_calendar/academic-calendar.css` |
| `playground/static/academic-calendar.js` | `app/frontend/features/academic_calendar/academic-calendar.js` |
| `playground/static/answer-view.css` | `app/frontend/features/chat/answer-view.css` |
| `playground/static/answer-view.js` | `app/frontend/features/chat/answer-view.js` |
| `playground/static/app.css` | `app/frontend/styles/app.css` |
| `playground/static/art/` | `docs/assets/art/` |
| `playground/static/assets/` | `app/frontend/assets/` |
| `playground/static/closing-soon.css` | `app/frontend/features/home/closing-soon.css` |
| `playground/static/closing-soon.js` | `app/frontend/features/home/closing-soon.js` |
| `playground/static/eclass.css` | `app/frontend/features/eclass/eclass.css` |
| `playground/static/eclass.js` | `app/frontend/features/eclass/eclass.js` |
| `playground/static/fonts/` | `app/frontend/assets/fonts/` |
| `playground/static/form-window.css` | `app/frontend/features/student_portal/form-window.css` |
| `playground/static/form-window.js` | `app/frontend/features/student_portal/form-window.js` |
| `playground/static/index.html` | `app/frontend/index.html` |
| `playground/static/my-library.css` | `app/frontend/features/library/my-library.css` |
| `playground/static/my-library.js` | `app/frontend/features/library/my-library.js` |
| `playground/static/picker.css` | `app/frontend/components/picker.css` |
| `playground/static/picker.js` | `app/frontend/components/picker.js` |
| `playground/static/playground.css` | `app/frontend/styles/student-page.css` |
| `playground/static/playground.js` | `app/frontend/start.js` and 15 scripts in `app/frontend/components/` and `app/frontend/features/` |
| `playground/static/portal-display.LICENSE.txt` | `app/frontend/components/sign_in/portal-display.LICENSE.txt` |
| `playground/static/portal-display.js` | `app/frontend/components/sign_in/portal-display.js` |
| `playground/static/portal-files.js` | `app/frontend/features/student_portal/portal-files.js` |
| `playground/static/portal.css` | `app/frontend/components/sign_in/portal.css`, `app/frontend/features/timetable/timetable.css` and `app/frontend/features/student_portal/student-records.css` |
| `playground/static/portal.js` | `app/frontend/components/sign_in/portal.js` (the window and the session) and `app/frontend/features/timetable/timetable.js` |
| `playground/static/private-card.css` | `app/frontend/components/sign_in/private-card.css` |
| `playground/static/private-card.js` | `app/frontend/components/sign_in/private-card.js` |
| `playground/static/profile-choices.js` | `app/frontend/features/profile/profile-choices.js` |
| `playground/static/record-parts.js` | `app/frontend/features/student_portal/record-parts.js` |
| `playground/static/student-records.js` | `app/frontend/features/student_portal/student-records.js` |
| `playground/static/trace.css` | `app/frontend/features/research/trace.css` |
| `playground/static/trace.js` | `app/frontend/features/research/trace.js` |
| `playground/static/wait-progress.css` | `app/frontend/features/chat/wait-progress.css` |
| `playground/static/wait-progress.js` | `app/frontend/features/chat/wait-progress.js` |

## Evaluation and tools for developers

| Before | Now |
| --- | --- |
| `playground/check_majors.py` | `scripts/check_majors.py` |
| `playground/evaluate.py` | `evaluation/cli.py` |
| `playground/evaluate_recovery.py` | `evaluation/recovery.py` |
| `playground/evaluate_search.py` | `evaluation/search.py` |
| `playground/evaluation/README.md` | `evaluation/README.md` |
| `playground/evaluation/__init__.py` | `evaluation/__init__.py` |
| `playground/evaluation/audit.py` | `evaluation/audit.py` |
| `playground/evaluation/batch.py` | `evaluation/batch.py` |
| `playground/evaluation/cases/` | `evaluation/cases/` |
| `playground/evaluation/compare.py` | `evaluation/compare.py` |
| `playground/evaluation/loader.py` | `evaluation/loader.py` |
| `playground/evaluation/metrics.py` | `evaluation/metrics.py` |
| `playground/evaluation/portal_classes.py` | `tests/support/portal_classes.py` |
| `playground/evaluation/portal_gemini.py` | `evaluation/portal_gemini.py` |
| `playground/evaluation/portal_menus.py` | `evaluation/portal_menus.py` |
| `playground/evaluation/portal_research.py` | `evaluation/portal_research.py` |
| `playground/evaluation/record_cases.jsonl` | `evaluation/record_cases.jsonl` |
| `playground/evaluation/record_holdout.jsonl` | `evaluation/record_holdout.jsonl` |
| `playground/evaluation/recorder.py` | `evaluation/recorder.py` |
| `playground/evaluation/records.py` | `evaluation/records.py` |
| `playground/evaluation/reports.py` | `evaluation/reports.py` |
| `playground/evaluation/runner.py` | `evaluation/runner.py` |
| `playground/evaluation/schemas.py` | `evaluation/schemas.py` |
| `playground/evaluation/timetable.py` | `evaluation/timetable.py` |
| `playground/evaluation/timetable_intents.jsonl` | `evaluation/timetable_intents.jsonl` |
| `playground/recovery_cases.py` | `evaluation/campus.py` |
| `playground/research_inspector/README.md` | `scripts/research_inspector/README.md` |
| `playground/research_inspector/__init__.py` | `scripts/research_inspector/__init__.py` |
| `playground/research_inspector/__main__.py` | `scripts/research_inspector/__main__.py` |
| `playground/research_inspector/app.py` | `scripts/research_inspector/app.py` |
| `playground/research_inspector/explain.py` | `scripts/research_inspector/explain.py` |
| `playground/research_inspector/inspection.py` | `scripts/research_inspector/inspection.py` |
| `playground/research_inspector/static/` | `scripts/research_inspector/static/` |

## Documents

| Before | Now |
| --- | --- |
| `design/answer-presentation.md` | `docs/features/answers.md` |
| `design/answer-presentation/` | `docs/archive/answer-presentation/` |
| `design/answer-quality.md` | `docs/decisions/answer-quality.md` |
| `design/architecture.html` | `docs/archive/architecture.html` |
| `design/architecture.md` | `docs/architecture/overview.md`, written again |
| `design/block-2b-review.md` | `docs/archive/evaluation/block-2b-review.md` |
| `design/block-6-access.md` | `docs/features/student-portal-privacy.md` |
| `design/block-6-workflow.svg` | `docs/assets/private-lookup.svg` |
| `design/block-6.md` | `docs/features/student-portal.md` |
| `design/block-6/` | `docs/archive/block-6/` |
| `design/block-6g.md` | `docs/features/student-portal-sign-in.md` |
| `design/block-6i.md` | `docs/features/student-portal-lookup.md` |
| `design/block-6j.md` | `docs/features/student-portal-recovery.md` |
| `design/build-history.md` | `docs/archive/build-history.md` |
| `design/eclass.md` | `docs/features/eclass.md` |
| `design/history/service-workflow-2026-12-19.svg` | `docs/archive/service-workflow-2026-12-19.svg` |
| `design/history/service-workflow-2026-12-20.svg` | `docs/archive/service-workflow-2026-12-20.svg` |
| `design/library.md` | `docs/features/library.md` |
| `design/live-pilot-4d.md` | `docs/archive/evaluation/live-pilot-4d.md` |
| `design/live-pilot-4f.md` | `docs/archive/evaluation/live-pilot-4f.md` |
| `design/live-pilot-4h.md` | `docs/archive/evaluation/live-pilot-4h.md` |
| `design/live-pilot.md` | `docs/archive/evaluation/live-pilot.md` |
| `design/notices.md` | `docs/decisions/notice-service.md` |
| `design/portal-access.md` | `docs/features/student-portal-access.md` |
| `design/recovery-evaluation.md` | `docs/archive/evaluation/recovery-evaluation.md` |
| `design/research-awareness.md` | `docs/decisions/research-awareness.md` |
| `design/research-decisions.md` | `docs/decisions/research-decisions.md` |
| `design/research-evaluation.md` | `docs/archive/evaluation/research-evaluation.md` |
| `design/research-recovery.md` | `docs/decisions/research-recovery.md` |
| `design/research-team.md` | `docs/decisions/research-team.md` |
| `design/run-reliability.md` | `docs/features/research-reliability.md` |
| `design/search-evaluation.md` | `docs/archive/evaluation/search-evaluation.md` |
| `design/service-workflow.svg` | `docs/assets/service-workflow.svg` |
| `design/student-portal.md` | `docs/features/student-portal-menus.md` |
| `design/student-records.md` | `docs/how-to/student-records.md` |

## Settings of the project

| Before | Now |
| --- | --- |
| `browser-use/pyproject.toml` | `pyproject.toml` holds what the app had added to it. The changed file stays in `third_party/browser-use/` |
| `browser-use/uv.lock` | `uv.lock`, made for this project alone |

## Tests

| Before | Now |
| --- | --- |
| `playground/answer_view_tests/` | `tests/features/chat/answer_view/` |
| `playground/conftest.py` | `tests/conftest.py` |
| `playground/document_reader/fixtures/` | `tests/tools/fixtures/documents/` |
| `playground/evaluation/fixtures/library/practice.py` | `tests/support/practice/library.py` |
| `playground/evaluation/fixtures/portal/assessment.html` | `app/features/student_portal/demo/pages/assessment.html` |
| `playground/evaluation/fixtures/portal/classes.html` | `app/features/student_portal/demo/pages/classes.html` |
| `playground/evaluation/fixtures/portal/evaluation.html` | `tests/support/practice/pages/evaluation.html` |
| `playground/evaluation/fixtures/portal/explorer.html` | `tests/support/practice/pages/explorer.html` |
| `playground/evaluation/fixtures/portal/home.html` | `app/features/student_portal/demo/pages/home.html` |
| `playground/evaluation/fixtures/portal/inquiry.html` | `tests/support/practice/pages/inquiry.html` |
| `playground/evaluation/fixtures/portal/journey.html` | `app/features/student_portal/demo/pages/journey.html` |
| `playground/evaluation/fixtures/portal/period-result.html` | `app/features/student_portal/demo/pages/period-result.html` |
| `playground/evaluation/fixtures/portal/period.html` | `app/features/student_portal/demo/pages/period.html` |
| `playground/evaluation/fixtures/portal/practice.py` | `tests/support/practice/portal.py` |
| `playground/evaluation/fixtures/portal/printed.html` | `tests/support/practice/pages/printed.html` |
| `playground/evaluation/fixtures/portal/redraw.html` | `tests/support/practice/pages/redraw.html` |
| `playground/evaluation/fixtures/portal/report.html` | `app/features/student_portal/demo/pages/report.html` |
| `playground/evaluation/fixtures/portal/sections.html` | `app/features/student_portal/demo/pages/sections.html` |
| `playground/evaluation/fixtures/portal/sheets.html` | `tests/support/practice/pages/sheets.html` |
| `playground/research_inspector/` | `tests/scripts/` |
| `playground/test_academic_calendar.py` | `tests/features/academic_calendar/test_academic_calendar.py` |
| `playground/test_academic_calendar_ui.py` | `tests/e2e/academic_calendar/test_academic_calendar_ui.py` |
| `playground/test_answer_actions_ui.py` | `tests/e2e/chat/test_answer_actions_ui.py` |
| `playground/test_answer_images.py` | `tests/features/chat/test_answer_images.py` |
| `playground/test_answer_integration.py` | `tests/e2e/chat/test_answer_integration.py` |
| `playground/test_answer_profile.py` | `tests/features/profile/test_answer_profile.py` |
| `playground/test_answer_profile_ui.py` | `tests/e2e/profile/test_answer_profile_ui.py` |
| `playground/test_answer_view.py` | `tests/features/chat/test_answer_view.py` |
| `playground/test_class_lookup.py` | `tests/features/student_portal/test_class_lookup.py` |
| `playground/test_closing_soon_ui.py` | `tests/e2e/notices/test_closing_soon_ui.py` |
| `playground/test_conversations.py` | `tests/features/chat/test_conversations.py` |
| `playground/test_document_reader.py` | `tests/tools/test_document_reader.py` |
| `playground/test_eclass_assistant.py` | `tests/features/eclass/test_eclass_assistant.py` |
| `playground/test_eclass_board.py` | `tests/features/eclass/test_eclass_board.py` |
| `playground/test_eclass_dates.py` | `tests/features/eclass/test_eclass_dates.py` |
| `playground/test_eclass_flow.py` | `tests/features/eclass/test_eclass_flow.py` |
| `playground/test_eclass_inside.py` | `tests/features/eclass/test_eclass_inside.py` |
| `playground/test_eclass_papers.py` | `tests/features/eclass/test_eclass_papers.py` |
| `playground/test_eclass_site.py` | `tests/features/eclass/test_eclass_site.py` |
| `playground/test_eclass_ui.py` | `tests/e2e/eclass/test_eclass_ui.py` |
| `playground/test_eclass_window.py` | `tests/features/eclass/test_eclass_window.py` |
| `playground/test_evaluate_search.py` | `tests/evaluation/test_evaluate_search.py` |
| `playground/test_evaluation_audit.py` | `tests/evaluation/test_evaluation_audit.py` |
| `playground/test_evaluation_batch.py` | `tests/evaluation/test_evaluation_batch.py` |
| `playground/test_evaluation_cli.py` | `tests/evaluation/test_evaluation_cli.py` |
| `playground/test_evaluation_compare.py` | `tests/evaluation/test_evaluation_compare.py` |
| `playground/test_evaluation_contracts.py` | `tests/evaluation/test_evaluation_contracts.py` |
| `playground/test_evaluation_loader.py` | `tests/evaluation/test_evaluation_loader.py` |
| `playground/test_evaluation_metrics.py` | `tests/evaluation/test_evaluation_metrics.py` |
| `playground/test_evaluation_recorder.py` | `tests/evaluation/test_evaluation_recorder.py` |
| `playground/test_evaluation_runner.py` | `tests/evaluation/test_evaluation_runner.py` |
| `playground/test_evidence.py` | `tests/research/test_evidence.py` |
| `playground/test_form_picture.py` | `tests/integration/test_form_picture.py` |
| `playground/test_form_window.py` | `tests/e2e/student_portal/test_form_window.py` |
| `playground/test_goals.py` | `tests/research/test_goals.py` |
| `playground/test_korean_holidays.py` | `tests/features/academic_calendar/test_korean_holidays.py` |
| `playground/test_library_site.py` | `tests/tools/test_library_site.py` |
| `playground/test_library_ui.py` | `tests/e2e/library/test_library_ui.py` |
| `playground/test_my_library_container.py` | `tests/integration/test_my_library_container.py` |
| `playground/test_my_library_flow.py` | `tests/features/library/test_my_library_flow.py` |
| `playground/test_my_library_site.py` | `tests/features/library/test_my_library_site.py` |
| `playground/test_my_library_window.py` | `tests/features/library/test_my_library_window.py` |
| `playground/test_notice_filter_ui.py` | `tests/e2e/notices/test_notice_filter_ui.py` |
| `playground/test_notice_limits_ui.py` | `tests/e2e/notices/test_notice_limits_ui.py` |
| `playground/test_notice_match.py` | `tests/features/notices/test_notice_match.py` |
| `playground/test_notice_match_ui.py` | `tests/e2e/notices/test_notice_match_ui.py` |
| `playground/test_notices.py` | `tests/features/notices/test_notices.py` |
| `playground/test_picker_ui.py` | `tests/e2e/profile/test_picker_ui.py` |
| `playground/test_portal_answers.py` | `tests/features/student_portal/test_portal_answers.py` |
| `playground/test_portal_card.py` | `tests/e2e/student_portal/test_portal_card.py` |
| `playground/test_portal_container.py` | `tests/integration/test_portal_container.py` |
| `playground/test_portal_controls.py` | `tests/features/student_portal/test_portal_controls.py` |
| `playground/test_portal_dialogue.py` | `tests/features/student_portal/test_portal_dialogue.py` |
| `playground/test_portal_files.py` | `tests/features/student_portal/test_portal_files.py` |
| `playground/test_portal_form_records.py` | `tests/features/student_portal/test_portal_form_records.py` |
| `playground/test_portal_form_safety.py` | `tests/features/student_portal/test_portal_form_safety.py` |
| `playground/test_portal_forms.py` | `tests/features/student_portal/test_portal_forms.py` |
| `playground/test_portal_hatch.py` | `tests/features/student_portal/test_portal_hatch.py` |
| `playground/test_portal_network.py` | `tests/features/student_portal/test_portal_network.py` |
| `playground/test_portal_overview.py` | `tests/features/student_portal/test_portal_overview.py` |
| `playground/test_portal_page.py` | `tests/features/student_portal/test_portal_page.py` |
| `playground/test_portal_research.py` | `tests/features/student_portal/test_portal_research.py` |
| `playground/test_portal_typed.py` | `tests/features/student_portal/test_portal_typed.py` |
| `playground/test_portal_typing.py` | `tests/integration/test_portal_typing.py` |
| `playground/test_portal_view.py` | `tests/features/student_portal/test_portal_view.py` |
| `playground/test_private_answers.py` | `tests/features/timetable/test_private_answers.py` |
| `playground/test_private_api.py` | `tests/core/test_private_api.py` |
| `playground/test_private_calendars.py` | `tests/features/timetable/test_private_calendars.py` |
| `playground/test_private_language.py` | `tests/features/timetable/test_private_language.py` |
| `playground/test_private_offer.py` | `tests/research/test_private_offer.py` |
| `playground/test_private_records.py` | `tests/features/student_portal/test_private_records.py` |
| `playground/test_private_sessions.py` | `tests/core/test_private_sessions.py` |
| `playground/test_private_timetable.py` | `tests/features/timetable/test_private_timetable.py` |
| `playground/test_private_ui.py` | `tests/e2e/timetable/test_private_ui.py` |
| `playground/test_profile.py` | `tests/features/profile/test_profile.py` |
| `playground/test_profile_ui.py` | `tests/e2e/profile/test_profile_ui.py` |
| `playground/test_public_search.py` | `tests/research/test_public_search.py` |
| `playground/test_reader_integration.py` | `tests/integration/test_reader_integration.py` |
| `playground/test_recent_chats_ui.py` | `tests/e2e/chat/test_recent_chats_ui.py` |
| `playground/test_record_ui.py` | `tests/e2e/student_portal/test_record_ui.py` |
| `playground/test_record_window.py` | `tests/features/student_portal/test_record_window.py` |
| `playground/test_recovery.py` | `tests/evaluation/test_recovery.py` |
| `playground/test_research_memory.py` | `tests/research/test_research_memory.py` |
| `playground/test_research_progress.py` | `tests/research/test_research_progress.py` |
| `playground/test_research_team.py` | `tests/research/test_research_team.py` |
| `playground/test_run_limits.py` | `tests/research/test_run_limits.py` |
| `playground/test_run_queue.py` | `tests/features/chat/test_run_queue.py` |
| `playground/test_saved_notices_ui.py` | `tests/e2e/notices/test_saved_notices_ui.py` |
| `playground/test_side_menu_ui.py` | `tests/e2e/chat/test_side_menu_ui.py` |
| `playground/test_source_directory.py` | `tests/research/test_source_directory.py` |
| `playground/test_sources.py` | `tests/tools/test_sources.py` |
| `playground/test_syllabus_site.py` | `tests/tools/test_syllabus_site.py` |
| `playground/test_vision_reader.py` | `tests/tools/test_vision_reader.py` |
| `playground/test_web_handoff.py` | `tests/integration/test_web_handoff.py` |
| `playground/test_web_tools.py` | `tests/tools/test_web_tools.py` |
| `playground/web_tools/fixtures/` | `tests/tools/fixtures/web/` |

## What stays outside Git

| Before | Now |
| --- | --- |
| `output/` | `output/`. The JSON files that a document cites were copied to `docs/archive/evaluation/evidence/`. |
| `tmp/` | `output/experiments/`. The recordings that a test reads were copied to `evaluation/recordings/`. |
| `research_notes/` | `docs/research/private/` |
| `reports/BUFS library student services.md` | `docs/research/library-student-services.md` |
| `.audit/` | `docs/archive/work-logs/` |
