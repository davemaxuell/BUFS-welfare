# Student profile

A student can save a few details, so that answers fit them.

## At a glance

| | |
| --- | --- |
| Purpose | Keep the details that a student chose to save, and give them to whoever answers that student. |
| Entry points | `GET /api/profile` calls `read_profile` and `PATCH /api/profile` calls `change_profile`, both in `app/features/profile/routes.py`. |
| Source files | `app/features/profile/profiles.py` holds the fields, their limits and `Profile.facts`, which leaves out the name.<br>`app/features/profile/store.py` saves one row for each student.<br>`app/features/profile/routes.py` receives the changes. |
| Frontend files | `app/frontend/features/profile/profile.js` is the window and the choices under an answer.<br>`app/frontend/features/profile/profile-choices.js` holds the majors, countries and languages.<br>`app/frontend/components/picker.js` and `picker.css` are the searchable field.<br>`app/frontend/assets/flags.webp` holds the flags. |
| Dependencies | `app/core/web_policy.py` for the cookie. The rows are in the database that `app/core/database.py` opens.<br>[Chat](chat.md), [research](research.md), [notices](notices.md) and the [student portal](student-portal.md) use the profile. |
| Configuration | No environment names. The lengths and counts of the fields are in `app/features/profile/profiles.py`. |
| Tests | `tests/features/profile/`.<br>`tests/e2e/profile/` needs Chrome. |
| Extension points | [Add a profile field](../how-to/add-a-profile-field.md) names every place that a new field touches. |

The profile groups study details, interests and language tests under separate headings. A [shared selection marker](../architecture/frontend.md#styles) shows the current choice in each group of single answers. Settings shows the interface language and dark mode first, with [developer mode](account.md#developer-mode) below them. A hosted server shows that switch only if it has a login for it.

## What is saved

The name, optional avatar colour and icon, major, double major or minor, entry year, expected graduation term, year of study, enrollment status, academic tracks, domestic or international, an international student's nationality and visa type, housing, a commuting student's commute mode, current semester focus, interests, target countries, the languages they speak and want to learn, language test levels, and a short note.

- Only the student can read the profile. `owner` in `app/core/web_policy.py` says [who that is](account.md#signing-in-with-google). Deleting chats keeps it. Clearing it removes the stored row.
- The page sends only the fields that changed, so an older tab cannot put old details back over newer ones.
- A chat keeps a copy of the details that its answers used until that chat is deleted.
- **No model ever sees the name or avatar.** `Profile.facts()` leaves them out.

## How an answer uses it

The request that [understands the goal](research.md#understand-the-goal) receives the saved fields without the name. It returns the fields it relied on (`profile_used`) and at most two that the answer depends on but nobody gave (`profile_missing`). The server drops a field that does not fit the profile and stores the used values with the turn.

- Under the answer the page shows them, for example **영어학부 · 2023학번 기준**. A tap opens the profile.
- Under the newest answer it offers the choices for each missing field. A choice is saved to the profile. Once none is missing, the question runs again as a new **paid** search.
- Any other missing detail (`unknowns`) appears as text to reply with.

Interests, languages and the note never decide what a rule or a date is. They count only when a student asks for a recommendation.

With the [skill](chat.md#skills) `/자격` the agents that write the reply see the fields as well, without the note. They compare each condition with them.

The panel uses the same details to [mark notices](notices.md#marking-the-notices-for-one-student). The student portal gets ten of the fields, which `PROFILE` in `app/features/student_portal/commands.py` lists. Housing, commute mode, current focus, interests, target countries, languages, language tests and the note are not among them.

## The choices

`app/frontend/features/profile/profile-choices.js` holds 64 majors in seven groups, 198 countries, 83 languages and common language test levels, in Korean and English. The picker offers them in the profile window and under an answer. The flags are one picture, in the order of the countries, with South Korea's flag after them for Korean, Korean Sign Language and TOPIK.

BUFS changes its majors from year to year. To compare the list with the college pages, run `uv run python -m scripts.check_majors`. It reads the public pages, costs nothing and changes nothing.
