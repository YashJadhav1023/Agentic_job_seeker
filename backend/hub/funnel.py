"""Read-only conversion funnel analytics over existing hub.db tables (zero PII, zero extra deps)."""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

import core

_HIGH_FIT_SCORE = 65
_STRONG_FIT = 70
_MAYBE_FIT = 50

_PORTAL_RULES = (
    ("linkedin", "LinkedIn", re.compile(r"(?:^|\.)linkedin\.com$", re.I)),
    ("naukri", "Naukri", re.compile(r"(?:^|\.)naukri\.com$", re.I)),
    ("greenhouse", "Greenhouse", re.compile(r"(?:^|\.)greenhouse\.io$", re.I)),
    ("lever", "Lever", re.compile(r"(?:^|\.)lever\.co$", re.I)),
    ("ashby", "Ashby", re.compile(r"(?:^|\.)ashbyhq\.com$", re.I)),
    ("workday", "Workday", re.compile(r"(?:^|\.)(?:myworkdayjobs|myworkdaysite)\.com$", re.I)),
    ("smartrecruiters", "SmartRecruiters", re.compile(r"(?:^|\.)smartrecruiters\.com$", re.I)),
    ("keka", "Keka", re.compile(r"(?:^|\.)keka\.com$", re.I)),
    ("workable", "Workable", re.compile(r"(?:^|\.)workable\.com$", re.I)),
    ("eightfold", "Eightfold AI", re.compile(r"(?:^|\.)eightfold\.ai$", re.I)),
    ("oracle", "Oracle Cloud", re.compile(r"(?:^|\.)oraclecloud\.com$", re.I)),
    ("successfactors", "SuccessFactors", re.compile(r"(?:^|\.)(?:successfactors|sapsf)\.(?:com|eu)$", re.I)),
    ("avature", "Avature", re.compile(r"(?:^|\.)avature\.net$", re.I)),
    ("rippling", "Rippling", re.compile(r"(?:^|\.)rippling\.com$", re.I)),
    ("radancy", "Radancy", re.compile(r"(?:^|\.)contact(?:rh|hr)\.com$", re.I)),
    ("ripplehire", "RippleHire", re.compile(r"(?:^|\.)ripplehire\.com$", re.I)),
)
_COPILOT_PORTALS = frozenset({"smartrecruiters", "naukri"})
_BLOCKED_CODES = frozenset({
    "human_verification", "captcha", "access_denied", "rate_limited", "job_timeout",
    "route_unverified", "unverified_redirect", "company_site_manual", "no_form_or_unsupported",
    "unsupported_control", "account_required",
})
_PORTAL_LABELS = {k: label for k, label, _ in _PORTAL_RULES} | {"other": "Other sites"}


def fit_band(score) -> str:
    """Classify a numeric job score into a UI fit band."""
    if not isinstance(score, (int, float)):
        return "unknown"
    if score >= _STRONG_FIT:
        return "strong"
    if score >= _MAYBE_FIT:
        return "maybe"
    return "low"


def _portal_of(url: str, method: str = "") -> str:
    try:
        host = (urlsplit(url or "").hostname or "").lower().rstrip(".")
    except ValueError:
        host = ""
    for key, _, rx in _PORTAL_RULES:
        if host and rx.search(host):
            return key
    m = (method or "").lower()
    if m in ("linkedin", "naukri"):
        return m
    return "other"


def _pct(num: int, den: int) -> float:
    return round(100.0 * num / den, 1) if den > 0 else 0.0


def _parse(raw: str | None) -> dict:
    try:
        val = json.loads(raw or "{}")
        return val if isinstance(val, dict) else {}
    except (ValueError, TypeError):
        return {}


def report() -> dict:
    """Return zero-PII funnel stages, portal/ATS stats, and fit-band stats."""
    with core.db() as db:
        job_rows = db.execute("SELECT id, score, status FROM jobs").fetchall()
        task_rows = db.execute(
            "SELECT t.job_id, t.method, t.target_url, t.state, t.result "
            "FROM application_tasks t "
            "WHERE t.dry_run=0 AND t.id IN ("
            "  SELECT MAX(id) FROM application_tasks WHERE dry_run=0 GROUP BY job_id"
            ")"
        ).fetchall()
        replied = 0
        has_replies = db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='email_replies'"
        ).fetchone()
        if has_replies:
            replied = int(db.execute(
                "SELECT COUNT(*) FROM email_replies WHERE COALESCE(status,'') != 'ignored'"
            ).fetchone()[0] or 0)

    discovered = len(job_rows)
    high_fit = sum(1 for r in job_rows if isinstance(r["score"], (int, float)) and r["score"] >= _HIGH_FIT_SCORE)
    latest_by_job = {r["job_id"]: r for r in task_rows}

    attempted = len(task_rows)
    form_opened = 0
    submitted = 0
    confirmed = 0
    portals: dict[str, dict] = {}
    bands: dict[str, dict] = {
        "strong": {"band": "strong", "label": "Strong (70+)", "jobs": 0, "attempted": 0, "applied": 0},
        "maybe": {"band": "maybe", "label": "Maybe (50-69)", "jobs": 0, "attempted": 0, "applied": 0},
        "low": {"band": "low", "label": "Low (<50)", "jobs": 0, "attempted": 0, "applied": 0},
    }

    for r in job_rows:
        b = fit_band(r["score"])
        if b in bands:
            bands[b]["jobs"] += 1
            t = latest_by_job.get(r["id"])
            if t is not None:
                bands[b]["attempted"] += 1
                if t["state"] in ("applied", "already_applied"):
                    bands[b]["applied"] += 1

    for t in task_rows:
        res = _parse(t["result"])
        state = str(t["state"] or "")
        code = str(res.get("reason_code") or "")
        sub_att = res.get("submission_attempted") is True
        if sub_att or state in ("applied", "already_applied", "form_unconfirmed", "requires_input"):
            form_opened += 1
        if sub_att or state in ("applied", "already_applied", "form_unconfirmed"):
            submitted += 1
        if state in ("applied", "already_applied"):
            confirmed += 1

        pkey = _portal_of(t["target_url"] or "", t["method"] or "")
        slot = portals.setdefault(pkey, {
            "portal": pkey,
            "label": _PORTAL_LABELS.get(pkey, "Other sites"),
            "attempted": 0,
            "applied": 0,
            "unconfirmed": 0,
            "blocked": 0,
            "needs_review": 0,
        })
        slot["attempted"] += 1
        if state in ("applied", "already_applied"):
            slot["applied"] += 1
        elif state == "form_unconfirmed":
            slot["unconfirmed"] += 1
        elif state in ("human_check", "login_required") or code in _BLOCKED_CODES:
            slot["blocked"] += 1
        elif state in ("needs_review", "requires_input", "failed"):
            slot["needs_review"] += 1

    portal_list = []
    for slot in portals.values():
        att = slot["attempted"]
        pct = _pct(slot["applied"], att)
        copilot_rec = (
            slot["portal"] in _COPILOT_PORTALS
            or (att >= 3 and slot["blocked"] >= 2)
            or (att >= 3 and pct < 15.0)
        )
        portal_list.append({**slot, "apply_pct": pct, "copilot_recommended": copilot_rec})
    portal_list.sort(key=lambda x: (-x["attempted"], x["label"]))

    stage_defs = [
        ("discovered", "Jobs found", discovered),
        ("high_fit", "High fit (65+)", high_fit),
        ("attempted", "Attempted", attempted),
        ("form_opened", "Reached form", form_opened),
        ("submitted", "Submission attempts", submitted),
        ("confirmed", "Confirmed", confirmed),
        ("replied", "Reply emails", replied),
    ]
    base = max(discovered, 1)
    stages = [
        {"key": k, "label": label, "count": count, "pct": _pct(count, base)}
        for k, label, count in stage_defs
    ]
    return {
        "stages": stages,
        "by_portal": portal_list,
        "by_fit": list(bands.values()),
    }
