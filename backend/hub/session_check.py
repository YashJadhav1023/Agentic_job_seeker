"""Is the saved LinkedIn / Naukri sign-in still valid? Checked before a platform run so an expired session is found
once, up front, instead of as a "login" outcome on every job.

The check opens the saved browser profile (.profiles/<platform>) headless and only visits the platform's signed-in
page: it never types, clicks, signs in or gets past anything. States:
  ok       the signed-in page loaded on the platform's own site
  expired  the site sent us to its login / authwall / checkpoint page
  missing  no saved session (no profile, or no sign-in cookie in it)
  unknown  network error, timeout, 5xx / 429, or the browser could not start: not the user's problem, no ping
Results (except unknown) are cached in kv for 6 hours, and the cache is dropped as soon as the saved cookies change
(a new sign-in). Nothing from the session (cookies, page content) is logged or stored.
"""
from __future__ import annotations

import re
import time
from urllib.parse import urlsplit

import core

CACHE_SEC = 6 * 3600
PING_EVERY_SEC = 6 * 3600  # while a sign-in stays expired, remind the user at most this often
SITE = {"linkedin": "LinkedIn", "naukri": "Naukri"}
HOST = {"linkedin": "linkedin.com", "naukri": "naukri.com"}
SIGNED_IN_PAGE = {"linkedin": "https://www.linkedin.com/feed/", "naukri": "https://www.naukri.com/mnjuser/homepage"}
SIGN_IN_URL = {"linkedin": "https://www.linkedin.com/login", "naukri": "https://www.naukri.com/nlogin/login"}
LOGIN_PATH = re.compile(r"/(?:authwall|checkpoint|login|signin|signup|nlogin)(?:[/.?#]|$)", re.I)


def _profile_dir(platform: str):
    return core.ROOT / ".profiles" / platform


def _fingerprint(platform: str) -> list:
    """Sizes and mtimes of the saved cookie stores: changes when the user signs in again."""
    d = _profile_dir(platform)
    out = []
    for f in (d / "Default" / "Network" / "Cookies", d / "Default" / "Cookies", core.ROOT / ".profiles" / f"{platform}_state.json"):
        try:
            st = f.stat()
            out.append([f.name, st.st_size, st.st_mtime_ns])
        except OSError:
            out.append([f.name, 0, 0])
    return out


def _open_page(platform: str, url: str, timeout_ms: int = 30000) -> dict:
    """Load `url` in the saved profile. -> {url, status, title} of where the page ended up.
    Naukri answers a headless browser with "Access Denied", so on the server display it is opened visible, the
    same setting the real Naukri runs use (selected_apply.BrowserExecutor)."""
    import os
    import browser_runtime
    from playwright.sync_api import sync_playwright
    headless = not (platform == "naukri" and os.environ.get("DISPLAY"))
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
    host = (parts.hostname or "").lower()
    on_site = host == HOST[platform] or host.endswith("." + HOST[platform])
    if on_site and (LOGIN_PATH.search(parts.path or "/") or (platform == "naukri" and "nlogin" in final.lower())):
        return "expired", f"{SITE[platform]} sent the saved session to its sign-in page"
    status = seen.get("status")
    if isinstance(status, int) and (status >= 500 or status in (401, 403, 429)):
        return "unknown", f"{SITE[platform]} answered HTTP {status}"
    if "access denied" in str(seen.get("title") or "").lower():
        return "unknown", f"{SITE[platform]} denied access from this network"
    if not on_site:
        return "unknown", f"{SITE[platform]} did not load its own page"
    return "ok", "signed in"


def check(platform: str, profile: dict | None = None, open_page=None, now=time.time) -> dict:
    if platform not in SITE:
        raise ValueError("platform must be linkedin or naukri")
    import login_helper
    t = float(now())
    fp = _fingerprint(platform)
    key = f"session_check:{platform}"
    cached = core.kv_get(key)
    if (isinstance(cached, dict) and cached.get("fp") == fp and cached.get("state") in ("ok", "expired", "missing")
            and 0 <= t - float(cached.get("checked_at") or 0) < CACHE_SEC):
        return {k: cached[k] for k in ("platform", "state", "reason", "checked_at")}
    d = _profile_dir(platform)
    if not d.is_dir() or not login_helper.has_cookie(d, login_helper.SIGNED_IN[platform]):
        state, reason = "missing", f"No saved {SITE[platform]} sign-in"
    else:
        try:
            state, reason = classify(platform, (open_page or _open_page)(platform, SIGNED_IN_PAGE[platform]))
        except Exception as exc:  # noqa: BLE001 - network error, timeout, locked profile: say unknown, never guess
            state, reason = "unknown", f"Could not reach {SITE[platform]} ({type(exc).__name__})"
    out = {"platform": platform, "state": state, "reason": reason, "checked_at": t}
    if state != "unknown":  # an outage must not hide an expiry for 6 hours
        # Fingerprint read after the visit: loading the signed-in page refreshes the cookies itself.
        core.kv_set(key, {**out, "fp": _fingerprint(platform)})
    return out


def _ping_key(platform: str) -> str:
    return f"session_check:ping:{platform}"


def _ping(platform: str, reason: str, profile: dict | None, now=time.time) -> None:
    """One open login request per platform, and at most one per PING_EVERY_SEC while the sign-in stays broken;
    attention.request sends the phone notification."""
    try:
        import attention
        if any(r["kind"] == "login" and r["site"] == SITE[platform] for r in attention.pending()):
            return
        if now() - float(core.kv_get(_ping_key(platform), 0) or 0) < PING_EVERY_SEC:
            return
        attention.request("login", SITE[platform], SIGN_IN_URL[platform],
                          f"{reason}. Sign in to {SITE[platform]} again from the app; runs skip it until then.",
                          profile=profile)
        core.kv_set(_ping_key(platform), now())
    except Exception:  # noqa: BLE001 - a failed alert must never break the run
        pass


def ensure(platform: str, profile: dict | None = None, **kw) -> bool:
    """False when the saved session is expired or missing (and the user is asked to sign in again, at most once per
    PING_EVERY_SEC). True when it works, and also when it could not be checked (unknown): the run then goes ahead."""
    r = check(platform, profile, **kw)
    if r["state"] in ("expired", "missing"):
        _ping(platform, r["reason"], profile, now=kw.get("now", time.time))
        return False
    if r["state"] == "ok" and core.kv_get(_ping_key(platform), 0):
        core.kv_set(_ping_key(platform), 0)  # a working sign-in re-arms the alert for the next expiry
    return True


def gate(platform: str, profile: dict | None = None) -> bool:
    """The check used by autopilot / selected_apply. A platform that was never linked (no profile directory) is
    left to the existing per-job cookie check, which reports it without opening a browser."""
    if platform not in SITE or not _profile_dir(platform).is_dir():
        return True
    try:
        return ensure(platform, profile)
    except Exception:  # noqa: BLE001 - the check is a convenience; it must never stop a run by crashing
        return True
