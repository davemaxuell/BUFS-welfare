# Scholarships from outside BUFS

2 January 2027. In force.

## Situation

Foundations, companies and cities give scholarships too. BUFS puts only some of them on its board. On 1 January 2027, 27 organisations took applications, and 24 of them were not in the last 200 posts of that board.

The Korea Student Aid Foundation (한국장학재단) collects many of them in one place. It has a [search page for students](https://portal.kosaf.go.kr/CO/jspAction.do?forwardPage=pt/sm/cstmdsgngoods/PTSMCstmDsgnGoods_10M&beanName=PTSMCstmDsgnGoodsSVC&methodName=getItgnSrchCstmDsgnGoodsList&inputVOName=kr.go.kosaf.portal.pt.sm.cstmdsgngoods.svc.PTSMCstmDsgnGoodsSVO&ignoreSession=Y&sorting=01), and once a month it publishes [the same data as a file](https://www.data.go.kr/data/15028252/fileData.do).

## Decision

1. **The scholarships are a source of the search, `교외장학금`.** The model chooses it by meaning. It has no name behind `/` or `@`.
2. **The app reads the monthly file.** It is free, needs no key and may be used for anything.
3. **Code leaves out only what has closed.** Whether a scholarship fits a student is for the agents to judge. They see all of them, and no word of the question filters the list.
4. **First a list, then the whole text.** The list has what the file says about who can apply, who cannot and who must recommend the student. If the file only points to the notice, the list says that too. The documents and how they choose stand on the page of the organisation, which a reader can follow.
5. **A reader of the list chooses.** Up to three readers share it, and each one reports at most five scholarships that fit. Only these get into the record of the question.
6. **Every scholarship has the address of its organisation in the Foundation's search.** So a student can check an answer there and see what is new. The app answers these addresses from the file. It opens nothing at portal.kosaf.go.kr, neither with a reader nor with Chrome.
7. **Every list names its day.** It also says that it misses many, and where newer ones are.
8. **Nothing new is saved about a student.** The file comes as a whole, so nobody outside learns what was asked.

**Added later on 2 January 2027: the server saves the file and renews it by itself.** Until then the first question after a start waited for it, and without the portal there was no list. Now the server loads it at the start and looks for a newer one twice a day, so a question waits only in the first moments after a start. It saves the file as it came. So a repair of the reader works at the next start, also for a file that is already there.

## Reasons

These were the other choices.

- **The Foundation's search page itself.** It is newer. But its [copyright page](https://www.kosaf.go.kr/ko/copyright.do?naviParam=DN,10,04,00) asks to talk to the Foundation first about material without a mark for free use, and the search page has none. We start with the file and ask.
- **The interface of the data portal.** It has the same file, but it needs a key.
- **The sites of the foundations.** Each looks different. We tried 22 from the US, where the trial runs, and five gave no page.
- **The whole text of every scholarship at once.** On 23 of the [160 days that we measured](#what-was-measured) it does not fit into three readers.
- **One reader for the whole list.** In our first trial it had 47 scholarships. Its time ran out twice, and the answer had nothing from the list.
- **Filters for the district, the income or the grades.** The app does not know them. An answer names the condition, and the student checks it.
- **A skill such as `/장학금`.** The owner decided against skills for one subject.

## What it costs

- **Most of what is open is not on the list.** We compared eight files of 2026 with the next one. One week after its day, a file has 59 percent of the scholarships that are open. After two weeks it has 41 percent, after four weeks 23. The average is 34. On 1 January 2027 the search page had 99 with a deadline ahead, and the file had 47. Not every organisation is in it either, as the page of the file says. So the description of the source tells the agents to search the board of BUFS as well.
- A question about scholarships has one to three readers more, and one for each organisation that they follow. With DeepSeek, three readers of the list cost about one cent together. What they find also makes the requests to Gemini longer. The two [questions that we asked](#what-was-measured) cost 14 and 26 cents, and [six others](research-team.md) had cost 10 to 24. Without a key for DeepSeek, Gemini reads the list. We estimate up to ten cents for that.
- The file has 2 MB. It stays in memory and in `data/public_sites/scholarships.json`. The server asks the portal at every start and twice a day, even if nobody wants a scholarship.
- Few scholarships are for students from abroad. On 1 January 2027, two of the 44 that were open named them. In the whole file, about six in ten depend on where the student or the parents live.
- The eleven files since December 2025 have no commas, and ten of them have no question marks. So `34학년` means the third and the fourth year. An address that needs a question mark leads to the start page of its site instead. The newest file has 75 such addresses.
- If the portal or the file changes its form, the log of the server says so. The server goes on with the older file, also after a restart. The list names its day, and it gets shorter until nothing in it is open any more. The twelve files that we read, from December 2024 to December 2026, had the same form.

## What was measured

We built the list for 160 days between December 2024 and January 2027, each from the file of its time. Half of these days have 28 to 64 scholarships. Three readers share it on 115 days, two on 33, and one is enough on 12. The longest list was that of 26 March 2026 with 165 scholarships. It left out the 21 with the latest deadlines, and said so. No other day left anything out.

A reader has 40 seconds and a second try. With 16 scholarships it needed 14 to 21 when nothing else was read, and 15 to 38 in the two questions below. With 48 of that longest list it needed about 22.

Who cannot apply takes a fifth of a list. It stays there, because nearly every scholarship excludes somebody, such as new students, students on leave or those who have another scholarship. For 83 of the 1,974 in the file, only this part names a nationality.

On 2 January 2027 we asked two questions with the real models, with DeepSeek for the readers. We compared the answers with the file and with the notices.

| Question | Answer | Time | Cost |
| --- | --- | --- | --- |
| What can a second-year student of 일본어융합학부 apply for now? | 14 scholarships from the list and two of city districts from the board of BUFS. All were open, and their conditions were right. | 88 s | 26 cents |
| Is there one for somebody who lives in 수영구, and which documents does it need? | The right one, with its conditions, dates and documents | 59 s | 14 cents |

The first answer also showed two gaps. It did not say who must recommend the student, and 8 of its 16 pages had no link. Since then the list names the recommendation, and [every page of an answer gets a link](../features/research.md#application-plans-and-source-passages) before another gets its second passage. Both changes were tested with made-up sources only. The question of a student from Vietnam, `outside_foreign`, has not been asked yet.

## What would make us change it

- The Foundation allows a program to read its search page, or publishes the file more often. The addresses can stay as they are.
- Students ask for scholarships of a place, and the app should know where they live. That is new personal data, so it needs a field in the profile and a line on the privacy page.
