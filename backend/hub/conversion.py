"""Distinct saved-job conversions and owner-confirmed phone handoffs."""
from __future__ import annotations

import json

import core
import indeed_routes
import naukri_routes


def _handoff(row) -> bool:
    try:
        data = json.loads(row["result"])
    except (ValueError, TypeError):
        return False
    return isinstance(data, dict) and bool(
        naukri_routes.phone_url(row["method"], row["state"], row["url"], data)
        or indeed_routes.phone_url(row["method"], row["state"], row["url"], data)
    )


def record(db, task_id: int, event: str, *, review_states: tuple) -> bool:
    """Called inside a transaction. Stale cards and all non-phone routes are ineligible."""
    row = db.execute(
        "SELECT t.job_id, t.method, t.result, t.state, j.url FROM application_tasks t "
        "JOIN jobs j ON j.id=t.job_id WHERE t.id=? "
        "AND NOT EXISTS (SELECT 1 FROM application_tasks newer WHERE newer.job_id=t.job_id AND newer.id>t.id)",
        (task_id,)).fetchone()
    if event not in {"opened", "confirmed"}:
        raise ValueError("Unknown phone event")
    # Allow a slightly late launch ping after owner confirmation marks the task applied.
    allowed_states = (*review_states, "applied") if event == "opened" else review_states
    if not row or row["state"] not in allowed_states or not _handoff(row):
        return False
    db.execute("INSERT OR IGNORE INTO phone_handoffs(job_id, event, recorded_at) VALUES(?,?,?)",
               (row["job_id"], event, core.now_iso()))
    return True


def _rate(numerator: int, denominator: int) -> float | None:
    return round(100 * numerator / denominator, 1) if denominator else None


def report() -> dict:
    with core.db() as db:
        db.execute("BEGIN")
        groups = db.execute(
            "SELECT COALESCE(NULLIF(lower(trim(source)),''),'unknown') AS platform, "
            "COUNT(*) AS total, COUNT(CASE WHEN status='applied' THEN 1 END) AS applied "
            "FROM jobs GROUP BY platform ORDER BY total DESC, platform").fetchall()
        # A phone card can be created by a preview. It counts as an offer, never an application.
        offers = {r["job_id"] for r in db.execute(
            "SELECT t.job_id, t.method, t.result, t.state, j.url FROM application_tasks t "
            "JOIN jobs j ON j.id=t.job_id WHERE t.method IN ('naukri','indeed') AND t.result LIKE '%apply_yourself%'")
            if _handoff(r)}
        events = list(db.execute("SELECT job_id, event FROM phone_handoffs"))
    opened = sum(r["event"] == "opened" and r["job_id"] in offers for r in events)
    confirmed = sum(r["event"] == "confirmed" and r["job_id"] in offers for r in events)
    return {
        "platforms": [{"source": g["platform"], "jobs": g["total"], "applied": g["applied"],
                       "applied_pct": _rate(g["applied"], g["total"])} for g in groups],
        "phone": {"offered": len(offers), "opened": opened, "confirmed": confirmed,
                  "completion_pct": _rate(confirmed, len(offers))},
    }
