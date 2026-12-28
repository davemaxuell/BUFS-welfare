"""Why a sign-in ended, in the words that the server and the containers share."""

# These codes are the entire diagnostic channel. Never forward page text,
# exception strings, identities, URLs or a browser's idea of a session ID.
# unfinished comes from the library only: a step that the student has to finish on the library's own site.
FAILURES = ('unconfirmed', 'signed_out', 'browser_error', 'restricted', 'unfinished')
