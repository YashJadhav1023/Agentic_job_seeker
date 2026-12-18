"""Optional push alerts: Telegram (secret `telegram_bot_token` + profile notifications.telegram_chat_id) and ntfy
(profile notifications.ntfy_topic; open-source push app for Android/iOS).

Never raises: a failed alert must not break a scan. Returns True when the message was accepted.
"""
from __future__ import annotations

import inspect
import json
import os
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

import core
import keys

FCM_TOKENS_KEY = "fcm_tokens"
FCM_MAX_TOKENS = 5
FCM_DEFAULT_KEY_FILE = "/app/.secrets/fcm_service_account.json"
FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
_FCM_TOKENS_LOCK = threading.Lock()
_FCM_CREDS_LOCK = threading.Lock()
_FCM_CREDS_CACHE: dict[tuple[str, int], object] = {}


def save_fcm_token(token: str) -> None:
    """Store a distinct FCM registration token newest-first, keeping at most 5."""
    with _FCM_TOKENS_LOCK:
        existing = core.kv_get(FCM_TOKENS_KEY) or []
        kept = [t for t in existing if isinstance(t, str) and t and t != token]
        core.kv_set(FCM_TOKENS_KEY, ([token] + kept)[:FCM_MAX_TOKENS])


def _fcm_key_path() -> Path:
    return Path(os.environ.get("FCM_SERVICE_ACCOUNT_FILE") or FCM_DEFAULT_KEY_FILE)


def _fcm_tokens() -> list[str]:
    return [t for t in (core.kv_get(FCM_TOKENS_KEY) or []) if isinstance(t, str) and t]


def _fcm_access_token(key_path: Path) -> tuple[str, str]:
    from google.auth.transport.requests import Request
    from google.oauth2 import service_account

    cache_key = (str(key_path), key_path.stat().st_mtime_ns)
    with _FCM_CREDS_LOCK:
        creds = _FCM_CREDS_CACHE.get(cache_key)
        if creds is None:
            creds = service_account.Credentials.from_service_account_file(str(key_path), scopes=[FCM_SCOPE])
            _FCM_CREDS_CACHE.clear()
            _FCM_CREDS_CACHE[cache_key] = creds
        if not getattr(creds, "valid", False) or not getattr(creds, "token", None):
            creds.refresh(Request())
        return str(getattr(creds, "project_id", "") or ""), str(getattr(creds, "token", "") or "")


def _remove_fcm_tokens(bad_tokens: set[str]) -> None:
    if not bad_tokens:
        return
    with _FCM_TOKENS_LOCK:
        existing = core.kv_get(FCM_TOKENS_KEY) or []
        core.kv_set(FCM_TOKENS_KEY, [t for t in existing if isinstance(t, str) and t and t not in bad_tokens])


def _is_bad_fcm_token_error(exc: urllib.error.HTTPError) -> bool:
    try:
        raw = exc.read()
        data = json.loads(raw.decode("utf-8")) if raw else {}
    except Exception:  # noqa: BLE001
        data = {}
    err = data.get("error") if isinstance(data, dict) else {}
    if not isinstance(err, dict):
        err = {}
    status = str(err.get("status") or "").upper()
    codes = {
        str(d.get("errorCode") or "").upper()
        for d in (err.get("details") or [])
        if isinstance(d, dict)
    }
    if "UNREGISTERED" in codes or status == "UNREGISTERED" or "INVALID_ARGUMENT" in codes or status == "INVALID_ARGUMENT":
        return True
    return exc.code == 404 and not codes


def fcm_ready(_profile: dict | None = None) -> bool:
    return _fcm_key_path().is_file() and bool(_fcm_tokens())


def fcm(title: str, text: str, kind: str = "alert", job_id: str | int = "") -> bool:
    """Send an alert to every registered FCM token using the Firebase HTTP v1 API. Never raises."""
    key_path = _fcm_key_path()
    tokens = _fcm_tokens()
    if not key_path.is_file() or not tokens:
        return False
    try:
        project_id, access_token = _fcm_access_token(key_path)
    except Exception:  # noqa: BLE001
        return False
    if not project_id or not access_token:
        return False
    url = f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
    data = {"kind": str(kind or "alert"), "job_id": "" if job_id in (None, "") else str(job_id)}
    sent_any = False
    bad_tokens: set[str] = set()
    for tok in tokens:
        payload = {
            "message": {
                "token": tok,
                "notification": {"title": title, "body": text},
                "android": {"priority": "HIGH"},
                "data": data,
            }
        }
        try:
            req = urllib.request.Request(
                url,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310 - fixed Firebase FCM v1 host
                if getattr(r, "status", 200) < 300:
                    sent_any = True
        except urllib.error.HTTPError as exc:
            if _is_bad_fcm_token_error(exc):
                bad_tokens.add(tok)
        except Exception:  # noqa: BLE001
            pass
    _remove_fcm_tokens(bad_tokens)
    return sent_any


def telegram_ready(profile: dict) -> bool:
    n = profile.get("notifications") or {}
    return bool(n.get("telegram_chat_id") and _token())


def _token() -> str:
    return keys.get("telegram")


def telegram(profile: dict, text: str) -> bool:
    n = profile.get("notifications") or {}
    if not telegram_ready(profile):
        return False
    try:
        req = urllib.request.Request(
            f"https://api.telegram.org/bot{_token()}/sendMessage",
            data=json.dumps({"chat_id": n["telegram_chat_id"], "text": text[:4000], "disable_web_page_preview": True}).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310 - fixed Telegram API host
            return json.loads(r.read().decode()).get("ok", False)
    except Exception:  # noqa: BLE001
        return False


def ntfy_ready(profile: dict) -> bool:
    n = profile.get("notifications") or {}
    topic = str(n.get("ntfy_topic") or "").strip()
    server = str(n.get("ntfy_server") or "https://ntfy.sh").rstrip("/")
    return len(topic) >= 12 and topic.replace("-", "").replace("_", "").isalnum() and server.startswith("https://")


ANSWER_PATH = "/api/v1/attention/answer"
_SIG_RX = re.compile(r"[0-9a-f]{64}")


def _safe_urlsplit(url: str):
    """Parse `url` without raising ValueError on malformed authorities, ports or header-breaking characters."""
    if not isinstance(url, str) or any(ch in url for ch in "\r\n\x00"):
        return None
    try:
        u = urlsplit(url)
        _ = u.port
        return u
    except ValueError:
        return None


def _own_answer_link(url: str) -> bool:
    """True only for an answer-page link on this deployment's own origin (attention.answer_link), never a job URL."""
    import browser_access
    origin = browser_access.public_origin()
    if not origin or not isinstance(url, str) or not url.isascii() or "," in url or ";" in url:
        return False
    u = _safe_urlsplit(url)
    if u is None or f"{u.scheme}://{u.netloc}" != origin or u.scheme != "https" or u.path != ANSWER_PATH or u.fragment:
        return False
    params = parse_qsl(u.query, keep_blank_values=True)
    if sorted(k for k, _ in params) != ["id", "k"]:
        return False
    vals = dict(params)
    return vals["id"].isdigit() and bool(_SIG_RX.fullmatch(vals["k"]))


def ntfy(profile: dict, title: str, text: str, click: str = "", answer_action: bool | None = None) -> bool:
    """Phone push through ntfy (open source, https://ntfy.sh or a self-hosted server). Subscribe to the same topic in the
    ntfy app. The topic name is the only secret, so it must be long and random."""
    if not ntfy_ready(profile):
        return False
    n = profile.get("notifications") or {}
    topic = str(n.get("ntfy_topic") or "").strip()
    server = str(n.get("ntfy_server") or "https://ntfy.sh").rstrip("/")
    try:
        headers = {"Title": title.encode("ascii", "ignore").decode()[:200], "Priority": "high", "Tags": "raising_hand"}
        if click:
            u = _safe_urlsplit(click)
            if u is not None and u.scheme in ("http", "https") and u.netloc:
                headers["Click"] = click
                # One "Answer now" button, only when explicitly requested by an attention answer link (never job alerts).
                if answer_action is not False and _own_answer_link(click):
                    headers["Actions"] = f"view, Answer now, {click}, clear=true"
        req = urllib.request.Request(f"{server}/{topic}", data=text[:3000].encode(), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=15) as r:  # noqa: S310 - https only, server from the profile
            return getattr(r, "status", 200) < 300
    except Exception:  # noqa: BLE001
        return False


def _accepts_answer_action(fn) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    return "answer_action" in sig.parameters or any(
        p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
    )


def push(profile: dict, title: str, text: str, url: str = "", skip: tuple = (), sent: dict | None = None,
         answer_action: bool = False, kind: str = "alert", job_id: str | int = "") -> bool:
    """Every configured channel (ntfy, Telegram, FCM) not in `skip`. True when at least one accepted the message.
    sent, when given, gets {channel: accepted} for each configured channel that was tried (for per-channel retries)."""
    a = b = c = None
    if "ntfy" not in skip:
        try:
            a = (ntfy(profile, title, text, url, answer_action=bool(answer_action))
                 if _accepts_answer_action(ntfy) else ntfy(profile, title, text, url))
        except Exception:  # noqa: BLE001
            a = False
    if "telegram" not in skip:
        try:
            b = telegram(profile, f"{title}\n{text}" + (f"\n{url}" if url else ""))
        except Exception:  # noqa: BLE001
            b = False
    if "fcm" not in skip:
        try:
            c = fcm(title, text, kind=kind, job_id=job_id)
        except Exception:  # noqa: BLE001
            c = False
    if sent is not None:
        for name, ok, ready in (("ntfy", a, ntfy_ready), ("telegram", b, telegram_ready), ("fcm", c, fcm_ready)):
            if ok is not None and (ok or ready(profile)):
                sent[name] = bool(ok)
    return bool(a or b or c)


def post_alert(profile: dict, v: dict, author: str, excerpt: str, emails: list, links: list) -> bool:
    # Only alert via Telegram if user explicitly enabled post notifications (disabled by default to avoid apply link spam)
    n = profile.get("notifications") or {}
    if not n.get("alert_posts", False):
        return False
    lines = ["Matching Hiring Post",
             f"Role: {v.get('role') or '?'}", f"Company: {v.get('company') or '?'}", f"Location: {v.get('location') or '?'}",
             f"Posted by: {author or '?'}"]
    if emails:
        lines.append("Recruiter Contact: " + ", ".join(emails[:2]))
    lines += ["", excerpt[:300]]
    return telegram(profile, "\n".join(lines))
