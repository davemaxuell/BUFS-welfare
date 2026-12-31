# Signing in with the student's own Chrome

30 December 2026. In force as a second way, for e-Class and the library. It is off unless the server starts with `--own-chrome`. [The trial on Railway](railway-trial.md) does so since 31 December 2026. [A private browser in a container](private-browser-in-a-container.md) stays the usual way. The student portal got [a way of its own](lent-chrome-window.md) on 31 December 2026.

## Situation

A private card needs Docker on the server, and a server that the university answers. The trial on Railway has neither. It has no Docker, and on 30 December 2026 no site of BUFS answered it. The owner wants to move to a server in Korea later, and wants the sign-in to work before that.

## Decision

Students can sign in with a Chrome extension of our own. Its code is in `app/extension/`.

- The student signs in on the real page of the university, in a small window of their own Chrome.
- The readers of the two cards stay as they are. They run in the server and ask for one address at a time. The page hands each address to the extension. The extension sends the request with the sign-in of this Chrome and brings the reply.
- The extension knows the addresses of the two cards and no others, and it only reads.
- The student portal keeps the container. There Gemini moves through pages and fills in forms, and a list of addresses is not enough for that.

[The private browser](../architecture/private-browser.md#with-the-students-own-chrome) describes how it works. [Let students sign in with their own Chrome](../how-to/sign-in-with-own-chrome.md) says how to try and publish it.

## Reasons

The record about the container refused an extension for two reasons. Every student has to install it, and it runs beside all their other pages. The first reason still counts. The second one counts less, because Chrome lets this extension reach two sites only.

These were the other choices.

- **Wait for the server in Korea.** The sign-in would not work until then.
- **A small computer in Korea that passes everything on.** It worked in a try on the owner's computer. But somebody must own that computer and never switch it off.
- **An AI that controls Chrome**, such as page-agent, playwright-mcp or nanobrowser. We looked at them on GitHub on 30 December 2026. They need a program or an AI key on the computer of each student, or they hand whole pages to the AI. On our made-up portal page, page-agent gave the AI the student's name and number.
- **A framework for extensions**, such as WXT or Plasmo. It needs Node and a build step. The extension has about 100 lines.
- **An extension of another university.** Several of them read the same e-Class system in the same way, so we knew that it works. Most have no licence, so nothing was copied.
- **An extension that also does the sorting.** Every rule of a card would then exist twice, in Python and in JavaScript.

## What it costs

- Every student installs the extension, on a computer. Chrome on a phone takes no extensions.
- The student stays signed in at the university in this Chrome. On a shared computer they must sign out themselves. The card says so.
- The replies of the two sites pass through the memory of the server as a whole. The profile of e-Class can hold more than the app needs, such as the address of a private calendar. With the container, only checked facts reach the server. What goes to Gemini is the same.
- **The sign-in belongs to Chrome and not to the visit.** Another student can sign in at e-Class while the card of the first one is open. So the app asks after each reading who is signed in. If it is somebody else, it drops what it has read and ends the visit.
- **Anybody can send made-up replies.** A thread of its own takes the replies apart, so the server goes on. A reply that is made up on purpose can still stop the server for about a second, and the readings of the other students for about ten. Before the app is open to everybody, the reader needs a process of its own or a smaller limit.
- The extension follows no redirect. If e-Class hands a file on to another server, the app cannot read that file.
- **The extension trusts our page.** A foreign script in our page could read the two sites while the student is signed in there. The content policy allows no such script.
- A new address needs a new version of the extension, and the Chrome Web Store checks every version.
- There are two ways to keep in order.

## What would make us change it

A server in Korea with Docker runs for students. Or the university offers an interface for a student's records.
