# Brave Search for the wider web

1 January 2027. In force. Nobody has tried it with a real key yet.

## Situation

The app could search BUFS and, with two keys, Naver. That is too little for a question about a job in Japan.

Naver was also no longer safe to use. The terms of its developer site forbid giving search results to an AI. The app used Naver's other service, the API HUB. Its terms of 25 June 2026 had no such rule, but a news report says that it came on 20 September 2026. We could not find the newer terms themselves.

## Decision

1. **One source, `Web`, for everything outside BUFS.** Brave Search answers it. Naver is gone, and its two keys are no longer read.
2. **It is off without `BRAVE_SEARCH_API_KEY`.** BUFS, its boards and the library can be searched as before.
3. **Nothing from a list of results is saved.** The agents see the titles and choose. The app saves the search words, and then the pages that it opened itself, under the name of their site and their own title.
4. **A page that is closed to AI stays closed.** Brave sends such a page as a bare address, and the app leaves it out.
5. **The agent names the language of a search.** It knows which pages it wants. No rule guesses the language from the letters.
6. **Each answered search counts half a cent** toward the amount of the day, like the requests to an AI. A search that was stopped on its way counts too, because Brave answers it all the same.

## Reasons

These were the other choices.

- **Keep Naver.** It is free and good for Korean pages. But we cannot tell whether an AI may still read its results.
- **Google Search through Gemini.** Its terms forbid mixing the results with other content and using the links to find pages for automatic reading. Both are what this app does.
- **No web search.** What a job asks for would then come from the memory of the model, without a source.

## What it costs

- 5 dollars for 1,000 searches, paid in advance. Each month begins with 5 dollars for free. An account needs a way to pay.
- Brave keeps the search words for up to 90 days. It does not learn who asked. The [privacy page](../features/account.md#the-privacy-page) says so.
- The [terms](https://api-dashboard.search.brave.com/documentation/resources/terms-of-service) ask that the people who use the app agree to rules like those of Brave. The app has no such page yet. See [Host the service](../how-to/host.md#before-you-invite-students).
- The terms also forbid using the results to train, evaluate, benchmark or improve AI models or services. So no [evaluation](../how-to/run-an-evaluation.md#check-one-part) searches the web. We read trying the app as a student would as ordinary use. Brave has not confirmed that.
- Nobody knows yet how well it finds Korean pages.

## What would make us change it

- It finds Korean pages clearly worse than students need.
- Its terms or its price change.
