# How we choose the model

30 Dec 2026 · In force when a DeepSeek key is configured

## Situation

A public question can send many pages to readers before the student gets one answer. Public notices and calendar updates also run when nobody is chatting. Using Gemini Helium for all of this puts the same price on repetitive reading and private reasoning. Asking the student to toggle a manual "public question" checkbox added UI clutter and could not cover follow-ups or profiled questions.

## Decision

Keep the Google key. With no `DEEPSEEK_API_KEY`, the app uses Gemini Helium throughout. Adding the key and restarting splits the research team automatically: **Gemini Helium** handles every step that sees the student's raw message, history, or profile, while [DeepSeek Flash](https://api-docs.deepseek.com/quick_start/pricing/) handles the high-volume reading of public sources and background jobs. The client sends requests directly to DeepSeek's [Responses API](https://api-docs.deepseek.com/api/create-response/) with `store=false`. The model alias is `deepseek-flash`. It serves V4.1 Flash at the time of this decision.

| Job | Model & [reasoning effort](https://api-docs.deepseek.com/guides/thinking_mode/) | When Helium helps |
| --- | --- | --- |
| Understand a question & check scope | Gemini Helium (`low`) | Always on Helium: sees the raw message, history, profile, and links, and prepares sanitized public research checks. |
| Choose public search results (Scout) | DeepSeek Flash (`none`) | Stays on Helium if the sanitized goal contains an identifier/URL, the run used the free-text profile `note`, or the chat includes a student-pasted URL. Skipped for a small result set. |
| Read each public source, including pictures (Reader) | DeepSeek Flash (`low`) | Same fallback rules as Scout. An invalid structured response to an image uses the existing second attempt on Helium (`image_review`). |
| Plan the next search or write a cited answer (Lead) | Gemini Helium (`low`) | Always on Helium: sees the full conversation context, verified reader quotes, and poster pictures, and resolves conflicts directly. |
| Use a public browser and finish | Gemini Helium | Always on Helium. |
| Screen titles, read individual public notices and rank the panel | DeepSeek Flash (`low`) | Personal notice matching always uses Helium. |
| Build the academic calendar | DeepSeek Flash (`high`) | The checks for dates, years, sources and removed entries still apply. A failed update preserves saved dates. |
| Prepare portal headings from the shipped catalog | DeepSeek Flash (`none`) | A live menu that lacks an exact local match stays in the private client. |

An outage does not automatically replay a session at the other provider.

## Why split the team instead of asking the student

Scouts and readers account for most input tokens in a search, yet they only need anonymized public checks and public BUFS pages. Running intake and the lead on Gemini Helium keeps raw student messages, chat history, free-text profile notes, student-pasted URLs, and detected personal identifiers off DeepSeek without adding any checkbox to the UI. It also applies automatically to follow-ups, retries, and questions that rely on non-identifying structured profile fields such as major or entry year.

The student portal, e-Class, timetable and private notice matching always use Google. No signed-in content, profile, or prior conversation is needed to prepare menus. The library card makes no model calls.

## Portal menus

An optional **paid** preparation step reads only labels and descriptions from the app's catalog. With the owner's approval, choose a new file outside the repository and the reports to prepare. For example, `uv run python -m scripts.prepare_portal_menus --output C:/Temp/bufs-menus.json credit_audit grades` prepares two reports. No sign-in is involved.

The file contains fingerprints and numbered choices. Preparation keeps a choice only when it selects the catalog label. Review the selected reports and file before setting `BUFS_MENU_PLAN` to its absolute path. Restart after changing it. The instructions, report, opened path and ordered labels must match, and the selected label is checked again. A missing, unreadable or mismatched file leaves the existing private choice in place. Permissions and the student's approval are still checked by the portal.

## What it costs

Estimates are in USD per million tokens. Cached input is already part of input. Each request uses its own rate at the start of the call. A correction on Helium uses Helium's price. See [DeepSeek prices](https://api-docs.deepseek.com/quick_start/pricing/) and [Google prices](https://aistudio.google.com/docs/pricing#gemini-helium).

| Model | Uncached input | Cached input | Output |
| --- | ---: | ---: | ---: |
| Flash, peak | 0.30 | 0.006 | 1.20 |
| Flash, off-peak | 0.15 | 0.003 | 0.60 |
| Helium | 1.50 | 0.075 | 7.50 |

Peak hours in Korea run from 10 am to 1 pm and 3 pm to 7 pm on weekdays, excluding Chinese public holidays. The exceptions in `app/core/ai/model.py` cover [2026](https://www.beijing.gov.cn/zhengce/zhengcefagui/202511/t20251104_4258873.html) and [2027](https://www.forestry.gov.cn/lyj/1/szxx/20261105/695102.html). Later years use the weekday schedule until the dates are updated. Receipts can be incomplete when a request fails. Compare estimates with provider invoices.

## What would change this decision

[Compare synthetic cases](../how-to/run-an-evaluation.md) (with and without `--helium-only`) before relying on this for student traffic. Check Korean dates on posters, source quotes, conflicting notices, response time and cost per supported answer. If quality falls or a provider changes its API, clear the DeepSeek key and restart to return to Helium.
