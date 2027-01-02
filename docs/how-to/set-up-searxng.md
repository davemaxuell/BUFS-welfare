# Set up SearXNG for more web searches

Tavily answers 1,000 searches a month for free. With a small [SearXNG](https://docs.searxng.org) server beside the app, the web stays open after that. SearXNG also steps in when Tavily is down or gets too many searches at once. Its searches cost nothing and have no monthly limit.

**Read [what it costs](../decisions/searxng.md#what-it-costs) first.** Its results come mostly from Google. Google has not agreed to this, and it can refuse at any time.

The app only needs the address of the server, `SEARXNG_URL`. Keep `TAVILY_API_KEY` too. Without it the app never searches the wider web.

## On Railway

**Not tried on Railway yet.** Get the owner's approval first, because this adds a service to the running project.

1. In the project and environment of `bufs-welfare`, add a service from the Docker image `searxng/searxng:2026.10.24-ef0ec03da` and name it `searxng`. It needs no code, volume, variable or password.
2. Give it this start command. The first half allows the kind of answer that the app reads. The second half starts the image as usual.

   ```sh
   /bin/sh -c "echo 'search: {formats: [json]}' >> /usr/local/searxng/settings.template.yml && exec /usr/local/searxng/entrypoint.sh"
   ```

3. Turn on [Serverless](https://docs.railway.com/deployments/serverless), so that it sleeps while nobody needs it. A search wakes it. The app tries for about 8 seconds to connect, and SearXNG took 3 seconds to start in our trial.
4. Give it no public domain. Otherwise strangers could search through it, and the search engines would soon refuse it.
5. Deploy it. Then add the variable `SEARXNG_URL` with the value `http://searxng.railway.internal:8080` to `bufs-welfare`, and deploy that service too.

**What Railway charges.** SearXNG took about 90 MB of memory in our trial. At [$10 a month for each GB](https://docs.railway.com/pricing/plans) that is about $1 a month if it never sleeps.

## On a computer with Docker

This has not been tried either, because the owner's computer has no Docker.

```sh
docker run --rm --publish 127.0.0.1:8080:8080 --entrypoint /bin/sh searxng/searxng:2026.10.24-ef0ec03da -c "echo 'search: {formats: [json]}' >> /usr/local/searxng/settings.template.yml && exec /usr/local/searxng/entrypoint.sh"
```

Put `SEARXNG_URL=http://127.0.0.1:8080` into `.env` and start the app again.

## Check it

This searches once, without Tavily and without an AI. It should print `10`.

```sh
uv run --env-file .env python -c "from web_tools.searxng import searxng_search; print(len(searxng_search('nurse jobs in Korea').hits))"
```

On Railway, open a shell in the app with `railway ssh --environment staging --service bufs-welfare`. Write `/app/.venv/bin/python` in place of `uv run --env-file .env python`.

Later the log of the app says which search failed and why.

| In the log | What it means |
| --- | --- |
| `Tavily gave no results (used_up)` | The free searches of this month are gone. SearXNG answers now. The app tries Tavily again once an hour. |
| `SearXNG gave no results (network)` | Nobody answers at the address. See whether the server runs and whether `SEARXNG_URL` begins with `http://`. |
| `SearXNG gave no results (not_configured)` | The server does not allow JSON. Look at its start command. |
| `SearXNG gave no results (rate_limited)` | A search engine refused, and the other one found nothing. |

## When the searches stop working

Google and DuckDuckGo change their pages, and an old SearXNG can then read nothing. Choose a newer version from [the list of images](https://hub.docker.com/r/searxng/searxng/tags). Change it on the server and on this page, and check it again.

`ENGINES` in `app/tools/web_tools/searxng.py` names the search engines. The [privacy page](../features/account.md#the-privacy-page) has to name the same companies, and a test compares the two.
