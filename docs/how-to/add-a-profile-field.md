# Add a field to the student profile

The rules for the profile are in [`app/features/profile/profiles.py`](../../app/features/profile/profiles.py). [Student profile](../features/profile.md) explains how an answer uses the fields. In the steps, `housing` is an example: whether a student lives in the dormitory or commutes.

## Before you start

Ask whether an official answer really differs by this detail. Every field goes to Gemini with each question, and every student sees it in the window. A detail that is private, such as health or income, does not belong in the profile.

## 1. Add it to the rules

In `app/features/profile/profiles.py`:

1. Add the field to `Profile`, with an empty default.

   ```python
   	housing: Literal['dormitory', 'commuting'] | None = None
   ```

2. Add its name to `AskableField` if the assistant may ask the student for it. Then the models may see it too.

   If the models may see it and never ask for it, add it to `ProfileField` only, as `note` does.

   If no model may see it, add it to neither. `facts()` then leaves it out, as it does with `name`.

The database needs no change. A profile is stored as one JSON text, and an old one reads as "not given". Do not rename or remove a field later without a change to the stored rows, because an unknown name in them stops the reading.

## 2. Say what it means to Gemini

Prompts are behavior, so add as few words as possible.

- [`app/research/agents/goals.py`](../../app/research/agents/goals.py) tells Gemini when a detail of the profile counts. Add a sentence only if the new field needs a rule of its own.
- [`app/features/notices/_match.py`](../../app/features/notices/_match.py) gets every field from `facts()`. Read its prompt and check that the new field cannot mislead it.
- `PROFILE` in `app/features/student_portal/commands.py` lists the fields that the student portal card may use. Add the field there only if a record or a form depends on it.

## 3. Show it in the window

1. In `app/frontend/index.html`, add the field inside `id="profile-fields"`. Two or three choices are chips.

   ```html
   <button type="button" data-chip="housing" value="dormitory" aria-pressed="false" data-t="housingDormitory"></button>
   ```

   For a searchable list, copy a line with `data-pick` and add its choices to `PICKS` in `app/frontend/features/profile/profile.js`. Long lists live in `app/frontend/features/profile/profile-choices.js`.

2. In `app/frontend/features/chat/state.js`, add the field to `BLANK_PROFILE` and to the type comment above it.
3. In `app/frontend/components/words.js`, add the words in Korean and in English. You need the label, each choice, and a line in `tellMore`. The line in `tellMore` asks for the detail under an answer.
   A searchable list also needs a line in `pickHints`, in both languages. It is the grey text in the empty search box. Without it the student sees the word `undefined`.

If you change the list of majors, run `uv run python -m scripts.check_majors`. It reads the public pages of the colleges and changes nothing.

## 4. Check it

Add the field to `BLANK` and `FILLED` in `tests/features/profile/test_profile.py`, and to the `expected` dictionary in `tests/e2e/profile/test_profile_ui.py`. Then run these tests. They are free.

```sh
uv run pytest tests/features/profile tests/e2e/profile tests/research tests/features/notices tests/e2e/notices tests/features/student_portal/test_private_records.py
```

Open the window in the app. Save the field, reload the page and clear the profile. Then add the field to [Student profile](../features/profile.md).

Whether answers became better needs a **paid** question or an [evaluation](run-an-evaluation.md).
