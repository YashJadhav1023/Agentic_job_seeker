"""Conservative, job-level outcomes for the progress report. No prompt or answer text leaves the worker."""


import json


def _category(state, result):
    if state == "applied" and result.get("status") == "applied" and result.get("submission_confirmed") is True:
        if result.get("reviewed_by") or result.get("owner_help") is True:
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
    """First completed live task per job started in a rolling week. Leave older uninstrumented rows in the denominator."""
    counts = dict.fromkeys(("jobs", "hands_free", "assisted", "unconfirmed", "blocked", "review", "unknown",
                            "other", "model_answered"), 0)
    rows = db.execute("""
        SELECT state, result FROM application_tasks WHERE id IN (
            SELECT MIN(id) FROM application_tasks WHERE dry_run = 0 AND state NOT IN ('queued', 'running')
              AND julianday(created_at) BETWEEN julianday('now', '-7 days') AND julianday('now')
            GROUP BY job_id
        )
    """)
    for state, raw in rows:
        try:
            result = json.loads(raw)
        except (ValueError, TypeError):
            result = {}
        if not isinstance(result, dict):
            result = {}
        counts["jobs"] += 1
        counts[_category(state, result)] += 1
        counts["model_answered"] += int(result.get("model_answered") is True)
    return counts
