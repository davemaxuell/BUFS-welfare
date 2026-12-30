# How we choose the model

30 Dec 2026 · In force when a DeepSeek key is configured

## Situation

A public question can send many pages to readers before the student gets one answer. Public notices and calendar updates also run when nobody is chatting. Using Gemini Helium for all of this puts the same price on repetitive reading and private reasoning.

## Decision

Keep the Google key. With no `DEEPSEEK_API_KEY`, the app uses Gemini Helium throughout. Adding the key and restarting enables [DeepSeek Flash](https://api-docs.deepseek.com/quick_start/pricing/) for the following work. The client sends requests directly to DeepSeek's [Responses API](https://api-docs.deepseek.com/api/create-response/) with `store=false`. The model alias is `deepseek-flash`. It serves V4.1 Flash at the time of this decision.

| Job | Flash [reasoning effort](https://api-docs.deepseek.com/guides/thinking_mode/) | When Helium helps |
| --- | --- | --- |
| Understand a new public question | low | A normal typed question, personal context, a detected URL or identifier, a follow-up or a retry stays on Helium throughout. |
| Choose public search results | none | The scout can be skipped for a small result set. |
| Read each public source, including pictures | low | An invalid structured response to an image can use the existing second attempt on Helium. |
| Plan the next search or write a cited answer | high | If the first reply flags conflicting evidence and time remains, use the correction attempt for Helium at high effort. |
| Use a public browser and finish | low | Each browser stays with its original model. |
| Transcribe a public image or crop | low | Use [high image detail](https://api-docs.deepseek.com/guides/vision/) and separate transcript caches by model. |
| Summarize long browser history | low | The session's own model summarizes it. |
| Screen titles, read individual public notices and rank the panel | low for all three | Personal matching always uses Helium. |
| Build the academic calendar | high | The checks for dates, years, sources and removed entries still apply. A failed update preserves saved dates. |
| Prepare portal headings from the shipped catalog | none | A live menu that lacks an exact local match stays in the private client. |

For a comparison set `BUFS_DEEPSEEK_LEAD_EFFORT=max`. This changes only the public lead. Reviews use the original public inputs and the existing request budget. They do not receive another model's hidden reasoning. An outage does not automatically replay a session at the other provider.

## Why the student chooses

A second model call to classify every question would itself disclose the question and cost money. The [chat](../features/chat.md#public-questions) offers an explicit choice instead. A built-in example selects it until the student edits the example. The server removes the saved profile. It refuses the option on a follow-up or retry. Identifier checks are limited. A student can still type personal information into the public box. Public posts can contain names and contact details.

The student portal, e-Class, timetable and private notice matching still use Google. No signed-in content, profile, or prior conversation is needed to prepare menus. The library card gains no model calls.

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

[Compare synthetic cases](../how-to/run-an-evaluation.md) before relying on this for student traffic. Check Korean dates on posters, source quotes, conflicting notices, browser tool calls, response time and cost per supported answer. If quality falls or a provider changes its API, clear the DeepSeek key and restart to return to Helium.
