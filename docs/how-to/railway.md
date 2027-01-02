# Test on Railway

Use one web service in the existing project and a new volume mounted at `/app/data`. SQLite creates the database there on the first start. The same volume holds the notice and calendar files. Leave the owner's saved chats on the owner's computer.

The student portal, e-Class and the library are real here. Testers sign in to them [with their own Chrome and our extension](sign-in-with-own-chrome.md#use-it-on-railway). Public questions still use the web and Gemini.

**Starting the service can cost money even when nobody visits.** Two background jobs can ask Gemini. Get the owner's approval before uploading code or starting the service. Use only fictional information in the chat and the profile. The [hosting checklist](host.md#before-you-invite-students) covers isolation of the public browser agent and student privacy.

**Everybody who knows the address can open the site and ask.** [An amount for the day](../features/research-reliability.md#the-amount-for-one-day) limits what each student and all of them together can cost. Each browser gets its own history. Close all private windows after testing on a shared device. Read [what to do before you invite students](host.md#before-you-invite-students) before you pass the address on.

**The username and the password are for developer mode only.** The switch in the settings asks for them. They stand in the service's **Variables** under `BUFS_STAGING_USERNAME` and `BUFS_STAGING_PASSWORD`. The username is `tester` when unset. In [developer mode](../features/account.md#developer-mode) no limit of the day holds, so give the login only to people who may spend your money without one. To turn developer mode off for everybody, change the password in Railway and redeploy.

## Check locally

Run these from the project folder with Docker running in Linux mode. The build downloads public packages. The tests use a dummy key, an empty temporary disk and no outside network.

```sh
docker build -f infrastructure/docker/railway/server.Dockerfile -t bufs-railway:trial .
uv run --frozen pytest tests/integration/test_railway.py tests/core/test_health.py tests/core/test_developer.py tests/features/student_portal/test_sample_records.py
```

The [Docker filter](../../.dockerignore) and [Railway filter](../../.railwayignore) allow the app, dependency manifests and the image's startup files. Both leave the legacy `railway.toml` on this computer. Tests check both with a made-up project. Review any new files under `app/` before uploading them. Keep keys in service variables only.

## Configure the existing project

1. Use the existing `bufs-welfare` service in the `staging` environment. For a new installation, use an empty service with the project root as its root directory. Set the [Dockerfile](../../infrastructure/docker/railway/server.Dockerfile) path to `infrastructure/docker/railway/server.Dockerfile`, region to [US West](https://docs.railway.com/deployments/regions), replicas to one and the health check to `/healthz`. Do not choose Singapore or the Netherlands, because [BUFS does not answer servers there](../decisions/railway-trial.md#decision). Leave the build and start commands empty. The service settings are authoritative. [railway.toml](../../railway.toml) records the values locally because Railway has [deprecated the file](https://docs.railway.com/config-as-code/reference).
2. Attach a new [persistent volume](https://docs.railway.com/volumes) to that service in the same region at exactly `/app/data`. Keep the volume between deployments. If you change the region later, Railway moves the volume too, and the site is down in the meantime. No separate database service is needed.
3. Choose the address the testers will use. To let in only some people, put an HTTPS proxy with a login of its own in front, and set `BUFS_PUBLIC_ORIGIN` to its exact origin, for example `https://trial.example.edu`. Preserve the original host and origin. When using a [Railway domain](https://docs.railway.com/networking/public-networking), the [startup script](../../infrastructure/docker/railway/start.sh) uses [`RAILWAY_PUBLIC_DOMAIN`](https://docs.railway.com/variables/reference) automatically. A generated domain is public, and the app asks nobody for a password. Do not generate one before the site may be open.
4. Set `BUFS_STAGING_PASSWORD` to a long random ASCII password for developer mode. Without it the site works, and nobody can turn developer mode on. With the owner's approval for Gemini use, add `GOOGLE_API_KEY` as a service variable. `GEMINI_API_KEY` also works. To use [DeepSeek Flash](../decisions/deepseek-first.md) for the notices, the calendar and other public work, add `DEEPSEEK_API_KEY` too. For pages outside BUFS and for [roadmaps](../features/roadmap.md), add `TAVILY_API_KEY`, the key for [Tavily](../decisions/web-search.md). To go on after its 1,000 free searches a month, [set up SearXNG](set-up-searxng.md) as a second service. The Google key stays required. Leave `PORT` to Railway. The image starts one server with one active question at a time, and beside it one roadmap, which opens no browser. It keeps the university scope check on.

## Upload only after approval

The [Railway CLI](https://docs.railway.com/cli/up) can upload from this folder. No GitHub remote is needed. Sign in with `railway login` and use [`railway link`](https://docs.railway.com/cli/link) to select the existing project, environment and service. Confirm the selection with `railway status`. Keep the ignore files enabled. Decline any offer to import local secrets.

The following command sends code to Railway and starts the deployment. Check the selected project first.

```sh
railway up --environment staging --service bufs-welfare
```

## Let it sleep

The server can sleep while nobody uses it. A sleeping server does not read the notice boards or the calendar. So a second, very small service opens its health address once an hour. That wakes the server, and the server does what is overdue. The cost of the AI stays about the same. **Not tried on Railway yet.** Get the owner's approval first, because both steps change the running project.

1. In the settings of `bufs-welfare`, turn on [Serverless](https://docs.railway.com/deployments/serverless). It takes effect with the next deployment.
2. In the same project and environment, add a service from the Docker image `curlimages/curl:8.24.0` and name it `wake`. It needs no code, volume, domain, variable or password.
3. Give `wake` this start command, with the address of the trial in place of the example:

   ```sh
   curl --fail --silent --show-error --max-time 60 --retry 6 --retry-delay 10 --retry-all-errors https://trial.example.edu/healthz
   ```

4. Set its [Cron Schedule](https://docs.railway.com/cron-jobs) to `0 * * * *` and its restart policy to **Never**. Never set a schedule on `bufs-welfare` itself. Railway expects a service with a schedule to end.

**Why every hour.** A board is due 3 hours after the last look, to the second. An alarm every 3 hours can come a moment too early, and the server can be asleep again before it looks the next time. With an alarm every hour, a check comes at most about an hour late.

**What to expect.** The server sleeps 5 to 10 minutes after it last sent something. An open page asks for the notices every 10 minutes, so it often keeps the server awake. The first visitor after a sleep waits a little and may see error 502. Loading the page again helps. The command tries again by itself for the same reason.

**Check it.** Close all pages of the trial and wait 15 minutes. Railway should show that the server sleeps. After the next full hour, `wake` should have ended without an error. Some hours later, open `/api/notices`. `checked_at` should be a few minutes after a full hour. Railway does not say whether a server that wakes starts again or goes on. Both should work. A server that starts looks at once, and one that goes on has its wait of 10 minutes behind it.

## Check the trial

- Railway's [health check](https://docs.railway.com/deployments/healthchecks) requests `GET /healthz`. Expect 200 and `ok` after the database opens. The response sets no browser cookie.
- Open the home page in a new private window. It loads without a password and shows the [bar for the day](../features/chat.md#what-is-left-today). Turn on developer mode in the settings with the login, and the bar goes away. If startup fails, check the volume path, HTTPS origin, key and build logs. A username without a password also stops the start, and so does a password that is not ASCII. Keep the image's entry point so it can give the service account access to the mounted disk.
- Check the academic calendar and notices separately. The health check only confirms server startup. If the feeds stay empty, compare access to the public BUFS pages from the service and from campus. The deployment logs show failed board reads. In `/api/notices`, `checked_at` is `null` until every board has loaded once. If it stays `null` while `/api/calendar` has public holidays, which come from other sites, BUFS does not answer the server. After a move, a board that failed is tried again within 6 hours, and the term dates within a day.
- With approval for a paid question and a real sign-in, ask how many credits are still needed for graduation in a Chrome with the extension. A window with the portal should open. After the sign-in there, the card should answer with the lines it has read. Close the card. The window should close too.
- With approval for a paid question and a real sign-in, ask about your loans in a Chrome with the extension. The sign-in window should close by itself, and the card should show what you have borrowed.
- After an approved restart, check the same browser's test chat. Saved chats stay on the volume. Private sessions and running questions end on restart. Plan for a pause during each update. [Back up the data](../architecture/data-and-storage.md#back-up-or-move-data) with the server stopped and the owner's permission.
