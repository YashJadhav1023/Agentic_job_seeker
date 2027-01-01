"""Career board discovery for global_search (b48-career-api).

Sources (in order, capped per run, STOP-checked):
  1. careerops.freehire_search (index of company career sites and ATS boards)
  2. Firecrawl web search (reusing career_scan._post, cooldown & fallback chain) -> Build 46 readers in career_page_finder
  3. User-supplied career_urls (max 10), read once per run with career_page_finder
"""
from __future__ import annotations

import copy
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import json
import math
import re
import threading
import time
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
from posting_identity import PostingIndex, canonical_posting_url, same_opening
import selected_apply

UNSAFE_SKIP_REASON = "Apply on the company site yourself"
WAITING = "Waiting: the address of this job at the employer is not known yet."  # used in SQL: no apostrophe
MISFIT = "Does not fit:"
SAME = "Same vacancy"
CLOSED = "The employer no longer shows this job. Nothing was sent."
TOO_LATE = "The employer's page for this job could not be found in time. Open the posting if you still want it."

MAX_FREEHIRE_PER_PAIR = 25
# Looking up links of the index: one host, so few at a time and a little space between them. Time is the limit, not a number.
LOOKUP_SECONDS = 60.0  # per run
LOOKUP_TIMEOUT = 5
LOOKUP_WORKERS = 4
LOOKUP_GAP = 0.25
PAGE_TRIES = 3  # a page that does not open so often is left to the owner
LOOK_AGAIN = 20  # jobs put aside before, per run
LOOK_AGAIN_DAYS = 14
_PAUSE_KEY, _TRIES_KEY = "freehire_pause_until", "freehire_lookup_tries"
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
    if not company or not url:
        return False
    return career_resolve.owned_registrable_domain(url, company)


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
            return career_resolve.names_one_posting(link) and not career_resolve.lists_jobs(link)
        tenant = career_resolve.address_tenant(link)
        owned = (
            career_resolve.tenant_fit(tenant, company) == "exact"
            or selected_apply._ats_tenant_owned(link, company, career_resolve)
            or _proven(link, company, str(job.get("title") or ""), allow_near=True)
        )
        return owned and not career_resolve.lists_jobs(link) and (
            career_resolve.names_one_posting(link)
            or selected_apply._is_single_no_endpoint_posting(link, career_resolve)
        )
    if company and _company_matches_host(company, link):
        return not career_resolve.lists_jobs(link)
    if not company or not career_resolve.names_one_posting(link) or career_resolve.lists_jobs(link):
        return False
    return (career_resolve.tenant_fit(career_resolve.address_tenant(link), company) == "exact"
            or career_resolve.owned_registrable_domain(link, company)
            or _proven(link, company, str(job.get("title") or ""), allow_near=True))


def _proof_key(url: str) -> str:
    return f"employer_page:{canonical_posting_url(url)}"


def _proven(url: str, company: str, title: str = "", *, allow_near: bool = False) -> bool:
    """The posting itself named this company (or a near tenant when the page did not contradict it) within 30 days."""
    proof = core.kv_get(_proof_key(url))
    if not isinstance(proof, dict):
        return False
    at = str(proof.get("at") or "")
    if at:
        try:
            stamp = datetime.fromisoformat(at)
            if (datetime.now(timezone.utc) - (stamp if stamp.tzinfo else stamp.astimezone())).days > 30:
                return False
        except ValueError:
            return False
    recorded_title = str(proof.get("title") or "")
    if recorded_title and title and recorded_title.casefold() != title.strip().casefold():
        return False
    if allow_near and proof.get("kind") == "near":
        return career_resolve.tenant_fit(career_resolve.address_tenant(url), company) == "near"
    return proof.get("kind", "company") == "company" and career_resolve.name_fit(str(proof.get("company") or ""), company) == "exact"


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
        "lookup_seconds": LOOKUP_SECONDS,
        "lookup_off": False,
        "lookup_misses": 0,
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


# ---------------------------------------------------------------- the employer's address behind a link of the index
# A lookup that did not work out is no answer: the job waits and is asked again. Only an answer ends it, with its own words.
_UNTOUCHED = ("status='skip' AND NOT EXISTS (SELECT 1 FROM application_tasks WHERE job_id=jobs.id) "
              "AND NOT EXISTS (SELECT 1 FROM form_attempts WHERE job_id=jobs.id) "
              "AND NOT EXISTS (SELECT 1 FROM phone_handoffs WHERE job_id=jobs.id) "
              "AND NOT EXISTS (SELECT 1 FROM kv WHERE key='owner_hold:'||jobs.id)")
_TO_LOOK_UP = f"(reason='{UNSAFE_SKIP_REASON}' OR reason LIKE '{WAITING}%' OR reason LIKE '{MISFIT}%')"
_OUR_WORDS = (UNSAFE_SKIP_REASON, WAITING, MISFIT, SAME, CLOSED, "The link leads to ", "The page names ", "The app could not confirm ",
              "This job is already in the list", TOO_LATE)
# What the app itself decided about a listing. Any other reason is the owner's or an attempt's, and both are final.
_AUTOMATIC_RX = re.compile(r"(?:score -?\d|title filter$|weak skill overlap$|needs \d|asks .+\(below |location outside |remote restricted |"
                           r"only for people in |not open to people in |company blocklist$|duplicate of job #|seniority: |already emailed )", re.I)


def _clock() -> float:
    return time.monotonic()


def _now() -> float:
    return time.time()


def _pause_seconds(header: str) -> float:
    """Retry-After in seconds: a number or a date, at most one day; a quarter of an hour when it says nothing usable."""
    text = str(header or "").strip()
    if text.isdigit():
        return min(86400.0, max(1.0, float(text[:9])))
    try:
        return min(86400.0, max(1.0, parsedate_to_datetime(text).timestamp() - _now()))
    except (TypeError, ValueError, IndexError, OverflowError):
        return 900.0


def _no(reason: str) -> dict:
    return {"state": "no", "reason": reason}


def _yours(reason: str, url: str) -> dict:
    return {"state": "yours", "reason": f"{reason} The app did not apply and nothing was sent. If it is the right job, apply there yourself.", "url": url}


def _not_confirmed(job: dict, url: str) -> dict:
    company = job.get("company") or ""
    who = "the employer" if not company or career_resolve.host_of_name(company).count(".") > 1 else company
    return _yours(f"The app could not confirm that {urlparse(url).hostname or 'this site'} is the own page of {who}.", url)


def _decided(db) -> list[dict]:
    """Every job somebody has already dealt with: applied, tried, opened on the phone, on hold or skipped by the owner."""
    rows = [dict(r) for r in db.execute(
        "SELECT id,url,apply_url,company,title,location,description,status,reason,"
        "(SELECT target_url FROM application_tasks t WHERE t.job_id=jobs.id ORDER BY id DESC LIMIT 1) AS target_url,"
        "EXISTS (SELECT 1 FROM application_tasks t WHERE t.job_id=jobs.id AND (t.dry_run=0 OR t.state='form_unconfirmed')) "
        "OR EXISTS (SELECT 1 FROM form_attempts WHERE job_id=jobs.id) OR EXISTS (SELECT 1 FROM phone_handoffs WHERE job_id=jobs.id) "
        "OR EXISTS (SELECT 1 FROM kv WHERE key='owner_hold:'||jobs.id) AS touched FROM jobs")]
    task_urls: dict[int, list[str]] = {}
    for trow in db.execute(f"SELECT t.job_id, t.target_url, {selected_apply._LEARNED_SQL} AS learned FROM application_tasks t"):
        bucket = task_urls.setdefault(trow["job_id"], [])
        if trow["target_url"]:
            bucket.append(trow["target_url"])
        bucket.extend(selected_apply._learned_list(trow["learned"]))
    out = []
    for r in rows:
        if (r["touched"] or r["status"] not in ("new", "scored", "no_contact", "closed", "skip")
                or r["status"] == "skip" and not (_AUTOMATIC_RX.match(r["reason"] or "") or str(r["reason"] or "").startswith(_OUR_WORDS))):
            r["_learned_urls"] = list(dict.fromkeys(task_urls.get(r["id"], ())))
            out.append(r)
    return out + [{**dict(r), "id": None} for r in db.execute(
        "SELECT url,title,company,location FROM applications WHERE status IN ('applied','already_applied','unconfirmed')")]


def _same_as(job: dict, decided: list[dict]) -> dict | None:
    """The verdict when this vacancy was dealt with already, under whatever address, number form or employer name."""
    for other in decided:
        if other["id"] != (job.get("id") or 0) and same_opening(job, other):
            which = f"job #{other['id']}" if other["id"] else "an application that is already recorded"
            return _no(f"{SAME} as {which}. It is not opened again, so the employer never gets two applications.")
    return None


def _ask_index(wrapper: str, state: dict, lock: threading.Lock | None = None) -> tuple[str, str]:
    """Read one Location from the fixed FreeHire endpoint: ('url', address), ('gone', '') or ('wait', ''). Never requests the target."""
    def bump(fn):
        if lock is None:
            return fn()
        with lock:
            return fn()

    def _inc_check():
        state["freehire_checks"] += 1
    bump(_inc_check)
    try:
        r = requests.head(wrapper, allow_redirects=False, timeout=LOOKUP_TIMEOUT)
    except (requests.RequestException, ValueError):
        def _miss():
            state["lookup_misses"] += 1
            state["lookup_off"] |= state["lookup_misses"] >= 3
        bump(_miss)
        return "wait", ""
    code, asked = r.status_code, str(r.headers.get("Retry-After") or "")
    if code == 429 or code == 503 and asked:
        def _pause():
            state["lookup_off"] = True
            until = _now() + _pause_seconds(asked)
            core.kv_set(_PAUSE_KEY, max(float(core.kv_get(_PAUSE_KEY) or 0), until))
        bump(_pause)
        return "wait", ""
    if code == 403:  # it refuses us for now: no more questions in this run
        def _off():
            state["lookup_off"] = True
        bump(_off)
        return "wait", ""
    if code in (404, 410):
        def _reset():
            state["lookup_misses"] = 0
        bump(_reset)
        return "gone", ""
    target = str(r.headers.get("Location") or "") if code in (301, 302, 303, 307, 308) else ""

    def _done():
        state["lookup_misses"] = 0 if target else state["lookup_misses"] + 1
        state["lookup_off"] |= state["lookup_misses"] >= 3
    bump(_done)
    return ("url", target) if target else ("wait", "")


def _known_destination(job: dict) -> str:
    """Repeated searches should not ask again for a posting whose own address is known."""
    if not job.get("ext_id"):
        return ""
    with core.db() as db:
        known = db.execute(
            """SELECT url FROM jobs WHERE source='career-freehire' AND ext_id=? AND company=?
               AND title=? AND location=? AND url=apply_url AND url NOT LIKE 'https://freehire.me/%' LIMIT 2""",
            (job["ext_id"], job["company"], job["title"], job["location"])).fetchall()
    target = known[0]["url"] if len(known) == 1 else ""
    return target if target.startswith("https://") and is_safe_career_job({"company": job["company"], "url": target}) else ""


def _employer_address(job: dict, target: str, decided: list[dict], tries: int) -> dict:
    """What to do with the address a link leads to. Somebody else's page is never taken for the employer's."""
    company, title = job.get("company") or "", job.get("title") or ""
    if career_page_finder._url_refusal(target)[2]:
        return _no("The link leads to an address that is not public. It is not opened.")
    target = careerops.untrack(target)
    host = (urlparse(target).hostname or "").lower()
    if host.endswith("freehire.me") or is_aggregator_url(target) or career_resolve.is_job_site(target, company):
        return _no(f"The link leads to another job site ({host}), not to the employer.")
    found = {**job, "url": target, "apply_url": target}
    if same := _same_as(found, decided):
        return same
    ip, err = career_page_finder.validate_public_url(target)
    if not ip:
        return {"state": "wait"} if err.startswith("Could not resolve") else _no("The link leads to an address that is not public. It is not opened.")
    if not target.startswith("https://"):
        return _yours(f"The link leads to {host} over a connection that is not encrypted.", target)
    if not career_resolve.names_one_posting(target) or not selected_apply._is_single_no_endpoint_posting(target, career_resolve) \
            or career_resolve.lists_jobs(target):
        return _yours(f"The link leads to a general page of {host}, not to this job.", target)
    as_host = career_resolve.host_of_name(company).count(".") > 1
    if company and not as_host and is_safe_career_job({"company": company, "url": target, "source": job.get("source")}):
        return {"state": "ok", "url": target, "company": company, "proven": False}
    near = not as_host and career_resolve.tenant_fit(career_resolve.address_tenant(target), company) == "near"
    page = career_resolve.read_employer(job, target) if company and title else {"says": "nothing"}
    says = page["says"]
    if says == "gone":
        return _no(CLOSED)
    if says == "other":
        return _yours(f"The page names {page['name']} as the employer, not {company}.", target)
    if says == "company" or near:
        name = page["name"] if says == "company" and as_host else company
        url = careerops.untrack(page["url"]) if says == "company" else target
        return _same_as({**found, "company": name}, decided) or {
            "state": "ok", "url": url, "company": name,
            "proven": "company" if says == "company" else "near",
        }
    if says == "unreadable" and tries < PAGE_TRIES - 1:
        return {"state": "wait", "page_wait": True}
    return _not_confirmed(job, target)


def _own_posting(job: dict, decided: list[dict], tries: int) -> dict:
    """The verdict for a web search result: a known career system, or a company page whose job number a board proves."""
    if same := _same_as(job, decided):
        return same
    url = job["url"]
    board = url if is_safe_career_job(job) else career_resolve._greenhouse_of_company_page(job, url)
    if board:
        return {"state": "ok", "url": board, "company": job["company"], "proven": False}
    if "gh_jid=" in url and tries < PAGE_TRIES - 1:  # the board may only not have answered now
        return {"state": "wait", "page_wait": True}
    return _not_confirmed(job, url)


def _look_up(entries: list[dict], state: dict) -> None:
    """Give every entry {"job", "tries"} its "verdict". The best fits come first, a few at a time and with a little space between the
    questions; what time, a pause or STOP leaves over has no verdict and waits."""
    if not entries:
        return
    with core.db() as db:
        decided = _decided(db)
    state["lookup_off"] |= float(core.kv_get(_PAUSE_KEY) or 0) > _now()
    queue, turn = list(entries), threading.Lock()
    state.setdefault("last_lookup", float("-inf"))
    started = _clock()

    def _expired() -> bool:
        return autopilot.stopped() or _clock() - started >= state["lookup_seconds"]

    def work() -> None:
        while True:
            with turn:
                if not queue or _expired():
                    return
                entry = queue.pop(0)
            job = entry["job"]
            try:
                if not _FREEHIRE_GO.fullmatch(job["url"]):
                    entry["verdict"] = _own_posting(job, decided, entry.get("tries", 0))
                    continue
                if same := _same_as(job, decided):
                    entry["verdict"] = same
                    continue
                target, answer = _known_destination(job), "url"
                if not target:
                    wait_for = 0.0
                    with turn:
                        if state["lookup_off"] or _expired():
                            continue
                        wait_for = min(LOOKUP_GAP, max(0.0, LOOKUP_GAP - (_clock() - state["last_lookup"])))
                        state["last_lookup"] = max(state["last_lookup"], _clock()) + wait_for
                    if wait_for > 0:
                        time.sleep(wait_for)
                    with turn:
                        if state["lookup_off"] or _expired():
                            continue
                    entry["asked"] = True
                    answer, target = _ask_index(job["url"], state, turn)
                entry["verdict"] = ({"state": "wait"} if answer == "wait" else _no(CLOSED) if answer == "gone"
                                    else _employer_address(job, target, decided, entry.get("tries", 0)))
            except Exception as exc:  # noqa: BLE001 - one broken link must not stop the others
                print(f"[career] lookup of {job.get('title')!r} failed: {keys.redact(str(exc))[:140]}", flush=True)
                entry["verdict"] = {"state": "wait"}
    workers = [threading.Thread(target=work, daemon=True) for _ in range(min(LOOKUP_WORKERS, len(entries)))]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join()
    state["lookup_seconds"] = max(0.0, state["lookup_seconds"] - (_clock() - started))


def _score(profile: dict, c: dict, rp: dict, job: dict) -> tuple[float, str]:
    """(score, why it does not fit at all). A job that cannot be scored is looked up last."""
    try:
        score, _, reason = autopilot.score_job(profile, c, rp, job)
    except Exception:  # noqa: BLE001
        return -1.0, ""
    return float(score or 0), "" if reason == "weak skill overlap" else reason


def _only_he(db, job_id: int, target: str, reason: str) -> None:
    """A good job the app may not fill stands in Need you with its link. The job stays skipped, so no run takes it up."""
    canon = canonical_posting_url(target)
    if canon:
        for (existing,) in db.execute("SELECT target_url FROM application_tasks WHERE state='needs_review' AND method='career'"):
            if existing and canonical_posting_url(existing) == canon:
                return
    now = core.now_iso()
    db.execute("INSERT INTO application_tasks(batch_id,job_id,run_id,method,target_url,dry_run,state,previous_status,created_at,updated_at,result)"
               " VALUES(?,?,'','career',?,0,'needs_review','skip',?,?,?)",
               (f"found-{job_id}", job_id, target, now, now, json.dumps({
                   "status": "manual", "reason_code": "company_site_manual", "reason": reason, "submission_attempted": False,
                   "submission_confirmed": False, "filled": 0})))


def _keep(job: dict, verdict: dict | None, fits: bool, state: dict | None = None) -> bool:
    """Store what the lookup found. True: the job goes on to scoring. Never replaces a decision or an attempt."""
    verdict = verdict or {"state": "wait"}
    reason = f"{WAITING} The next run tries again." if verdict["state"] == "wait" else verdict.get("reason", "")
    row_id = job.get("id")
    if verdict["state"] == "ok":
        direct = {**job, "url": verdict["url"], "apply_url": verdict["url"], "company": verdict["company"], "company_site": ""}
        target = canonical_posting_url(direct["url"])
        if state is not None and target:
            if target in state["seen_urls"]:
                return False
            state["seen_urls"].add(target)
        def _record_proof():
            kind = verdict.get("proven")
            if kind in ("company", "near") and not is_safe_career_job(direct):
                core.kv_set(_proof_key(verdict["url"]), {
                    "company": verdict["company"], "kind": kind,
                    "title": str(job.get("title") or "").strip(), "at": core.now_iso(),
                })
        if not row_id:
            _record_proof()
            return autopilot.save_job(direct)
        ok, need_proof, blocked = False, False, False
        with core.db() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute(f"SELECT * FROM jobs WHERE id=? AND {_UNTOUCHED} AND {_TO_LOOK_UP}", (row_id,)).fetchone()
            if not old:
                return False
            if selected_apply._matching_history(db, dict(old), direct["url"]):
                blocked_reason = f"{SAME} as an application that is already recorded. It is not opened again, so the employer never gets two applications."
                db.execute(f"UPDATE jobs SET reason=?,updated_at=? WHERE id=? AND {_UNTOUCHED} AND {_TO_LOOK_UP}",
                           (blocked_reason, core.now_iso(), row_id))
                blocked = True
            else:
                twin = next((r["id"] for r in db.execute("SELECT id,url,apply_url FROM jobs WHERE id<>?", (row_id,))
                             if any(canonical_posting_url(u) == target for u in (r["url"], r["apply_url"]) if u)), None)
                if twin is None:
                    ok = db.execute("UPDATE jobs SET url=?,apply_url=?,company=?,status='new',reason='',updated_at=? WHERE id=?",
                                    (direct["url"], direct["url"], direct["company"], core.now_iso(), row_id)).rowcount == 1
                    need_proof = ok
                else:
                    verdict, reason = {"state": "no"}, f"This job is already in the list (job #{twin})."
        if blocked:
            return False
        if ok:
            if need_proof:
                _record_proof()
            return True
    if not row_id:
        if not _save_unsafe_job(job, reason):
            return False
    with core.db() as db:
        db.execute("BEGIN IMMEDIATE")
        lookup_guard = f"AND {_TO_LOOK_UP}" if row_id else f"AND (reason=? OR {_TO_LOOK_UP})"
        params = (row_id or 0, job["url"]) if row_id else (0, job["url"], reason)
        old = db.execute(f"SELECT id,reason FROM jobs WHERE (id=? OR url=?) AND {_UNTOUCHED} {lookup_guard}", params).fetchone()
        if old and old["reason"] != reason:
            db.execute("UPDATE jobs SET reason=?,updated_at=? WHERE id=?", (reason, core.now_iso(), old["id"]))
        if old and verdict["state"] == "yours" and fits:
            # Keep the link in the review task only; never overwrite jobs.apply_url with an unverified or HTTP link.
            _only_he(db, old["id"], verdict["url"], reason)
    return False


def _settle(profile: dict, c: dict, entries: list[dict], state: dict) -> None:
    """Look up and store these jobs. entry["saved"] and entry["verdict"] say what became of each."""
    entries.sort(key=lambda e: (e.get("tries", 0), -e["score"]))
    _look_up(entries, state)
    for e in entries:
        verdict = e.get("verdict")
        if not verdict and e["job"].get("id") and autopilot.stopped():
            continue
        if verdict and verdict.get("state") == "ok":
            direct = canonical_posting_url(verdict["url"])
            if direct and direct in state["seen_urls"]:
                e["dup_in_batch"] = True
                continue
        try:
            e["saved"] = _keep(e["job"], verdict, not e["misfit"] and e["score"] >= float(c["min_score"]), state)
        except Exception as exc:  # noqa: BLE001
            print(f"[career] {e['job'].get('title')!r} could not be saved: {keys.redact(str(exc))[:140]}", flush=True)


def look_again_days(c: dict) -> int:
    return max(int(c.get("job_age_days") or 0), LOOK_AGAIN_DAYS)


def look_again(profile: dict, c: dict, log=print) -> dict:
    """Jobs put aside only because the employer's address was not known: a small portion in every run, good fits first. Those that
    then have one go on to score, place, experience and history like new ones."""
    if autopilot.stopped():
        return {}
    oldest = datetime.now(timezone.utc) - timedelta(days=look_again_days(c))

    def recent(job: dict) -> bool:
        try:
            at = datetime.fromisoformat(str(job.get("found_at") or ""))
        except ValueError:
            return False
        return (at if at.tzinfo else at.astimezone()) >= oldest
    with core.db() as db:
        rows = [dict(r) for r in db.execute(
            f"SELECT * FROM jobs WHERE source IN ('career-freehire','career-web') AND {_UNTOUCHED} AND {_TO_LOOK_UP} ORDER BY id")]
    notes, entries, active_ids = [], [], set()
    tries = core.kv_get(_TRIES_KEY) or {}
    rp = autopilot._safe_resume_profile(profile) if rows else {}
    for job in rows:
        if not recent(job):
            if job["reason"].startswith(WAITING):
                notes.append((TOO_LATE, job["id"]))
            continue
        active_ids.add(str(job["id"]))
        score, misfit = _score(profile, c, rp, job)
        if misfit:
            if job["reason"] != f"{MISFIT} {misfit}":
                notes.append((f"{MISFIT} {misfit}", job["id"]))
            continue
        entries.append({"job": job, "score": score, "misfit": "", "tries": int(tries.get(str(job["id"]), 0))})
    if notes:
        with core.db() as db:
            db.executemany(f"UPDATE jobs SET reason=? WHERE id=? AND {_UNTOUCHED} AND {_TO_LOOK_UP}", notes)
    entries = sorted(entries, key=lambda e: (e["tries"], -e["score"]))[:LOOK_AGAIN]
    if not entries:
        cleaned = {k: v for k, v in tries.items() if k in active_ids}
        if cleaned != tries:
            core.kv_set(_TRIES_KEY, cleaned)
        return {"looked": 0, "opened": 0, "waiting": 0, "yours": 0}
    _settle(profile, c, entries, new_state())
    # Only count page-level unreadable waits toward PAGE_TRIES; FreeHire hiccups/429s do not exhaust page retries.
    waiting = {str(e["job"]["id"]): e["tries"] + 1 for e in entries if (e.get("verdict") or {}).get("page_wait")}
    left = active_ids - {str(e["job"]["id"]) for e in entries if e.get("verdict") and not (e.get("verdict") or {}).get("page_wait")}
    core.kv_set(_TRIES_KEY, {**{k: v for k, v in tries.items() if k in left}, **waiting})
    out = {"looked": sum(bool(e.get("verdict")) for e in entries), "opened": sum(bool(e.get("saved")) for e in entries),
           "waiting": sum((e.get("verdict") or {"state": "wait"})["state"] == "wait" for e in entries),
           "yours": sum((e.get("verdict") or {}).get("state") == "yours" for e in entries)}
    log(f"[career] put aside before: {out['looked']} looked at, {out['opened']} go on, {out['yours']} only the owner can apply to, {out['waiting']} wait")
    return out


def _put_aside_before(wrapper: str) -> tuple[bool, dict | None]:
    """(may the link be looked up, the row it has). A row with an answer, a decision or an attempt is left alone."""
    base = wrapper.split("?")[0]
    with core.db() as db:
        rows = db.execute("SELECT id FROM jobs WHERE url IN (?,?)", (base, base + "?src=web")).fetchall()
        open_ = [dict(r) for r in db.execute(f"SELECT * FROM jobs WHERE url IN (?,?) AND {_UNTOUCHED} AND {_TO_LOOK_UP}", (base, base + "?src=web"))]
    return not rows or len(rows) == len(open_) == 1, open_[0] if len(open_) == 1 else None


def _candidate(profile: dict, eff_profile: dict, role: str, raw_job: dict, source: str, state: dict, company_site: str = "") -> dict | None:
    """A search result as a job row, or None when it does not match the search or was seen in this run."""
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
    return {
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

def _record_jobs(profile: dict, eff_profile: dict, role: str, rows: list, source: str, state: dict, *, warnings: list | None = None, **target) -> list:
    """Save these search results; one answer per row, None for a row that is no match. Links of the index are looked up together."""
    out, entries = [None] * len(rows), []
    for n, raw in enumerate(rows):
        if autopilot.stopped():
            break
        try:
            job = _candidate(profile, eff_profile, role, raw, source, state, target.get("company_site", ""))
            if job and source == "career-freehire" and _FREEHIRE_GO.fullmatch(job["url"]):
                known = _known_destination(job)
                may, old = _put_aside_before(job["url"])
                if old and all(old[k] == job[k] for k in ("ext_id", "company", "title", "location")):
                    job["id"] = old["id"]
                if may and (not old or job.get("id")) or known:
                    entries.append({"n": n, "job": job})
                else:
                    out[n] = _answer(job, False, False)
            elif job:
                out[n] = _record_direct(job, state, **{k: v for k, v in target.items() if k != "company_site"})
        except Exception as exc:  # noqa: BLE001 - one bad row must not stop the others
            if warnings is None:
                raise
            warnings.append(f"Skipped {source.removeprefix('career-')} job: {keys.redact(str(exc))[:140]}")
    if entries:
        c = autopilot.cfg(profile)
        rp = state.setdefault("resume", None) or autopilot._safe_resume_profile(profile)
        state["resume"] = rp
        for e in entries:
            e["score"], e["misfit"] = _score(profile, c, rp, e["job"])
        _settle(profile, c, entries, state)
        for e in entries:
            job, verdict = e["job"], e.get("verdict") or {}
            safe = verdict.get("state") == "ok"
            if safe:
                if e.get("dup_in_batch"):
                    continue
                job = {**job, "url": verdict["url"], "company": verdict["company"]}
            else:
                state["unsafe_urls"].add(job["url"])
            out[e["n"]] = _answer(job, safe, bool(e.get("saved")))
    return out


def _record_direct(job: dict, state: dict, *, target_url: str = "", target_kind: str = "page", target_info: dict | None = None) -> dict:
    """A job that already has an employer's address."""
    if is_safe_career_job(job, target_url=target_url, target_kind=target_kind, target_info=target_info):
        with core.db() as db:
            same = _same_as(job, _decided(db))
        if same:
            state["unsafe_urls"].add(job["url"])
            _save_unsafe_job(job, same["reason"])
            return _answer(job, False, False)
        return _answer(job, True, autopilot.save_job(job))
    state["unsafe_urls"].add(job["url"])
    _save_unsafe_job(job, UNSAFE_SKIP_REASON)  # a web result gets its second look, and its exact reason, in look_again
    return _answer(job, False, False)


def _answer(job: dict, safe: bool, saved: bool) -> dict:
    return {"url": job["url"], "apply_url": job["url"], "source": job["source"], "title": job["title"], "company": job["company"],
            "location": job["location"], "auto_eligible": safe, "saved": saved}


def _record_job(profile: dict, eff_profile: dict, role: str, raw_job: dict, source: str, state: dict, **target) -> dict | None:
    return _record_jobs(profile, eff_profile, role, [raw_job], source, state, **target)[0]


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
        rows = [item for item in fh_rows or [] if isinstance(item, dict) and not item.get("closed_at")]
        found_jobs.extend(j for j in _record_jobs(profile, eff_profile, role, rows, "career-freehire", state, warnings=warnings) if j)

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
