# A private browser in a container

29 December 2026. In force. The choice itself is older than this record. Since 30 December 2026 there is [a second way](own-chrome-extension.md) for e-Class and the library, and since 31 December 2026 [one for the student portal](lent-chrome-window.md).

## Situation

Credits, deadlines and loans stand behind the university's sign-in. The student portal, e-Class and the library each have their own. We have no interface or agreement with the university for this. A normal tab of the browser cannot help, because a web page may not read a page of another site.

## Decision

For each private card the server starts a container with a browser that nobody has used before.

- The student sees a **picture** of that browser in the chat and signs in on the university's real page. noVNC draws the picture and sends the key presses.
- `Container` in `app/core/browser/bridge.py` starts it with a read-only disk, no folder of the server and no open port. The profile of the browser is in memory only.
- The server gives short commands and gets back facts of a known form. `bridge.py` in the folder of each card refuses every other reply. No password is part of this exchange. The only addresses in it are those of public files of the portal and paths of e-Class pages, each in a checked form.
- e-Class and the library close the browser after the sign-in and read from a fixed list of addresses. The student portal keeps it open, because Gemini moves through its pages and prepares forms.
- The sign-in must be done within 5 minutes. The session ends after 15 minutes without use, after one hour, or when the student disconnects. Then the container is destroyed.

## Reasons

These were the other choices.

- **Store the password.** One break-in would then open the accounts of all students. The app would also have to fill in every extra step of the sign-in itself. It has no field for a password and no place to keep one.
- **A browser extension.** Every student would have to install it on every device. It would also run in the student's own browser, beside all their other pages.
- **A browser on the server without a container.** A page that breaks out of it would reach the keys and the saved chats.

## What it costs

- **The student must trust the server.** The picture and the key presses pass through it. The code does not write them down, but the person who runs the server could change that. [Access and privacy](../features/student-portal-privacy.md) says this too.
- The server needs Docker, and up to 1 GB of memory for each open card.
- Typing into a picture is harder than typing into a page, above all in Korean and on a phone. `app/core/browser/display/typing.js` exists only for that.
- Every change inside an image needs a new tag. See [Change a container](../how-to/change-a-container.md).

## What would make us change it

The university offers a sign-in for other services, such as OAuth, or an interface for a student's records. No key press would then pass through our server.
