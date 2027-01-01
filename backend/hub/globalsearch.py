"""Global job search: every profile keyword x location across LinkedIn, Indeed, Naukri, Glassdoor and Google Jobs.

Runs as a background run (python hub/globalsearch.py '<json options>'):
  1. JobSpy scrapes each (keyword, location) pair on the chosen boards (no login, read-only);
  2. matches are filtered by the profile's title rules, saved to the hub `jobs` table and scored against the resume;
  3. the ranked list is written to data/search_results/<run id>.json (read it with the `search_results` tool);
  4. with auto_apply=true the good jobs are handed to the selected application runner (LinkedIn, Naukri or employer
     form), which honours dry-run, confirmed profile facts, daily caps and per-posting duplicate protection.
"""
from __future__ import annotations

import json
import os
import sys
import time
from contextvars import ContextVar
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import autopilot  # noqa: E402
import core  # noqa: E402

DEFAULT_SITES = ["linkedin", "indeed", "naukri"]
RESULTS = core.ROOT / "data" / "search_results"
MAX_PAIRS = 6
_UNSAFE_URLS: ContextVar[set | None] = ContextVar("globalsearch_unsafe_urls", default=None)


def _locations(p: dict, opts: dict) -> list:
    raw = opts.get("locations") or ([opts["location"]] if opts.get("location") else None) or p["search"].get("locations") or []
    out, seen = [], set()
    for item in raw:
        for l in str(item).split(","):
            l = l.strip()
            if l and l.lower() != "all" and l.lower() not in seen:
                seen.add(l.lower())
                out.append(l)
    return out


def pairs(p: dict, opts: dict) -> list:
    """(keyword, city) searches for this run. Every chosen city is searched in every run; when there are more pairs
    than max_pairs the keywords rotate across runs (one keyword per city per run at minimum)."""
    s = p["search"]
    kws = [k for k in (opts.get("queries") or ([opts["query"]] if opts.get("query") else None) or s.get("keywords") or []) if k]
    app_loc = (p.get("applicant") or {}).get("location") or {}
    fallback = str(app_loc.get("country") or app_loc.get("city") or "").strip()
    locs = _locations(p, opts) or ([fallback] if fallback else ["Remote"])
    limit = int(opts.get("max_pairs", MAX_PAIRS))
    if len(kws) * len(locs) <= limit or not kws:
        return [(k, l) for k in kws for l in locs]
    per_city = max(1, limit // len(locs))
    picked = core.rotate("global_search_keywords", kws, per_city)
    return [(k, l) for k in picked for l in locs]


def collect(p: dict, opts: dict, search, log=print, *, outcomes=None) -> list:
    """Run searches, retaining provider outcomes when requested."""
    from jobspy_tool import provider_message
    sites = opts.get("sites") or DEFAULT_SITES
    career_selected = "career" in sites
    board_sites = [s for s in sites if s != "career"]
    career_urls = opts.get("career_urls") if career_selected else None
    search_pairs = pairs(p, opts)
    career_state = None
    if career_selected:
        import career_discovery
        career_state = career_discovery.new_state(total_pairs=len(search_pairs))
    urls, seen = [], set()
    if outcomes is None:
        outcomes = []
    unsafe_urls = _UNSAFE_URLS.get()
    blocked = set()
    for kw, loc in search_pairs:
        active = [s for s in board_sites if s not in blocked]
        career_active = career_selected and "career" not in blocked
        if not active and not career_active:
            break
        batch = []
        found_jobs = []
        filtered_out = 0
        if active:
            log(f"[search] {kw!r} in {loc!r} on {', '.join(active)}")
            try:
                res = search({"query": kw, "location": loc, "sites": active, "limit": int(opts.get("per_search", 20)),
                          "hours_old": int(opts.get("hours_old", 24)), "save": True,
                          "fetch_description": bool(opts.get("fetch_description", True))})
            except Exception as exc:
                res = {"error": provider_message(f"{type(exc).__name__}: {exc}")}
            b = res.get("provider_outcomes")
            if b is None:
                b = []
                for site in active:
                    count = sum(j.get("site") == site for j in res.get("jobs", []))
                    error = res.get("error")
                    outcome = {"site": site, "query": kw, "location": loc, "count": count, "warnings": [],
                               "status": ("partial" if count else "failed") if error else ("ok" if count else "no_results")}
                    if error:
                        outcome["error"] = provider_message(error)
                    b.append(outcome)
            batch.extend(b)
            found_jobs.extend(res.get("jobs", []))
            filtered_out += int(res.get("filtered_out_by_title", 0) or 0)
        if career_active:
            import career_discovery
            log(f"[search] {kw!r} in {loc!r} on career")
            try:
                cres = career_discovery.discover(p, kw, loc, career_urls=career_urls, state=career_state, log=log)
            except Exception as exc:
                cres = {
                    "jobs": [],
                    "provider_outcomes": [{
                        "site": "career", "query": kw, "location": loc, "count": 0, "warnings": [],
                        "status": "failed", "error": provider_message(f"{type(exc).__name__}: {exc}"),
                    }],
                    "unsafe_urls": set(),
                }
            batch.extend(cres.get("provider_outcomes") or [])
            found_jobs.extend(cres.get("jobs") or [])
            if unsafe_urls is not None:
                unsafe_urls.update(cres.get("unsafe_urls") or ())
        outcomes.extend(batch)
        for outcome in batch:
            error = outcome.get("error")
            if error:
                log(f"[search] {outcome['site']} {kw!r} {loc!r}: {error}")
                if any(term in error.lower() for term in ("429", "406", "rate limit", "throttl", "captcha", "blocked")):
                    blocked.add(outcome["site"])
            for warning in outcome.get("warnings", []):
                log(f"[search] {outcome['site']} warning: {warning}")
        n = 0
        for j in found_jobs:
            if j.get("url") and j["url"] not in seen:
                seen.add(j["url"])
                urls.append(j["url"])
                n += 1
        log(f"[search] {kw!r} {loc!r}: {n} new matches ({filtered_out} dropped by title rules)")
    return urls


def ranked(urls: list) -> list:
    if not urls:
        return []
    q = ",".join("?" * len(urls))
    with core.db() as c:
        rows = [dict(r) for r in c.execute(
            f"SELECT id,source,title,company,location,posted,score,matched,status,reason,contact,url,apply_url,apply_type,jd_emails "
            f"FROM jobs WHERE url IN ({q})", urls)]
    for r in rows:
        r["matched"] = json.loads(r["matched"] or "[]")
        r["emails"] = json.loads(r.pop("jd_emails") or "[]")
        r["score"] = r["score"] or 0
    rows.sort(key=lambda r: (-(r["score"] or 0), r["id"]))
    return rows


def run(opts: dict, search=None, log=print) -> dict:
    p = core.load_profile()
    c = autopilot.cfg(p)
    sites = opts.get("sites") or DEFAULT_SITES
    if search is None and any(s != "career" for s in sites):
        import jobspy_tool
        search = jobspy_tool.multi_board_search
    from jobspy_tool import search_status
    outcomes = []
    unsafe_urls = set()
    token = _UNSAFE_URLS.set(unsafe_urls)
    try:
        urls = collect(p, opts, search, log, outcomes=outcomes)
    finally:
        _UNSAFE_URLS.reset(token)
    log(f"[score] scoring {len(urls)} jobs against the resume")
    scoring = autopilot.score_new(p, c) if urls else {}
    jobs = ranked(urls)
    good = [j for j in jobs if j["status"] in ("scored", "queued") and (j["score"] or 0) >= float(opts.get("min_score", c["min_score"]))]
    status = search_status(outcomes, len(jobs))
    out = {"found": len(jobs), "good": len(good), "scoring": scoring, "sites": opts.get("sites") or DEFAULT_SITES,
           "jobs": jobs, "finished": core.now_iso(), "search_status": status,
           "provider_outcomes": outcomes, "errors": [o for o in outcomes if o.get("error")],
           "warnings": [{"site": o["site"], "message": w} for o in outcomes for w in o.get("warnings", [])]}
    if status == "failed":
        out["error"] = "All selected search providers failed or no searches were executed."
    rid = os.environ.get("JOBHUB_RUN_ID") or f"search-{int(time.time())}"
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{rid}.json").write_text(json.dumps(out, default=str))
    try:
        job_ids = [int(j["id"]) for j in jobs if j.get("id") is not None][:200]
        discovered_jobs = [
            {
                "id": j.get("id"),
                "title": core.redact(str(j.get("title") or ""))[:120],
                "company": core.redact(str(j.get("company") or ""))[:100],
                "location": core.redact(str(j.get("location") or ""))[:80],
                "source": str(j.get("source") or ""),
                "score": j.get("score") or 0,
                "status": str(j.get("status") or ""),
            }
            for j in jobs[:15]
        ]
        summary_payload = {
            "found": len(jobs),
            "good": len(good),
            "search_status": status,
            "job_ids": job_ids,
            "discovered_jobs": discovered_jobs,
        }
        with core.db() as c:
            row = c.execute("SELECT kind FROM runs WHERE id=?", (rid,)).fetchone()
            if row and str(row["kind"] or "") not in ("global_search", "global-search", "search-global", "multi_board_search", "search"):
                row = False
            if row is not False:
                c.execute(
                    "INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    ("run_summary:" + rid, json.dumps(summary_payload)),
                )
    except Exception:  # noqa: BLE001 - summary metadata must not abort search
        pass
    log(f"[done] {status}: {len(jobs)} jobs, {len(good)} good matches (results saved)")
    if opts.get("auto_apply"):
        if autopilot.stopped():
            res = {"error": "STOP is on. Applications are paused. Resume them before starting another run."}
        elif good:
            eligible_good = good
            if any(str(j.get("source") or "").startswith("career") for j in good):
                import career_discovery
                career_ids = [j["id"] for j in good if str(j.get("source") or "").startswith("career") and j.get("id") is not None]
                company_sites = {}
                if career_ids:
                    q_ids = ",".join("?" * len(career_ids))
                    with core.db() as db:
                        company_sites = {r["id"]: r["company_site"] or "" for r in db.execute(
                            f"SELECT id, company_site FROM jobs WHERE id IN ({q_ids})", career_ids)}
                eligible_good = [
                    j for j in good
                    if not str(j.get("source") or "").startswith("career")
                    or (
                        j.get("url") not in unsafe_urls
                        and (j.get("apply_url") or "") not in unsafe_urls
                        and career_discovery.is_safe_career_job({**j, "company_site": company_sites.get(j.get("id"), "")})
                    )
                ]
            if eligible_good:
                import server  # lazy: server imports this package's siblings at import time
                ids = [j["id"] for j in eligible_good[: int(opts.get("apply_limit", 10))]]
                res = server.apply_to_jobs({"job_ids": ids, "dry_run": opts.get("dry_run")}, by_owner=False)
            else:
                res = {"reason_code": "unverified_career_links",
                       "note": "Auto-apply started no applications. The employer links could not be verified."}
        else:
            if jobs and all(j["status"] == "skip" for j in jobs):
                why = "All results were already marked as skipped. Open a job to see why."
            elif jobs:
                why = "No result met both the match score and eligibility rules."
            else:
                why = "No jobs were found."
            res = {"reason_code": "no_eligible_matches", "note": "Auto-apply started no applications. " + why}
        if res is not None:
            out["auto_apply"] = res
            log(f"[apply] {res.get('note') or res.get('error')} run={res.get('run_id')}")
            (RESULTS / f"{rid}.json").write_text(json.dumps(out, default=str))
    return {k: v for k, v in out.items() if k != "jobs"}


if __name__ == "__main__":
    result = run(json.loads(sys.argv[1]) if len(sys.argv) > 1 else {})
    print("SUMMARY " + json.dumps(result, default=str), flush=True)
    sys.exit(1 if result["search_status"] == "failed" else 0)
