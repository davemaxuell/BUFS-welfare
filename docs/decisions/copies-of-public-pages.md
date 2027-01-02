# Copies of public pages for a quarter of an hour

2 January 2027. In force.

## Situation

Every question loaded each page from its site, even if the question before had just read it. A follow-up in the same chat waited for the same pages again. Each page also got a new connection.

## Decision

1. **What a question reads in public stays in memory for 15 minutes, for every question on the server.** `Downloads` in `app/tools/public_sites/downloads.py` holds the addresses and what came from them, at most 64 MB. The oldest make room. Nothing in it says who asked.
2. **A link from a student stays out.** An address that stands in the chat is `private` in `LinkBook`, and so is everything that is found from there. None of it is kept. The question can still use a copy that another one made in public.
3. **Only what could be read is kept.** A picture that fails is tried again by the next question.
4. **A page comes from memory only if nothing on it is missing.** Otherwise the page is loaded too. The boards of BUFS give a file only to a visitor of its notice.
5. **Asking again loads everything anew.** The student says with it that the first answer did not help.
6. **Questions share their connections.** One that nobody uses stays open for 30 seconds. Each source still gets a client of its own, so the cookies of a notice never reach another question.

Pages of the library, course plans and the dormitory are not kept. They are read from live data, and an address of the library holds the words that a student looks for. The list of scholarships has [a file of its own](outside-scholarships.md).

## Reasons

We opened 16 public pages of BUFS from the owner's computer, one after another.

| What | Before | With shared connections | The second time |
| --- | --- | --- | --- |
| All 16 pages | 20.5 s | 19.2 s | 5.3 s |
| The page in the middle | 0.60 s | 0.54 s | 0.06 s |

No page needed a request the second time. One notice with scans of 3 MB took 9.8 seconds and then 2.4. What is left is the work of cutting the scans into pictures.

These were the other choices.

- **Keep finished answers.** An answer depends on the chat, the profile and the language. Only a model could say whether two questions are the same.
- **Keep what the AI found on a page.** This would also save money. But a reader looks for what one question needs, and misses what another one would need. That has to be measured with paid questions first.
- **Keep the copies on the disk.** After a restart most of them are too old anyway.
- **Keep them for longer.** A student would hear of a changed deadline later.
- **One client for all questions.** It would carry the cookies of one question into the next.

## What it costs

- An answer can rest on a page that is up to 15 minutes old.
- A site that says "under maintenance" in an ordinary page is believed for the same time. Asking again helps.
- Answers come faster, but they cost the same. The AI reads every page again.
- Most of the gain goes to follow-ups in one chat. At about 31 questions a day for everybody, two students rarely read the same page within 15 minutes.

## What would make us change it

- A student gets an answer from an outdated page. Then `KEPT_SECONDS` becomes shorter.
- Many students ask at the same time, and the copies leave before they are used again. Then `KEPT_BYTES` becomes larger.
