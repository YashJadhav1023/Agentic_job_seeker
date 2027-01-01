"""Phone alerts: one-tap ntfy setup, channel status, a test push, and the small answer page a question / OTP push opens.

ntfy (open source; Android app io.heckel.ntfy on Google Play and F-Droid) is the primary channel; Telegram keeps
working through notify.py. The ntfy topic is the only secret: it is returned only by the authenticated setup route and
never written to logs, run logs or error messages.
"""
from __future__ import annotations

import concurrent.futures
import html
import secrets
from urllib.parse import urlparse

import core

DEFAULT_SERVER = "https://ntfy.sh"
INSTALL_URL = "https://play.google.com/store/apps/details?id=io.heckel.ntfy"
FDROID_URL = "https://f-droid.org/packages/io.heckel.ntfy/"
TEST_TEXT = "Test alert from your NextRole: if you can read this on your phone, alerts work."
LAST_TEST_KEY = "notify:last_test"
MAX_ANSWER = 1000  # keep equal to attention.MAX_ANSWER (a test checks it)


def topic_ok(topic) -> bool:
    """The same rule notify.ntfy applies before it sends."""
    t = str(topic or "").strip()
    return len(t) >= 12 and t.replace("-", "").replace("_", "").isalnum()


def new_topic() -> str:
    return secrets.token_urlsafe(18)  # 24 chars of A-Z a-z 0-9 - _


def server_of(n: dict) -> str:
    s = str((n or {}).get("ntfy_server") or "").strip().rstrip("/")
    return s if s.startswith("https://") else DEFAULT_SERVER


def ensure_topic(profile: dict, rotate: bool = False) -> bool:
    """Give the profile a valid topic and server in place. -> True when the profile changed."""
    n = profile.get("notifications")
    if not isinstance(n, dict):
        n = profile["notifications"] = {}
    changed = False
    if rotate or not topic_ok(n.get("ntfy_topic")):
        n["ntfy_topic"] = new_topic()
        changed = True
    server = server_of(n)
    if n.get("ntfy_server") != server:
        n["ntfy_server"] = server
        changed = True
    return changed


def setup_info(profile: dict) -> dict:
    n = profile.get("notifications") or {}
    server, topic = server_of(n), str(n["ntfy_topic"]).strip()
    return {"configured": True, "server": server, "topic": topic,
            "subscribe_url": f"ntfy://{urlparse(server).netloc}/{topic}", "web_url": f"{server}/{topic}",
            "install_url": INSTALL_URL, "fdroid_url": FDROID_URL}


def status(profile: dict) -> dict:
    import notify
    n = profile.get("notifications") or {}
    topic = str(n.get("ntfy_topic") or "").strip()
    ok = topic_ok(topic)
    last = core.kv_get(LAST_TEST_KEY) or {}
    return {"ntfy": {"configured": ok, "server": server_of(n), "topic_hint": (topic[:3] + "...") if ok else ""},
            "telegram": {"configured": bool(notify.telegram_ready(profile))},
            "fcm": {"configured": bool(notify.fcm_ready(profile)), "devices": len(notify._fcm_tokens())},
            "last_test": {"at": last.get("at"), "sent": last.get("sent")}}


def send_test(profile: dict) -> dict:
    """One test message on every configured channel, dispatched concurrently like notify.push, with per-channel results."""
    import notify
    title = "NextRole test alert"
    calls = {
        "ntfy": lambda: notify.ntfy(profile, title, TEST_TEXT, ""),
        "telegram": lambda: notify.telegram(profile, f"{title}\n{TEST_TEXT}"),
        "fcm": lambda: notify.fcm(title, TEST_TEXT, kind="test"),
    }
    channels = {"ntfy": False, "telegram": False, "fcm": False}
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(calls)) as pool:
        futs = {name: pool.submit(fn) for name, fn in calls.items()}
        for name, fut in futs.items():
            try:
                channels[name] = bool(fut.result())
            except Exception:  # noqa: BLE001 - notify never raises; keep the route a plain 200 if it ever does
                channels[name] = False
    sent = any(channels.values())
    core.kv_set(LAST_TEST_KEY, {"at": core.now_iso(), "sent": sent})
    out = {"sent": sent, "channels": channels}
    if not sent:
        st = status(profile)
        if not any(st[k]["configured"] for k in ("ntfy", "telegram", "fcm")):
            out["message"] = "No phone alerts are set up yet. Tap Set up alerts on this phone first."
        else:
            out["message"] = "The alert could not be sent. Check your alert settings and try again."
    return out


# ---------------------------------------------------------------- answer page (no bearer token; k is the capability)
_HEAD = ("<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">"
         "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
         "<title>Job Seeker</title><style>"
         "body{font-family:system-ui,sans-serif;margin:0;padding:20px;max-width:560px;font-size:18px;line-height:1.4}"
         "h1{font-size:22px}.meta{color:#555;font-size:16px}"
         "textarea{width:100%;box-sizing:border-box;font-size:20px;padding:12px;min-height:120px}"
         "button{width:100%;font-size:20px;padding:14px;margin-top:12px;border:0;border-radius:8px;"
         "background:#1565c0;color:#fff}</style></head><body>")
_TAIL = "</body></html>"

HEADERS = {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
           "X-Content-Type-Options": "nosniff",
           "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                                      "frame-ancestors 'none'"}


def _e(v) -> str:
    return html.escape(str(v or ""), quote=True)


def answer_form(r: dict, k: str) -> str:
    what = "Enter the code" if r["kind"] == "otp" else "The bot asks"
    question = (r.get("reason") or "").strip()
    import attention
    confirm = ""
    if attention._suggestion(r) and question.partition(" Options: ")[0].endswith("Use it here?"):
        confirm = ("<form method=\"post\" action=\"/api/v1/attention/answer\">"
                   f"<input type=\"hidden\" name=\"id\" value=\"{_e(r['id'])}\">"
                   f"<input type=\"hidden\" name=\"k\" value=\"{_e(k)}\">"
                   "<button type=\"submit\" name=\"value\" value=\"Yes\">Yes, use it</button>"
                   "<button type=\"submit\" name=\"value\" value=\"No\">No, ask me</button></form>"
                   "<p class=\"meta\">Or type another answer:</p>")
    return (_HEAD + f"<h1>{_e(what)}</h1><p><strong>{_e(question)}</strong></p>"
            f"<p class=\"meta\">Site: {_e(r.get('site'))}" + (f"<br>Job: {_e(r.get('job'))}" if r.get("job") else "") +
            "</p>" + confirm + "<form method=\"post\" action=\"/api/v1/attention/answer\">"
            f"<input type=\"hidden\" name=\"id\" value=\"{_e(r['id'])}\">"
            f"<input type=\"hidden\" name=\"k\" value=\"{_e(k)}\">"
            f"<textarea name=\"value\" maxlength=\"{MAX_ANSWER}\" required autofocus "
            "aria-label=\"Your answer\"></textarea>"
            "<button type=\"submit\">Send</button></form>" + _TAIL)


def message_page(title: str, text: str) -> str:
    return _HEAD + f"<h1>{_e(title)}</h1><p>{_e(text)}</p>" + _TAIL


def result_page(result: dict) -> str:
    if result.get("invalid"):
        return message_page("That answer does not fit", result.get("message") or "The question needs a different kind of answer, for example "
                            "a number. Go back and try again. Nothing was saved.")
    if result.get("closed"):
        return message_page("Thank you", "The bot got your answer and goes on. You can close this page.")
    if result.get("continues"):
        return message_page("Saved", "The time for this question ran out, but nothing was sent yet. "
                            "The application will continue with your answer.")
    if result.get("saved_for_next_time"):
        return message_page("This request has expired",
                            "The bot moved on, but your answer is saved for future applications.")
    if result.get("already_answered"):
        return message_page("Already answered", "An answer to this question was received before. Nothing was changed.")
    return message_page("This request has expired",
                        "It is already answered or the time ran out. Nothing was changed.")
