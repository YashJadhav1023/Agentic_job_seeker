"""Apply only to explicitly selected postings, with durable per-job progress.

The selected path never launches a discovery bot or falls back to email. Browser
sessions and the existing form engine are reused for LinkedIn, Naukri and ATS sites.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit
import uuid

import core
from posting_identity import canonical_posting_url

ACTIVE = ("queued", "running")
REVIEW_STATES = ("requires_input", "login_required", "needs_review", "form_unconfirmed", "failed")
OUTCOMES = {"unresolved": "requires_input", "login": "login_required", "captcha": "requires_input",
            "no_form": "needs_review", "unconfirmed": "form_unconfirmed", "error": "failed",
            "dry_filled": "previewed", "preview_ready": "previewed", "closed": "closed", "stopped": "cancelled"}


def job_ids(values) -> list[int]:
    if not isinstance(values, list) or not values or len(values) > 100:
        raise ValueError("job_ids must contain between 1 and 100 selected job IDs")
    if any(type(value) is not int or value <= 0 for value in values):
        raise ValueError("Every job ID must be a positive integer")
    return list(dict.fromkeys(values))


def dry_mode(value, profile: dict) -> bool:
    if value is None:
        value = (profile.get("safety") or {}).get("dry_run_default", True)
    if type(value) is not bool:
        raise ValueError("dry_run must be true or false")
    return value


def _web_url(value: str) -> str:
    value = str(value or "").strip()
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower().rstrip(".")
        if parsed.scheme not in ("https", "http") or not host or parsed.username or parsed.password:
            return ""
        if host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
            return ""
        try:
            if not ipaddress.ip_address(host).is_global:
                return ""
        except ValueError:
            if "." not in host:
                return ""
        _ = parsed.port
    except ValueError:
        return ""
    return canonical_posting_url(value)


def route(job: dict) -> dict:
    import career_apply
    original = _web_url(job.get("url"))
    external = _web_url(job.get("apply_url"))
    target = external if external and (career_apply.is_company_page(external) or career_apply.is_form_host(external)) else original
    if not target:
        raise ValueError("The posting has no usable public HTTP(S) application URL")
    host = (urlsplit(target).hostname or "").lower().rstrip(".")
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        if not re.search(r"/jobs/view/", urlsplit(target).path):
            raise ValueError("Select a LinkedIn job detail page, not a search or profile page")
        method = "linkedin"
    elif host == "naukri.com" or host.endswith(".naukri.com"):
        if not urlsplit(target).path.startswith("/job-listings"):
            raise ValueError("Select a Naukri job detail page, not a search or login page")
        method = "naukri"
    elif career_apply.is_company_page(target) or career_apply.is_form_host(target):
        method = "career"
    else:
        raise ValueError("This board needs its employer application link before automatic form filling")
    return {"job_id": job["id"], "application_method": method, "target_url": target}


def _matching_history(db, job: dict, target: str) -> list[dict]:
    """Include legacy ledger URLs that predate canonical target storage."""
    urls = {canonical_posting_url(value) for value in (target, job.get("url", ""), job.get("board_url", "")) if value}
    urls.discard("")
    return [dict(row) for row in db.execute(
        "SELECT url,status FROM applications WHERE status IN ('applied','already_applied','unconfirmed')")
        if canonical_posting_url(row["url"]) in urls]


def _submission_guard(db, job: dict, target: str, *, task_id: int = 0) -> dict | None:
    """Recheck durable evidence before reservation and immediately before execution."""
    history = _matching_history(db, job, target)
    observed = [dict(row) for row in db.execute(
        "SELECT id,job_id,state,dry_run,result FROM application_tasks "
        "WHERE id<>? AND (job_id=? OR target_url=?) AND state IN ('applied','already_applied','form_unconfirmed','needs_review') ORDER BY id DESC",
        (task_id, job["id"], target))]
    base = {"submission_attempted": False, "submission_confirmed": False, "filled": 0}
    if (job.get("status") == "applied" or any(row["status"] in ("applied", "already_applied") for row in history)
            or any(row["state"] in ("applied", "already_applied") for row in observed)):
        return {**base, "status": "already_applied", "reason": "An existing application is already recorded for this posting. No new form was opened."}
    for row in observed:
        if row["dry_run"]:
            continue
        try:
            result = json.loads(row["result"] or "{}")
        except (ValueError, TypeError):
            result = {}
        if not isinstance(result, dict):
            result = {}
        if row["state"] == "form_unconfirmed" or (row["state"] == "needs_review" and result.get("submission_attempted") is not False):
            return {**base, "status": "unresolved", "blocking_job_id": row["job_id"], "blocking_task_id": row["id"],
                    "reason": f"An earlier attempt for this employer posting has an uncertain outcome. Review job #{row['job_id']} before starting another application."}
    if job.get("status") in ("form_unconfirmed", "form_submitted") or any(row["status"] == "unconfirmed" for row in history):
        return {**base, "status": "unresolved", "reason": "An earlier submission is unconfirmed. Check its outcome before starting another application."}
    return None


def reconcile(run_id: str | None = None, *, statuses: dict | None = None) -> None:
    """Release queued work after cancellation; interrupted live attempts need review."""
    with core.db() as db:
        sql = "SELECT * FROM application_tasks WHERE state IN ('queued','running')"
        rows = [dict(r) for r in db.execute(sql + (" AND run_id=?" if run_id else ""), (run_id,) if run_id else ())]
    statuses = {} if statuses is None else statuses
    for task in rows:
        rid = task["run_id"]
        if rid:
            if rid not in statuses:
                statuses[rid] = core.run_status(rid, 0)
            status = statuses[rid]
            if status.get("running") or status.get("queued") or status.get("state") in ACTIVE:
                continue
        else:
            # Reservation and spawn are separate transactions; allow the request to finish.
            try:
                age = (datetime.now(timezone.utc) - datetime.fromisoformat(task["created_at"]).astimezone(timezone.utc)).total_seconds()
            except ValueError:
                age = 0
            if age < 300:
                continue
        with core.db() as db:
            confirmed = db.execute("SELECT status FROM applications WHERE url=? AND status IN ('applied','already_applied')", (task["target_url"],)).fetchone()
        if confirmed and not task["dry_run"]:
            with core.db() as db:
                db.execute("UPDATE application_tasks SET state=?,result=?,updated_at=? WHERE id=? AND state IN ('queued','running')",
                           (confirmed["status"], json.dumps({"status": confirmed["status"], "submission_confirmed": confirmed["status"] == "applied", "reason": "Recovered the recorded application after the worker stopped."}),
                            core.now_iso(), task["id"]))
            continue
        uncertain = task["state"] == "running" and not task["dry_run"]
        state = "needs_review" if uncertain else "cancelled"
        reason = ("The run stopped during an application. Check the employer before retrying."
                  if uncertain else "The queued application run stopped before completing this job.")
        result = {"status": state, "reason": reason, "submission_confirmed": False}
        with core.db() as db:
            changed = db.execute("UPDATE application_tasks SET state=?,result=?,updated_at=? WHERE id=? AND state=?",
                                 (state, json.dumps(result), core.now_iso(), task["id"], task["state"])).rowcount
            if changed and not task["dry_run"]:
                db.execute("UPDATE jobs SET status=?,reason=?,updated_at=? WHERE id=? AND status='queued'",
                           ("form_unconfirmed" if uncertain else task["previous_status"], reason,
                            core.now_iso(), task["job_id"]))


def enqueue(profile: dict, ids: list[int], dry: bool) -> dict:
    import autopilot
    ids = job_ids(ids)
    dry = dry_mode(dry, profile)
    if autopilot.stopped():
        return {"error": "Applications are paused. Resume them before starting another run."}
    if not Path((profile.get("applicant") or {}).get("resume_path") or "__missing_resume__").is_file():
        return {"error": "Upload your resume before preparing applications."}
    if not dry:
        allowed, reason = core.real_actions_allowed(profile)
        if not allowed:
            return {"error": "Live applications blocked: " + reason}
    reconcile()
    config = autopilot.cfg(profile)
    limits = profile.get("limits") or {}
    remaining = 100 if dry else max(0, int(limits.get("max_applies_per_day_total", 20)) - core.applied_today())
    per_platform = max(1, int(limits.get("max_applies_per_run_per_platform", 5)))
    method_limits = {"career": max(1, int(config.get("career_apply_max_per_run", 3))),
                     "linkedin": per_platform, "naukri": per_platform}
    task_id = uuid.uuid4().hex
    routes, skipped, counts = [], [], Counter()
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        placeholders = ",".join("?" for _ in ids)
        records = {r["id"]: dict(r) for r in db.execute(f"SELECT * FROM jobs WHERE id IN ({placeholders})", ids)}
        unknown = [i for i in ids if i not in records]
        if unknown:
            return {"error": "Some selected jobs no longer exist.", "unknown_job_ids": unknown}
        for jid in ids:
            job = records[jid]
            reason = ""
            try:
                chosen = route(job)
            except ValueError as exc:
                skipped.append({"job_id": jid, "reason": str(exc)})
                continue
            active = db.execute("SELECT run_id FROM application_tasks WHERE (job_id=? OR target_url=?) AND state IN ('queued','running')",
                                (jid, chosen["target_url"])).fetchone()
            if active:
                skipped.append({"job_id": jid, "reason": "An application run is already active for this job.", "active_run_id": active[0]})
                continue
            guarded = _submission_guard(db, job, chosen["target_url"])
            if guarded:
                skipped.append({"job_id": jid, "reason": guarded["reason"], "application_method": chosen["application_method"],
                                **{key: guarded[key] for key in ("blocking_job_id", "blocking_task_id") if key in guarded}})
                continue
            elif not job.get("title"):
                reason = "The posting title is missing; verify the job before applying."
            elif any(str(x).lower() in str(job.get("company") or "").lower() for x in config.get("company_blocklist") or []):
                reason = "This company is excluded by your preferences."
            elif chosen["application_method"] in ("linkedin", "naukri") and autopilot.platform_blocked(chosen["application_method"]):
                reason = "This platform is on cooldown; retry after it becomes available."
            elif len(routes) >= remaining:
                reason = "The daily application limit has been reached."
            elif counts[chosen["application_method"]] >= method_limits[chosen["application_method"]]:
                reason = "The application limit for this route has been reached for this run."
            if reason:
                skipped.append({"job_id": jid, "reason": reason, "application_method": chosen["application_method"]})
                continue
            now = core.now_iso()
            db.execute("INSERT INTO application_tasks(batch_id,job_id,method,target_url,dry_run,state,previous_status,created_at,updated_at) VALUES(?,?,?,?,?,'queued',?,?,?)",
                       (task_id, jid, chosen["application_method"], chosen["target_url"], int(dry), job.get("status") or "new", now, now))
            if not dry:
                db.execute("UPDATE jobs SET status='queued',updated_at=? WHERE id=?", (now, jid))
            routes.append(chosen)
            counts[chosen["application_method"]] += 1
    if not routes:
        return {"error": "None of the selected jobs is ready for a new application run.", "jobs": 0, "skipped": skipped}
    params = {"task_id": task_id}
    env = {"PYTHONUNBUFFERED": "1", "DISPLAY": os.environ.get("DISPLAY", ":0")}
    try:
        response = core.spawn("applications-selected", [core.PY, str(core.ROOT / "hub" / "selected_apply.py"), json.dumps(params)],
                              core.ROOT, env, dry, {"task_id": task_id, "job_ids": [r["job_id"] for r in routes], "dry_run": dry})
    except Exception:
        with core.db() as db:
            for chosen in routes:
                row = db.execute("SELECT previous_status FROM application_tasks WHERE batch_id=? AND job_id=?", (task_id, chosen["job_id"])).fetchone()
                if not dry:
                    db.execute("UPDATE jobs SET status=? WHERE id=? AND status='queued'", (row[0], chosen["job_id"]))
            db.execute("UPDATE application_tasks SET state='failed',result=?,updated_at=? WHERE batch_id=?",
                       (json.dumps({"status": "error", "reason": "The application worker could not start."}), core.now_iso(), task_id))
        raise
    with core.db() as db:
        db.execute("UPDATE application_tasks SET run_id=? WHERE batch_id=?", (response["run_id"], task_id))
    response.update(task_id=task_id, jobs=len(routes), routes=routes, skipped=skipped, dry_run=dry,
                    note=("Previewing the selected application forms; nothing will be submitted." if dry else
                          "Applying only to the selected postings. Items needing your input will appear in Review."))
    return response


def decorate(jobs: list[dict]) -> list[dict]:
    if not jobs:
        return jobs
    ids = [j["id"] for j in jobs]
    with core.db() as db:
        rows = [dict(r) for r in db.execute(f"SELECT * FROM application_tasks WHERE job_id IN ({','.join('?' for _ in ids)}) ORDER BY id", ids)]
    latest = {r["job_id"]: r for r in rows}
    for job in jobs:
        task = latest.get(job["id"])
        if task:
            job.update(application_task_id=task["id"], application_method=task["method"], application_state=task["state"],
                       active_run_id=task["run_id"] if task["state"] in ACTIVE else None,
                       application_outcome=json.loads(task["result"] or "{}"), application_dry_run=bool(task["dry_run"]))
        else:
            try:
                job["application_method"] = route(job)["application_method"]
            except ValueError:
                job["application_method"] = None
    return jobs


def review(job_id: int, task_id: int, outcome: str, note: str = "") -> dict:
    """Record the user's inspection of an uncertain attempt; never submit or retry."""
    job_ids([job_id])
    if type(task_id) is not int or task_id <= 0:
        raise ValueError("task_id must be the latest application_task_id")
    if outcome not in ("applied", "not_submitted"):
        raise ValueError("Choose applied or not_submitted after checking the original posting")
    if not isinstance(note, str) or len(note) > 2000:
        raise ValueError("The review note must be text of at most 2000 characters")
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        task = db.execute("SELECT * FROM application_tasks WHERE job_id=? ORDER BY id DESC LIMIT 1", (job_id,)).fetchone()
        job = db.execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()
        if not task or not job or task["id"] != task_id:
            raise ValueError("The application changed. Refresh and review its latest result.")
        if task["state"] not in ("form_unconfirmed", "needs_review"):
            raise ValueError("Only a completed attempt with an uncertain outcome can be reviewed")
        if db.execute("SELECT 1 FROM application_tasks WHERE target_url=? AND state IN ('queued','running')", (task["target_url"],)).fetchone():
            raise ValueError("Wait for the active application attempt to finish before reviewing it")
        history = _matching_history(db, dict(job), task["target_url"])
        if outcome == "not_submitted" and any(row["status"] in ("applied", "already_applied") for row in history):
            raise ValueError("A confirmed application is already recorded; it cannot be cleared by this review")
        now = core.now_iso()
        previous = json.loads(task["result"] or "{}")
        state = "already_applied" if outcome == "applied" else "reviewed_not_submitted"
        reason = ("You confirmed an existing application on the employer site." if outcome == "applied" else
                  "You confirmed that nothing was submitted. A new application can be reviewed and started separately.")
        result = {"status": state, "reason": reason, "submission_attempted": False, "submission_confirmed": False,
                  "reviewed_by": "user", "reviewed_at": now, "review_note": note.strip(), "previous_outcome": previous,
                  "job_id": job_id, "application_method": task["method"], "dry_run": bool(task["dry_run"])}
        if outcome == "applied":
            # The date of the historical submission is unknown: do not inflate
            # today's newly-submitted count with the date of this review.
            db.execute("INSERT INTO applications(platform,title,company,location,url,status,at) VALUES(?,?,?,?,?,'already_applied',?) "
                       "ON CONFLICT(url) DO UPDATE SET status=CASE WHEN applications.status='applied' THEN 'applied' ELSE 'already_applied' END",
                       (task["method"], job["title"], job["company"], job["location"], task["target_url"], now))
            job_status = "applied"
        else:
            db.executemany("DELETE FROM applications WHERE url=? AND status='unconfirmed'",
                           [(row["url"],) for row in history if row["status"] == "unconfirmed"])
            job_status = task["previous_status"] if task["previous_status"] not in ("queued", "running", "form_unconfirmed") else "scored"
        db.execute("UPDATE jobs SET status=?,reason=?,updated_at=? WHERE id=?", (job_status, reason, now, job_id))
        db.execute("UPDATE application_tasks SET state=?,result=?,updated_at=? WHERE id=?", (state, json.dumps(result), now, task_id))
    return {"reviewed": True, "job_id": job_id, "application_task_id": task_id, "application_state": state,
            "can_start_new_application": outcome == "not_submitted", "note": reason}


class BrowserExecutor:
    """One saved platform context at a time; close it before switching platforms."""
    def __init__(self, profile: dict):
        self.profile = profile
        self.playwright = self.context = None
        self.method = None

    def close(self):
        try:
            if self.context is not None:
                self.context.close()
        finally:
            self.context = None
            if self.playwright is not None:
                self.playwright.stop()
                self.playwright = None

    def __call__(self, job: dict, method: str, dry: bool) -> dict:
        import attention
        import ats_preflight
        import browser_runtime
        import career_apply
        import composer
        import form_qa
        import login_helper
        if method == "career":
            preflight = ats_preflight.check(job.get("url", ""))
            if preflight["state"] == "unavailable":
                return {"status": "no_form", "reason": "The public ATS no longer returns this posting. Review the employer link before retrying.",
                        "filled": 0, "submission_attempted": False, "submission_confirmed": False}
        if method in ("linkedin", "naukri"):
            if self.context is not None and self.method == method:
                try:
                    cookies = self.context.cookies([f"https://www.{method}.com/"])
                    signed_in = any(c.get("name") in login_helper.SIGNED_IN[method] and c.get("value") and
                                    (c.get("expires", -1) <= 0 or c["expires"] > time.time()) for c in cookies)
                except Exception:
                    signed_in = False
            else:
                signed_in = login_helper.has_cookie(core.ROOT / ".profiles" / method, login_helper.SIGNED_IN[method])
            if not signed_in:
                return {"status": "login", "reason": f"Link or refresh your {method.title()} account, then retry this posting.",
                        "filled": 0, "submission_attempted": False, "submission_confirmed": False}
        if self.context is None or self.method != method:
            if self.context is not None:
                self.context.close()
                self.context = None
            if self.playwright is None:
                from playwright.sync_api import sync_playwright
                self.playwright = sync_playwright().start()
            profile_dir = core.ROOT / ".profiles" / method
            profile_dir.mkdir(parents=True, exist_ok=True)
            try:
                self.context = self.playwright.chromium.launch_persistent_context(
                    str(profile_dir), executable_path=browser_runtime.executable(self.playwright),
                    headless=not (attention.available(self.profile) and not dry),
                    viewport={"width": 1280, "height": 900}, locale="en-IN", accept_downloads=False,
                    args=["--password-store=basic"])
            except Exception as exc:
                return {"status": "error", "reason": f"The browser could not start ({type(exc).__name__}). Check Chromium installation and close any other window using this account.",
                        "filled": 0, "submission_attempted": False, "submission_confirmed": False}
            self.context.set_default_timeout(15000)
            self.context.set_default_navigation_timeout(45000)
            self.method = method
        resume_path = (self.profile.get("applicant") or {}).get("resume_path", "")
        facts = career_apply.facts(self.profile, composer.resume_text(resume_path))
        facts["qa"] = form_qa.answers(company=job.get("company", ""))
        facts["cover_note"] = career_apply.tailored_cover(facts, job)
        result = career_apply.apply_one(
            self.context, job, facts, dry, career_apply.make_asker(facts, job),
            human=None if dry else career_apply.make_human(self.profile, job),
            account=career_apply.make_account(self.profile, facts, job) if method == "career" and not dry else None,
            ask_user=None if dry else career_apply.make_user_asker(self.profile, job), platform=method)
        result["application_method"] = method
        return result


def run(task_id: str, *, profile: dict | None = None, execute=None, emit=print) -> dict:
    import autopilot
    import career_apply
    if not re.fullmatch(r"[0-9a-f]{32}", task_id or ""):
        raise ValueError("Invalid application task ID")
    profile = profile or core.load_profile()
    with core.db() as db:
        tasks = [dict(r) for r in db.execute("SELECT * FROM application_tasks WHERE batch_id=? ORDER BY method,id", (task_id,))]
    executor = BrowserExecutor(profile) if execute is None else None
    execute = execute or executor
    summary = {"task_id": task_id, "selected": len(tasks), "applied": 0, "already_applied": 0, "previewed": 0, "needs_review": 0, "results": []}
    last_attempt = None
    try:
        for task in tasks:
            dry = bool(task["dry_run"])
            with core.db() as db:
                claimed = db.execute("UPDATE application_tasks SET state='running',run_id=CASE WHEN run_id='' THEN ? ELSE run_id END,updated_at=? WHERE id=? AND state='queued'",
                                     (os.environ.get("JOBHUB_RUN_ID", ""), core.now_iso(), task["id"])).rowcount
                row = db.execute("SELECT * FROM jobs WHERE id=?", (task["job_id"],)).fetchone()
            if not claimed:
                continue
            job = {**dict(row), "board_url": row["url"], "url": task["target_url"]} if row else None
            result = None
            if executor is not None and last_attempt is not None:
                delay = max(0, min(300, float((profile.get("limits") or {}).get("delay_between_jobs_sec") or 0)))
                deadline = last_attempt + delay
                while time.monotonic() < deadline and not autopilot.stopped():
                    time.sleep(max(0, min(0.25, deadline - time.monotonic())))
            if autopilot.stopped():
                result = {"status": "cancelled", "reason": "Applications were paused before this job started."}
            elif not job:
                result = {"status": "error", "reason": "The selected job was removed."}
            elif not dry:
                allowed, reason = core.real_actions_allowed(profile)
                if not allowed:
                    result = {"status": "unresolved", "reason": reason}
                elif core.applied_today() >= int((profile.get("limits") or {}).get("max_applies_per_day_total", 20)):
                    result = {"status": "cancelled", "reason": "The daily application cap has been reached."}
            if result is None:
                # Another serialized worker may have recorded an outcome while
                # this batch was waiting, or while pacing between selected jobs.
                with core.db() as db:
                    current = db.execute("SELECT * FROM jobs WHERE id=?", (task["job_id"],)).fetchone()
                    result = (_submission_guard(db, dict(current), task["target_url"], task_id=task["id"])
                              if current else {"status": "error", "reason": "The selected job was removed."})
            if result is None:
                emit("PROGRESS " + json.dumps({"job_id": task["job_id"], "application_method": task["method"], "state": "running"}), flush=True)
                try:
                    result = execute(job, task["method"], dry)
                    if not isinstance(result, dict) or not result.get("status"):
                        raise ValueError("The form runner returned an invalid result")
                except Exception as exc:
                    # A live browser error may happen after a click. Do not automatically retry.
                    result = {"status": "unconfirmed" if not dry else "error", "reason": f"Application interrupted ({type(exc).__name__}); review before retrying."}
                finally:
                    last_attempt = time.monotonic()
            if result.get("status") == "applied" and result.get("submission_confirmed") is not True:
                result = {**result, "status": "unconfirmed", "reason": "The employer did not provide confirmed submission evidence. Review before retrying."}
            if dry and result.get("status") in ("applied", "unconfirmed"):
                result = {**result, "status": "error", "reason": "A preview returned a submission outcome; no application was recorded."}
            result.update(job_id=task["job_id"], application_method=task["method"], dry_run=dry)
            state = OUTCOMES.get(result["status"], result["status"])
            if job:
                career_apply.record(job, result, dry, platform=task["method"])
            with core.db() as db:
                db.execute("UPDATE application_tasks SET state=?,result=?,updated_at=? WHERE id=?",
                           (state, json.dumps(result), core.now_iso(), task["id"]))
                if not dry:
                    db.execute("UPDATE jobs SET status=?,updated_at=? WHERE id=? AND status='queued'",
                               (task["previous_status"], core.now_iso(), task["job_id"]))
            summary[state if state in ("applied", "already_applied", "previewed") else "needs_review"] += 1
            summary["results"].append(result)
            emit("RESULT " + json.dumps(result), flush=True)
    finally:
        if executor is not None:
            executor.close()
    return summary


if __name__ == "__main__":
    params = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    print("SUMMARY " + json.dumps(run(params.get("task_id", ""))), flush=True)
