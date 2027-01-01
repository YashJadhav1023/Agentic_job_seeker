#!/usr/bin/env python3
"""job-hub: one stdio MCP server routing to local open-source job tools.

Backends (vendored in ./tools, pinned SHAs in tools.lock):
  - job-automation          -> Naukri + Indeed auto-apply   (patched: title filter, dry-run, system Chrome)
  - multi-platform-job-apply-bot -> LinkedIn/Foundit/Glassdoor (assisted: needs your manual login)
  - lead-finder             -> HR / recruiter email discovery
  - hub mailer              -> Gmail SMTP outreach from profile hr_outreach.gmail_user
Everything real (submitting applications, sending mail) defaults to DRY-RUN.
"""
import json, os, random, re, sys, threading, time, traceback
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402
import autopilot  # noqa: E402
import composer  # noqa: E402
import contacts  # noqa: E402
import keys  # noqa: E402
import llm  # noqa: E402
import notify  # noqa: E402
import resume  # noqa: E402
import scheduler  # noqa: E402

SERVER = {"name": "agentic-job-seeker", "version": "1.0.0"}


# The tool table and the tool handlers live in topic modules (server_*.py). They are imported here so every
# name stays reachable as server.<name>: HANDLERS below, api.py, toolrun.py and the lazy `import server` callers
# use it, and tests monkeypatch server.<name> (the handlers that call a patched name stay in this file).
from server_tools_schema import _s, TOOLS, READ, READ_NET, WRITE, ACT, ANNOT, REQUIRED  # noqa: E402,F401
from server_apply import (  # noqa: E402,F401
    cover_note, _location, prepare_linkedin, CITY_MAP, career_scan, career_apply, apply_to_jobs, autopilot_run,
    list_jobs, autopilot_stop, resume_info, resume_to_profile)
from server_search import (  # noqa: E402,F401
    AIJS, BUN, LI_CLI, LOC_MAP, global_search, search_results, tailor_application, scan_hiring_posts,
    hiring_post_queries, guard_job_posting, verify_resume_pdf, multi_board_search,
    career_page_scan, career_page_results)
from server_outreach import (  # noqa: E402,F401
    find_hr_emails, add_hr_contact, list_hr_contacts, send_hr_emails, send_email, _job, find_contact,
    verify_email, compose_email, generate_linkedin_pitch, suppress_contact, find_company_emails,
    mailscout_find_emails, verdict_email_tool, lead_finder_search)
from server_whatsapp import (  # noqa: E402,F401
    whatsapp_status, whatsapp_link, whatsapp_unlink, whatsapp_settings, whatsapp_import_numbers,
    whatsapp_contacts, whatsapp_send)
from server_alarms import (  # noqa: E402,F401
    queue_status, attention_list, attention_history, form_questions, form_answer, attention_resolve, alarm_list, waiting_decisions, decide_message, retry_outage_jobs,
    alarm_set, alarm_delete, alarm_run_now, run_status, tracker_report, cancel_run, scheduler_status)


def tool_list():
    out = []
    for n, (d, sch) in TOOLS.items():
        sch = dict(sch)
        sch.pop("description", None)
        if n in REQUIRED:
            sch["required"] = REQUIRED[n]
        out.append({"name": n, "description": d, "inputSchema": sch, "annotations": ANNOT.get(n, WRITE)})
    return out


# ---------------------------------------------------------------- tools
def _has_session(pl):
    """True when the saved browser profile holds a signed-in session that the site has not ended. An empty profile
    (Chrome opened, nobody signed in) also has a Cookies file, so the platforms are judged by their sign-in cookie."""
    import session_check
    return session_check.has_session(pl)


_LOGIN_LOCK = threading.Lock()


def login_platform(a):
    """Open the sign-in browser on the server. Returns a single-use link (remote_browser_url) that opens it directly."""
    import browser_access
    pl = a["platform"]
    inapp = bool(a.get("inapp"))
    kind = "login-" + pl

    def _running_login():
        with core.db() as c:
            recent = [row["id"] for row in c.execute("SELECT id FROM runs WHERE kind=? ORDER BY started DESC LIMIT 3", (kind,))]
            queued_row = c.execute("SELECT id FROM run_queue WHERE kind=? ORDER BY n LIMIT 1", (kind,)).fetchone()
        live = next((i for i in recent if core.run_status(i, 1).get("running")), None)
        return live, queued_row

    with _LOGIN_LOCK:
        live, queued_row = _running_login()
        r = None
        if live:  # tapped twice: keep the open window instead of queueing a second one behind it
            r = {"run_id": live, "reused": True}
        elif queued_row:
            pos = core.queue_position(queued_row["id"])
            if pos > 0:
                r = {"run_id": queued_row["id"], "queued": True, "reused": True, "position": pos}
            else:
                # Row left run_queue between SELECT and queue_position(): check if it just started before spawning.
                live, _ = _running_login()
                if live:
                    r = {"run_id": live, "reused": True}
        if r is not None:
            # An existing browser cannot be switched between VNC and an in-app viewer.
            with core.db() as c:
                running = c.execute("SELECT args FROM runs WHERE id=? UNION ALL "
                                    "SELECT args FROM run_queue WHERE id=? LIMIT 1",
                                    (r["run_id"], r["run_id"])).fetchone()
            if running and bool(core._parse_run_args(running["args"]).get("inapp")) != inapp:
                return {"error": "A different sign-in window is already open. Finish or cancel it before trying again."}
        if r is None:
            import browser_runtime
            argv = [core.PY, str(core.ROOT / "hub" / "login_helper.py"), pl]
            if inapp:
                argv.append("--inapp")
            r = core.spawn(kind, argv, core.ROOT,
                           {"DISPLAY": os.environ.get("DISPLAY", ":0"),
                            "PLAYWRIGHT_BROWSERS_PATH": browser_runtime.subprocess_browsers_path(core.ROOT)}, True, a)
    if inapp:
        r["mode"] = "inapp"
        r["note"] = f"Sign in to {pl} directly inside the app. The window closes automatically once signed in."
        if r.get("queued"):
            r["note"] = "Another run is using this browser profile; in-app sign-in opens when it finishes."
        return r
    origin = browser_access.public_origin()
    if origin:
        r["remote_browser_url"] = f"{origin}/api/v1/browser/enter?t={browser_access.new_ticket(pl)}"
        r["note"] = (f"Open the link (valid {browser_access.TICKET_TTL // 60} min, single use) and sign in to {pl}. "
                     "The window closes by itself once you are signed in; then the account shows as linked.")
    else:
        r["note"] = "A Chrome window opened - log in there (Google sign-in works), then close the window."
    if r.get("queued"):
        r["note"] = "Another run is using this browser profile; the sign-in window opens when it finishes. " + r["note"]
    return r


def _cooldown_display(name: str, reason: str) -> str:
    if name == "naukri_search":
        import naukri_alerts
        if naukri_alerts.enabled():
            return "Web search is paused. Gmail is selected for discovery. Check Menu → Naukri alerts."
    if name == "naukri_search" and any(s in reason.lower() for s in ("timeout", "timed out")):
        prefix = "The page took too long to load. Review direct links in Menu → Naukri alerts."
    elif reason.endswith("human_check not answered"):
        prefix = "'Are you human?' check was not solved."
    elif reason.endswith("login not answered"):
        prefix = "Sign-in was not finished."
    else:
        return reason
    try:
        with core.db() as c:
            row = c.execute("SELECT blocked_until FROM platform_state WHERE platform=?", (name,)).fetchone()
        if not row or not row["blocked_until"]:
            return reason
        until = datetime.fromisoformat(row["blocked_until"])
        if until.tzinfo is not None:
            until = until.astimezone()
        now = datetime.now(until.tzinfo) if until.tzinfo is not None else datetime.now()
        if until.date() == now.date():
            day = "today"
        elif until.date() == (now + timedelta(days=1)).date():
            day = "tomorrow"
        else:
            day = until.strftime("%d %b")
        return f"{prefix} Resumes {until.strftime('%H:%M')} {day}"  # the app prints "Paused for <site>:" first
    except (TypeError, ValueError):
        return reason


def hub_status(_):
    p = core.load_profile()
    ok, why = core.real_actions_allowed(p)
    import browser_runtime
    import services
    try:
        browser_runtime.installed_executable()
        chrome, chrome_error = True, ""
    except Exception as exc:
        chrome, chrome_error = False, str(exc)
    q_state = core.queue_state()
    return {
        "candidate": p["applicant"]["name"],
        "target_ctc": {"min": p["compensation"].get("min_ctc_inr"), "expected": p["compensation"].get("expected_ctc_inr")},
        "locations": p["search"]["locations"], "keywords": (p["search"].get("keywords") or [])[:4],
        "dry_run_default": p["safety"]["dry_run_default"],
        "real_actions_allowed": ok, "real_actions_blocked_reason": why,
        "missing_profile_fields": core.missing_profile_fields(p),
        "credentials": {
            "gmail_app_password": bool(core.read_secret("gmail_app_password")),
            "gmail_user": p["hr_outreach"].get("gmail_user", ""),
            "kiro_api_key": keys.present("kiro"),
            "llm_api_key": keys.present("llm"),
            "groq_api_key": keys.present("groq") or bool(core.read_secret("groq_api_key")),
            "telegram_bot_token": keys.present("telegram"),
            "telegram_ready": notify.telegram_ready(p),
            "firecrawl_api_key": keys.present("firecrawl"),
            "jina_api_key": keys.present("jina"),
            "openwebninja_api_key": keys.present("openwebninja"),
            "serpapi_api_key": keys.present("serpapi"),
        },
        "key_cooldowns": {k: v["cooldown"] for k, v in keys.report().items() if v["cooldown"]},
        "key_env_overrides": {k: keys.source(k) == "env" for k in ("firecrawl", "jina", "openwebninja", "serpapi")},
        "resume": resume.info(p),
        "llm": llm.status(p),
        "scheduler": scheduler.status(),
        "backup": core.kv_get("backup:last"),
        "send_window": autopilot.send_window_text(autopilot.cfg(p)),
        "runs": {"running": [r["run_id"] for r in q_state["running"]], "max_parallel": q_state["max_parallel"],
                 "queued": [q["run_id"] for q in q_state["queued"]]},
        "login_sessions_saved": {pl: _has_session(pl) for pl in ("naukri", "indeed", "linkedin")},
        "chromium_installed": chrome,
        "chromium_error": chrome_error,
        "disk_free_mb": services.disk_free_mb(),
        "services_down": services.down_now(),
        "autopilot": {"stopped": autopilot.stopped(), "cooldowns": {k: _cooldown_display(k, b) for k in
                      ("linkedin", "naukri", "linkedin_search", "naukri_search", "indeed_search")
                      if (b := autopilot.platform_blocked(k))},
                      "reacher_configured": bool(contacts._reacher_url())},
        "today": {"applications": core.applied_today(), "emails_sent": core.sent_today(),
                  "caps": {**({"applications": p["limits"]["max_applies_per_day_total"]}  # null = no limit; left out = not set
                              if "max_applies_per_day_total" in p["limits"] else {}),
                           "emails": p["hr_outreach"]["max_emails_per_day"]}},
        "commit": (os.environ.get("JOBHUB_GIT_SHA") or "").strip()[:12] or "unknown",
    }


def _write_job_automation_config(p, limit):
    import yaml
    a, c, s = p.get("applicant") or {}, p.get("compensation") or {}, p.get("search") or {}
    loc = _location(p)
    edu = a.get("education") if isinstance(a.get("education"), dict) else {}
    country = ("" if loc.get("country") is None else str(loc.get("country"))).strip()

    def _s(v):
        if v is None:
            return ""
        if isinstance(v, dict):
            if not country:
                return ""
            val = v.get(country)
            if val is None:
                cf = country.casefold()
                val = next((v2 for k, v2 in v.items() if str(k).strip().casefold() == cf), None)
            return "" if val is None or isinstance(val, (dict, list)) else str(val)
        return str(v)
    cfg = {
        "keywords": s["keywords"],
        "filters": {"locations": [l.replace(" ", "-") for l in s["locations"]], "experience": s["experience_years_filter"],
                    "job_type": ["Full Time"]},
        "resume_path": a["resume_path"],
        "applicant": {
            "name": _s(a.get("name")),
            "email": _s(a.get("email")),
            "phone": _s(a.get("phone")),
            "expected_ctc": _s(c.get("expected_ctc_inr")),
            "current_ctc": _s(c.get("current_ctc_inr")),
            "min_ctc": _s(c.get("min_ctc_inr")),
            "notice_period": _s(c.get("notice_period_days")),
            "experience_years": _s(a.get("experience_years")),
            "willing_to_relocate": _s(a.get("willing_to_relocate")),
            "current_location": _s(a.get("current_location") or loc.get("city")),
            "country": _s(loc.get("country")),
            "work_authorization": _s(a.get("work_authorization")),
            "requires_sponsorship": _s(a.get("requires_sponsorship")),
            "education_level": _s(edu.get("highest_level") or edu.get("degree")),
        },
        "screening_answers": {**(p.get("screening_answers") or {}), **(a.get("screening_answers") or {})},
        "cover_note": cover_note(p),
        "limits": {"max_per_platform": limit, "delay_between_jobs": p["limits"]["delay_between_jobs_sec"],
                   "delay_between_searches": p["limits"]["delay_between_searches_sec"]},
    }
    (core.TOOLS / "job-automation" / "config.yaml").write_text(yaml.safe_dump(cfg, sort_keys=False))


def apply_jobs(a):
    p = core.load_profile()
    run_cap = core.run_limit((p.get("limits") or {}).get("max_applies_per_run_per_platform"))
    if run_cap <= 0:
        return {"error": "limits.max_applies_per_run_per_platform is 0, so no applications are started. "
                         "Set a number, or null for no limit."}
    platform = a["platform"]
    import autopilot
    import selected_apply
    try:
        dry = selected_apply.dry_mode(a.get("dry_run"), p)
    except ValueError as exc:
        return {"error": str(exc)}
    blocked = autopilot.platform_blocked(platform)
    if platform == "naukri":
        # The legacy board scanner requires a Naukri session. Exact employer
        # applications use the guarded selected-job worker independently.
        import naukri_routes
        limit = min(a.get("limit", 100), run_cap)
        ids = naukri_routes.employer_jobs(p, autopilot.cfg(p), dry, limit)
        if ids:
            started = selected_apply.enqueue(p, ids, dry)
            selected_apply.chosen_by_app(started)  # the app picked these jobs, not the owner
            return started
        if hold := autopilot.naukri_search_hold():
            return {"error": hold, "hint": "Open Naukri alerts in Menu to review direct links."}
    if platform == "indeed":
        indeed_blocked = autopilot.platform_blocked("indeed_search")
        if indeed_blocked and not a.get("ignore_cooldown"):
            return {"error": f"indeed is on cooldown: {indeed_blocked}",
                    "hint": "pass ignore_cooldown=true to override"}
        if autopilot.stopped():
            return {"error": "Applications are paused. Resume them before starting another run."}
        limit = max(1, min(int(a.get("limit", run_cap)), run_cap))
        env = {"JOBHUB_HUB_DIR": str(core.ROOT / "hub"), "PYTHONUNBUFFERED": "1",
               "JOBHUB_DRY_RUN": "1" if dry else "0", "JOBHUB_LIMIT": str(limit),
               "JOBHUB_STOP_FILE": str(autopilot.STOP_FILE)}
        r = core.spawn("indeed-search", [core.PY, str(core.ROOT / "hub" / "indeed_runner.py")],
                       core.ROOT, env, dry, {"platform": "indeed", "limit": limit, "dry_run": dry})
        if r.get("not_started"):
            r["note"] = r.get("reason") or "This run did not start; nothing was sent."
            return r
        r["note"] = ("Searches Indeed via JobSpy (no login required). Direct employer links go to the Jobs pipeline; "
                     "Indeed-only postings become 1-tap phone handoffs. Nothing is submitted on Indeed.")
        return r
    if blocked and not a.get("ignore_cooldown"):
        return {"error": f"{platform} is on cooldown: {blocked}",
                "hint": "pass ignore_cooldown=true to override"}
    if autopilot.stopped():
        return {"error": "Applications are paused. Resume them before starting another run."}
    if not _has_session(platform):
        return {"error": f"no saved {platform} login session - call login_platform('{platform}') and log in first"}
    cap, remaining = 0, 100
    if not dry:
        ok, why = core.live_apply_allowed(p)
        if not ok:
            return {"error": "real applications blocked: " + why, "hint": "run with dry_run=true to preview"}
        cap = core.apply_limits(p)[0]
        with core.db() as db:
            remaining = cap - selected_apply._used_today(db)
        if remaining <= 0:
            return {"error": "daily application cap reached", "notice": core.notify_daily_cap(p)}
    limit = max(1, min(a.get("limit", run_cap), run_cap, remaining if not dry else 100))
    headless = bool(a.get("headless", (p.get("browser") or {}).get("headless", True)))
    import attention
    if platform == "naukri" and "headless" not in a and (attention.available(p) or bool(os.environ.get("DISPLAY"))):
        headless = False  # Naukri blocks headless Chrome; open visible whenever a display is available
    import browser_runtime
    try:
        chrome = browser_runtime.installed_executable()
    except Exception as exc:
        return {"error": f"Chromium is unavailable: {exc}"}
    env = {"JOBHUB_HUB_DIR": str(core.ROOT / "hub"), "PYTHONUNBUFFERED": "1", "JOBHUB_DRY_RUN": "1" if dry else "0", "JOBHUB_TITLE_INCLUDE": p["search"]["title_include"],
           "JOBHUB_TITLE_EXCLUDE": p["search"]["title_exclude"], "JOBHUB_HEADLESS": "1" if headless else "0",
           "JOBHUB_PROFILES": str(core.ROOT / ".profiles"), "JOBHUB_LINKEDIN_PROFILE": str(core.ROOT / ".profiles" / "linkedin"),
           "DISPLAY": os.environ.get("DISPLAY", ":0"),
           "PLAYWRIGHT_BROWSERS_PATH": browser_runtime.subprocess_browsers_path(core.ROOT),
           "JOBHUB_CHROME": chrome,
           # the dispatcher recounts today's applications when a queued run starts; the bot checks STOP and the cap
           # again right before each submission
           "JOBHUB_DAILY_CAP": str(cap), "JOBHUB_STOP_FILE": str(autopilot.STOP_FILE)}
    if platform == "linkedin":
        prepare_linkedin({}, limit=limit)
        argv, cwd = [core.PY, str(core.ROOT / "hub" / "linkedin_runner.py")], core.ROOT
    else:
        _write_job_automation_config(p, limit)
        argv, cwd = [core.PY, "main.py", "--platform", platform], core.TOOLS / "job-automation"
    r = core.spawn("apply-" + platform, argv, cwd, env, dry, {"platform": platform, "limit": limit, "dry_run": dry})
    r["headless"] = headless
    if r.get("not_started"):  # N19: cancelled or refused at dispatch; no bot ran
        r["note"] = r.get("reason") or "This run did not start; nothing was sent."
        return r
    r["note"] = (("Runs hidden in the background; if the saved session has expired the run stops - call login_platform. "
                  if headless else "A visible Chrome window opens (captchas/OTP: complete them yourself). ")
                 + ("DRY-RUN: nothing is submitted." if dry else "LIVE: no limit on applications." if limit >= core.UNLIMITED // 2
                    else f"LIVE: up to {limit} applications."))
    return r


_bun = autopilot._bun


def search_jobs(a):
    """LinkedIn public job search. save=true stores and scores the matches; auto_apply=true also applies to the good ones."""
    import re
    p = core.load_profile()
    s = p["search"]
    raw = (a.get("location") or (s.get("locations") or ["Remote"])[0]).strip()
    loc = autopilot.linkedin_location(raw)
    args = ["search", "-q", a.get("query") or s["keywords"][0], "-l", loc, "--limit", str(a.get("limit", 15)), "--format", "json"]
    if a.get("days"):
        args += ["--jobage", str(a["days"])]
    res = json.loads(_bun(args)).get("results", [])
    inc, exc = re.compile(s["title_include"], re.I), re.compile(s["title_exclude"], re.I)
    keep = [r for r in res if inc.search(r["title"]) and not exc.search(r["title"])]
    out = {"location": loc, "fetched": len(res), "kept_after_title_filter": len(keep),
           "jobs": [{k: r[k] for k in ("id", "title", "company", "location", "date", "url")} for r in keep],
           "note": "Salary is rarely listed; check job_detail."}
    if not (a.get("save") or a.get("auto_apply")):
        return out
    c = autopilot.cfg(p)
    saved = 0
    for r in keep:  # the job text is what scoring and the tailored email are built from
        try:
            jd = _bun(["detail", str(r["id"]), "--format", "plain"])[:6000] if saved < int(a.get("detail_limit", 8)) else ""
        except Exception:  # noqa: BLE001 - a missing description only lowers the score
            jd = ""
        if autopilot.save_job({"source": "linkedin", "ext_id": str(r["id"]), "url": r["url"], "title": r["title"],
                               "company": r.get("company", ""), "location": r.get("location", ""), "posted": r.get("date", ""),
                               "description": jd, "apply_type": "unknown"}):
            saved += 1
    out["scoring"] = autopilot.score_new(p, c)
    out["saved_to_hub"] = saved
    with core.db() as db:
        q = ",".join("?" * len(keep)) or "''"
        rows = [dict(x) for x in db.execute(
            f"SELECT id,title,company,score,status,reason,url FROM jobs WHERE url IN ({q}) ORDER BY score DESC", [r["url"] for r in keep])]
    out["jobs"] = rows
    if a.get("auto_apply"):
        good = [r["id"] for r in rows if r["status"] in ("scored", "queued")][: int(a.get("apply_limit", 10))]
        out["auto_apply"] = apply_to_jobs({"job_ids": good, "dry_run": a.get("dry_run")}, by_owner=False) if good else {"note": "no job passed the score threshold"}
    return out


def job_detail(a):
    jid = str(a["id"]).strip()
    m = re.fullmatch(r"(?:https?://[\w.]*linkedin\.com/jobs/view/[\w\-]*?)?(\d{6,14})/?", jid.split("?")[0])
    if not m:
        return {"error": "id must be a LinkedIn job id (digits) or a linkedin.com/jobs/view/... url"}
    return {"detail": _bun(["detail", m.group(1), "--format", "plain"])[:6000]}


def sync_resume(a):
    """Push the uploaded resume to the Naukri profile (Naukri applies with the resume stored there)."""
    import shutil
    import tempfile
    p = core.load_profile()
    try:  # same rule as the resume file endpoints: a PDF inside data/
        src = resume.safe_resume_path((p.get("applicant") or {}).get("resume_path"), allow_empty=True)
    except ValueError as exc:
        return {"error": str(exc)}
    if src is None or not src.exists():
        return {"error": "no resume uploaded yet"}
    if not _has_session("naukri"):
        return {"error": "Naukri is not linked - call login_platform('naukri') first"}
    import autopilot
    import selected_apply
    try:
        dry = selected_apply.dry_mode(a.get("dry_run"), p)
    except ValueError as exc:
        return {"error": str(exc)}
    if not dry:
        if autopilot.stopped():
            return {"error": "Applications are paused. Resume them before syncing live."}
        ok, why = core.real_actions_allowed(p)
        if not ok:
            return {"error": "live resume sync blocked: " + why, "hint": "run with dry_run=true to preview"}
    tmpd = Path(tempfile.mkdtemp(prefix="resume-", dir=str(core.ROOT / "data")))
    named = tmpd / resume.attachment_name(p)
    shutil.copyfile(src, named)  # Naukri shows the uploaded file name to recruiters
    import browser_runtime
    r = core.spawn("naukri-resume", [core.PY, str(core.ROOT / "hub" / "naukri_resume.py"), str(named), "1" if dry else "0"],
                   core.ROOT, {"PYTHONUNBUFFERED": "1", "PLAYWRIGHT_BROWSERS_PATH": browser_runtime.subprocess_browsers_path(core.ROOT)}, dry,
                   {"platform": "naukri", "file": named.name})
    r["note"] = ("DRY-RUN: only checks the Naukri profile page." if dry else
                 f"Replacing the resume on your Naukri profile with {named.name}.") + \
        " LinkedIn Easy Apply and Indeed upload the hub resume on every application."
    return r


def unlink_platform(a):
    """Forget a saved login session (LinkedIn / Naukri / Indeed) on the server."""
    import shutil
    pl = a["platform"]
    if pl not in ("linkedin", "naukri", "indeed"):
        return {"error": "platform must be linkedin, naukri or indeed"}
    if core.running_conflict("apply-" + pl) or core.running_conflict("login-" + pl):
        return {"error": f"a {pl} run is active; cancel it first"}
    import session_check
    d = core.ROOT / ".profiles" / pl
    shutil.rmtree(d, ignore_errors=True)
    d.with_name(f"{pl}_state.json").unlink(missing_ok=True)  # cookies exported by older versions
    session_check.forget(pl)
    return {"unlinked": pl, "session_saved": _has_session(pl)}


def review_application(a):
    import selected_apply
    try:
        return selected_apply.review(a.get("job_id"), a.get("task_id"), a.get("outcome"), a.get("note", ""))
    except ValueError as exc:
        return {"error": str(exc)}


def job_match(a):
    import match_insights
    job = _job(a["job_id"])
    if not job:
        return {"error": "Job not found"}
    return match_insights.assess(core.load_profile(), job)


HANDLERS = {k: globals()[k] for k in TOOLS}


# ---------------------------------------------------------------- JSON-RPC over stdio
_out_lock = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=6)  # a slow tool (e.g. 75s search_jobs) must not block ping/tools/list


def reply(id_, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": id_}
    msg["error" if error else "result"] = error or result
    with _out_lock:
        sys.stdout.write(json.dumps(msg) + "\n")
        sys.stdout.flush()


def call_tool(id_, name, args):
    try:
        res = HANDLERS[name](args)
        reply(id_, {"content": [{"type": "text", "text": json.dumps(res, indent=2, default=str)}],
                    "isError": "error" in res if isinstance(res, dict) else False})
    except KeyError as e:  # missing required argument
        reply(id_, {"content": [{"type": "text", "text": f"missing argument: {e}"}], "isError": True})
    except Exception as e:  # noqa: BLE001
        traceback.print_exc(file=sys.stderr)
        reply(id_, {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True})


def handle(req):
    m, id_ = req.get("method"), req.get("id")
    if m == "initialize":
        pv = (req.get("params") or {}).get("protocolVersion", "2024-11-05")
        return reply(id_, {"protocolVersion": pv, "capabilities": {"tools": {}}, "serverInfo": SERVER})
    if m == "ping":
        return reply(id_, {})
    if m == "tools/list":
        return reply(id_, {"tools": tool_list()})
    if m == "tools/call":
        prm = req.get("params") or {}
        name, args = prm.get("name"), prm.get("arguments") or {}
        if name not in HANDLERS:
            return reply(id_, error={"code": -32602, "message": f"unknown tool {name}"})
        bad = [r for r in REQUIRED.get(name, []) if r not in args]
        if bad:
            return reply(id_, {"content": [{"type": "text", "text": f"missing required argument(s): {', '.join(bad)}"}], "isError": True})
        _pool.submit(call_tool, id_, name, args)
        return None
    if id_ is not None:
        reply(id_, error={"code": -32601, "message": f"method not found: {m}"})


def main():
    core.start_queue_dispatcher()  # N11: this server has no API scheduler; queued runs must still start
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            handle(json.loads(line))
        except json.JSONDecodeError:
            reply(None, error={"code": -32700, "message": "parse error"})
    _pool.shutdown(wait=True)


if __name__ == "__main__":
    main()
