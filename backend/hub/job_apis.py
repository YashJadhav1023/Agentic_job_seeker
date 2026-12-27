"""Structured job-search APIs replacing blocked Google Jobs / Glassdoor scrapers.

Call order:
  1. Primary:  OpenWeb Ninja Real-Time Jobs Data (`openwebninja_api_key`, X-API-Key header)
  2. Fallback: SerpApi Google Jobs (`serpapi_api_key`, only when primary is unset, cooling down, out of quota, or fails)
Both keys use isolated cooldowns via keys.py and are never logged.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

import requests

import autopilot
import career_discovery
import core
import keys

OPENWEBNINJA_URL = "https://api.openwebninja.com/realtime-jobs-data/google-jobs/search"
SERPAPI_URL = "https://serpapi.com/search.json"
API_TIMEOUT_SEC = 20


def _valid_http_url(url: str) -> str:
    raw = str(url or "").strip()
    try:
        parsed = urlparse(raw)
    except ValueError:
        return ""
    if parsed.scheme in ("http", "https") and parsed.hostname and not any(ch.isspace() for ch in raw):
        return raw
    return ""


def _build_query(query: str, location: str) -> str:
    q = str(query or "").strip()
    loc = str(location or "").strip()
    if not loc:
        return q
    if loc.lower() in career_discovery._WORLDWIDE_LOCS:
        return f"{q} remote" if "remote" not in q.lower() else q
    return f"{q} in {loc}"


def _country_gl(location: str, profile: dict | None = None) -> str:
    cc = career_discovery.freehire_country(location)
    if cc:
        return cc
    app_country = str(((profile or {}).get("applicant") or {}).get("location", {}).get("country") or "").strip()
    return career_discovery.freehire_country(app_country) or "us"


def _classify_http_error(status: int, text: str) -> str:
    if status == 402:
        return "credits"
    if status in (401, 403):
        return "invalid"
    if status == 429:
        return "rate_limited"
    return keys.classify(status, text)


def _norm_openwebninja(rows: list, site: str, profile: dict, limit: int, save: bool) -> tuple[list[dict], int]:
    jobs, saved, seen = [], 0, set()
    preferred = [
        r for r in rows if isinstance(r, dict) and site == "glassdoor"
        and "glassdoor" in f"{r.get('job_publisher') or ''} {r.get('job_apply_link') or ''}".lower()
    ]
    ordered = preferred + [r for r in rows if isinstance(r, dict) and r not in preferred]
    for it in ordered:
        title = str(it.get("job_title") or "").strip()
        if not title:
            continue
        if (profile.get("search") or {}).get("title_include") and not autopilot.title_ok(profile, title):
            continue
        apply_opts = it.get("apply_options") if isinstance(it.get("apply_options"), list) else []
        direct_opt = next((o.get("apply_link") for o in apply_opts if isinstance(o, dict) and o.get("is_direct") and o.get("apply_link")), "")
        apply_url = _valid_http_url(direct_opt or it.get("job_apply_link") or "")
        url = apply_url or _valid_http_url(it.get("job_google_link") or "")
        if not url or url in seen:
            continue
        seen.add(url)
        loc_parts = [str(it.get(k) or "").strip() for k in ("job_city", "job_state", "job_country")]
        loc_str = ", ".join(x for x in loc_parts if x) or ("Remote" if it.get("job_is_remote") else "")
        desc = str(it.get("job_description") or "")[:12000]
        rec = {
            "site": site,
            "source": f"openwebninja-{site}",
            "ext_id": str(it.get("job_id") or url)[:120],
            "title": title,
            "company": str(it.get("employer_name") or "").strip(),
            "location": loc_str,
            "is_remote": bool(it.get("job_is_remote")),
            "url": url,
            "apply_url": apply_url or url,
            "posted": str(it.get("job_posted_at_datetime_utc") or "")[:32],
            "description": desc,
        }
        if save and autopilot.save_job({
            "source": rec["source"],
            "ext_id": rec["ext_id"],
            "url": rec["url"],
            "title": rec["title"],
            "company": rec["company"],
            "location": rec["location"],
            "posted": rec["posted"],
            "description": desc,
            "apply_type": "external",
            "apply_url": rec["apply_url"],
            "company_site": "",
        }):
            saved += 1
        jobs.append(rec)
        if len(jobs) >= limit:
            break
    return jobs, saved


def _norm_serpapi(rows: list, site: str, profile: dict, limit: int, save: bool) -> tuple[list[dict], int]:
    jobs, saved, seen = [], 0, set()
    for it in rows:
        if not isinstance(it, dict):
            continue
        title = str(it.get("title") or "").strip()
        if not title:
            continue
        if (profile.get("search") or {}).get("title_include") and not autopilot.title_ok(profile, title):
            continue
        apply_opts = it.get("apply_options") if isinstance(it.get("apply_options"), list) else []
        first_link = next((o.get("link") for o in apply_opts if isinstance(o, dict) and o.get("link")), "")
        apply_url = _valid_http_url(first_link)
        url = apply_url or _valid_http_url(it.get("share_link") or "")
        if not url or url in seen:
            continue
        seen.add(url)
        ext = it.get("detected_extensions") if isinstance(it.get("detected_extensions"), dict) else {}
        desc = str(it.get("description") or "")[:12000]
        rec = {
            "site": site,
            "source": f"serpapi-{site}",
            "ext_id": str(it.get("job_id") or url)[:120],
            "title": title,
            "company": str(it.get("company_name") or "").strip(),
            "location": str(it.get("location") or "").strip(),
            "is_remote": bool(ext.get("work_from_home")) or "remote" in str(it.get("location") or "").lower(),
            "url": url,
            "apply_url": apply_url or url,
            "posted": str(ext.get("posted_at") or "")[:32],
            "description": desc,
        }
        if save and autopilot.save_job({
            "source": rec["source"],
            "ext_id": rec["ext_id"],
            "url": rec["url"],
            "title": rec["title"],
            "company": rec["company"],
            "location": rec["location"],
            "posted": rec["posted"],
            "description": desc,
            "apply_type": "external",
            "apply_url": rec["apply_url"],
            "company_site": "",
        }):
            saved += 1
        jobs.append(rec)
        if len(jobs) >= limit:
            break
    return jobs, saved


def _call_openwebninja(site: str, query: str, location: str, limit: int, profile: dict, save: bool, http_get) -> dict:
    key = keys.get("openwebninja")
    if not key:
        return {"status": "skipped", "error": "OpenWeb Ninja key not configured"}
    if cool := keys.failed("openwebninja"):
        return {"status": "skipped", "error": cool}
    try:
        resp = http_get(
            OPENWEBNINJA_URL,
            headers={"X-API-Key": key},
            params={"query": _build_query(query, location)},
            timeout=API_TIMEOUT_SEC,
        )
    except Exception as exc:
        return {"status": "failed", "error": keys.redact(f"OpenWeb Ninja request failed: {type(exc).__name__}")}
    if resp.status_code != 200:
        kind = _classify_http_error(resp.status_code, getattr(resp, "text", ""))
        if kind in ("invalid", "credits"):
            keys.mark_failed("openwebninja", kind, profile=profile)
        return {"status": "failed", "error": keys.redact(f"OpenWeb Ninja HTTP {resp.status_code}")}
    try:
        payload = resp.json()
    except (ValueError, TypeError):
        return {"status": "failed", "error": "OpenWeb Ninja returned invalid JSON"}
    if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
        return {"status": "failed", "error": "OpenWeb Ninja returned unexpected payload"}
    jobs, saved = _norm_openwebninja(payload["data"], site, profile, limit, save)
    return {"status": "ok" if jobs else "no_results", "provider": "openwebninja", "count": len(jobs), "saved_to_hub": saved, "jobs": jobs, "warnings": []}


def _call_serpapi(site: str, query: str, location: str, limit: int, profile: dict, save: bool, http_get) -> dict:
    key = keys.get("serpapi")
    if not key:
        return {"status": "skipped", "error": "SerpApi key not configured"}
    if cool := keys.failed("serpapi"):
        return {"status": "skipped", "error": cool}
    params = {
        "engine": "google_jobs",
        "q": query,
        "hl": "en",
        "gl": _country_gl(location, profile),
        "api_key": key,
    }
    if location and location.lower() not in career_discovery._WORLDWIDE_LOCS:
        params["location"] = location
    elif location.lower() in career_discovery._WORLDWIDE_LOCS:
        params["q"] = f"{query} remote" if "remote" not in query.lower() else query
    try:
        resp = http_get(SERPAPI_URL, params=params, timeout=API_TIMEOUT_SEC)
    except Exception as exc:
        return {"status": "failed", "error": keys.redact(f"SerpApi request failed: {type(exc).__name__}")}
    if resp.status_code != 200:
        kind = _classify_http_error(resp.status_code, getattr(resp, "text", ""))
        if kind in ("invalid", "credits"):
            keys.mark_failed("serpapi", kind, profile=profile)
        return {"status": "failed", "error": keys.redact(f"SerpApi HTTP {resp.status_code}")}
    try:
        payload = resp.json()
    except (ValueError, TypeError):
        return {"status": "failed", "error": "SerpApi returned invalid JSON"}
    if not isinstance(payload, dict):
        return {"status": "failed", "error": "SerpApi returned unexpected payload"}
    if payload.get("error"):
        err_text = keys.redact(str(payload["error"]))
        # Retry once without `location` if SerpApi rejects the formatted city string.
        if "unsupported location" in err_text.lower() and "location" in params:
            retry_params = {k: v for k, v in params.items() if k != "location"}
            retry_params["q"] = _build_query(query, location)
            try:
                resp = http_get(SERPAPI_URL, params=retry_params, timeout=API_TIMEOUT_SEC)
                if resp.status_code == 200:
                    retry_payload = resp.json()
                    if isinstance(retry_payload, dict) and not retry_payload.get("error"):
                        payload = retry_payload
                        err_text = ""
            except Exception:
                pass
        if err_text:
            kind = keys.classify(None, err_text)
            if kind in ("invalid", "credits"):
                keys.mark_failed("serpapi", kind, profile=profile)
            return {"status": "failed", "error": f"SerpApi: {err_text[:160]}"}
    rows = payload.get("jobs_results") or []
    if not isinstance(rows, list):
        return {"status": "failed", "error": "SerpApi returned unexpected jobs payload"}
    jobs, saved = _norm_serpapi(rows, site, profile, limit, save)
    return {"status": "ok" if jobs else "no_results", "provider": "serpapi", "count": len(jobs), "saved_to_hub": saved, "jobs": jobs, "warnings": []}


def search(
    site: str,
    query: str,
    location: str,
    *,
    limit: int = 20,
    profile: dict | None = None,
    save: bool = True,
    http_get=None,
) -> dict:
    """Query OpenWeb Ninja first; fall back automatically to SerpApi on missing key, quota, or error."""
    p = profile if profile is not None else core.load_profile()
    getter = http_get or requests.get
    cap = max(1, min(int(limit), 50))
    errors = []
    for fn in (_call_openwebninja, _call_serpapi):
        res = fn(site, query, location, cap, p, save, getter)
        if res["status"] in ("ok", "no_results"):
            if errors:
                res["warnings"] = [f"Fell back to {res['provider']} ({'; '.join(errors)})"]
            return res
        errors.append(res.get("error") or "provider unavailable")
    if not keys.present("openwebninja") and not keys.present("serpapi"):
        return {
            "status": "failed",
            "provider": "",
            "count": 0,
            "saved_to_hub": 0,
            "jobs": [],
            "warnings": [],
            "error": (
                f"Add an OpenWeb Ninja or SerpApi key in Settings -> AI Settings to search {site.title()} "
                "without datacenter IP blocks."
            ),
        }
    return {
        "status": "failed",
        "provider": "",
        "count": 0,
        "saved_to_hub": 0,
        "jobs": [],
        "warnings": [],
        "error": keys.redact(f"{site.title()} API search failed: {'; '.join(errors)}"),
    }
