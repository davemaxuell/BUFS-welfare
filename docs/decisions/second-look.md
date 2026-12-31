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
- **Money.** Each answer needs one more request to Gemini. It cost between 0.7 and 2 cents with the real model. Another round and a thorough search cost more, so a student reaches the amount of the day sooner.
- **A judgment that can be wrong.** The look can ask for something that does not matter, and that costs a round. It can also overlook a gap. An answer can still be incomplete.

## What the real models showed

On 31 December 2026 six test messages went to the version before this decision and to the new one, with real Gemini and DeepSeek. They belong to the cases dc-02, nt-02, sc-03, tr-02 and tr-05.

| | Before | New |
| --- | --- | --- |
| Average time for an answer | 92 seconds | 56 seconds |
| Average cost of an answer | 10 cents | 12 cents |

- **The time was saved by a repair and not by this decision.** Since 30 December no picture had reached Gemini. That broke the work of the lead agent or of the readers in five of the six messages.
- **The answers were about equally complete.** Another AI model compared them without knowing which version wrote them. It found one answer clearly better in the new version, three slightly better in the old one, and two equal. One of those three names a wrong date.
- **The longer wait** brought 13 facts in two of the messages. The answer used them in one.
- **The look notices a gap.** In nine tries one point was cut from a finished reply on purpose. The look named it each time. In replies from which nothing was cut it found nothing missing.
- **It overlooked one gap.** The village bus is free on weekdays of the winter term. Both answers gave this rule, but not that the term was running on that day. The look did not notice.
- **One answer called the last day to drop a course unconfirmed, although a notice states it.** The lead agent had searched for it, but its list of links began with the oldest, so this notice was cut off. The look accepted the word "unconfirmed". Both were changed on the same day. After that the look named the gap and the notice, and the lead agent opened it. Only these single steps were tried again, and not the whole message.

A thorough search has not run with the real models yet. Six messages are few, and each was asked once.

Before that there was a free test with twelve made-up pages and a scripted model. 8 facts reached the answer instead of 6, and all 12 did when the look named the gap, or with the switch on.

## What would make us change it

- **The look rarely finds something**, or the replies after it are no better. Then it is only a delay. In the six messages above it did not send the team out once, before its wording was changed.
- **Students wait too long** for a simple question.
- **Many students leave the switch on.** Then the usual search is still not good enough.
