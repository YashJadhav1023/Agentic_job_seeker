"""Optional push alerts: Telegram (secret `telegram_bot_token` + profile notifications.telegram_chat_id) and ntfy
(profile notifications.ntfy_topic; open-source push app for Android/iOS).

Never raises: a failed alert must not break a scan. Returns True when the message was accepted.
"""
from __future__ import annotations

import concurrent.futures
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
FCM_MAX_BYTES = 4096
_FCM_TOKENS_LOCK = threading.Lock()
_FCM_CREDS_LOCK = threading.Lock()
_FCM_CREDS_CACHE: dict[tuple[str, int], object] = {}


def _update_fcm_tokens(transform) -> None:
    with _FCM_TOKENS_LOCK:
        with core.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT value FROM kv WHERE key=?", (FCM_TOKENS_KEY,)).fetchone()
            raw = json.loads(row[0]) if row else []
            existing = [t for t in (raw if isinstance(raw, list) else []) if isinstance(t, str) and t]
            updated = transform(existing)
            c.execute(
                "INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (FCM_TOKENS_KEY, json.dumps(updated)),
            )


def save_fcm_token(token: str) -> None:
    """Store a distinct FCM registration token newest-first, keeping at most 5."""
    _update_fcm_tokens(lambda existing: ([token] + [t for t in existing if t != token])[:FCM_MAX_TOKENS])


def _fcm_key_path() -> Path:
    return Path(os.environ.get("FCM_SERVICE_ACCOUNT_FILE") or FCM_DEFAULT_KEY_FILE)


def _fcm_tokens() -> list[str]:
    raw = core.kv_get(FCM_TOKENS_KEY)
    return [t for t in raw if isinstance(t, str) and t] if isinstance(raw, list) else []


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
    _update_fcm_tokens(lambda existing: [t for t in existing if t not in bad_tokens])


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
    details = err.get("details")
    if not isinstance(details, list):
        details = []
    fcm_codes = {
        str(d.get("errorCode") or "").upper()
        for d in details
        if isinstance(d, dict) and (not d.get("@type") or "FcmError" in str(d.get("@type")))
    }
    if "UNREGISTERED" in fcm_codes or status == "UNREGISTERED" or "INVALID_ARGUMENT" in fcm_codes:
        return True
    if status != "INVALID_ARGUMENT":
        return False
    bad_fields = {
        str(v.get("field") or "")
        for d in details
        if isinstance(d, dict) and isinstance(d.get("fieldViolations"), list)
        for v in d["fieldViolations"]
        if isinstance(v, dict)
    }
    if "message.token" in bad_fields or "token" in bad_fields:
        return True
    return "registration token" in str(err.get("message") or "").lower()


def _clip_utf8(value, max_bytes: int) -> str:
    text = "" if value is None else str(value)
    if max_bytes <= 0:
        return ""
    raw = text.encode("utf-8")
    if len(raw) <= max_bytes:
        return text
    return raw[:max_bytes].decode("utf-8", "ignore")


_URGENT_KINDS = frozenset({"question", "form_question", "otp", "login", "human_check", "captcha", "reply", "email_reply", "whatsapp_reply"})
_COLLAPSE_BAD = re.compile(r"[^A-Za-z0-9_-]")


def _collapse_key(kind, job_id, attention_id) -> str:
    if attention_id not in (None, ""):
        raw = f"att-{attention_id}"
    elif job_id not in (None, ""):
        k = _COLLAPSE_BAD.sub("", str(kind or "alert"))
        raw = f"job-{job_id}-{k}" if k else f"job-{job_id}"
    else:
        return ""
    return _COLLAPSE_BAD.sub("", raw)[:64]


def _fcm_payload_bytes(token: str, title, text, data: dict[str, str], collapse_key: str = "") -> bytes:
    safe_title = _clip_utf8(title, 200)
    kind = data.get("kind") or "alert"
    key = _COLLAPSE_BAD.sub("", collapse_key or "")[:64] or _collapse_key(kind, data.get("job_id"), data.get("attention_id"))
    current = _clip_utf8(text, 3000)
    android_notification = {
        "channel_id": "nextrole_urgent",
        "notification_priority": "PRIORITY_MAX",
        "default_sound": True,
        "visibility": "PRIVATE",
    }
    android = {
        "priority": "HIGH",
        "ttl": "600s" if kind in _URGENT_KINDS else "3600s",
        "notification": android_notification,
    }
    if key:
        android["collapse_key"] = key
        android_notification["tag"] = key
    msg = {
        "message": {
            "token": token,
            "notification": {"title": safe_title, "body": current},
            "android": android,
            "data": data,
        }
    }
    while True:
        encoded = json.dumps(msg, ensure_ascii=False).encode("utf-8")
        if len(encoded) <= FCM_MAX_BYTES or not current:
            return encoded
        excess = len(encoded) - FCM_MAX_BYTES
        current = _clip_utf8(current, max(0, len(current.encode("utf-8")) - excess))
        msg["message"]["notification"]["body"] = current


def fcm_ready(_profile: dict | None = None) -> bool:
    try:
        return _fcm_key_path().is_file() and bool(_fcm_tokens())
    except Exception:  # noqa: BLE001
        return False


def fcm(title: str, text: str, kind: str = "alert", job_id: str | int = "",
        attention_id: str | int = "", collapse_key: str = "") -> bool:
    """Send an alert to every registered FCM token using the Firebase HTTP v1 API. Never raises."""
    try:
        key_path = _fcm_key_path()
        tokens = _fcm_tokens()
        if not key_path.is_file() or not tokens:
            return False
        project_id, access_token = _fcm_access_token(key_path)
    except Exception:  # noqa: BLE001
        return False
    if not project_id or not access_token:
        return False
    url = f"https://fcm.googleapis.com/v1/projects/{project_id}/messages:send"
    data = {"kind": _clip_utf8(kind or "alert", 100), "job_id": "" if job_id in (None, "") else _clip_utf8(job_id, 100)}
    if attention_id not in (None, ""):
        data["attention_id"] = _clip_utf8(attention_id, 100)
    sent_any = False
    bad_tokens: set[str] = set()
    for tok in tokens:
        try:
            req = urllib.request.Request(
                url,
                data=_fcm_payload_bytes(tok, title, text, data, collapse_key),
                headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=8) as r:  # noqa: S310 - fixed Firebase FCM v1 host
                if getattr(r, "status", 200) < 300:
                    sent_any = True
        except urllib.error.HTTPError as exc:
            if _is_bad_fcm_token_error(exc):
                bad_tokens.add(tok)
        except Exception:  # noqa: BLE001
            pass
    try:
        _remove_fcm_tokens(bad_tokens)
    except Exception:  # noqa: BLE001
        pass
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
        with urllib.request.urlopen(req, timeout=8) as r:  # noqa: S310 - fixed Telegram API host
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


def ntfy(profile: dict, title: str, text: str, click: str = "", answer_action: bool | None = None,
         urgent: bool | None = None) -> bool:
    """Phone push through ntfy (open source, https://ntfy.sh or a self-hosted server). Subscribe to the same topic in the
    ntfy app. The topic name is the only secret, so it must be long and random."""
    if not ntfy_ready(profile):
        return False
    n = profile.get("notifications") or {}
    topic = str(n.get("ntfy_topic") or "").strip()
    server = str(n.get("ntfy_server") or "https://ntfy.sh").rstrip("/")
    try:
        headers = {"Title": title.encode("ascii", "ignore").decode()[:200], "Priority": "urgent" if urgent else "high", "Tags": "raising_hand"}
        if click:
            u = _safe_urlsplit(click)
            if u is not None and u.scheme in ("http", "https") and u.netloc:
                headers["Click"] = click
                # One "Answer now" button, only when explicitly requested by an attention answer link (never job alerts).
                if answer_action is not False and _own_answer_link(click):
                    headers["Actions"] = f"view, Answer now, {click}, clear=true"
        req = urllib.request.Request(f"{server}/{topic}", data=text[:3000].encode(), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=8) as r:  # noqa: S310 - https only, server from the profile
            return getattr(r, "status", 200) < 300
    except Exception:  # noqa: BLE001
        return False


def _accepts(fn, name: str) -> bool:
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return False
    return name in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())


def push(profile: dict, title: str, text: str, url: str = "", skip: tuple = (), sent: dict | None = None,
         answer_action: bool = False, kind: str = "alert", job_id: str | int = "",
         attention_id: str | int = "") -> bool:
    """Every configured channel (ntfy, Telegram, FCM) not in `skip`, dispatched concurrently so a slow channel
    never delays the others. True when at least one accepted the message."""
    tasks = {}
    if "ntfy" not in skip:
        def _ntfy():
            kw = {}
            if _accepts(ntfy, "answer_action"):
                kw["answer_action"] = bool(answer_action)
            if _accepts(ntfy, "urgent"):
                kw["urgent"] = kind in _URGENT_KINDS
            return ntfy(profile, title, text, url, **kw)
        tasks["ntfy"] = _ntfy
    if "telegram" not in skip:
        tasks["telegram"] = lambda: telegram(profile, f"{title}\n{text}" + (f"\n{url}" if url else ""))
    if "fcm" not in skip:
        tasks["fcm"] = lambda: (
            fcm(title, text, kind=kind, job_id=job_id, attention_id=attention_id)
            if attention_id not in (None, "") and _accepts(fcm, "attention_id")
            else fcm(title, text, kind=kind, job_id=job_id)
        )

    results: dict[str, bool] = {}
    if len(tasks) > 1:
        with concurrent.futures.ThreadPoolExecutor(max_workers=len(tasks)) as pool:
            futs = {name: pool.submit(fn) for name, fn in tasks.items()}
            for name, fut in futs.items():
                try:
                    results[name] = bool(fut.result())
                except Exception:  # noqa: BLE001
                    results[name] = False
    else:
        for name, fn in tasks.items():
            try:
                results[name] = bool(fn())
            except Exception:  # noqa: BLE001
                results[name] = False

    if sent is not None:
        for name, ready in (("ntfy", ntfy_ready), ("telegram", telegram_ready), ("fcm", fcm_ready)):
            if name not in results:
                continue
            ok = results[name]
            try:
                is_ready = bool(ok) or bool(ready(profile))
            except Exception:  # noqa: BLE001
                is_ready = bool(ok)
            if is_ready:
                sent[name] = bool(ok)
    return any(results.values())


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
