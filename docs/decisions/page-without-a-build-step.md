# A page without a build step

29 December 2026. In force with one later exception for the [permission card](permission-card.md). The browser no longer asks for each file on every visit, see [A page that answers at once](fast-page.md). The choice itself is older than this record.

## Situation

The student sees one page. It holds the chat, the notices, the calendar, the profile and the private cards. In December 2026 one large script, playground.js, was split into 15 files, and all files moved into folders by feature.

## Decision

The page stays plain HTML, CSS and JavaScript.

- `app/frontend/index.html` loads classic scripts in a fixed order. They have no `import` lines.
- All of them share one name space. A `const` or a function at the top of one file is visible in the files after it. Larger parts, such as `AnswerView` in `app/frontend/features/chat/answer-view.js`, keep their inner names in a function and show one name.
- `app/frontend/start.js` comes last and starts everything.
- The server sends the files as they are. What you read in the folder is what runs in the browser.

One file is built, `app/frontend/components/sign_in/portal-display.js`. It shows the picture of the private browser. It joins the package noVNC with our scripts in `app/core/browser/display/`, and esbuild makes it. The result is in Git, so nobody needs Node.js to show the page.

## Reasons

A change is visible after a reload. Only the picture of the private browser needs a package from npm. An error names the real file and line.

These were the other choices.

- **A framework such as React.** The whole page would have to be written again, with its animations, and the student would see no difference.
- **A bundler.** Every change would need one more step. It would save requests, but we have no measurement that shows a need.
- **JavaScript modules** without a bundler. They would show who uses what. The split was a move without a change of behavior, and modules load at another time and hide names that other scripts use today. If the page needs more order, try this first.

## What it costs

- The order of the script lines matters. A script that runs code while it loads can use only what stands above it.
- Two files can use the same name by mistake. With `const` the second file then stops with an error. With `function` the second silently replaces the first.
- The browser asks for each file again on every visit, because the server tells it to check for a newer one.
- `tests/architecture/test_frontend.py` checks that every script belongs to exactly one page, that no two scripts of a page declare the same name, and that every address is answered. It does not check the order. The tests in `tests/e2e/` find a wrong one.

## What would make us change it

Two people often change the page at the same time and break each other's names. Or a measurement on a phone shows that the number of files makes the start slow.
