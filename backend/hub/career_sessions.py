"""Persist non-board career-portal cookies across career lanes (career, career-2, career-board).

Stored in the secrets volume (0600) under a file lock. Job-board and Google/OAuth cookies are
strictly excluded so this helper only shares employer career-portal sessions.

Many portals (Workday, Avature) keep the sign-in in a session cookie, which Chromium drops when the browser closes, so
the owner had to sign in again on every run. Those cookies are kept too, but only for the exact host of a site whose
sign-in was seen to work (site_accounts.signed_in), never for a host that several employers share, and for
SESSION_DAYS at most. The site itself still decides how long the session lives.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit

import core
import site_accounts

FILE = "career_cookies.json"
SESSION_DAYS = 7
_META = ("session_site", "saved_at")  # our own fields on a kept session cookie; Playwright never sees them
_seen_at = 0.0  # when this process last read or wrote the shared session cookies
_EXCLUDED_SUFFIXES = (
    "linkedin.com",
    "naukri.com",
    "indeed.com",
    "glassdoor.com",
    "glassdoor.co.in",
    "foundit.in",
    "monster.com",
    "shine.com",
    "timesjobs.com",
    "instahyre.com",
    "wellfound.com",
    "ziprecruiter.com",
    "lnkd.in",
    "licdn.com",
    "naukrigulf.com",
    "linkedin.cn",
    "google.com",
    "googleapis.com",
    "gstatic.com",
    "googleusercontent.com",
    "youtube.com",
)


def _path() -> Path:
    return Path(core.SECRETS) / FILE


def _lock():
    return site_accounts.file_lock(_path().with_name(FILE + ".lock"), 15)


def _is_excluded_domain(domain: str) -> bool:
    import career_apply_select

    host = (domain or "").strip().lower().lstrip(".").rstrip(".")
    if not host:
        return True
    if career_apply_select.BOARD_RX.search(host):
        return True
    return any(host == suffix or host.endswith("." + suffix) for suffix in _EXCLUDED_SUFFIXES)


def _host(value: str) -> str:
    return (value or "").strip().lower().strip(".")


def _valid_session_cookie(cookie: dict, now: float) -> bool:
    """A session cookie this module kept: tied to its exact site and not older than SESSION_DAYS."""
    if not isinstance(cookie, dict) or not cookie.get("name") or cookie.get("value") is None:
        return False
    site = _host(str(cookie.get("session_site") or ""))
    if not site or _host(str(cookie.get("domain") or "")) != site or _is_excluded_domain(site):
        return False
    try:
        age = now - float(cookie.get("saved_at") or 0)
    except (TypeError, ValueError):
        return False
    return -300 < age < SESSION_DAYS * 86400


def _valid_cookie(cookie: dict, now: float) -> bool:
    if not isinstance(cookie, dict):
        return False
    name = cookie.get("name")
    value = cookie.get("value")
    domain = cookie.get("domain")
    if not name or value is None or not domain or _is_excluded_domain(str(domain)):
        return False
    expires = cookie.get("expires", -1)
    try:
        exp_f = float(expires)
    except (TypeError, ValueError):
        return False
    # Persist only cookies with a real future expiry so expired/transient tokens do not linger.
    return exp_f > now


def _cookie_key(cookie: dict) -> tuple[str, str, str]:
    return (
        str(cookie.get("domain") or "").lower(),
        str(cookie.get("path") or "/"),
        str(cookie.get("name") or ""),
    )


def _load() -> list[dict]:
    f = _path()
    if not f.exists():
        return []
    if sys.platform != "win32" and f.stat().st_mode & 0o077:
        raise PermissionError(f"{f} must be private (chmod 600)")
    try:
        raw = json.loads(f.read_text(encoding="utf-8") or "[]")
    except ValueError:
        return []
    now = time.time()
    return [c for c in raw if _valid_cookie(c, now) or _valid_session_cookie(c, now)] if isinstance(raw, list) else []


def _save(cookies: list[dict]) -> None:
    f = _path()
    f.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=f.parent, prefix=".cck-")
    try:
        os.chmod(tmp, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(cookies, fh)
        os.replace(tmp, f)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def load_into(context) -> int:
    """Add saved valid career-portal cookies into a Playwright BrowserContext."""
    global _seen_at
    cookies = [{k: v for k, v in c.items() if k not in _META} for c in _load()]
    _seen_at = time.time()
    if not cookies:
        return 0
    added = 0
    try:
        context.add_cookies(cookies)
        return len(cookies)
    except Exception:  # noqa: BLE001 - fall back to per-cookie so one rejected cookie cannot drop the rest
        for cookie in cookies:
            try:
                context.add_cookies([cookie])
                added += 1
            except Exception as exc:  # noqa: BLE001
                print(f"[career_sessions] skipped cookie: {type(exc).__name__}", flush=True)
                continue
    return added


def _matches_target(domain: str, target_host: str) -> bool:
    import career_apply_browser

    d = (domain or "").strip().lower().lstrip(".").rstrip(".")
    h = (target_host or "").strip().lower().lstrip(".").rstrip(".").removeprefix("www.")
    if not d or not h:
        return False
    if d in career_apply_browser._MULTI_TENANT_DOMAINS or h in career_apply_browser._MULTI_TENANT_DOMAINS:
        return False
    if d == h:
        return True
    reg_h = career_apply_browser._registrable_domain(h)
    if not reg_h:
        # Multi-tenant/ATS host (e.g. acme.myworkdayjobs.com): exact host match only.
        return False
    # Owned domain only: never match parent multi-tenant suffixes or sibling subdomains.
    return d == reg_h or (d.endswith("." + reg_h) and h.endswith("." + d))


def _session_site(target_url: str) -> str:
    """The exact host whose session cookies may be kept for this page, or ""."""
    key = site_accounts.site_key(target_url)
    if not key or "/" in key or not site_accounts.signed_in(target_url):  # "/": a host several employers share
        return ""
    host = _host(urlsplit(target_url).hostname or "")
    import career_apply_browser
    return "" if host in career_apply_browser._MULTI_TENANT_DOMAINS else host


def forget_session(url: str) -> int:
    """The site asked for a sign-in again: drop its dead session cookies. Those another lane saved after this process
    last looked belong to a newer sign-in and stay."""
    key = site_accounts.site_key(url)
    if not key or "/" in key:
        return 0
    with _lock():
        kept, cookies = [], _load()
        for c in cookies:
            site = str(c.get("session_site") or "").removeprefix("www.")
            if site != key or float(c.get("saved_at") or 0) > _seen_at:
                kept.append(c)
        if len(kept) != len(cookies):
            _save(kept)
    return len(cookies) - len(kept)


def save_from(context, target_url: str = "") -> int:
    """Merge valid cookies from `context` into the shared career cookie store: persistent ones of the target site, and
    session cookies of a signed-in employer host."""
    global _seen_at
    try:
        raw = context.cookies()
    except Exception as exc:  # noqa: BLE001
        print(f"[career_sessions] could not read cookies: {type(exc).__name__}", flush=True)
        return 0
    target_host = ""
    if target_url:
        try:
            target_host = (urlsplit(str(target_url)).hostname or "").lower()
        except ValueError:
            target_host = ""
    now = time.time()
    fresh = [
        c for c in (raw or [])
        if _valid_cookie(c, now) and _matches_target(str(c.get("domain") or ""), target_host)
    ]
    site = _session_site(str(target_url or ""))
    session = [
        {**c, "session_site": site, "saved_at": now} for c in (raw or [])
        if site and isinstance(c, dict) and float(c.get("expires", -1) or -1) < 0
        and _host(str(c.get("domain") or "")) == site and _valid_session_cookie({**c, "session_site": site, "saved_at": now}, now)
    ]
    fresh += session
    if not fresh:
        return 0
    with _lock():
        # This browser is signed in right now: its session cookies replace every older one of the same host.
        merged = {_cookie_key(c): c for c in _load() if not session or c.get("session_site") != site}
        for c in fresh:
            merged[_cookie_key(c)] = c
        _save(list(merged.values()))
        _seen_at = time.time()
    return len(fresh)
