"""Career-page form filler (career_apply.py): which jobs to try (caps, dedupe) and recording each attempt.

career_apply re-exports every name.
"""
from __future__ import annotations

import json
import re
from pathlib import Path


# ---------------------------------------------------------------- selection, caps, bookkeeping
BOARD_RX = re.compile(r"(^|\.)(linkedin|naukri|indeed|glassdoor|monster|foundit|shine|timesjobs|instahyre|wellfound|ziprecruiter|google)\.", re.I)


def is_company_page(url: str) -> bool:
    """A job on the company's own site or ATS (not a job board, whose Apply buttons are handled by the platform bots)."""
    from urllib.parse import urlparse
    host = (urlparse(url or "").hostname or "")
    return bool(host) and not BOARD_RX.search(host)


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
    budget = int(limit or c["career_apply_max_per_run"])
    if not dry:
        ok, why = core.real_actions_allowed(profile)
        if not ok:
            return [], "real applications blocked: " + why
        with core.db() as db:
            done_today = db.execute("SELECT COUNT(*) FROM applications WHERE platform='career' AND status='applied' AND at>=?",
                                    (_day_start(),)).fetchone()[0]
        left = min(int(c["career_apply_max_per_day"]) - done_today,
                   int(profile["limits"]["max_applies_per_day_total"]) - core.applied_today())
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
    out, seen_companies = [], set()
    blocklist = {str(x).lower() for x in c.get("company_blocklist") or []}
    for j in rows:
        comp = str(j.get("company") or "").lower()
        target = j.get("apply_url") if is_company_page(j.get("apply_url") or "") else j.get("url", "")
        if not is_company_page(target) or any(b in comp for b in blocklist):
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
    return out, ("" if out else "no eligible company-page jobs")


def record(job: dict, r: dict, dry: bool) -> None:
    """Persist one attempt: attempts table, job status, and (when really applied) the applications table."""
    import autopilot
    import core
    st = r["status"]
    with core.db() as db:
        db.execute("INSERT INTO form_attempts(job_id,at,status,reason,screenshot,dry) VALUES(?,?,?,?,?,?)",
                   (job["id"], core.now_iso(), st, (r.get("reason") or "")[:300], r.get("screenshot", ""), 1 if dry else 0))
    note = f"form: {r.get('reason', '')}"[:200]
    if st == "applied":
        autopilot.set_job(job["id"], status="applied", reason="applied through the career-page form")
        with core.db() as db:
            db.execute("INSERT OR IGNORE INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,?,?)",
                       ("career", job.get("title", ""), job.get("company", ""), job.get("location", ""), job["url"], "applied",
                        core.now_iso()))
    elif st == "unconfirmed":
        # the form may have gone through: never also email this company about the same role
        autopilot.set_job(job["id"], status="form_unconfirmed", reason=note)
    elif st == "closed":
        autopilot.set_job(job["id"], status="skip", reason=note)
    elif st != "dry_filled":
        autopilot.set_job(job["id"], reason=note)  # stays scored: the email path may still reach this company
