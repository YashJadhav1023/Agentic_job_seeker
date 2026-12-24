"""Conservative, job-level outcomes for the progress report. No prompt or answer text leaves the worker."""

from collections import defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path

from posting_identity import same_vacancy, vacancy_parts


def _parse_result(raw) -> dict:
    try:
        result = json.loads(raw)
    except (ValueError, TypeError):
        return {}
    return result if isinstance(result, dict) else {}


def _not_started(state: str, result: dict) -> bool:
    if state == "queued" or result.get("reason_code") == "not_started":
        return True
    if result.get("submission_attempted") is True:
        return False
    reason = result.get("reason") or ""
    if state == "cancelled" and (
        reason == "The queued application run stopped before completing this job."
        or result.get("status") == "cancelled"
    ):
        return True
    if state == "failed" and reason == "The application worker could not start.":
        return True
    return False


def _running_is_dead(db, run_id: str, created_at: str, *, has_run_id: bool, has_runs: bool, has_run_queue: bool) -> bool:
    if not has_run_id:
        return False
    if run_id:
        if has_run_queue and db.execute("SELECT 1 FROM run_queue WHERE id=?", (run_id,)).fetchone():
            return False
        if has_runs:
            run = db.execute("SELECT pid, log FROM runs WHERE id=?", (run_id,)).fetchone()
            if not run:
                return True
            log_path = run[1] or ""
            if Path(f"{log_path}.exit").exists():
                return True
            import core
            return not core._check_alive(run[0], log_path)
        return False
    try:
        age = (datetime.now(timezone.utc) - datetime.fromisoformat(created_at).astimezone(timezone.utc)).total_seconds()
    except (TypeError, ValueError):
        return True
    return age >= 300


def _category(state, result, job_status="", job_reason=""):
    if state == "running":
        return "unknown"
    if state == "applied":
        if result.get("reviewed_by") or (
            job_status == "applied" and job_reason.endswith("Marked applied by owner in review inbox")
        ):
            return "assisted"
        if result.get("status") == "applied" and result.get("submission_confirmed") is True:
            if result.get("owner_help") is True:
                return "assisted"
            if result.get("owner_help") is False and result.get("dry_run") is False:
                return "hands_free"
            return "unknown"
    if state == "form_unconfirmed" or result.get("status") == "unconfirmed":
        return "unconfirmed"
    if state == "login_required" or result.get("status") in ("captcha", "login", "restricted", "blocked") or (
            result.get("reason_code") in ("access_denied", "rate_limited", "human_verification", "restricted")):
        return "blocked"
    if state in ("requires_input", "needs_review", "reviewed_not_submitted") or result.get("reviewed_by"):
        return "review"
    if state in ("failed", "closed", "retryable", "cancelled", "already_applied"):
        return "other"
    return "unknown"


def progress(db):
    """First started live task per vacancy over all time, counted if it falls in the rolling week."""
    counts = dict.fromkeys(("jobs", "hands_free", "assisted", "unconfirmed", "blocked", "review", "unknown",
                            "other", "model_answered", "model_no_answer", "model_unavailable", "model_unused",
                            "model_unknown"), 0)
    counts["other_by_state"] = {}
    task_cols = {row[1] for row in db.execute("PRAGMA table_info(application_tasks)")}
    tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    has_run_id = "run_id" in task_cols
    has_jobs = "jobs" in tables
    has_runs = "runs" in tables
    has_run_queue = "run_queue" in tables

    select_cols = [
        "t.job_id",
        "t.state",
        "t.result",
        "t.created_at",
        "(julianday(t.created_at) BETWEEN julianday('now', '-7 days') AND julianday('now')) AS in_window",
    ]
    if has_run_id:
        select_cols.append("t.run_id")
    if has_jobs:
        select_cols.extend(["j.company", "j.title", "j.location", "j.description", "j.status AS job_status", "j.reason AS job_reason"])

    join_sql = "LEFT JOIN jobs j ON j.id = t.job_id " if has_jobs else ""
    rows = db.execute(
        f"SELECT {', '.join(select_cols)} FROM application_tasks t {join_sql}"
        "WHERE t.dry_run = 0 AND t.state <> 'queued' ORDER BY t.id ASC"
    ).fetchall()

    seen_jobs: set[int] = set()
    seen_vacancies: dict[tuple[str, str], list[dict]] = defaultdict(list)

    for row in rows:
        idx = 0
        job_id, state, raw, created_at, in_window = row[0], row[1], row[2], row[3], row[4]
        idx = 5
        run_id = row[idx] if has_run_id else ""
        if has_run_id:
            idx += 1
        job_status = ""
        job_reason = ""
        job_dict = None
        if has_jobs:
            company, title, location, description, job_status, job_reason = row[idx:idx + 6]
            job_dict = {
                "company": company or "",
                "title": title or "",
                "location": location or "",
                "description": description or "",
            }

        result = _parse_result(raw)
        if _not_started(state, result):
            continue
        if state == "running" and not _running_is_dead(
            db, run_id, created_at, has_run_id=has_run_id, has_runs=has_runs, has_run_queue=has_run_queue
        ):
            continue
        if job_id in seen_jobs:
            continue
        seen_jobs.add(job_id)

        if job_dict is not None:
            company_slug, title_slug, location_slug, desc_fp = vacancy_parts(job_dict)
            if company_slug and title_slug and (location_slug or desc_fp):
                bucket = (company_slug, title_slug)
                if any(same_vacancy(job_dict, prev) for prev in seen_vacancies[bucket]):
                    continue
                seen_vacancies[bucket].append(job_dict)

        if not in_window:
            continue

        counts["jobs"] += 1
        category = _category(state, result, job_status or "", job_reason or "")
        counts[category] += 1
        if category == "other":
            detail = counts["other_by_state"]
            detail[state] = detail.get(state, 0) + 1
        if result.get("model_answered") is True:
            counts["model_answered"] += 1
        elif result.get("model_attempted") is True:
            counts["model_no_answer"] += 1
        elif result.get("model_available") is False:
            counts["model_unavailable"] += 1
        elif result.get("model_available") is True and result.get("model_attempted") is False:
            counts["model_unused"] += 1
        else:
            counts["model_unknown"] += 1
    return counts
