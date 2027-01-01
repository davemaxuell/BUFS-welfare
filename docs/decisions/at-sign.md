# Sites and notices behind an at sign

1 January 2027. In force. One name came later that starts something new: [a roadmap](roadmap.md).

## Situation

The list behind `/` mixed two things. `/요약` says what the assistant should do, and `/도서관` said where it should look. The student portal and the study rooms had no name at all, so their card opened only after a model had understood the question. And a student could attach a notice only on the panel, which a phone shows behind a button.

[ChatGPT](https://help.openai.com/en/articles/11487775-connected-apps-on-chatgpt) and [Gemini](https://support.google.com/gemini/answer/13695044?hl=en) use `@` for an app, and [Notion](https://www.notion.com/help/notion-agent) uses it for a page or a person. The owner wanted the same.

## Decision

1. **`/` says what to do, and `@` says what to use.** Behind `@` stand the four sites with a sign-in, and the notices that the page knows already.
2. **A site is a name at the start of a message, like a skill.** The page puts it there. The server looks up the first word, opens the card and asks no model.
3. **A notice behind `@` is attached like one on the panel.** Its letters leave the message. Nothing new is saved or sent.
4. **The list belongs to the word at the cursor.** It uses the search that the lists of the profile have.
5. **`/과제` and `/도서관` are in no list any more.** They still open their card, because saved chats hold them.
6. **No prompt changed.**

## Reasons

These were the other choices.

- **Other words for the same thing**, such as 기숙사 for a notice that says 생활관. That is a keyword list. What finds nothing is an ordinary question, and the model understands it.
- **A board or an office to search in.** The model chooses the sources by meaning. With such a choice a student could shut out the page that has the answer.
- **Earlier chats, dates and application plans.** A follow-up knows its chat already, and My tasks shows the rest. Nobody has asked for them here.
- **A private card and a public search in one answer.** Private records must never reach the public research.
- **A name anywhere in the message.** The server would have to cut it out of the sentence. In front, the card gets exactly the student's own words.
- **A search that goes on after a space.** A question such as `@도서관 연장` would then find a notice with these words, and Enter would attach it instead of sending the question.
- **A fourth button in a chat on a phone.** On a phone 360 pixels wide it would leave the text about a third of the box. The last row behind `/` opens the list instead.

## What it costs

- The name of a site can never change, because saved chats hold it.
- In a chat on a phone, the list takes one tap more.
- A card that opens by its name does not learn of an attached notice. Without the name, a model reads both and tells the card of the student portal what is meant.
- A word with `@` that the student does not pick stays in the question. If the goal of the search then holds an `@`, Gemini reads the pages instead of the cheaper readers, because an `@` can be an email address.

## What would make us change it

- Students often look for something behind `@` that is not there.
- A notice is hard to find by its title.
