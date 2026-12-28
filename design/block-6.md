# Block 6 · Student records on the web

[Interactive walkthrough](architecture.html#timetable) · [Student records](student-records.md) · [Session recovery](block-6j.md) · [Access and privacy](block-6-access.md)

**“How many credits do I still need?”** Ask in chat. Gemini suggests the report. Sign in on the BUFS page inside the private card. The agent resumes automatically. Gemini cites the evidence for its answer.

**“Where is my next class?”** Choose **Enter my timetable** to add weekly meetings. Check the day or the next class. Disconnect clears the private view.

![A fictional weekly timetable and calendar check in chat.](block-6-workflow.svg)

## What runs

| Stage | Behavior |
| --- | --- |
| [6A · Select](../playground/student_portal/access.py) | Bind one sample or a manually entered term to this session. |
| [6B · Connect](../playground/student_portal/sessions.py) | Confirm once. Reject replay, wrong tabs and late results. Expire after 15 idle minutes, one hour total or 60 turns. |
| [6C · Match](../playground/student_portal/timetable.py) | Match term, course, section and start. Show tied starts, online meetings and missing rooms explicitly. |
| [6D · Check dates](../playground/student_portal/calendars.json) | Use Seoul time and reviewed 2026–27 academic calendars. Separate exams and holidays. Show weekly slots when dates are uncertain. |
| [6E · Ask](../playground/student_portal/language.py) | Gemini interprets typed questions. Buttons skip inference and can interrupt a slow answer. |
| [6F · Evaluate](../playground/evaluation/timetable.py) | Measure Gemini against fictional timetables. The [earlier scores](../output/evaluation-verification/block-6/intent-final.json) predate the switch. |
| [6G · Web service](block-6g.md) | Run public research headlessly. Run [automatic report navigation](block-6i.md) in a temporary browser on the server. |

The optional timetable example uses fictional dates. Public searches in regular chat ask for confirmation and save the proposed calendar question.

[Block 6K](block-6g.md) connects the web card to BUFS. The [report dictionary](student-portal.md) describes the live graduation audit. The automated reader still needs a live comparison.
