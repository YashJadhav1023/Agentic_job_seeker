"""Obscura headless browser client and session bridge.

Obscura (https://github.com/h4ckf0r0day/obscura, Apache-2.0) is a lightweight headless browser that serves CDP
on port 9222 and has a ``fetch`` CLI for JS-rendered pages. Only the standard (non-stealth) build is used.

This client:
  1. Checks if Obscura is listening on the loopback CDP port.
  2. Bridges persistent Chromium sessions (.profiles/<platform>) into Playwright storage_state.json files.
  3. Provides sync/async context creators over CDP, returning None so callers fall back to Chromium.
  4. Fetches JS-rendered HTML through the CLI after an SSRF check (used by the career scanner fallback).
  5. Describes CDP Page.startScreencast parameters for an optional future Flutter viewer. The CDP port stays on
     loopback only; Xvfb/noVNC remains the path for interactive human logins and CAPTCHAs.
"""
from __future__ import annotations

import os
import select
import shutil
import socket
import socketserver
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
OBSCURA_HOST = os.environ.get("JOBHUB_OBSCURA_HOST", "127.0.0.1")
OBSCURA_PORT = int(os.environ.get("JOBHUB_OBSCURA_PORT", "9222"))
OBSCURA_BIN = os.environ.get("JOBHUB_OBSCURA_BIN", "obscura")
OBSCURA_URL = f"http://{OBSCURA_HOST}:{OBSCURA_PORT}"
MAX_FETCH_BYTES = 2_000_000
# The owner's own sign-ins live in one Chromium profile each. A second browser with an exported copy of the cookies
# works with an old session, renews it behind the profile's back, and makes the site end it: always use the profile.
OWNER_SIGN_INS = frozenset({"linkedin", "naukri", "indeed"})


def is_obscura_available() -> bool:
    """Return True if the Obscura CDP endpoint is listening."""
    if os.environ.get("JOBHUB_DISABLE_OBSCURA") == "1":
        return False
    try:
        with socket.create_connection((OBSCURA_HOST, OBSCURA_PORT), timeout=0.8):
            return True
    except (OSError, socket.timeout):
        return False


def is_cli_available() -> bool:
    """Return True if the obscura binary can be launched for one-shot fetches."""
    if os.environ.get("JOBHUB_DISABLE_OBSCURA") == "1":
        return False
    return shutil.which(OBSCURA_BIN) is not None


def cdp_endpoint_info() -> dict:
    """Loopback-only CDP metadata for a future screencast viewer. Never proxy this unauthenticated to the internet."""
    loopback = OBSCURA_HOST in ("127.0.0.1", "localhost", "::1")
    return {
        "http_url": OBSCURA_URL,
        "ws_url": f"ws://{OBSCURA_HOST}:{OBSCURA_PORT}",
        "loopback_only": loopback,
        "available": is_obscura_available() and loopback,
    }


def screencast_frame_spec(**overrides) -> dict:
    """Parameters for CDP ``Page.startScreencast`` (small JPEG frames for a mobile viewer)."""
    spec = {"format": "jpeg", "quality": 60, "maxWidth": 720, "maxHeight": 1280}
    spec.update(overrides)
    return spec


def start_screencast_cdp(cdp_session, **overrides) -> dict:
    """Start a screencast on a Playwright CDPSession (sync). Returns the spec used."""
    spec = screencast_frame_spec(**overrides)
    cdp_session.send("Page.startScreencast", spec)
    return spec


def get_storage_state_path(platform: str) -> Path | None:
    """Return path to storage_state.json for platform, generating it from .profiles/<platform> if needed."""
    profile_dir = ROOT / ".profiles" / platform
    state_file = ROOT / ".profiles" / f"{platform}_state.json"

    if state_file.exists() and state_file.stat().st_size > 10:
        _restrict(state_file)
        return state_file

    if not profile_dir.is_dir():
        return None

    try:
        from playwright.sync_api import sync_playwright
        state_file.parent.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            try:
                os.chmod(state_file.parent, 0o700)
            except OSError:
                pass
        if not state_file.exists():
            fd = os.open(state_file, os.O_WRONLY | os.O_CREAT, 0o600)
            os.close(fd)
        _restrict(state_file)
        with sync_playwright() as p:
            ctx = p.chromium.launch_persistent_context(str(profile_dir), headless=True)
            ctx.storage_state(path=str(state_file))
            ctx.close()
        if state_file.exists() and state_file.stat().st_size > 10:
            _restrict(state_file)
            return state_file
    except Exception as e:
        print(f"[obscura_client] Note: could not export storage_state for {platform}: {e}", file=sys.stderr)

    return None


def _restrict(path: Path) -> None:
    """Session cookies live in this file: owner read/write only."""
    if os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def _context_opts(platform: str | None, kwargs: dict) -> dict:
    opts = {
        "viewport": kwargs.get("viewport", {"width": 1280, "height": 800}),
        "locale": kwargs.get("locale", "en-IN"),
    }
    if "user_agent" in kwargs:
        opts["user_agent"] = kwargs["user_agent"]
    if platform:
        st = get_storage_state_path(platform)
        if st:
            opts["storage_state"] = str(st)
    return opts


def sync_obscura_context(p, platform: str | None = None, **kwargs):
    """Create a Playwright sync context connected to Obscura over CDP, or None if unavailable."""
    if platform in OWNER_SIGN_INS or not is_obscura_available():
        return None
    try:
        browser = p.chromium.connect_over_cdp(OBSCURA_URL)
        ctx = browser.new_context(**_context_opts(platform, kwargs))
        ctx.set_default_timeout(kwargs.get("timeout", 15000))
        return ctx
    except Exception as e:
        print(f"[obscura_client] CDP connection failed: {e}; falling back to Chromium", file=sys.stderr)
        return None


async def async_obscura_context(pw, platform: str | None = None, **kwargs):
    """Create a Playwright async context connected to Obscura over CDP, or None if unavailable."""
    if platform in OWNER_SIGN_INS or not is_obscura_available():
        return None
    try:
        browser = await pw.chromium.connect_over_cdp(OBSCURA_URL)
        ctx = await browser.new_context(**_context_opts(platform, kwargs))
        ctx.set_default_timeout(kwargs.get("timeout", 15000))
        return ctx
    except Exception as e:
        print(f"[obscura_client] Async CDP connection failed: {e}; falling back to Chromium", file=sys.stderr)
        return None


def _check_proxy_target(host: str, port: int, scheme: str = "https") -> str | None:
    """Resolve host to a public IP using career_scan's SSRF guard; return None if blocked."""
    import career_scan

    h = host.strip("[]")
    target = f"{scheme}://[{h}]:{port}/" if ":" in h else f"{scheme}://{h}:{port}/"
    return career_scan._resolve_public_ip(target)


class _SafeProxyServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


def _make_proxy_handler():
    class _Handler(socketserver.BaseRequestHandler):
        def _deny(self) -> None:
            try:
                self.request.sendall(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
            except OSError:
                pass

        def _relay(self, a: socket.socket, b: socket.socket) -> None:
            deadline = time.monotonic() + 25.0
            while time.monotonic() < deadline:
                try:
                    ready, _, _ = select.select([a, b], [], [], 1.0)
                except OSError:
                    break
                if not ready:
                    continue
                for sock in ready:
                    other = b if sock is a else a
                    try:
                        chunk = sock.recv(16384)
                        if not chunk:
                            return
                        other.sendall(chunk)
                    except OSError:
                        return

        def handle(self) -> None:
            self.request.settimeout(10.0)
            buf = bytearray()
            while b"\r\n\r\n" not in buf and len(buf) < 16384:
                try:
                    chunk = self.request.recv(4096)
                except OSError:
                    return
                if not chunk:
                    return
                buf.extend(chunk)
            header_end = buf.find(b"\r\n\r\n")
            if header_end < 0:
                self._deny()
                return
            head = bytes(buf[:header_end]).decode("latin-1", "replace")
            rest = bytes(buf[header_end + 4 :])
            lines = head.split("\r\n")
            parts = lines[0].split(" ", 2)
            if len(parts) < 3:
                self._deny()
                return
            method, target, version = parts
            if method.upper() == "CONNECT":
                parsed = urlsplit(f"//{target}")
                host = parsed.hostname or ""
                port = parsed.port or 443
                ip = _check_proxy_target(host, port, "https") if host else None
                if not ip:
                    self._deny()
                    return
                try:
                    with socket.create_connection((ip, port), timeout=10.0) as upstream:
                        self.request.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                        if rest:
                            upstream.sendall(rest)
                        self._relay(self.request, upstream)
                except OSError:
                    return
                return
            # Plain HTTP proxy request
            parsed = urlsplit(target)
            if parsed.scheme != "http" or not parsed.hostname or parsed.username is not None or parsed.password is not None:
                self._deny()
                return
            port = parsed.port or 80
            ip = _check_proxy_target(parsed.hostname, port, "http")
            if not ip:
                self._deny()
                return
            path = (parsed.path or "/") + (f"?{parsed.query}" if parsed.query else "")
            fwd_lines = [f"{method} {path} {version}"] + [
                ln for ln in lines[1:] if not ln.lower().startswith("proxy-")
            ]
            raw_req = ("\r\n".join(fwd_lines) + "\r\n\r\n").encode("latin-1", "replace") + rest
            try:
                with socket.create_connection((ip, port), timeout=10.0) as upstream:
                    upstream.sendall(raw_req)
                    self._relay(self.request, upstream)
            except OSError:
                return

    return _Handler


@contextmanager
def _ephemeral_ssrf_proxy():
    """Start a temporary loopback-only HTTP/CONNECT proxy that pins every hop to public IPs."""
    server = _SafeProxyServer(("127.0.0.1", 0), _make_proxy_handler())
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.shutdown()
        server.server_close()


def _read_bounded(stream, limit: int) -> bytes:
    chunks = []
    total = 0
    while total < limit:
        chunk = stream.read(min(65536, limit - total))
        if not chunk:
            break
        chunks.append(chunk)
        total += len(chunk)
    return b"".join(chunks)


def fetch_rendered_html(url: str, timeout: int = 30) -> str:
    """Render *url* with ``obscura fetch --proxy <ssrf-proxy> --dump html`` (non-stealth).

    Every initial URL, redirect, and subresource is routed through an ephemeral loopback proxy
    that blocks non-public IPs and pins each TCP socket to the validated IP.
    """
    import career_scan

    if not career_scan._resolve_public_ip(url):
        raise RuntimeError("obscura: refusing non-public or invalid URL")
    if not is_cli_available():
        raise RuntimeError("obscura: binary not available")
    with _ephemeral_ssrf_proxy() as proxy_url:
        cmd = [OBSCURA_BIN, "fetch", "--proxy", proxy_url, "--dump", "html", url]
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as exc:
            raise RuntimeError(f"obscura: could not run ({exc})") from exc
        assert proc.stdout is not None and proc.stderr is not None
        out_holder: list[bytes] = []
        err_holder: list[bytes] = []
        t_out = threading.Thread(target=lambda: out_holder.append(_read_bounded(proc.stdout, MAX_FETCH_BYTES)), daemon=True)
        t_err = threading.Thread(target=lambda: err_holder.append(_read_bounded(proc.stderr, 8192)), daemon=True)
        t_out.start()
        t_err.start()
        try:
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            proc.kill()
            proc.wait(timeout=5)
            raise RuntimeError(f"obscura: timed out after {timeout}s") from exc
        finally:
            t_out.join(timeout=2)
            t_err.join(timeout=2)
            proc.stdout.close()
            proc.stderr.close()
        if rc != 0:
            err_lines = (err_holder[0] if err_holder else b"").decode("utf-8", "replace").strip().splitlines()
            raise RuntimeError(f"obscura: exit {rc}: {(err_lines[-1] if err_lines else '')[:120]}")
        return (out_holder[0] if out_holder else b"").decode("utf-8", "replace")
