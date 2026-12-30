"""Accounts the bot creates on company career sites (Workday, Greenhouse, SuccessFactors, ...): one generated password per
host (per employer on a shared portal host), stored in the secrets volume (0600) so the next application on the same site
signs in instead of signing up.

Passwords never leave this module except to fill the site's own password field: no logs, no tool results, no DB rows."""
from __future__ import annotations

import errno
import json
import os
import re
import secrets
import string
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import core

FILE = "site_accounts.json"
SESSIONS_FILE = "site_sessions.json"  # when each site last accepted a sign-in; never a password, email or cookie
RECENT_DAYS = 7  # a sign-in proven longer ago is shown as "saved", not "signed_in"
SYMBOLS = "!@#$%"
PENDING_MINUTES = 30  # another lane's sign-up on the same host is left alone this long


class SignUpInProgress(RuntimeError):
    """Another lane is signing up on this host; its pending password must not be replaced."""


class AccountExists(SignUpInProgress):
    """Another lane confirmed an account on this host after this lane looked (N12): sign in with it instead."""


@contextmanager
def file_lock(path: Path, timeout: float):
    """Exclusive lock on `path` across processes and threads; TimeoutError after `timeout` s (0: one try)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = path.open("a+b", buffering=0)
    locked = False
    try:
        if handle.tell() == 0:
            try:
                handle.write(b"\0")
            except PermissionError:
                pass
        deadline = time.monotonic() + max(0.0, timeout)
        while True:
            try:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                locked = True
                break
            except OSError as exc:
                if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"{path.name} is busy") from exc
                time.sleep(0.025)
        yield
    finally:
        try:
            if locked:
                handle.seek(0)
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        finally:
            handle.close()


def _store_lock():
    """L8: one read-modify-write of the account store at a time, across company lanes."""
    return file_lock(_path().with_name(FILE + ".lock"), 30)


def _owner() -> str:
    return f"{os.getpid()}:{threading.get_ident()}"


def _path() -> Path:
    return Path(core.SECRETS) / FILE


def _key(host: str) -> str:
    h = (host or "").strip().lower()
    return h[4:] if h.startswith("www.") else h


def _load() -> dict:
    return _read_private(_path())


def _read_private(f: Path) -> dict:
    if not f.exists():
        return {}
    if sys.platform != "win32" and f.stat().st_mode & 0o077:
        raise PermissionError(f"{f} must be private (chmod 600)")
    try:
        data = json.loads(f.read_text() or "{}")
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict) -> None:
    _write_private(_path(), data)


def _write_private(f: Path, data: dict) -> None:
    f.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=f.parent, prefix=".acct-")
    try:
        os.chmod(tmp, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(data, fh)
        os.replace(tmp, f)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _password(simple: bool) -> str:
    classes = [string.ascii_uppercase, string.ascii_lowercase, string.digits] + ([] if simple else [SYMBOLS])
    size = 14 if simple else 16
    alphabet = "".join(classes)
    chars = [secrets.choice(c) for c in classes] + [secrets.choice(alphabet) for _ in range(size - len(classes))]
    secrets.SystemRandom().shuffle(chars)
    return "".join(chars)


def get(host: str) -> dict | None:
    """-> {"email", "password", "created"} or None. A pending password (sign-up not confirmed) and a password the site
    refused are not returned."""
    acct = _load().get(_key(host))
    return None if not acct or acct.get("pending") or acct.get("password_rejected") else acct


def _other_lane_signing_up(acct: dict) -> bool:
    """A pending claim made by another lane less than PENDING_MINUTES ago."""
    if not acct.get("pending") or acct.get("owner", _owner()) == _owner():
        return False
    created = _when(acct.get("created"))
    return bool(created) and datetime.now(timezone.utc) - created < timedelta(minutes=PENDING_MINUTES)


def create(host: str, email: str, simple: bool = False, pending: bool = False) -> str:
    """New password for `host` (saved before it is typed anywhere). simple=True: letters and digits only, 14 chars,
    for sites that reject symbols. pending=True: kept, but get() ignores it until confirm() (the sign-up went through).
    Raises SignUpInProgress while another lane's sign-up on the same host is pending (L8), and AccountExists when a
    pending sign-up finds a confirmed account: the caller looked before another lane confirmed it (N12), and that
    lane's saved password must not be replaced."""
    with _store_lock():
        data = _load()
        old = data.get(_key(host)) or {}
        if pending and old and not old.get("pending"):
            raise AccountExists(f"an account on {_key(host)} was confirmed meanwhile")
        if _other_lane_signing_up(old):
            raise SignUpInProgress(f"another sign-up on {_key(host)} is in progress")
        pw = _password(simple)
        data[_key(host)] = {"email": email, "password": pw, "created": core.now_iso(),
                            **({"pending": True, "owner": _owner()} if pending else {})}
        _save(data)
    return pw


def pending(host: str) -> bool:
    """An unconfirmed registration must never be used as a saved login."""
    return bool((_load().get(_key(host)) or {}).get("pending"))


def release_unsent(host: str, password: str) -> bool:
    """Release only this exact reservation when no submit control was clicked."""
    with _store_lock():
        data = _load()
        key = _key(host)
        acct = data.get(key) or {}
        if (not acct.get("pending") or acct.get("owner") != _owner()
                or not password or acct.get("password") != password):
            return False
        del data[key]
        _save(data)
        return True


def confirm(host: str) -> bool:
    """The site accepted the sign-up: later runs sign in with this password. Only the lane that saved the pending
    password confirms it (N12): False when the pending claim is another lane's (it replaced a stale claim)."""
    with _store_lock():
        data = _load()
        acct = data.get(_key(host))
        if not acct or not acct.get("pending"):
            return False
        if acct.get("owner", _owner()) != _owner():
            return False
        acct.pop("pending", None)
        acct.pop("owner", None)
        _save(data)
        return True


def hosts() -> list:
    """Sites with a saved account (names only)."""
    return sorted(_load())


def status_list() -> list[dict]:
    """Read-only account metadata (host, status, created). Never exposes email, password, or owner."""
    data = _load()
    out = []
    for host in sorted(data):
        acct = data.get(host) or {}
        out.append({
            "host": host.partition("/")[0],
            "status": "pending" if acct.get("pending") else "confirmed",
            "created": str(acct.get("created") or ""),
        })
    return out


# ---------------------------------------------------------------- which sites are signed in
# Tenants of these portals share one host, so the host alone does not name the employer: it is in the path or the query.
_SHARED_PATH_RX = re.compile(
    r"^(?:(?:(?:jobs|careers)\.)?smartrecruiters\.com|jobs\.jobvite\.com|ats\.rippling\.com|jobs\.gem\.com|"
    r"(?:job-)?boards(?:\.eu)?\.greenhouse\.io|jobs(?:\.eu)?\.lever\.co|jobs\.ashbyhq\.com|apply\.workable\.com|"
    r"recruiting\d*\.ultipro\.(?:com|ca)|myjobs\.adp\.com|recruiting\.paylocity\.com|(?:[a-z0-9-]+\.)?dayforcehcm\.com|"
    r"join\.com)$")
# Path parts of those portals that come before the employer's name.
_PATH_NOISE_RX = re.compile(
    r"[a-z]{2}[-_][a-z]{2}|\d+|[0-9a-f-]{32,36}|careers?|compan(?:y|ies)|recruiting|candidateportal|oneclick-ui|embed|"
    r"job_app|jobs?|j|details|all|search|login|sign-?in|account")
_SHARED_QUERY = (
    (re.compile(r"(?:^|\.)(?:successfactors|sapsf)\.(?:com|eu)$"), "company"),
    (re.compile(r"(?:^|\.)brassring\.com$"), "partnerid"),
    (re.compile(r"^workforcenow(?:\.cloud)?\.adp\.com$"), "cid"),
    (re.compile(r"^app\.eightfold\.ai$"), "domain"),
    (re.compile(r"\.tbe\.taleo\.net$"), "org"),
)
_SHARED_WORKDAY_RX = re.compile(r"(?:^|\.)myworkdaysite\.com$")
# Subdomains that name a service, not an employer: login.acme.com and careers.acme.com are one employer, but
# acme.portal.com and beta.portal.com are two, also on a portal this app does not know.
_SERVICE_SUBDOMAIN_RX = re.compile(
    r"(?:www|my|id|hr|sso|auth|log-?in|sign-?in|accounts?|secure|portal|apply|application|careers?|jobs?|recruit(?:ing|ment)?|"
    r"talent|candidates?|hiring|work|profile)(?:-[a-z0-9]{1,4}|\d{1,3})*")
# A sign-in page of these belongs to an identity provider, not to an employer.
_IDENTITY_SUFFIXES = ("microsoftonline.com", "live.com", "okta.com", "oktapreview.com", "auth0.com", "onelogin.com",
                      "apple.com", "facebook.com", "github.com")
# Portals where an application is only possible inside a candidate account.
_ACCOUNT_PORTALS = ("workday", "avature", "taleo", "successfactors")


def _when(value) -> datetime | None:
    try:
        t = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=timezone.utc)


def site_key(url: str) -> str:
    """The exact employer site of a page: its host, or "host/tenant" on a portal host shared by several employers.
    "" for job boards, Google, identity providers, and a shared portal page that does not name its employer."""
    import career_sessions
    try:
        u = urlsplit(str(url or ""))
        host = _key((u.hostname or "").rstrip("."))
    except ValueError:
        return ""
    if u.scheme not in ("http", "https") or not host or career_sessions._is_excluded_domain(host):
        return ""
    if any(host == s or host.endswith("." + s) for s in _IDENTITY_SUFFIXES):
        return ""
    parts = [p.lower() for p in u.path.split("/") if p]
    param = next((name for rx, name in _SHARED_QUERY if rx.search(host)), "")
    if param:
        tenants = {v.strip().lower() for k, vals in parse_qs(u.query).items() if k.lower() == param for v in vals}
        tenant = tenants.pop() if len(tenants) == 1 else ""
    elif _SHARED_WORKDAY_RX.search(host):
        tenant = parts[parts.index("recruiting") + 1] if "recruiting" in parts[:-1] else ""
    elif _SHARED_PATH_RX.match(host):
        tenant = next((p for p in parts if not _PATH_NOISE_RX.fullmatch(p)), "")
    else:
        return host
    return f"{host}/{tenant}" if re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,80}", tenant) else ""


def account_key(url: str, host: str) -> str:
    """Where the account for this page is stored: per employer on a shared portal host. With the host alone, one
    employer's password was typed at another, and only the first employer on such a portal could ever get an account."""
    key = site_key(url)
    return key if key.partition("/")[0] == _key(host) else _key(host)


def _same_employer(a: str, b: str, both: bool) -> bool:
    """Two different sites of one employer's own domain. both=False: one of them may have any other name, for a sign-in
    that went from one to the other in the same tab."""
    import career_apply_browser
    reg = career_apply_browser._registrable_domain(a)
    if not reg or "/" in a or "/" in b or reg != career_apply_browser._registrable_domain(b):
        return False
    return (all if both else any)(h == reg or _SERVICE_SUBDOMAIN_RX.fullmatch(h[:-len(reg) - 1]) for h in (a, b))


def _signed_in_site(wall_url: str, page_url: str) -> str:
    """The site a finished sign-in belongs to: where the browser is now, when that is the site that asked. A sign-in
    that ended on an unrelated site proves nothing about it."""
    now_at, wall = site_key(page_url), site_key(wall_url or page_url)
    if not now_at or now_at == wall:
        return now_at
    if not wall:  # the wall was an identity provider, or a shared portal page without its employer: accept only the former
        try:
            host = (urlsplit(str(wall_url)).hostname or "").lower()
        except ValueError:
            return ""
        return now_at if any(host == s or host.endswith("." + s) for s in _IDENTITY_SUFFIXES) else ""
    return now_at if _same_employer(now_at, wall, both=False) else ""


def _sessions_path() -> Path:
    return Path(core.SECRETS) / SESSIONS_FILE


def _load_sessions() -> dict:
    data = _read_private(_sessions_path())
    sites = data.get("sites")
    data["sites"] = {k: v for k, v in sites.items() if isinstance(v, dict)} if isinstance(sites, dict) else {}
    return data


def _confirm_by_owner(acct: dict) -> bool:
    """The owner is signed in on the site of this pending sign-up, so the account exists. Whether it still has the
    password saved here is not known (the owner may have reset it): it gets one try, see reject_password(). A sign-up
    another lane is doing right now is left to that lane."""
    if not acct.get("pending") or _other_lane_signing_up(acct):
        return False
    acct.pop("pending", None)
    acct.pop("owner", None)
    if not acct.get("password_rejected"):
        acct["password_unproven"] = True
    return True


def _known(key: str, *stores: dict) -> str:
    """`key`, or the one known site of the same employer domain (login.acme.com for careers.acme.com)."""
    if not key or any(key in s for s in stores):
        return key
    same = {k for s in stores for k in s if _same_employer(k, key, both=True)}
    return same.pop() if len(same) == 1 else key


def _source(acct: dict | None, by_owner: bool) -> str:
    # A sign-up still pending beside the owner's sign-in is not the account the owner used.
    if acct and not acct.get("password_rejected") and not (by_owner and acct.get("pending")):
        return "created_by_app"
    return "signed_in_by_you" if by_owner else "created_by_app"


def record_sign_in(page_url: str, wall_url: str = "", by_owner: bool = True, company: str = "") -> str:
    """The program saw the sign-in wall go away on this site. Confirms this site's own pending sign-up, whichever
    process or thread made it. -> the site key, or "" when the page is not the site that asked."""
    key = _signed_in_site(wall_url, page_url)
    if not key:
        return ""
    now = core.now_iso()
    with _store_lock():
        data = _load()
        acct = data.get(key)
        if by_owner and acct and _confirm_by_owner(acct):
            _save(data)
        sess = _load_sessions()
        rec = sess["sites"].get(key) or {}
        source = _source(acct, by_owner)
        if not by_owner and rec.get("source"):
            source = rec["source"]
        rec.update(state="signed_in", last_signed_in=now, last_checked=now, source=source,
                   created=rec.get("created") or now)
        rec.pop("evidence", None)
        if company:
            rec["company"] = str(company).strip()[:60]
        sess["sites"][key] = rec
        _write_private(_sessions_path(), sess)
    return key


def mark_needs_sign_in(url: str) -> bool:
    """The site asked for a sign-in again: a session saved for it no longer works. Only for sites already known."""
    key = site_key(url)
    if not key:
        return False
    with _store_lock():
        data, sess = _load(), _load_sessions()
        key = _known(key, data, sess["sites"])
        acct, rec = data.get(key), sess["sites"].get(key)
        if rec is None and (not acct or acct.get("pending")):
            return False
        rec = rec or {"source": _source(acct, False), "created": str(acct.get("created") or "")}
        rec.update(state="needs_sign_in", last_checked=core.now_iso())
        sess["sites"][key] = rec
        _write_private(_sessions_path(), sess)
    return True


def note_application(url: str) -> bool:
    """An application was confirmed on a portal that needs a candidate account: its session worked just now. A site this
    app does not know yet is added only when the owner finished a sign-in request for it: the page can be too slow for
    that sign-in to be seen at once."""
    import ats
    key = site_key(url)
    if not key or ats.detect(url) not in _ACCOUNT_PORTALS:
        return False
    with _store_lock():
        data = _load()
        acct = data.get(key)
        sess = _load_sessions()
        rec = sess["sites"].get(key)
        if rec is None and not acct:
            at, company = _past_evidence()[0].get(key, (None, ""))
            if not at or not _recent(at.isoformat(), 1):
                return False
            rec = {"source": "signed_in_by_you", "created": at.isoformat(timespec="seconds"),
                   "last_signed_in": at.isoformat(timespec="seconds"), **({"company": company[:60]} if company else {})}
        if acct and _confirm_by_owner(acct):
            _save(data)
        rec = rec or {"source": _source(acct, True), "created": str((acct or {}).get("created") or "")}
        rec.update(state="signed_in", last_checked=core.now_iso())
        rec.pop("evidence", None)
        sess["sites"][key] = rec
        _write_private(_sessions_path(), sess)
    return True


def owner_managed(url: str) -> bool:
    """The owner has an account here that this app has no working password for: never sign up a second one."""
    key = site_key(url)
    if not key:
        return False
    data, sites = _load(), _load_sessions()["sites"]
    key = _known(key, data, sites)
    acct = data.get(key)
    if acct and not acct.get("password_rejected"):
        return False
    return bool(acct) or (sites.get(key) or {}).get("source") == "signed_in_by_you"


def prove_password(host: str, password: str) -> None:
    """The site accepted this saved password."""
    _set_password_flag(host, password, None)


def reject_password(host: str, password: str) -> None:
    """The site refused this saved password (the owner changed it, or had an account already). It is never typed
    again, so repeated failed sign-ins cannot lock the owner's account."""
    _set_password_flag(host, password, "password_rejected")


def _set_password_flag(host: str, password: str, flag: str | None) -> None:
    with _store_lock():
        data = _load()
        acct = data.get(_key(host))
        if not acct or not password or acct.get("password") != password:
            return
        if not flag and not acct.get("password_unproven"):
            return
        acct.pop("password_unproven", None)
        if flag:
            acct[flag] = True
        _save(data)


def signed_in(url: str) -> bool:
    """A sign-in on exactly this site was proven recently and no wall was met since."""
    rec = _load_sessions()["sites"].get(site_key(url) or "-") or {}
    return rec.get("state") == "signed_in" and _recent(rec.get("last_checked"))


def _recent(value, days: float = RECENT_DAYS) -> bool:
    t = _when(value)
    return bool(t) and datetime.now(timezone.utc) - t < timedelta(days=days)


# ---------------------------------------------------------------- one-time backfill
def _past_evidence() -> tuple[dict, dict]:
    """-> ({site: (finished_at, company)} of finished sign-in requests, {site: at} of confirmed applications)."""
    logins, applied = {}, {}
    with core.db() as c:
        if c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='attention'").fetchone():
            for r in c.execute("SELECT url,job,resolved_at,created FROM attention WHERE kind='login' AND status='done' "
                               "ORDER BY id"):
                key = site_key(r["url"])
                at = _when(r["resolved_at"])
                if not at and r["created"]:
                    at = datetime.fromtimestamp(float(r["created"]), timezone.utc)
                if key and at:
                    logins[key] = (at, str(r["job"] or "").rpartition(" @ ")[2].strip())
        for r in c.execute("SELECT target_url,updated_at,result FROM application_tasks WHERE dry_run=0 AND state='applied' "
                           "ORDER BY id"):
            try:
                result = json.loads(r["result"] or "{}")
            except ValueError:
                continue
            if not isinstance(result, dict) or result.get("submission_confirmed") is not True:
                continue
            key, at = site_key(result.get("verified_url") or r["target_url"]), _when(r["updated_at"])
            if key and at:
                applied[key] = at
    return logins, applied


def backfill_once() -> bool:
    """Sign-ins finished before this version were never recorded. Adds them once, as "saved": nothing proves that such
    a session still works. A finished request is the owner's word; an application confirmed afterwards supports it."""
    if _load_sessions().get("backfilled"):
        return False
    logins, applied = _past_evidence()
    with _store_lock():
        sess = _load_sessions()
        if sess.get("backfilled"):
            return False
        data, changed = _load(), False
        for key in sorted(set(logins) | set(applied)):
            acct = data.get(key)
            if key in sess["sites"] or (key not in logins and not (acct or {}).get("pending")):
                continue  # an application alone needs no account on most sites
            at, company = logins.get(key, (None, ""))
            app_at = applied.get(key)
            created = _when((acct or {}).get("created"))
            if acct and acct.get("pending"):
                proof = max((t for t in (at, app_at) if t), default=None)
                if created and proof and proof >= created:
                    changed = _confirm_by_owner(acct) or changed
                elif at is None:
                    continue
            confirmed = bool(app_at and at and app_at >= at)
            sess["sites"][key] = {
                "state": "saved", "source": _source(acct, True), "created": (created or at or app_at).isoformat(timespec="seconds"),
                "last_signed_in": at.isoformat(timespec="seconds") if confirmed else "",
                "last_checked": app_at.isoformat(timespec="seconds") if app_at else "",
                "evidence": at.isoformat(timespec="seconds") if at else "",
                **({"company": company[:60]} if company else {})}
        if changed:
            _save(data)
        sess["backfilled"] = core.now_iso()
        _write_private(_sessions_path(), sess)
    return True


# ---------------------------------------------------------------- what the app shows
def _label(key: str, company: str = "") -> str:
    """A name a person recognises: "Nextracker (Workday)"."""
    import ats
    from ats import portals
    host, _, tenant = key.partition("/")
    kind = ats.detect("https://" + host + "/")
    if not kind and _SHARED_WORKDAY_RX.search(host):
        kind = "workday"
    portal = portals.DISPLAY_NAMES.get(kind or "", "")
    if company:
        name = company
    else:
        labels = [p for p in host.split(".") if not _SERVICE_SUBDOMAIN_RX.fullmatch(p)]
        raw = re.sub(r"^(?:careers?|jobs?|recruiting)-", "", tenant or (labels[0] if labels else host))
        if re.fullmatch(r"[\d.]+", host) or tenant.isdigit():  # an address or a portal's customer number is no name
            raw = host
        name = raw.upper() if len(raw) <= 3 else raw.replace("-", " ").replace("_", " ").title()
    return f"{name} ({portal})" if portal and portal.lower() not in name.lower() else name


def _day(value) -> str:
    t = _when(value)
    return f"{t.day} {t:%b %Y}" if t else ""


def _employer_row(key: str, acct: dict | None, rec: dict | None) -> dict:
    acct, rec = acct or {}, rec or {}
    pending_only = bool(acct.get("pending")) and not rec
    source = rec.get("source") or "created_by_app"
    own = source == "signed_in_by_you" or bool(acct.get("password_rejected"))
    if rec.get("state") == "needs_sign_in":
        state = "needs_sign_in"
        detail = "This site asked for a sign-in again. Only you can renew it: the app will open the site for you when an application needs it."
    elif pending_only:
        state = "unfinished"
        detail = ("This site says you already have an account. Sign in with it when an application asks."
                  if acct.get("password_rejected") else
                  "The sign-up was started but never finished. The app will ask you to finish it when an application needs this site.")
    elif rec.get("state") == "signed_in" and _recent(rec.get("last_checked")):
        state = "signed_in"
        detail = "The last application got past the sign-in here. The site can end the session at any time."
    else:
        state = "saved"
        if own:
            ended = "If the site asks again, only you can sign in."
        elif acct.get("password_unproven"):
            ended = "The app tries its saved login once. If the site refuses it, only you can sign in."
        else:
            ended = "The app signs in with it when an application needs it."
        if rec.get("evidence"):
            proof = " and an application went through" if rec.get("last_signed_in") else ""
            detail = f"You finished a sign-in request here on {_day(rec['evidence'])}{proof}. The session has not been checked since. {ended}"
        else:
            detail = f"You have an account here, but the session was not checked recently. {ended}"
    host = key.partition("/")[0]
    return {"host": host, "status": "pending" if pending_only else "confirmed",
            "created": str(acct.get("created") or rec.get("created") or ""),
            "label": _label(key, str(rec.get("company") or "")), "kind": "employer", "source": source, "state": state,
            "last_signed_in": str(rec.get("last_signed_in") or ""), "last_checked": str(rec.get("last_checked") or ""),
            "detail": detail, "can_sign_in": False}  # an employer site opens only while an application waits on it


def employer_overview() -> list[dict]:
    try:
        backfill_once()
    except Exception as exc:  # noqa: BLE001 - old evidence is a convenience; it is tried again on the next request
        print(f"[site_accounts] backfill skipped: {type(exc).__name__}", flush=True)
    data, sites = _load(), _load_sessions()["sites"]
    rows = [_employer_row(k, data.get(k), sites.get(k)) for k in set(data) | set(sites)]
    order = {"needs_sign_in": 0, "signed_in": 1, "saved": 2, "unfinished": 3}
    return sorted(rows, key=lambda r: (order.get(r["state"], 9), r["label"].lower(), r["host"]))
