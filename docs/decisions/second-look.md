# A second look before the answer goes out

31 December 2026. In force.

## Situation

Students sometimes got an answer that left something out, although a public page had it. The first idea was to let the app choose how many steps a question may take.

The limits were not the cause. 17 saved test runs of [the team](research-team.md) from 22 December ended after 1 to 3 of 30 rounds, and after 22 to 58 of 210 seconds. In 14 of them readers had called every part of the question answered, and the reply began 3 seconds later. In 7 runs that was too early. 10 pages with 24 facts reported up to 4.4 seconds after it. Two of the six final answers were worse for it, and both still counted as complete. Seven of these runs are in [the archive](../archive/evaluation/evidence/evaluations/), the others only on the owner's computer.

A reader sees one page. It can say that this page answers the question. It cannot know what the other pages say.

## Decision

1. **Pages that are being read still count.** When the question looks answered, the team opens nothing new. It waits up to 8 seconds for the pages that are already open.
2. **Another agent looks at the finished reply once.** It lists what this student has to know, and names what the reply leaves out. The lead agent then searches for it, or says that it could not be confirmed.
3. **The student can switch on a thorough search.** It opens more pages, reads on after a first answer, and looks at the reply again after each further round. It is off at first.
4. **The limits stay.** Rounds, seconds and the amount of the day are the same for both.

[Before the answer goes out](../features/research.md#before-the-answer-goes-out) and [A thorough search](../features/research.md#a-thorough-search) explain how it works.

## Reasons

These were the other choices.

- **Allow more steps or more time.** No saved run came near a limit. In a free test with twelve made-up pages and a scripted model, 6 of 12 facts reached the answer with 5 rounds and with 100, and with 60 seconds and with 600.
- **Let the first agent guess how much work a question needs.** It has read nothing yet. What a student needs often shows up only in a source, for example a second dormitory or a newer notice.
- **Offer only a choice between quick and thorough.** The usual search would keep its fault, and a student who chose "quick" would not know that something is missing. So the fault is repaired for everybody, and there is no "quick".
- **List what an answer about a subject must contain.** That is a rule for a topic. This project has none.
- **Let the lead agent check its own reply.** It has just decided that this reply is complete. The second agent begins with what the student needs. This is a reason and not a measurement.
- **Wait until every page has reported.** One slow page can take 40 seconds. In the saved runs 8 seconds were enough for all 152 facts, and 3 seconds for 128 of them.

## What it costs

- **Time.** In the saved runs the longer wait adds between 0.9 and 2.4 seconds on average, and never more than 5. The look comes on top. It may take 20 seconds, and then another round can follow.
- **Money.** Each answer needs one more request to Gemini. It costs about 1 to 2 cents, estimated from the length of the saved findings. Another round and a thorough search cost more, so a student reaches the amount of the day sooner.
- **A judgment that can be wrong.** The look can ask for something that does not matter, and that costs a round. It can also overlook a gap. An answer can still be incomplete.

**None of this has run with the real model yet.** In the free test with twelve made-up pages, 8 facts now reach the answer instead of 6. All 12 do when the look names the gap, or with the switch on. The model there is scripted. So the test shows that the parts work together, and not how well Gemini judges. Compare old and new answers with [an evaluation](../how-to/run-an-evaluation.md) before you rely on it.

## What would make us change it

- **The look rarely finds something**, or the replies after it are no better. Then it is only a delay.
- **Students wait too long** for a simple question.
- **Many students leave the switch on.** Then the usual search is still not good enough.
