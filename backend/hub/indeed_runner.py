"""Repo-owned Indeed discovery via JobSpy with direct-ATS routing and phone-apply handoffs."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import autopilot
import core
import indeed_routes

_BLOCK_RX = re.compile(
    r"\b(?:403|429|forbidden|blocked|access\s+denied|rate[- ]?limit(?:ed)?|captcha|cloudflare)\b",
    re.IGNORECASE,
)
PER_SEARCH = 100  # results requested from one keyword/place search, so an unlimited run still ends
_COUNTRY_ALIASES = {
    "united states": "usa",
    "united states of america": "usa",
    "u.s.": "usa",
    "u.s.a.": "usa",
    "us": "usa",
    "united kingdom": "uk",
    "u.k.": "uk",
    "great britain": "uk",
    "uae": "unitedarabemirates",
    "united arab emirates": "unitedarabemirates",
}


def _country_indeed(profile: dict) -> str:
    loc = ((profile.get("applicant") or {}).get("location") or {})
    raw = str(loc.get("country") or "").strip().lower() if isinstance(loc, dict) else ""
    if not raw:
        return ""
    candidate = _COUNTRY_ALIASES.get(raw, raw)
    try:
        from jobspy.model import Country
    except ImportError:
        return ""
    compact = re.sub(r"[^a-z]", "", candidate)
    for member in Country:
        val = str(member.value[0] if isinstance(member.value, tuple) else member.value).lower()
        if candidate == val or compact == re.sub(r"[^a-z]", "", member.name.lower()):
            return val
    return ""


def search_pairs(profile: dict) -> list[list[str]]:
    search = profile.get("search") or {}
    cfg = autopilot.cfg(profile)
    kws = [str(k).strip() for k in search.get("keywords") or [] if str(k).strip()]
    locs = [
        str(loc).strip()
        for loc in search.get("locations") or []
        if str(loc).strip() and str(loc).strip().lower() != "all"
    ]
    if not locs:
        ap_loc = (profile.get("applicant") or {}).get("location") or {}
        fallback = ""
        if isinstance(ap_loc, dict):
            fallback = str(ap_loc.get("city") or ap_loc.get("country") or "").strip()
        locs = [fallback or "Remote"]
    pairs = [[kw, loc] for kw in kws for loc in locs]
    return core.rotate("indeed_jobspy_pairs", pairs, int(cfg.get("max_search_queries", 6)))


def _redact(value) -> str:
    return core.redact(str(value))[:300]


def run(
    profile: dict | None = None,
    *,
    limit: int = 20,
    dry_run: bool = True,
    hours_old: int = 72,
    scrape=None,
    emit=print,
) -> dict:
    p = core.load_profile() if profile is None else profile
    if scrape is None:
        try:
            from jobspy import scrape_jobs as scrape
        except ImportError:
            msg = "python-jobspy is not installed"
            emit(f"ERROR: {msg}")
            return {"status": "failed", "found": 0, "saved_direct": 0, "saved_phone": 0, "skipped": 0, "errors": 1}

    limit = max(1, int(limit))  # no cap on handoffs; one search asks for at most PER_SEARCH results
    cfg = autopilot.cfg(p)
    country = _country_indeed(p)
    pairs = search_pairs(p)
    if not pairs:
        emit("ERROR: No search keywords configured in Candidate Profile.")
        return {"status": "failed", "found": 0, "saved_direct": 0, "saved_phone": 0, "skipped": 0, "errors": 1}

    mode = "DRY-RUN" if dry_run else "PHONE HANDOFF"
    emit(f"Indeed discovery via JobSpy ({mode}; no Indeed login or server submission)")

    found = saved_direct = saved_phone = skipped = errors = 0
    blocked_msg = ""
    was_stopped = False

    for kw, loc in pairs:
        if autopilot.stopped():
            was_stopped = True
            emit("Stopped: applications are paused.")
            break
        remaining = limit - (saved_direct + saved_phone)
        if remaining <= 0:
            break
        emit(f"Searching Indeed: '{kw}' in {loc}")
        kwargs = {
            "site_name": ["indeed"],
            "search_term": kw,
            "location": loc,
            "results_wanted": min(remaining, PER_SEARCH),
            "hours_old": int(hours_old),
        }
        if country:
            kwargs["country_indeed"] = country
        try:
            df = scrape(**kwargs)
            rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
            attrs = getattr(df, "attrs", {}) or {}
            err_map = attrs.get("errors") or {}
            err = err_map.get("indeed")
        except Exception as exc:  # noqa: BLE001
            rows, err = [], f"{type(exc).__name__}: {exc}"

        if err:
            msg = _redact(err)
            errors += 1
            if _BLOCK_RX.search(msg):
                blocked_msg = f"Indeed blocked search ({msg})"
                autopilot.block_platform("indeed_search", cfg["platform_cooldown_hours"], blocked_msg)
                emit(f"BLOCKED: {blocked_msg}")
                break
            emit(f"ERROR: Indeed search failed for '{kw}' in {loc}: {msg}")
            continue

        q_direct = q_phone = q_skipped = 0
        for row in rows:
            if autopilot.stopped() or (saved_direct + saved_phone) >= limit:
                break
            if str(row.get("site") or "indeed").lower() != "indeed":
                continue
            found += 1
            outcome = indeed_routes.save_job_or_review(row, p)
            if outcome == "direct":
                saved_direct += 1
                q_direct += 1
            elif outcome == "phone":
                saved_phone += 1
                q_phone += 1
            else:
                skipped += 1
                q_skipped += 1
        emit(
            f"   Found {len(rows)} listings "
            f"({q_direct} direct employer, {q_phone} phone apply, {q_skipped} skipped/existing)"
        )

    total_saved = saved_direct + saved_phone
    if blocked_msg:
        status = "partial" if total_saved else "blocked"
    elif was_stopped and not total_saved:
        status = "stopped"
    elif errors and not total_saved and errors >= len(pairs):
        status = "failed"
    elif errors:
        status = "partial"
    elif found:
        status = "ok"
    else:
        status = "no_results"

    emit(
        f"Indeed done ({status}) — {total_saved} new "
        f"({saved_direct} direct employer ATS, {saved_phone} phone apply handoffs, "
        f"{skipped} skipped/existing, {errors} errors)"
    )
    return {
        "status": status,
        "found": found,
        "saved_direct": saved_direct,
        "saved_phone": saved_phone,
        "skipped": skipped,
        "errors": errors,
        **({"blocked": blocked_msg} if blocked_msg else {}),
    }


def main() -> int:
    limit = int(os.environ.get("JOBHUB_LIMIT", "20"))
    dry = os.environ.get("JOBHUB_DRY_RUN", "1") != "0"
    hours_old = int(os.environ.get("JOBHUB_HOURS_OLD", "72"))
    summary = run(limit=limit, dry_run=dry, hours_old=hours_old)
    if summary["status"] in ("blocked", "failed") and not (summary["saved_direct"] + summary["saved_phone"]):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
