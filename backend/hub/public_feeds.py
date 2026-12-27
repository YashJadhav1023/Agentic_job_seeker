"""Zero-key, all-industry global job feeds (Himalayas, Arbeitnow, Remotive, Remote OK, We Work Remotely).

Every feed is fetched with a plain HTTP GET (no login, no API key, no browser). Listings are filtered dynamically
by each user's own search query, locations, and title rules in profile.yaml — never locked to one role or country.
"""
from __future__ import annotations

from datetime import datetime, timezone
import html as _html
import re
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

import requests

import autopilot
import core

UA = {"User-Agent": "NextRole/1.0 (+job-search)"}
FEED_TIMEOUT_SEC = 12
WORLDWIDE_TERMS = frozenset({
    "", "all", "anywhere", "anywhere in the world", "global", "international", "remote", "worldwide",
})
_COUNTRY_ALIASES = {
    "uk": "united kingdom",
    "gb": "united kingdom",
    "great britain": "united kingdom",
    "england": "united kingdom",
    "us": "united states",
    "usa": "united states",
    "u s": "united states",
    "u s a": "united states",
    "uae": "united arab emirates",
    "bengaluru": "bangalore",
    "bangalore": "bengaluru",
    "gurgaon": "gurugram",
    "gurugram": "gurgaon",
    "bombay": "mumbai",
    "mumbai": "bombay",
    "de": "germany",
    "fr": "france",
    "ca": "canada",
    "au": "australia",
    "in": "india",
}
_GENERIC_QUERY_WORDS = frozenset({"and", "or", "the", "for", "with", "in", "of", "at", "remote", "job", "jobs"})


def _strip_html(raw: str) -> str:
    text = re.sub(r"<!--[\s\S]*?-->", " ", str(raw or ""))
    text = re.sub(r"<(?:style|script)\b[^>]*>[\s\S]*?(?:</(?:style|script)>|$)", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", _html.unescape(text)).strip()


def _norm_loc(value: str) -> str:
    s = re.sub(r"[^a-z0-9]+", " ", str(value or "").lower()).strip()
    return s


def _loc_phrases(value: str, *, allow_us_states: bool = True) -> set[str]:
    import career_discovery
    raw = str(value or "").strip()
    if not raw:
        return set()
    raw_parts = [p.strip() for p in re.split(r"[,;/()|\-]+", raw) if p.strip()]
    out = set()
    full = _norm_loc(raw)
    if full and full not in {"remote", "hybrid", "onsite", "on site", "wfh", "work from home"}:
        out.add(_COUNTRY_ALIASES.get(full, full))
    for idx, rp in enumerate(raw_parts):
        np = _norm_loc(rp)
        if not np or np in {"remote", "hybrid", "onsite", "on site", "wfh", "work from home"}:
            continue
        # Only treat 2-letter codes as US states when uppercase suffix in "City, ST" (never alias "ca"->"canada" there).
        if allow_us_states and idx >= 1 and len(rp) == 2 and rp.isupper() and rp in career_discovery._US_STATE_CODES:
            out.add("united states")
            continue
        # Never treat English preposition "in" or lowercase "ca" as country codes inside arbitrary phrases.
        if len(np) == 2 and np == "in" and rp != "IN":
            continue
        if len(np) == 2 and idx == 0 and len(raw_parts) > 1:
            continue
        out.add(_COUNTRY_ALIASES.get(np, np))
    return out


def _allowed_location_sets(allowed_locations: list[str] | set[str] | tuple[str, ...] | None) -> tuple[set[str], set[str]]:
    if not allowed_locations:
        return set(), set()
    import form_qa
    phrases: set[str] = set()
    countries: set[str] = set()
    for entry in allowed_locations:
        raw = str(entry or "").strip()
        if not raw or _norm_loc(raw) in WORLDWIDE_TERMS:
            continue
        phrases.update(_loc_phrases(raw))
        ck = form_qa.location_country_key(raw)
        if ck:
            countries.add(ck)
        countries.update(form_qa._extract_countries(raw, profile=True))
    return phrases, countries


def location_matches(
    job_loc: str,
    target_loc: str,
    *,
    is_remote: bool = False,
    allowed_locations: list[str] | set[str] | tuple[str, ...] | None = None,
) -> bool:
    """Worldwide remote roles match everywhere; restricted or non-remote roles must match whole city/country phrases."""
    target_norm = _norm_loc(target_loc)
    job_norm = _norm_loc(job_loc)
    if target_norm in WORLDWIDE_TERMS:
        if job_norm in WORLDWIDE_TERMS or any(p in job_norm for p in ("anywhere", "worldwide", "global")):
            return bool(is_remote) or job_norm in WORLDWIDE_TERMS or "remote" in job_norm or any(
                p in job_norm for p in ("anywhere", "worldwide", "global")
            )
        allowed_phrases, allowed_countries = _allowed_location_sets(allowed_locations)
        if allowed_phrases or allowed_countries:
            import form_qa
            j_phrases = _loc_phrases(job_loc)
            if allowed_phrases and (j_phrases & allowed_phrases):
                return True
            j_countries = form_qa._extract_countries(job_loc, profile=True)
            j_ck = form_qa.location_country_key(job_loc)
            if j_ck:
                j_countries = set(j_countries) | {j_ck}
            return bool(allowed_countries and (j_countries & allowed_countries))
        return bool(is_remote) or job_norm in WORLDWIDE_TERMS or "remote" in job_norm
    if job_norm in WORLDWIDE_TERMS:
        return bool(is_remote) or not job_norm
    if any(p in job_norm for p in ("anywhere", "worldwide", "global")):
        return True
    t_phrases = _loc_phrases(target_loc)
    j_phrases = _loc_phrases(job_loc)
    if not t_phrases:
        return True
    return bool(t_phrases & j_phrases)


def _query_matches(query: str, title: str, tags: list[str] | None = None) -> bool:
    words = [w for w in re.findall(r"[a-z0-9+#]+", str(query or "").lower()) if len(w) >= 2 and w not in _GENERIC_QUERY_WORDS]
    if not words:
        return True
    hay = f"{title} {' '.join(tags or ())}".lower()
    hits = sum(1 for w in words if w in hay)
    needed = len(words) if len(words) <= 2 else (len(words) + 1) // 2
    return hits >= needed


def _valid_http_url(url: str) -> str:
    raw = str(url or "").strip()
    try:
        parsed = urlparse(raw)
    except ValueError:
        return ""
    if parsed.scheme in ("http", "https") and parsed.hostname and not any(ch.isspace() for ch in raw):
        return raw
    return ""


def _iso_date(val) -> str:
    if val in (None, ""):
        return ""
    if isinstance(val, (int, float)) and val > 1000000000:
        try:
            return datetime.fromtimestamp(float(val), tz=timezone.utc).date().isoformat()
        except (OSError, OverflowError, ValueError):
            return ""
    return str(val)[:32]


def _fetch_himalayas(query: str, limit: int, http_get) -> list[dict]:
    resp = http_get(
        "https://himalayas.app/jobs/api/search",
        headers=UA,
        params={"q": query, "limit": min(max(limit, 1), 20)},
        timeout=FEED_TIMEOUT_SEC,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code}")
    items = (resp.json() or {}).get("jobs") or []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        url = _valid_http_url(it.get("applicationLink") or it.get("guid") or "")
        if not url:
            continue
        locs = it.get("locationRestrictions") or []
        loc_str = ", ".join(str(x).strip() for x in locs if str(x).strip()) if isinstance(locs, list) else str(locs or "")
        out.append({
            "source": "feed-himalayas",
            "site": "feed-himalayas",
            "ext_id": str(it.get("guid") or url)[:120],
            "title": str(it.get("title") or "").strip(),
            "company": str(it.get("companyName") or "").strip(),
            "location": loc_str or "Worldwide",
            "is_remote": True,
            "url": url,
            "apply_url": url,
            "posted": _iso_date(it.get("pubDate")),
            "description": _strip_html(it.get("description") or it.get("excerpt") or ""),
            "tags": [str(x) for x in (it.get("categories") or []) if x],
        })
    return out


def _fetch_arbeitnow(query: str, limit: int, http_get) -> list[dict]:
    resp = http_get(
        "https://www.arbeitnow.com/api/job-board-api",
        headers=UA,
        params={"page": 1},
        timeout=FEED_TIMEOUT_SEC,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code}")
    items = (resp.json() or {}).get("data") or []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        url = _valid_http_url(it.get("url") or "")
        if not url:
            continue
        tags = [str(x) for x in (it.get("tags") or []) if x]
        out.append({
            "source": "feed-arbeitnow",
            "site": "feed-arbeitnow",
            "ext_id": str(it.get("slug") or url)[:120],
            "title": str(it.get("title") or "").strip(),
            "company": str(it.get("company_name") or "").strip(),
            "location": str(it.get("location") or ("Remote" if it.get("remote") else "")).strip(),
            "is_remote": bool(it.get("remote")),
            "url": url,
            "apply_url": url,
            "posted": _iso_date(it.get("created_at")),
            "description": _strip_html(it.get("description") or ""),
            "tags": tags,
        })
    return out


def _fetch_remotive(query: str, limit: int, http_get) -> list[dict]:
    resp = http_get(
        "https://remotive.com/api/remote-jobs",
        headers=UA,
        params={"search": query, "limit": min(max(limit, 1), 25)},
        timeout=FEED_TIMEOUT_SEC,
    )
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code}")
    items = (resp.json() or {}).get("jobs") or []
    out = []
    for it in items:
        if not isinstance(it, dict):
            continue
        url = _valid_http_url(it.get("url") or "")
        if not url:
            continue
        out.append({
            "source": "feed-remotive",
            "site": "feed-remotive",
            "ext_id": str(it.get("id") or url)[:120],
            "title": str(it.get("title") or "").strip(),
            "company": str(it.get("company_name") or "").strip(),
            "location": str(it.get("candidate_required_location") or "Worldwide").strip(),
            "is_remote": True,
            "url": url,
            "apply_url": url,
            "posted": _iso_date(it.get("publication_date")),
            "description": _strip_html(it.get("description") or ""),
            "tags": [str(x) for x in (it.get("tags") or []) if x],
        })
    return out


def _fetch_remoteok(query: str, limit: int, http_get) -> list[dict]:
    resp = http_get("https://remoteok.com/api", headers=UA, timeout=FEED_TIMEOUT_SEC)
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code}")
    raw = resp.json() or []
    if not isinstance(raw, list):
        return []
    out = []
    for it in raw:
        if not isinstance(it, dict) or not (it.get("position") or it.get("title")):
            continue
        url = _valid_http_url(it.get("url") or it.get("apply_url") or "")
        apply_url = _valid_http_url(it.get("apply_url") or "") or url
        if not url:
            continue
        out.append({
            "source": "feed-remoteok",
            "site": "feed-remoteok",
            "ext_id": str(it.get("id") or it.get("slug") or url)[:120],
            "title": str(it.get("position") or it.get("title") or "").strip(),
            "company": str(it.get("company") or "").strip(),
            "location": str(it.get("location") or "Worldwide").strip(),
            "is_remote": True,
            "url": url,
            "apply_url": apply_url,
            "posted": _iso_date(it.get("date")),
            "description": _strip_html(it.get("description") or ""),
            "tags": [str(x) for x in (it.get("tags") or []) if x],
        })
    return out


def _fetch_wwr(query: str, limit: int, http_get) -> list[dict]:
    resp = http_get("https://weworkremotely.com/remote-jobs.rss", headers=UA, timeout=FEED_TIMEOUT_SEC)
    if resp.status_code != 200:
        raise RuntimeError(f"HTTP {resp.status_code}")
    content = resp.content or b""
    if len(content) > 5 * 1024 * 1024:
        raise ValueError("RSS feed exceeded 5 MB limit")
    # Guard against DTD/entity payloads including non-UTF-8 encodings (e.g. UTF-16).
    text = content.decode("utf-8", errors="strict")
    upper = text.upper()
    if "<!DOCTYPE" in upper or "<!ENTITY" in upper:
        raise ValueError("unsafe XML declaration rejected")
    root = ET.fromstring(text)
    out = []
    for item in root.findall(".//item"):
        raw_title = (item.findtext("title") or "").strip()
        if ":" in raw_title:
            company, title = (part.strip() for part in raw_title.split(":", 1))
        else:
            company, title = "", raw_title
        url = _valid_http_url(item.findtext("link") or item.findtext("guid") or "")
        if not url or not title:
            continue
        region = (item.findtext("region") or "").strip()
        country = (item.findtext("country") or "").strip()
        loc_str = region or country or "Worldwide"
        out.append({
            "source": "feed-wwr",
            "site": "feed-wwr",
            "ext_id": str(item.findtext("guid") or url)[:120],
            "title": title,
            "company": company,
            "location": loc_str,
            "is_remote": True,
            "url": url,
            "apply_url": url,
            "posted": _iso_date(item.findtext("pubDate")),
            "description": _strip_html(item.findtext("description") or ""),
            "tags": [t.strip() for t in (item.findtext("skills") or "").split(",") if t.strip()],
        })
    return out


FEEDS = (
    ("feed-himalayas", _fetch_himalayas),
    ("feed-arbeitnow", _fetch_arbeitnow),
    ("feed-remotive", _fetch_remotive),
    ("feed-remoteok", _fetch_remoteok),
    ("feed-wwr", _fetch_wwr),
)


def _passes_profile_title(profile: dict, title: str) -> bool:
    s = (profile or {}).get("search") or {}
    if not s.get("title_include"):
        return True
    inc = bool(re.search(s["title_include"], title, re.I))
    exc = bool(s.get("title_exclude") and re.search(s["title_exclude"], title, re.I))
    return inc and not exc


def search(
    *,
    query: str,
    location: str,
    profile: dict | None = None,
    limit: int = 20,
    save: bool = True,
    http_get=None,
) -> dict:
    """Fetch all five zero-key public feeds, filter for the current user, and optionally save to hub.db."""
    p = profile if profile is not None else core.load_profile()
    raw_allowed = (p.get("search") or {}).get("locations")
    allowed_locs = raw_allowed if isinstance(raw_allowed, list) else None
    getter = http_get or requests.get
    cap = max(1, min(int(limit), 50))
    jobs, outcomes, seen_urls = [], [], set()
    saved = 0
    for feed_name, fn in FEEDS:
        try:
            raw_items = fn(query, cap, getter)
            kept = []
            for item in raw_items:
                title = item.get("title") or ""
                url = item.get("url") or ""
                if not title or not url or url in seen_urls:
                    continue
                if not _query_matches(query, title, item.get("tags")):
                    continue
                if not _passes_profile_title(p, title):
                    continue
                if not location_matches(
                    item.get("location") or "",
                    location,
                    is_remote=bool(item.get("is_remote")),
                    allowed_locations=allowed_locs,
                ):
                    continue
                seen_urls.add(url)
                raw_loc = str(item.get("location") or "").strip()
                norm_raw = _norm_loc(raw_loc)
                saved_loc = (
                    f"Remote ({raw_loc})"
                    if item.get("is_remote") and raw_loc and norm_raw not in WORLDWIDE_TERMS
                    and "remote" not in norm_raw
                    and not any(w in norm_raw for w in ("anywhere", "worldwide", "global"))
                    else raw_loc
                )
                if save:
                    if autopilot.save_job({
                        "source": item["source"],
                        "ext_id": item.get("ext_id") or "",
                        "url": url,
                        "title": title,
                        "company": item.get("company") or "",
                        "location": saved_loc,
                        "posted": item.get("posted") or "",
                        "description": (item.get("description") or "")[:12000],
                        "apply_type": "external",
                        "apply_url": item.get("apply_url") or url,
                        "company_site": "",
                    }):
                        saved += 1
                kept.append(item)
                if len(jobs) + len(kept) >= cap:
                    break
            jobs.extend(kept)
            outcomes.append({
                "site": feed_name,
                "query": query,
                "location": location,
                "count": len(kept),
                "warnings": [],
                "status": "ok" if kept else "no_results",
            })
            if len(jobs) >= cap:
                break
        except Exception as exc:  # noqa: BLE001 - isolate one failing feed from the others
            outcomes.append({
                "site": feed_name,
                "query": query,
                "location": location,
                "count": 0,
                "warnings": [],
                "status": "failed",
                "error": f"{feed_name} failed: {type(exc).__name__}: {str(exc)[:140]}",
            })
    if all(o["status"] == "failed" for o in outcomes):
        status = "failed"
    elif any(o["status"] == "failed" for o in outcomes):
        status = "partial"
    else:
        status = "ok" if jobs else "no_results"
    return {
        "search_status": status,
        "count": len(jobs),
        "saved_to_hub": saved,
        "jobs": jobs,
        "provider_outcomes": outcomes,
        "errors": [o for o in outcomes if o.get("error")],
        "warnings": [],
    }
