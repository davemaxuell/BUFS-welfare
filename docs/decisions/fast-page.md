# A page that answers at once

2 January 2027. In force.

## Situation

The owner wanted a page that reacts much faster. We measured it in Chrome with made-up data. The connection had 150 milliseconds for each way there and back, and the processor was slowed down four times to stand for a phone.

- A question stood in the chat only after 0.45 seconds, because the page asked the server twice first. With a busy server it took longer.
- The browser asked for all 69 files again on every visit. Opening another chat was such a visit too.
- Each key drew the whole page again. So did each step of an answer.
- The campus drawing kept the processor half busy while nobody touched the page.
- None of 74 controls changed its colour under a finger or the mouse. Students could not see whether a tap had counted.
- The lists behind `/` and `@`, the menu at the side and the profile took 0.3 seconds to open, and as long to close.

## Decision

1. **A question stands in the chat before the server has it.** The server still decides. If it refuses, the question leaves the chat and the words are back in the box.
2. **Another chat opens inside the page.** After a private card, after an hour or without a sign-in the page loads as before.
3. **The browser keeps each file until it changes.** The server puts a fingerprint of the file into its address. Nobody has to raise a number.
4. **All scripts are fetched at the same time**, and the server hands them out from its memory. There is still no build step.
5. **A key changes only the chat box**, and animations without an end are left to the graphics card.
6. **A press shows at once.** One veil lies over whatever is pressed, in the colour of its words.
7. **A movement takes 0.2 seconds at most.** Menus, lists and windows close quicker than they open.

## Reasons

The old page and the new one were measured in turn, so a busy computer slowed both.

| What | Before | After |
| --- | --- | --- |
| First visit, until the page can be used | 1.8 s | 0.6 s |
| Next visit, until the page can be used | 1.7 s and 75 requests | 0.3 s and 7 requests |
| A question sent from the home screen, until something moves | 0.2 s | 0.03 s |
| A question in a chat, until it stands there | 0.45 s | 0.03 s |
| Another chat, on a computer and on a phone, until it stands there | 1.1 s and 1.7 s | 0.2 s and 0.4 s |
| A new chat, on a computer and on a phone | 0.8 s and 1.3 s | 0.07 s and 0.2 s |
| One key, on a slow computer and on a phone | 0.2 s on both | 0.03 s and 0.02 s |
| Another language, on a slow computer and on a phone | 0.8 s and 0.6 s | 0.5 s and 0.3 s |
| Controls that change their colour under a finger or the mouse | 0 of 74 | all |
| The list behind `/`, until it is open and until it is closed | 0.3 s and 0.3 s | 0.2 s and 0.15 s |
| Work of the page while nobody touches it, on a slow computer | 42 to 61% | 0 to 3% |
| The same for all parts of the browser together, on the owner's computer, with and without its graphics card | 41 to 74% of one core | 16 to 27% |

These were the other choices.

- **A bundler.** It would make one file out of 43 scripts. With the fingerprints a second visit fetches no script at all, and on the first visit they all come at once. The rest would not be worth [a build step](page-without-a-build-step.md).
- **A number for each version by hand.** Somebody forgets it, and students keep an old script for a year.
- **A service worker.** It would also work without a network. It is a second cache with rules of its own, and a mistake in it stays with the students.
- **Fetching a chat before the tap**, while the pointer is over its row. The server counts a [warning](misuse-block.md) as read when it hands out the chat. A student could be blocked for a warning that they never saw.
- **The phone's own flash on a tap.** Every phone draws it differently and over the corners of the button, and a mouse never gets it.
- **No movement at all.** It would be the fastest. But a list that only appears does not show where it came from, and the owner wants it to fold smoothly.
- **Opening a chat inside the page after a private card too.** What the card showed is in the memory of the page. We would have to prove for each card that nothing is left. A load is simple and sure.

## What it costs

- The page has two ways to open a chat, inside the page and by a load. Both must show the same.
- Something new that belongs to one chat must also be forgotten in `leaveChat` in `app/frontend/features/chat/send.js`. Otherwise it comes along into the next chat.
- A script that waits for the server goes on after the student has left the chat. It has to ask whether it still may. See [the page](../architecture/frontend.md#another-chat-without-a-load).
- The addresses in two style sheets carry fingerprints by hand. A test says the right one after a change.
- On every visit the server looks at the date of each file before the page goes out. On the owner's Windows computer this took 20 to 30 milliseconds.
- The server keeps the files of the page in its memory, 2.4 MB at most. From the disk each one took 4 milliseconds. All of them at once made the first picture of a first visit 0.14 seconds later than before. Now it is 0.05 seconds.

## What would make us change it

- Students see something of one chat in another one.
- On an iPhone, cards flash while a student only scrolls. We could not try a real one. Then a press on a card needs a short delay.
- The number of files doubles, or a measurement on a real phone shows that the first visit is slow again. Then look at JavaScript modules or a bundler.
