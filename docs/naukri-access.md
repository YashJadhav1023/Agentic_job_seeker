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
