"""Are the saved LinkedIn / Naukri / Indeed sign-ins still valid, and what does the app say about them? Checked before a
platform run so an ended session is found once, up front, instead of as a "login" outcome on every job, and about once
a day when no run used the site (refresh_due).

The check opens the saved browser profile (.profiles/<platform>), the only place a sign-in is stored, and only visits
the platform's signed-in page: it never types, clicks, signs in or gets past anything. An ended session can only be
renewed by the owner signing in. States:
  ok         the signed-in page loaded on the platform's own site
  expired    the site sent us to its sign-in page, twice in a row
  challenge  the site wants to check it is the owner: the sign-in may still be good, only the owner can finish that
  missing    no saved session (no profile, or no sign-in cookie in it)
  unknown    network error, timeout, 5xx / 429, a busy profile, or the browser could not start: never "signed out"
Results (except unknown) are cached in kv for 6 hours, and the cache is dropped as soon as the saved cookies change
(a new sign-in). kv "board_session:<platform>" keeps when a sign-in was last proven; a failed check never erases that.
Nothing from the session (cookies, page content) is logged or stored.

Command line (used by the scheduler): session_check.py <platform>
"""
from __future__ import annotations

import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import core  # noqa: E402

CACHE_SEC = 6 * 3600
CHALLENGE_CACHE_SEC = 30 * 60
REFRESH_SEC = 20 * 3600     # a sign-in nobody used for this long is visited once, which also lets the site renew it
PROVEN_SEC = 3 * 86400      # after this long without proof the app says "saved" instead of "signed in"
RESUME_DAYS = 7
RESUME_MAX = 25
SITE = {"linkedin": "LinkedIn", "naukri": "Naukri", "indeed": "Indeed"}
HOST = {"linkedin": "linkedin.com", "naukri": "naukri.com", "indeed": "indeed.com"}
SIGNED_IN_PAGE = {"linkedin": "https://www.linkedin.com/feed/", "naukri": "https://www.naukri.com/mnjuser/homepage",
                  "indeed": "https://secure.indeed.com/settings"}
# Being anywhere on the site proves nothing (a visitor sees a home page too): only these paths need a sign-in.
SIGNED_IN_PATH = {"linkedin": re.compile(r"^/(?:feed|mynetwork|messaging|notifications)(?:/|$)", re.I),
                  "naukri": re.compile(r"^/mnjuser(?:/|$)", re.I),
                  "indeed": re.compile(r"^/settings(?:/|$)", re.I)}
LOGIN_PATH = re.compile(r"/(?:authwall|login|signin|signup|nlogin)(?:[/.?#]|$)|/checkpoint/(?:lg|rm)/", re.I)
CHALLENGE_PATH = re.compile(r"/(?:checkpoint|captcha|challenge)(?:[/.?#]|$)", re.I)
CHALLENGE_TITLE = re.compile(r"security (?:check|verification)|just a moment|are you (?:a )?(?:human|robot)|verify (?:you|it)", re.I)


def _profile_dir(platform: str):
    return core.ROOT / ".profiles" / platform


def _fingerprint(platform: str) -> list:
    """Sizes and mtimes of the saved cookie stores: changes when the user signs in again."""
    d = _profile_dir(platform)
    out = []
    for f in (d / "Default" / "Network" / "Cookies", d / "Default" / "Cookies"):
        try:
            st = f.stat()
            out.append([f.name, st.st_size, st.st_mtime_ns])
        except OSError:
            out.append([f.name, 0, 0])
    return out


def _open_page(platform: str, url: str, timeout_ms: int = 30000) -> dict:
    """Load `url` in the saved profile. -> {url, status, title} of where the page ended up.
    Naukri answers a headless browser with "Access Denied", so on the server display it is opened visible, the
    same setting the real Naukri runs use (selected_apply.BrowserExecutor). Indeed was signed in to on that display."""
    import os
    import browser_runtime
    import login_helper
    from playwright.sync_api import sync_playwright
    headless = not (platform in ("naukri", "indeed") and os.environ.get("DISPLAY"))
    login_helper.keep_session(platform, _profile_dir(platform))
    with sync_playwright() as p:
        ctx = p.chromium.launch_persistent_context(
            str(_profile_dir(platform)), executable_path=browser_runtime.executable(p), headless=headless,
            viewport={"width": 1280, "height": 900}, locale="en-IN", accept_downloads=False,
            args=browser_runtime.launch_args(platform))
        try:
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            page.wait_for_timeout(2500)  # client-side redirects to the login page
            return {"url": page.url, "status": resp.status if resp else None, "title": page.title()}
        finally:
            ctx.close()


def classify(platform: str, seen: dict) -> tuple[str, str]:
    """(state, reason) for the page the signed-in URL ended on."""
    final = str(seen.get("url") or "")
    parts = urlsplit(final)
    host, path = (parts.hostname or "").lower(), parts.path or "/"
    title = str(seen.get("title") or "")
    on_site = host == HOST[platform] or host.endswith("." + HOST[platform])
    if on_site and (LOGIN_PATH.search(path) or host == "login." + HOST[platform]
                    or (platform == "indeed" and re.match(r"/(?:auth|account/login)(?:/|$)", path, re.I))):
        return "expired", f"{SITE[platform]} sent the saved session to its sign-in page"
    if on_site and (CHALLENGE_PATH.search(path) or CHALLENGE_TITLE.search(title)):
        return "challenge", f"{SITE[platform]} wants to check that it is you"
    status = seen.get("status")
    if isinstance(status, int) and status >= 400:
        return "unknown", f"{SITE[platform]} answered HTTP {status}"
    if "access denied" in title.lower():
        return "unknown", f"{SITE[platform]} denied access from this network"
    if not on_site:
        return "unknown", f"{SITE[platform]} did not load its own page"
    if not SIGNED_IN_PATH[platform].search(path):
        return "unknown", f"{SITE[platform]} opened a page that does not show whether you are signed in"
    return "ok", "signed in"


# ---------------------------------------------------------------- what is known about each sign-in
def _evidence(platform: str) -> dict:
    ev = core.kv_get(f"board_session:{platform}")
    if isinstance(ev, dict):
        return ev
    old = core.kv_get(f"session_check:{platform}")  # a check made before this record existed
    if isinstance(old, dict) and old.get("state") in ("ok", "expired"):
        at = float(old.get("checked_at") or 0)
        return {"state": old["state"], "last_checked": at, **({"last_ok": at} if old["state"] == "ok" else {})}
    return {}


def _note(platform: str, **changes) -> None:
    core.kv_set(f"board_session:{platform}", {**_evidence(platform), **changes})


def _forget_cached(platform: str) -> None:
    with core.db() as c:
        c.execute("DELETE FROM kv WHERE key IN (?,?)", (f"session_check:{platform}", _ping_key(platform)))


def record_sign_in(platform: str, now=time.time) -> None:
    """The owner finished signing in: the only thing that ends "sign in again". Waiting work continues (resume_pending)."""
    if platform not in SITE:
        return
    t = float(now())
    ev = _evidence(platform)
    _forget_cached(platform)
    core.kv_set(f"board_session:{platform}", {"state": "ok", "last_signed_in": t, "last_ok": t, "last_checked": t,
                                              "created": ev.get("created") or t, "waiting": ev.get("waiting") or 0})
    core.kv_set(f"board_session:resume:{platform}", t)


def record_use(platform: str, now=time.time) -> None:
    """A run just used the signed-in site successfully, which proves the session as well as a check does."""
    try:
        if platform in SITE:
            t = float(now())
            _note(platform, state="ok", last_ok=t, last_checked=t, note="")
            if core.kv_get(_ping_key(platform), 0):
                core.kv_set(_ping_key(platform), 0)
    except Exception:  # noqa: BLE001 - bookkeeping must never break a run
        pass


def doubt(platform: str) -> None:
    """A run met the site's sign-in page: forget the cached check, so the next gate looks again before anyone is told."""
    with core.db() as c:
        c.execute("DELETE FROM kv WHERE key=?", (f"session_check:{platform}",))


def forget(platform: str) -> None:
    """The owner removed this sign-in from the server."""
    _forget_cached(platform)
    with core.db() as c:
        c.execute("DELETE FROM kv WHERE key IN (?,?)", (f"board_session:{platform}", f"board_session:resume:{platform}"))


def _cookie(platform: str, since: float = 0) -> str:
    import login_helper
    d, names = _profile_dir(platform), login_helper.SIGNED_IN[platform]
    return "yes" if login_helper.has_cookie(d, names, since=since) else login_helper.cookie_state(d, names, since)


def _ended(platform: str, ev: dict) -> bool:
    """The site ended this session and no newer sign-in was stored since."""
    return ev.get("state") == "expired" and _cookie(platform, float(ev.get("last_checked") or 0)) == "no"


def has_session(platform: str) -> bool:
    """A sign-in is saved and, as far as we know, the site has not ended it."""
    stored = _cookie(platform)
    ev = _evidence(platform)
    if stored == "unreadable":  # a browser is using it right now
        return ev.get("state") != "expired" and bool(ev.get("last_ok"))
    return stored == "yes" and not _ended(platform, ev)


# ---------------------------------------------------------------- the check
def check(platform: str, profile: dict | None = None, open_page=None, now=time.time, force: bool = False) -> dict:
    if platform not in SITE:
        raise ValueError("platform must be linkedin, naukri or indeed")
    t = float(now())
    fp = _fingerprint(platform)
    key = f"session_check:{platform}"
    cached = None if force else core.kv_get(key)
    if (isinstance(cached, dict) and cached.get("fp") == fp and cached.get("state") in ("ok", "expired", "missing", "challenge")
            and 0 <= t - float(cached.get("checked_at") or 0)
            < (CHALLENGE_CACHE_SEC if cached["state"] == "challenge" else CACHE_SEC)):
        return {k: cached[k] for k in ("platform", "state", "reason", "checked_at")}
    stored = _cookie(platform)
    if stored == "no":
        state, reason = "missing", f"No saved {SITE[platform]} sign-in"
    elif stored == "unreadable":
        state, reason = "unknown", f"The {SITE[platform]} browser is busy"
    else:
        for last_try in (False, True):  # one stray redirect must not cost the owner a new sign-in
            try:
                state, reason = classify(platform, (open_page or _open_page)(platform, SIGNED_IN_PAGE[platform]))
            except Exception as exc:  # noqa: BLE001 - network error, timeout, locked profile: say unknown, never guess
                state, reason = "unknown", f"Could not reach {SITE[platform]} ({type(exc).__name__})"
            if state != "expired" or last_try:
                break
    out = {"platform": platform, "state": state, "reason": reason, "checked_at": t}
    if state != "unknown":  # an outage must not hide an expiry for 6 hours
        # Fingerprint read after the visit: loading the signed-in page refreshes the cookies itself.
        core.kv_set(key, {**out, "fp": _fingerprint(platform)})
    done = float(now())
    if state == "ok":
        _note(platform, state="ok", last_ok=done, last_checked=done, note="")
    elif state == "unknown":
        _note(platform, last_tried=done, note=reason)  # the last proven state stays
    elif state != "missing":
        _note(platform, state=state, last_checked=done, note="")
    return out


def _ping_key(platform: str) -> str:
    return f"session_check:ping:{platform}"


def _ping(platform: str, state: str, profile: dict | None, now=time.time) -> None:
    """One reminder per ended sign-in. A plain notification, not an attention request: no browser is waiting for the
    owner here, and its link would open an empty window. The sign-in window is opened from the app."""
    try:
        if core.kv_get(_ping_key(platform), 0):
            return
        import notify
        site = SITE[platform]
        what = {"challenge": f"{site} wants to check that it is you.",
                "missing": f"There is no saved {site} sign-in."}.get(state, f"{site} ended the saved sign-in.")
        effect = ("Indeed searches go on without it." if platform == "indeed" else
                  f"{site} applications wait and continue after you sign in.")
        if notify.push(profile if profile is not None else core.load_profile(), f"Sign in to {site} again",
                       f"{what} Only you can renew it: open More > Site logins in the app and tap {site}. {effect}",
                       kind="site_login"):
            core.kv_set(_ping_key(platform), now())
    except Exception:  # noqa: BLE001 - a failed alert must never break the run
        pass


def _react(platform: str, state: str, profile: dict | None, now=time.time) -> bool:
    if state in ("expired", "missing", "challenge"):
        _ping(platform, state, profile, now=now)
        return False
    if state == "ok" and core.kv_get(_ping_key(platform), 0):
        core.kv_set(_ping_key(platform), 0)  # a working sign-in re-arms the alert for the next expiry
    return True


def ensure(platform: str, profile: dict | None = None, **kw) -> bool:
    """False when the saved session is expired or missing or the site wants the owner (who is reminded once until the
    sign-in works again). True when it works, and also when it could not be checked (unknown): the run then goes ahead."""
    return _react(platform, check(platform, profile, **kw)["state"], profile, now=kw.get("now", time.time))


def gate(platform: str, profile: dict | None = None) -> bool:
    """The check used by autopilot / selected_apply. A platform that was never linked (no profile directory) is
    left to the existing per-job cookie check, which reports it without opening a browser."""
    if platform not in SITE or not _profile_dir(platform).is_dir():
        return True
    try:
        return ensure(platform, profile)
    except Exception:  # noqa: BLE001 - the check is a convenience; it must never stop a run by crashing
        return True


# ---------------------------------------------------------------- keeping sign-ins alive, continuing after a new one
def refresh_due(now=time.time) -> str:
    """Start one background check of a sign-in that no run proved for REFRESH_SEC. -> the platform, or "". Naukri is
    not visited by every run and Indeed by none, so without this their state was days old. Never while the site has
    paused us for anything but a sign-in, never on top of a run that uses the same browser profile."""
    import autopilot
    import browser_runtime
    if autopilot.stopped():
        return ""
    t = float(now())
    for platform in SITE:
        ev = _evidence(platform)
        if (not _profile_dir(platform).is_dir()
                or t - max(float(ev.get(k) or 0) for k in ("last_checked", "last_tried")) < REFRESH_SEC
                or _ended(platform, ev)):  # only the owner can renew it; a newer sign-in is looked at
            continue
        paused = autopilot.platform_blocked(platform)
        if paused and autopilot.pause_kind(paused) != "login":
            continue
        kind = f"session-check-{platform}"
        if core.running_conflict(kind):
            continue
        _note(platform, last_tried=t)
        if _cookie(platform) == "no":
            continue
        core.spawn(kind, [core.PY, str(core.ROOT / "hub" / "session_check.py"), platform], core.ROOT,
                   {"PYTHONUNBUFFERED": "1",
                    "PLAYWRIGHT_BROWSERS_PATH": browser_runtime.subprocess_browsers_path(core.ROOT)}, True,
                   {"platform": platform})
        return platform
    return ""


def work_waits(platform: str) -> None:
    """A live run skipped this platform only because of its sign-in: continue it after the owner signed in."""
    _note(platform, waiting=time.time())


def _stopped_jobs(platform: str, waiting: bool) -> list[int]:
    """Jobs that stopped only for this sign-in, then (when a whole run was skipped for it) the best ready ones."""
    import selected_apply
    since = datetime.fromtimestamp(time.time() - RESUME_DAYS * 86400, timezone.utc)
    ids = []
    with core.db() as db:
        rows = [dict(r) for r in db.execute(
            "SELECT t.job_id,t.state,t.result,t.updated_at FROM application_tasks t JOIN jobs j ON j.id=t.job_id "
            "WHERE t.method=? AND t.dry_run=0 AND t.state IN ('login_required','cancelled') AND j.status='scored' "
            "AND t.id=(SELECT MAX(id) FROM application_tasks WHERE job_id=t.job_id) ORDER BY j.score DESC,t.id DESC", (platform,))]
        ready = [dict(r) for r in db.execute("SELECT * FROM jobs WHERE status='scored' ORDER BY score DESC,id DESC LIMIT 500")
                 ] if waiting else []
    for r in rows:
        try:
            result = json.loads(r["result"] or "{}")
            at = datetime.fromisoformat(r["updated_at"])
        except (TypeError, ValueError):
            continue
        if (not isinstance(result, dict) or result.get("submission_attempted") is not False
                or (at if at.tzinfo else at.astimezone()) < since
                or (r["state"] == "cancelled" and result.get("reason") != "Platform on cooldown")):
            continue
        ids.append(r["job_id"])
    for job in ready:
        try:
            if selected_apply.route(job)["application_method"] == platform and job.get("apply_type") != "external":
                ids.append(job["id"])
        except ValueError:
            continue
    return list(dict.fromkeys(ids))[:RESUME_MAX]


RESUME_TRIES = 6


def resume_pending(now=time.time) -> dict:
    """Continue the applications that waited for a sign-in the owner just finished. Runs in the API process, a few
    seconds after the sign-in. Goes through the normal queue, so STOP, the daily cap, the live switch and every
    duplicate check apply, and nothing goes live that the profile keeps as a preview. -> {platform: result}."""
    import autopilot
    import selected_apply
    out = {}
    for platform in ("linkedin", "naukri"):
        key = f"board_session:resume:{platform}"
        flag = core.kv_get(key)
        if not flag or autopilot.stopped() or autopilot.platform_blocked(platform):  # STOP or a pause: continue after it
            continue
        plan = flag if isinstance(flag, dict) else {"tries": 0, "after": 0}  # a sign-in stores its time
        if float(plan["after"]) > now():
            continue
        # The next try is planned before this one: a start that fails, or a process that ends, is repeated, not at once.
        mine = json.dumps({"tries": int(plan["tries"]) + 1, "after": now() + 60 * (int(plan["tries"]) + 1)})
        with core.db() as c:
            if not c.execute("UPDATE kv SET value=? WHERE key=? AND value=?", (mine, key, json.dumps(flag))).rowcount:
                continue  # another process took it
        waiting = time.time() - float(_evidence(platform).get("waiting") or 0) < RESUME_DAYS * 86400
        profile = core.load_profile()
        if not selected_apply.dry_mode(None, profile):
            # The owner's autopilot limit for this board holds here too: 0 = none, null = no limit.
            ids = _stopped_jobs(platform, waiting)[:core.run_limit(autopilot.cfg(profile)["apply_limits"].get(platform))]
            if plan.get("ids"):  # the ones that a limit kept back last time
                ids = [i for i in ids if i in plan["ids"]]
            if ids:
                try:
                    out[platform] = selected_apply.enqueue(profile, ids, False)
                    selected_apply.continued_by_app(out[platform])
                except Exception as exc:  # noqa: BLE001 - planned again above
                    print(f"{platform}: continuing after the sign-in failed ({type(exc).__name__})", flush=True)
                    if int(plan["tries"]) + 1 < RESUME_TRIES:
                        continue
                else:
                    kept = selected_apply.limited_jobs(out[platform]) or (ids if out[platform].get("error") and not out[platform].get("skipped") else [])
                    if kept:  # a limit, or a refusal of the whole selection: it passes, so the jobs keep their place
                        later = json.dumps({"tries": int(plan["tries"]), "after": now() + selected_apply.CONTINUE_PAUSE_SEC, "ids": kept})
                        with core.db() as c:
                            c.execute("UPDATE kv SET value=? WHERE key=? AND value=?", (later, key, mine))
                        continue
                    print(f"{platform}: continuing {len(ids)} application(s) after the sign-in", flush=True)
        _note(platform, waiting=0)
        with core.db() as c:
            c.execute("DELETE FROM kv WHERE key=? AND value=?", (key, mine))  # a newer sign-in keeps its own
    return out


# ---------------------------------------------------------------- what the app shows
def _iso(t) -> str:
    return datetime.fromtimestamp(float(t), timezone.utc).astimezone().isoformat(timespec="seconds") if t else ""


def _day(t) -> str:
    d = datetime.fromtimestamp(float(t))
    return f"{d.day} {d:%b %Y}"


def _board_row(platform: str, t: float) -> dict:
    site, ev, stored = SITE[platform], _evidence(platform), _cookie(platform)
    proven = max(float(ev.get("last_ok") or 0), float(ev.get("last_signed_in") or 0))
    known = bool(proven or stored == "yes" or ev.get("created"))
    renew = "Only you can renew it by signing in."
    if stored == "no":
        state = "needs_sign_in"
        detail = f"The saved {site} sign-in is no longer there. {renew}" if known else f"You have not signed in to {site} yet."
    elif ev.get("state") == "expired" and (stored == "unreadable" or _ended(platform, ev)):
        state, detail = "needs_sign_in", f"{site} ended this sign-in. {renew}"
    elif ev.get("state") == "expired":  # a newer cookie is stored, but every proof is older than the end of that session
        state, detail = "saved", "A newer sign-in is saved, but it has not been checked yet."
    elif ev.get("state") == "challenge":
        state = "unknown"
        detail = f"{site} wants to check that it is you. Tap Sign in and finish the check on its page."
    elif proven and t - proven < PROVEN_SEC:
        state, detail = "signed_in", f"{site} accepted this sign-in the last time it was used."
    elif stored == "unreadable" and not proven:
        state, detail = "unknown", f"The {site} browser is busy. Look again in a few minutes."
    else:
        state = "saved"
        detail = f"A sign-in is saved. It last worked on {_day(proven)}." if proven else \
            "A sign-in is saved, but it has not been checked yet."
    if ev.get("note") and state in ("signed_in", "saved"):
        detail += f" The latest check could not finish: {ev['note'][:1].lower() + ev['note'][1:] if not ev['note'].startswith(site) else ev['note']}."
    return {"host": HOST[platform], "status": "confirmed" if known else "pending",
            "created": _iso(ev.get("created") or ev.get("last_signed_in")), "label": site, "kind": "board",
            "source": "signed_in_by_you", "state": state, "last_signed_in": _iso(ev.get("last_signed_in")),
            "last_checked": _iso(ev.get("last_checked")), "detail": detail, "can_sign_in": True}


def board_accounts(now=time.time) -> list[dict]:
    """The LinkedIn, Naukri and Indeed rows of GET /api/v1/site-accounts. Reads saved facts only: opens no browser, and
    returns no email, cookie name or value."""
    t = float(now())
    return [_board_row(p, t) for p in SITE]


def main(platform: str) -> int:
    if platform not in SITE:
        print("usage: session_check.py linkedin|naukri|indeed", flush=True)
        return 2
    with core.profile_lock(_profile_dir(platform)):
        r = check(platform, force=True)
    _react(platform, r["state"], None)
    print(f"{SITE[platform]}: {r['state']} ({r['reason']})", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
