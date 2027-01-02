# Tavily for the wider web

1 January 2027. In force.

## Situation

The app could search BUFS and, with two keys, Naver. That is too little for a question about a job in Japan.

Naver was also no longer safe to use. The terms of its developer site forbid giving search results to an AI. The app used Naver's other service, the API HUB. Its terms of 25 June 2026 had no such rule, but a news report says that it came on 20 September 2026. We could not find the newer terms themselves.

The owner wanted a search that costs nothing.

## Decision

1. **One source, `Web`, for everything outside BUFS.** Tavily answers it. Naver is gone, and its two keys are no longer read.
2. **It is off without `TAVILY_API_KEY`.** BUFS, its boards and the library can be searched as before.
3. **The free plan has to be enough.** It gives 1,000 searches a month and needs no card, so nothing can be charged. The app only uses the plain search, because a deeper one counts twice.
4. **When the searches of the month are used up, the app leaves the web alone for an hour at a time.** Questions go on with BUFS pages. A new roadmap says that it has to wait for the next month. One that a chat holds already can still be changed. Since 3 January 2027 [SearXNG](searxng.md) can answer in that time, if the owner has set it up.
5. **The agent names the language of a search.** It knows which pages it wants. No rule guesses the language from the letters. Tavily refuses a few languages, such as Burmese. Then the app asks again without one, and the words themselves still find the right pages.
6. **The app opens the pages itself.** Agents see a title, a short text and sometimes a date, and choose. Only a page that the app has read can be a source.

## Reasons

These were the other choices.

- **Keep Naver.** It is free and good for Korean pages. But we cannot tell whether an AI may still read its results.
- **Brave Search.** We built it first. It has 1,000 free searches a month too, but it needs a card. Its terms forbid keeping the results and measuring the app with them.
- **Exa.** Its free amount is larger. A search can name a country but no language.
- **TinyFish.** It is free and knows languages. Its terms allow only internal use, so an app for students is unclear.
- **Kakao.** News reports say that it takes no new apps from 2 January 2027 on and ends in April.
- **Google Search through Gemini.** Its terms forbid mixing the results with other content and using the links to find pages for automatic reading. Both are what this app does.
- **No web search.** What a job asks for would then come from the memory of the model, without a source.

## What it costs

- Nothing, up to 1,000 searches a month. We expect about 10 for a roadmap, so about 100 roadmaps a month if nothing else searched the web. Ordinary questions use some of them too. In 7 of the 24 older test runs that we kept, the assistant searched the web, 1 to 6 times each, for example about a new bus. [Evaluations](../how-to/run-an-evaluation.md#check-one-part) count as well.
- Whoever switches on payment in Tavily's dashboard pays 0.8 cents for each further search. The app does not count that, so set a limit there.
- Tavily can keep the search words, improve its service and its AI with them, and pass them on to other search companies. It does not learn who asked. The [privacy page](../features/account.md#the-privacy-page) says so.
- Its [terms](https://www.tavily.com/terms) ask that the people who use the app keep to its [rules of use](https://www.tavily.com/acceptable-use-policy) too. The app has no such page yet. See [Host the service](../how-to/host.md#before-you-invite-students).
- These rules forbid deciding with it who gets a job, a place at a school or a benefit. The app only tells students what they can read themselves. We read that as allowed. Tavily has not confirmed it.
- Tavily can change or end the free plan at any time.

## What was measured

On 1 January 2027 we ran 8 searches in Korean, English, Japanese, German, Vietnamese and Burmese. Each brought 10 pages, nearly all in the right language, and together they took about a second. The app could read 33 of the first 48 pages. 5 had almost no text, and 10 did not open, mostly job sites that keep programs away. No roadmap has been made with it yet.

## What would make us change it

- The searches are used up long before the month ends. Then ordinary questions could go without the web, so that roadmaps have enough.
- It finds Korean pages clearly worse than students need.
- Its terms or its plan change.
