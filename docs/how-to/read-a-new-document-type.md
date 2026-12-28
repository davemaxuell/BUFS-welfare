# Read a new kind of document

The document reader is [`app/tools/document_reader/`](../../app/tools/document_reader/README.md). It turns a file into text with a place for each part, so that an answer can cite it. The browser agent uses it, and so do the public research, the student portal, e-Class and the academic calendar.

`pptx` was the last type that was added. Search for `pptx` to see every place.

## 1. Read it

1. Add the name to `Format` in `app/tools/document_reader/_model.py`.
2. In `app/tools/document_reader/_sniff.py`, add the file endings to `BY_EXTENSION` and teach `detect` to recognize the type. The bytes of the file decide, not its name. A type that is a ZIP inside is recognized in `_zip`.
3. Write `app/tools/document_reader/_<type>.py`. Its function takes the bytes and returns an `Extract`. `_pptx.py` is an example that needs no package. Set limits for size and count, because a file can be made to harm the reader.
4. In `app/tools/document_reader/__init__.py`, call it from `_extract`.

If the type needs a package, add it to `pyproject.toml` with an exact version and run `uv lock`.

## 2. Tell the agents

- `AGENT_GUIDE` in `app/tools/document_reader/__init__.py` is a prompt. Add the type to its first line, and say what counts as a page.
- `FILE_EXTENSIONS` in `app/tools/web_tools/links.py` decides which links look like files.

## 3. Let the private cards read it

- `READABLE` in `app/features/student_portal/container/view.py` lists what the portal card can open. This file is in the portal's container, so raise the tag of `bufs-portal`. See [Change a container](change-a-container.md).
- `app/features/eclass/papers.py` names a place in a file as a page, a slide or a sheet. Check which word fits the new type.

## 4. Test it

1. Add a test to `tests/tools/test_document_reader.py`. Build the file in the test. Commit a real file only if it is public and holds no personal data.
2. Test a damaged file, a file with a password and a file that is too large. Each must raise `DocumentError` with the right `kind`.
3. Run the tests. They are free and offline. Node.js and the Node package must be installed.

   ```sh
   uv run pytest tests/tools tests/features/eclass/test_eclass_papers.py tests/features/student_portal/test_portal_files.py
   ```

4. Update the table of types in the [README of the document reader](../../app/tools/document_reader/README.md).
