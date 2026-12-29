"""Find the verification code or link a career site emails after sign-up (read-only Gmail IMAP, inbox then spam)."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import email as emaillib
import hashlib
import imaplib
import json
import re
import threading
import time
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime, parseaddr
from pathlib import Path
from urllib.parse import urlparse

import core
from email_scanner import _decode_str

CODE_RX = re.compile(r"(?:code|otp|passcode|pin|verification|one[- ]time)\D{0,40}?\b(\d{4,8})\b", re.I)
# Greenhouse's "Security code for your application to <Company>" mail carries 8 letters/digits after '#'
# (same rule as deepmroot/log-apply, MIT). Only used for that subject, from the site's own sender.
SECURITY_SUBJECT_RX = re.compile(r"security code for your application", re.I)
SECURITY_CODE_RX = re.compile(r"#\s*([A-Za-z0-9]{8})\b")
LINK_RX = re.compile(r"https://[^\s\"'<>]+")
ACTION_RX = re.compile(r"verif|confirm|activat|token|magic[-_]?link|one[-_]?time|(?:sign[-_]?in|log[-_]?in|auth)\?|\bcode=", re.I)
SECOND_LEVEL = {"co", "com", "org", "net", "ac", "gov", "edu"}
BOXES = ("INBOX", "[Gmail]/Spam")
# ATS sites whose mail comes from another domain of the same vendor (site -> sender domains)
ATS_SENDERS = {
    "myworkdayjobs.com": {"myworkday.com", "workday.com"},
    "icims.com": {"icims.com"},
    "greenhouse.io": {"greenhouse.io", "greenhouse-mail.io"},
    "lever.co": {"lever.co"},
    "ashbyhq.com": {"ashbyhq.com"},
    "workable.com": {"workable.com", "workablemail.com"},
    "smartrecruiters.com": {"smartrecruiters.com", "smartrecruitersmail.com"},
    "bamboohr.com": {"bamboohr.com"},
    "jobvite.com": {"jobvite.com"},
    "successfactors.com": {"successfactors.com", "sapsf.com", "sap.com"},
    "successfactors.eu": {"successfactors.eu", "successfactors.com", "sapsf.eu", "sapsf.com", "sap.com"},
    "sapsf.com": {"sapsf.com", "successfactors.com", "sap.com"},
    "sapsf.eu": {"sapsf.eu", "sapsf.com", "successfactors.eu", "successfactors.com", "sap.com"},
    "contactrh.com": {"contactrh.com", "contacthr.com"},
    "contacthr.com": {"contacthr.com", "contactrh.com"},
    "ripplehire.com": {"ripplehire.com"},
    "taleo.net": {"taleo.net", "oracle.com"},
    "oraclecloud.com": {"oraclecloud.com", "oracle.com"},
    "rippling.com": {"rippling.com"},
    "teamtailor.com": {"teamtailor.com", "teamtailor-mail.com"},
    "recruitee.com": {"recruitee.com", "recruitee-mail.com"},
    "breezy.hr": {"breezy.hr"},
    "applytojob.com": {"applytojob.com", "jazzhr.com"},
    "zohorecruit.com": {"zohorecruit.com", "zoho.com"},
    "zohorecruit.in": {"zohorecruit.in", "zohorecruit.com", "zoho.in", "zoho.com"},
    "zohorecruit.eu": {"zohorecruit.eu", "zohorecruit.com", "zoho.eu", "zoho.com"},
    "zohorecruit.com.au": {"zohorecruit.com.au", "zohorecruit.com", "zoho.com.au", "zoho.com"},
    "darwinbox.in": {"darwinbox.in", "darwinbox.com"},
    "keka.com": {"keka.com", "kekamail.com"},
    "freshteam.com": {"freshteam.com", "freshworks.com"},
    "avature.net": {"avature.net"},
    "eightfold.ai": {"eightfold.ai"},
    "phenom.com": {"phenom.com", "phenompeople.com"},
    "pinpointhq.com": {"pinpointhq.com"},
    "personio.com": {"personio.com"},
    "personio.de": {"personio.de", "personio.com"},
    "gem.com": {"gem.com"},
    "talent-soft.com": {"talent-soft.com"},
    "recruitify.ai": {"recruitify.ai"},
}
GENERIC_LABEL_RX = re.compile(r"^(www|careers?|jobs?|apply|boards?|login|my|hr|recruit\w*|talent|portal|app|en|wd\d+|\d+)$", re.I)


def _sender_site(sender: str) -> str:
    """Registrable domain of the From address (not of its display name, which anyone can set)."""
    addr = parseaddr(sender or "")[1]
    return _site(addr.rpartition("@")[2]) if "@" in addr else ""


def _names(host: str) -> set:
    """Company names in the host, whole labels: acme.wd5.myworkdayjobs.com -> {acme}, careers.acme.co.in -> {acme}."""
    labels = (host or "").lower().split(".")[:-1]
    vendors = {s.split(".")[0] for s in ATS_SENDERS}
    out = set()
    for lab in labels:
        name = "-".join(w for w in lab.split("-") if w and not GENERIC_LABEL_RX.match(w))  # careers-acme -> acme
        if len(name) >= 3 and name not in SECOND_LEVEL and name not in vendors:
            out.add(name)
    return out


def _from_site(sender: str, text: str, host: str) -> bool:
    """The mail is this site's: sent from its domain (or its ATS vendor's), or it names the company."""
    site, frm = _site(host), _sender_site(sender)
    if frm and (frm == site or frm in ATS_SENDERS.get(site, ())):
        return True
    return any(re.search(r"\b" + r"[\s-]?".join(map(re.escape, n.split("-"))) + r"\b", text, re.I) for n in _names(host))


def _site(host: str) -> str:
    """Registrable domain: careers.acme.com -> acme.com, jobs.acme.co.in -> acme.co.in."""
    parts = (host or "").lower().strip(".").split(".")
    if len(parts) >= 3 and len(parts[-1]) == 2 and parts[-2] in SECOND_LEVEL:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def extract(subject: str, body: str, host: str, sender: str = "") -> dict:
    """-> {"code": str|None, "link": str|None}. A link counts only on the site's own domain and when it looks like a
    verification action; a number counts only next to a word like code / OTP / verification, and only in a mail from
    the site (its domain or ATS vendor) or naming the company, so another site's or a bank's OTP is never typed in."""
    text = f"{subject}\n{body}"
    plain = re.sub(r"<[^>]+>", " ", re.sub(r"<(style|script)\b.*?</\1\s*>", " ", text, flags=re.I | re.S))
    from_site = _from_site(sender, plain, host)
    m = CODE_RX.search(plain) if from_site else None
    code = m.group(1) if m else None
    if from_site and SECURITY_SUBJECT_RX.search(subject or ""):
        g = SECURITY_CODE_RX.search(plain)
        code = g.group(1) if g else code
    site, link = _site(host), None
    for url in LINK_RX.findall(text):
        url = url.rstrip(".,;)")
        if _site(urlparse(url).hostname or "") == site and ACTION_RX.search(url):
            link = url
            break
    return {"code": code, "link": link}


def _body(msg) -> str:
    plain, html = "", ""
    for part in msg.walk():
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        cs = part.get_content_charset() or "utf-8"
        if part.get_content_type() == "text/plain":
            plain += payload.decode(cs, errors="replace")
        elif part.get_content_type() == "text/html":
            html += payload.decode(cs, errors="replace")
    stripped_plain = plain.strip()
    if html and (
        not stripped_plain
        or re.fullmatch(r"(?:no html|html only|please enable html.*|view (?:this )?(?:email|message) in (?:an? )?(?:html|browser).*)", stripped_plain, re.I)
    ):
        return html
    if html and len(stripped_plain) < 40:
        html_text = " ".join(re.sub(r"<[^>]+>", " ", re.sub(r"<(style|script)\b.*?</\1\s*>", " ", html, flags=re.I | re.S)).split())
        if len(html_text) >= max(len(stripped_plain) * 3, 60):
            return html
    return plain or html


def _sent_at(msg) -> float:
    try:
        return parsedate_to_datetime(msg.get("Date", "")).timestamp()
    except (TypeError, ValueError):
        return 0.0


APPLICATION_TO_RX = re.compile(r"application to\s+(.+?)\s*$", re.I)
LEGAL_SUFFIX_RX = re.compile(r"[\s,.]+(inc|ltd|llc|llp|plc|gmbh|corp|corporation|limited|pvt|private|co)\.?$", re.I)


def _employer_key(company: str) -> str:
    """Complete normalized employer name: 'Alpha Labs Pvt. Ltd.' -> 'alpha labs'."""
    name = (company or "").strip()
    while LEGAL_SUFFIX_RX.search(name):
        name = LEGAL_SUFFIX_RX.sub("", name).strip()
    return " ".join(re.findall(r"[a-z0-9&]+", name.lower()))


def _binding(subject: str, text: str, company: str, extra_companies: tuple[str, ...] = ()) -> str:
    """'bound' (the subject names this application's employer), 'foreign' (it names another employer's application)
    or 'unbound' (it names no employer, e.g. a vendor-wide sign-up code). N13: the complete normalized names are
    compared, so 'Alpha' never takes a mail for 'Alpha Labs'; a name only mentioned in the body proves nothing and
    is unbound (taken only by the lane holding the platform's lock). `extra_companies` are additional complete
    employer names for this application (e.g. a Greenhouse board display name for a slug-stored company) and
    are compared with the same strict whole-name equality."""
    candidates = {_employer_key(company)} | {_employer_key(c) for c in (extra_companies or ())}
    candidates.discard("")
    if not candidates:
        return "unbound"  # the caller did not say which employer: it can only be checked by the lock
    named = APPLICATION_TO_RX.search(subject or "")
    if not named:
        return "unbound"
    named_key = _employer_key(named.group(1))
    return "bound" if named_key and named_key in candidates else "foreign"


def _message_key(msg, got: dict) -> str:
    mid = (msg.get("Message-ID") or "").strip()
    raw = mid or "|".join([msg.get("From", ""), msg.get("Subject", ""), msg.get("Date", ""), str(got)])
    return "verify_mail_claim:" + hashlib.sha256(raw.encode("utf-8", "replace")).hexdigest()


def _claimed(key: str) -> bool:
    with core.db() as db:
        return db.execute("SELECT 1 FROM kv WHERE key=?", (key,)).fetchone() is not None


def _claim(key: str) -> bool:
    """Atomically take one message: its code or link is used by exactly one application (L9)."""
    with core.db() as db:
        return db.execute("INSERT OR IGNORE INTO kv(key,value) VALUES(?,?)",
                          (key, json.dumps({"at": core.now_iso()}))).rowcount == 1


def _wait_lock_path(host: str) -> Path:
    """One lock per recruiting platform (registrable domain): only its holder may take a mail naming no employer."""
    return Path(core.DB_PATH).with_name(f"{Path(core.DB_PATH).name}.mailwait-{_site(host) or 'unknown'}.lock")


CHALLENGE_WAIT_SEC = 200  # another lane's open challenge on the platform (mail wait 180 s) is waited for this long
_held = threading.local()


@contextmanager
def challenge(host: str, timeout: float = CHALLENGE_WAIT_SEC):
    """N13: hold the platform's wait lock from BEFORE the click that makes the site send a code until that code is
    used, so at most one lane per platform has an open challenge and a mail that cannot name its application (two
    roles at one employer, a vendor-wide code) can only be this lane's. TimeoutError when another lane keeps it."""
    import site_accounts
    site = _site(host) or "unknown"
    sites = _held.__dict__.setdefault("sites", set())
    if site in sites:
        yield  # already held by this thread
        return
    with site_accounts.file_lock(_wait_lock_path(host), timeout):
        sites.add(site)
        try:
            yield
        finally:
            sites.discard(site)


def _scan(m, host: str, since: float, company: str = "", take_unbound: bool = True,
          extra_companies: tuple[str, ...] = ()) -> dict:
    day = (datetime.fromtimestamp(since) - timedelta(days=1)).strftime("%d-%b-%Y")
    for box in BOXES:
        typ, _ = m.select(box, readonly=True)
        if typ != "OK":
            continue
        typ, data = m.search(None, f'(SINCE "{day}")')
        if typ != "OK" or not data or not data[0]:
            continue
        for num in reversed(data[0].split()[-20:]):
            typ, msg_data = m.fetch(num, "(RFC822)")
            if typ != "OK" or not msg_data or not msg_data[0]:
                continue
            msg = emaillib.message_from_bytes(msg_data[0][1])
            if _sent_at(msg) < since - 60:  # older than this sign-up (one minute of clock skew allowed)
                continue
            subject, body = _decode_str(msg.get("Subject", "")), _body(msg)
            got = extract(subject, body, host, _decode_str(msg.get("From", "")))
            if not (got["code"] or got["link"]):
                continue
            key = _message_key(msg, got)
            if _claimed(key):
                continue  # another application already used this mail
            binding = _binding(subject, f"{subject}\n{body}", company, extra_companies=extra_companies)
            if binding == "foreign" or (binding == "unbound" and not take_unbound):
                continue
            if _claim(key):
                return got
    return {}


def fetch_since(profile: dict, since: float, imap_factory=None, limit: int = 100) -> list | None:
    """Read-only: mails sent at/after `since` (one minute of clock skew), inbox then spam, newest first.
    -> [{"message_id", "sent_at", "sender", "subject", "body"}], [] when Gmail cannot be reached,
    None when Gmail is not linked. Mailboxes are selected read-only, so nothing is marked as read."""
    pw = core.read_secret("gmail_app_password")
    user = (profile.get("hr_outreach") or {}).get("gmail_user", "")
    if not pw or not user:
        return None
    factory = imap_factory or (lambda: imaplib.IMAP4_SSL("imap.gmail.com", timeout=25))
    day = (datetime.fromtimestamp(since) - timedelta(days=1)).strftime("%d-%b-%Y")
    out = []
    try:
        m = factory()
        m.login(user, pw.replace(" ", ""))
        try:
            for box in BOXES:
                typ, _ = m.select(box, readonly=True)
                if typ != "OK":
                    continue
                typ, data = m.search(None, f'(SINCE "{day}")')
                if typ != "OK" or not data or not data[0]:
                    continue
                for num in reversed(data[0].split()[-limit:]):
                    typ, msg_data = m.fetch(num, "(RFC822)")
                    if typ != "OK" or not msg_data or not msg_data[0]:
                        continue
                    msg = emaillib.message_from_bytes(msg_data[0][1])
                    sent = _sent_at(msg)
                    if sent < since - 60:
                        continue
                    out.append({"message_id": (msg.get("Message-ID") or "").strip(), "sent_at": sent,
                                "sender": _decode_str(msg.get("From", "")),
                                "subject": _decode_str(msg.get("Subject", "")), "body": _body(msg)})
        finally:
            m.logout()
    except (imaplib.IMAP4.error, OSError):
        return []
    return out


def wait_for(profile: dict, host: str, since: float, timeout: float = 180, poll: float = 10, imap_factory=None,
             sleep=time.sleep, now=time.time, company: str = "", extra_companies: tuple[str, ...] = (),
             stop=None) -> dict:
    """Poll Gmail until the site's verification mail arrives. -> {"code", "link"} or {} (timeout / Gmail not set up).

    company: the employer of this application. Two lanes can wait on one recruiting platform at once (L9): a mail
    naming this employer is taken at once, one naming another employer never, and one naming no employer only while
    holding that platform's wait lock (one lane at a time; challenge() takes it before the code is triggered). Each
    mail is claimed once, so one code is used once. stop() true (the STOP switch, N1): {} at once, even when a code
    has just been found, so nothing is typed in after STOP."""
    import site_accounts
    pw = core.read_secret("gmail_app_password")
    user = (profile.get("hr_outreach") or {}).get("gmail_user", "")
    if not pw or not user:
        return {}
    stopped = stop or (lambda: False)
    factory = imap_factory or (lambda: imaplib.IMAP4_SSL("imap.gmail.com", timeout=25))
    start = now()
    with ExitStack() as held:
        locked = (_site(host) or "unknown") in getattr(_held, "sites", ())
        while True:
            if stopped():
                return {}
            if not locked:
                try:
                    held.enter_context(site_accounts.file_lock(_wait_lock_path(host), 0))
                    locked = True
                except TimeoutError:
                    pass  # another lane waits on this platform: take only mails naming this employer
            try:
                m = factory()
                m.login(user, pw.replace(" ", ""))
                try:
                    got = _scan(m, host, since, company, take_unbound=locked, extra_companies=extra_companies)
                finally:
                    m.logout()
            except (imaplib.IMAP4.error, OSError):
                got = {}
            if stopped():
                return {}
            if got:
                return got
            if now() - start >= timeout:
                return {}
            sleep(poll)
