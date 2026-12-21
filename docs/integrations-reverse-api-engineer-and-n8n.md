# Evaluation: reverse-api-engineer and n8n-workflows for NextRole

Status: evaluation only (21 Dec 2026). Nothing here is installed or wired in.
Sources: the two repositories' READMEs (github.com/kalil0321/reverse-api-engineer,
github.com/Zie619/n8n-workflows) and this repository's `backend/hub` and `mobile/lib`.

## How NextRole works today (the part these tools would touch)

```
APK (Flutter)  --HTTPS + bearer token-->  hub API (FastAPI, backend/hub/api.py)
  Search tab      POST /api/v1/tools/global_search      -> run in the run queue (6 slots)
  Jobs tab        POST /api/v1/tools/list_jobs, GET /api/v1/review, POST /api/v1/review/actions
  Runs tab        GET  /api/v1/runs, /api/v1/runs/{id}, POST /api/v1/tools/cancel_run
  Schedule        POST /api/v1/tools/alarm_list|alarm_set|alarm_run_now  (scheduler.py)
                                     |
                                     v
        providers: JobSpy boards, career_scan / career_resolve (company sites),
        autopilot.py (apply + HR email, daily caps, cooldowns, STOP), selected_apply.py
```

The APK never talks to job sites. Every discovery, apply, email and retry runs
on the hub, which enforces the daily caps, the preview (dry-run) default, STOP
and the cooldowns in `hub/autopilot.py`. Both tools below must keep that
boundary: they may feed or call the hub, never bypass it.

## 1. reverse-api-engineer (RAE)

What it is: a Python CLI (MIT). A browser (driven by you or an LLM agent)
visits a site, the network traffic is saved as a HAR file, and an LLM writes a
typed API client for the endpoints the site actually uses.

### Where it fits

It is a developer-time code generator, not a runtime component.

| Use | Fit | Why |
| --- | --- | --- |
| Company career sites with a public JSON feed the hub does not cover yet (SmartRecruiters, custom careers APIs) | Good | Greenhouse, Ashby and Workday public endpoints are already used by `backend/hub/ats_preflight.py` and `backend/hub/ats/`; reuse those. For other sites a generated client for the public feed is faster and breaks less than parsing HTML. |
| Public job-board search endpoints that need no login | Possible, case by case | Only where the site's terms allow automated access, and never for an endpoint behind a bot challenge, captcha token, anti-bot header or rate limit. |
| Logged-in LinkedIn / Naukri / Indeed flows | No | Needs your session cookies (its `chrome-mcp` mode drives your real Chrome). Risks account bans, puts cookies in HAR files, and conflicts with the rule never to bypass bot protection, captchas or rate limits. Keep the existing browser-session apply path. |
| Inside the APK | No | It needs Python, Node, a browser and an LLM key. Android cannot run it, and the APK does not talk to job sites anyway. |

### Proposed workflow

1. A developer runs `reverse-api-engineer agent --url <public careers page> --prompt "list open jobs as JSON" --json` on a workstation (needs an LLM API key in the developer's environment, never in the repo).
2. Review the generated `api_client.py` by hand. Delete the HAR file afterwards; it can contain cookies and tokens and must not go in git or the brain.
3. Wrap the client as a provider module in `backend/hub` (for example `career_providers/<ats>.py`) behind the same interface `career_scan` uses, with the hub's request timeouts, a per-host rate limit and the existing `platform_state` cooldowns.
4. Add backend tests with a recorded, scrubbed JSON fixture (no live calls in CI).
5. Results land in the `jobs` table as today, so the APK shows them in Search results and the Jobs Pipeline with no app change.

Effort: about one day per ATS family, mostly review and tests. Ongoing cost is
LLM tokens only when a client is generated or regenerated.

## 2. n8n-workflows

What it is: a searchable catalogue (MIT) of 4,343 n8n workflow JSON files,
served by a small FastAPI + SQLite app. It is not n8n; using any of the
workflows needs a running n8n instance (self-hosted Docker or n8n Cloud).

### Overlap with what the hub already does

| Need | Already in the hub | n8n value |
| --- | --- | --- |
| Scheduled discovery and applies | Alarms (`scheduler.py`), run queue, daily caps | Low. A second scheduler would race the first and could exceed caps. |
| Retries | `retryable` state, `review/actions` retry, route cooldowns | Low to medium: a daily digest of what is retryable. |
| HR email sends | `send_hr_emails`, autopilot email with caps | Do not duplicate; sending must stay in the hub. |
| Follow-ups after no reply | Recruiter inbox scan and reply drafts exist; no timed follow-up sequence | Good fit (below). |
| Notifications and reporting | FCM / ntfy alerts, `tracker_report` | Good fit for Slack/Telegram/Sheets digests. |

### Workflows worth building (templates to adapt from the catalogue: Schedule trigger, HTTP Request, Gmail/IMAP, Google Sheets, Telegram/Slack)

1. **Follow-up reminder (email follow-ups).** Daily Schedule trigger -> `POST /api/v1/tools/list_jobs {"status":"emailed"}` -> keep jobs emailed 5+ days ago -> `GET /api/v1/emails/replies` (recruiter replies) to drop the ones that replied -> for the rest, call the hub's read-only `compose_email` tool (`{"job_id": ...}`, it drafts and never sends) and notify the owner. The owner sends from the app, so the hub's caps and STOP still apply.
2. **Retry digest (retries).** Morning Schedule trigger -> `list_jobs {"status":"retryable"}` and `GET /api/v1/review` -> one Telegram/Slack message with counts and a deep link into the app (`/review`). Retrying stays a tap in the Jobs Pipeline, which already asks preview or live.
3. **Discovery digest (job discovery).** After each alarm run, `GET /api/v1/runs` -> for finished `global-search` runs, `list_jobs {"run_id": ...}` -> post the top matches to Sheets/Notion/Telegram. Discovery itself stays on the hub's alarms.
4. **Weekly report.** `tracker_report` -> Google Sheets row and a chart; replaces nothing in the app.

### Rules for the n8n side

- Call only the hub API. The hub has one bearer token today (`JOBHUB_API_TOKEN`, `backend/hub/api.py`) with full authority, including live `apply_jobs` and `send_hr_emails`; there is no scoped or read-only token. Either add a read-only token to the hub first, or accept that n8n holds the full token. Keep it in n8n's credential store (never in workflow JSON committed to git, never in the brain).
- Until a scoped token exists, "read-only" is only a rule inside the workflows: call READ tools, or `dry_run: true`, and nothing live. Anything live goes through the app's confirmation.
- No n8n node talks to LinkedIn/Naukri/Indeed directly.
- Run n8n next to the hub (same Docker network) so the token never crosses the internet; the APK needs no change.
- Import catalogue workflows only after reading their nodes; community JSON can contain hard-coded webhooks or credentials placeholders.

## Recommendation

1. RAE: adopt as a developer tool for public company ATS feeds only. Start with one ATS used by companies in your search, behind a feature flag, with tests.
2. n8n: start with the read-only retry digest and the follow-up reminder that only creates drafts. Do not move scheduling or sending out of the hub.
3. Neither needs an APK change; results reach the Search, Jobs and Runs tabs through the existing API.

Both steps need your go-ahead before anything is installed or deployed.
