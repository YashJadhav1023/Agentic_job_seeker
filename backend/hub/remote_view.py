"""Lightweight in-app remote browser bridge for human-help pages (login / CAPTCHA).

Replaces the need to pinch-zoom a noVNC desktop on Android for Playwright attention waits:
- Runs inside the worker's existing Playwright thread (zero extra browsers, zero extra RAM,
  no extra Python/Flutter dependencies, no exposed CDP port).
- Only captures JPEG frames while the app is actively polling (`viewer.ts` touched within 10 s).
- While a viewer is active Chromium pushes a frame when the page changes (Page.startScreencast), so a still page costs
  no capture work; single screenshots cover what the stream misses and give a sharper picture once the page is quiet.
- `tick.nap(seconds)` replaces the plain sleep of the wait loop: it applies input within ~20 ms of its arrival.
- All IPC files live under `core.RUNS / "remote_view" / f"attn-{rid}"` (0700 dir, 0600 files),
  guarded by a shared non-unlinked lock file so late API calls can never recreate a cleaned-up
  session directory.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import math
import os
import re
import shutil
import secrets
import tempfile
import threading
import time
import uuid
from collections import OrderedDict, deque
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote, urlsplit

import core
import keys
import site_accounts

VIEWER_ACTIVE_SEC = 10.0
ACTIVE_POLL_SEC = 0.35
ACTIVE_NAP_SEC = 0.7  # with tick.nap: how often the caller checks its own page state while the owner works
STALE_SESSION_SEC = 3600.0
MAX_TEXT_LEN = 500
MAX_QUEUE_BYTES = 64 * 1024  # always holds one full batch (20 x 500 characters)
MAX_BATCH = 20
MAX_SEQ = 2**53
MAX_WAIT_MS = 10_000
RATE_PER_SEC, RATE_BURST = 30.0, 90.0  # input commands per session
SEQ_KEEP_SEC = 120.0  # a resent batch is recognised for this long
# Sent as X-Remote-Features: the app hides what an older server does not list.
FEATURES = ("wait_ms", "quality", "batch", "seq", "dblclick", "longpress", "drag", "scroll", "paste", "clear",
            "forward", "shortcuts", "create_account")
CREATE_ACCOUNT = "create_account"  # the owner's "I have no account here, create one for me"
_create_hooks: dict[int, object] = {}  # request id -> what to run on that tap; only while its session offers it
ALLOWED_KEYS = frozenset({
    "Enter",
    "Backspace",
    "Tab",
    "Escape",
    "ArrowUp",
    "ArrowDown",
    "ArrowLeft",
    "ArrowRight",
    "Space",
    "Delete",
    "Home",
    "End",
    "PageUp",
    "PageDown",
    "Shift+Tab",
    "Ctrl+A",
    "Ctrl+Z",
})
_PLAYWRIGHT_KEYS = {"Space": " ", "Ctrl+A": "ControlOrMeta+a", "Ctrl+Z": "ControlOrMeta+z"}
ALLOWED_NAV = frozenset({"back", "forward", "reload"})
_POINT_KINDS = frozenset({"click", "dblclick", "longpress"})
_CODE_RX = re.compile(r"[0-9]{4,10}")
_ETAG_RX = re.compile(r"^[0-9a-f]{16}$")
_EMAIL_RX = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_OTP_RX = re.compile(r"\b\d{6,}\b")
_CTRL_RX = re.compile(r"[\x00-\x1f\x7f]+")


def _base_dir() -> Path:
    return Path(core.RUNS) / "remote_view"


def session_dir(rid: int) -> Path:
    if type(rid) is not int or rid <= 0:
        raise ValueError("rid must be a positive integer")
    return _base_dir() / f"attn-{rid}"


def _assert_not_symlink(path: Path) -> None:
    if path.is_symlink():
        raise ValueError("unsafe symlink in remote_view IPC path")


def _tighten_dir(path: Path) -> None:
    _assert_not_symlink(path)
    path.mkdir(mode=0o700, exist_ok=True)
    if os.name != "nt":
        os.chmod(path, 0o700)


def _ensure_base_dir() -> Path:
    runs = Path(core.RUNS)
    runs.mkdir(parents=True, exist_ok=True)
    base = _base_dir()
    _tighten_dir(base)
    return base


def _ensure_dir(rid: int) -> Path:
    _ensure_base_dir()
    d = session_dir(rid)
    _tighten_dir(d)
    return d


@contextmanager
def _ipc_lock(timeout: float = 5.0):
    base = _ensure_base_dir()
    lock = base / ".ipc.lock"
    _assert_not_symlink(lock)
    with site_accounts.file_lock(lock, timeout):
        yield


def _atomic_write(path: Path, data: bytes) -> None:
    _assert_not_symlink(path.parent)
    _tighten_dir(path.parent)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".rv-")
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        elif os.name != "nt":
            os.chmod(tmp, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _safe_url(raw: str) -> str:
    """Keep only scheme://host[:port]/path — strip userinfo, query, and fragment."""
    text = str(raw or "").strip()
    if not text:
        return ""
    try:
        parts = urlsplit(text)
    except ValueError:
        return ""
    if parts.scheme not in ("http", "https") or not parts.hostname:
        return ""
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    if parts.port:
        host = f"{host}:{parts.port}"
    path = parts.path or "/"
    return keys.redact(f"{parts.scheme}://{host}{path}")[:400]


def _safe_title(raw: str) -> str:
    text = _CTRL_RX.sub(" ", str(raw or "")).strip()
    if not text:
        return ""
    text = keys.redact(text)
    text = _EMAIL_RX.sub("[redacted]", text)
    text = _OTP_RX.sub("[code]", text)
    return text[:120]


def _active_marker(d: Path) -> Path:
    return d / "session.active"


def _touch_viewer_locked(d: Path) -> None:
    try:
        if not (d / "viewer.ts").is_symlink():
            os.utime(d / "viewer.ts")  # only its time counts; much cheaper than a new file on every request
            return
    except OSError:
        pass
    _atomic_write(d / "viewer.ts", f"{time.time():.3f}".encode("ascii"))


def touch_viewer(rid: int) -> None:
    with _ipc_lock():
        d = _ensure_dir(rid)
        _touch_viewer_locked(d)


def viewer_active(rid: int, max_age: float = VIEWER_ACTIVE_SEC) -> bool:
    p = session_dir(rid) / "viewer.ts"
    try:
        return (time.time() - p.stat().st_mtime) <= max_age
    except OSError:
        return False


def write_frame(rid: int, jpeg: bytes, *, width: int, height: int, url: str = "", title: str = "") -> str:
    etag = hashlib.sha1(jpeg).hexdigest()[:16]
    meta = {
        "w": max(1, int(width)),
        "h": max(1, int(height)),
        "url": _safe_url(url),
        "title": _safe_title(title),
        "etag": etag,
        "updated": round(time.time(), 3),
    }
    with _ipc_lock():
        d = _ensure_dir(rid)
        frame_name = f"frame-{etag}.jpg"
        _atomic_write(d / frame_name, jpeg)
        _atomic_write(d / "meta.json", json.dumps(meta).encode("utf-8"))
        # Clear the error only after a complete replacement frame is visible.
        error = d / "capture.err"
        if error.exists():
            error.unlink(missing_ok=True)
        for old in d.glob("frame-*.jpg"):
            if old.name != frame_name:
                old.unlink(missing_ok=True)
    return etag


def session_state(rid: int) -> dict[str, str]:
    """Return lightweight status metadata for 204 responses ('waiting', 'starting', 'active')."""
    d = session_dir(rid)
    if not d.exists() or d.is_symlink() or not _active_marker(d).exists():
        return {"state": "waiting", "capture_error": ""}
    err = ""
    err_path = d / "capture.err"
    try:
        if err_path.exists() and not err_path.is_symlink():
            err = err_path.read_text(encoding="utf-8").strip()[:40]
    except OSError:
        err = ""
    has_meta = (d / "meta.json").exists()
    return {"state": "active" if has_meta else "starting", "capture_error": err}


def _set_capture_error(rid: int, code: str) -> None:
    try:
        err_path = session_dir(rid) / "capture.err"
        if not code and not err_path.exists():
            return
        with _ipc_lock():
            d = session_dir(rid)
            if not d.exists() or d.is_symlink() or not _active_marker(d).exists():
                return
            err_path = d / "capture.err"
            if code:
                _atomic_write(err_path, code[:40].encode("ascii", errors="ignore"))
            else:
                err_path.unlink(missing_ok=True)
    except Exception:  # noqa: BLE001 - diagnostic state must never abort the wait
        pass


def view_prefs(q: str | None = "", w: int | None = 0) -> dict:
    """What the viewer asked for; anything unknown means the default."""
    quality = str(q or "").strip().lower()
    width = w if type(w) is int and w > 0 else 0
    return {"q": quality if quality in ("low", "high") else "auto", "w": min(4096, max(320, width)) if width else 0}


def frame_signature(rid: int) -> tuple:
    """Changes whenever read_frame could answer differently. Three stat calls: cheap enough for a waiting request."""
    d = session_dir(rid)
    out = []
    for name in ("session.active", "meta.json", "capture.err"):
        try:
            st = (d / name).stat()
            out.append((st.st_mtime_ns, st.st_ino, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def read_frame(rid: int, *, if_none_match: str = "", prefs: dict | None = None) -> dict | None:
    """Touch viewer heartbeat and return latest frame metadata + bytes (or unchanged marker).

    Returns None when no active session exists or no frame has been written yet.
    """
    with _ipc_lock():
        d = session_dir(rid)
        if not d.exists() or d.is_symlink() or not _active_marker(d).exists():
            return None
        _touch_viewer_locked(d)
        if prefs is not None:
            wanted = json.dumps(prefs, sort_keys=True).encode("ascii")
            try:
                known = (d / "view.json").read_bytes()
            except OSError:
                known = b""
            if known != wanted:
                _atomic_write(d / "view.json", wanted)
        if (d / "capture.err").exists():
            return None  # Even an unchanged ETag must not hide a failed capture.
        meta_path = d / "meta.json"
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(meta, dict):
            return None
        etag = str(meta.get("etag") or "")
        if not _ETAG_RX.match(etag):
            return None
        meta["create_account"] = (d / "create.offer").exists()
        if if_none_match and if_none_match.strip('"') == etag:
            return {"unchanged": True, "meta": meta}
        frame_path = d / f"frame-{etag}.jpg"
        try:
            _assert_not_symlink(frame_path)
            jpeg = frame_path.read_bytes()
        except (OSError, ValueError):
            return None
        return {"unchanged": False, "meta": meta, "jpeg": jpeg}


def _finite_number(value, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("expected numeric coordinate")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError("coordinate must be finite")
    return max(low, min(high, num))


def validate_command(payload: dict) -> dict:
    """Strictly validate an owner input command from the mobile app."""
    if not isinstance(payload, dict):
        raise ValueError("command must be an object")
    kind = str(payload.get("type") or "").strip().lower()

    def frac(name: str) -> float:
        return _finite_number(payload.get(name), 0.0, 1.0)

    def pixels(name: str) -> float:
        return _finite_number(payload.get(name, 0), -2000.0, 2000.0)

    if kind in _POINT_KINDS:
        return {"type": kind, "x": frac("x"), "y": frac("y")}
    if kind == "drag":
        return {"type": "drag", "x": frac("x"), "y": frac("y"), "x2": frac("x2"), "y2": frac("y2")}
    if kind == "wheel":
        return {"type": "wheel", "dx": pixels("dx"), "dy": pixels("dy")}
    if kind == "scroll":
        return {"type": "scroll", "x": frac("x"), "y": frac("y"), "dx": pixels("dx"), "dy": pixels("dy")}
    if kind in ("text", "paste"):
        text = payload.get("text")
        if not isinstance(text, str) or not text or len(text) > MAX_TEXT_LEN:
            raise ValueError(f"text must be 1..{MAX_TEXT_LEN} characters")
        return {"type": kind, "text": text}
    if kind == "clear":
        return {"type": "clear"}
    if kind == "key":
        key = str(payload.get("key") or "")
        if key not in ALLOWED_KEYS:
            raise ValueError("unsupported key")
        return {"type": "key", "key": key}
    if kind == "nav":
        action = str(payload.get("action") or "").strip().lower()
        if action not in ALLOWED_NAV:
            raise ValueError("nav action must be back, forward or reload")
        return {"type": "nav", "action": action}
    if kind == CREATE_ACCOUNT:
        return {"type": CREATE_ACCOUNT}
    raise ValueError("unsupported command type")


def on_create_account(rid: int, hook) -> None:
    """The next session(rid, ...) offers "I have no account here, create one for me" and calls hook() on that tap."""
    _create_hooks[rid] = hook


def google_blocked(url: str) -> bool:
    """Google refuses its sign-in in a browser that a program controls. The app says so instead of trying around it."""
    return (urlsplit(str(url or "")).hostname or "").lower() == "accounts.google.com"


class _InputGuard:
    """Per-session rate limit and memory of accepted batches. In memory only (the API is one process): nothing derived
    from typed text is written to disk, and the digest is keyed with a value that dies with the process."""

    def __init__(self):
        self._lock = threading.Lock()
        self._key = secrets.token_bytes(32)
        self._sessions: OrderedDict = OrderedDict()

    def digest(self, data: bytes) -> bytes:
        return hmac.new(self._key, data, hashlib.sha256).digest()

    def _entry(self, sid) -> dict:
        entry = self._sessions.setdefault(sid, {"tokens": RATE_BURST, "at": time.monotonic(), "seen": OrderedDict()})
        self._sessions.move_to_end(sid)
        while len(self._sessions) > 64:
            self._sessions.popitem(last=False)
        return entry

    def seen(self, sid, seq: int | None, digest: bytes) -> bool:
        if seq is None:
            return False
        with self._lock:
            at = self._entry(sid)["seen"].get((seq, digest))
        return at is not None and time.monotonic() - at < SEQ_KEEP_SEC

    def spend(self, sid, count: int) -> None:
        with self._lock:
            entry, now = self._entry(sid), time.monotonic()
            entry["tokens"] = min(RATE_BURST, entry["tokens"] + (now - entry["at"]) * RATE_PER_SEC)
            entry["at"] = now
            if entry["tokens"] < count:
                raise RuntimeError("too many inputs; try again shortly")
            entry["tokens"] -= count

    def remember(self, sid, seq: int | None, digest: bytes) -> None:
        if seq is None:
            return
        with self._lock:
            seen = self._entry(sid)["seen"]
            seen[(seq, digest)] = time.monotonic()
            while len(seen) > 256:
                seen.popitem(last=False)


_GUARD = _InputGuard()


def _append_locked(d: Path, data: bytes) -> None:
    cmds = d / "cmds.jsonl"
    _assert_not_symlink(cmds)
    try:
        cur_size = cmds.stat().st_size if cmds.exists() else 0
    except OSError:
        cur_size = 0
    if cur_size + len(data) > MAX_QUEUE_BYTES:
        raise RuntimeError("input queue is busy; try again shortly")
    flags = (os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0))
    fd = os.open(cmds, flags, 0o600)
    try:
        if hasattr(os, "fchmod"):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, "ab", closefd=False) as fh:
            fh.write(data)
    except BaseException:
        os.ftruncate(fd, cur_size)  # a half-written batch must not run: the app sends it again
        raise
    finally:
        os.close(fd)


def enqueue_batch(rid: int, commands, seq=None) -> dict:
    """Validate and queue 1..MAX_BATCH commands as one unit, in order. A batch resent with the same seq and the same
    commands (its reply was lost) is acknowledged but not queued again. -> {"commands": [...], "duplicate": bool}

    Raises LookupError if the session has already ended/cleaned up (prevents TOCTOU recreation).
    """
    if not isinstance(commands, list) or not 1 <= len(commands) <= MAX_BATCH:
        raise ValueError(f"commands must be a list of 1..{MAX_BATCH}")
    if seq is not None and (type(seq) is not int or not 0 <= seq <= MAX_SEQ):
        raise ValueError("seq must be a non-negative whole number")
    cmds = [validate_command(c) for c in commands]
    data = "".join(json.dumps(c, ensure_ascii=False) + "\n" for c in cmds).encode("utf-8")
    digest = _GUARD.digest(data)
    with _ipc_lock():
        d = session_dir(rid)
        if not d.exists() or d.is_symlink() or not _active_marker(d).exists():
            raise LookupError("this browser help session is no longer active")
        if any(c["type"] == CREATE_ACCOUNT for c in cmds) and not (d / "create.offer").exists():
            raise ValueError("this sign-in does not offer to create an account")
        _tighten_dir(d)
        _touch_viewer_locked(d)
        sid = str(d)
        if _GUARD.seen(sid, seq, digest):
            return {"commands": cmds, "duplicate": True}
        _GUARD.spend(sid, len(cmds))
        _append_locked(d, data)
        _GUARD.remember(sid, seq, digest)
    return {"commands": cmds, "duplicate": False}


def enqueue_command(rid: int, payload: dict) -> dict:
    """Validate and queue one owner input command for an active session."""
    return enqueue_batch(rid, [payload])["commands"][0]


def drain_commands(rid: int) -> list[dict]:
    if not (session_dir(rid) / "cmds.jsonl").exists():  # asked every few ms: no lock while there is nothing to do
        return []
    with _ipc_lock():
        d = session_dir(rid)
        cmds = d / "cmds.jsonl"
        if not cmds.exists() or cmds.is_symlink():
            return []
        staged = d / f"cmds.{uuid.uuid4().hex}.tmp"
        os.replace(cmds, staged)
    try:
        raw = staged.read_text(encoding="utf-8")
    except OSError:
        return []
    finally:
        staged.unlink(missing_ok=True)
    out = []
    for line in raw.split("\n"):  # not splitlines(): typed text may hold U+2028 and similar
        try:
            parsed = json.loads(line)
            out.append(validate_command(parsed))
        except (ValueError, TypeError):
            continue
    return out


LONG_PRESS_SEC = 0.7


def _viewport(page) -> tuple[int, int]:
    vp = getattr(page, "viewport_size", None)
    if isinstance(vp, dict):
        w, h = int(vp.get("width") or 1280), int(vp.get("height") or 780)
        if w > 0 and h > 0:
            return w, h
    return 1280, 780


def _type_text(page, text: str) -> None:
    # One-digit-per-box code fields move on at each key press; inserting the whole code would leave it in one box.
    if _CODE_RX.fullmatch(text) and hasattr(page.keyboard, "type"):
        page.keyboard.type(text)
    else:
        page.keyboard.insert_text(text)


def apply_command(page, cmd: dict, *, width: int, height: int) -> None:
    kind = cmd["type"]

    def at(xname: str = "x", yname: str = "y") -> tuple[float, float]:
        return (min(max(0.0, cmd[xname] * width), max(0.0, width - 1.0)),
                min(max(0.0, cmd[yname] * height), max(0.0, height - 1.0)))

    if kind == "click":
        page.mouse.click(*at())
    elif kind == "dblclick":
        page.mouse.dblclick(*at())
    elif kind in ("longpress", "drag"):
        page.mouse.move(*at())
        page.mouse.down()
        try:
            if kind == "drag":
                page.mouse.move(*at("x2", "y2"), steps=12)
            else:
                _pump(page, LONG_PRESS_SEC)
        finally:
            page.mouse.up()  # never leave the button held down
    elif kind == "wheel":
        page.mouse.wheel(cmd["dx"], cmd["dy"])
    elif kind == "scroll":
        page.mouse.move(*at())
        page.mouse.wheel(cmd["dx"], cmd["dy"])
    elif kind in ("text", "paste"):
        _type_text(page, cmd["text"])
    elif kind == "clear":
        page.keyboard.press("ControlOrMeta+a")
        page.keyboard.press("Delete")
    elif kind == "key":
        page.keyboard.press(_PLAYWRIGHT_KEYS.get(cmd["key"], cmd["key"]))
    elif kind == "nav":
        if cmd["action"] == "back":
            page.go_back(wait_until="commit", timeout=5000)
        elif cmd["action"] == "forward":
            page.go_forward(wait_until="commit", timeout=5000)
        else:
            page.reload(wait_until="commit", timeout=5000)


def _pump(page, seconds: float) -> None:
    """Wait while Playwright events keep flowing."""
    wait = getattr(page, "wait_for_timeout", None)
    if wait is not None:
        wait(seconds * 1000)
    else:
        time.sleep(seconds)


def _capture_jpeg(page, cdp, *, quality: int = 60, max_width: int = 0) -> bytes | None:
    if cdp is not None:
        try:
            params: dict = {"format": "jpeg", "quality": quality}
            width, height = _viewport(page)
            if max_width and max_width < width:
                view = cdp.send("Page.getLayoutMetrics")["cssVisualViewport"]
                params["clip"] = {"x": view["pageX"], "y": view["pageY"], "width": width, "height": height,
                                  "scale": max_width / width}
            res = cdp.send("Page.captureScreenshot", params)
            data = res.get("data") if isinstance(res, dict) else None
            if isinstance(data, str) and data:
                return base64.b64decode(data)
        except Exception as exc:  # noqa: BLE001 - fall back to Playwright screenshot
            print(f"[remote_view] cdp capture skipped: {type(exc).__name__}", flush=True)
    try:
        return page.screenshot(type="jpeg", quality=quality, timeout=3000)
    except Exception as exc:  # noqa: BLE001 - page may be mid-navigation
        print(f"[remote_view] capture skipped: {type(exc).__name__}", flush=True)
        return None


def _jpeg_size(data: bytes) -> tuple[int, int] | None:
    """(width, height) from the JPEG header, or None."""
    at = 2
    while at + 9 < len(data) and data[at] == 0xFF:
        marker = data[at + 1]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            return int.from_bytes(data[at + 7:at + 9], "big"), int.from_bytes(data[at + 5:at + 7], "big")
        at += 2 + int.from_bytes(data[at + 2:at + 4], "big")
    return None


PREFS_SETTLE_SEC = 5.0  # two viewers with different wishes must not restart the stream on every request
# While the page is moving: (max width, JPEG quality), first step whose frames stay under the byte budget.
_STEPS = ((1280, 55), (960, 50), (800, 45), (640, 40), (480, 35))
_PROFILES = {  # start step, byte budget while moving, quality / max width / byte budget of the picture at rest
    "low": {"start": 2, "fast": 30_000, "sharp": 50, "width": 960, "rest": 70_000},
    "auto": {"start": 1, "fast": 60_000, "sharp": 75, "width": 0, "rest": 160_000},
    "high": {"start": 0, "fast": 120_000, "sharp": 85, "width": 0, "rest": 400_000},
}


class _Stream:
    """Produces frames for one session. All calls happen on the worker's own Playwright thread."""

    def __init__(self, rid: int, page, cdp):
        self.rid, self.page, self.cdp = rid, page, cdp
        self.prefs, self.prefs_sig = view_prefs(), None
        self.prefs_before, self.prefs_at = None, -1e9
        self.step, self.sharp_quality = _PROFILES["auto"]["start"], _PROFILES["auto"]["sharp"]
        self.viewing = False
        self.last_input = self.last_change = -1e9
        self.probe_at = 0.0         # take a screenshot at this time (0: none planned)
        self.shown = ("", "")       # ("cast" | "fast" | "sharp", hash) of the published frame
        self.failed = False
        self.rest_seen: deque = deque(maxlen=4)
        self.held_shot = None
        # screencast
        self.can_cast = cdp is not None and hasattr(cdp, "on")
        self.cast_on = self.cast_seen = False
        self.cast_started = self.last_ack = 0.0
        self.inbox: deque = deque(maxlen=4)
        self.unacked: deque = deque()
        self.recent: deque = deque(maxlen=6)
        self.held = None            # (hash, jpeg, since): a picture shown before, sent again only if it stays
        if self.can_cast:
            try:
                cdp.on("Page.screencastFrame", self._on_cast)
            except Exception:  # noqa: BLE001
                self.can_cast = False

    # -- screencast ---------------------------------------------------------------------------------------------
    def _on_cast(self, event) -> None:
        if isinstance(event, dict):
            self.inbox.append(event.get("data"))
            self.unacked.append(event.get("sessionId"))

    def _limits(self) -> tuple[int, int]:
        width, quality = _STEPS[self.step]
        return (min(width, self.prefs["w"]) if self.prefs["w"] else width), quality

    def _start_cast(self, *, known: tuple = ()) -> None:
        if not self.can_cast:
            return
        self._stop_cast()
        self.recent.extend(known)
        width, quality = self._limits()
        try:
            self.cdp.send("Page.startScreencast", {"format": "jpeg", "quality": quality, "maxWidth": width,
                                                   "maxHeight": 4096})
            self.cast_on, self.cast_seen, self.cast_started = True, False, time.monotonic()
        except Exception as exc:  # noqa: BLE001 - screenshots still work
            self.can_cast = False
            print(f"[remote_view] live stream not available: {type(exc).__name__}", flush=True)

    def _stop_cast(self) -> None:
        if self.cast_on:
            self.cast_on = False
            try:
                self.cdp.send("Page.stopScreencast")
            except Exception:  # noqa: BLE001
                pass
        self.inbox.clear()
        self.unacked.clear()
        self.recent.clear()
        self.held = None

    def _cast_alive(self, now: float) -> bool:
        return self.cast_on and (self.cast_seen or now - self.cast_started < 1.0)

    def _take_cast(self, now: float) -> None:
        since_input = now - self.last_input
        while self.inbox:
            data = self.inbox.popleft()
            if self.inbox:  # an older picture; only the newest matters
                continue
            try:
                jpeg = base64.b64decode(data)
            except (TypeError, ValueError):
                continue
            size, (width, height) = _jpeg_size(jpeg), _viewport(self.page)
            if size and abs(size[0] * height - size[1] * width) > 0.03 * size[1] * width:
                # Not the whole page (a browser window of another size): taps would land beside what the owner sees.
                print("[remote_view] live stream has another shape than the page; using screenshots", flush=True)
                self._stop_cast()
                self.can_cast, self.probe_at = False, now
                return
            self.cast_seen = True
            digest = hashlib.sha1(jpeg).hexdigest()
            self.held = None
            if self.recent and digest == self.recent[-1]:
                continue
            if digest in self.recent and since_input > 1.0:
                self.held = (digest, jpeg, now)  # e.g. a blinking text cursor: not worth a download every half second
                continue
            self._show_cast(digest, jpeg, now)
        if self.held and now - self.held[2] >= 0.8:
            digest, jpeg, _ = self.held
            self.held = None
            self._show_cast(digest, jpeg, now)
        gap = 0.08 if since_input < 2.0 else 0.25 if since_input < 10.0 else 0.5
        if self.unacked and now - self.last_ack >= gap:  # the next picture comes only after this
            self.last_ack = now
            while self.unacked:
                try:
                    self.cdp.send("Page.screencastFrameAck", {"sessionId": self.unacked.popleft()})
                except Exception:  # noqa: BLE001 - the stream was restarted meanwhile
                    self.unacked.clear()

    def _show_cast(self, digest: str, jpeg: bytes, now: float) -> None:
        if digest in self.recent:
            self.recent.remove(digest)
        self.recent.append(digest)
        self.last_change = now
        if self.probe_at and now - self.last_input < 1.0:
            self.probe_at = 0.0  # the stream already shows what the input did
        self._publish("cast", digest, jpeg)
        self._fit(len(jpeg))

    def _fit(self, size: int) -> None:
        budget = _PROFILES[self.prefs["q"]]["fast"]
        step = self.step
        if size > budget:
            step = min(step + 1, len(_STEPS) - 1)
        elif size < budget // 4:
            step = max(step - 1, 0)
        before = self._limits()
        self.step = step
        if self._limits() != before and self.cast_on:
            self._start_cast()

    # -- screenshots --------------------------------------------------------------------------------------------
    def _shoot(self, now: float, *, sharp: bool) -> None:
        """One screenshot. Sharp: the picture of a page at rest. Published only when it differs from what is shown."""
        profile = _PROFILES[self.prefs["q"]]
        if sharp:
            limits = [w for w in (profile["width"], self.prefs["w"]) if w]
            width, quality = (min(limits) if limits else 0), self.sharp_quality
        else:
            width, quality = self._limits()
        # A reduced screenshot briefly redraws the page at another scale, and the stream would report that as a change.
        # Restarting it brings the current picture, which is ignored when it is one already shown.
        paused = tuple(self.recent) if self.cast_on and width and width < _viewport(self.page)[0] else None
        if paused is not None:
            self._stop_cast()
        jpeg = _capture_jpeg(self.page, self.cdp, quality=quality, max_width=width)
        if paused is not None:
            self._start_cast(known=paused)
        if not jpeg:
            if not self.failed:
                _set_capture_error(self.rid, "capture_failed")
            self.failed, self.last_change = True, now
            return
        kind, digest = ("sharp" if sharp else "fast"), hashlib.sha1(jpeg).hexdigest()
        if (kind, digest) == self.shown and not self.failed:
            self.held_shot = None
            return
        if sharp and digest in self.rest_seen and self.shown[0] == "sharp" and not self.failed:
            # A picture shown before, such as the text cursor blinking. The stream reports real changes; without it
            # the picture is sent again once it stays.
            if self._cast_alive(now):
                return
            if not self.held_shot or self.held_shot[0] != digest:
                self.held_shot = (digest, now)
            if now - self.held_shot[1] < 0.8:
                return
            self.last_change = now
        self._publish(kind, digest, jpeg)
        if not sharp:
            self._fit(len(jpeg))
        elif len(jpeg) > profile["rest"]:
            self.sharp_quality = max(40, self.sharp_quality - 15)

    def _publish(self, kind: str, digest: str, jpeg: bytes) -> None:
        width, height = _viewport(self.page)
        try:
            url = str(getattr(self.page, "url", "") or "")
            title = str(self.page.title() or "") if hasattr(self.page, "title") else ""
        except Exception:  # noqa: BLE001
            url, title = "", ""
        try:
            write_frame(self.rid, jpeg, width=width, height=height, url=url, title=title)
        except (OSError, TimeoutError) as exc:  # the next look tries again
            self.shown, self.last_change, self.probe_at = ("", ""), time.monotonic(), time.monotonic() + 0.1
            print(f"[remote_view] frame not saved: {type(exc).__name__}", flush=True)
            return
        self.shown, self.failed, self.held_shot = (kind, digest), False, None
        if kind != "sharp":
            self.rest_seen.clear()
        self.rest_seen.append(digest)

    # -- driving ------------------------------------------------------------------------------------------------
    def _load_prefs(self) -> bool:
        path = session_dir(self.rid) / "view.json"
        try:
            sig = path.stat().st_mtime_ns
            if sig == self.prefs_sig:
                return False
            raw = json.loads(path.read_text(encoding="ascii"))
            prefs = view_prefs(raw.get("q"), raw.get("w"))
        except (OSError, ValueError, AttributeError):
            return False
        now = time.monotonic()
        if prefs != self.prefs and prefs == self.prefs_before and now - self.prefs_at < PREFS_SETTLE_SEC:
            return False  # looked at again until it has settled
        self.prefs_sig = sig
        if prefs == self.prefs:
            return False
        self.prefs_before, self.prefs_at, self.prefs = self.prefs, now, prefs
        self.step, self.sharp_quality = _PROFILES[prefs["q"]]["start"], _PROFILES[prefs["q"]]["sharp"]
        return True

    def input_applied(self) -> None:
        self.last_input = time.monotonic()
        self._look_soon()

    def _look_soon(self) -> None:
        """The stream usually has the new picture in under 100 ms; without it take one at once."""
        now = time.monotonic()
        self.probe_at = now + (0.25 if self._cast_alive(now) else 0.0)

    def start_viewing(self) -> None:
        self.viewing = True
        self._load_prefs()
        self._start_cast()
        self._look_soon()  # the stored frame can be minutes old

    def stop_viewing(self) -> None:
        if self.viewing:
            self.viewing = False
            self._stop_cast()

    def step_once(self) -> None:
        """Publish whatever is due now. Cheap when nothing is."""
        now = time.monotonic()
        if self._load_prefs():
            self._start_cast()
            self.probe_at = now
        if self.cast_on:
            self._take_cast(now)
        quiet = now - max(self.last_change, self.last_input)
        resting = quiet >= 0.9
        if self.probe_at and now >= self.probe_at:
            self.probe_at = 0.0
            self._shoot(now, sharp=resting or (self.shown[0] == "sharp" and self._cast_alive(now)))
        elif resting and self.shown[0] != "sharp":
            self.probe_at = 0.0
            self._shoot(now, sharp=True)
        if not self.probe_at:
            now = time.monotonic()
            if self.failed:
                delay = 0.5
            elif self._cast_alive(now):
                delay = 5.0  # only a safety check: the stream reports changes itself
            else:
                delay = 0.15 if quiet < 1.0 else 0.35 if quiet < 5.0 else 1.0
            self.probe_at = now + delay


def cleanup(rid: int) -> None:
    try:
        with _ipc_lock():
            shutil.rmtree(session_dir(rid), ignore_errors=True)
    except Exception as exc:  # noqa: BLE001
        print(f"[remote_view] cleanup skipped: {type(exc).__name__}", flush=True)


def sweep_stale(max_age_sec: float = STALE_SESSION_SEC) -> int:
    """Remove leftover `attn-*` directories after hard crashes or OOM kills."""
    removed = 0
    cutoff = time.time() - max_age_sec
    try:
        with _ipc_lock():
            base = _base_dir()
            if not base.exists() or base.is_symlink():
                return 0
            for child in base.iterdir():
                if not child.name.startswith("attn-") or child.is_symlink():
                    continue
                try:
                    if child.stat().st_mtime < cutoff:
                        shutil.rmtree(child, ignore_errors=True)
                        removed += 1
                except OSError:
                    continue
    except Exception as exc:  # noqa: BLE001
        print(f"[remote_view] sweep skipped: {type(exc).__name__}", flush=True)
    return removed


def feature_headers() -> dict[str, str]:
    return {"Cache-Control": "no-store", "X-Remote-Features": ",".join(FEATURES)}


def frame_headers(meta: dict) -> dict[str, str]:
    etag = str(meta.get("etag") or "")
    headers = {
        **feature_headers(),
        "X-Page-Width": str(meta.get("w") or 1280),
        "X-Page-Height": str(meta.get("h") or 780),
        "X-Page-Url": quote(str(meta.get("url") or ""), safe=":/?=&%-._~"),
        "X-Page-Title": quote(str(meta.get("title") or ""), safe=" -._~"),
    }
    if meta.get("create_account"):
        headers["X-Sign-In-Options"] = CREATE_ACCOUNT
    if google_blocked(str(meta.get("url") or "")):
        headers["X-Page-Note"] = "google_sign_in_blocked"
    if etag:
        headers["ETag"] = f'"{etag}"'
    return headers


def open_popup(page):
    """The newest window the page opened and that is still open (a "Sign in with ..." window), or None."""
    try:
        for p in reversed(page.context.pages):
            if p is not page and not p.is_closed() and p.opener() == page:
                return p
    except Exception:  # noqa: BLE001 - a page that is closing
        pass
    return None


@contextmanager
def session(rid: int, page):
    """Context manager yielding a `tick()` callable for `attention.wait`; `tick.nap(seconds)` is its serving sleep."""
    sweep_stale()
    create = _create_hooks.pop(rid, None)
    with _ipc_lock():
        d = _ensure_dir(rid)
        if create is not None:
            _atomic_write(d / "create.offer", b"1")
        _atomic_write(_active_marker(d), f"{time.time():.3f}".encode("ascii"))

    def attach(target):
        try:
            ctx = getattr(target, "context", None)
            return ctx.new_cdp_session(target) if ctx is not None and hasattr(ctx, "new_cdp_session") else None
        except Exception:  # noqa: BLE001 - fallback to page.screenshot
            return None

    def release(cdp) -> None:
        if cdp is None:
            return
        try:
            cdp.detach()
        except Exception as exc:  # noqa: BLE001
            print(f"[remote_view] cdp detach skipped: {type(exc).__name__}", flush=True)

    main, popups = page, [p for p in [open_popup(page)] if p is not None]

    def opened(window) -> None:
        popups.append(window)
    try:
        page.on("popup", opened)
    except Exception:  # noqa: BLE001 - no events: only the page itself is shown
        pass
    cdp = attach(page)
    stream = _Stream(rid, page, cdp)

    def follow() -> None:
        """Show the window a sign-in through another site opened, and the page again once that window has closed."""
        nonlocal page, cdp, stream
        if not popups:
            return
        popups[:] = [p for p in popups if not p.is_closed()]
        target = popups[-1] if popups else main
        if target is page:
            return
        try:
            stream.stop_viewing()
        except Exception as exc:  # noqa: BLE001 - its window is gone
            print(f"[remote_view] old window skipped: {type(exc).__name__}", flush=True)
        release(cdp)
        page, cdp = target, attach(target)
        stream = _Stream(rid, page, cdp)

    def apply_pending() -> None:
        follow()
        cmds = drain_commands(rid)
        width, height = _viewport(page)
        for cmd in cmds:
            try:
                if cmd["type"] == CREATE_ACCOUNT:
                    if create is not None:
                        create()
                    continue
                apply_command(page, cmd, width=width, height=height)
            except Exception as exc:  # noqa: BLE001 - never crash the wait loop on bad click/nav
                print(f"[remote_view] input {cmd['type']} skipped: {type(exc).__name__}", flush=True)
        if cmds:
            stream.input_applied()

    def tick() -> bool:
        """Apply waiting input, then publish what is due. -> is a viewer active?"""
        apply_pending()
        if not viewer_active(rid):
            stream.stop_viewing()
            return False
        if not stream.viewing:
            stream.start_viewing()
        stream.step_once()
        return True

    def nap(seconds: float) -> None:
        """Sleep for the wait loop that keeps serving the viewer; without one it ends as soon as one arrives."""
        end = time.monotonic() + max(0.0, seconds)
        while True:
            left = end - time.monotonic()
            if left <= 0:
                try:
                    apply_pending()  # text sent just before "I'm done" must not be lost
                except Exception as exc:  # noqa: BLE001
                    print(f"[remote_view] input skipped: {type(exc).__name__}", flush=True)
                return
            try:
                active = tick()
            except Exception as exc:  # noqa: BLE001 - a viewer error must never abort the wait
                print(f"[remote_view] view skipped: {type(exc).__name__}", flush=True)
                active = False
            # A closed page raises here, as the caller's own page.wait_for_timeout would.
            _pump(main, min(left, 0.02 if active else 0.25))
            if not active and viewer_active(rid):
                return

    tick.nap = nap

    try:
        # Publish one initial frame immediately so the viewer opens without waiting.
        if not (session_dir(rid) / "viewer.ts").exists():
            stream._shoot(time.monotonic(), sharp=False)
        yield tick
    finally:
        try:
            main.remove_listener("popup", opened)
        except Exception:  # noqa: BLE001 - the listener was never set, or the page is gone
            pass
        stream.stop_viewing()
        release(cdp)
        cleanup(rid)
