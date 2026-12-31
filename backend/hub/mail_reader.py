"""The one reader of the owner's Gmail (read-only). Mail comes from strangers: nothing in it may end the reading, so
text is always decoded somehow, each message is handled alone, and only a refused login or a lost connection is a fault."""
from __future__ import annotations

import email as emaillib
import imaplib
import re
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from email.header import decode_header
from email.utils import parsedate_to_datetime

import core
import services

NEWEST = 500  # most messages read per mailbox and scan
_REFUSED_RX = re.compile(r"authenticationfailed|invalid credentials|application-specific|username and password|web login required"
                         r"|web_login_required|not enabled for imap", re.I)


class MailFault(RuntimeError):
    """Gmail could not be read. kind 'login': only the owner can fix it; 'network': try again later."""

    def __init__(self, kind: str, text: str):
        super().__init__(text)
        self.kind = kind


def decode(raw: bytes, charset: str | None = None) -> str:
    """Bytes as text whatever charset the sender claimed."""
    for cs in (charset, "utf-8"):
        try:
            return raw.decode(cs) if cs else raw.decode("utf-8")
        except (LookupError, UnicodeError, ValueError):
            continue
    return raw.decode("latin-1", errors="replace")


def text(header) -> str:
    """A mail header as text. Python returns a Header object for raw 8-bit bytes, which most string code cannot take."""
    if not header:
        return ""
    try:
        return " ".join(decode(part, cs) if isinstance(part, bytes) else str(part) for part, cs in decode_header(header))
    except Exception:  # noqa: BLE001 - malformed encoding: the raw text is better than no mail
        return str(header)


def payload(part) -> str:
    raw = part.get_payload(decode=True)
    return decode(raw, part.get_content_charset()) if raw else ""


def linked(profile: dict) -> tuple[str, str]:
    """(user, app password); ("", "") when Gmail is not linked."""
    pw, user = core.read_secret("gmail_app_password"), (profile.get("hr_outreach") or {}).get("gmail_user", "")
    return (user, pw.replace(" ", "")) if pw and user else ("", "")


@contextmanager
def session(profile: dict, factory=None):
    """A signed-in IMAP connection. Raises MailFault, and keeps the state the owner is told about."""
    user, pw = linked(profile)
    refused = False
    try:
        m = (factory or (lambda: imaplib.IMAP4_SSL("imap.gmail.com", timeout=25)))()
        try:
            m.login(user, pw)
        except imaplib.IMAP4.error as exc:
            refused = not isinstance(exc, imaplib.IMAP4.abort) and bool(_REFUSED_RX.search(str(exc)))
            raise
        services.up("mail_read")
        try:
            yield m
        finally:
            try:
                m.logout()
            except (imaplib.IMAP4.error, OSError):
                pass
    except (imaplib.IMAP4.error, OSError) as exc:
        if refused:
            fault = MailFault("login", "Google refused the saved app password. Link Gmail again in the app's settings.")
            services.down("mail_read", str(fault), profile)
        else:
            fault = MailFault("network", f"Gmail could not be reached ({type(exc).__name__}).")
            services.down("mail_read", str(fault), profile, after=6)  # a short network fault is no news
        raise fault from exc


_ARRIVED_RX = re.compile(rb'INTERNALDATE "\s*(\d+)-(\w{3})-(\d{4} [\d:]+ [+-]\d{4})"', re.I)


def _arrived(got) -> float:
    """When the mailbox received the message, by its own clock; 0.0 when the server does not say it. The Date line of a mail is
    written by the sender: it can be missing or wrong."""
    for part in got:
        if m := _ARRIVED_RX.search(part[0] if isinstance(part, tuple) else part or b""):
            try:
                return parsedate_to_datetime(b" ".join(m.groups()).decode()).timestamp()
            except (TypeError, ValueError, OverflowError):
                return 0.0
    return 0.0


def messages(m, box: str, since: float, newest: int = NEWEST):
    """Parsed messages of one mailbox from the day before `since`, newest first, each with `arrived` (_arrived) and `number` (its
    place in the mailbox). A message that cannot be fetched or parsed is counted and passed over."""
    opened = m.select(box, readonly=True)
    if opened and opened[0] == "NO":  # e.g. no such mailbox
        return
    day = (datetime.fromtimestamp(since) - timedelta(days=1)).strftime("%d-%b-%Y")
    typ, data = m.search(None, f'(SINCE "{day}")')
    if typ != "OK" or not data or not data[0]:
        return
    import scheduler
    unreadable = 0
    for num in reversed(data[0].split()[-newest:]):
        scheduler.beat()
        try:
            typ, got = m.fetch(num, "(INTERNALDATE RFC822)")
            if typ != "OK" or not got or not got[0]:
                continue
            literal = next(part for part in got if isinstance(part, tuple))
            msg = emaillib.message_from_bytes(literal[1])
            msg.arrived, msg.number = _arrived(got), int(num)
        except imaplib.IMAP4.abort:
            raise
        except (imaplib.IMAP4.error, TypeError, ValueError, IndexError, LookupError, AttributeError, StopIteration):
            unreadable += 1
            continue
        yield msg
    if unreadable:
        print(f"[mail] {unreadable} message(s) in {box} could not be read", flush=True)


def guarded(fn, msg, what: str) -> bool:
    """Run fn(msg), which only works on this message; its error is reported and never stops the ones behind it."""
    try:
        fn(msg)
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"[mail] {what}: one message skipped ({type(exc).__name__})", flush=True)
        return False


def position(use: str, days: int, now=time.time) -> float:
    """Where this use reads from: its last complete reading, at most `days` back."""
    try:
        last = float(core.kv_get(f"mail_read:{use}", 0) or 0)
    except (TypeError, ValueError):
        last = 0.0
    return max(last, now() - days * 86400)


def done(use: str, at: float) -> None:
    core.kv_set(f"mail_read:{use}", at)
