"""Career-page form filler (career_apply.py): which jobs to try (caps, dedupe) and recording each attempt.

career_apply re-exports every name.
"""
from __future__ import annotations

import json
import re
from pathlib import Path


# ---------------------------------------------------------------- selection, caps, bookkeeping
BOARD_RX = re.compile(r"(^|\.)(linkedin|naukri|indeed|glassdoor|monster|foundit|shine|timesjobs|instahyre|wellfound|ziprecruiter|google)\.", re.I)


def is_company_page(url: str, company: str = "") -> bool:
    """A job on the company's own site or ATS (not a job board, whose Apply buttons are handled by the platform bots, and not
    any other site that shows other companies' jobs). company: a job site's own job on its own site is its company page."""
    import career_resolve
    from urllib.parse import urlparse
    try:
        parsed = urlparse(url or "")
        host = parsed.hostname or ""
    except (TypeError, ValueError):
        return False
    return parsed.scheme in ("http", "https") and bool(host) and not parsed.username and not parsed.password and not BOARD_RX.search(host) \
        and not career_resolve.is_job_site(url, company)


def _cfg(profile: dict) -> dict:
    import autopilot  # lazy: autopilot imports this module only inside form_phase
    return autopilot.cfg(profile)


def _day_start() -> str:
    import core
    return core.start_of_today_iso()


def eligible(profile: dict, ids: list | None = None, limit: int | None = None, dry: bool = True) -> tuple:
    """-> (jobs, why_not). Applies every guard that does not need a browser."""
    import core
    from datetime import datetime, timedelta
    c = _cfg(profile)
    if not c["career_apply"] and not ids:
        return [], "career_apply is off (autopilot.career_apply: false)"
    if (core.ROOT / "data" / "STOP").exists():
        return [], "kill-switch file data/STOP exists"
    rp = (profile.get("applicant") or {}).get("resume_path", "")
    if not rp or not Path(rp).exists():
        return [], "no resume file: upload one in the app first"
    import resume
    if why := resume.problem(rp):
        return [], f"the saved resume {why}: upload it again in the app"
    budget = int(limit or c["career_apply_max_per_run"])
    if not dry:
        ok, why = core.live_apply_allowed(profile)
        if not ok:
            return [], "real applications blocked: " + why
        import selected_apply
        with core.db() as db:
            # Applied plus unconfirmed live submissions of today (L5), read in one statement (N16); it also syncs
            # the vendored bots' applications.
            total_used = selected_apply._used_today(db)
            _, career_used = selected_apply._cap_usage(db)
        total_cap, career_cap = core.apply_limits(profile)  # checked by live_apply_allowed above
        left = min(career_cap - career_used, total_cap - total_used)
        if left <= 0:
            return [], "daily application cap reached"
        budget = min(budget, left)
    cutoff = (datetime.now() - timedelta(days=int(c["career_apply_retry_days"]))).isoformat()
    company_cut = (datetime.now() - timedelta(days=int(c["career_apply_company_days"]))).isoformat()
    with core.db() as db:
        if ids:
            q = ",".join("?" * len(ids))
            rows = [dict(r) for r in db.execute(f"SELECT * FROM jobs WHERE id IN ({q})", ids)]
        else:
            rows = [dict(r) for r in db.execute("SELECT * FROM jobs WHERE status IN ('scored','queued','no_contact') ORDER BY score DESC")]
        applied_companies = {str(r[0]).lower() for r in db.execute(
            "SELECT company FROM applications WHERE platform='career' AND status='applied' AND at>=?", (company_cut,))}
        attempts = {r[0]: (r[1], r[2]) for r in db.execute("SELECT job_id, COUNT(*), MAX(at) FROM form_attempts WHERE dry=0 GROUP BY job_id")}
        blocked_urls = {r[0] for r in db.execute(
            "SELECT url FROM applications WHERE status IN ('applied','already_applied','unconfirmed')")}
        import selected_apply
        # Its questions were answered since: attempts made without those answers no longer count.
        for jid, before in selected_apply.answers_reopened(db).items():
            n, last = attempts.get(jid, (0, ""))
            attempts[jid] = (n - before, last) if n > before else (0, "")
    import autopilot
    out, seen_companies = [], set()
    location_holds = []
    blocklist = {str(x).lower() for x in c.get("company_blocklist") or []}
    for j in rows:
        if mismatch := autopilot.location_mismatch(profile, j):
            if ids:
                location_holds.append(f"Job {j['id']}: {mismatch}")
            continue  # before company deduplication and the per-run limit
        if j.get("status") in ("applied", "already_applied", "emailed", "form_submitted", "form_unconfirmed", "closed"):
            continue  # even explicit selection must not submit the same application again
        comp = str(j.get("company") or "").lower()
        target = j.get("apply_url") if is_company_page(j.get("apply_url") or "", comp) else j.get("url", "")
        if target in blocked_urls or j.get("url") in blocked_urls:
            continue
        if not is_company_page(target, comp) or any(b in comp for b in blocklist):
            continue
        j = {**j, "board_url": j.get("url", ""), "url": target}  # the form filler opens the company page
        if not ids:
            if json.loads(j.get("jd_emails") or "[]"):
                continue  # the posting itself asks for an email: the email path is the right channel
            n, last = attempts.get(j["id"], (0, ""))
            if n >= int(c["career_apply_max_attempts"]) or (last and last > cutoff):
                continue
            if comp and (comp in applied_companies or comp in seen_companies):
                continue
        seen_companies.add(comp)
        out.append(j)
        if len(out) >= budget:
            break
    return out, ("; ".join(location_holds) or ("" if out else "no eligible company-page jobs"))


def _write_record(db, job: dict, r: dict, dry: bool, platform: str, st: str, at: str, note: str,
                  keep_attempt_time: bool) -> None:
    if not (r.get("not_attempted") is True and st == "error" and r.get("submission_attempted") is False):
        db.execute("INSERT INTO form_attempts(job_id,at,status,reason,screenshot,dry) VALUES(?,?,?,?,?,?)",
                   (job["id"], at, st, (r.get("reason") or "")[:300], r.get("screenshot", ""), 1 if dry else 0))
    if dry:
        return
    if st in ("applied", "already_applied", "unconfirmed"):
        previous = db.execute("SELECT status FROM applications WHERE url=?", (job["url"],)).fetchone()
        db.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?) "
                   "ON CONFLICT(url) DO UPDATE SET status=excluded.status,"
                   "at=CASE WHEN ? THEN applications.at ELSE excluded.at END,platform=excluded.platform "
                   "WHERE applications.status NOT IN ('applied','already_applied')",
                   (platform, job.get("title", ""), job.get("company", ""), job.get("location", ""), job["url"], st, at,
                    1 if keep_attempt_time else 0))
        historical = previous and previous["status"] in ("applied", "already_applied")
        job_status = "form_unconfirmed" if st == "unconfirmed" and not historical else "applied"
        db.execute("UPDATE jobs SET status=?,reason=?,updated_at=? WHERE id=?", (job_status, note, at, job["id"]))
    elif st == "closed":
        db.execute("UPDATE jobs SET status='skip',reason=?,updated_at=? WHERE id=?", (note, at, job["id"]))
    elif st != "dry_filled":
        db.execute("UPDATE jobs SET reason=?,updated_at=? WHERE id=?", (note, at, job["id"]))


def record(job: dict, r: dict, dry: bool, platform: str = "career", keep_attempt_time: bool = False, db=None) -> None:
    """Persist attempt, outcome and exact target URL atomically. Dry runs never change application state.

    keep_attempt_time: a later confirmation (e.g. the employer's email) keeps the application's original time.
    db: optional open connection already inside a transaction."""
    import core
    if platform not in {"career", "linkedin", "naukri", "indeed"}:
        raise ValueError("unsupported application platform")
    st = r["status"]
    if st == "applied" and not dry and r.get("submission_confirmed") is not True:
        st = "unconfirmed"
        r.update(status=st, submission_confirmed=False, reason="no new submission evidence was supplied")
    at = core.now_iso()
    note = f"{platform} form: {r.get('reason', '')}"[:300]
    if db is not None:
        _write_record(db, job, r, dry, platform, st, at, note, keep_attempt_time)
        return
    with core.db() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _write_record(conn, job, r, dry, platform, st, at, note, keep_attempt_time)
