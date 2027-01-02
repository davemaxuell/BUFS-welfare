# SearXNG when Tavily cannot answer

3 January 2027. In force.

## Situation

[Tavily](web-search.md) answers 1,000 searches a month for free. After the last one, the app left the wider web alone until the next month. Answers then came from BUFS pages only, and nobody got a new roadmap. One roadmap takes about 10 searches.

The owner wanted many more searches without paying for them, and named the project [Odysseus](https://github.com/odysseus-dev/odysseus) as the model. It searches with SearXNG, and with the package `ddgs` if that fails.

## Decision

1. **Tavily stays first. A SearXNG server of our own answers what Tavily cannot.** That is a used-up month, too many searches at once, a wrong key or an outage.
2. **It is off without `SEARXNG_URL`.** `TAVILY_API_KEY` still opens the wider web. Without the new setting nothing changes.
3. **After the last free search, Tavily is left alone for an hour at a time**, as before. Meanwhile only SearXNG is asked, and roadmaps go on.
4. **The app names the search engines that get the words, Google and DuckDuckGo.** The settings of the server do not decide it. The privacy page names the same two, and a test compares them.
5. **SearXNG runs unchanged as a server of its own.** Its licence is the AGPL-3.0, like that of Odysseus. The app contains no code of either.

## Reasons

SearXNG is free, needs no account and has no monthly limit of its own. We tried it on 3 January 2027 on the owner's computer, with the version and the settings of [the how-to page](../how-to/set-up-searxng.md).

| Way | Tried | Brought pages |
| --- | --- | --- |
| SearXNG, through the code of the app | 20 searches in 7 languages, 4 at a time | 20, each with ten pages |
| `ddgs` with Yahoo, its best engine | 41 searches | 17 |
| `ddgs` with DuckDuckGo, Brave, Mojeek or Startpage | 32 searches | 2 |

Nearly all pages of SearXNG were in the right language. Half of its searches took less than half a second, and none took longer than about 3.

These were the other choices.

- **The package `ddgs`, as in Odysseus.** It needs no second server, but it failed more often than not. Yahoo sends its results in a layout that the package cannot read, and the others refuse programs. Its newest version was no better.
- **You.com without a key, as in Odysseus.** Its documentation does not describe this way, and its terms allow programs only with a key.
- **SearXNG in the image of the app.** That saves a service. But a fault in one program could then stop the other.
- **A SearXNG server of somebody else.** Strangers would see the search words.
- **SearXNG first and Tavily second.** That would save the free searches. But Tavily offers its searches to programs, and it often says how old a page is.
- **A second service with a key.** Those that we know have as few free searches, need a card or have unclear terms. [The decision on Tavily](web-search.md#reasons) lists them.

## What it costs

- **Google has not agreed to this.** SearXNG gets Google's results through the public search box of another website. [Google's terms](https://support.google.com/programmable-search/answer/1714300) want such searches to come from that website, and they forbid programs. Google can close this way on any day.
- **DuckDuckGo cannot replace Google.** It answered 20 of 32 searches at first. Later that night it did not answer this computer at all, while Google had refused none of more than 70 searches. Nobody knows where Google's limit is.
- Nobody has tried it on Railway yet. Search engines may refuse a data centre sooner than a home.
- It needs a second server. That took about 90 MB of memory, which costs about $1 a month on Railway if it never sleeps.
- Google and DuckDuckGo get the search words. They do not learn who asked.
- The pages come without a date.
- When a search engine changes, somebody has to update SearXNG by hand.

## What would make us change it

- Google closes this way or asks us to stop.
- The owner pays for Tavily, or finds a search with clear terms and enough free searches.
