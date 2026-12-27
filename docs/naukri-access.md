# Naukri access and phone handoffs

## What is known

On 22 December 2026 the owner reported an HTTP 403 page titled “Access Denied”
for the signed-in landing page in the hosted Chromium session. The stored sign-in
was present. The earlier funnel recorded 205 saved Naukri jobs with no confirmed
applications and over 600 attempts. Those numbers are historical observations.
They do not identify the cause of the refusal.

Use **Menu → Application results** to see applied jobs divided by all saved jobs
for each source. Repeated attempts on one job count once. Emailed jobs do not
count as applied. The Naukri section counts distinct saved jobs offered for phone
review, including actionable preview cards, whether skipped or completed.
Opening a link records an app launch only. It is best effort and can be missed if
the device goes offline. Only an explicit owner confirmation while the current
task is a Naukri handoff contributes to the phone completion rate. “I already
applied” can therefore count without a recorded launch. Historical offers are
included, but older confirmations and launches are not inferred retroactively.
The authenticated endpoints are `GET /api/v1/conversion` and
`POST /api/v1/conversion/opened` with an integer `task_id`.

## Use job alerts during a search pause

Naukri offers [free job alerts by email](https://resume.naukri.com/frequently-asked-questions-faq/how-to-create-free-job-alerts/).
Set an alert for the roles and locations you want.

### Automatic discovery with Gmail

1. Send the alerts to the Gmail inbox linked under **Settings & Linked Accounts**.
2. Open **Menu → Naukri alerts → Automatic alerts** and turn on **Use Gmail for Naukri discovery**.
3. Tap **Import now** or wait for the next Autopilot discovery run with Naukri selected.
   Open **Review** to verify the employer and apply on your phone.

This setting persists across runs. It replaces hosted Naukri searches, including
JobSpy and the legacy board scanner, even after the cooldown ends. LinkedIn,
career sites and verified employer links continue independently. An unavailable
inbox never triggers a web retry. Turning the setting off restores hosted search
once any active cooldown expires. Changing Gmail accounts requires fresh consent.
The switch does not change application permissions or sign in to Naukri.

The server uses the existing Gmail connection in read-only mode. It checks up
to 20 recent inbox messages from the last three days using
[Gmail IMAP search](https://developers.google.com/workspace/gmail/imap/imap-extensions).
It accepts direct HTTPS job links only when Gmail reports a matching Naukri
sender domain and a passing DMARC result. Messages over 512 KiB, attachments
and redirects are skipped. It preserves read status and stores no email body.
It derives the preview from the listing address, removes tracking parameters,
checks the title filters and company blocklist against that text and skips
known job IDs. A URL can omit details, so verify the actual role and company.
Each import adds at most 30 jobs within the discovery budget, for phone review
only. It never opens a listing, contacts an employer or submits an application.

The authenticated settings endpoints are `GET /api/v1/naukri-alerts` and
`PUT /api/v1/naukri-alerts` with `{"enabled": true}` or `{"enabled": false}`.
The authenticated `POST /api/v1/naukri-alerts/sync` requires prior opt-in.
Status contains counts and configuration flags. It excludes addresses and credentials.

### Manual review on the phone

Copy direct job links from an alert into **Menu → Naukri alerts**.
For tracking links, open the job in
your usual browser and copy the final listing address. Only paste job links.

NextRole extracts direct HTTPS listing addresses on the device, removes query
parameters and fragments, and groups duplicate job IDs. Tap **Open job** to
review the listing yourself. Pasting does not contact the server, read a
mailbox, save a job, update conversion counts or start an application. Existing
Phone apply handoffs remain available in Review.

The server already uses [Playwright](https://github.com/microsoft/playwright-python).
Browser discovery uses the configured display when present. It checks the first
HTTP response and can use readable listings while deferred scripts are still
loading, within a single 25-second navigation budget. On an access denial,
rate limit, server error or navigation failure it stops the search and pauses
the source for six hours. Mixed searches skip Naukri and keep the other boards.
An HTTP/2 stream failure or timeout alone cannot establish why access failed.
Changing HTML parsers cannot recover a page the server never returned.

## Read-only verification

Use one currently active listing and the normal signed-in landing page. Compare
the owner's normal interactive browser with the hosted interactive browser and
the app's browser in that order. Record the UTC time, page type, HTTP result,
redacted request reference and whether the expected title and company are
present. A saved session, an HTTP 200 login page and a healthy Job Hub API do not
show that the job page works. Stop repeated attempts after a refusal.

If only the app fails, check its actual profile selection, session expiry,
headed browser and display startup, redirect handling, target URL and page
classification. If both hosted paths fail, keep phone review available while
the provider investigates. Do not collect cookies or authorization headers.
Verify access again after an ordinary session reload before closing the issue.

Automated discovery now treats an HTTP/2 transport error or navigation timeout
as a stop signal: it ends the current batch, saves only listings already visible
for owner review, and places Naukri discovery on a six-hour cooldown. A scheduler
timeout follows the same cooldown and retains any complete handoff lines emitted
before the process stopped. The apply flow likewise stops the remaining Naukri
jobs after a known pre-submit transport failure, creates phone handoffs, and
places live runs on the configured platform cooldown. This avoids repeating
requests into a tarpit; it does not attempt to disguise automation, rotate
identities, or route around a refusal. Use the ordinary interactive browser,
the phone handoff, or the support path below to proceed.

## Draft for owner review

Send only after the owner chooses to contact Naukri jobseeker support
at jobseekersupport@naukri.com. Include the most recent timestamp and a
sanitized reference number if the denial page provides one.

> Subject — Access denied when opening a jobseeker page in a hosted browser
>
> Hello Naukri Support,
>
> I use a personal job search assistant. On 22 December my hosted Chromium
> browser received HTTP 403, “Access Denied”, while opening the jobseeker
> landing page at /mnjuser/homepage. A saved login was present. I cannot tell
> from that response whether the session expired or this type of access is
> restricted. Could you check the refusal and advise what access methods are
> supported for viewing postings and completing applications? If an approved
> integration or a fresh account verification is needed, please let me know
> how to proceed.
>
> Thank you.
