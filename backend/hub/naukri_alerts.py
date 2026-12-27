"""Opt-in Gmail discovery. Only direct Naukri links reach the phone review queue."""
from __future__ import annotations

import hashlib
import imaplib
import re
import ssl
import time
from contextlib import suppress
from email import message_from_bytes, policy
from html.parser import HTMLParser
from urllib.parse import urlsplit

import core
import naukri_routes

_CONSENT = "naukri_alerts:account"
_LAST = "naukri_alerts:last"
_MAX_BYTES = 512 * 1024
_MAX_MESSAGES = 20


def _user(profile):
    return str((profile.get("hr_outreach") or {}).get("gmail_user") or "").strip()


def _account(profile):
    # Switching Gmail accounts needs fresh consent. Never expose the address in status.
    return hashlib.sha256(_user(profile).casefold().encode()).hexdigest()


def _password():
    try:
        return (core.read_secret("gmail_app_password") or "").replace(" ", "")
    except (OSError, UnicodeError):
        return ""


def enabled() -> bool:
    # Losing Gmail access must not silently reactivate the hosted browser.
    return bool(core.kv_get(_CONSENT))


def status(profile: dict) -> dict:
    account = core.kv_get(_CONSENT)
    matches = account == _account(profile)
    return {"enabled": bool(account), "configured": bool(_user(profile) and _password()),
            "account_changed": bool(account and not matches),
            "last_sync": core.kv_get(_LAST) if matches else None}


def configure(profile: dict, enabled: bool) -> dict:
    if type(enabled) is not bool:
        raise ValueError("Set enabled to true or false.")
    if enabled and not (_user(profile) and _password()):
        raise ValueError("Connect Gmail before enabling Naukri alerts.")
    core.kv_set(_LAST, None)
    core.kv_set(_CONSENT, _account(profile) if enabled else None)
    return status(profile)


class _Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            self.links.append(dict(attrs).get("href") or "")


def _verified(msg) -> bool:
    # Trust only Gmail's own, first authentication result and the exact From domain.
    if len(msg.get_all("From", [])) != 1 or len(msg["From"].addresses) != 1 or msg["From"].defects:
        return False
    domain = msg["From"].addresses[0].domain.casefold()
    if not re.fullmatch(r"(?:[a-z0-9-]+\.)*naukri\.com", domain):
        return False
    fields = str(msg.get("Authentication-Results", "")).lower().split(";")
    if fields[0].strip() != "mx.google.com":
        return False
    dmarc = [x.strip() for x in fields[1:] if x.strip().startswith("dmarc=")]
    return len(dmarc) == 1 and bool(re.fullmatch(
        r"dmarc=pass(?:\s+\([^()]*\))?\s+header\.from=" + re.escape(domain), dmarc[0]))


def _cards(raw: bytes):
    if not isinstance(raw, bytes) or len(raw) > _MAX_BYTES:
        return
    msg = message_from_bytes(raw, policy=policy.default)
    if not _verified(msg):
        return
    # Never read an attachment as the message, open a redirect or fetch remote content.
    for kind in ("html", "plain"):
        part = msg.get_body(preferencelist=(kind,))
        if not part or part.get_filename() is not None or part.is_attachment():
            continue
        body = part.get_content()
        if kind == "html":
            parser = _Links()
            parser.feed(body)
            parser.close()
            candidates = parser.links
        else:
            candidates = (word.strip("<>()[]\"'.,;") for word in body.split())
        for candidate in candidates:
            url = naukri_routes.posting_url(candidate)
            if not url:
                continue
            path = urlsplit(url).path.rstrip("/")
            slug, identifier = path.removeprefix("/job-listings-").rsplit("-", 1)
            if len(slug) > 250 or len(identifier) > 24:
                continue
            yield identifier, {"url": "https://www.naukri.com" + path,
                               "title": slug.replace("-", " "), "company": "Naukri alert"}


def sync(profile: dict, budget: int, *, factory=None) -> dict:
    """Read a bounded inbox window. No mailbox data, exception text or links in status."""
    import autopilot
    account = _account(profile)
    result = {"status": "disabled", "checked": 0, "links": 0, "saved": 0}
    if not enabled():
        return result
    if budget <= 0 or autopilot.stopped():
        return {**result, "status": "paused"}
    if core.kv_get(_CONSENT) != account or not _user(profile) or not (password := _password()):
        return {**result, "status": "setup_required"}

    def paused():
        return autopilot.stopped() or core.kv_get(_CONSENT) != account

    deadline = time.monotonic() + 25
    limit = min(budget, 30)
    seen = set()
    mail = None
    try:
        mail = factory() if factory else imaplib.IMAP4_SSL(
            "imap.gmail.com", ssl_context=ssl.create_default_context(), timeout=8)
        mail.login(_user(profile), password)
        if mail.select("INBOX", readonly=True)[0] != "OK":
            raise imaplib.IMAP4.error()
        ok, data = mail.uid("search", None, "X-GM-RAW", '"from:(naukri.com) newer_than:3d"')
        if ok != "OK" or not data or not isinstance(data[0], bytes):
            raise imaplib.IMAP4.error()
        result["status"] = "ok"
        for uid in reversed(data[0].split()[-_MAX_MESSAGES:]):
            if result["saved"] >= limit or len(seen) >= 100:
                break
            if paused() or time.monotonic() >= deadline:
                result["status"] = "paused" if paused() else "partial"
                break
            ok, parts = mail.uid("fetch", uid, f"(BODY.PEEK[]<0.{_MAX_BYTES + 1}>)")
            if ok != "OK" or not parts or not isinstance(parts[0], tuple):
                result["status"] = "partial"
                continue
            result["checked"] += 1
            try:
                cards = list(_cards(parts[0][1]))
            except (ValueError, LookupError, AttributeError, TypeError, RecursionError):
                continue  # A malformed message must not block later alerts.
            if paused():
                result["status"] = "paused"
                break
            batch = []
            for identifier, card in cards:
                if len(seen) >= 100:
                    break
                if identifier in seen:
                    continue
                seen.add(identifier)
                result["links"] += 1
                batch.append(card)
            if batch:
                result["saved"] += naukri_routes.save_review_batch(
                    batch, profile, limit - result["saved"], from_alert=True)
    except Exception:  # Isolate mail and parsing failures from all other discovery providers.
        result["status"] = "partial" if result["checked"] else "unavailable"
    finally:
        if mail is not None:
            with suppress(Exception):
                mail.logout()
    result["at"] = core.now_iso()
    if core.kv_get(_CONSENT) == account:
        core.kv_set(_LAST, result)
    return result
