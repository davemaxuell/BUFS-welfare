# BUFS Welfare build history

[Current architecture](../architecture/overview.md) · [Original workflow, 19 Dec 2026](service-workflow-2026-12-19.svg) · [Single-agent workflow, 20 Dec 2026](service-workflow-2026-12-20.svg) · [Evaluation runs](evaluation/evidence/evaluations/)

The entries follow the build in order. Later pilots revisit earlier failures.

## Chat identity

A `conversation_id` groups the chat. Retrying the same `message_id` reuses its `run_id`. A follow-up starts a fresh run with the previous messages and answers.

## Built · Understand the goal

The local launcher requests the goal only. With scope checks enabled, the same request also identifies supported parts. Greetings and refusals then receive fixed replies without opening Chrome.

Expand **Search goal** to see the requested answers, constraints and missing context. Only required questions get check IDs. A follow-up can make an optional detail required.

> “How much is the shuttle, and do I need to show my student ID?”

## Built · Research memory

The fare and ID requirement are separate checks. When the agent records a fare, the ID question stays open. The agent can save a link to the boarding rules, record a failed attempt and recall [notes for that check](../features/research.md#research-memory).

## Built · Source selection

The agent can request up to six [starting links](../features/research.md#source-directory) at a time. For the shuttle question, it can open the [BUFS bus guide](https://www.bufs.ac.kr/bbs/board.php?bo_table=camp_guide&sca=%ED%86%B5%ED%95%99%EB%B2%84%EC%8A%A4%EC%95%88%EB%82%B4) and follow new leads beyond the directory.

## Built · Search formulation and history

The agent can change the wording, language or source as it learns. Each goal check has a separate [search history](../features/research.md#search-formulation-and-history). A result gives the agent a page to inspect. Only an inspected source can support a finding.

## Built · Following a source

One Gemini agent chooses the next action. The browser reads a notice and its attachments in sequence. Up to three independent searches or image reads can overlap. A token or spending threshold serializes paid calls within that message.

The [read history](../features/research.md#reading-sources) records successful, partial, empty and failed attempts. The agent saves facts separately with a source and location. A failed download leaves the check open for another route.

## Tested · Following a lead

In the [live evaluation](evaluation/research-evaluation.md), the agent recovered from empty results and identified a manual intended for universities. It marked the task complete while the student guide was still missing.

## Built · Deciding when to finish

Gemini reviews each question as it works. Finding a manual for universities leaves the student guide request open. The agent follows promising leads, asks for details only the student can supply, or explains what remains unconfirmed.

## Built · Assessing evidence

Gemini checks who issued the guidance, which students and term it covers, and whether a correction resolves conflicting information. It links [each conclusion](../features/research.md#assessing-evidence) to the source reads behind it.

The server checks those references. If a claim relies on an unreadable scan or an unopened ZIP, the agent has one chance to correct it within the remaining steps. Otherwise the reply keeps the supported parts and identifies the gap.

## Tested · Recovery and persistence

In [eight controlled scenarios](evaluation/recovery-evaluation.md), Gemini pursued missing details and kept unresolved answers partial. The original stopping trial remains available for comparison.

## Built · Presenting the answer

The [chat view](../features/answers.md) shows the server’s complete answer, partial answer or clarification in both live and saved conversations. It formats the reply and its public links locally. Detailed evidence stays in the owner’s research view.

## Built · Evaluation engine

The [evaluation engine](../../evaluation/README.md) runs selected student conversations in isolated storage. Each message gets its own run. Reviews link to the exact run so a reviewer can flag a missed requirement even when the agent reports success.

Offline replay measures time, token use, search activity and evidence coverage. Build comparison pairs matching student turns and reports review changes separately from execution failures.

## Tested · Offline evaluation

The [40-case rehearsal](evaluation/evidence/evaluation-verification/dataset-smoke.json) used scripted replies. All 46 turns reached the inspector across three batches. A fourth resume made zero calls.

[Ten saved runs](evaluation/evidence/evaluation-verification/recovery-summary.json) reproduced the original usage totals. [Two matched trials](evaluation/evidence/evaluation-verification/paired-comparison.json) kept their review outcomes and used 12,448 fewer tokens in total. The sample is too small to justify changing the service prompt.

## Tested · Live BUFS pilot

The [live pilot](evaluation/live-pilot.md) paused after four of six messages. All four replies answered the student's question. Two had incomplete or incorrect internal citations. Image reads now return their exact IDs. The change has passed offline tests.

## Built · Focused research and citations

Each turn checks whether another source could change a requested answer. Gemini can follow a lead, finish, ask for missing student input or report a gap. The server checks for dropped citations. [Block 4C results](../decisions/research-decisions.md) cover the saved runs and a fixed prompt comparison.

## Tested · Live comparison

In the [six-message 4D pilot](evaluation/live-pilot-4d.md), five replies met the student criteria. All four repeated questions had correct citations for key claims, up from two. The agent left the bus ID question open despite published guidance.

## Built · Research progress and follow-ups

Gemini can save a finding while starting its next lookup. It sees which questions still need evidence and how many research turns remain. Follow-ups can reuse complete transcripts of unchanged images in the same conversation. [Block 4E](../decisions/research-awareness.md) covers the offline tests.

## Tested · Research progress in use

In the [4F pilot](evaluation/live-pilot-4f.md), all five delivered replies used research notes. Four of six attempts met the student criteria. The agent resolved the bus ID question and missed the locker details behind a tab. A goal timeout prevented the live test of image reuse.

## Built · Research recovery

[Block 4G](../decisions/research-recovery.md) lists page tabs and expandable sections so Gemini can inspect relevant content and cite it directly. A temporary goal failure can retry once with the same message and history. The offline checks cover both 4F failures.

## Tested · Live recovery

All three [4H replies](evaluation/live-pilot-4h.md) passed review. Gemini selected the parcel tab and reused five image transcripts on the refund follow-up. The live pilot needed no goal retry.

## Tested · Answer quality

The [4I comparison](../decisions/answer-quality.md) found longer drafts on all five questions with expanded writing instructions. The service keeps the previous guidance with the mandatory closing line removed. This smaller change has only been tested offline.

## Built · Search limits and simultaneous users

[Block 5](../features/research-reliability.md) schedules two private searches at once. Each message shares one time and usage budget across goal extraction, research and image reading. If delivery runs out of time, only source-checked findings can appear in a partial reply.

## Built · Visual answers

[Block 5D.1](../features/answers.md#visual-answers) lets Gemini choose which inspected images belong beside its answer. The server retains selected copies for the owning browser. The offline checks cover multiple images, text-only answers and reopening a chat.

## Tested · Research team

The [research team](../features/research.md) replaces the single browsing agent for public questions. Readers work in parallel and a lead agent answers from their quotes. On the pilot questions the median wait fell from 95.8 to 28.3 seconds.

## Built locally · Student portal

[Block 6](../features/student-portal.md) adds a temporary timetable with fictional sections and manual entry. Gemini interprets typed questions. Timetable buttons skip inference. The [checks](evaluation/evidence/evaluation-verification/block-6/summary.json) cover section matching, dates, session isolation and follow-ups. The timetable can also use the inline sign-in flow.

[Student records](../how-to/student-records.md) now runs inside the original chat with university sign-in, automatic continuation, optional row review and cited Gemini answers. The [Gemini check](../features/student-portal-lookup.md#earlier-verification-with-fictional-records) used simulated signed-in pages. The live comparison remains open.

## Later

The notice panel, the academic calendar, the student profile, the e-Class card, help with portal forms and the library card came after these entries. Each has [a page of its own](../features/).
