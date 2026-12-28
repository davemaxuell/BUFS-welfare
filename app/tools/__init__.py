"""What reads documents, pictures and websites for the AI. Nothing here knows a feature.

This folder is on Python's path, because the browser agent runs its own Python that can import from here and from nowhere else
in the project. `document_reader`, `web_tools` and `reader_events` are made for it. Everybody imports these three by their bare
names, and they import nothing from `app`. All others are for the server and are imported as `app.tools.<name>`.
"""
