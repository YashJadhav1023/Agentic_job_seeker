"""job-hub contacts: find and verify the email address to send an application to.

Sources, best first:
  1. an address written in the job description itself ("send your resume to hr@acme.com")   -> high
  2. an HR-ish address published on the company's own website                               -> high
  3. a role inbox (careers@, hr@, ...) on the company domain that passes MX + SMTP probing  -> medium
  4. anything else we could not confirm (catch-all domain, probe blocked)                   -> low (never auto-sent)
Every address is checked against the suppression list. Verification results are cached in the hub DB.
An address published on a job listing, company site, lead-finder HR inbox, or public LinkedIn hiring post
('public hiring post:' on a corporate domain with MX) may also be emailed when its mailbox check cannot decide
because port 25 is blocked. Guesses (role_inbox, hr_person) and personal webmail still need a proven mailbox.
Optional: set REACHER_URL (a self-hosted https://github.com/reacherhq/check-if-email-exists backend) in
.secrets/reacher.env or the environment to use it instead of the built-in SMTP probe.
"""
import json, os, random, re, smtplib, socket, string
from datetime import datetime, timedelta
from urllib.parse import urlparse

import core

EMAIL_RE = re.compile(r"[a-z0-9][a-z0-9._%+\-]{0,63}@(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}", re.I)
OBFUSCATED = [  # "name [at] acme [dot] com", "name (at) acme.com", "name at acme dot com"
    (re.compile(r"\s*[\[\(\{]\s*at\s*[\]\)\}]\s*", re.I), "@"),
    (re.compile(r"\s*[\[\(\{]\s*dot\s*[\]\)\}]\s*", re.I), "."),
    (re.compile(r"(?<=[a-z0-9])\s+at\s+(?=[a-z0-9\-]+\s+dot\s+)", re.I), "@"),
    (re.compile(r"(?<=[a-z0-9\-])\s+dot\s+(?=[a-z]{2,})", re.I), "."),
]
JUNK_DOMAINS = {"example.com", "domain.com", "email.com", "yourcompany.com", "sentry.io", "wixpress.com",
                "linkedin.com", "naukri.com", "indeed.com", "glassdoor.com", "ambitionbox.com", "w3.org", "schema.org"}
AUTOMATED_LOCAL_TOKENS = (
    r"no[._-]?reply|do[._-]?not[._-]?reply|donotreply|mailer[._-]?daemon|postmaster|abuse|"
    r"opt[._-]?out|unsub(?:scribe)?|bounce[sd]?|notifications?|webmaster|"
    r"dpo|gdpr|eeo|accommodations?|accessibility|spam|dmca|copyright"
)
NON_RECRUITING_DEPT_TOKENS = r"privacy|legal|compliance|security|billing|fraud"
JUNK_LOCAL = re.compile(rf"(?:^|[._+\-])(?:{AUTOMATED_LOCAL_TOKENS})(?:$|[._+\-])", re.I)
NON_RECRUITING_DEPT = re.compile(rf"(?:^|[._+\-])(?:{NON_RECRUITING_DEPT_TOKENS})(?:$|[._+\-])", re.I)
RECRUITING_LOCAL_TOKEN = re.compile(
    r"(?:^|[._+\-])(?:hr|careers?|jobs?|recruiting|recruitment|recruiter|talent|hiring)(?:$|[._+\-])", re.I
)
JUNK_SUFFIX = (".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".css", ".js")
PERSONAL_PROVIDERS = {"gmail.com", "yahoo.com", "yahoo.in", "yahoo.co.in", "outlook.com", "hotmail.com", "rediffmail.com",
                      "live.com", "icloud.com", "proton.me", "protonmail.com"}
HR_LOCAL = re.compile(r"(hr|career|job|recruit|talent|hiring|people|human|resume|cv|apply|vacanc|opening)", re.I)
ROLE_INBOXES = ["careers", "hr", "jobs", "recruitment", "talent", "hiring", "humanresources", "recruiter"]
AGGREGATOR_DOMAINS = {  # never treat these as a company's own domain
    "linkedin.com", "naukri.com", "indeed.com", "glassdoor.com", "glassdoor.co.in", "ambitionbox.com", "facebook.com",
    "instagram.com", "twitter.com", "x.com", "youtube.com", "wikipedia.org", "crunchbase.com", "zaubacorp.com",
    "tofler.in", "justdial.com", "indiamart.com", "quora.com", "reddit.com", "medium.com", "github.com", "apollo.io",
    "zoominfo.com", "rocketreach.co", "cbinsights.com", "owler.com", "craft.co", "dnb.com", "thecompanycheck.com",
    "6figr.com", "comparably.com", "timesjobs.com", "shine.com", "foundit.in", "monster.com", "jooble.org",
    "simplyhired.com", "ziprecruiter.com", "instahyre.com", "wellfound.com", "cutshort.io", "jobsora.com", "google.com",
    "bing.com", "duckduckgo.com", "yelp.com", "mapquest.com", "pitchbook.com", "tracxn.com", "growjo.com", "leadiq.com",
    "signalhire.com", "rocketreach.com", "clay.com", "lusha.com", "hunter.io", "naukrigulf.com", "iimjobs.com", "hirist.tech",
}
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130.0 Safari/537.36"


# ---------------------------------------------------------------- extraction / classification
def deobfuscate(text: str) -> str:
    for rx, rep in OBFUSCATED:
        text = rx.sub(rep, text)
    return text


def is_junk_local(local: str) -> bool:
    """True for automated/opt-out locals always, and non-recruiting department locals unless paired with a recruiting token."""
    loc = (local or "").strip().lower()
    if not loc or JUNK_LOCAL.search(loc):
        return True
    return bool(NON_RECRUITING_DEPT.search(loc) and not RECRUITING_LOCAL_TOKEN.search(loc))


def is_junk_email(email: str) -> bool:
    """True for non-recruiting, automated, opt-out, privacy, legal, compliance or asset-like addresses."""
    e = (email or "").strip().lower().rstrip(".")
    local, sep, dom = e.partition("@")
    if not sep or not local or not dom:
        return True
    return (dom in JUNK_DOMAINS or is_junk_local(local)
            or e.endswith(JUNK_SUFFIX) or bool(re.search(r"@\d+x\.", e)))


def extract_emails(text: str) -> list:
    """Unique, lower-cased, junk-filtered addresses found in free text (JD, web page). Order of appearance."""
    seen, out = set(), []
    for m in EMAIL_RE.finditer(deobfuscate(text or "")):
        e = m.group(0).lower().rstrip(".")
        if e in seen or is_junk_email(e):
            continue
        seen.add(e)
        out.append(e)
    return out


def domain_of(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower()


def is_same_or_subdomain(domain: str, parent_domain: str) -> bool:
    domain = domain.lower().rstrip(".")
    parent = (parent_domain or "").lower().rstrip(".")
    return bool(parent) and (domain == parent or domain.endswith("." + parent))


def is_personal(email: str) -> bool:
    return domain_of(email) in PERSONAL_PROVIDERS


# Employer publication sources in hr_contacts.kind and find_contacts results.
PUBLISHED_KINDS = {"jd", "site", "hr_inbox"}
UNDECIDED_CHECKS = {"unknown", "catch_all"}  # the mailbox check could not prove or disprove the address


_LEGAL_WORDS = {"pvt", "private", "ltd", "limited", "llp", "inc", "llc", "corp", "corporation", "co", "plc", "gmbh", "ag",
                "sa"}


def company_owns_domain(company: str, domain: str) -> bool:
    """Match all distinctive words as labels, their concatenation, or the name without legal words."""
    from career_resolve import WORKDAY_GENERIC_COMPANY_WORDS as generic
    labels = set((domain or "").lower().split("."))
    words = [w for w in re.findall(r"[a-z0-9]+", (company or "").lower()) if w not in _LEGAL_WORDS]
    distinctive = [w for w in words if len(w) > 2 and w not in generic]
    return bool(distinctive) and (
        all(w in labels for w in distinctive) or "".join(distinctive) in labels or "".join(words) in labels
    )


_NON_EMPLOYER_TLD_RX = re.compile(r"(?:^|\.)(?:gov|mil|edu)(?:\.[a-z]{2,3})?$|(?:^|\.)ac\.[a-z]{2,3}$", re.I)
_DIRECTORY_COMPANY_RX = re.compile(
    r"^\s*(?:find\s+(?:a|an|the|[a-z]+\s+state)\s+.*employers?|self[- ]insured\s+employer)\b",
    re.I,
)


def is_non_employer_domain(domain: str) -> bool:
    """True for government, military, academic, or aggregator domains that must not receive cold HR outreach."""
    d = (domain or "").strip().lower().rstrip(".")
    if not d:
        return True
    if d in JUNK_DOMAINS or d in AGGREGATOR_DOMAINS or _NON_EMPLOYER_TLD_RX.search(d):
        return True
    return any(d.endswith("." + agg) for agg in AGGREGATOR_DOMAINS)


def is_directory_company(company: str) -> bool:
    """True when a web-directory page title (e.g. 'Find Washington state employers') was stored as a company name."""
    return bool(_DIRECTORY_COMPANY_RX.search((company or "").strip()))


def record_publication(db, email, company, kind, note):
    """A later, explicit publication can supersede a weak lead for the same employer."""
    domain = domain_of(email)
    if kind not in ("hr_inbox", "post") or is_personal(email) or is_junk_email(email):
        return
    if is_non_employer_domain(domain) or is_directory_company(company):
        return
    if not company_owns_domain(company, domain):
        return
    db.execute("UPDATE hr_contacts SET confidence='high',kind=?,note=?,found_at=? "
               "WHERE email=? AND lower(domain)=? AND lower(trim(company))=lower(trim(?)) "
               "AND confidence IN ('low','medium') AND status='new' "
               "AND NOT EXISTS (SELECT 1 FROM suppression WHERE key IN (?,?))",
               (kind, note, core.now_iso(), email, domain, company, email, domain))


def is_published_contact(kind: str, note: str = "") -> bool:
    """True for an employer-published address or public hiring post work email, never for one the hub guessed."""
    note = note or ""
    return (
        kind in PUBLISHED_KINDS
        or (kind == "job" and note.startswith("job listing:"))
        or (kind == "post" and note.startswith("public hiring post:"))
    )


# ---------------------------------------------------------------- suppression
def suppress(key: str, reason: str) -> None:
    with core.db() as c:
        c.execute("INSERT OR REPLACE INTO suppression(key,reason,at) VALUES(?,?,?)", (key.lower(), reason, core.now_iso()))


def is_suppressed(email: str) -> bool:
    with core.db() as c:
        return c.execute("SELECT 1 FROM suppression WHERE key IN (?,?)", (email.lower(), domain_of(email))).fetchone() is not None


# ---------------------------------------------------------------- DNS / SMTP verification
_PORT_25_AVAILABLE = None
VERIFY_CACHE_DAYS = 14
_VERIFY_CACHE_VERSION_KEY = "mailbox_verification_v2"


def smtp_port_status() -> str:
    """open | blocked | untested: whether this process could reach an MX on port 25. Blocked (AWS EC2 blocks outbound
    25 by default) means mailboxes outside Microsoft 365 can only be 'unknown', never 'valid'."""
    return {True: "open", False: "blocked"}.get(_PORT_25_AVAILABLE, "untested")


def mx_hosts(domain: str) -> list:
    import dns.resolver
    try:
        ans = dns.resolver.resolve(domain, "MX", lifetime=6)
        hosts = [str(r.exchange).rstrip(".") for r in sorted(ans, key=lambda r: r.preference)]
        return [host for host in hosts if host]
    except Exception:  # noqa: BLE001 - NXDOMAIN, NoAnswer, timeout all mean "cannot use"
        return []


def classify_probe(code_real, code_random) -> str:
    """Map SMTP RCPT reply codes to valid | catch_all | invalid | unknown."""
    if code_real in (250, 251):
        if code_random in (250, 251):
            return "catch_all"
        return "valid" if code_random in (550, 551, 553, 554) else "unknown"
    if code_real in (550, 551, 553, 554):
        return "invalid"
    return "unknown"


def smtp_probe(email: str, mail_from: str, timeout: int = 12) -> str:
    global _PORT_25_AVAILABLE
    hosts = mx_hosts(domain_of(email))
    if not hosts:
        return "no_mx"
    rnd = "".join(random.choices(string.ascii_lowercase, k=14)) + "@" + domain_of(email)

    if _PORT_25_AVAILABLE is not False:
        try:
            s = smtplib.SMTP(timeout=min(timeout, 2 if _PORT_25_AVAILABLE is None else timeout))
            s.connect(hosts[0], 25)
            _PORT_25_AVAILABLE = True
            s.ehlo(socket.getfqdn() or "localhost")
            s.mail(mail_from)
            code_real, _ = s.rcpt(email)
            code_rand, _ = s.rcpt(rnd) if code_real in (250, 251) else (None, b"")
            try:
                s.rset()
                s.quit()
            except smtplib.SMTPException:
                pass
            return classify_probe(code_real, code_rand)
        except (OSError, smtplib.SMTPException):
            if _PORT_25_AVAILABLE is None:
                _PORT_25_AVAILABLE = False

    # DNS proves only that the domain receives mail, never that a mailbox exists.
    try:
        ip = socket.gethostbyname(hosts[0])
        if not ip:
            return "no_mx"
    except Exception:
        return "no_mx"

    dom = domain_of(email)
    if dom in JUNK_DOMAINS or dom in AGGREGATOR_DOMAINS:
        return "invalid"
    local = email.split("@")[0].lower()
    if is_junk_local(local):
        return "invalid"

    h0 = hosts[0].lower()
    if "mail.protection.outlook.com" in h0:
        # Microsoft 365 answers "does this mailbox exist" over HTTPS, so no port 25 is needed.
        from verdict_tool import check_m365
        exists = check_m365(email, h0)
        if exists is True:
            return "valid"
        if exists is False:
            return "invalid"
    return "unknown"


def _reacher_url():
    return os.environ.get("REACHER_URL") or core.read_env_file("reacher.env").get("REACHER_URL")


def reacher_check(email: str):
    url = _reacher_url()
    if not url:
        return None
    import requests
    try:
        # Support both legacy v0 API (/v0/check_email) and modern check-if-email-exists (POST /)
        u = url.rstrip("/")
        r = requests.post(u + "/v0/check_email", json={"to_email": email}, timeout=40)
        if r.status_code == 404:
            r = requests.post(u + "/", json={"to_emails": [email]}, timeout=40)
        data = r.json()
        if isinstance(data, list) and data:
            data = data[0]
        reach = data.get("is_reachable")
        # A risky verdict alone doesn't demonstrate that the domain is catch-all.
        smtp = data.get("smtp") or {}
        if reach == "safe" and smtp.get("is_deliverable") is True and smtp.get("is_catch_all") is False:
            return "valid"
        if reach == "risky" and smtp.get("is_catch_all") is True:
            return "catch_all"
        return "invalid" if reach == "invalid" else "unknown"
    except Exception:  # noqa: BLE001
        return None


def _invalidate_legacy_verification_cache(c):
    """Old positive cache rows may have been generated from MX alone.

    Atomically invalidate them once per database before using or writing the
    corrected cache. The existing kv table avoids a schema migration.
    """
    if not c.execute("SELECT 1 FROM kv WHERE key=?", (_VERIFY_CACHE_VERSION_KEY,)).fetchone():
        c.execute("BEGIN IMMEDIATE")
        if not c.execute("SELECT 1 FROM kv WHERE key=?", (_VERIFY_CACHE_VERSION_KEY,)).fetchone():
            c.execute("DELETE FROM email_checks WHERE result IN ('valid','catch_all')")
            c.execute("INSERT INTO kv(key,value) VALUES(?,?)", (_VERIFY_CACHE_VERSION_KEY, "1"))


def verify_email(email: str, mail_from: str = "", use_cache: bool = True) -> str:
    """Return valid | catch_all | invalid | unknown | no_mx | bad_syntax. Cached 14 days."""
    email = email.strip().lower()
    if not EMAIL_RE.fullmatch(email):
        return "bad_syntax"
    cutoff = (datetime.now() - timedelta(days=VERIFY_CACHE_DAYS)).isoformat()
    with core.db() as c:
        _invalidate_legacy_verification_cache(c)
        row = c.execute("SELECT result, checked_at FROM email_checks WHERE email=?", (email,)).fetchone()
    if use_cache and row and row["checked_at"] and cutoff <= row["checked_at"] <= datetime.now().isoformat() and row["result"] != "unknown":
        return row["result"]
    res = reacher_check(email) or smtp_probe(email, mail_from or "verify@localhost")
    with core.db() as c:
        c.execute("INSERT OR REPLACE INTO email_checks(email,result,checked_at) VALUES(?,?,?)", (email, res, datetime.now().isoformat()))
    return res



# ---------------------------------------------------------------- company domain + site crawl
def _slug(company: str) -> str:
    c = re.sub(r"\b(pvt|private|ltd|limited|llp|inc|llc|corp|corporation|technologies|technology|solutions|services|software|"
               r"systems|india|global|group|consulting|infotech|labs?)\b\.?", " ", company.lower())
    return re.sub(r"[^a-z0-9]", "", c)


def _company_tokens(company: str) -> list:
    return [t for t in re.split(r"[^a-z0-9]+", company.lower()) if len(t) > 2
            and t not in {"pvt", "ltd", "limited", "private", "llp", "inc", "llc", "the", "and", "india", "technologies",
                          "technology", "solutions", "services", "software", "systems", "global", "group"}]


def _site_mentions_company(domain: str, company: str) -> bool:
    import requests
    toks = _company_tokens(company)
    if not toks:
        return False
    try:
        r = requests.get("https://" + domain, headers={"User-Agent": UA}, timeout=8)
        head = r.text[:60000].lower()
        return all(t in head for t in toks[:2])
    except Exception:  # noqa: BLE001
        return False


def resolve_domain(company: str, hint_url: str = "") -> str:
    """Company name -> its own website domain ('' if not confidently found). Cached."""
    company = (company or "").strip()
    if hint_url:
        d = urlparse(hint_url if "//" in hint_url else "//" + hint_url).netloc.lower().removeprefix("www.")
        if d and d not in AGGREGATOR_DOMAINS and mx_hosts(d):
            return d
    if not company:
        return ""
    key = company.lower()
    with core.db() as c:
        row = c.execute("SELECT domain FROM domains WHERE company=?", (key,)).fetchone()
    if row:
        return row["domain"]
    dom, src = "", ""
    try:
        from ddgs import DDGS
        for hit in DDGS().text(f"{company} official website careers", max_results=6):
            d = urlparse(hit.get("href", "")).netloc.lower().removeprefix("www.")
            if d and not any(d == a or d.endswith("." + a) for a in AGGREGATOR_DOMAINS):
                if _site_mentions_company(d, company) and mx_hosts(d):
                    dom, src = d, "search"
                    break
    except Exception:  # noqa: BLE001 - DDG rate-limits; fall through to guessing
        pass
    if not dom:
        slug = _slug(company)
        if len(slug) >= 4:
            for tld in (".com", ".in", ".co.in", ".io", ".ai"):
                d = slug + tld
                if mx_hosts(d) and _site_mentions_company(d, company):
                    dom, src = d, "guess"
                    break
    with core.db() as c:
        c.execute("INSERT OR REPLACE INTO domains(company,domain,source,at) VALUES(?,?,?,?)", (key, dom, src, core.now_iso()))
    return dom


def crawl_site_emails(domain: str, max_pages: int = 4) -> list:
    """Addresses published on the company's own site (home, careers, contact, about)."""
    import requests
    found = []
    for path in ("", "/careers", "/contact", "/contact-us", "/about")[:max_pages + 1]:
        try:
            r = requests.get(f"https://{domain}{path}", headers={"User-Agent": UA}, timeout=8)
            if r.status_code == 200:
                for e in extract_emails(r.text):
                    if is_same_or_subdomain(domain_of(e), domain) and e not in found:
                        found.append(e)
        except Exception:  # noqa: BLE001
            continue
    return found


# ---------------------------------------------------------------- orchestration
CONF_ORDER = {"high": 0, "medium": 1, "low": 2}


def find_contacts(company: str, jd_text: str = "", site_hint: str = "", mail_from: str = "", probe: bool = True) -> list:
    """Return candidate recipients [{email, confidence, source, verify}] best first. Never returns suppressed addresses."""
    out, seen = [], set()

    def add(email, conf, source, verify=""):
        if email in seen or is_suppressed(email):
            return
        seen.add(email)
        out.append({"email": email, "confidence": conf, "source": source, "verify": verify})

    for e in extract_emails(jd_text):  # 1. address in the JD itself: the poster asked for applications there
        if mx_hosts(domain_of(e)):
            v = verify_email(e, mail_from)
            add(e, "high", "jd", v)
    domain = resolve_domain(company, site_hint)
    if domain:
        for e in crawl_site_emails(domain):  # 2. published on the company site
            if HR_LOCAL.search(e.split("@")[0]):
                v = verify_email(e, mail_from)
                add(e, "high", "site", v)
        if probe and not any(c["confidence"] == "high" for c in out):  # 3. verified role inboxes
            probes = 0
            for local in ROLE_INBOXES:
                if probes >= 5:
                    break
                e = f"{local}@{domain}"
                res = verify_email(e, mail_from)
                probes += 1
                if res == "valid":
                    add(e, "medium", "role_inbox", res)
                    break
                if res == "catch_all":
                    # the domain accepts every address, so this inbox may not exist or be read: never spend the daily
                    # email cap on it (low = not auto-sent)
                    add(e, "low", "role_inbox", res)
                    break
                if res == "unknown":
                    add(e, "low", "role_inbox", res)

    out.sort(key=lambda c: CONF_ORDER[c["confidence"]])
    return out
