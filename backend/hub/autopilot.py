"""job-hub autopilot: discover -> score -> (platform apply) -> email fallback, with automated guards instead of prompts.

Flow of one run (all inside one background process, see server.autopilot_run):
  1. discover  LinkedIn (public pages via ai-job-search CLI) + Naukri (read-only Playwright) -> `jobs` table with full JD
  2. score     title filter, years-of-experience, skills overlap with the resume -> jobs.score / status scored|skip
  3. apply     ranked stored LinkedIn/Naukri postings through the same durable selected-application runner as the app.
               A confirmed restriction puts the platform on cooldown; uncertain submissions require review.
  3b. forms    good jobs on company career pages: fill + submit the application form (career_apply.py). A form that
               cannot be completed safely (CAPTCHA, login, unanswerable required field) falls through to step 4.
  4. email     for good jobs: address in the JD (best) -> company site -> verified role inbox. A job is emailed when
               it names an address, or when its platform is restricted / it has no Easy Apply.
               The email is written from the JD + resume by composer.py and the resume PDF is attached.
Guards (no human prompt needed): data/STOP kill-switch, daily/run caps, one email per company window, suppression list,
bounce + unsubscribe handling, send window, recipient only from JD/site/verified inbox (never from free text args),
dry-run unless profile safety allows live actions.
"""
import imaplib, json, math, os, random, re, subprocess, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import composer
import contacts
import core
import durable
import mail_reader
import profile_settings
import services
from posting_identity import PostingIndex

STOP_FILE = core.ROOT / "data" / "STOP"
BUN = os.environ.get("JOBHUB_BUN") or str(core.ROOT / ".tools" / "node_modules" / ".bin" / "bun")
AIJS = core.ROOT / "ai-job-search"
LI_CLI = ".agents/skills/linkedin-search/cli/src/cli.ts"
LOC_MAP = {"pune": "Pune, Maharashtra, India", "mumbai": "Mumbai, Maharashtra, India", "hyderabad": "Hyderabad, Telangana, India",
           "bangalore": "Bengaluru, Karnataka, India", "bengaluru": "Bengaluru, Karnataka, India",
           "navi mumbai": "Navi Mumbai, Maharashtra, India", "thane": "Thane, Maharashtra, India"}
RESTRICT_RX = re.compile(r"restrict|unusual activity|security verification|captcha|verify (?:it'?s )?you|temporarily (?:paused|blocked)|"
                         r"too many requests|\b429\b|daily limit|easy apply limit|access denied|account.{0,20}(?:suspend|limit)|"
                         r"session (?:has )?expired|log ?in required|please log ?in", re.I)
DEFAULTS = {"min_score": 45, "max_discover": 30, "per_query": 8, "max_emails_per_run": 8, "send_window": None, "send_days": None,
            "apply_limits": {"naukri": None, "linkedin": None}, "platform_apply_minutes": 20, "platform_cooldown_hours": 24, "job_age_days": 1, "alert_score": 85,
            "max_search_queries": 6, "career_apply": True, "career_apply_max_per_day": 40, "career_apply_max_per_run": 10,
            "career_apply_company_days": 30, "career_apply_retry_days": 3, "career_apply_max_attempts": 2,
            "scan_posts": False, "use_jobspy": False, "jobspy_sites": [], "schedule_every_hours": 0,
            "company_blocklist": ["jobgether"], "max_years_tolerance": 1, "polish_model": "", "max_lookups": 15,
            "career_resolve": True, "career_resolve_max_per_run": 15, "career_resolve_firecrawl": True}
DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
APPLY_BATCH = 5  # board jobs per application run; the time budget, STOP and pauses are checked between batches
RUN_TIMEOUT_SEC = 3 * 3600  # launcher backstop for a whole run; each phase keeps its own, much shorter, time budget
FORM_TIMEOUT_SEC = 25 * 60  # well below RUN_TIMEOUT_SEC: leave time for the email phase after forms


def cfg(profile: dict) -> dict:
    """Autopilot settings with defaults. A limit saved as null means no limit and is returned as core.UNLIMITED."""
    c = dict(DEFAULTS)
    c.update(profile_settings.section(profile, "autopilot"))
    for key in ("max_discover", "career_apply_max_per_run"):
        c[key] = core.run_limit(c[key], DEFAULTS[key])
    if c["career_apply_max_per_day"] is None:
        c["career_apply_max_per_day"] = core.UNLIMITED
    saved = c["apply_limits"] if isinstance(c["apply_limits"], dict) else {}
    c["apply_limits"] = {k: core.run_limit(v) for k, v in {**DEFAULTS["apply_limits"], **saved}.items()}
    return c


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


def stopped() -> bool:
    return STOP_FILE.exists()


# ---------------------------------------------------------------- platform state (restriction handling)
def platform_blocked(name: str) -> str:
    with core.db() as c:
        r = c.execute("SELECT blocked_until, reason FROM platform_state WHERE platform=?", (name,)).fetchone()
    if r and r["blocked_until"] > datetime.now().isoformat():
        return r["reason"] or "blocked"
    return ""


# What a site's refusal means for the pause. Order matters: a "captcha ... timed out" is a human check, and
# naukri_routes.LOGIN_BLOCKED (the edge drops every sign-in load) is a refusal, not an expired login.
_PAUSE_KINDS = (
    ("daily_limit", re.compile(r"easy apply limit|daily (?:easy )?(?:apply|application|submission)?\s*limit|"
                               r"limit (?:for|of) (?:today|the day)|apply (?:again )?tomorrow", re.I)),
    ("human_check", re.compile(r"captcha|human|verify (?:it'?s )?you|verification|are you a robot|unusual activity|"
                               r"security check|checkpoint", re.I)),
    ("rate_limit", re.compile(r"\b429\b|too many requests|rate[- ]?limit", re.I)),
    ("denied", re.compile(r"\b403\b|access denied|denied access|forbidden|is blocking the server|cloudflare|"
                          r"\bblocked search\b", re.I)),
    ("login", re.compile(r"log[- ]?in\b|sign[- ]?in\b|session (?:has )?expired|needs an account", re.I)),
    ("network", re.compile(r"time(?:d )?[- ]?out|could not open|transport failure|connection failure|navigation failed|"
                           r"service unavailable|\berr_[a-z0-9_]+", re.I)),
)
_FIRST_PAUSE_HOURS = {"rate_limit": .25, "human_check": 2.0, "denied": 2.0}  # doubled on each repeat, up to `hours`
_REPEAT_SEC = 24 * 3600  # a pause of the same kind within this time after the last one counts as a repeat
_RETRY_AFTER_RX = re.compile(r"retry[- ]after\D{0,3}(\d{1,6})\s*(min|hour|h\b)?", re.I)
_NETWORK_ISSUES: dict = {}  # platform -> last failure of this process that did not pause it (run report only)


def pause_kind(reason: str) -> str:
    return next((kind for kind, rx in _PAUSE_KINDS if rx.search(reason or "")), "other")


def _pause_hours(name: str, kind: str, hours: float, reason: str) -> float:
    """How long the site's own refusal is respected. `hours` (platform_cooldown_hours) is the longest pause; a
    Retry-After sent by the site is always waited out in full."""
    if kind in ("other", "login"):
        return hours  # a login pause ends as soon as the owner signs in again (clear_pause)
    now = time.time()
    key = f"platform_pause:{name}:{kind}"
    last = core.kv_get(key)
    repeats = (int(last.get("n") or 0) if isinstance(last, dict)
               and now - float(last.get("until") or 0) < _REPEAT_SEC else 0)
    if kind == "daily_limit":
        # The site's daily allowance: next day. If it is still used up then (a rolling day), look again in 4 h.
        midnight = (datetime.now() + timedelta(days=1)).replace(hour=0, minute=10, second=0, microsecond=0)
        out = 4.0 if repeats else (midnight - datetime.now()).total_seconds() / 3600
    else:
        out = min(hours, _FIRST_PAUSE_HOURS[kind] * 2 ** min(repeats, 10))
        if m := _RETRY_AFTER_RX.search(reason):
            unit = (m.group(2) or "").lower()
            out = max(int(m.group(1)) / (60 if unit == "min" else 1 if unit else 3600), 1 / 60)
    core.kv_set(key, {"n": repeats + 1, "until": now + out * 3600})
    return out


def block_platform(name: str, hours: float, reason: str) -> None:
    """Pause a platform because the site itself refused or challenged us. `hours` is the longest pause; the kind of
    refusal decides the real one. A timeout or network error is not a refusal and never pauses."""
    kind = pause_kind(reason)
    if kind == "network":
        _NETWORK_ISSUES[name] = reason[:200]
        log(f"platform '{name}' not paused, network problem: {reason[:100]}")
        return
    with core.db() as c:
        row = c.execute("SELECT blocked_until, reason FROM platform_state WHERE platform=?", (name,)).fetchone()
    if (row and (row["blocked_until"] or "") > datetime.now().isoformat() and pause_kind(row["reason"]) == kind
            and not _RETRY_AFTER_RX.search(reason)):
        return  # the same incident seen by another job or phase must not lengthen the pause
    until = (datetime.now() + timedelta(hours=_pause_hours(name, kind, float(hours), reason))).isoformat()
    if row and (row["blocked_until"] or "") >= until:
        return  # a shorter pause never replaces a longer one that is still running (e.g. until tomorrow)
    with core.db() as c:
        c.execute("INSERT OR REPLACE INTO platform_state(platform,blocked_until,reason,at) VALUES(?,?,?,?)",
                  (name, until, reason[:200], core.now_iso()))
        if kind == "login":  # a sign-in checked before this expiry says nothing about now
            c.execute("DELETE FROM kv WHERE key=?", (f"session_check:{name}",))
    log(f"platform '{name}' on cooldown until {until[:16]}: {reason[:100]}")


def clear_pause(name: str, kinds=("login", "human_check")) -> bool:
    """End a pause the owner has dealt with (signed in again, completed the check). Other kinds stay."""
    with core.db() as c:
        row = c.execute("SELECT reason FROM platform_state WHERE platform=?", (name,)).fetchone()
        if not row or pause_kind(row["reason"]) not in kinds:
            return False
        c.execute("DELETE FROM platform_state WHERE platform=?", (name,))
    log(f"platform '{name}' resumed: the owner completed the sign-in or check")
    return True


def _signed_in_again(platform: str, profile: dict, reason: str) -> bool:
    """A login pause ends once the saved session works again, whichever way the owner signed in."""
    if pause_kind(reason) != "login":
        return False
    import session_check
    try:
        with core.profile_lock(core.ROOT / ".profiles" / platform):
            state = session_check.check(platform, profile)["state"]
            if state != "ok":
                if state != "unknown":
                    session_check.ensure(platform, profile)  # cached state: only reminds the owner to sign in
                return False
    except Exception:  # noqa: BLE001 - an unreadable session keeps the pause
        return False
    return clear_pause(platform, ("login",))


def restriction_in(text: str) -> str:
    m = RESTRICT_RX.search(text or "")
    return m.group(0) if m else ""


# ---------------------------------------------------------------- job store
def save_job(j: dict) -> bool:
    emails = contacts.extract_emails(j.get("description", ""))
    with core.db() as c:
        c.execute("BEGIN IMMEDIATE")
        known = PostingIndex(dict(row) for row in c.execute("SELECT id,source,ext_id,url,company,title FROM jobs"))
        if known.find(j) is not None:
            return False
        cur = c.execute(
            "INSERT OR IGNORE INTO jobs(source,ext_id,url,title,company,location,posted,description,company_site,recruiter,apply_type,"
            "jd_emails,status,found_at,updated_at,apply_url) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (j["source"], j.get("ext_id", ""), j["url"], j.get("title", ""), j.get("company", ""), j.get("location", ""),
             j.get("posted", ""), j.get("description", ""), j.get("company_site", ""), j.get("recruiter", ""),
             j.get("apply_type", "unknown"), json.dumps(emails), "new", core.now_iso(), core.now_iso(), j.get("apply_url", "")))
        inserted = cur.rowcount > 0
    for e in emails:
        dom = contacts.domain_of(e)
        if contacts.mx_hosts(dom):
            v = contacts.verify_email(e)
            with core.db() as c:
                c.execute(
                    "INSERT OR IGNORE INTO hr_contacts(email,name,role,company,domain,city,confidence,note,kind,found_at)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (e, j.get("recruiter", ""), j.get("title", ""), j.get("company", ""), dom, j.get("location", ""),
                     "high" if v in ("valid", "catch_all") else "medium",
                     f"job listing: {j.get('source')} - {j.get('title')}", "job", core.now_iso()))
    return inserted




def set_job(job_id: int, **kw) -> None:
    kw["updated_at"] = core.now_iso()
    cols = ", ".join(f"{k}=?" for k in kw)
    with core.db() as c:
        c.execute(f"UPDATE jobs SET {cols} WHERE id=?", (*kw.values(), job_id))


def known_urls() -> set:
    with core.db() as c:
        return {r[0] for r in c.execute("SELECT url FROM jobs")}


def _job_id(url: str) -> int:
    with core.db() as c:
        exact = c.execute("SELECT id FROM jobs WHERE url=?", (url,)).fetchone()
        if exact:
            return exact[0]
        known = PostingIndex(dict(row) for row in c.execute("SELECT id,source,ext_id,url,company,title FROM jobs"))
    matched = known.find({"url": url})
    if matched is None:
        raise ValueError("The posting has not been saved")
    return matched["id"]


# ---------------------------------------------------------------- discovery
def _bun(args: list, timeout: int = 75) -> str:
    r = subprocess.run([BUN, "run", LI_CLI] + args, cwd=str(AIJS), capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout)[:300])
    return r.stdout


def title_ok(profile: dict, title: str) -> bool:
    f = profile_settings.title_filter(profile)
    return bool(re.search(f["include"], title or "", re.I)) and not (f["exclude"] and re.search(f["exclude"], title or "", re.I))


def search_pairs(profile: dict, c: dict, name: str) -> list:
    """This run's [keyword, location] pairs: every combination of search.keywords x search.locations, rotated so
    successive runs cover all of them while each run issues at most autopilot.max_search_queries searches."""
    s = profile["search"]
    kws = [k for k in s.get("keywords") or [] if k]
    locs = [l for l in s.get("locations") or [] if l and str(l).lower() != "all"] or [""]
    return core.rotate(name, [[k, l] for k in kws for l in locs], int(c.get("max_search_queries", 6)))


def preferred_country(profile: dict) -> str:
    """The country the owner wants to work in: the first country named in search.locations, else the country of the
    first preferred city, else applicant.location.country. "" when the profile says none (B48: no hard-coded India)."""
    import form_qa
    import careerops
    for raw in (profile.get("search") or {}).get("locations") or []:
        loc = str(raw).strip().lower()
        if not loc or loc in {"remote", "all", "all cities", "global", "worldwide", "anywhere"}:
            continue
        found = sorted(form_qa._extract_countries(loc, profile=True))
        if found:
            return found[0].title()
        city = form_qa._CITY_COUNTRY.get(loc) or form_qa._CITY_COUNTRY.get(careerops.CITY_ALIASES.get(loc, loc))
        if city:
            return city.title()
    return str(_home_country(profile)).title()


def linkedin_location(loc: str) -> str:
    """Full LinkedIn location for known Indian cities; any other value is passed through (LinkedIn resolves free text)."""
    return LOC_MAP.get(loc.strip().lower(), loc.strip())


def discover_linkedin(profile: dict, c: dict, budget: int) -> int:
    if platform_blocked("linkedin_search"):
        log("linkedin discovery on cooldown, skipped")
        return 0
    new, seen = 0, known_urls()
    for kw, raw_loc in search_pairs(profile, c, "linkedin_pairs"):
        loc = linkedin_location(raw_loc) if raw_loc else "Remote"
        if new >= budget or stopped():
            return new
        try:
            age = next((d for d in (1, 7, 14, 30) if int(c["job_age_days"]) <= d), 30)
            res = json.loads(_bun(["search", "-q", kw, "-l", loc, "--limit", str(c["per_query"]), "--jobage", str(age),
                                   "--format", "json"])).get("results", [])
        except Exception as e:  # noqa: BLE001
            if restriction_in(str(e)):
                # The public search has no sign-in to renew: a refusal of unknown kind rests it for an hour only.
                hours = 1 if pause_kind(str(e)) in ("login", "other") else c["platform_cooldown_hours"]
                block_platform("linkedin_search", hours, str(e))
                return new
            log(f"linkedin search failed ({kw}/{loc}): {str(e)[:100]}")
            continue
        for r in res:
            url = r["url"].split("?")[0]
            if new >= budget or url in seen or not title_ok(profile, r["title"]):
                continue
            try:
                time.sleep(random.uniform(3, 6))
                d = json.loads(_bun(["detail", r["id"], "--format", "json"]))
            except Exception as e:  # noqa: BLE001
                if restriction_in(str(e)):  # the site asks for a pause: every further page would only make it longer
                    block_platform("linkedin_search", 1 if pause_kind(str(e)) in ("login", "other") else c["platform_cooldown_hours"], str(e))
                    return new
                log(f"linkedin detail failed {r['id']}: {str(e)[:80]}")
                continue
            if save_job({"source": "linkedin", "ext_id": r["id"], "url": url, "title": r["title"], "company": r["company"],
                         "location": r.get("location", ""), "posted": r.get("date", ""),
                         "description": d.get("description", ""), "apply_type": "unknown"}):
                new += 1
                seen.add(url)
                if re.search(r"mid-senior|director|executive", d.get("seniority") or "", re.I):
                    set_job(_job_id(url), status="skip", reason=f"seniority: {d.get('seniority')}")
        time.sleep(4)
    return new


def _record_naukri_output(stdout: str, profile: dict, budget: int) -> tuple[int, str]:
    """Store discovery results; a BLOCKED marker pauses further Naukri search requests."""
    new, blocked = 0, ""
    for line in str(stdout or "").splitlines():
        if line.startswith("BLOCKED"):
            blocked = line[:200]
            block_platform("naukri_search", 6, blocked)
        elif line.startswith("REVIEW ") and new < budget:
            import naukri_routes
            try:
                card = json.loads(line[7:])
                if isinstance(card, dict) and naukri_routes.save_for_review(card, profile):
                    new += 1
            except (json.JSONDecodeError, KeyError):
                continue
        elif line.startswith("JOB "):
            try:
                if save_job(json.loads(line[4:])):
                    new += 1
            except (json.JSONDecodeError, KeyError):
                continue
    return new, blocked


def naukri_search_hold() -> str:
    """Shared by every hosted board search. Existing application holds are separate."""
    import naukri_alerts
    if naukri_alerts.enabled():
        return "Naukri web search blocked while automatic email alerts are enabled."
    if platform_blocked("naukri_search"):
        return "Naukri web search blocked by the current cooldown."
    return ""


def _naukri_search_issue(r) -> str:
    """Why this search says nothing about the jobs of today, or "" when it did read the pages."""
    if getattr(r, "returncode", 0):
        return "The Naukri search stopped with an error."
    out = str(r.stdout or "")
    m = re.search(r"^PAGES (\{.*\})\s*$", out, re.M)
    if m:
        pages = json.loads(m.group(1))
        if pages["cards"] or not pages["read"]:
            return ""
        return "Naukri listed jobs, but the page could not be read." if pages["unreadable"] else ""
    return "" if re.search(r"^(JOB|REVIEW) ", out, re.M) else "The Naukri search ended without a result."


def discover_naukri(profile: dict, c: dict, budget: int) -> int:
    if hold := naukri_search_hold():
        log(hold)
        return 0
    _NETWORK_ISSUES.pop("naukri_search", None)
    wanted = profile_settings.title_filter(profile)
    queries = [[kw, loc or preferred_country(profile).lower()] for kw, loc in search_pairs(profile, c, "naukri_pairs")]
    resume_txt = ""
    raw_yrs = (profile.get("applicant") or {}).get("experience_years")
    if raw_yrs is None or str(raw_yrs).strip().lower() in composer.EMPTY_YEARS:
        rpath = (profile.get("applicant") or {}).get("resume_path")
        if rpath:
            try:
                if Path(rpath).is_file():
                    resume_txt = composer.resume_text(rpath)
            except Exception:  # noqa: BLE001
                resume_txt = ""
    owner_yrs = composer.candidate_experience_years(profile, resume_txt)
    if owner_yrs is None:
        nums = re.findall(r"\d+", str(raw_yrs or "0"))
        exp_int = int(nums[0]) if nums else 0
    else:
        exp_int = int(owner_yrs)
    params = {"queries": queries, "per_query": c["per_query"], "max_total": budget,
              "include": wanted["include"], "exclude": wanted["exclude"], "age": int(c["job_age_days"]),
              "experience": exp_int}
    import browser_runtime
    try:
        env = {"PATH": os.environ.get("PATH") or "/usr/bin:/bin", "HOME": str(Path.home()),
               "PLAYWRIGHT_BROWSERS_PATH": browser_runtime.subprocess_browsers_path(core.ROOT)}
        if os.environ.get("DISPLAY"):
            env["DISPLAY"] = os.environ["DISPLAY"]
        r = subprocess.run([core.PY, str(core.ROOT / "hub" / "naukri_discover.py"), "-"], input=json.dumps(params),
                           capture_output=True, text=True, timeout=1500, env=env)
    except subprocess.TimeoutExpired as exc:
        partial = exc.stdout if exc.stdout is not None else exc.output
        if isinstance(partial, bytes):
            partial = partial.decode("utf-8", errors="replace")
        new, blocked = _record_naukri_output(partial or "", profile, budget)  # a timeout alone never pauses
        reason = blocked or "Naukri discovery timed out; stopped without retrying"
        if not blocked:
            block_platform("naukri_search", 6, reason)
        log(reason)
        return new
    new, blocked = _record_naukri_output(r.stdout, profile, budget)
    issue = "" if blocked else _naukri_search_issue(r)
    if issue:
        _NETWORK_ISSUES["naukri_search"] = issue
        services.down("naukri_search", issue, profile, after=2)
    elif not blocked:
        services.up("naukri_search")
    log(f"naukri: {new} new jobs" + (f" ({r.stderr.strip().splitlines()[-1][:100]})" if r.stderr.strip() else ""))
    return new


def discover_jobspy(profile: dict, c: dict, budget: int) -> int:
    """No-login boards via JobSpy (LinkedIn guest API, Naukri, Indeed). Optional: autopilot.use_jobspy: true."""
    import jobspy_tool
    sites = c.get("jobspy_sites") or ["linkedin", "naukri", "indeed"]
    if "naukri" in sites and naukri_search_hold():
        sites = [site for site in sites if site != "naukri"]
        if not sites:
            return 0
    new = 0
    for kw, loc in search_pairs(profile, c, "jobspy_pairs"):
        if new >= budget or stopped():
            break
        r = jobspy_tool.multi_board_search({"query": kw, **({"location": loc} if loc else {}), "sites": sites, "save": True,
                                            "limit": c["per_query"], "hours_old": 24 * int(c["job_age_days"]),
                                            "fetch_description": True})
        if r.get("error"):
            log(f"jobspy {kw}/{loc}: {r['error'][:120]}")
            continue
        new += r.get("saved_to_hub", 0)
    log(f"jobspy: {new} new jobs")
    return new


# ---------------------------------------------------------------- scoring
def _parse_bound(val) -> int | float | None:
    if val is None or val == "":
        return None
    if isinstance(val, bool):
        return None
    try:
        n = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(n) or n < 0:
        return None
    return composer._norm_years(min(30.0, n))


def _legacy_max_years(profile: dict, c: dict) -> int:
    nums = re.findall(r"\d+", str((profile.get("search") or {}).get("experience_years_filter", "0-2")))
    return (int(nums[-1]) if nums else 2) + int(c.get("max_years_tolerance", 1))


def experience_bounds(profile: dict, c: dict | None = None, resume_text: str = "") -> tuple[int | float | None, int | float | None]:
    """Return (min_job_years, max_job_years) for matching.

    - Neither search.min_job_years nor search.max_job_years present: keep legacy filter + tolerance.
    - Present and both None/empty (Auto mode): (None, owner_years + 2) if known, else legacy max.
    - Numeric values picked by the user: exact bounds, with no extra tolerance.
    """
    eff_c = cfg(profile) if c is None else c
    search = profile.get("search") or {}
    has_min = "min_job_years" in search
    has_max = "max_job_years" in search
    if not has_min and not has_max:
        return None, _legacy_max_years(profile, eff_c)
    min_b = _parse_bound(search.get("min_job_years")) if has_min else None
    max_b = _parse_bound(search.get("max_job_years")) if has_max else None
    if min_b is None and max_b is None:
        owner = composer.candidate_experience_years(profile, resume_text)
        if owner is not None:
            return None, composer._norm_years(float(owner) + 2.0)
        return None, _legacy_max_years(profile, eff_c)
    return min_b, max_b


def max_years(profile: dict, c: dict, resume_text: str = "") -> int | float:
    _, max_b = experience_bounds(profile, c, resume_text)
    return 30 if max_b is None else max_b


def experience_skip_reason(profile: dict, c: dict | None, parsed_exp: dict, resume_text: str = "") -> str:
    """Return plain skip reason if job experience falls outside the user's bounds, else ''."""
    req_min = (parsed_exp or {}).get("min_years")
    req_max = (parsed_exp or {}).get("max_years")
    if req_min is not None and req_min > 15:
        # Treat > 15 as parser artifact -> score normally
        req_min = None
    if req_min is None and req_max is None:
        return ""
    min_b, max_b = experience_bounds(profile, c, resume_text)
    if max_b is not None and req_min is not None and req_min > max_b:
        return f"needs {composer._fmt_years(req_min)}+ years"
    if min_b is not None and req_max is not None and req_max < min_b:
        label = (parsed_exp or {}).get("label") or (parsed_exp or {}).get("experience_label") or f"up to {composer._fmt_years(req_max)} years"
        return f"asks {label} (below {composer._fmt_years(min_b)} years)"
    return ""


def _search_locations(profile: dict) -> set:
    return {str(l).strip().lower() for l in (profile.get("search") or {}).get("locations") or [] if str(l).strip()}


def _is_open_search(want: set) -> bool:
    """No location chosen, or Global / Worldwide / Anywhere chosen: every location is allowed."""
    return not want or bool(want & {"global", "worldwide", "anywhere", "all", "all cities"})


_REMOTE_TERM = r"(?:remote|wfh|work[- ]+from[- ]+home)"
_REMOTE_RX = re.compile(rf"\b{_REMOTE_TERM}\b", re.IGNORECASE)
_REMOTE_TERMS = rf"{_REMOTE_TERM}(?:(?:\s*/\s*|\s+(?:or|nor)\s+){_REMOTE_TERM})?"
_NOT_REMOTE_RX = re.compile(
    rf"\b(?:not|non|no|without)[- ]+(?:a[- ]+)?{_REMOTE_TERMS}\b"
    rf"|\b{_REMOTE_TERMS}[- :]+(?:(?:is[- ]+)?not|unavailable|no)\b", re.IGNORECASE)


# Regions that include India: a remote job open to them is open to the owner (B46 review H2).
_HOME_REGIONS = {"india": r"apac|asia(?:[- ]pacific)?|south asia|asia/pacific"}
_OPEN_WORDS_RX = re.compile(r"\b(?:global|worldwide|anywhere)\b", re.I)


def _home_country(profile: dict) -> str:
    applicant = profile.get("applicant")
    ap_loc = applicant.get("location") if isinstance(applicant, dict) else None
    home = ap_loc.get("country") if isinstance(ap_loc, dict) else ""
    return str(home or "").strip().lower()


def names_home_place(profile: dict, location: str) -> bool:
    """True when a location names the owner's country, a city in it or one they listed (with its other name),
    a region that includes the home country (APAC for India), or says worldwide / anywhere / global."""
    import careerops
    import form_qa
    loc = (location or "").strip().lower()
    if not loc:
        return False
    home = _home_country(profile)
    if _OPEN_WORDS_RX.search(loc):
        return True
    if home and re.search(rf"\b{re.escape(home)}\b", loc):
        return True
    if home in _HOME_REGIONS and re.search(rf"\b(?:{_HOME_REGIONS[home]})\b", loc):
        return True
    places = set()
    for pref in (profile.get("search") or {}).get("locations") or []:
        p = str(pref).strip().lower()
        if p and p != "remote":
            places |= {p, careerops.CITY_ALIASES.get(p, p)}
    places |= {c for c, country in form_qa._CITY_COUNTRY.items() if country == home}
    return any(re.search(rf"(?<![a-z0-9]){re.escape(p)}(?![a-z0-9])", loc) for p in places)


# Indian states of the cities the owner can pick: a state-only posting ("KA, India") is in that state's cities.
_STATE_CITIES = {
    ("ka", "karnataka"): {"bangalore", "bengaluru", "mysore", "mysuru", "mangalore", "mangaluru"},
    ("ts", "tg", "telangana"): {"hyderabad", "secunderabad", "warangal"},
    ("mh", "maharashtra"): {"pune", "mumbai", "navi mumbai", "thane", "nagpur", "nashik"},
    ("tn", "tamil nadu"): {"chennai", "coimbatore", "madurai"},
    ("dl", "delhi", "nct of delhi"): {"delhi", "new delhi"},
    ("hr", "haryana"): {"gurgaon", "gurugram"},
    ("up", "uttar pradesh"): {"noida", "greater noida", "lucknow"},
    ("wb", "west bengal"): {"kolkata"},
    ("gj", "gujarat"): {"ahmedabad", "surat", "vadodara"},
    ("kl", "kerala"): {"kochi", "thiruvananthapuram", "trivandrum"},
    ("ap", "andhra pradesh"): {"visakhapatnam", "vijayawada"},
    ("rj", "rajasthan"): {"jaipur"},
}


def _state_only_match(want: set, text: str) -> bool:
    """True for a state-only location ("KA, India", "Karnataka") when a preferred city is in that state.
    A two-letter code only counts with "India" next to it; a location that names a city is left to the city rule."""
    parts = [" ".join(p.split()) for p in text.lower().replace("(", ",").replace(")", ",").split(",")]
    parts = [p for p in parts if p and p not in {"on-site", "onsite", "hybrid", "in office"}]
    has_india = "india" in parts
    rest = [p for p in parts if p != "india"]
    if len(rest) != 1:
        return False
    for names, cities in _STATE_CITIES.items():
        if rest[0] in names and (has_india or len(rest[0]) > 3):
            return bool(cities & want)
    return False


# Wording that makes a "remote" mention part of an office or hybrid job (B48 review H1).
_OFFICE_WORDING_RX = re.compile(
    r"\b(?:hybrid|on[- ]?site|in[- ]office|office[- ]based|not\s+fully\s+remote|partially\s+remote|partly\s+remote)\b",
    re.IGNORECASE)


def is_remote_location(text: str) -> bool:
    """A location text that offers a remote job: some ';' / '|' separated part says remote / WFH, not negated, and
    has no hybrid / on-site / office wording ("London (Hybrid); Remote - US" yes, "Hybrid / Remote" no)."""
    for part in re.split(r"[;|]", str(text or "")):
        if _OFFICE_WORDING_RX.search(part):
            continue
        if _REMOTE_RX.search(_NOT_REMOTE_RX.sub(" ", part)):
            return True
    return False


def state_only_preferred(profile: dict, location: str) -> bool:
    """A state-only location ("KA, India") of a city the owner prefers."""
    return _state_only_match(_search_locations(profile), str(location or ""))


def _same_place(want: set, text: str) -> bool:
    """A preferred "City[, Region], Country" also covers that city written shorter, with a district or with the country
    in another spelling or as its code, and the bare country. Another city, region or country is not covered."""
    import careerops
    from question_meaning import _STATE_CODES, _iso
    segments = [s.strip() for s in re.sub(r"\([^()]*\)", " ", text.lower()).split(",") if s.strip()]
    for wanted in want:
        parts = [s.strip() for s in wanted.split(",") if s.strip()]
        if len(parts) < 2:
            continue
        city, last = parts[0], parts[-1]
        # "Austin, TX": two letters of a state name no country.
        iso = "" if len(parts) == 2 and last.upper() in _STATE_CODES else _iso(last)

        def is_country(s):
            return s == last or bool(iso) and (s.upper() == iso or len(s) > 2 and _iso(s) == iso)
        if iso and len(segments) == 1 and len(segments[0]) > 2 and _iso(segments[0]) == iso:
            return True
        names = {city, careerops.CITY_ALIASES.get(city, city)}
        for i, segment in enumerate(segments):
            after = segments[i + 1:]
            if segment in names and (not after or is_country(after[-1]) or all(a in names or a in parts[:-1] for a in after)):
                return True
    return False


def location_mismatch(profile: dict, job: dict) -> str:
    """Skip reason when a job is outside the owner's search.locations, else "".
    Empty list or Global / Worldwide / Anywhere: everything passes. A remote job passes from any country (owner, B48).
    A hybrid / on-site job must match a listed city or country, or a state-only location of a listed city;
    an unknown location passes."""
    want = _search_locations(profile)
    if _is_open_search(want):
        return ""
    text = " ".join([str(job.get("location") or "")] + [str(c) for c in job.get("cities") or []]).strip()
    mode = str(job.get("work_mode") or "").strip().lower()
    remote = mode == "remote" or (
        mode not in {"hybrid", "onsite", "on-site", "in-office", "in office"} and is_remote_location(text))
    # Owner (B48): a remote job can be applied to from any country, whatever places the profile lists.
    if remote:
        return ""
    if not text or _OPEN_WORDS_RX.search(text):
        return ""
    if _state_only_match(want, text) or _same_place(want, text):
        return ""
    import careerops
    import form_qa
    from career_apply_decide import fold
    low = text.lower()
    job_country = form_qa.location_country_key(text)
    known_job_countries = form_qa._extract_countries(text, profile=True)
    # "Delhi, NY" / "London, ON": a trailing US/CA state or province code conflicts with non-US/CA city homonyms.
    comma_parts = [p.strip().lower() for p in text.split(",") if p.strip()]
    us_ca_region = len(comma_parts) >= 2 and bool(re.fullmatch(
        r"al|ak|az|ar|ca|co|ct|de|fl|ga|hi|id|il|ia|ks|ky|la|me|md|ma|mi|mn|ms|mo|mt|ne|nv|nh|nj|nm|ny|nc|nd|oh|ok|or|"
        r"pa|ri|sc|sd|tn|tx|ut|vt|va|wa|wv|wi|wy|dc|on|bc|qc|ab|mb|sk|ns|nb|pe|nl", comma_parts[-1]))
    bare_country_aliases = {"us", "u s", "usa", "u s a", "uk", "u k", "uae", "u a e", "eu"}
    for w in want - {"remote"}:
        for name in {w, careerops.CITY_ALIASES.get(w, w)}:
            if len(name) <= 2:
                continue  # avoid prose false positives like "in" or "us"; country match below handles ISO codes
            expected_country = form_qa._CITY_COUNTRY.get(name)
            if expected_country and (
                (known_job_countries and expected_country not in known_job_countries)
                or (us_ca_region and expected_country not in {"united states", "canada"})
            ):
                continue
            if re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", low):
                return ""
        if "," in w or "/" in w:
            continue
        w_found = form_qa._extract_countries(w, profile=True)
        w_fold = fold(w)
        if w_found and (w_fold in w_found or w_fold in form_qa._EXTRA_COUNTRY_ALIASES or w_fold in bare_country_aliases) \
                and form_qa.location_country_key(w) == job_country:
            return ""
    return "location outside search preferences"


EXP_PENALTY_PER_YEAR = 8.0
EXP_PENALTY_MAX = 25.0


def experience_penalty(req_years, owner_years) -> float:
    """Score deduction when a job asks for more years than the owner has (capped at 25)."""
    if req_years is None or owner_years is None:
        return 0.0
    extra = float(req_years) - float(owner_years)
    if extra <= 0:
        return 0.0
    return min(EXP_PENALTY_MAX, round(extra * EXP_PENALTY_PER_YEAR, 1))


def score_job(profile: dict, c: dict, rp: dict, job: dict) -> tuple:
    """-> (score 0-100, matched skills, reason). reason is set when the job is rejected."""
    title, jd = job["title"], job.get("description") or ""
    if not title_ok(profile, title):
        return 0, [], "title filter"
    if any(b.lower() in (job.get("company") or "").lower() for b in c["company_blocklist"]):
        return 0, [], "company blocklist"
    geo_reason = location_mismatch(profile, job)
    if geo_reason:
        return 0, [], geo_reason
    parsed = composer.parse_jd(title, job.get("company", ""), jd, profile)
    resume_txt = (rp or {}).get("text") or ""
    exp_reason = experience_skip_reason(profile, c, parsed, resume_txt)
    if exp_reason:
        return 0, [], exp_reason
    req_years = parsed.get("min_years")
    if req_years is not None and req_years > 15:
        req_years = None
    owner_years = composer.candidate_experience_years(profile, resume_txt)
    jd_skills = parsed["skills"] or composer.skills_in(title, profile)
    matched = [k for k in jd_skills if k in rp["skills"]]
    total = sum(composer.SKILL_WEIGHT.get(k, 1) for k in jd_skills) or 1
    overlap = sum(composer.SKILL_WEIGHT.get(k, 1) for k in matched) / total
    kws = [k for k in profile["search"].get("keywords") or [] if k]
    score = 60 * overlap + (20 if any(k.lower() in title.lower() for k in kws) else 12)
    if any(l.lower() in (job.get("location") or "").lower() for l in profile_settings.section(profile, "search")["locations"]):
        score += 10
    if len(jd) > 200:
        score += 10
    score = max(0.0, score - experience_penalty(req_years, owner_years))
    if len(matched) < 2:
        return min(score, 30), matched, "weak skill overlap"
    return round(score, 1), matched, ""


_EXP_SKIP_REASON_RX = re.compile(
    r"^(?:needs \d+(?:\.\d+)?\+ years|asks .+ \(below \d+(?:\.\d+)? years\))$",
    re.I,
)


def is_experience_skip_reason(reason: str) -> bool:
    """True only for automatic experience-range skip reasons (never owner skips or other filters)."""
    return bool(_EXP_SKIP_REASON_RX.fullmatch((reason or "").strip()))


def _safe_resume_profile(profile: dict) -> dict:
    try:
        rpath = (profile.get("applicant") or {}).get("resume_path")
        if rpath and Path(rpath).is_file():
            return composer.resume_profile(profile)
    except Exception:  # noqa: BLE001 - missing/unreadable resume must not block rechecking
        pass
    try:
        return composer.resume_profile(profile)
    except Exception:  # noqa: BLE001
        return {"text": "", "skills": set(), "bullets": []}


def _active_postings(db) -> PostingIndex:
    return PostingIndex(dict(row) for row in db.execute(
        "SELECT id,source,ext_id,url,company,title FROM jobs WHERE status IN "
        "('scored','emailed','applied','queued','form_submitted','form_unconfirmed')"
    ))


def recheck_experience(profile: dict, c: dict | None = None) -> dict:
    """Re-evaluate only Ready jobs and automatic experience skips, without sending alerts."""
    import selected_apply

    eff_c = cfg(profile) if c is None else c
    rp = _safe_resume_profile(profile)
    resume_txt = rp.get("text") or ""
    counts = {"restored": 0, "skipped": 0, "updated": 0}
    review = selected_apply.REVIEW_STATES
    # Use the same condition for both directions and repeat it on the actual
    # write. Scoring runs outside the write transaction and may take seconds.
    eligible = (
        "NOT EXISTS (SELECT 1 FROM application_tasks t WHERE t.job_id=jobs.id "
        "AND t.state IN ('applied','already_applied','emailed','submitted','form_submitted',"
        "'form_unconfirmed','queued','running')) AND NOT EXISTS ("
        "SELECT 1 FROM application_tasks t WHERE t.id=(SELECT MAX(id) FROM application_tasks WHERE job_id=jobs.id) "
        f"AND t.state IN ({','.join('?' for _ in review)}))"
    )
    with core.db() as db:
        jobs = [dict(row) for row in db.execute(
            "SELECT * FROM jobs WHERE (status='scored' OR (status='skip' AND "
            "(reason LIKE 'needs %+ years' OR reason LIKE 'asks % (below % years)'))) AND "
            + eligible + " ORDER BY id", review)]

    changes = []
    restores = []
    for job in jobs:
        if job["status"] == "skip":
            if not is_experience_skip_reason(job["reason"] or ""):
                continue
            score, matched, reason = score_job(profile, eff_c, rp, job)
            if not reason and score >= eff_c["min_score"]:
                restores.append((job, score, json.dumps(matched)))
            elif reason != job["reason"] and is_experience_skip_reason(reason):
                changes.append((job, "skip", 0, "[]", reason, None))
            continue
        parsed = composer.parse_jd(job["title"], job.get("company", ""), job.get("description") or "", profile)
        reason = experience_skip_reason(profile, eff_c, parsed, resume_txt)
        if reason:
            changes.append((job, "skip", 0, "[]", reason, "skipped"))
            continue
        score, matched, reason = score_job(profile, eff_c, rp, job)
        if not reason and score != job.get("score"):
            changes.append((job, "scored", score, json.dumps(matched), job["reason"], "updated"))

    if not changes and not restores:
        return counts
    with core.db() as db:
        def update(job, status, score, matched, reason):
            return db.execute(
                "UPDATE jobs SET status=?, score=?, matched=?, reason=?, updated_at=? "
                "WHERE id=? AND status=? AND reason IS ? AND updated_at IS ? AND " + eligible,
                (status, score, matched, reason, core.now_iso(), job["id"], job["status"],
                 job["reason"], job["updated_at"], *review)).rowcount

        # Rebuild the index after removals, in the same transaction as restores.
        # Do not run the global discovery queue as a side effect of saving a profile.
        if not db.in_transaction:
            db.execute("BEGIN IMMEDIATE")
        for job, status, score, matched, reason, counter in changes:
            if update(job, status, score, matched, reason) and counter:
                counts[counter] += 1
        if restores:
            seen = _active_postings(db)
            for job, score, matched in restores:
                previous = seen.find(job)
                if previous is not None:
                    update(job, "skip", 0, "[]", f"duplicate of job #{previous['id']}")
                elif update(job, "scored", score, matched, ""):
                    counts["restored"] += 1
                    seen.add(job)
    return counts


def restore_remote_country_skips() -> int:
    """Jobs the removed B46 rule ("Only for people in ..." / "Not open to people in ...") skipped come back once,
    all as new, so score_new checks location and duplicates again before any can reach Ready (a hybrid or
    on-site job abroad stays skipped). Every other skip, the owner's own included, is left alone."""
    where = "status='skip' AND (reason LIKE 'Only for people in %' OR reason LIKE 'Not open to people in %')"
    with core.db() as db:
        return db.execute(f"UPDATE jobs SET status='new', reason='' WHERE {where}").rowcount


def score_new(profile: dict, c: dict) -> dict:
    restore_remote_country_skips()
    rp = composer.resume_profile(profile)
    out = {"scored": 0, "skipped": 0}
    with core.db() as db:
        rows = [dict(r) for r in db.execute("SELECT * FROM jobs WHERE status='new'")]
        # Only reconsider automatic geographic exclusions. Never revive owner
        # skips, closed listings or duplicate holds when preferences change.
        excluded = db.execute(
            "SELECT * FROM jobs WHERE status='skip' AND "
            "(reason='location outside search preferences' OR reason LIKE 'remote restricted %')")
        rows.extend(job for row in excluded if not location_mismatch(profile, job := dict(row)))
        weak = [dict(r) for r in db.execute("SELECT * FROM jobs WHERE status='skip' AND reason='weak skill overlap'")]
        seen = _active_postings(db)

    # Skipped before he had said all his skills: back only when it passes now, so the others are not rewritten each run.
    for job in weak:
        sc, _, reason = score_job(profile, c, rp, job)
        if not reason and sc >= c["min_score"]:
            rows.append(job)

    for j in rows:
        previous = seen.find(j)
        if previous is not None:
            prev_id = previous["id"]
            set_job(j["id"], status="skip", score=0.0, matched="[]", reason=f"duplicate of job #{prev_id}")
            out["skipped"] += 1
            continue

        sc, matched, reason = score_job(profile, c, rp, j)
        if reason or sc < c["min_score"]:
            set_job(j["id"], status="skip", score=sc, matched=json.dumps(matched), reason=reason or f"score {sc} < {c['min_score']}")
            out["skipped"] += 1
        else:
            set_job(j["id"], status="scored", score=sc, matched=json.dumps(matched), reason="")
            out["scored"] += 1
            seen.add(j)
            if sc >= float(c.get("alert_score") or 101):
                high_match_alert(profile, j, sc, matched)
    return out


def high_match_alert(profile: dict, j: dict, sc: float, matched: list) -> bool:
    """One push per job (Telegram / ntfy) for a very strong match, if user enabled job match alerts."""
    n = (profile.get("notifications") or {})
    if n.get("alert_job_matches") is False:
        return False
    k = f"alerted:{j['id']}"
    if core.kv_get(k):
        return False
    core.kv_set(k, core.now_iso())
    try:
        import notify
        return bool(notify.push(profile, f"Strong match {int(sc)}%: {j.get('title')} @ {j.get('company')}",
                                f"{j.get('location') or ''} | Skills: {', '.join(matched[:4])}. Auto-apply will process this role.",
                                j.get("apply_url") or j.get("url") or "", answer_action=False,
                                kind="job_match", job_id=j.get("id") or ""))
    except Exception:  # noqa: BLE001
        return False


# ---------------------------------------------------------------- ranked platform apply + restriction detection
def apply_platform(profile: dict, c: dict, platform: str, dry: bool, *, queue=None) -> dict:
    blocked = platform_blocked(platform)
    if blocked and not dry and _signed_in_again(platform, profile, blocked):
        blocked = ""
    if blocked and platform != "naukri":
        return {"platform": platform, "skipped": f"cooldown: {blocked}"}
    import session_check
    # The selected worker checks the Naukri session only for jobs using the board.
    # Public employer links require no board login and keep working during a cooldown.
    if platform != "naukri":
        with core.profile_lock(core.ROOT / ".profiles" / platform):
            gate_ok = session_check.gate(platform, profile)  # expired / missing sign-in: asked once
        if not gate_ok:
            if not dry:
                session_check.work_waits(platform)  # continued right after the owner signs in again
            return {"platform": platform, "skipped": "login expired"}
    import selected_apply
    with core.db() as db:
        candidates = [dict(row) for row in db.execute("SELECT * FROM jobs WHERE status='scored' ORDER BY score DESC,id DESC")]
    if queue is not None and platform == "linkedin":
        candidates = _queue_order(candidates, queue)
    ids = []
    held = []
    limit = core.run_limit(c["apply_limits"].get(platform))
    with core.db() as db:
        for job in candidates:
            if len(ids) >= limit:
                break
            try:
                chosen = selected_apply.route(job)
            except ValueError:
                continue
            if chosen["application_method"] != platform:
                continue
            if platform == "linkedin":
                # R-10: Easy Apply slots go to Easy Apply jobs. Skip jobs already seen sending applicants to an
                # employer site, and jobs whose apply link is an employer site route() did not send to LinkedIn.
                from urllib.parse import urlsplit
                employer = selected_apply._web_url(job.get("apply_url"))
                host = (urlsplit(employer).hostname or "").lower().rstrip(".")
                if job.get("apply_type") == "external" or (
                        employer and host != "linkedin.com" and not host.endswith(".linkedin.com")):
                    continue
            reason, extra = selected_apply.job_ineligible_reason(db, job, chosen, c, dry, profile=profile)
            if reason:
                hold_msg = (reason if extra.get("reason_code") == "location_mismatch" else
                            selected_apply.hold_reason(db, platform, chosen["target_url"], dry, profile=profile, job=job))
                if hold_msg:
                    held.append({
                        "job_id": job["id"],
                        "title": job.get("title") or "",
                        "company": job.get("company") or "",
                        "platform": platform,
                        "reason": hold_msg,
                    })
                continue
            ids.append(job["id"])
    if not ids:
        out = {"platform": platform, "skipped": f"cooldown: {blocked}" if blocked else "No ranked postings are ready for this platform."}
        if held:
            out["held_jobs"] = held
        return out
    # No limit on the number of jobs, but a time budget: small batches, so the other platforms and phases get their
    # turn and jobs that were not started simply stay ready for the next run.
    budget = max(0.0, float(c.get("platform_apply_minutes") or DEFAULTS["platform_apply_minutes"])) * 60
    began = time.monotonic()
    delay = max(0.0, min(300.0, float((profile.get("limits") or {}).get("delay_between_jobs_sec") or 0)))
    # After a recent run in which the site did not open, one job tests it first: each posting that does not open is
    # handed to the owner, so a dead connection must not use up a whole batch in every run.
    issue_key = f"platform_unreachable:{platform}"
    size = 1 if time.time() - float(core.kv_get(issue_key) or 0) < _REPEAT_SEC else APPLY_BATCH
    out, outcomes, refused, done = {}, [], {}, 0
    while done < len(ids):
        if done and (stopped() or (platform_blocked(platform) and not blocked) or time.monotonic() - began >= budget):
            break
        if outcomes and delay:
            time.sleep(delay)  # the same wait between jobs as inside one application run
        batch = ids[done:done + size]
        done += len(batch)
        part = _apply_batch(profile, c, platform, dry, batch, queue=queue)
        if "run_id" not in part:  # nothing of this batch could start
            refused = part
            if part.get("notice") or stopped():
                break
            continue
        outcomes += part.get("application_outcomes") or []
        out = {**out, **part, "application_outcomes": outcomes, "jobs": out.get("jobs", 0) + part.get("jobs", 0),
               "restriction": part.get("restriction") or out.get("restriction", "")}
        if part.get("state") == "cancelled" or part.get("state") == "needs_review" and "restriction" not in part:
            break  # stopped by the owner (STOP, or this run was cancelled), or the batch did not end in time
        unreachable = _unreachable(part)
        if not dry and (unreachable or part.get("application_outcomes")):
            core.kv_set(issue_key, time.time() if unreachable else 0)
        if part.get("restriction") or part.get("notice") or unreachable:
            break
        size = APPLY_BATCH
    if not out:
        out = refused
    elif refused.get("notice") and not out.get("notice"):
        out["notice"] = refused["notice"]
    if done < len(ids):
        out["left_for_next_run"] = len(ids) - done
        log(f"{platform}: {len(ids) - done} ready jobs left for the next run")
    if held:
        out["held_jobs"] = held
    return out


def _unreachable(part: dict) -> bool:
    """The site did not open for this batch: no pause, but do not try more of its pages in this run."""
    import naukri_routes
    return any(o.get("reason") == naukri_routes.NETWORK_FAILURE
               or o.get("reason_code") in ("navigation_stalled", "navigation_failed")
               for o in part.get("application_outcomes") or [])


def _apply_batch(profile: dict, c: dict, platform: str, dry: bool, ids: list, *, queue=None) -> dict:
    """One application run for `ids`, waited for. The result has a run_id only when the run was started."""
    import selected_apply
    naukri_preview = platform == "naukri" and dry
    r = selected_apply.enqueue(profile, ids, dry)
    selected_apply.chosen_by_app(r)
    if "error" in r:
        out = {"platform": platform, "error": r["error"]}
        if r.get("notice"):
            out["notice"] = r["notice"]
        return out
    if queue is not None:
        # Only count accepted routes. Rejected jobs cannot be reported as retried.
        _record_queue_attempts(queue, [route["job_id"] for route in r.get("routes", [])])
    deadline = time.time() + 40 * 60
    st = {}
    while time.time() < deadline:
        if stopped():
            core.cancel_run(r["run_id"])
            selected_apply.reconcile(r["run_id"])
            return {"platform": platform, "state": "cancelled", "run_id": r["run_id"]}
        st = core.run_status(r["run_id"], 400)
        if not st.get("running") and not st.get("queued"):  # a queued bot run starts when a slot frees up
            break
        time.sleep(10)
    else:
        core.cancel_run(r["run_id"])
        selected_apply.reconcile(r["run_id"])
        return {"platform": platform, "state": "needs_review", "run_id": r["run_id"], "error": "Application run timed out; review its recorded results before retrying."}
    outcomes = st.get("application_outcomes") or []
    if not outcomes:
        # A run that died before its task results were flushed must not look like a silent empty run.
        outcomes = core.application_outcomes(r["run_id"])
    hit = next((str(item.get("reason") or item.get("status")) for item in outcomes
                if (item.get("application_method") or platform) == platform and not item.get("fallback_from")
                and (item.get("status") in ("captcha", "login", "restricted")
                     or item.get("reason_code") in ("human_verification", "rate_limited", "access_denied"))), "")
    if hit and not naukri_preview and not platform_blocked(platform):
        block_platform(platform, c["platform_cooldown_hours"], hit)
    out = {"platform": platform, "state": st.get("state"), "restriction": hit, "run_id": r["run_id"],
           "application_outcomes": outcomes, "jobs": r.get("jobs", 0)}
    if not dry:
        notice = (st.get("outcome_summary") or {}).get("notice") or ""
        if not notice and (
            any(o.get("reason") == "The daily application cap has been reached." for o in outcomes)
            or any(s.get("reason") == "The daily application limit has been reached." for s in r.get("skipped") or ())
        ):
            notice = core.notify_daily_cap_if_reached(profile)
        if notice:
            out["notice"] = notice
    return out


# ---------------------------------------------------------------- company career-page application forms
def form_phase(profile: dict, c: dict, dry: bool, job_ids: list | None = None, *, queue=None) -> dict:
    """Fill (and, when live actions are allowed, submit) the application form of good jobs on company career pages.
    Runs as its own process so a browser crash cannot take the autopilot down. Jobs whose form cannot be completed
    safely stay `scored` and are handled by the email phase."""
    if not c.get("career_apply", True):
        return {"skipped": "autopilot.career_apply is false"}
    import career_apply
    jobs, why = career_apply.eligible(profile, job_ids or None, None, dry)
    limit = len(jobs)
    if queue is not None and jobs:
        jobs = _queue_order(jobs, queue)
        if not jobs:
            why = "No additional employer forms are ready."
    if not jobs:
        out = {"skipped": why}
        if not dry and why == "daily application cap reached":
            notice = core.notify_daily_cap_if_reached(profile)
            if notice:
                out["notice"] = notice
        return out
    rid = os.environ.get("JOBHUB_RUN_ID", "")
    params = {"dry": dry, "limit": limit, "job_ids": [j["id"] for j in jobs] if job_ids else None}
    if queue is not None and not job_ids:
        # Recheck the normal score/company/attempt limits in the worker. These are not owner-selected IDs.
        params["auto_job_ids"] = [j["id"] for j in jobs]
    try:
        r = subprocess.run([core.PY, str(core.ROOT / "hub" / "career_apply.py"), json.dumps(params)],
                           capture_output=True, text=True, timeout=FORM_TIMEOUT_SEC, cwd=str(core.ROOT))
    except subprocess.TimeoutExpired:
        r = None
    finally:
        if rid:  # the career worker has exited; its unfinished tasks of this run have no live process
            import selected_apply
            selected_apply.reconcile(rid, statuses={rid: {"running": False}})
    if r is None:
        return {"error": "career form run timed out"}
    out = r.stdout
    i = out.rfind("SUMMARY ")
    try:
        summary = json.loads(out[i + 8:]) if i >= 0 else {"error": f"no summary (exit {r.returncode}): {(r.stderr or out)[-200:]}"}
        if queue is not None:
            _record_queue_attempts(queue, [item["job_id"] for item in summary.get("results", []) if item.get("job_id")])
        return summary
    except json.JSONDecodeError:
        return {"error": f"unreadable summary (exit {r.returncode})"}


# ---------------------------------------------------------------- bounce / unsubscribe handling
UNSUB_RX = re.compile(r"\b(unsubscribe|remove me|do not contact|don'?t contact|stop (?:emailing|sending)|not interested)\b", re.I)


def classify_inbound(from_addr: str, subject: str, body: str, sent_to: set) -> tuple:
    """-> (action, address). action: bounce | unsubscribe | ''"""
    if re.search(r"mailer-daemon|postmaster", from_addr, re.I) or re.search(r"delivery status|undeliverable|returned mail|failure notice", subject, re.I):
        for e in contacts.extract_emails(body):
            if e in sent_to:
                return "bounce", e
        return "", ""
    f = (contacts.extract_emails(from_addr) or [""])[0]
    if f and f in sent_to and UNSUB_RX.search(body[:600]):
        return "unsubscribe", f
    return "", ""


def read_opt_outs(profile: dict) -> dict:
    """Read Gmail (needs IMAP enabled + the app password): suppress every address we wrote to that bounced or asked us to
    stop. Read-only in the mailbox."""
    if not mail_reader.linked(profile)[0]:
        return {"skipped": "no gmail app password"}
    with core.db() as c:
        sent_to = {r[0].lower() for r in c.execute(f"SELECT to_email FROM emails_sent WHERE result IN {durable.MAYBE_SENT}")}
    res = {"bounces": 0, "unsubscribes": 0}

    def handle(em) -> None:
        body = ""
        for part in em.walk():
            if part.get_content_type() == "text/plain":
                body += mail_reader.payload(part)
            elif part.get_content_type() == "message/delivery-status":
                body += str(part.get_payload())
        act, addr = classify_inbound(mail_reader.text(em.get("From")), mail_reader.text(em.get("Subject")), body, sent_to)
        if act == "bounce":
            contacts.suppress(addr, "bounced")
            res["bounces"] += 1
        elif act == "unsubscribe":
            contacts.suppress(addr, "unsubscribe reply")
            contacts.suppress(contacts.domain_of(addr), "unsubscribe reply")
            res["unsubscribes"] += 1
    try:
        if sent_to:
            started, complete = time.time(), True
            with mail_reader.session(profile) as m:
                for em in mail_reader.messages(m, "INBOX", mail_reader.position("optouts", 10)):
                    complete &= mail_reader.guarded(handle, em, "opt-outs")
            if complete:
                mail_reader.done("optouts", started)
    except Exception as e:  # noqa: BLE001 - IMAP disabled etc.; never block the run
        res["error"] = str(e)[:160] if isinstance(e, mail_reader.MailFault) else f"{type(e).__name__}: {str(e)[:100]}"
    return res


def process_inbox(profile: dict) -> dict:
    """Opt-outs and bounces first, then recruiter replies and invitations, also when no outreach mail was ever sent."""
    res = read_opt_outs(profile)
    if res.get("skipped") or res.get("error"):
        return res
    try:
        import email_scanner
        scan_res = email_scanner.scan_inbox(profile)
        res["recruiter_replies"] = scan_res.get("replies_found", 0)
        if scan_res.get("error"):
            res["error"] = scan_res["error"]
    except Exception as e:  # noqa: BLE001 - IMAP disabled etc.; never block the run
        res["error"] = str(e)[:160] if isinstance(e, mail_reader.MailFault) else f"{type(e).__name__}: {str(e)[:100]}"
    return res


def _window_hours(c: dict):
    w = c.get("send_window")
    if w in (None, "", "always", "any", [], False) or not isinstance(w, (list, tuple)) or len(w) != 2:
        return None
    lo, hi = int(w[0]) % 24, int(w[1])
    return None if (lo == 0 and hi >= 24) or lo == hi % 24 else (lo, hi % 24 if hi != 24 else 24)


def _window_days(c: dict):
    d = c.get("send_days")
    if not d:
        return None
    out = set()
    for x in d:
        s = str(x).strip().lower()[:3]
        out.add(int(s) % 7 if s.isdigit() else DAY_NAMES.index(s) if s in DAY_NAMES else -1)
    out.discard(-1)
    return out if out and len(out) < 7 else None


def in_send_window(c: dict, now: datetime | None = None) -> bool:
    """Default: always. Optional autopilot.send_window [start_hour, end_hour] (end exclusive, may wrap past midnight,
    e.g. [22, 6]) and autopilot.send_days (e.g. [mon, tue, wed, thu, fri] or 0-6, Monday = 0)."""
    now = now or datetime.now()
    hours, days = _window_hours(c), _window_days(c)
    if days is not None and now.weekday() not in days:
        return False
    if hours is None:
        return True
    lo, hi = hours
    return lo <= now.hour < hi if lo < hi else (now.hour >= lo or now.hour < hi)


def send_window_text(c: dict) -> str:
    hours, days = _window_hours(c), _window_days(c)
    h = "any time" if hours is None else f"{hours[0]:02d}:00-{hours[1]:02d}:00"
    d = "every day" if days is None else ",".join(DAY_NAMES[i] for i in sorted(days))
    return f"{h}, {d} (autopilot.send_window / send_days in the profile)"


def domain_recently_emailed(domain: str, days: int) -> bool:
    cutoff = (datetime.now() - timedelta(days=days)).isoformat()
    with core.db() as c:
        return c.execute(f"SELECT 1 FROM emails_sent WHERE domain=? AND result IN {durable.MAYBE_SENT} AND sent_at>=?", (domain, cutoff)).fetchone() is not None


def fresh_valid_contact(email: str, source: str = "", company: str = "") -> bool:
    """Allow a fresh, proven mailbox or an undecided employer-published address with MX.
    Stored provenance and company take precedence over the current lookup."""
    email = (email or "").strip().lower()
    if contacts.is_junk_email(email):
        return False
    domain = contacts.domain_of(email)

    def cached_decision() -> bool | None:
        """Return None when the cached evidence qualifies for an MX lookup."""
        with core.db() as db:
            if db.execute("SELECT 1 FROM suppression WHERE key IN (?,?)", (email, domain)).fetchone():
                return False
            contacts._invalidate_legacy_verification_cache(db)
            row = db.execute("SELECT result,checked_at FROM email_checks WHERE email=?", (email,)).fetchone()
            if not row or not row["checked_at"]:
                return False
            try:
                at = datetime.fromisoformat(row["checked_at"])
                now = datetime.now(at.tzinfo)
                if not now - timedelta(days=contacts.VERIFY_CACHE_DAYS) <= at <= now:
                    return False
            except (ValueError, TypeError):
                return False
            if row["result"] == "valid":
                return True
            if row["result"] not in contacts.UNDECIDED_CHECKS or contacts.is_personal(email):
                return False
            stored = db.execute("SELECT kind, note, company, domain FROM hr_contacts WHERE lower(email)=?",
                                (email,)).fetchone()
            kind, note, employer, stored_domain = tuple(stored) if stored else (source, "", company, "")
            if not contacts.is_published_contact(kind, note):
                return False
            employer = (employer or "").strip().lower()
            if contacts.company_owns_domain(employer, domain):
                return None
            if kind in ("hr_inbox", "hr_person") and contacts.is_same_or_subdomain(domain, stored_domain):
                return None
            cached = db.execute("SELECT domain FROM domains WHERE company=? AND source IN (?,?)",
                                (employer, *contacts.TRUSTED_DOMAIN_SOURCES)).fetchone()
            if cached and contacts.is_same_or_subdomain(domain, cached["domain"]):
                return None
            return False

    decision = cached_decision()
    if decision is not None:
        return decision
    has_mx = bool(contacts.mx_hosts(domain))
    # Suppression, verification and provenance may have changed while DNS was running.
    decision = cached_decision()
    return has_mx if decision is None else decision


def needs_contact_lookup(job: dict, restricted: bool) -> bool:
    return (restricted or job["apply_type"] in ("external", "login", "unknown")
            or bool(json.loads(job.get("jd_emails") or "[]")))


def pick_contact(profile: dict, c: dict, job: dict, restricted: bool, why: dict | None = None) -> dict:
    """Best recipient for a job or {} - provenance is limited to JD text, the company site, or a verified role inbox.
    When nothing qualifies, `why` gets {"reason": <comma-joined rejection reasons>, "candidates": n} (no addresses)."""
    why = {} if why is None else why
    hr = profile_settings.section(profile, "hr_outreach")
    minrank = core.CONF_RANK[hr["min_confidence"]]
    needs_lookup = restricted or job["apply_type"] in ("external", "login", "unknown")
    if not needs_contact_lookup(job, restricted):
        why.update(reason="no_lookup_for_route", candidates=0)
        return {}
    jd_text = job.get("description") or ""
    saved = [e for e in json.loads(job.get("jd_emails") or "[]") if e.lower() not in jd_text.lower()]
    contacts.last_lookup.clear()
    found = contacts.find_contacts(job["company"], "\n".join([jd_text, *saved]), contacts.site_hint(job),
                                   hr["gmail_user"], probe=needs_lookup)
    gap = contacts.lookup_gap()
    rejected = set()
    for ct in found:
        bad = set()  # every rule a candidate fails, so a low-confidence 'unknown' inbox also names the verification
        if core.CONF_RANK[ct["confidence"]] < minrank:
            bad.add("below_confidence")
        if contacts.is_personal(ct["email"]) and ct["source"] != "jd":
            bad.add("personal_mailbox")
        if ct.get("verify") != "valid" and not (ct.get("verify") in contacts.UNDECIDED_CHECKS
                                                and contacts.is_published_contact(ct.get("source", ""))):
            bad.add("verification_" + (ct.get("verify") or "unchecked"))
        if bad:
            rejected |= bad
            continue
        if ct.get("source") in ("site", "jd"):  # an address stored earlier as a guess is now seen published
            with core.db() as db:
                contacts.record_publication(db, ct["email"], job["company"], ct["source"], "published by the employer")
        if not fresh_valid_contact(ct["email"], ct.get("source", ""), job["company"]):
            rejected.add("employer_not_confirmed" if ct.get("verify") in contacts.UNDECIDED_CHECKS
                         and not contacts.is_suppressed(ct["email"]) else "verification_stale_or_suppressed")
            continue
        return ct
    why.update(reason=",".join(sorted(rejected)) or gap or "no_candidates", candidates=len(found), gap=gap)
    return {}


# ---- which jobs get a lookup slot
LOOKUP_RETRY_HOURS = (24, 72)   # after the first / every later fruitless lookup of the same employer
LOOKUP_TRANSIENT_HOURS = 3      # the search or the site did not answer: that says nothing about the employer
_TRANSIENT_GAPS = ("search_unavailable", "site_unreachable")


def _lookup_evidence(job: dict) -> str:
    """What this job itself adds to a lookup: its employer site and the addresses printed in it."""
    hosts = {contacts.employer_host(job.get(k) or "") for k in ("company_site", "apply_url")}
    return "|".join(sorted((hosts | {e.lower() for e in json.loads(job.get("jd_emails") or "[]")}) - {""}))


def _lookup_state(job: dict) -> tuple[str, dict]:
    key = contacts.company_key(job.get("company") or "")
    if not key:
        return "", {}
    state = core.kv_get("lookup_miss_company:" + key)
    return "lookup_miss_company:" + key, state if isinstance(state, dict) else {}


def lookup_cooling(job: dict) -> bool:
    """True while a repeat lookup would only repeat the last answer: this job, or another job of the same employer
    without new evidence, was looked up recently."""
    _, state = _lookup_state(job)
    now, wait = time.time(), float(state.get("hours") or LOOKUP_RETRY_HOURS[0]) * 3600
    evidence = _lookup_evidence(job)
    if (now - float(core.kv_get(f"lookup_miss:{job['id']}") or 0) < wait
            and core.kv_get(f"lookup_evidence:{job['id']}", evidence) == evidence):
        return True
    return now - float(state.get("at") or 0) < wait and (not evidence or evidence in (state.get("seen") or []))


def note_lookup_miss(job: dict, gap: str = "") -> None:
    now = time.time()
    core.kv_set(f"lookup_miss:{job['id']}", str(now))
    key, state = _lookup_state(job)
    evidence, seen = _lookup_evidence(job), list(state.get("seen") or [])
    core.kv_set(f"lookup_evidence:{job['id']}", evidence)
    if not key:
        return
    misses = int(state.get("misses") or 0) + 1
    hours = LOOKUP_TRANSIENT_HOURS if gap in _TRANSIENT_GAPS and misses <= 3 else \
        LOOKUP_RETRY_HOURS[0] if misses == 1 else LOOKUP_RETRY_HOURS[1]
    if evidence and evidence not in seen:
        seen, hours = [*seen, evidence][-20:], min(hours, LOOKUP_RETRY_HOURS[0])
    core.kv_set(key, {"at": now, "misses": misses, "hours": hours, "seen": seen})


def saved_contacts_by_company(profile: dict) -> dict:
    """Usable hr_contacts rows per employer, so HR discovery results serve matching jobs without a new lookup."""
    minrank, out = core.CONF_RANK[profile_settings.section(profile, "hr_outreach")["min_confidence"]], {}
    with core.db() as db:
        rows = db.execute("SELECT email, company, confidence, kind, note FROM hr_contacts WHERE COALESCE(company,'')<>''"
                          " AND email IS NOT NULL ORDER BY id DESC").fetchall()
    for r in rows:
        if (core.CONF_RANK.get(r["confidence"], -1) >= minrank and not contacts.is_personal(r["email"])
                and not contacts.is_junk_email(r["email"]) and contacts.is_published_contact(r["kind"], r["note"])
                and (key := contacts.company_key(r["company"]))):
            out.setdefault(key, []).append(dict(r))
    return out


def saved_company_contact(profile: dict, job: dict, saved: dict) -> dict:
    """A saved published contact of this employer. An address printed in the job itself always comes first: another
    one is used only after the job's own address was looked up and failed."""
    rows = saved.get(contacts.company_key(job.get("company") or ""), [])
    own = {e.lower() for e in json.loads(job.get("jd_emails") or "[]")}
    if own:
        rows = ([r for r in rows if r["email"].lower() in own]
                + [r for r in rows if r["email"].lower() not in own and lookup_cooling(job)])
    for r in rows[:2]:
        email = r["email"].lower()
        contacts.verify_email(email, profile["hr_outreach"].get("gmail_user", ""))  # refreshes the evidence the gate reads
        if fresh_valid_contact(email):
            return {"email": email, "confidence": r["confidence"],
                    "source": "jd" if email in own else "site" if r["kind"] == "jd" else r["kind"]}
    return {}


def employer_recently_emailed(days: int) -> set:
    """Employers already written to inside the duplicate window: no lookup is needed to know they must wait."""
    cutoff = (datetime.now() - timedelta(days=days)).isoformat()
    with core.db() as db:
        return {contacts.company_key(r[0]) for r in db.execute(
            "SELECT DISTINCT h.company FROM emails_sent e JOIN hr_contacts h ON lower(h.email)=lower(e.to_email)"
            f" WHERE e.result IN {durable.MAYBE_SENT} AND e.sent_at>=? AND COALESCE(h.company,'')<>''", (cutoff,))} - {""}


def lookup_summary(reasons: dict) -> list:
    """Plain lines saying why jobs got no email this run, most frequent first."""
    text = {**_CONTACT_REASON_TEXT, "lookup_cap": "waiting for a free lookup slot in the next run",
            "recently_emailed": "employer already emailed recently"}
    lines = []
    for key, n in sorted(reasons.items(), key=lambda kv: -kv[1]):
        codes = key.partition(":")[2].split(",")
        lines.append(f"{n} x " + "; ".join(text.get(code, code.replace("_", " ")) for code in codes))
    return lines


def known_contact(job: dict) -> dict:
    """The contact an earlier run already picked for this job (stored on jobs.contact and in hr_contacts), unless it
    has since bounced or opted out."""
    email = (job.get("contact") or "").strip().lower()
    if not email or job.get("status") != "queued" or not fresh_valid_contact(email):
        return {}
    with core.db() as db:
        if db.execute("SELECT 1 FROM suppression WHERE key IN (?,?)", (email, contacts.domain_of(email))).fetchone():
            return {}
        row = db.execute("SELECT confidence, kind FROM hr_contacts WHERE lower(email)=?", (email,)).fetchone()
    if not row:
        return {}
    return {"email": email, "confidence": row["confidence"] or "medium", "source": row["kind"] or "site"}


_CONTACT_REASON_TEXT = {
    "below_confidence": "match confidence is too low",
    "personal_mailbox": "only personal email addresses were found",
    "verification_unknown": "mailbox could not be verified",
    "verification_catch_all": "catch-all domain could not be verified",
    "verification_invalid": "mailbox was rejected",
    "verification_no_mx": "domain has no mail server",
    "verification_unchecked": "mailbox has not been verified yet",
    "verification_stale_or_suppressed": "verification expired or address is suppressed",
    "employer_not_confirmed": "an address was found, but nothing shows it belongs to this employer",
    "no_candidates": "no candidate addresses were found",
    "no_lookup_for_route": "no contact lookup is needed for this route",
    "lookup_cooldown": "contact lookup checked recently; rotating to other jobs first",
    "no_company_website": "the employer's website was not found",
    "search_unavailable": "web search did not answer; it is tried again in a few hours",
    "site_unreachable": "the employer's website did not answer",
    "no_published_address": "the employer's website shows no recruiting address",
}


def _plain_contact_reason(reason: str, route_kept: bool) -> str:
    """Turn internal no-contact codes into plain words for job cards."""
    parts = [
        _CONTACT_REASON_TEXT.get(code.strip(), code.strip().replace("_", " "))
        for code in reason.split(",")
        if code.strip()
    ]
    base = f"No verified contact yet ({'; '.join(parts)})." if parts else "No verified contact yet."
    return f"{base} The application route is unchanged." if route_kept else base


def mail_service_text(exc: BaseException) -> str:
    """Why no mail can be sent now, in words for the owner."""
    if "saved resume" in str(exc):
        return str(exc)
    if type(exc).__name__ == "SMTPAuthenticationError" or "password" in str(exc).lower():
        return "Google refused the saved app password. Link Gmail again in the app's settings."
    return f"Gmail did not take mail ({type(exc).__name__})."


def email_phase(profile: dict, c: dict, dry: bool, job_ids: list | None = None) -> dict:
    h = profile_settings.section(profile, "hr_outreach")
    out = {"emailed": 0, "dry_drafts": [], "no_contact": 0, "deferred": 0, "skipped_dupe": 0, "lookups": 0,
           "reasons": {}, "jobs": [], "sent_emails": []}

    def note(j, result, reason, **extra):
        """Every no_contact / skipped / deferred job carries a reason in the summary (never an address)."""
        key = f"{result}:{reason}"
        out["reasons"][key] = out["reasons"].get(key, 0) + 1
        out["jobs"].append({"job_id": j["id"], "company": j.get("company", ""), "result": result, "reason": reason, **extra})

    live_ok, why = core.real_actions_allowed(profile)
    if not dry and not live_ok:
        return {"error": "live sending not allowed: " + why}
    if stopped():
        return {**out, "paused": True}
    if not dry:
        out["inbox"] = process_inbox(profile)
    remaining = h["max_emails_per_day"] - core.sent_today()
    per_run = max(c["max_emails_per_run"], len(job_ids)) if job_ids else c["max_emails_per_run"]  # picked jobs: daily cap still applies
    budget = min(per_run, remaining if not dry else per_run)
    with core.db() as db:
        if job_ids:
            q = ",".join("?" * len(job_ids))
            jobs = [dict(r) for r in db.execute(
                f"SELECT * FROM jobs WHERE id IN ({q}) AND status IN ('scored','queued','no_contact','error','skip') ORDER BY score DESC", job_ids)]
        else:
            jobs = [dict(r) for r in db.execute("SELECT * FROM jobs WHERE status IN ('scored','queued') ORDER BY score DESC")]
    lookup_cap = max(c["max_lookups"], len(job_ids)) if job_ids else c["max_lookups"]
    slots_used = 0  # lookups that count against max_lookups; an address printed in the job is checked outside it
    saved, emailed_companies = saved_contacts_by_company(profile), employer_recently_emailed(h.get("one_email_per_company_days", 60))
    if not job_ids:  # employers never looked up come before repeats, in score order within each group
        jobs.sort(key=lambda j: bool(core.kv_get(f"lookup_miss:{j['id']}")))
    for j in jobs:
        if out["emailed"] + len(out["dry_drafts"]) >= budget or stopped():
            break
        if not job_ids and (mismatch := location_mismatch(profile, j)):
            note(j, "skipped", mismatch)
            continue
        restricted = bool(platform_blocked(j["source"]))
        import selected_apply
        with core.db() as db:
            if selected_apply._submission_guard(db, j, j.get("apply_url") or j["url"]):
                continue
        ct = known_contact(j)  # found on an earlier run (e.g. held back by the send window): no new lookup
        if ct and (core.CONF_RANK.get(ct["confidence"], -1) < core.CONF_RANK[h["min_confidence"]]
                   or (contacts.is_personal(ct["email"]) and ct["source"] != "jd")):
            ct = {}
        if not ct and not job_ids and contacts.company_key(j.get("company") or "") in emailed_companies:
            note(j, "skipped", "recently_emailed")
            continue
        why = {}
        if not ct and needs_contact_lookup(j, restricted):
            ct = saved_company_contact(profile, j, saved)
        if not ct:
            has_jd_mail = bool(json.loads(j.get("jd_emails") or "[]"))
            if not needs_contact_lookup(j, restricted):
                why = {"reason": "no_lookup_for_route", "candidates": 0}  # nothing to look up: keep the lookup budget
            elif not job_ids and lookup_cooling(j):
                out["deferred"] += 1  # avoid starving lower-ranked jobs behind repeated failed lookups
                note(j, "deferred", "lookup_cooldown")
                continue
            elif slots_used >= lookup_cap and not has_jd_mail:
                out["deferred"] += 1  # contact lookup (web search + SMTP probes) is slow; continue next run
                note(j, "deferred", "lookup_cap")
                continue
            else:
                out["lookups"] += 1
                slots_used += not has_jd_mail
                ct = pick_contact(profile, c, j, restricted, why)
                if not ct and not job_ids:
                    note_lookup_miss(j, why.get("gap", ""))
        if not ct:
            # No verified recipient is an outreach outcome, not proof of a
            # usable portal route. Retain the existing application type.
            if json.loads(j.get("jd_emails") or "[]") or restricted or j["apply_type"] != "easy":
                out["no_contact"] += 1
                reason = why.get("reason") or "no_candidates"
                note(j, "no_contact", reason, candidates=why.get("candidates", 0))
                if j.get("url") or j.get("apply_url"):
                    is_career_form = str(j.get("source") or "").startswith("career") and not json.loads(j.get("jd_emails") or "[]")
                    if not is_career_form:
                        set_job(j["id"], reason=_plain_contact_reason(reason, route_kept=True))
                else:
                    set_job(j["id"], status="no_contact", reason=_plain_contact_reason(reason, route_kept=False))
            continue
        dom = contacts.domain_of(ct["email"])
        with core.db() as cdb:
            cdb.execute(
                "INSERT OR IGNORE INTO hr_contacts(email,name,role,company,domain,city,confidence,note,kind,found_at)"
                " VALUES(?,?,?,?,?,?,?,?,?,?)",
                (ct["email"], j.get("recruiter", ""), j.get("title", ""), j.get("company", ""), dom, j.get("location", ""),
                 ct["confidence"], f"autopilot lead for {j.get('title')} @ {j.get('company')}", ct.get("source", "site"), core.now_iso()))
        if domain_recently_emailed(dom, h["one_email_per_company_days"]):

            set_job(j["id"], status="skip", reason=f"already emailed {dom} within {h['one_email_per_company_days']}d")
            out["skipped_dupe"] += 1
            note(j, "skipped", "recently_emailed")
            continue
        if not dry and not in_send_window(c):
            set_job(j["id"], status="queued", reason="outside send window", contact=ct["email"])
            out["deferred"] += 1
            note(j, "deferred", "outside_send_window")
            continue
        mail = composer.compose(profile, j, source={"linkedin": "LinkedIn", "naukri": "Naukri"}.get(j["source"], j["source"]), recruiter=j.get("recruiter", ""), cold=ct["source"] != "jd")
        body = composer.polish(mail["body"], model=c["polish_model"]) if c["polish_model"] else mail["body"]
        if dry:
            out["dry_drafts"].append({"job": f"{j['title']} @ {j['company']}", "to": ct["email"], "confidence": ct["confidence"],
                                      "source": ct["source"], "subject": mail["subject"],
                                      "attach": profile["applicant"]["resume_path"], "body": body})
            set_job(j["id"], contact=ct["email"], reason="DRY-RUN draft")
            continue
        if stopped():
            break
        if not fresh_valid_contact(ct["email"]):
            out["deferred"] += 1
            note(j, "deferred", "verification_stale_or_suppressed")
            continue
        if core.sent_today() >= h["max_emails_per_day"]:
            break
        with core.db() as db:  # this list is minutes old: the owner may have skipped the job, or its form may be on its way
            now_is = db.execute("SELECT status FROM jobs WHERE id=?", (j["id"],)).fetchone()
        if not now_is or now_is[0] != j["status"]:
            note(j, "skipped", "decided_meanwhile")
            continue
        try:
            core.dispatch_outreach(profile, ct["email"], mail["subject"], body, attach_resume=True)
            res = "sent"
        except core.EmailPaused:
            out["paused"] = True
            break
        except core.EmailRejected as exc:
            if isinstance(exc, core.EmailBusy) or str(exc) == "daily email cap reached":
                break
            if "already emailed" in str(exc):
                set_job(j["id"], status="skip", reason=str(exc), contact=ct["email"])
                out["skipped_dupe"] += 1
                note(j, "skipped", "recently_emailed")
            else:
                if str(exc).startswith("send window closed:"):
                    set_job(j["id"], status="queued", reason="outside send window", contact=ct["email"])
                out["deferred"] += 1
                note(j, "deferred", "rejected: " + str(exc)[:80])  # preflight texts carry no address
            continue
        except durable.SendUncertain as exc:
            # It counts as sent: never repeated by itself. The connection is not sound, so the other jobs wait.
            set_job(j["id"], status="emailed", contact=ct["email"], reason=str(exc))
            out["uncertain"] = out.get("uncertain", 0) + 1
            note(j, "uncertain", "delivery_unknown")
            out["error"] = str(exc)
            break
        except Exception as e:  # noqa: BLE001
            res = f"error: {type(e).__name__}: {str(e)[:100]}"
            if durable.send_fault(e) == "service":  # mail itself does not work: no job lost its place because of it
                services.down("mail", mail_service_text(e), profile)
                out["error"] = res
                break
        if res == "sent":
            services.up("mail")
        set_job(j["id"], status="emailed" if res == "sent" else "error", contact=ct["email"], reason=res)
        log(f"{res}: {j['title']} @ {j['company']} -> {ct['email']} ({ct['source']})")
        if res == "sent":
            out["emailed"] += 1
            if key := contacts.company_key(j.get("company") or ""):
                emailed_companies.add(key)  # its other jobs in this run need no lookup
            out["sent_emails"].append({"job_id": j["id"], "company": j.get("company", ""), "title": j.get("title", ""),
                                       "to_email": ct["email"], "subject": mail["subject"]})
            time.sleep(random.uniform(*h["send_delay_sec"]))
    out["smtp_port_25"] = contacts.smtp_port_status()
    out["reasons"] = dict(sorted(out["reasons"].items(), key=lambda kv: -kv[1]))  # run details keep only the first ones
    out["why_no_email"] = lookup_summary(out["reasons"])
    if out["why_no_email"]:
        log(f"email: {out['emailed']} sent, {out['lookups']} lookups. No email for: " + " | ".join(out["why_no_email"][:8]))
    return out


def sync_existing_job_contacts(limit: int = 40) -> int:
    """Copy addresses saved on jobs into hr_contacts. Addresses already there are skipped without a new lookup,
    and at most `limit` new ones are verified per run (each check is DNS + SMTP); the rest wait for the next run."""
    added, checked, mx = 0, 0, {}
    with core.db() as c:
        known = {r[0].lower() for r in c.execute("SELECT email FROM hr_contacts WHERE email IS NOT NULL")}
        rows = c.execute("SELECT id, source, title, company, location, recruiter, jd_emails, contact FROM jobs"
                         " WHERE (jd_emails IS NOT NULL AND jd_emails NOT IN ('', '[]')) OR (contact IS NOT NULL AND contact != '')").fetchall()

    def new_with_mx(e: str) -> bool:
        nonlocal checked
        if e.lower() in known or checked >= limit:
            return False
        known.add(e.lower())
        dom = contacts.domain_of(e)
        if dom not in mx:
            mx[dom] = bool(contacts.mx_hosts(dom))
        if mx[dom]:
            checked += 1
        return mx[dom]

    for j in rows:
        jd_emails = json.loads(j["jd_emails"] or "[]")
        for e in jd_emails:
            dom = contacts.domain_of(e)
            if new_with_mx(e):
                v = contacts.verify_email(e)
                with core.db() as c:
                    cur = c.execute(
                        "INSERT OR IGNORE INTO hr_contacts(email,name,role,company,domain,city,confidence,note,kind,found_at)"
                        " VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (e, j["recruiter"] or "", j["title"] or "", j["company"] or "", dom, j["location"] or "",
                         "high" if v in ("valid", "catch_all") else "medium",
                         f"job listing: {j['source']} - {j['title']}", "job", core.now_iso()))
                    if cur.rowcount:
                        added += 1
        if j["contact"]:
            e = j["contact"]
            dom = contacts.domain_of(e)
            if new_with_mx(e):
                v = contacts.verify_email(e)
                with core.db() as c:
                    cur = c.execute(
                        "INSERT OR IGNORE INTO hr_contacts(email,name,role,company,domain,city,confidence,note,kind,found_at)"
                        " VALUES(?,?,?,?,?,?,?,?,?,?)",
                        (e, j["recruiter"] or "", j["title"] or "", j["company"] or "", dom, j["location"] or "",
                         "high" if v in ("valid", "catch_all") else "medium",
                         f"job contact: {j['source']} - {j['title']}", "job", core.now_iso()))
                    if cur.rowcount:
                        added += 1
    return added


def _queue_order(jobs, queue):
    """Use existing workers and budgets, never a separate batch of live applications."""
    blocked = set(queue["deferred_ids"]) | set(queue["started_ids"])
    preferred = queue["retry_ids"]
    return sorted((j for j in jobs if j["id"] not in blocked),
                  key=lambda j: preferred.index(j["id"]) if j["id"] in preferred else len(preferred))


def _record_queue_attempts(queue, ids):
    for jid in ids:
        if jid not in queue["started_ids"]:
            queue["started_ids"].append(jid)
            if jid in queue["retry_ids"]:
                queue["retried_ids"].append(jid)


def _check_closed_posting(row, now):
    """Return None for a skipped check, False for an inconclusive check, True for an archive."""
    import ats_preflight
    import selected_apply
    from urllib.parse import urlsplit

    result = selected_apply._parse_task_result(row["result"])
    url = str(result.get("external_url") or "").strip()
    endpoint = ats_preflight.endpoint(url)
    # An Ashby board endpoint is for an entire company. Its disappearance does not establish job status.
    if not endpoint or urlsplit(endpoint).hostname == ats_preflight.ASHBY_API_HOST:
        return None
    key = f"deadcheck:{row['id']}"
    try:
        last = core.kv_get(key)
        if last and now - selected_apply._utc_time(last) < timedelta(days=1):
            return None
    except (ValueError, TypeError):
        pass
    reason = ""
    try:
        response = ats_preflight.requests.get(endpoint, timeout=(2, 3), allow_redirects=False,
                                               headers={"Accept": "application/json"})
        if response.status_code in (404, 410):
            reason = f"Posting archived (public ATS returned HTTP {response.status_code})."
        elif response.status_code == 200 and ats_preflight.is_workday_host(urlsplit(endpoint).hostname or ""):
            if ats_preflight.workday_posting(url, response.json()).get("canApply") is False:
                reason = "Posting archived (employer ATS reports applications closed)."
    except (ats_preflight.requests.RequestException, ValueError):
        pass
    core.kv_set(key, now.isoformat())
    if not reason or stopped():
        return False
    with core.db() as db:
        # A user action or another worker may have changed the posting during the HTTP request.
        db.execute("BEGIN IMMEDIATE")
        current = db.execute(
            "SELECT j.* FROM jobs j JOIN application_tasks t ON j.id=t.job_id "
            "WHERE j.id=? AND j.status='scored' AND t.id=? AND t.state='needs_review' AND t.result=? "
            "AND t.id=(SELECT MAX(id) FROM application_tasks WHERE job_id=j.id)",
            (row["id"], row["task_id"], row["result"])).fetchone()
        if (not current or current["apply_url"] != row["apply_url"] or current["url"] != row["url"]
                or selected_apply._submission_guard(db, dict(current), url)):
            return False
        db.execute("UPDATE jobs SET status='closed', reason=?, updated_at=? WHERE id=?",
                   (reason, core.now_iso(), row["id"]))
    return True


def cleanup_and_retry_phase(profile: dict, c: dict, dry: bool, *, max_check: int = 5, max_retry: int = 3,
                            platforms=None, form=True) -> dict:
    """Plan a bounded retry inside normal phases. Previews never archive or consume a live check."""
    import selected_apply

    queue = {"closed_synced": 0, "checked": 0, "dead_archived": 0, "dead_job_ids": [],
             "retry_ids": [], "deferred_ids": [], "started_ids": [], "retried_ids": []}
    if dry or stopped():
        return queue
    queue["closed_synced"] = selected_apply.sync_closed_jobs()
    now = datetime.now(timezone.utc)
    with core.db() as db:
        rows = db.execute(
            "SELECT j.*, t.id AS task_id, t.method, t.state, t.result, t.dry_run FROM jobs j "
            "JOIN application_tasks t ON t.job_id=j.id "
            "WHERE j.status='scored' AND t.method IN ('linkedin','career') AND j.source!='naukri' "
            "AND t.id IN (SELECT MAX(id) FROM application_tasks GROUP BY job_id) "
            "AND t.state IN ('retryable','requires_input','needs_review','form_unconfirmed','closed') "
            "ORDER BY t.updated_at, j.id").fetchall()
    # Close the read snapshot before making any external ATS HTTP requests.
    dead_ids = set()
    for row in rows:
        if stopped() or queue["checked"] >= max_check:
            break
        result = selected_apply._parse_task_result(row["result"])
        code = result.get("reason_code")
        safe = result.get("submission_attempted") is False and result.get("submission_confirmed") is not True
        if row["state"] == "needs_review" and code == "route_unverified" and not row["dry_run"] and safe:
            dead = _check_closed_posting(row, now)
            if dead is not None:
                queue["checked"] += 1
            if dead:
                dead_ids.add(row["id"])
                queue["dead_job_ids"].append(row["id"])
                queue["dead_archived"] += 1
    with core.db() as db:
        for row in rows:
            if stopped():
                break
            if row["id"] in dead_ids:
                continue
            result = selected_apply._parse_task_result(row["result"])
            code = result.get("reason_code")
            safe = result.get("submission_attempted") is False and result.get("submission_confirmed") is not True
            if row["dry_run"] and row["state"] == "retryable":
                # A failed preview is not a prior live submission or an automatic retry.
                continue
            resume = row["state"] == "requires_input" and row["method"] == "linkedin" and code == "resume_not_selected"
            if row["state"] == "requires_input" and not resume and code not in (
                    "ats_unanswered", "answer_pending", "step_stuck", "unsupported_control", "site_refused"):
                # Other information holds already know if the owner has since answered a question.
                continue
            queue["deferred_ids"].append(row["id"])
            if (not safe or row["dry_run"] or len(queue["retry_ids"]) >= max_retry
                    or not (row["state"] == "retryable" or resume)
                    or code in ("access_denied", "rate_limited", "human_verification", "restricted", "step_stuck", "site_refused",
                                "ats_unanswered", "answer_pending") or code in selected_apply.EXTERNAL_ROUTES):
                continue
            job = dict(row)
            try:
                chosen = selected_apply.route(job)
            except ValueError:
                continue
            method = chosen["application_method"]
            if (method != row["method"] or
                    (method == "linkedin" and (job.get("apply_type") == "external"
                     or (platforms is not None and "linkedin" not in platforms))) or
                    (method == "career" and (not form or not c.get("career_apply", True)))):
                continue
            if not selected_apply.job_ineligible_reason(db, job, chosen, c, dry, profile=profile)[0]:
                queue["retry_ids"].append(row["id"])
                queue["deferred_ids"].pop()
    return queue


def discover_indeed(profile: dict, c: dict, budget: int, dry: bool) -> int:
    if platform_blocked("indeed_search"):
        log("indeed discovery on cooldown, skipped")
        return 0
    if stopped():
        return 0
    import indeed_runner
    try:
        res = indeed_runner.run(
            profile=profile,
            limit=budget,
            dry_run=dry,
            hours_old=24 * int(c["job_age_days"]),
            emit=log,
        )
    except Exception as e:  # noqa: BLE001 - an Indeed failure must not stop the rest of the run
        log(f"indeed discovery failed: {str(e)[:120]}")
        return 0
    if not isinstance(res, dict):
        return 0
    return int(res.get("saved_direct", 0)) + int(res.get("saved_phone", 0))


def _default_platforms() -> list[str]:
    import login_helper
    platforms = ["linkedin", "naukri"]
    if login_helper.has_cookie(core.ROOT / ".profiles" / "indeed", login_helper.SIGNED_IN["indeed"]):
        platforms.append("indeed")
    return platforms


INDEED_APPLY_SKIP = "Indeed has no auto-apply: company-site jobs are applied there, the rest go to your phone."


# ---------------------------------------------------------------- entry point
def _phase(summary: dict, name: str, fn, *args, **kwargs):
    """One phase of a run. Its error is kept in the summary and the next phases still get their turn. -> (result, ok)"""
    try:
        return fn(*args, **kwargs), True
    except Exception as e:  # noqa: BLE001 - e.g. a busy database: this phase waits for the next run, the others do not
        log(f"phase {name} failed: {type(e).__name__}: {str(e)[:150]}")
        summary.setdefault("phase_errors", {})[name] = f"{type(e).__name__}: {str(e)[:150]}"
        return None, False


@durable.patient()
def run(opts: dict) -> dict:
    import selected_apply
    p = core.load_profile()
    c = cfg(p)
    dry = selected_apply.dry_mode(opts.get("dry_run"), p)
    platforms = list(opts.get("platforms") or _default_platforms())
    summary = {"dry_run": dry, "platforms": platforms}
    if stopped():
        return {"stopped": f"kill-switch file exists: {STOP_FILE}"}
    selected_apply.reconcile()  # a killed earlier run must not leave tasks that look active
    # an email-only run (discover and apply off) skips the scanners and the browser form phase unless asked for
    if not opts.get("discover", True) and not opts.get("apply", True):
        for k in ("posts", "career", "careerops", "form"):
            opts.setdefault(k, False)
    max_job_id = _max_job_id()
    if opts.get("discover", True):
        budget = opts.get("max_discover", c["max_discover"])
        found = {}
        if "linkedin" in platforms:
            found["linkedin"] = _phase(summary, "LinkedIn search", discover_linkedin, p, c, budget)[0] or 0
        if "naukri" in platforms and not stopped():
            import naukri_alerts
            if naukri_alerts.enabled():
                alerts, ok = _phase(summary, "Naukri alerts", naukri_alerts.sync, p, budget)
                if ok:
                    summary["naukri_alerts"] = alerts
                    found["naukri"] = alerts["saved"]
            else:
                found["naukri"] = _phase(summary, "Naukri search", discover_naukri, p, c, budget)[0] or 0
                pause = platform_blocked("naukri_search") or _NETWORK_ISSUES.get("naukri_search", "")
                if pause:
                    summary["naukri_search_paused"] = ("access denied" if "access denied" in pause.lower() else
                                                       "rate limited" if "rate limited" in pause.lower() else
                                                       "timed out" if ("timed out" in pause.lower() or "timeout" in pause.lower())
                                                       else "unavailable")
        if "indeed" in platforms and not stopped():
            # Indeed cards come from the search result itself (no page per job), so handoffs are not limited.
            found["indeed"] = _phase(summary, "Indeed search", discover_indeed, p, c, opts.get("max_discover", core.UNLIMITED), dry)[0] or 0
        if c.get("use_jobspy") and not stopped():
            found["jobspy"] = _phase(summary, "JobSpy search", discover_jobspy, p, c, budget)[0] or 0
        summary["discovered"] = found
    if opts.get("posts", c.get("scan_posts")) and not stopped() and (core.ROOT / ".profiles" / "linkedin").exists():
        import asyncio
        import post_scanner  # lazy: needs Playwright
        try:
            summary["posts"] = asyncio.run(post_scanner.scan(post_scanner.queries_for_run(p)))
        except Exception as e:  # noqa: BLE001 - a post-scan failure must not stop the rest of the run
            summary["posts"] = {"error": f"{type(e).__name__}: {str(e)[:150]}"}
    if opts.get("career", True) and not stopped():
        import career_scan  # lazy: career_scan imports this module
        career, ok = _phase(summary, "career pages", career_scan.run, {"limit": opts.get("career_companies", 5)})
        if ok:
            summary["career"] = career
    if opts.get("careerops", c.get("careerops", True)) and os.environ.get("JOBHUB_CAREEROPS", "1") != "0" and not stopped():
        import careerops  # lazy: careerops imports this module
        try:
            summary["careerops"] = careerops.run({"limit": int(opts.get("careerops_companies", c.get("careerops_companies", 8))),
                                                  "profile": p}, log=log)
        except Exception as e:  # noqa: BLE001 - a scanner failure must not stop scoring / applying
            summary["careerops"] = {"error": f"{type(e).__name__}: {str(e)[:150]}"}
    if opts.get("feeds", c.get("public_feeds", True)) and os.environ.get("JOBHUB_PUBLIC_FEEDS", "1") != "0" and not stopped():
        import public_feeds  # lazy: zero-key global all-industry feeds
        try:
            feed_kws = [k for k in (p.get("search", {}).get("keywords") or []) if k]
            feed_locs = [l for l in (p.get("search", {}).get("locations") or []) if l and str(l).lower() != "all"]
            if feed_kws:
                fkw = core.rotate("public_feeds_kw", feed_kws, 1)[0]
                floc = core.rotate("public_feeds_loc", feed_locs or ["Remote"], 1)[0]
                fres = public_feeds.search(query=fkw, location=floc, profile=p, limit=15, save=True)
                summary["public_feeds"] = {
                    "query": fkw, "location": floc,
                    "status": fres["search_status"], "saved": fres["saved_to_hub"], "count": fres["count"],
                }
        except Exception as e:  # noqa: BLE001 - a feed failure must not stop scoring / applying
            summary["public_feeds"] = {"error": f"{type(e).__name__}: {str(e)[:150]}"}
    if not stopped():
        import career_discovery  # lazy: career_discovery imports this module
        again, ok = _phase(summary, "jobs put aside", career_discovery.look_again, p, c)
        if ok:
            summary["put_aside"] = again
    log("phase: scoring")
    scoring, ok = _phase(summary, "scoring", score_new, p, c)
    if ok:
        summary["scoring"] = scoring
    if max_job_id is not None:  # without a baseline every job would look newly discovered
        summary["discovered_jobs"], summary["discovered_jobs_total"] = _discovered_jobs(max_job_id)
    log("phase: sync contacts")
    summary["synced_contacts"] = _phase(summary, "contacts", sync_existing_job_contacts)[0] or 0
    queue, clean = None, True
    if opts.get("apply", True) and not stopped():
        log("phase: queue cleanup & retry")
        queue, clean = _phase(summary, "queue cleanup", cleanup_and_retry_phase, p, c, dry, platforms=platforms, form=opts.get("form", True))
        summary["platform_apply"] = []
        for pl in dict.fromkeys(platforms) if clean else ():  # never apply from a list that was not cleaned up
            if stopped():
                break
            if pl == "indeed":
                summary["platform_apply"].append({"platform": "indeed", "skipped": INDEED_APPLY_SKIP})
                continue
            res, ok = _phase(summary, f"{pl} applications", apply_platform, p, c, pl, dry, queue=queue)
            summary["platform_apply"].append(res if ok else {"platform": pl, "error": "could not run this time"})
    job_ids = [int(x) for x in opts.get("job_ids") or []]
    if job_ids:  # the user picked these jobs: give them another chance even if an earlier run skipped them
        with core.db() as db:
            q = ",".join("?" * len(job_ids))
            db.execute(f"UPDATE jobs SET status='scored', reason='picked by user' "
                       f"WHERE id IN ({q}) AND status IN ('skip','no_contact','error','new')", job_ids)
    if opts.get("form", True) and c.get("career_resolve", True) and not stopped():
        import career_resolve
        log("phase: career resolve")
        summary["career_resolve"] = _phase(
            summary, "career links", career_resolve.resolve_phase,
            job_ids or None, int(c.get("career_resolve_max_per_run", 15)), use_firecrawl=bool(c.get("career_resolve_firecrawl", True)))[0] or {}
    if opts.get("form", True) and clean and not stopped():
        log("phase: career forms")
        forms, ok = _phase(summary, "career forms", form_phase, p, c, dry, job_ids or None, queue=queue)
        summary["career_apply"] = forms if ok else {"error": "could not run this time"}
    if queue is not None:
        summary["cleanup_retry"] = {k: queue[k] for k in ("closed_synced", "checked", "dead_archived",
                                                        "dead_job_ids", "retried_ids")}
    if opts.get("email", True) and not stopped():
        log("phase: email")
        mail, ok = _phase(summary, "email", email_phase, p, c, dry, job_ids or None)
        summary["email"] = mail if ok else {"error": "could not run this time"}
    held = []
    seen_held = set()
    for item in [h for phase in summary.get("platform_apply", []) for h in phase.get("held_jobs", [])] + selected_apply.held_jobs(profile=p, dry=dry):
        key = (item.get("job_id") or item.get("target_url", ""), item.get("platform"))
        if key not in seen_held:
            seen_held.add(key)
            held.append(item)
    summary["held_jobs"] = held
    notices = [phase.get("notice") for phase in summary.get("platform_apply", []) if phase.get("notice")]
    career_notice = (summary.get("career_apply") or {}).get("notice")
    if career_notice:
        notices.append(career_notice)
    if notices:
        summary["notice"] = notices[0]
        log(notices[0])
    return summary


def _max_job_id() -> int | None:
    """Highest job id before discovery, or None when it cannot be read."""
    try:
        with core.db() as db:
            return int(db.execute("SELECT COALESCE(MAX(id), 0) FROM jobs").fetchone()[0])
    except Exception:  # noqa: BLE001 - details are optional
        return None


def _discovered_jobs(after_id: int) -> tuple:
    """Jobs added by this run: (newest first, at most 50 with their scoring verdict, exact total)."""
    try:
        with core.db() as db:
            rows = db.execute("SELECT id, title, company, location, source, score, status, reason FROM jobs"
                              " WHERE id > ? ORDER BY id DESC LIMIT 50", (after_id,)).fetchall()
            total = int(db.execute("SELECT COUNT(*) FROM jobs WHERE id > ?", (after_id,)).fetchone()[0])
        return ([{"job_id": r["id"], "title": r["title"], "company": r["company"], "location": r["location"],
                  "source": r["source"], "score": r["score"], "status": r["status"], "reason": r["reason"]}
                 for r in rows], total)
    except Exception:  # noqa: BLE001 - details are optional
        return [], 0


def _s(v, n=200) -> str:
    return core.redact(str(v if v is not None else ""))[:n]


def _plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _phase_notes(summary: dict, dry: bool) -> list:
    notes = []
    jobs = summary.get("discovered_jobs")
    sc = summary.get("scoring")
    if isinstance(sc, dict):
        scored, skipped = int(sc.get("scored", 0)), int(sc.get("skipped", 0))
        total = summary.get("discovered_jobs_total")
        if type(total) is int and total >= 0:
            n = total
        else:
            n = len(jobs) if isinstance(jobs, list) else scored + skipped
        if n == scored + skipped:
            found = f"{_plural(n, 'new job')} found" if n else "no new jobs found"
            notes.append(f"Discovery: {found} ({scored} scored, {skipped} skipped).")
        else:  # scoring also covers older unscored jobs, so the two counts are not the same population
            notes.append(f"Discovery: {_plural(n, 'new job')} added.")
            notes.append(f"Scoring: {scored} scored, {skipped} skipped.")
    for name, why in (summary.get("phase_errors") or {}).items():
        notes.append(f"{name[0].upper() + name[1:]} did not finish ({why.partition(':')[0]}). It is tried again in the next run.")
    if summary.get("naukri_search_paused"):
        notes.append(f"Naukri search stopped ({summary['naukri_search_paused']}). "
                     "Open Naukri alerts in Menu to review direct links.")
    alerts = summary.get("naukri_alerts")
    if isinstance(alerts, dict):
        notes.append(f"Naukri alerts added {_plural(alerts['saved'], 'job')} for phone review.")
        if alerts["status"] != "ok":
            notes.append("Naukri alert sync was incomplete. Check Menu → Naukri alerts.")
    for ph in summary.get("platform_apply") or []:
        if not isinstance(ph, dict):
            continue
        name = {"linkedin": "LinkedIn"}.get(str(ph.get("platform")), str(ph.get("platform") or "Platform").title())
        held = len(ph.get("held_jobs") or [])
        tail = f" ({held} held)" if held else ""
        if ph.get("skipped"):
            msg = str(ph["skipped"]).rstrip(".")
            notes.append(f"{name}: {msg}{tail}.")
        elif ph.get("error"):
            notes.append(f"{name}: {str(ph['error']).rstrip('.')}{tail}.")
        else:
            left = int(ph.get("left_for_next_run") or 0)
            tail += f", {left} left for the next run" if left else ""
            notes.append(f"{name}: {_plural(len(ph.get('application_outcomes') or []), 'application')} processed{tail}.")
    cr = summary.get("cleanup_retry")
    if isinstance(cr, dict):
        cparts = []
        if int(cr.get("closed_synced") or 0):
            cparts.append(f"{int(cr['closed_synced'])} closed synced")
        if int(cr.get("dead_archived") or 0):
            cparts.append(f"{_plural(int(cr['dead_archived']), 'dead posting')} archived")
        retried_n = len(cr.get("retried_ids") or [])
        if retried_n:
            cparts.append(f"{retried_n} retried")
        if cparts:
            notes.append("Queue cleanup: " + " · ".join(cparts) + ".")
    if "career_apply" in summary:
        ca = summary["career_apply"] if isinstance(summary["career_apply"], dict) else {}
        if ca.get("skipped"):
            notes.append(f"Career sites: {str(ca['skipped']).rstrip('.')}.")
        elif ca.get("error"):
            notes.append(f"Career sites: {str(ca['error']).rstrip('.')}.")
        else:
            notes.append(f"Career sites: {int(ca.get('applied', 0))} applied, {int(ca.get('dry_filled', 0))} previewed, "
                         f"{int(ca.get('failed', 0))} need review.")
    if "email" in summary:
        m = summary["email"] if isinstance(summary["email"], dict) else {}
        if m.get("error"):
            extra = []
            if not dry and m.get("emailed"):
                extra.append(f"{int(m['emailed'])} sent")
            if m.get("lookups"):
                extra.append(f"{int(m['lookups'])} lookups")
            tail = f" ({', '.join(extra)})" if extra else ""
            notes.append(f"Email: {str(m['error']).rstrip('.')}{tail}.")
        else:
            reasons = m.get("reasons") if isinstance(m.get("reasons"), dict) else {}
            cap = int(reasons.get("deferred:lookup_cap", 0))
            parts = []
            if not dry and m.get("emailed"):
                parts.append(f"{int(m['emailed'])} sent")
            if m.get("dry_drafts"):
                parts.append(f"{len(m['dry_drafts'])} drafts")
            if m.get("lookups"):
                parts.append(f"{int(m['lookups'])} lookups")
            if m.get("no_contact"):
                parts.append(f"{int(m['no_contact'])} no verified contact")
            if cap:
                parts.append(f"{cap} deferred by lookup cap")
            other = int(m.get("deferred", 0)) - cap
            if other > 0:
                parts.append(f"{other} deferred")
            if m.get("skipped_dupe"):
                parts.append(f"{int(m['skipped_dupe'])} skipped as recent duplicates")
            notes.append("Email: " + (" · ".join(parts) if parts else "no eligible jobs to email") + ".")
    return [_s(n) for n in notes][:10]


def _career_rows(ca) -> list:
    """career_apply reports `results` (job = "title @ company"); older shapes used `outcomes`."""
    rows = ca.get("outcomes") or ca.get("results") if isinstance(ca, dict) else None
    if isinstance(rows, dict):
        rows = list(rows.values())
    return [x for x in rows if isinstance(x, dict)] if isinstance(rows, list) else []


def _split_job(x: dict) -> tuple:
    title, company = x.get("title"), x.get("company")
    job = x.get("job")
    if (not title or not company) and isinstance(job, str):
        t, sep, c = job.rpartition(" @ ")
        if not sep:
            t, c = job, ""
        title, company = title or t, company or c
    return title, company


def _details(summary: dict, dry: bool, outcomes: list, held: list) -> dict:
    mail = summary.get("email") if isinstance(summary.get("email"), dict) else {}
    counts = {}
    for k, v in (summary.get("discovered") or {}).items():
        if type(v) is int:
            counts[str(k)] = v
    for k in ("career_saved", "careerops_saved"):
        v = summary.get(k)
        if v is None:
            v = (summary.get("career" if k == "career_saved" else "careerops") or {}).get("saved")
        if type(v) is int and (v > 0 or k in summary):
            counts[k] = v
    sc = summary.get("scoring")
    items = []
    for ph in summary.get("platform_apply") or []:
        if not isinstance(ph, dict):
            continue
        for x in ph.get("application_outcomes") or []:
            items.append((ph.get("platform"), x))
    for x in _career_rows(summary.get("career_apply")):
        items.append(("career", x))
    raw_reasons = mail.get("reasons") if isinstance(mail.get("reasons"), dict) else {}
    reasons = sorted(((k, v) for k, v in raw_reasons.items()
                      if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)),
                     key=lambda kv: -kv[1])[:8]
    return {
        "discovered_counts": counts,
        "discovered_jobs": [dict(j) for j in (summary.get("discovered_jobs") or []) if isinstance(j, dict)][:50],
        **({"scoring": {"scored": int(sc.get("scored", 0)), "skipped": int(sc.get("skipped", 0))}}
           if isinstance(sc, dict) else {}),
        "sent_emails": [] if dry else [
            {k: e.get(k) for k in ("job_id", "company", "title", "to_email", "subject")}
            for e in (mail.get("sent_emails") or []) if isinstance(e, dict)][:50],
        "email_lookup": {"lookups": int(mail.get("lookups", 0)), "no_contact": int(mail.get("no_contact", 0)),
                         "deferred": int(mail.get("deferred", 0)), "skipped_dupe": int(mail.get("skipped_dupe", 0)),
                         "reasons": {str(k): int(v) for k, v in reasons}},
        "applications_items": [
            {"job_id": x.get("job_id"), "title": _s(_split_job(x)[0]), "company": _s(_split_job(x)[1]),
             "platform": _s(x.get("platform") or plat), "state": _s(x.get("state")), "status": _s(x.get("status")),
             "reason": _s(x.get("reason") or x.get("message")), "evidence": _s(x.get("evidence"))}
            for plat, x in items if isinstance(x, dict)][:50],
        "held_count": len(held),
        "held_jobs": [{"job_id": h.get("job_id"), "title": _s(h.get("title")), "company": _s(h.get("company")),
                       "platform": _s(h.get("platform")), "reason": _s(h.get("reason"))}
                      for h in held if isinstance(h, dict)][:30],
        "phase_notes": _phase_notes(summary, dry),
    }


def outcome_summary(summary: dict) -> dict:
    """Count recorded external outcomes, never treat a preview or exit code as a submission."""
    dry = summary.get("dry_run") is not False
    outcomes = [x for phase in (summary.get("platform_apply") or []) if isinstance(phase, dict)
                for x in (phase.get("application_outcomes") or []) if isinstance(x, dict)]
    career = summary.get("career_apply") if isinstance(summary.get("career_apply"), dict) else {}
    mail = summary.get("email") if isinstance(summary.get("email"), dict) else {}
    out = {
        "emails_sent": 0 if dry else int(mail.get("emailed", 0)),
        "drafts": len(mail.get("dry_drafts") or []),
        "applications_submitted": 0 if dry else int(career.get("applied", 0)) + sum(
            x.get("status") == "applied" and x.get("submission_confirmed") is True
            and x.get("dry_run") is False for x in outcomes),
        "applications_needing_review": int(career.get("failed", 0)) + sum(
            x.get("state") in ("requires_input", "human_check", "login_required", "needs_review",
                               "form_unconfirmed", "failed", "blocked")
            for x in outcomes),
        "applications_retryable": int(career.get("retryable", 0)) + sum(
            x.get("state") == "retryable" for x in outcomes),
        "applications_closed": int(career.get("closed", 0)) + sum(
            x.get("state") == "closed" for x in outcomes),
        "applications_cancelled": int(career.get("cancelled", 0)) + sum(
            x.get("state") == "cancelled" for x in outcomes),
        "previewed": int(career.get("dry_filled", 0)) + sum(
            x.get("status") in ("dry_filled", "preview_ready") for x in outcomes),
        "held_jobs": summary.get("held_jobs") or [],
    }
    if summary.get("notice"):
        out["notice"] = summary["notice"]
    out["details"] = _details(summary, dry, outcomes, out["held_jobs"])
    return out



if __name__ == "__main__":
    opts = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    res = run(opts)
    if "dry_run" in res:
        core.save_run_summary(outcome_summary(res))
    print("SUMMARY " + json.dumps(res, indent=2, default=str), flush=True)
