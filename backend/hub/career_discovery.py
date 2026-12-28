"""Career board discovery for global_search (b48-career-api).

Sources (in order, capped per run, STOP-checked):
  1. careerops.freehire_search (index of company career sites and ATS boards)
  2. Firecrawl web search (reusing career_scan._post, cooldown & fallback chain) -> Build 46 readers in career_page_finder
  3. User-supplied career_urls (max 10), read once per run with career_page_finder
"""
from __future__ import annotations

import copy
import math
import re
from urllib.parse import urlparse

import requests

import autopilot
import career_apply_decide
import career_apply_select
import career_page_finder
import career_resolve
import career_scan
import careerops
import core
import form_qa
import keys
import locale_options
from posting_identity import PostingIndex, canonical_posting_url
import selected_apply

UNSAFE_SKIP_REASON = "Apply on the company site yourself"

MAX_FREEHIRE_PER_PAIR = 25
MAX_FREEHIRE_REDIRECTS = 25  # per run, after title, location and duplicate filters
_FREEHIRE_GO = re.compile(r"https://freehire\.me/api/v1/go/[A-Za-z0-9_-]+(?:\?src=web)?")
MAX_FIRECRAWL_QUERIES_PER_RUN = 2
MAX_FIRECRAWL_SCRAPES_PER_RUN = 4
MAX_BOARDS_PER_RUN = 6
MAX_SEARCH_RESULTS_PER_QUERY = 8
MAX_CAREER_URLS = 10
MAX_PAGES_PER_BOARD = 3
MAX_JOBS_PER_BOARD = 50

_WORLDWIDE_LOCS = frozenset({"", "remote", "worldwide", "global", "anywhere", "all", "all cities"})
_US_STATE_CODES = frozenset({
    "AL", "AK", "AZ", "AR", "CA", "CO", "CT", "DE", "FL", "GA", "HI", "ID", "IL", "IN", "IA", "KS", "KY", "LA",
    "ME", "MD", "MA", "MI", "MN", "MS", "MT", "NE", "NV", "NH", "NJ", "NM", "NY", "NC", "ND", "OH", "OK", "OR",
    "PA", "RI", "SC", "SD", "TN", "TX", "UT", "VT", "VA", "WA", "WV", "WI", "WY", "DC",
})


def freehire_country(location: str) -> str | None:
    """Map a location string to a lowercase ISO-2 country code for freehire, or None for worldwide."""
    raw = str(location or "").strip()
    if raw.lower() in _WORLDWIDE_LOCS:
        return None
    parts = [p.strip() for p in re.split(r"[,;/]+", raw) if p.strip()]
    for i in range(len(parts) - 1, -1, -1):
        part = parts[i]
        if part.lower() in _WORLDWIDE_LOCS:
            continue
        is_us_state_suffix = (i == len(parts) - 1 and len(parts) >= 2 and part.isupper() and part in _US_STATE_CODES)
        if not is_us_state_suffix:
            iso = locale_options._country(part)
            if iso:
                return iso.lower()
        city_country = form_qa._CITY_COUNTRY.get(part.lower()) or career_apply_decide._AUTH_CITY_COUNTRY.get(part.lower())
        if city_country:
            c_iso = locale_options._country(city_country)
            if c_iso:
                return c_iso.lower()
        found = form_qa._extract_countries(part, profile=True)
        if len(found) == 1:
            c_iso = locale_options._country(next(iter(found)))
            if c_iso:
                return c_iso.lower()
    return None


def title_matches_role(profile: dict, role: str, title: str) -> bool:
    """Keep only titles matching the requested role (and not excluded by profile title_exclude)."""
    title = str(title or "").strip()
    if not title:
        return False
    role = str(role or "").strip()
    if not role:
        import autopilot
        return autopilot.title_ok(profile, title)
    pat = str((profile.get("search") or {}).get("title_exclude") or "").strip()
    if pat:
        try:
            if re.search(pat, title, re.I) and not re.search(pat, role, re.I):
                return False
        except re.error:
            pass
    return career_resolve.title_similarity(role, title) >= career_resolve.TITLE_MIN


def is_aggregator_url(url: str) -> bool:
    """True for job-board aggregators (LinkedIn, Naukri, Indeed, Glassdoor, etc.), excluding Google's own careers site."""
    try:
        parsed = urlparse(str(url or ""))
        host = (parsed.hostname or "").lower().rstrip(".")
        path = (parsed.path or "").lower()
    except ValueError:
        return True
    if not host:
        return False
    if host == "careers.google.com" or (
        host in ("google.com", "www.google.com")
        and (path.startswith("/about/careers") or path.startswith("/careers"))
    ):
        return False
    return bool(career_apply_select.BOARD_RX.search(host))


def _company_matches_host(company: str, url: str) -> bool:
    host = (urlparse(str(url or "")).hostname or "").lower().rstrip(".").removeprefix("www.")
    if not host or not company:
        return False
    words = career_resolve._company_words(company) - career_resolve.WORKDAY_GENERIC_COMPANY_WORDS
    host_tokens = {t for t in re.split(r"[^a-z0-9]+", host.split(".")[0]) if t}
    if words and words.issubset(host_tokens):
        return True
    joined = "".join(re.findall(r"[a-z0-9]+", career_resolve.SUFFIX_RX.sub(" ", company.lower())))
    if len(joined) >= 3 and re.sub(r"[^a-z0-9]", "", host.split(".")[0]) == joined:
        return True
    # Also allow exact label matches like jobs.acme.com or acme.co.in (never prefix lookalikes like acmeevil.com).
    return len(joined) >= 4 and f".{joined}." in f".{host}."


def is_safe_career_job(job: dict, *, target_url: str = "", target_kind: str = "page", target_info: dict | None = None) -> bool:
    """Build 46 safety check: public address AND (company's own domain OR known ATS posting for that company)."""
    link = str(job.get("apply_url") or job.get("url") or "").strip()
    if not link or is_aggregator_url(link) or (urlparse(link).hostname or "").lower() in ("freehire.me", "www.freehire.me"):
        return False
    ip, _err = career_page_finder.validate_public_url(link)
    if not ip:
        return False
    # Web-search results (career-web) may never self-certify a generic domain; only recognised ATS postings pass.
    if str(job.get("source") or "") == "career-web" and not career_page_finder.detect_ats_board(link):
        return False
    if target_url:
        return career_page_finder._is_auto_eligible_job_url(
            target_url, link, target_kind=target_kind, target_info=target_info
        )
    company = str(job.get("company") or "").strip()
    company_site = str(job.get("company_site") or "").strip()
    if company_site and career_scan._on_target_host(
        company_site if "://" in company_site else f"https://{company_site}", link
    ):
        return True
    job_ats = career_page_finder.detect_ats_board(link)
    if job_ats:
        if not company:
            return career_resolve.names_one_posting(link)
        got_slug = str(job_ats[1].get("slug") or job_ats[1].get("tenant") or "").strip().lower()
        target_words = career_resolve._company_words(company) - career_resolve.WORKDAY_GENERIC_COMPANY_WORDS
        slug_tokens = {t for t in re.split(r"[^a-z0-9]+", got_slug) if t}
        joined = "".join(re.findall(r"[a-z0-9]+", career_resolve.SUFFIX_RX.sub(" ", company.lower())))
        owned = (
            (bool(target_words) and target_words.issubset(slug_tokens))
            or (len(joined) >= 3 and re.sub(r"[^a-z0-9]", "", got_slug) == joined)
            or selected_apply._ats_tenant_owned(link, company, career_resolve)
        )
        return owned and (
            career_resolve.names_one_posting(link)
            or selected_apply._is_single_no_endpoint_posting(link, career_resolve)
        )
    if company and _company_matches_host(company, link):
        return True
    return False


def new_state(total_pairs: int = 1) -> dict:
    """Per-run state shared across (role, location) pairs to enforce caps and read career_urls once."""
    return {
        "total_pairs": max(1, int(total_pairs or 1)),
        "pairs_done": 0,
        "firecrawl_queries_used": 0,
        "firecrawl_scrapes_used": 0,
        "boards_read": 0,
        "seen_boards": set(),
        "board_cache": {},
        "seen_urls": set(),
        "freehire_checks": 0,
        "career_urls_done": False,
        "career_url_cache": [],
        "unsafe_urls": set(),
        "caps_logged": False,
    }


def _extract_search_urls(resp: object) -> list[str]:
    if not isinstance(resp, dict):
        return []
    data = resp.get("data")
    if isinstance(data, dict):
        items = data.get("web") or data.get("results") or []
    elif isinstance(data, list):
        items = data
    else:
        items = resp.get("web") or []
    out: list[str] = []
    for item in items:
        if isinstance(item, str):
            out.append(item.strip())
        elif isinstance(item, dict) and item.get("url"):
            out.append(str(item["url"]).strip())
    return out


def _build_firecrawl_query(role: str, location: str) -> str:
    loc = str(location or "").strip()
    loc_part = f" {loc}" if loc and loc.lower() not in _WORLDWIDE_LOCS else (" remote" if loc.lower() == "remote" else "")
    return (
        f'"{role}"{loc_part} careers jobs '
        "(site:greenhouse.io OR site:lever.co OR site:ashbyhq.com OR site:myworkdayjobs.com "
        "OR site:smartrecruiters.com OR site:apply.workable.com) "
        "-site:linkedin.com -site:indeed.com -site:naukri.com -site:glassdoor.com"
    )


def _effective_profile(profile: dict, location: str) -> dict:
    eff = copy.deepcopy(profile or {})
    search = eff.setdefault("search", {})
    loc = str(location or "").strip()
    if loc:
        search["locations"] = [loc]
    return eff


def _save_unsafe_job(j: dict, reason: str = UNSAFE_SKIP_REASON) -> bool:
    """Save an unsafe or unverified career job as skip with no jd_emails or hr_contacts."""
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        known = PostingIndex(dict(row) for row in db.execute("SELECT id,source,ext_id,url,company,title FROM jobs"))
        if known.find(j) is not None:
            return False
        now = core.now_iso()
        cur = db.execute(
            "INSERT OR IGNORE INTO jobs(source,ext_id,url,title,company,location,posted,description,company_site,"
            "recruiter,apply_type,jd_emails,status,reason,found_at,updated_at,apply_url) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                j["source"], j.get("ext_id", ""), j["url"], j.get("title", ""), j.get("company", ""),
                j.get("location", ""), j.get("posted", ""), j.get("description", ""), "",
                j.get("recruiter", ""), j.get("apply_type", "external"), "[]", "skip", reason, now, now,
                j.get("apply_url", ""),
            ),
        )
        return cur.rowcount > 0


def _freehire_destination(job: dict, state: dict) -> str:
    """Read one Location from the fixed FreeHire endpoint. Never request the redirect target here."""
    wrapper, company = job["url"], job["company"]
    if not company or not _FREEHIRE_GO.fullmatch(wrapper):
        return ""
    # Repeated searches should not spend the redirect budget on known postings.
    if job["ext_id"]:
        with core.db() as db:
            known = db.execute(
                """SELECT url FROM jobs WHERE source='career-freehire' AND ext_id=? AND company=?
                   AND title=? AND location=? AND url=apply_url AND url NOT LIKE 'https://freehire.me/%' LIMIT 2""",
                (job["ext_id"], company, job["title"], job["location"]),
            ).fetchall()
        if len(known) == 1:
            target = known[0]["url"]
            if target.startswith("https://") and is_safe_career_job({"company": company, "url": target}):
                return target
    if state["freehire_checks"] >= MAX_FREEHIRE_REDIRECTS:
        return ""
    state["freehire_checks"] += 1
    try:
        r = requests.head(wrapper, allow_redirects=False, timeout=3)
        if r.status_code not in (301, 302, 303, 307, 308):
            return ""
        target = r.headers.get("Location", "")
        if not target.startswith("https://") or career_page_finder._url_refusal(target)[2]:
            return ""
        target = careerops.untrack(target)
        if not career_resolve.names_one_posting(target) or not selected_apply._is_single_no_endpoint_posting(target, career_resolve):
            return ""
        if is_safe_career_job({"company": company, "url": target, "source": "career-freehire"}):
            return target
    except (requests.RequestException, ValueError):
        pass
    return ""


def _save_freehire_destination(wrapper: str, job: dict) -> bool:
    """Keep the ID of an untouched system skip. Never replace a decision or attempt."""
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        base = wrapper.split("?")[0]
        previous = db.execute("SELECT id,url FROM jobs WHERE url IN (?,?)", (base, base + "?src=web")).fetchall()
        if len(previous) > 1:
            return False
        old = previous[0] if previous else None
        if old:
            if not job["ext_id"] or selected_apply._matching_history(db, dict(old), job["url"]):
                return False
            target = canonical_posting_url(job["url"])
            for row in db.execute("SELECT url,apply_url FROM jobs WHERE id<>?", (old["id"],)):
                if any(canonical_posting_url(value) == target for value in row if value):
                    return False
            cur = db.execute(
                """UPDATE jobs SET url=?, apply_url=?, status='new', reason='', updated_at=?
                   WHERE id=? AND source='career-freehire' AND apply_url=url AND ext_id=? AND company=? AND title=?
                   AND location=? AND status='skip' AND reason=? AND score IS NULL
                   AND NOT EXISTS (SELECT 1 FROM application_tasks WHERE job_id=jobs.id)
                   AND NOT EXISTS (SELECT 1 FROM form_attempts WHERE job_id=jobs.id)
                   AND NOT EXISTS (SELECT 1 FROM phone_handoffs WHERE job_id=jobs.id)""",
                (job["url"], job["apply_url"], core.now_iso(), old["id"], job["ext_id"], job["company"],
                 job["title"], job["location"], UNSAFE_SKIP_REASON),
            )
            return cur.rowcount == 1
    return autopilot.save_job(job)


def _record_job(
    profile: dict,
    eff_profile: dict,
    role: str,
    raw_job: dict,
    source: str,
    state: dict,
    *,
    target_url: str = "",
    target_kind: str = "page",
    target_info: dict | None = None,
    company_site: str = "",
) -> dict | None:
    title = str(raw_job.get("title") or "").strip()
    raw_url = str(raw_job.get("apply_url") or raw_job.get("url") or "").strip()
    url = careerops.untrack(raw_url)
    if not title or not url:
        return None
    if career_page_finder._url_refusal(url)[2]:
        return None
    if is_aggregator_url(url) or (raw_job.get("url") and is_aggregator_url(str(raw_job["url"]))):
        return None
    if not title_matches_role(profile, role, title):
        return None
    if autopilot.location_mismatch(eff_profile, raw_job):
        return None
    canon = canonical_posting_url(url)
    if canon in state["seen_urls"]:
        return None
    state["seen_urls"].add(canon)

    company = str(raw_job.get("company") or "").strip()
    loc = str(raw_job.get("location") or "").strip()
    if str(raw_job.get("work_mode") or "").strip().lower() == "remote" and not autopilot.is_remote_location(loc):
        loc = f"{loc} (Remote)" if loc else "Remote"
    site = company_site or str(raw_job.get("company_site") or "").strip()
    job_payload = {
        "source": source,
        "ext_id": str(raw_job.get("ext_id") or raw_job.get("external_id") or ""),
        "url": url,
        "apply_url": url,
        "title": title,
        "company": company,
        "location": loc,
        "posted": str(raw_job.get("posted") or raw_job.get("posted_at") or "")[:10],
        "description": str(raw_job.get("description") or ""),
        "company_site": site,
        "apply_type": "external",
    }
    wrapper = ""
    if source == "career-freehire" and _FREEHIRE_GO.fullmatch(url):
        destination = _freehire_destination(job_payload, state)
        safe = bool(destination)
        if safe:
            wrapper, url = url, destination
            direct = canonical_posting_url(url)
            if direct in state["seen_urls"]:
                return None
            state["seen_urls"].add(direct)
            job_payload.update(url=url, apply_url=url, company_site="")
    else:
        safe = is_safe_career_job(job_payload, target_url=target_url, target_kind=target_kind, target_info=target_info)
    saved = False
    if not safe:
        state["unsafe_urls"].add(url)
        _save_unsafe_job(job_payload, UNSAFE_SKIP_REASON)
    elif wrapper:
        saved = _save_freehire_destination(wrapper, job_payload)
    else:
        saved = autopilot.save_job(job_payload)
    return {
        "url": url,
        "apply_url": url,
        "source": source,
        "title": title,
        "company": company,
        "location": loc,
        "auto_eligible": safe,
        "saved": saved,
    }


def _read_target_with_b46(
    target: str,
    *,
    allow_domain_resolve: bool = False,
    state: dict | None = None,
    max_scrapes: int | None = None,
    log=None,
) -> tuple[list[dict], str, str, str, dict | None]:
    """Read an ATS board, company domain, or career page with career_page_finder Build 46 readers."""
    effective_target = target
    target_kind = "page"
    target_info: dict | None = None
    detected = career_page_finder.detect_ats_board(target)
    if detected:
        target_kind, target_info = detected[0], detected[1]
        jobs, err = career_page_finder.read_ats_board(
            detected[0], detected[1], max_pages=MAX_PAGES_PER_BOARD, max_jobs=MAX_JOBS_PER_BOARD
        )
        return jobs, err, effective_target, target_kind, target_info
    budget = None
    token = None
    if state is not None:
        budget = {
            "used": int(state.get("firecrawl_scrapes_used", 0)),
            "max": MAX_FIRECRAWL_SCRAPES_PER_RUN if max_scrapes is None else min(MAX_FIRECRAWL_SCRAPES_PER_RUN, int(max_scrapes)),
            "log": log,
        }
        token = career_scan._FIRECRAWL_BUDGET.set(budget)
    try:
        if allow_domain_resolve and urlparse(target).path in ("", "/"):
            kind, resolved, info = career_page_finder._resolve_domain_target(target)
            if kind == "ats":
                jobs, err = career_page_finder.read_ats_board(
                    resolved, info, max_pages=MAX_PAGES_PER_BOARD, max_jobs=MAX_JOBS_PER_BOARD
                )
                return jobs, err, target, resolved, info
            r_ip, r_err = career_page_finder.validate_public_url(resolved)
            if not r_ip:
                return [], r_err, resolved, "page", None
            effective_target = resolved
        jobs, _pages, err = career_page_finder.read_career_page(
            effective_target, max_pages=MAX_PAGES_PER_BOARD, max_jobs=MAX_JOBS_PER_BOARD
        )
        return jobs, err, effective_target, target_kind, target_info
    finally:
        if token is not None:
            career_scan._FIRECRAWL_BUDGET.reset(token)
        if state is not None and budget is not None:
            state["firecrawl_scrapes_used"] = int(budget["used"])


def discover(
    profile: dict,
    role: str,
    location: str,
    career_urls: list[str] | None = None,
    state: dict | None = None,
    log=print,
) -> dict:
    """Discover matching career-page jobs for one (role, location) pair."""
    if state is None:
        state = new_state()
    if not state["caps_logged"]:
        state["caps_logged"] = True
        log(
            f"[career] caps: freehire_per_pair={MAX_FREEHIRE_PER_PAIR}, "
            f"firecrawl_queries={MAX_FIRECRAWL_QUERIES_PER_RUN}/run, "
            f"firecrawl_scrapes={MAX_FIRECRAWL_SCRAPES_PER_RUN}/run, "
            f"boards={MAX_BOARDS_PER_RUN}/run, career_urls={MAX_CAREER_URLS}/run, "
            f"pages_per_board={MAX_PAGES_PER_BOARD}, jobs_per_board={MAX_JOBS_PER_BOARD}"
        )
    if autopilot.stopped():
        return {
            "jobs": [],
            "provider_outcomes": [{
                "site": "career",
                "query": role,
                "location": location,
                "count": 0,
                "status": "no_results",
                "warnings": ["Stopped."],
            }],
            "unsafe_urls": state["unsafe_urls"],
        }

    eff_profile = _effective_profile(profile, location)
    found_jobs: list[dict] = []
    errors: list[str] = []
    warnings: list[str] = []
    remaining_pairs = max(1, int(state.get("total_pairs", 1)) - int(state.get("pairs_done", 0)))
    remaining_queries = max(0, MAX_FIRECRAWL_QUERIES_PER_RUN - int(state["firecrawl_queries_used"]))
    remaining_boards = max(0, MAX_BOARDS_PER_RUN - int(state["boards_read"]))
    remaining_scrapes = max(0, MAX_FIRECRAWL_SCRAPES_PER_RUN - int(state["firecrawl_scrapes_used"]))
    pair_query_budget = min(remaining_queries, math.ceil(remaining_queries / remaining_pairs)) if remaining_queries else 0
    pair_board_budget = min(remaining_boards, math.ceil(remaining_boards / remaining_pairs)) if remaining_boards else 0
    pair_scrape_budget = min(remaining_scrapes, math.ceil(remaining_scrapes / remaining_pairs)) if remaining_scrapes else 0
    pair_scrape_cap = int(state["firecrawl_scrapes_used"]) + pair_scrape_budget
    pair_boards_read = 0
    try:
        # 1. careerops.freehire_search
        fh_country = freehire_country(location)
        log(f"[career] freehire {role!r} country={fh_country or 'worldwide'} limit={MAX_FREEHIRE_PER_PAIR}")
        try:
            fh_rows = careerops.freehire_search(role, country=fh_country, limit=MAX_FREEHIRE_PER_PAIR)
        except Exception as exc:  # noqa: BLE001
            fh_rows = []
            errors.append(f"freehire search failed: {str(exc)[:140]}")
        for item in fh_rows or []:
            if autopilot.stopped():
                break
            if not isinstance(item, dict) or item.get("closed_at"):
                continue
            try:
                saved = _record_job(profile, eff_profile, role, item, "career-freehire", state)
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"Skipped freehire job: {keys.redact(str(exc))[:140]}")
                continue
            if saved:
                found_jobs.append(saved)

        # 2. Firecrawl web search -> Build 46 readers in career_page_finder (cached once per run)
        if not autopilot.stopped():
            if pair_query_budget > 0 and pair_board_budget > 0:
                cooling = keys.failed("firecrawl") if not career_scan._is_post_mocked() else ""
                if cooling:
                    errors.append(f"Firecrawl unavailable ({keys.redact(cooling)[:120]})")
                else:
                    q = _build_firecrawl_query(role, location)
                    state["firecrawl_queries_used"] += 1
                    log(f"[career] firecrawl search ({state['firecrawl_queries_used']}/{MAX_FIRECRAWL_QUERIES_PER_RUN}): {q[:120]}")
                    try:
                        resp = career_scan._post("/search", {"query": q, "limit": MAX_SEARCH_RESULTS_PER_QUERY}, timeout=30)
                        board_urls = _extract_search_urls(resp)
                    except career_scan.ScannerUnavailable as exc:
                        board_urls = []
                        errors.append(f"Firecrawl unavailable: {keys.redact(str(exc))[:140]}")
                    except Exception as exc:  # noqa: BLE001
                        board_urls = []
                        errors.append(f"Firecrawl search failed: {keys.redact(str(exc))[:140]}")
                    for b_url in board_urls:
                        if (
                            autopilot.stopped()
                            or state["boards_read"] >= MAX_BOARDS_PER_RUN
                            or pair_boards_read >= pair_board_budget
                        ):
                            break
                        if is_aggregator_url(b_url):
                            continue
                        norm_board = b_url.split("#", 1)[0].rstrip("/").lower()
                        if norm_board in state["seen_boards"]:
                            continue
                        ip, refusal = career_page_finder.validate_public_url(b_url)
                        if not ip:
                            warnings.append(f"Skipped {b_url}: {refusal}")
                            continue
                        state["seen_boards"].add(norm_board)
                        state["boards_read"] += 1
                        pair_boards_read += 1
                        log(f"[career] reading board ({state['boards_read']}/{MAX_BOARDS_PER_RUN}): {b_url}")
                        try:
                            jobs, err, eff_target, kind, info = _read_target_with_b46(
                                b_url, allow_domain_resolve=False, state=state, max_scrapes=pair_scrape_cap, log=log
                            )
                        except Exception as exc:  # noqa: BLE001
                            warnings.append(f"Skipped {b_url}: {keys.redact(str(exc))[:140]}")
                            continue
                        if err and not jobs:
                            warnings.append(f"{b_url}: {err}")
                            continue
                        state["board_cache"][norm_board] = (b_url, jobs, eff_target, kind, info)

            for b_url, jobs, eff_target, kind, info in list(state["board_cache"].values()):
                if autopilot.stopped():
                    break
                web_target = "" if kind == "page" else eff_target
                for j in jobs:
                    if autopilot.stopped():
                        break
                    try:
                        saved = _record_job(
                            profile,
                            eff_profile,
                            role,
                            j,
                            "career-web",
                            state,
                            target_url=web_target,
                            target_kind=kind,
                            target_info=info if kind != "page" else None,
                            company_site="",
                        )
                    except Exception as exc:  # noqa: BLE001
                        warnings.append(f"Skipped job from {b_url}: {keys.redact(str(exc))[:140]}")
                        continue
                    if saved:
                        found_jobs.append(saved)

        # 3. User-supplied career_urls (read once per run, max 10; filtered for every pair)
        if career_urls and not state["career_urls_done"] and not autopilot.stopped():
            state["career_urls_done"] = True
            targets = career_page_finder.parse_targets(career_urls)[:MAX_CAREER_URLS]
            for target in targets:
                if autopilot.stopped():
                    break
                if is_aggregator_url(target):
                    warnings.append(f"Skipped aggregator link: {target}")
                    continue
                ip, refusal = career_page_finder.validate_public_url(target)
                if not ip:
                    errors.append(f"{target}: {refusal}")
                    continue
                log(f"[career] reading career_url: {target}")
                try:
                    jobs, err, eff_target, kind, info = _read_target_with_b46(
                        target, allow_domain_resolve=True, state=state, log=log
                    )
                except Exception as exc:  # noqa: BLE001
                    warnings.append(f"Skipped {target}: {keys.redact(str(exc))[:140]}")
                    continue
                if err and not jobs:
                    errors.append(f"{target}: {err}")
                    continue
                state["career_url_cache"].append((target, jobs, eff_target, kind, info))

        if not autopilot.stopped():
            for target, jobs, eff_target, kind, info in state["career_url_cache"]:
                if autopilot.stopped():
                    break
                site = (urlparse(eff_target).hostname or "") if kind == "page" else ""
                for j in jobs:
                    if autopilot.stopped():
                        break
                    try:
                        saved = _record_job(
                            profile,
                            eff_profile,
                            role,
                            j,
                            "career",
                            state,
                            target_url=eff_target,
                            target_kind=kind,
                            target_info=info,
                            company_site=site,
                        )
                    except Exception as exc:  # noqa: BLE001
                        warnings.append(f"Skipped job from {target}: {keys.redact(str(exc))[:140]}")
                        continue
                    if saved:
                        found_jobs.append(saved)
    finally:
        state["pairs_done"] = int(state.get("pairs_done", 0)) + 1

    count = len(found_jobs)
    if errors and count:
        status = "partial"
    elif errors:
        status = "failed"
    elif count:
        status = "ok"
    else:
        status = "no_results"
    outcome: dict = {
        "site": "career",
        "query": role,
        "location": location,
        "count": count,
        "warnings": warnings[:10],
        "status": status,
    }
    if errors:
        outcome["error"] = "; ".join(errors)[:300]
    return {
        "jobs": found_jobs,
        "provider_outcomes": [outcome],
        "unsafe_urls": state["unsafe_urls"],
    }
