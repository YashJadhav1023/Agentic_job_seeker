"""Safe Indeed JobSpy intake and phone-apply handoffs (no browser login or scraping bypasses)."""
from __future__ import annotations

import json
import os
import re
import uuid
from urllib.parse import parse_qsl, urlsplit

import core
from posting_identity import PostingIndex

DENIED = "Indeed refused the server's browser (HTTP 403). Open the posting on your phone. Nothing was sent."
PHONE_REASON = "Indeed blocks server-side applications. Open the posting on your phone. Nothing was sent."
NETWORK_FAILURE = "Indeed's server-side browser could not open this posting. Open it on your phone. Nothing was sent."

_HOST_RX = re.compile(r"^(?:indeed\.com|(?:www|[a-z]{2})\.indeed\.com)$")
_JK_RX = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def _clean_text(value) -> str:
    if value is None:
        return ""
    try:
        import math

        if isinstance(value, float) and math.isnan(value):
            return ""
    except TypeError:
        pass
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value).strip()


def _is_indeed_host(host: str) -> bool:
    h = (host or "").lower().rstrip(".")
    return h == "indeed.com" or h.endswith(".indeed.com")


def posting_url(value: str) -> str:
    """Return a canonical Indeed /viewjob?jk=<id> URL, never a search, login, or redirect URL."""
    try:
        raw = str(value or "").strip()
        u = urlsplit(raw)
        host = (u.hostname or "").lower()
        if (
            u.scheme != "https"
            or not _HOST_RX.fullmatch(host)
            or u.port not in (None, 443)
            or u.username is not None
            or u.password is not None
            or "\\" in u.netloc
            or u.path.rstrip("/") != "/viewjob"
        ):
            return ""
        jks = [v for k, v in parse_qsl(u.query, keep_blank_values=True, max_num_fields=40) if k == "jk"]
        if len(jks) != 1 or not _JK_RX.fullmatch(jks[0]):
            return ""
        return f"https://{host}/viewjob?jk={jks[0]}"
    except ValueError:
        return ""


def direct_apply_url(value: str) -> str:
    """Return a validated external employer/ATS apply URL, rejecting Indeed and private hosts."""
    import career_apply
    import selected_apply

    url = selected_apply._web_url(_clean_text(value))
    if not url:
        return ""
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""
    if _is_indeed_host(host):
        return ""
    if career_apply.is_company_page(url) or career_apply.is_form_host(url):
        return url
    return ""


def handoff(url: str, reason: str = PHONE_REASON) -> dict:
    """An owner action on their phone, never evidence of a submission."""
    return {
        "status": "manual",
        "reason_code": "apply_yourself",
        "reason": reason,
        "job_url": posting_url(url),
        "submission_attempted": False,
        "submission_confirmed": False,
        "filled": 0,
    }


def phone_url(method: str, state: str, url: str, result: dict) -> str:
    """Shared eligibility gate for Indeed review cards and conversion counts."""
    if (
        method != "indeed"
        or state == "login_required"
        or result.get("status") == "captcha"
        or result.get("reason_code") != "apply_yourself"
        or result.get("submission_attempted") is not False
    ):
        return ""
    return posting_url(url)


def save_job_or_review(card: dict, profile: dict) -> str:
    """Save a JobSpy Indeed listing as 'direct' (employer ATS link) or 'phone' (1-tap handoff)."""
    import autopilot
    import selected_apply

    url = posting_url(_clean_text(card.get("job_url")) or _clean_text(card.get("url")))
    title = _clean_text(card.get("title"))
    company = _clean_text(card.get("company"))
    if (
        not url
        or not title
        or not company
        or autopilot.stopped()
        or not autopilot.title_ok(profile, title)
        or any(
            str(x).casefold() in company.casefold()
            for x in autopilot.cfg(profile).get("company_blocklist") or []
        )
    ):
        return ""

    jk = parse_qsl(urlsplit(url).query)[0][1]
    ext_id = _clean_text(card.get("id")) or f"in-{jk}"
    location = _clean_text(card.get("location"))
    posted = _clean_text(card.get("date_posted")) or _clean_text(card.get("posted"))
    description = _clean_text(card.get("description"))
    company_site = _clean_text(card.get("company_url_direct")) or _clean_text(card.get("company_site"))
    direct = direct_apply_url(_clean_text(card.get("job_url_direct")) or _clean_text(card.get("apply_url")))

    if direct:
        saved = autopilot.save_job({
            "source": "jobspy-indeed",
            "ext_id": ext_id,
            "url": url,
            "title": title,
            "company": company,
            "location": location,
            "posted": posted,
            "description": description,
            "apply_type": "unknown",
            "apply_url": direct,
            "company_site": company_site,
        })
        if not saved:
            return ""
        with core.db() as db:
            db.execute(
                "UPDATE jobs SET resolve_note='direct apply link from the job board' "
                "WHERE url=? AND COALESCE(resolve_note,'')=''",
                (url,),
            )
        return "direct"

    job = {
        "source": "jobspy-indeed",
        "ext_id": ext_id,
        "url": url,
        "title": title,
        "company": company,
        "location": location,
        "description": description,
    }
    now = core.now_iso()
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        known = PostingIndex(
            dict(r) for r in db.execute("SELECT id,source,ext_id,url,company,title FROM jobs")
        )
        row = known.find(job)
        if row:
            job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone())
            if (
                posting_url(job["url"]) != url
                or job["status"] not in ("new", "scored", "no_contact", "error")
                or direct_apply_url(job.get("apply_url") or "")
                or db.execute("SELECT 1 FROM application_tasks WHERE job_id=?", (job["id"],)).fetchone()
            ):
                return ""
        if selected_apply.active_task(db, job, url) or selected_apply._submission_guard(db, job, url):
            return ""
        if not row:
            job["id"] = db.execute(
                "INSERT INTO jobs(source,ext_id,url,title,company,location,posted,description,company_site,"
                "matched,jd_emails,status,reason,found_at,updated_at) "
                "VALUES('jobspy-indeed',?,?,?,?,?,?,?,?,'[]','[]','blocked',?,?,?)",
                (ext_id, url, title, company, location, posted, description, company_site, PHONE_REASON, now, now),
            ).lastrowid
        result = {
            **handoff(url),
            "application_method": "indeed",
            "state": "needs_review",
            "job_id": job["id"],
            "dry_run": True,
        }
        db.execute(
            "INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,"
            "created_at,updated_at,result) VALUES(?,?,?,'indeed',?,1,'needs_review',?,?,?,?)",
            (
                uuid.uuid4().hex,
                job["id"],
                os.environ.get("JOBHUB_RUN_ID", ""),
                url,
                job.get("status", "blocked"),
                now,
                now,
                json.dumps(result),
            ),
        )
    return "phone"
