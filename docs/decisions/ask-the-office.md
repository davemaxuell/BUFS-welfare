# Whom to ask when an answer is incomplete

2 January 2027. In force.

## Situation

The app says when it could not confirm something. Then the student stood alone. They had to find out which office knows the rest, look up its number, and say it in Korean. That is hardest for a student from abroad, and the purpose of the app is to help students get information.

BUFS has a [guide to its offices](https://www.bufs.ac.kr/bbs/board.php?bo_table=tmp_info_webzine) (기관안내). For most offices it also has a table of who answers for what. So the right number for a scholarship from outside BUFS is a different one than for a scholarship of BUFS, though both belong to the same team.

## Decision

1. **Only an incomplete answer names an office.** A complete answer needs none. A question back to the student comes first.
2. **The model chooses by meaning, code supplies the contact.** The model gives a number on the list. Office, task, room and telephone number are copied from the guide.
3. **The model may choose nobody.** Some questions are not for the university.
4. **A short message in polite Korean comes with it**, and its meaning in the student's language. It leaves a place for the name and the student number, and it leaves private things out.
5. **The app sends nothing.** The student calls, shows the message or sends it.
6. **No names of staff.** The guide has them. The reader never takes them.
7. **The guide is read once a day and kept in memory**, apart from any question.
8. **A failure never costs the answer.** The link to the guide takes the place of the contact.

**Added later on 2 January 2027: the guide is saved in a file.** Until then every start of the server read all 90 pages again, and no answer could name an office before that was done. Each update is a start, and the trial server may [sleep and start again](railway-trial.md) many times a day. Now a start takes the guide from `data/public_sites/offices.json`. It reads the site only if the guide is not from today. In a test with the real site the offices were there after 0.2 seconds instead of 18, without a request. The file has no names of staff either.

## Reasons

These were the other choices.

- **Let the research look for the contact.** It costs more time in exactly the questions that ran short of it, and a number from a web page can be old or belong to somebody else.
- **Let the lead choose in its own reply.** The list has about 25,000 characters. It would go along with every question, and most answers are complete.
- **A table of subjects and offices in the code.** It would be a list of keywords, and it would grow old without anybody noticing.
- **The telephone search of BUFS.** It finds people by their name. A student does not know the name.
- **Send the message for the student.** The app would then speak to an office in the student's name. Only the student may do that.

## What it costs

- One more request to Gemini after an incomplete answer. We estimate two to three cents, mostly for the list, and a few seconds. It counts toward the limits of the question and of the day.
- About 90 requests to www.bufs.ac.kr a day. They took 24 seconds on 2 January 2027 and gave 358 contacts of 83 offices.
- **The offices of the majors are not in the guide.** For a question that only a major can answer, the nearest office of the university is named, or none.
- A saved answer keeps the number of its day. The card shows that day.
- A wrong choice sends a student to the wrong desk. **No real model has chosen yet.** The tests use made-up replies, so the choice and the Korean of the message still need a look at real questions.

## What would make us change it

- Real questions show that the model often chooses the wrong office.
- BUFS changes the form of its guide. The log then says that it was not read, and students get only the link.
- The majors publish their offices in one place. Then they belong on the list.
