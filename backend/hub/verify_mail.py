"""Find the verification code or link a career site emails after sign-up (read-only Gmail IMAP, inbox then spam)."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
import hashlib
import imaplib  # noqa: F401 - tests replace the connection here
import json
import re
import sys
import threading
import time
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime, parseaddr
from html import unescape
from pathlib import Path
from urllib.parse import urlparse

import core
import mail_reader
from mail_reader import text as _decode_str

CODE_WORD_RX = re.compile(
    r"\b\w*code\b|\bc[oó]digo\b|\botp\b|\bpin\b|\bverification\b|\bone[- ]time\b|"  # "code" ends many words: passcode, Bestätigungscode
    r"\b(?:kod(?:u|em)?|koodi|codice|κωδικός|код)\b|"
    r"コード|認証番号|验证码|驗證碼|인증\s?(?:번호|코드)|رمز|קוד|कोड", re.I)
# Chinese, Japanese and Korean put no space around a number: their letters beside it do not make it part of a word.
_LETTER = r"[^\W\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]"
CODE_SHAPE_RX = re.compile(r"(?<![@/#.,+-])(?<!" + _LETTER + r")(?:(?P<d>\d{4,8})|(?P<s>\d{3}[ -]\d{3})|(?P<m>(?=[A-Z0-9]*\d)(?=[A-Z0-9]*[A-Z])[A-Z0-9]{5,8}))(?![@/%]|[.,-]\d)(?!" + _LETTER + r")")
_MONTH = r"(?:jan|feb|m[aä]r|apr|ma[iy]|jun|jul|aug|sep|o[ck]t|nov|de[cz]|ene|abr|ago|dic|f[eé]v|avr|ao[uû]|d[eé]c)[^\W\d_]*"
# A number in one of these is a date, a price, a phone number, a postal code or the number of a job, whatever stands near it.
NOT_CODE_RX = re.compile(
    r"\b(?:kod pocztowy|código postal|codice (?:postale|fiscale|sconto)|code postal|kod rabatowy)\b(?:\W{0,4}(?=[\w-]*\d)[\w-]{3,12}\b)?|"
    r"\b(?:pin|zip|post|postal|area|country|job|req|requisition|ref|reference|vacancy|position|posting|employee|company|branch|"
    r"promo|discount|coupon|referral|offer|product|project|tracking|error)[ -]?code\b(?:\W{0,4}(?=[\w-]*\d)[\w-]{3,12}\b(?: \d{3}\b)?)?|"
    r"\b(?:india|pune|mumbai|bangalore|bengaluru|hyderabad|chennai|delhi|kolkata|noida|gurgaon|gurugram|ahmedabad|maharashtra|karnataka|telangana|"
    r"tamil nadu|gujarat|haryana|uttar pradesh|west bengal|kerala)[ .,\u2013-]{1,4}(?:pin\W{0,4})?\d{3} ?\d{3}\b|\b1[89]00[ -]\d{2,4}[ -]\d{2,4}\b|"
    r"https?://\S+|\+\d[\d ()-]{7,}|(?:[$€£₹]|\b(?:rs|inr|usd|eur)\b\.?)\s*[\d.,]+|"
    rf"\b\d{{1,2}}(?:st|nd|rd|th)?[ ./-](?:\d{{1,2}}|{_MONTH})\.?,?[ ./-]\d{{2,4}}\b|\b{_MONTH}\.? \d{{1,2}},? \d{{4}}\b|" r"\b\d{4}-\d{2}-\d{2}\b|"
    r"(?:\(c\)|©|copyright)\W*\d{4}(?:\W+\d{4})?|\b\d{4} (?:\(c\)|©)", re.I)
CODE_NEAR = 120  # characters between the code and the word that names it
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


def _find_code(text: str) -> str | None:
    """The one code of the mail: of everything shaped like a code, the one nearest to a word that names it. None when two
    different ones are equally near: the owner is asked instead of guessing."""
    text = NOT_CODE_RX.sub(lambda m: " " * len(m.group()), text)
    words = [(m.start(), m.end()) for m in CODE_WORD_RX.finditer(text)]
    found: dict[str, int] = {}
    for m in CODE_SHAPE_RX.finditer(text):
        value = re.sub(r"[ -]", "", m.group())
        after = min((m.start() - e for s, e in words if e <= m.start()), default=CODE_NEAR + 1)
        before = min((s - m.end() for s, e in words if s >= m.end()), default=CODE_NEAR + 1)
        near = min(after, before + 10)  # "code: 1234" is more usual than "1234 is your code"
        if near > CODE_NEAR or re.fullmatch(r"(?:19|20)\d\d", value) and after > 6:  # a bare year needs "code: 2026"
            continue
        found[value] = min(near, found.get(value, near))
    ranked = sorted(found.items(), key=lambda kv: kv[1])
    if not ranked or len(ranked) > 1 and ranked[1][1] == ranked[0][1]:
        return None
    return ranked[0][0]


def extract(subject: str, body: str, host: str, sender: str = "") -> dict:
    """-> {"code": str|None, "link": str|None}. A link counts only on the site's own domain and when it looks like a
    verification action; a number counts only next to a word like code / OTP / verification, and only in a mail from
    the site (its domain or ATS vendor) or naming the company, so another site's or a bank's OTP is never typed in."""
    text = f"{subject}\n{body}"
    plain = re.sub(r"<[^>]+>", " ", re.sub(r"<(style|script)\b.*?</\1\s*>", " ", text, flags=re.I | re.S))
    from_site = _from_site(sender, plain, host)
    code = _find_code(unescape(plain)) if from_site else None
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
        if part.get_content_type() == "text/plain":
            plain += mail_reader.payload(part)
        elif part.get_content_type() == "text/html":
            html += mail_reader.payload(part)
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


def _received_at(msg) -> float:
    """The mailbox's own clock; the sender's only when the mailbox does not say it."""
    return getattr(msg, "arrived", 0.0) or _sent_at(msg)


def _sent_at(msg) -> float:
    try:
        return parsedate_to_datetime(_decode_str(msg.get("Date", ""))).timestamp()
    except (TypeError, ValueError, OverflowError):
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
    raw = _decode_str(msg.get("Message-ID", "")).strip() or "|".join(
        [_decode_str(msg.get(h, "")) for h in ("From", "Subject", "Date")] + [str(got)])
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
          extra_companies: tuple[str, ...] = (), first: dict | None = None) -> dict:
    """first: {mailbox: number of its newest mail} at the first look of this wait, filled here. What stands behind it came since."""
    found: dict = {}
    first = {} if first is None else first

    def look(msg) -> None:
        came_since = not getattr(msg, "arrived", 0.0) and getattr(msg, "number", 0) > known
        if not came_since and _received_at(msg) < since - 60:  # older than this sign-up (one minute of clock skew allowed)
            return
        subject, body = _decode_str(msg.get("Subject", "")), _body(msg)
        got = extract(subject, body, host, _decode_str(msg.get("From", "")))
        if not (got["code"] or got["link"]):
            return
        key = _message_key(msg, got)
        if _claimed(key):
            return  # another application already used this mail
        binding = _binding(subject, f"{subject}\n{body}", company, extra_companies=extra_companies)
        if binding == "foreign" or (binding == "unbound" and not take_unbound):
            return
        if _claim(key):
            found.update(got)
    for box in BOXES:
        known, newest = first.get(box, float("inf")), 0
        for msg in mail_reader.messages(m, box, since, 20):
            newest = max(newest, getattr(msg, "number", 0))
            mail_reader.guarded(look, msg, "code search")
            if found:
                return found
        first.setdefault(box, newest)
    return {}


class Unread(list):
    """No mails, because Gmail could not be read: `error` says why. Equal to [] for callers that only want mails."""
    error = ""


READ_AGAIN_SEC = 86400  # an attempt can become uncertain hours after its receipt came in and was read


def fetch_since(profile: dict, since: float, imap_factory=None, limit: int = 100) -> list | None:
    """Read-only: mails received at/after `since` (one minute of clock skew), inbox then spam, newest first. The newest `limit` of
    each mailbox are read every time, and behind them everything back to the last completed reading: days without Gmail, or
    many other mails, leave no gap.
    -> [{"message_id", "sent_at", "sender", "subject", "body"}], an empty Unread with its error when Gmail cannot be
    read, None when Gmail is not linked. Mailboxes are selected read-only, so nothing is marked as read."""
    if not mail_reader.linked(profile)[0]:
        return None
    out, started = [], time.time()
    key, user = "verify_mail:receipts_read", hashlib.sha256(mail_reader.linked(profile)[0].encode()).hexdigest()[:12]
    last = core.kv_get(key)
    last = last if isinstance(last, dict) and last.get("user") == user and last["since"] <= since + 1 else None
    back_to = max(since, min(last["at"], started) - READ_AGAIN_SEC) if last else since

    def keep(msg) -> None:
        sent = _received_at(msg)
        if sent >= since - 60:
            out.append({"message_id": _decode_str(msg.get("Message-ID", "")).strip(), "sent_at": sent,
                        "sender": _decode_str(msg.get("From", "")),
                        "subject": _decode_str(msg.get("Subject", "")), "body": _body(msg)})
    try:
        with mail_reader.session(profile, imap_factory) as m:
            for box in BOXES:
                for n, msg in enumerate(mail_reader.messages(m, box, since, sys.maxsize), 1):
                    if n > limit and 0 < _received_at(msg) < back_to - 60:
                        break
                    mail_reader.guarded(keep, msg, "receipts")
    except mail_reader.MailFault as fault:
        unread = Unread()
        unread.error = str(fault)
        return unread
    core.kv_set(key, {"at": started, "since": last["since"] if last else since, "user": user})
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
    if not mail_reader.linked(profile)[0]:
        return {}
    stopped = stop or (lambda: False)
    start, first = now(), {}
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
                with mail_reader.session(profile, imap_factory) as m:
                    got = _scan(m, host, since, company, take_unbound=locked, extra_companies=extra_companies, first=first)
            except mail_reader.MailFault as fault:
                if fault.kind == "login":  # waiting cannot help, and repeated refused logins can lock the mailbox
                    return {}
                got = {}
            if stopped():
                return {}
            if got:
                return got
            if now() - start >= timeout:
                return {}
            sleep(poll)
