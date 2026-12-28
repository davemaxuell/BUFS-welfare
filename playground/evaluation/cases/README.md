# Student question cases

These 40 cases are questions a BUFS student might send the assistant, written to find where it fails. Each JSON file is one [`EvaluationCase`](../schemas.py). The questions are worded the way students type, in Korean, English or both, with slang, abbreviations and typos. They avoid notice titles, board names and office names that a student would not know.

## Run a case

Send only `case.student_message(turn)`, starting at turn 1. A case with several messages is one conversation. Send turn 2 as a follow-up in the same conversation after the service has answered turn 1. No assistant reply is scripted.

Keep `evaluation_intent`, the labels and [author-sources.md](author-sources.md) out of the assistant's prompt.

## Fields

| Field | Content |
| --- | --- |
| `id` | Category prefix and number, such as `sc-03`. Stable across builds. |
| `language` | `ko`, `en` or `mixed` |
| `category` | `academics_registration`, `scholarships_tuition`, `dormitory_campus_life`, `transportation`, `international_students`, `graduation_employment` or `notices_attachments_forms` |
| `difficulty` | The level (`simple`, `moderate` or `complex`), then any question types: `ambiguous`, `multi-part`, `time-sensitive`, `follow-up`, `potentially-unanswerable` |
| `messages` | The student's turns |
| `evaluation_intent` | The date the student asks, what the case tests, what a good answer does and the red flags |

`evaluation_intent` is prose for a human or model reviewer. It describes behaviour, such as "checks the course list against later corrections", and holds no answer key and no keyword rules. Reference answers come from separate verification.

## Coverage

| Category | ko | en | mixed | Total |
| --- | ---: | ---: | ---: | ---: |
| Academics and registration | 3 | 2 | 1 | 6 |
| Scholarships and tuition | 3 | 1 | 2 | 6 |
| Dormitory and campus life | 4 | 1 | 1 | 6 |
| Transportation | 2 | 2 | 1 | 5 |
| International students | 1 | 4 | 1 | 6 |
| Graduation and employment | 3 | 1 | 1 | 5 |
| Notices, attachments and forms | 4 | 1 | 1 | 6 |
| **Total** | **20** | **12** | **8** | **40** |

By level there are 9 simple, 24 moderate and 7 complex cases. By type, 19 are time-sensitive, 13 multi-part, 6 follow-up, 5 ambiguous and 5 potentially unanswerable. A case can have several types, and 9 have none.

## Where the cases come from

19 cases reuse scenarios from the earlier BUFS student audit in `C:\Users\user\Desktop\BUFS\docs\student-audit`. Those scenarios exposed real failures of the previous assistant. Examples are a university-wide exam rule applied to a department with its own, another cohort's credit limit, a disability request sent to International Affairs, and a bus ID requirement "confirmed" from a passage that never mentions ID. Their wording was rewritten for this set.

The other 21 come from notices posted on bufs.ac.kr in November and December 2026. They cover the winter session, outside scholarships, work-study rounds, degree deferral, leave of absence, locker return and the vacation cafeteria. Many of these notices publish their content only as images, scanned PDFs, HWP or HWPX files or ZIPs of forms. Some contain traps found while writing:
- an attachment contradicted by a correction in the notice body (`nt-01`)
- attachment labels that do not match the file names (`nt-02`)
- a deadline printed with the wrong year (`sc-01`)
- several recruitment rounds of which only the latest counts (`sc-03`)
- a restriction that had already been lifted (`nt-05`)

## Dates

Every case is asked on Sunday 20 December 2026, during the winter break. The 19 time-sensitive cases change their correct answer as deadlines pass. Grade checking closes on 23 December, the 협성 scholarship on 4 January, the 중구 scholarship on 8 January and the joint bachelor's-master's application on 15 January 2027. Run these cases soon, or judge them against references researched for the actual run date.

## Reference verification

Research each case independently from official public sources first. [author-sources.md](author-sources.md) records what the case author found, with URLs and the date each was checked. Read it only after recording your own references, then compare. A disagreement between the two is a genuine uncertainty to report.
