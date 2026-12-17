"""Optional push alerts: Telegram (secret `telegram_bot_token` + profile notifications.telegram_chat_id) and ntfy
(profile notifications.ntfy_topic; open-source push app for Android/iOS).

Never raises: a failed alert must not break a scan. Returns True when the message was accepted.
"""
from __future__ import annotations

import inspect
import json
import re
import urllib.request
from urllib.parse import parse_qsl, urlsplit

import core
import keys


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
         answer_action: bool = False) -> bool:
    """Every configured channel (ntfy, Telegram) not in `skip`. True when at least one accepted the message.
    sent, when given, gets {channel: accepted} for each configured channel that was tried (for per-channel retries)."""
    a = b = None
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
    if sent is not None:
        for name, ok, ready in (("ntfy", a, ntfy_ready), ("telegram", b, telegram_ready)):
            if ok is not None and (ok or ready(profile)):
                sent[name] = bool(ok)
    return bool(a or b)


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
