"""Multi-board job discovery via JobSpy (speedyapply/JobSpy, PyPI: python-jobspy).

One call scrapes LinkedIn, Indeed, Naukri, Glassdoor and Google Jobs concurrently. Results are filtered with the
profile's title include/exclude rules and, with save=true, stored in the hub `jobs` table so the autopilot scores
and emails them like any other discovered job. Read-only towards the job boards (no login, no applications).
"""
from __future__ import annotations

import math

import autopilot
import core

SITES = ("linkedin", "indeed", "naukri", "glassdoor", "google", "feeds")


def provider_message(value):
    return core.redact(str(value))[:300]


def friendly_provider_error(site: str, value) -> str:
    """Turn raw JobSpy datacenter-block errors into clear messages without suggesting evasion."""
    msg = provider_message(value)
    low = msg.lower()
    if site == "glassdoor" and ("403" in low or "blocked" in low):
        return "Glassdoor blocks automated searches from this server's IP (HTTP 403). Use LinkedIn, Indeed, or Career pages instead."
    if site == "google" and ("no job data returned" in low or "429" in low or "captcha" in low or "blocked" in low):
        return "Google Jobs blocked automated searches from this server's IP (no listings returned). Use LinkedIn, Indeed, or Career pages instead."
    return msg


def search_status(outcomes, count):
    if not outcomes or all(o["status"] == "failed" for o in outcomes):
        return "failed"
    if any(o["status"] in ("failed", "partial") for o in outcomes):
        return "partial"
    return "ok" if count else "no_results"


def _clean(v):
    """pandas NaN/NaT/Timestamp -> JSON-friendly values."""
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def multi_board_search(a: dict, scrape=None) -> dict:
    """`scrape` is injectable for tests; defaults to jobspy.scrape_jobs."""
    if scrape is None:
        try:
            from jobspy import scrape_jobs as scrape
        except ImportError:
            return {"error": "python-jobspy is not installed (pip install python-jobspy)"}
    p = core.load_profile()
    sites = [s for s in (a.get("sites") or ["linkedin", "indeed", "naukri"]) if s in SITES]
    if not sites:
        return {"error": f"sites must be a subset of {list(SITES)}"}
    term = a.get("query") or p["search"]["keywords"][0]
    search_locs = [str(x).strip() for x in ((p.get("search") or {}).get("locations") or []) if str(x).strip()]
    app_loc = (p.get("applicant") or {}).get("location") or {}
    fallback_loc = str(app_loc.get("city") or app_loc.get("country") or "Remote").strip() or "Remote"
    location = str(a.get("location") or "").strip() or (search_locs[0] if search_locs else fallback_loc)
    country = str(a.get("country") or app_loc.get("country") or "").strip()
    limit = max(1, min(int(a.get("limit", 20)), 50))
    kw = dict(search_term=term, location=location, results_wanted=limit,
              hours_old=int(a.get("hours_old", 72)))
    if country:
        kw["country_indeed"] = country
    if "google" in sites:
        kw["google_search_term"] = f"{term} jobs near {location} since yesterday"
    describe = bool(a.get("fetch_description", False))
    rows, outcomes, pre_saved = [], [], 0
    requested = sites
    if "feeds" in sites:
        import public_feeds
        sites = [s for s in sites if s != "feeds"]
        fres = public_feeds.search(
            query=term, location=location, profile=p, limit=limit, save=bool(a.get("save")),
        )
        outcomes.extend(fres.get("provider_outcomes") or [])
        pre_saved += int(fres.get("saved_to_hub") or 0)
        for item in fres.get("jobs") or []:
            rows.append({**item, "job_url": item.get("url"), "job_url_direct": item.get("apply_url"), "_already_saved": True})
    api_sites = [s for s in sites if s in ("google", "glassdoor")]
    if api_sites:
        import job_apis
        sites = [s for s in sites if s not in ("google", "glassdoor")]
        # Call the unified API once per query when both google and glassdoor are selected (saves free quota).
        primary_site = "glassdoor" if api_sites == ["glassdoor"] else "google"
        ares = job_apis.search(
            primary_site, term, location, limit=limit, profile=p, save=bool(a.get("save")),
        )
        api_jobs = list(ares.get("jobs") or [])
        pre_saved += int(ares.get("saved_to_hub") or 0)
        seen_api_urls = set()
        for item in api_jobs:
            u = item.get("url")
            if u and u not in seen_api_urls:
                seen_api_urls.add(u)
                rows.append({**item, "job_url": u, "job_url_direct": item.get("apply_url"), "_already_saved": True})
        for api_site in api_sites:
            count = len(api_jobs)
            outcome = {
                "site": api_site, "query": term, "location": location,
                "count": count,
                "warnings": list(ares.get("warnings") or []) if api_site == api_sites[0] else [],
                "status": ares.get("status") if ares.get("status") in ("ok", "no_results", "partial", "failed") else "failed",
            }
            if ares.get("provider"):
                outcome["provider"] = ares["provider"]
            if ares.get("error"):
                outcome["error"] = friendly_provider_error(api_site, ares["error"])
            outcomes.append(outcome)
    if "naukri" in sites and (hold := autopilot.naukri_search_hold()):
        sites = [s for s in sites if s != "naukri"]
        outcomes.append({"site": "naukri", "query": term, "location": location, "count": 0,
                         "warnings": [], "status": "failed", "error": hold})
    # Naukri answers 406 "rate limited" to the per-job page JobSpy fetches for a description, so Naukri is
    # searched without descriptions; the other boards still get them when asked.
    batches = [(sites, describe)] if sites else []  # An empty list can select all boards in JobSpy.
    if describe and "naukri" in sites:
        others = [s for s in sites if s != "naukri"]
        batches = ([(others, True)] if others else []) + [(["naukri"], False)]
    for batch, fetch in batches:
        try:
            df = scrape(site_name=batch, linkedin_fetch_description=fetch, **kw)
            batch_rows = df.to_dict("records") if hasattr(df, "to_dict") else list(df)
            attrs = getattr(df, "attrs", {}) or {}
            errors = attrs.get("errors") or {}
            warnings = attrs.get("warnings") or {}
            rows += batch_rows
            for site in batch:
                count = sum(r.get("site") == site for r in batch_rows)
                error = errors.get(site)
                ws = warnings.get(site) or []
                if isinstance(ws, str):
                    ws = [ws]
                outcome = {"site": site, "query": term, "location": location,
                           "count": count, "warnings": [provider_message(w) for w in ws],
                           "status": ("partial" if count else "failed") if error else ("ok" if count else "no_results")}
                if error:
                    outcome["error"] = friendly_provider_error(site, error)
                outcomes.append(outcome)
        except Exception as e:  # noqa: BLE001 - preserve other batches' results
            for site in batch:
                outcomes.append({"site": site, "query": term, "location": location,
                                 "status": "failed", "count": 0, "warnings": [],
                                 "error": provider_message(f"jobspy failed: {type(e).__name__}: {e}")})
    jobs, skipped, saved = [], 0, pre_saved
    for r in rows:
        title = str(r.get("title") or "")
        if not r.get("_already_saved") and not autopilot.title_ok(p, title):
            skipped += 1
            continue
        j = {"site": r.get("site"), "title": title, "company": _clean(r.get("company")),
             "location": _clean(r.get("location")), "url": _clean(r.get("job_url")),
             "posted": _clean(r.get("date_posted") or r.get("posted")), "is_remote": _clean(r.get("is_remote")),
             "min_amount": _clean(r.get("min_amount")), "max_amount": _clean(r.get("max_amount")),
             "emails": _clean(r.get("emails"))}
        if a.get("save") and j["url"] and not r.get("_already_saved"):
            direct = _clean(r.get("job_url_direct")) or ""
            site = _clean(r.get("company_url_direct")) or ""
            if autopilot.save_job({"source": f"jobspy-{j['site']}", "ext_id": str(_clean(r.get("id")) or ""),
                                   "url": j["url"], "title": title, "company": j["company"] or "",
                                   "location": j["location"] or "", "posted": str(j["posted"] or ""),
                                   "description": _clean(r.get("description")) or "", "apply_type": "unknown",
                                   "apply_url": str(direct), "company_site": str(site)}):
                saved += 1
        jobs.append(j)
    status = search_status(outcomes, len(jobs))
    result = {"query": term, "location": location, "sites": requested, "count": len(jobs),
              "filtered_out_by_title": skipped, "saved_to_hub": saved, "jobs": jobs,
              "search_status": status, "provider_outcomes": outcomes,
              "errors": [o for o in outcomes if o.get("error")],
              "warnings": [{"site": o["site"], "message": w} for o in outcomes for w in o["warnings"]]}
    if status == "failed":
        result["error"] = "All selected search providers failed."
    return result
