"""Accounts the bot creates on company career sites (Workday, Greenhouse, SuccessFactors, ...): one generated password per
host, stored in the secrets volume (0600) so the next application on the same site signs in instead of signing up.

Passwords never leave this module except to fill the site's own password field: no logs, no tool results, no DB rows."""
from __future__ import annotations

import errno
import json
import os
import secrets
import string
import sys
import tempfile
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import core

FILE = "site_accounts.json"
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
    f = _path()
    if not f.exists():
        return {}
    if sys.platform != "win32" and f.stat().st_mode & 0o077:
        raise PermissionError(f"{f} must be private (chmod 600)")
    try:
        return json.loads(f.read_text() or "{}")
    except ValueError:
        return {}


def _save(data: dict) -> None:
    f = _path()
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
    """-> {"email", "password", "created"} or None. A pending password (sign-up not confirmed) is not returned."""
    acct = _load().get(_key(host))
    return None if not acct or acct.get("pending") else acct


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
        if old.get("pending") and old.get("owner", _owner()) != _owner():
            try:
                fresh = datetime.now(timezone.utc) - datetime.fromisoformat(old["created"]) < timedelta(minutes=PENDING_MINUTES)
            except (KeyError, TypeError, ValueError):
                fresh = False
            if fresh:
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
            "host": host,
            "status": "pending" if acct.get("pending") else "confirmed",
            "created": str(acct.get("created") or ""),
        })
    return out
