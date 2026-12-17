"""Access to the remote browser (noVNC) used to sign in to LinkedIn / Naukri / Indeed from the phone.

Instead of a basic-auth prompt followed by a VNC password prompt, the app asks the API for a single-use link. Opening it
sets a short-lived signed cookie and forwards straight to the already-connected browser; Caddy checks the cookie with
forward_auth on every /browser/* request (including the websocket)."""
from __future__ import annotations

import hmac
import logging
import os
import re
import secrets
import threading
import time

COOKIE = "ajs_browser"
COOKIE_TTL = 30 * 60
TICKET_TTL = 120
_tickets: dict = {}
_lock = threading.Lock()


def _key() -> bytes:
    t = os.environ.get("JOBHUB_API_TOKEN", "")
    if len(t) < 32:
        raise RuntimeError("JOBHUB_API_TOKEN must be set (>= 32 chars)")
    return t.encode()


def _sign(exp: int) -> str:
    return hmac.new(_key(), f"browser|{exp}".encode(), "sha256").hexdigest()


def cookie_value() -> str:
    exp = int(time.time()) + COOKIE_TTL
    return f"{exp}.{_sign(exp)}"


def cookie_ok(value: str) -> bool:
    try:
        exp_s, sig = value.split(".", 1)
        exp = int(exp_s)
    except ValueError:
        return False
    return exp > time.time() and hmac.compare_digest(sig, _sign(exp))


def new_ticket(platform: str) -> str:
    t = secrets.token_urlsafe(24)
    now = time.time()
    with _lock:
        for k in [k for k, (exp, _) in _tickets.items() if exp < now]:
            _tickets.pop(k, None)
        _tickets[t] = (now + TICKET_TTL, platform)
    return t


def use_ticket(t: str):
    """Single use. -> platform or None."""
    with _lock:
        item = _tickets.pop(t, None)
    return item[1] if item and item[0] > time.time() else None


def vnc_url(password: str) -> str:
    """noVNC address with the VNC password in the URL *fragment*, which browsers never send to any server or log.
    reconnect: a phone browser drops the websocket when it goes to the background (e.g. to read an SMS code); noVNC
    reconnects by itself when it comes back instead of staying on "Disconnected"."""
    base = "/browser/vnc.html?path=browser/websockify&autoconnect=1&resize=scale&reconnect=1&reconnect_delay=2000"
    return base + (f"#password={password}" if password else "")


def public_origin() -> str:
    """https://host of the deployment, from JOBHUB_REMOTE_BROWSER_URL (set by docker-compose)."""
    from urllib.parse import urlparse
    u = urlparse(os.environ.get("JOBHUB_REMOTE_BROWSER_URL", ""))
    return f"{u.scheme}://{u.netloc}" if u.scheme and u.netloc else ""


_SIGNED_QUERY_RX = re.compile(r"([?&](?:k|t|s)=)[^&\s\"]*")


class _RedactQuery(logging.Filter):
    """Uvicorn access-log lines carry the full request path with its query: hide the signed k of attention links, the
    remote-browser ticket t and the WhatsApp webhook secret s."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(_SIGNED_QUERY_RX.sub(r"\1REDACTED", a) if isinstance(a, str) else a
                                for a in record.args)
        return True


def redact_access_log() -> None:
    """Install the filter on uvicorn.access once (create_app may run more than once in one process)."""
    log = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, _RedactQuery) for f in log.filters):
        log.addFilter(_RedactQuery())
