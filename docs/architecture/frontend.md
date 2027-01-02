# The page

The page in `app/frontend/` runs without a build step. It uses plain HTML, CSS and JavaScript, with one React [permission card](../decisions/permission-card.md). [A page without a build step](../decisions/page-without-a-build-step.md) gives the reasons.

`app/frontend/index.html` is the only page of the chat. It holds the icons, the empty parts of the page, and the list of all styles and scripts.

The privacy page stands beside it, in `app/frontend/features/account/`. It has one script of its own and loads none of the chat. It uses the styles of the chat page, the button of Google from `sign-in.css`, and its own `account.css`.

## One space of names

The scripts are classic scripts, not modules. They share one space of names. Two rules follow.

- **Every name at the top level of a script must be unique.** If two scripts declare the same `const`, the browser refuses the second script as a whole. Its functions are then missing, and only the console says why. A second function with the same name silently replaces the first.
- **The order in `app/frontend/index.html` matters.** A function may use a name from a later script when it is called later. Code that runs while the script loads can only use names from earlier scripts.

`app/frontend/components/page.js` runs in the head after the styles. It sets the saved theme before the body appears. Only the scripts at the end of the body can read its elements. Some wrap themselves and give out one name, such as `Portal`, `AcademicCalendar` or `ClosingSoon`. Others share small helpers such as `$`, `h`, `store` and `state` directly. `app/frontend/start.js` is last. It connects the buttons, draws the page and loads the data.

`tests/architecture/test_frontend.py` checks that every address in the pages is answered, that every script is loaded by exactly one page, and that no two scripts of a page declare the same name.

## What is where

| Folder | What it holds |
| --- | --- |
| `app/frontend/styles/` | The [values of the look](#values), the [parts](#parts-of-the-look) that all pages share, and the layout of the page |
| `app/frontend/assets/` | Fonts, logos, icons, and flags |
| `app/frontend/components/` | What several features use |
| `app/frontend/features/` | One folder for each feature, with the name it has in `app/features/` |

### Shared parts

| File | What it does |
| --- | --- |
| `app/frontend/components/page.js` | Saved preferences, `uiMotion` for animations, `$` to find an element, `h` to make one, `icon`, `outward` for a name that leads out of the app, `instead` and `retryButton` for a list [without content](#loading-empty-and-failed), and `dateWords` for [days and hours](#days-and-hours) |
| `app/frontend/components/words.js` | The words of the page in Korean and English |
| `app/frontend/components/render.js` | Draws the page from `state`, and connects the language, theme, mode, and menu |
| `app/frontend/components/gestures.js` | The site icons that grow under the pointer in a conversation, and the bounce at the ends of the recent chats |
| `app/frontend/components/picker.js`, `app/frontend/components/picker.css` | A field with a list that can be searched |
| `app/frontend/components/sign_in/portal.js`, `app/frontend/components/sign_in/portal.css` | The window around every private card, with its session and its end, and the styles that several cards use |
| `app/frontend/components/sign_in/private-card.js`, `app/frontend/components/sign_in/private-card.css` | What the cards of e-Class and the library share: consent, sign-in, and steps |
| `app/frontend/components/sign_in/permission-grant.js`, `app/frontend/components/sign_in/permission-grant.css` | The [permission card](../how-to/change-the-permission-card.md) for the portal, e-Class and library |
| `app/frontend/components/sign_in/own-chrome.js` | The lines between the server and our Chrome extension, for a sign-in in the student's own Chrome |
| `app/frontend/components/sign_in/portal-display.js` | The built viewer of the sign-in picture. Never edit it. |

### Features

| Folder | What it holds |
| --- | --- |
| `app/frontend/features/academic_calendar/` | The monthly calendar in the menu |
| `app/frontend/features/account/` | The window for the sign-in with Google, the switch for [developer mode](../features/account.md#developer-mode) with its login, and the privacy page. The privacy page is not part of `app/frontend/index.html`. |
| `app/frontend/features/chat/` | `state`, sending a question, [opening another chat](#another-chat-without-a-load), the text field, the list of [skills](../features/chat.md#skills), [sites and notices](../features/chat.md#sites-and-notices), the turns, the answers, the [roadmap](../features/roadmap.md), the wait, and the recent chats |
| `app/frontend/features/eclass/` | The e-Class card |
| `app/frontend/features/home/` | The [welcome tour](../features/chat.md#home-screen), greeting, example questions, campus drawing, upcoming dates and My tasks dashboard |
| `app/frontend/features/library/` | The library card |
| `app/frontend/features/notices/` | The notices in the menu, and the saved ones |
| `app/frontend/features/profile/` | The form for the profile, and its choices |
| `app/frontend/features/research/` | What the server recorded about a run, for the developer view |
| `app/frontend/features/student_portal/` | The student portal card, the window for forms, and its files |
| `app/frontend/features/timetable/` | The timetable card: the rows that a student types in, and the answers about them |

`app/frontend/features/home/` has no folder in `app/features/`. The home screen belongs to the page alone and has no address of its own. It joins the saved notices with the academic calendar. Its strip of closing dates is tested in `tests/e2e/notices/test_closing_soon_ui.py`.

## Words in two languages

`WORDS` in `app/frontend/components/words.js` holds every word of the page twice, under `ko` and `en`. An element names its word.

| Attribute | What is filled in |
| --- | --- |
| `data-t` | The text |
| `data-t-label` | The label for screen readers |
| `data-t-alt` | The description of a picture |

`PLAIN` in the same file replaces some words in the student view with simpler ones. Each name there must also be in `WORDS`. The console reports a mistake.

Some parts keep their own words, because they are separate from the rest.

- The privacy page holds both texts, and its address chooses one.
- The academic calendar, the strip of closing dates and the card that shows while a question runs have a table `TEXT`.
- The private cards write both languages in one call, `t('English', '한국어')`.
- The example questions in `app/frontend/features/home/home.js` and the skills and sites in `app/frontend/features/chat/skills.js` have `ko` and `en` side by side.

Always write both languages.

## Another chat without a load

`visit` in `app/frontend/features/chat/navigation.js` opens a chat, a new chat and the way back inside the page. Only the chat comes from the server. The notices, the calendar and the profile stay as they are. `wireNavigation` catches a plain click on a link to `/` or to `/t/{message_id}`, so a new link needs nothing of its own. A click that asks for a tab of its own is left to the browser. Afterwards the cursor stands in the chat box. On a touch screen the keyboard would then cover the chat, so there the focus goes to the question. On the home screen `WelcomeTour.offer` then shows the tour if this browser has not had it yet.

`visit` loads the page after all in these cases:

- **A private card has been open.** What it showed is in the memory of the page, and only a load is sure to remove it.
- **The student is not signed in any more.** Then the server decides what there is to see. This also holds when the sign-in turns out to have ended while the chat was fetched.
- **The server does not know this browser.** Only a load brings a new cookie.
- **A question is on its way.**
- **The page is open for more than an hour.** Otherwise it would never get a new version of its scripts.

The chat before stays in view for up to 0.4 seconds while the next one is on its way. During this time `#app` is `inert`, so a tap or a key cannot reach it.

`leaveChat` in `app/frontend/features/chat/send.js` forgets everything that belongs to the chat on the screen. Something new that belongs to one chat must be forgotten there too. A load used to end every script that was still waiting for the server. Now such a script goes on in the next chat. If it does something to the chat, it must keep `chatNo` before the wait and stop if the number has changed.

A value that comes along with the page in its first tag gets old, because the next chat brings no new page. `visit` asks for it again. It does this for [what is left today](../features/chat.md#what-is-left-today) with `DailyLimit.load`.

Never fetch a chat that the student has not opened, for example while the pointer is over its row. The server counts a [warning](../features/chat.md#after-three-refusals) as read when it hands out the chat.

## Styles

The look follows the foundations of SEED Design with the gold of BUFS. [The look follows SEED Design](../decisions/seed-design.md) gives the reasons.

The order in `app/frontend/index.html` decides which rule wins. There are no layers and no imports between the files.

1. `app/frontend/assets/fonts/fonts.css` names Pretendard for computers with a mouse. Phones and Macs use their own font and load none.
2. `app/frontend/styles/tokens.css` holds the values: colours for light and dark, text sizes, spaces, corners, shadows and times.
3. `app/frontend/styles/app.css` draws the parts that all pages share, such as buttons, cards and windows.
4. `app/frontend/styles/student-page.css` lays out the chat page and its menu.
5. Each feature and each shared part has its own file. `portal.css` comes before the files of the private cards, because they build on it.

### Values

Write the name of a value, as in `color: var(--fg-muted)`. `tests/architecture/test_styles.py` refuses a colour, a text size, a corner, a shadow or a time that is written out anywhere but in `tokens.css`, and a name that does not exist. It lists the few exceptions with their reasons, such as the campus drawing and the button of Google.

| Name | What it is for |
| --- | --- |
| `--fg-…` | Words and icons. `--fg-neutral` is the strongest. `--fg-subtle` is pale, so it is only for what a student can do without. |
| `--bg-…` and `--bg-…-pressed` | A surface, and the same one under a pointer |
| `--bg-…-weak` and `--bg-…-weak-fg` | A pale surface and the words on it. The classes `tone-critical`, `tone-brand`, `tone-informative`, `tone-positive` and `tone-warning` set both. |
| `--stroke-…` | Lines |
| `--text-1` to `--text-10` | A text size with its line height and font, as in `font: var(--w-bold) var(--text-5)` |
| `--x1` to `--x16` | Space in steps of 4 px, so `--x3` is 12 px |
| `--r1` to `--r6`, and `--full` | Corners in the same steps, and a round end |

Gold is `--bg-brand`. The words on it are dark, and words are never gold.

### Parts of the look

A part is a class in the HTML, beside the class that says what the thing is, as in `<button class="chip note-quick-btn">`.

| Class | What it draws |
| --- | --- |
| none, `solid`, `primary`, `ghost` | A grey button, a dark one, a gold one, and one without a face |
| `small`, `large`, `icon-button`, `chip`, `list-row` | Other shapes of a button: a pill, one for the foot of a window, a round one for an icon, a choice among others, and a line of a menu |
| `segments`, `switch`, `field`, `select` | A choice of two, a switch, a box to write in, and a list to choose from |
| `card`, `callout`, `badge` | A thing of its own, a message in a box, and a word or two with a meaning |
| `floating`, `sheet`, `window-head`, `window-body` | A menu, a window that comes up from the foot of a phone, and the two parts of a window |
| `empty`, `bones` | A list [without content](#loading-empty-and-failed) |

- **At most one button in a view is gold.** It is what most students do next. A button that sends a form is gold by itself.
- **One class of the feature is enough to change a part**, because the rules for the parts weigh nothing. Change the colour of a button with `--face` and `--face-hover`. A plain `background` would no longer answer a pointer.
- **The days that are left stand in a badge.** It is pale red in the last three days before a deadline, and grey before that.
- **The icons come from Seed Icon.** They stand as symbols at the top of `app/frontend/index.html`. In one that has two states, `i-line` is off and `i-fill` is on. SEED lacks a few. We draw those with lines, in the class `i-own`.
- The marker of `segments` follows the button with `aria-pressed="true"` or `aria-selected="true"`, or the link with `aria-current="true"`. Profile choices with more than two options move a marker of their own to the chosen cell.

### Rules that are quick to find

The browser files a rule under the class, the id or the tag of what the rule is for, and tries it on those elements only. Two kinds of rules cannot be filed. They slow down each change of the page, most of all on a phone.

- **"Every other part" behind a `:has()`**, as in `.menu:has([open]) > :not(.box)`. The browser works out whole branches of the page again when anything in the menu changes. Name the parts instead. The style test refuses such a rule.
- **A list in brackets that says what the rule is for**, as in `:where(button, .button)`. The browser tries it on every element. Write `:where(button), :where(.button)`, or put a rare condition such as `:active` in front.

### Widths

Below 768 px the page is a phone. Its menu is a row of tabs, and an open section covers the chat. From 768 px on, the menu stands beside the chat. `app/frontend/components/render.js` knows the same border. Smaller changes come at 480 and 1280 px. The test refuses any other width. The chat box follows its own width, because the menu beside it can be open or folded away.

### Loading, empty and failed

A list shows its own shape in grey while it loads. The shape stands in the HTML with the class `bones`, and it shows while the list has `data-loading`. If there is nothing to show or the list did not come, `instead` puts three things in its place: a sign, what is so, and what the student can do. `retryButton` asks again. Older content stays, below a line that says so.

### Days and hours

`dateWords` writes every day and hour on the page, such as `1월 5일 (화) 오후 5:00` and `Tue, Jan 5 at 5:00 PM`. The year shows only if it is not this year. Hours in a column or in ranges, as in the timetable, stay `17:00`.

### Presses and movement

An animation that never ends moves parts with a plain `transform` or `opacity` only, as the light over a loading list does. Chrome then leaves it to the graphics card. With a path, a dash or `steps()` it draws the part again 60 times a second, and a tap has to wait for that. The birds and the leaves of the campus drawing move in the same way. They stop after two seconds.

**A press shows at once.** One rule in `app.css` lays a veil over every button, link, summary, option and checkbox label under a finger or the mouse. The veil has the colour of the words, so it darkens a light control and lightens a dark one. It is there without a delay and fades when the press is over. With the colours of the system no shadow is drawn, so a line marks the press. An iPhone shows a press only on a page that listens for touches. That is why `render.js` and `privacy.js` keep an empty listener.

A new control needs nothing for this, with three exceptions. `tests/e2e/chat/test_press_ui.py` finds most mistakes, because it compares pictures of the controls at rest and pressed.

- If the visible box is another element than the control, as the card of a notice is, put `--pressed` on that box.
- If the control needs its own shadow during the press, keep it and add `--veil`.
- If the control has a `transition` of its own, name `box-shadow` in it. Without it the veil stops and does not fade.

**A movement takes 0.2 seconds at most.** What opens or arrives takes `--regular` or `--enter`. A menu, a list or a window closes in the shorter `--state`, because nobody waits to watch it go. Where several things arrive one after another, as the cards of the notices do, the last one starts less than a tenth of a second after the first. Only the conversation that opens the welcome tour, the campus drawing and what runs without end, as the dots of the wait do, have a pace of their own.

The times `--quick`, `--state`, `--regular` and `--enter` in `tokens.css` are in milliseconds. The scripts read them once through `uiMotion`. `--ease` is the curve for a change of state, `--ease-enter` for an arrival and `--ease-fold` for a panel that folds open and shut. The repeating progress indicators share `--pulse-time`, `--shimmer-time` and `--spin-time`. Check `uiMotion.allowed` before starting an animation and use `uiMotion.scroll` for scrolling. Both follow changes to reduced motion and forced colours while the page is open.

`scripts/research_inspector/app.py` shows its own page with some of these files. Look at the inspector too after a change to `tokens.css` or `app.css` in `app/frontend/styles/`, or to `app/frontend/features/chat/answer-view.css`.

## Add a script or a style

1. Put the file into the folder of its feature. If several features need it, put it into `app/frontend/components/`.
2. Start a script with `'use strict';` and choose names that no other script has.
3. Add its line to `app/frontend/index.html`. A style goes after `app/frontend/styles/student-page.css`. A script goes after everything that it uses while it loads, and before `app/frontend/start.js`. Give it `fetchpriority="high"`. Without this Chrome fetches the scripts at the end of a page six at a time.
4. Call its first function in `app/frontend/start.js`, if it has one.
5. Run `uv run pytest tests/architecture/test_frontend.py tests/architecture/test_styles.py`.

[Add a feature](../how-to/add-a-feature.md) shows this with an example.

## What the content policy forbids

`PAGE_POLICY` in `app/core/web_policy.py` goes out with the page. The browser then refuses:

- a script or a style that is written inside the HTML, also `onclick="…"` and `style="…"`
- scripts, styles, fonts, pictures, and requests from any other site
- pictures written as `data:` addresses
- a form that the browser sends by itself
- our page inside a frame of another page

A script may still set a style through the `style` object of an element. Only our own server may be shown in a frame, which is how the sign-in window works.

Text from the server or from the AI is never put in as HTML. `h` makes text from every string that it gets.

The inner page for the sign-in picture has a policy of its own in `app/core/browser/viewer.py`.

## Built assets

The [permission card](../how-to/change-the-permission-card.md) ships as `app/frontend/components/sign_in/permission-grant.js` and `app/frontend/components/sign_in/permission-grant.css`. A template keeps both files out of public chat. When the student opens a card that needs consent, `app/frontend/components/sign_in/portal.js` loads the files and the script registers a custom element. The message field takes no text until the card has opened, so nothing meant for the card lands in public chat. Each instance mounts the React component when it shows a request and releases it when it leaves the page. Only the existing sign-in scripts can start a request.

### Browser display

`app/frontend/components/sign_in/portal-display.js` is made from `app/core/browser/display/`. It holds the noVNC viewer and our code for keys and touch. The server delivers the built file, so nobody needs Node to run the app.

The page around the picture is `app/core/browser/display/index.html`. It takes its values and buttons from `tokens.css` and `app.css` and needs no build. It is light in both themes, like the pages of the university that it shows.

After a change of a script in `app/core/browser/display/`, build it again and commit both.

```sh
npm ci --prefix app/core/browser/display
npm run build --prefix app/core/browser/display
```

The file is not in `app/frontend/index.html`. `app/core/browser/display/index.html` loads it as a module. `app/frontend/components/sign_in/portal-display.LICENSE.txt` is the licence of noVNC and stays beside it.

## How files are cached

| What | Header | Effect |
| --- | --- | --- |
| The page and all data | `Cache-Control: no-store` | The browser keeps nothing. |
| A file under `/static` with its present fingerprint, `?v=…` | `Cache-Control: private, max-age=31536000, immutable` | The browser keeps the file for a year and does not ask again. |
| A file under `/static` without a fingerprint, or with an old one | `Cache-Control: no-cache` | The browser keeps a copy and asks each time whether it is still right. An unchanged file costs only a short answer, 304. |

The fingerprint is a short hash of what the file holds. `with_fingerprints` in `app/core/web_policy.py` writes it into every address of the page while it goes out, and `FreshStatic` compares it. The server keeps these files in its memory and reads one again after it has changed. A changed script therefore has another address and shows after a normal reload. In `app/frontend/index.html` the addresses stay without it.

**A file that a style sheet names** is the exception, because the style sheet goes out as it is. `app/frontend/assets/fonts/fonts.css` and `app/frontend/components/picker.css` carry the fingerprints in their text. After a change of a font or of `flags.webp`, `tests/architecture/test_frontend.py` fails and says the new one.

[A page that answers at once](../decisions/fast-page.md) gives the reasons and the measurements.

What the page saves itself is listed in [Saved data](data-and-storage.md#what-the-browser-keeps).
