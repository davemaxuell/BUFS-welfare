# Hide a kind of personal data

Personal data is replaced with a mark such as `[전화번호]` before a text goes to Gemini. There are two sets of rules, because the student portal and e-Class write such data in different ways. [Access and privacy](../features/student-portal-privacy.md) and [e-Class](../features/eclass.md) say what each card may show.

## Find the right place

| Where the data stands | File | Runs in |
| --- | --- | --- |
| Any page of the student portal, and public course plans | `PRIVATE` in [`app/core/personal_data.py`](../../app/core/personal_data.py) | The portal container and the server |
| Course plans and printed documents, where staff type their contacts by hand | `STAFF` in the same file | The portal container and the server |
| What the student types into the portal card | `withhold` in [`app/features/student_portal/container/view.py`](../../app/features/student_portal/container/view.py) | The server and the portal container |
| Facts beside a caption on a portal page, such as the birth date | `_CAPTIONS` in [`app/features/student_portal/container/view.py`](../../app/features/student_portal/container/view.py) | The portal container |
| Links, contacts and long numbers on e-Class | `VALUES` in [`app/features/eclass/hiding.py`](../../app/features/eclass/hiding.py) | The server |
| The student's own name, number and email on e-Class | [`app/features/eclass/container/own.py`](../../app/features/eclass/container/own.py) | The e-Class container |

The library card needs no such rule, because nothing about the loans goes to Gemini.

## Change it

1. Write the test first, with made-up values. Never copy real data into a test.

   | Rule | Test |
   | --- | --- |
   | Portal and course plans | `tests/features/student_portal/test_portal_view.py`, `tests/tools/test_syllabus_site.py` |
   | The student's own words in the portal card | `tests/features/student_portal/test_portal_typed.py` |
   | e-Class | `tests/features/eclass/test_eclass_papers.py`, `tests/features/eclass/test_eclass_site.py` |

2. Add the pattern. The patterns of `PRIVATE` and `STAFF` run one after another, so the order matters. Put a narrow pattern before a wide one.
3. Check what must stay visible. Dates, credits, amounts of money, course codes and room numbers look like personal numbers. A rule that hides them makes answers wrong. Add one such value to the test.
4. Restart the server after every change. If the file is in an image, raise its tag and build it too. A change without a new tag may never reach the students. [Change a container](change-a-container.md) shows how.

   | File | Image that needs a new tag |
   | --- | --- |
   | `app/core/personal_data.py`, `app/features/student_portal/container/view.py` | `bufs-portal` |
   | `app/features/eclass/container/own.py` | `bufs-eclass` |
   | `app/features/eclass/hiding.py` | None |

5. Run the tests.

   ```sh
   uv run pytest tests/features/student_portal tests/features/eclass tests/tools
   ```

A picture is not covered by any of these rules. When Gemini reads a picture of a file, it sees everything on it.
