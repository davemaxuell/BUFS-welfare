# A window of the student's own Chrome for the student portal

31 December 2026. In force where the server starts with `--own-chrome`. [A private browser in a container](private-browser-in-a-container.md) stays the usual way.

## Situation

[Our Chrome extension](own-chrome-extension.md) reads e-Class and the library where the server has no Docker and no site of BUFS answers it. It asks for one address at a time. The student portal needs more. Gemini moves through its pages and fills in forms with the student, and most of that happens inside the page. So the trial on Railway had only sample rows for the portal, and the owner wants to try the real one there.

## Decision

The extension lends the server one window of the student's Chrome for one visit.

- The student signs in in this window before it is lent. Nobody else can reach the sign-in page.
- The reader of the portal stays as it is. Without a container it runs as a program beside the server. It speaks the protocol of Chrome's developer tools, and its words go through our page to the extension.
- The extension decides what of it reaches the window and what may leave the window. That is `app/extension/lend.js`.
- The student checks the form in the same window and presses the last button there.

[The private browser](../architecture/private-browser.md#a-window-for-the-student-portal) describes how it works.

## Reasons

The reader has rules for more than a hundred pages, and tests for each of them. They hold here too, because it is the same code.

These were the other choices.

- **Fixed commands in the extension**, such as "read this page" and "press this button". The extension could then do without the permission for the developer tools. But the reader would have to be written a second time, in JavaScript, and each change to it would need a new version of the extension.
- **The extension of Playwright.** It connects a program with a tab in the same way. It is made for developers and passes on everything, also cookies and other sites. Our file follows its way of answering, which its licence allows.
- **Wait for a server in Korea.** The portal would have only sample rows until then.

## What it costs

- **The extension needs the permission `debugger`.** No other permission can do more. Chrome does not limit it to the portal, only our code does. The Chrome Web Store will look at it closely and can refuse it.
- While the window is lent, a bar at the top of every Chrome window says that the extension is debugging this browser. Chrome does not let us change these words. **Cancel** in it ends the visit.
- The words of a page pass through the memory of the server before names and numbers are hidden. With the container only the checked parts reach the server. What goes to Gemini is the same.
- The reader is not locked into a container. It runs as the same user as the server and gets none of the server's keys from it. Anybody can send made-up messages instead of what our extension says. So the server passes only the kinds of messages on that the reader needs, and none about a file.
- The extension believes the server when it says whose turn it is. A server that somebody has taken over could send a form. That is the same with the container.
- A page can make a file by itself, without a request. Chrome saves such a file in the assistant's turn too.
- Chrome can lose the first file that is saved after it was started, on a very busy computer. We saw this with every extension that has the permission for blocking rules, and we need these rules.
- Each reader takes about 140 MB of the server, so only 12 run at once.

## What would make us change it

A server in Korea with Docker runs for students. Or the Chrome Web Store refuses the permission, and testers no longer want to load the extension by hand.
