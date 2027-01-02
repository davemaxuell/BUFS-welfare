# A roadmap behind an at sign

1 January 2027. In force. Nobody has tried it with a real model yet.

## Situation

Students ask how to become something: a marketer in Japan, an AI engineer in Korea. The assistant answered one question at a time from BUFS pages. It could not say what an employer asks for, and nothing put courses, programmes and dates into one order.

The owner wanted this behind `@`, with agents for the job, the courses and the programmes, and a picture of the way that fits the student.

## Decision

1. **`@로드맵` and `@roadmap` start a planner.** Until now [`@` named only what to use](at-sign.md). It can now also name something that works on its own and gives a result of its own. `/` stays for the way an ordinary answer is written.
2. **The job comes first, then BUFS.** One team finds out what the goal asks for. Two teams then look for courses and for programmes at the same time, with that list in their hands.
3. **One planner puts everything into the calendar.** It is the only agent beside the last look that knows the student.
4. **Code checks what can be checked, and another agent asks whether the plan can work.** The planner corrects it once.
5. **A step without a source is called a suggestion.** It is not left out, because good advice often has no page.
6. **The page draws the roadmap from fields.** The same roadmap also exists as text, for copying and for the next questions of the chat.
7. **A change needs no new research.** What was found is saved with the answer, and only the planner works again.
8. **It has its own limits and its own queue.** One new roadmap a day for each student, 2.50 dollars a day for all of them, and no other question waits for one.

## Reasons

These were the other choices.

- **A list of jobs, or a template for each job.** That is a keyword list. It would fit a few jobs and be out of date soon.
- **All three teams at once.** That would be faster. But the two BUFS teams would have to guess what the job asks for, and then look for the wrong courses.
- **One agent with a longer prompt.** It would do the same work one step after another, and nobody would check whether its plan can work.
- **Only steps with a source.** The plan would then hold nothing about learning outside BUFS, or about a small project of one's own.
- **The grades and courses of the student portal.** They would make the plan better. But private records must never reach the public research, and the student would have to sign in first. They can say what they have done instead.
- **Starting from a sentence such as "I want to become a marketer".** A roadmap takes minutes and costs several times as much as an answer. So the student asks for it by name. An ordinary question gets an ordinary answer.
- **A picture made by a model.** It cannot be read aloud, opened, translated or corrected, and its words can be wrong.

## What it costs

- About 50 cents and 3 to 5 minutes for each new roadmap. This is an estimate from the numbers of agents and tokens.
- It needs [Tavily](web-search.md). Without the key nobody is offered a roadmap. When the free searches of a month are used up, new roadmaps wait for the next one, unless [SearXNG](searxng.md) is set up.
- The names can never change, because saved chats hold them.
- A student who wants to change a roadmap has to keep `@로드맵` in front. The buttons on the steps write it for them.
- Courses of the coming semester are known only from the course lists, until BUFS publishes the timetable.

## What would make us change it

- A paid trial with different goals shows plans that are not realistic, or sources that do not say what the plan says.
- Most students ask for a second roadmap on the same day.
- It costs clearly more or takes clearly longer than expected.
