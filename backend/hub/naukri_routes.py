"""Use employer links published with a Naukri posting, without fetching the board."""
from __future__ import annotations

import json
import os
import re
import uuid
from urllib.parse import parse_qsl, urlsplit

import ats_preflight
import core
from posting_identity import PostingIndex

DENIED = "Naukri refused the server's browser (HTTP 403). Open the posting on your phone. Nothing was sent."
ALERT = "Saved from a Naukri job alert. Check the employer and apply on your phone. Nothing was sent."
PAUSED = "Naukri blocked this batch. Open the posting on your phone. Nothing was sent."
NETWORK_FAILURE = "Naukri's server-side browser could not open this posting. Open it on your phone. Nothing was sent."
LOGIN_BLOCKED = ("Naukri is blocking the server's browser at sign-in (HTTP/2 error). "
                 "Naukri is paused. Apply on Naukri yourself. Nothing was sent.")
_TRANSIENT_NAVIGATION_ERRORS = {
    "NAVIGATION_TIMEOUT", "ERR_CONNECTION_RESET", "ERR_CONNECTION_CLOSED", "ERR_CONNECTION_ABORTED",
    "ERR_CONNECTION_TIMED_OUT", "ERR_TIMED_OUT", "ERR_NETWORK_CHANGED", "ERR_INTERNET_DISCONNECTED",
    "ERR_EMPTY_RESPONSE", "ERR_TEMPORARILY_THROTTLED", "ERR_HTTP2_PROTOCOL_ERROR", "ERR_QUIC_PROTOCOL_ERROR",
    "ERR_CONNECTION_REFUSED",
}


def denial_pause(reason: str) -> bool:
    """Only a known pre-submit board refusal permits the phone flow during a pause."""
    return reason in (DENIED, NETWORK_FAILURE, LOGIN_BLOCKED, "Naukri HTTP 403 Access Denied", "HTTP 403 Access Denied")


def navigation_failure(result: dict) -> bool:
    """Only a known pre-submit navigation failure can be converted to a phone handoff."""
    if result.get("submission_attempted") is not False or result.get("submission_confirmed") is not False:
        return False
    if result.get("reason_code") == "navigation_stalled":
        return result.get("last_stage") in ("browser_start", "session_check", "navigation")
    return (result.get("reason_code") == "navigation_failed"
            and result.get("network_error") in _TRANSIENT_NAVIGATION_ERRORS)


def handoff(url: str, reason: str = DENIED) -> dict:
    """An owner action, never evidence of a submission."""
    return {"status": "manual", "reason_code": "apply_yourself", "reason": reason,
            "job_url": posting_url(url), "submission_attempted": False, "submission_confirmed": False, "filled": 0}


def phone_url(method: str, state: str, url: str, result: dict) -> str:
    """The same actionable handoff must drive both review cards and conversion counts."""
    if (method != "naukri" or state == "login_required" or result.get("status") == "captcha"
            or result.get("reason_code") != "apply_yourself" or result.get("submission_attempted") is not False):
        return ""
    return posting_url(url)


def posting_url(value: str) -> str:
    """Return a plain Naukri job URL, never a search, login or redirect URL."""
    try:
        u = urlsplit(str(value or "").strip())
        if (u.scheme != "https" or u.hostname not in ("www.naukri.com", "naukri.com")
                or u.port not in (None, 443) or u.username is not None or u.password is not None
                or not re.fullmatch(r"/job-listings-[\w.-]+-\d+/?", u.path, re.ASCII)):
            return ""
        return u._replace(query="", fragment="").geturl()
    except ValueError:
        return ""


# Only an explicit application instruction on its own line. Never treat an arbitrary
# URL, a company's home page or a title search as permission to use a different job.
_APPLY_LINK = re.compile(
    r"^[ \t]*[-*•]?[ \t]*\[?(?:apply(?:\s+(?:here|now|at|via|online|link))?|application link)"
    r"\]?[ \t]*(?:[:\-–]|\bat\b)?\s*[(<]?(https?://[^\s<>\"')]+)",
    re.I | re.M,
)


def advertised_ats(job: dict) -> str:
    """Candidate only. The worker must verify employer, posting ID, role and location before use."""
    if not posting_url(job.get("url")) or not job.get("title") or not job.get("company"):
        return ""
    description = str(job.get("description") or "")
    matches = _APPLY_LINK.findall(description)
    if len(matches) != 1 or len(re.findall(r"https?://", description, re.I)) != 1:
        return ""
    try:
        u = urlsplit(matches[0].rstrip(".,;"))
        if (u.username is not None or u.password is not None or u.fragment or "\\" in u.netloc
                or any(x in (".", "..") for x in u.path.split("/"))
                or any(not k.lower().startswith("utm_") and k.lower() not in {"gh_src", "source", "ref"}
                       for k, _ in parse_qsl(u.query, keep_blank_values=True, max_num_fields=20))):
            return ""
        link = u._replace(query="").geturl()
        return link if ats_preflight.endpoint(link) else ""
    except ValueError:
        return ""


def employer_jobs(profile: dict, config: dict, dry: bool, limit: int) -> list[int]:
    """Ranked, eligible Naukri jobs that don't need any Naukri session or request."""
    import autopilot
    import selected_apply
    if not config.get("career_apply", True) or autopilot.stopped():
        return []
    limit = min(limit, int(config["career_apply_max_per_run"]), 100)
    ids = []
    with core.db() as db:
        for row in db.execute("SELECT * FROM jobs WHERE status='scored' AND url LIKE 'https://%naukri.com/job-listings-%' "
                              "ORDER BY score DESC, id DESC"):
            if len(ids) >= limit:
                break
            job = dict(row)
            if not posting_url(job["url"]) or not autopilot.title_ok(profile, job.get("title") or ""):
                continue
            chosen = selected_apply.route(job)
            if chosen["application_method"] == "career":
                if job.get("resolve_note") != "verified explicit employer application link":
                    continue
            elif not advertised_ats(job):
                continue
            reason, _ = selected_apply.job_ineligible_reason(db, job, chosen, config, dry, profile=profile)
            if not reason:
                ids.append(job["id"])
    return ids


def save_for_review(card: dict, profile: dict, *, from_alert: bool = False) -> bool:
    """Keep a visible card or an alert outside scoring, auto-apply and email."""
    import autopilot
    import selected_apply
    url = posting_url(card.get("url"))
    title = str(card.get("title") or "").strip()
    company = str(card.get("company") or "").strip()
    reason = ALERT if from_alert else DENIED
    employer_text = title if from_alert else company
    if (not url or not title or not company or autopilot.stopped() or not autopilot.title_ok(profile, title)
            or any(str(x).casefold() in employer_text.casefold() for x in autopilot.cfg(profile).get("company_blocklist") or [])):
        return False
    job = {"source": "naukri", "url": url, "ext_id": url.rstrip("/").rsplit("-", 1)[-1],
           "title": title, "company": company, "location": str(card.get("location") or "").strip()}
    now = core.now_iso()
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        known = PostingIndex(dict(r) for r in db.execute("SELECT id,source,ext_id,url,company,title FROM jobs"))
        row = known.find(job)
        if from_alert and row:
            return False  # An email must never change an existing posting or its workflow.
        if row:
            job = dict(db.execute("SELECT * FROM jobs WHERE id=?", (row["id"],)).fetchone())
            if (posting_url(job["url"]) != url or job["status"] not in ("new", "scored", "no_contact", "error")
                    or db.execute("SELECT 1 FROM application_tasks WHERE job_id=?", (job["id"],)).fetchone()):
                return False
        if selected_apply.active_task(db, job, url) or selected_apply._submission_guard(db, job, url):
            return False
        if not row:
            job["id"] = db.execute(
                "INSERT INTO jobs(source,ext_id,url,title,company,location,matched,jd_emails,status,reason,found_at,updated_at) "
                "VALUES('naukri',?,?,?,?,?,'[]','[]','blocked',?,?,?)",
                (job["ext_id"], url, title, company, job["location"], reason, now, now)).lastrowid
        result = {**handoff(url, reason), "application_method": "naukri", "state": "needs_review", "job_id": job["id"],
                  "dry_run": True}
        db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,"
                   "created_at,updated_at,result) VALUES(?,?,?,'naukri',?,1,'needs_review',?,?,?,?)",
                   (uuid.uuid4().hex, job["id"], os.environ.get("JOBHUB_RUN_ID", ""), url,
                    job.get("status", "blocked"), now, now, json.dumps(result)))
    return True
