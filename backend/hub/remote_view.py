"""Lightweight in-app remote browser bridge for human-help pages (login / CAPTCHA).

Replaces the need to pinch-zoom a noVNC desktop on Android for Playwright attention waits:
- Runs inside the worker's existing Playwright thread (zero extra browsers, zero extra RAM,
  no extra Python/Flutter dependencies, no exposed CDP port).
- Only captures JPEG frames while the app is actively polling (`viewer.ts` touched within 10 s).
- All IPC files live under `core.RUNS / "remote_view" / f"attn-{rid}"` (0700 dir, 0600 files),
  guarded by a shared non-unlinked lock file so late API calls can never recreate a cleaned-up
  session directory.
"""
from __future__ import annotations

import base64
import hashlib
import json
import math
import os
import re
import shutil
import tempfile
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote, urlsplit

import core
import keys
import site_accounts

VIEWER_ACTIVE_SEC = 10.0
ACTIVE_POLL_SEC = 0.35
STALE_SESSION_SEC = 3600.0
MAX_TEXT_LEN = 500
MAX_QUEUE_BYTES = 32 * 1024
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
})
ALLOWED_NAV = frozenset({"back", "reload"})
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


def read_frame(rid: int, *, if_none_match: str = "") -> dict | None:
    """Touch viewer heartbeat and return latest frame metadata + bytes (or unchanged marker).

    Returns None when no active session exists or no frame has been written yet.
    """
    with _ipc_lock():
        d = session_dir(rid)
        if not d.exists() or d.is_symlink() or not _active_marker(d).exists():
            return None
        _touch_viewer_locked(d)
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
    if kind == "click":
        return {
            "type": "click",
            "x": _finite_number(payload.get("x"), 0.0, 1.0),
            "y": _finite_number(payload.get("y"), 0.0, 1.0),
        }
    if kind == "wheel":
        return {
            "type": "wheel",
            "dx": _finite_number(payload.get("dx", 0), -2000.0, 2000.0),
            "dy": _finite_number(payload.get("dy", 0), -2000.0, 2000.0),
        }
    if kind == "text":
        text = payload.get("text")
        if not isinstance(text, str) or not text or len(text) > MAX_TEXT_LEN:
            raise ValueError(f"text must be 1..{MAX_TEXT_LEN} characters")
        return {"type": "text", "text": text}
    if kind == "key":
        key = str(payload.get("key") or "")
        if key not in ALLOWED_KEYS:
            raise ValueError(f"unsupported key: {key}")
        return {"type": "key", "key": key}
    if kind == "nav":
        action = str(payload.get("action") or "").strip().lower()
        if action not in ALLOWED_NAV:
            raise ValueError("nav action must be back or reload")
        return {"type": "nav", "action": action}
    raise ValueError(f"unsupported command type: {kind}")


def enqueue_command(rid: int, payload: dict) -> dict:
    """Validate and queue one owner input command for an active session.

    Raises LookupError if the session has already ended/cleaned up (prevents TOCTOU recreation).
    """
    cmd = validate_command(payload)
    line = (json.dumps(cmd) + "\n").encode("utf-8")
    with _ipc_lock():
        d = session_dir(rid)
        if not d.exists() or d.is_symlink() or not _active_marker(d).exists():
            raise LookupError("this browser help session is no longer active")
        _tighten_dir(d)
        _touch_viewer_locked(d)
        cmds = d / "cmds.jsonl"
        _assert_not_symlink(cmds)
        try:
            cur_size = cmds.stat().st_size if cmds.exists() else 0
        except OSError:
            cur_size = 0
        if cur_size + len(line) > MAX_QUEUE_BYTES:
            raise RuntimeError("input queue is busy; try again shortly")
        flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(cmds, flags, 0o600)
        fh = None
        try:
            if hasattr(os, "fchmod"):
                os.fchmod(fd, 0o600)
            fh = os.fdopen(fd, "ab")
            fh.write(line)
        finally:
            if fh is not None:
                fh.close()
            else:
                os.close(fd)
    return cmd


def drain_commands(rid: int) -> list[dict]:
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
    for line in raw.splitlines():
        try:
            parsed = json.loads(line)
            out.append(validate_command(parsed))
        except (ValueError, TypeError):
            continue
    return out


def _viewport(page) -> tuple[int, int]:
    vp = getattr(page, "viewport_size", None)
    if isinstance(vp, dict):
        w, h = int(vp.get("width") or 1280), int(vp.get("height") or 780)
        if w > 0 and h > 0:
            return w, h
    return 1280, 780


def apply_command(page, cmd: dict, *, width: int, height: int) -> None:
    kind = cmd["type"]
    if kind == "click":
        px = min(max(0.0, cmd["x"] * width), max(0.0, width - 1.0))
        py = min(max(0.0, cmd["y"] * height), max(0.0, height - 1.0))
        page.mouse.click(px, py)
    elif kind == "wheel":
        page.mouse.wheel(cmd["dx"], cmd["dy"])
    elif kind == "text":
        page.keyboard.insert_text(cmd["text"])
    elif kind == "key":
        page.keyboard.press(" " if cmd["key"] == "Space" else cmd["key"])
    elif kind == "nav":
        if cmd["action"] == "back":
            page.go_back(wait_until="commit", timeout=5000)
        else:
            page.reload(wait_until="commit", timeout=5000)


def _capture_jpeg(page, cdp) -> bytes | None:
    if cdp is not None:
        try:
            res = cdp.send("Page.captureScreenshot", {"format": "jpeg", "quality": 60})
            data = res.get("data") if isinstance(res, dict) else None
            if isinstance(data, str) and data:
                return base64.b64decode(data)
        except Exception as exc:  # noqa: BLE001 - fall back to Playwright screenshot
            print(f"[remote_view] cdp capture skipped: {type(exc).__name__}", flush=True)
    try:
        return page.screenshot(type="jpeg", quality=60, timeout=3000)
    except Exception as exc:  # noqa: BLE001 - page may be mid-navigation
        print(f"[remote_view] capture skipped: {type(exc).__name__}", flush=True)
        return None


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


def frame_headers(meta: dict) -> dict[str, str]:
    etag = str(meta.get("etag") or "")
    headers = {
        "Cache-Control": "no-store",
        "X-Page-Width": str(meta.get("w") or 1280),
        "X-Page-Height": str(meta.get("h") or 780),
        "X-Page-Url": quote(str(meta.get("url") or ""), safe=":/?=&%-._~"),
        "X-Page-Title": quote(str(meta.get("title") or ""), safe=" -._~"),
    }
    if etag:
        headers["ETag"] = f'"{etag}"'
    return headers


@contextmanager
def session(rid: int, page):
    """Context manager yielding a `tick()` callable for `attention.wait`."""
    sweep_stale()
    with _ipc_lock():
        d = _ensure_dir(rid)
        _atomic_write(_active_marker(d), f"{time.time():.3f}".encode("ascii"))
    cdp = None
    try:
        ctx = getattr(page, "context", None)
        if ctx is not None and hasattr(ctx, "new_cdp_session"):
            cdp = ctx.new_cdp_session(page)
    except Exception:  # noqa: BLE001 - fallback to page.screenshot
        cdp = None

    def tick() -> bool:
        width, height = _viewport(page)
        for cmd in drain_commands(rid):
            try:
                apply_command(page, cmd, width=width, height=height)
            except Exception as exc:  # noqa: BLE001 - never crash the wait loop on bad click/nav
                print(f"[remote_view] input {cmd['type']} skipped: {type(exc).__name__}", flush=True)
        if not viewer_active(rid):
            return False
        jpeg = _capture_jpeg(page, cdp)
        if jpeg:
            try:
                url = str(getattr(page, "url", "") or "")
                title = str(page.title() or "") if hasattr(page, "title") else ""
            except Exception:  # noqa: BLE001
                url, title = "", ""
            write_frame(rid, jpeg, width=width, height=height, url=url, title=title)
        else:
            _set_capture_error(rid, "capture_failed")
        return True

    try:
        # Publish one initial frame immediately so the viewer opens without waiting.
        touch = (session_dir(rid) / "viewer.ts").exists()
        if not touch:
            jpeg = _capture_jpeg(page, cdp)
            if jpeg:
                w, h = _viewport(page)
                try:
                    url = str(getattr(page, "url", "") or "")
                    title = str(page.title() or "") if hasattr(page, "title") else ""
                except Exception:  # noqa: BLE001
                    url, title = "", ""
                write_frame(rid, jpeg, width=w, height=h, url=url, title=title)
            else:
                _set_capture_error(rid, "capture_failed")
        yield tick
    finally:
        if cdp is not None:
            try:
                cdp.detach()
            except Exception as exc:  # noqa: BLE001
                print(f"[remote_view] cdp detach skipped: {type(exc).__name__}", flush=True)
        cleanup(rid)
