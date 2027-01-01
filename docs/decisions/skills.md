# Skills behind a slash

1 January 2027. In force, except that e-Class and the library [moved behind `@`](at-sign.md) on the same day. Nobody has measured the three instructions with a real model yet.

## Situation

The owner wanted something like the skills of ChatGPT and Claude. A student types `/` and a name, and gets help in a prepared way. Without that, the model chooses the form of each answer anew. And the cards of e-Class and the library open only after a model has understood a question.

## Decision

1. **A skill is a name at the start of a message and a few plain sentences for the model.** The sentences say what the student wants and what helps most. They come after the usual instructions, which stay as they are.
2. **Code looks up the name and nothing else.** What the message is about and whether something is missing, the model decides as for every question.
3. **Nothing new is saved or sent.** The name is a part of the message. So drafts, retries, the sign-in and saved chats work as before.
4. **A skill uses what is there already.** `/준비` fills in the [application plan](../features/chat.md#application-plans), `/과제` and `/도서관` open their cards, and `/마감` opens the [dashboard](../features/chat.md#my-tasks-dashboard).

## Reasons

These were the other choices.

- **Let the model choose a skill for each question.** That is one more guess for every question. A student who writes "in short, please" is understood without a skill.
- **Keep the chosen skill beside the message**, with a mark at the chat box, a field in the request and a column in the database. The first version was built like this. It changed 60 files, handled drafts, retries and the sign-in on its own, and wrote questions in the student's name.
- **More words that find a skill, a list of the details to compare, and a table of what a reply must contain.** These are keyword lists and rules for topics. This project has none.
- **A list of its own for `/마감`**, with every notice and the academic calendar. It would stand beside the dashboard and say almost the same.
- **A skill for a subject**, such as scholarships or the dormitory. A question in the student's own words does this already.
- **A skill that compares notices.** It was proposed, and the owner decided against it.

## What it costs

- Somebody has to measure the three instructions after each change, and that is paid.
- With `/자격` more requests see the student's saved details, without the name and the free note. All of them go to Gemini.
- The name of a skill can never change, because saved chats hold it.
- The chat box has one more button, and a phone has little room.

## What would make us change it

- An evaluation shows that a skill leaves out more than an ordinary question does.
- Students keep asking for one more thing in the same way. Then it can become a skill.
