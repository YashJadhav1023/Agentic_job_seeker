"""job-hub contacts: find and verify the email address to send an application to.

Sources, best first:
  1. an address written in the job description itself ("send your resume to hr@acme.com")   -> high
  2. an HR-ish address published on the company's own website                               -> high
  3. a role inbox (careers@, hr@, ...) on the company domain that passes MX + SMTP probing  -> medium
  4. anything else we could not confirm (catch-all domain, probe blocked)                   -> low (never auto-sent)
A general inbox (info@) counts as published only when the employer's page asks for applications at that address.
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
# "hr" and "cv" only as a word of their own: "chris@", "shruti@" and "hrithik@" are people, not recruiting inboxes.
HR_LOCAL = re.compile(
    r"(?:^|[._+\-\d])(?:hr|cv)(?:$|[._+\-\d]|[dms]$|bp$|team|desk|dept|dep|cell|india|global|admin|ops|info|support|help|"
    r"mail|head|exec|manager|contact|jobs?)|(?:india|team|corp|group|global|the|my|contact|mail|info|send|your)(?:hr|cv)$|"
    r"career|job|recruit|talent|hiring|people|human|resume|apply|vacanc|opening", re.I)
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


def is_recruiting_local(local: str, domain: str = "") -> bool:
    """A recruiting inbox name; the company's own name glued to it ("acmehr@acme.com") does not hide it."""
    if HR_LOCAL.search(local):
        return True
    label = (domain or "").lower().removeprefix("www.").split(".")[0]
    return len(label) > 2 and label in local.lower() and bool(HR_LOCAL.search(local.lower().replace(label, ".")))


def is_personal(email: str) -> bool:
    return domain_of(email) in PERSONAL_PROVIDERS


# Employer publication sources in hr_contacts.kind and find_contacts results.
PUBLISHED_KINDS = {"jd", "site", "hr_inbox"}
UNDECIDED_CHECKS = {"unknown", "catch_all"}  # the mailbox check could not prove or disprove the address


_LEGAL_WORDS = {"pvt", "private", "ltd", "limited", "llp", "inc", "llc", "corp", "corporation", "co", "plc", "gmbh", "ag",
                "sa"}


_GLUED_LEGAL_RX = re.compile(r"^\s*([a-z0-9]{3,}?)(?:pvt|private)?(?:limited|ltd)\s*$", re.I)  # board slugs: "acmelimited"


def _name_words(company: str) -> list:
    """Company name in lower-case words without its legal form."""
    name = _GLUED_LEGAL_RX.sub(r"\1", company or "")
    return [w for w in re.findall(r"[a-z0-9]+", name.lower()) if w not in _LEGAL_WORDS]


def _distinctive_words(company: str) -> list:
    from career_resolve import WORKDAY_GENERIC_COMPANY_WORDS as generic
    return [w for w in _name_words(company) if len(w) > 2 and w not in generic]


_UNNAMED_EMPLOYER_RX = re.compile(
    r"^\W*(?:(?:an?|the|our|my)\s+)?(?:company\s+(?:name\s+)?)?(?:confidential|anonymous|undisclosed|unknown|hidden|nan|none|"
    r"n/?a|not\s+(?:disclosed|specified|available|mentioned|provided)|company|client|employer|hiring\s+(?:company|client)|"
    r"(?:hiring\s+)?for\s+(?:a\s+|our\s+)?client)(?:\s+(?:company|client|employer|name|organi[sz]ation|careers?|jobs?|posting))*\W*$",
    re.I)


def is_unnamed_employer(company: str) -> bool:
    """True for a posting that hides its employer ("Confidential"): such postings are not one company."""
    return bool(_UNNAMED_EMPLOYER_RX.match(company or ""))


def company_key(company: str) -> str:
    """One key for the same employer written with or without its legal form ("Acme Private Limited" = "Acme").
    '' when the posting does not name its employer."""
    if is_unnamed_employer(company):
        return ""
    return "".join(_name_words(company)) or (company or "").strip().lower()


def company_owns_domain(company: str, domain: str) -> bool:
    """Match all distinctive words as labels, their concatenation, or the name without legal words."""
    labels = set((domain or "").lower().split("."))
    words, distinctive = _name_words(company), _distinctive_words(company)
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
    if kind not in ("hr_inbox", "post", "site", "jd") or is_personal(email) or is_junk_email(email):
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
        or (kind == "hr_person" and note.startswith("published on website"))  # lead-finder read it on the company site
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
_NEGATIVE_CACHE_VERSION_KEY = "mailbox_verification_negative_v1"


def smtp_port_status() -> str:
    """open | blocked | untested: whether this process could reach an MX on port 25. Blocked (AWS EC2 blocks outbound
    25 by default) means mailboxes outside Microsoft 365 can only be 'unknown', never 'valid'."""
    return {True: "open", False: "blocked"}.get(_PORT_25_AVAILABLE, "untested")


_MX_UNDECIDED = set()  # domains whose last MX lookup failed on our side (timeout, resolver error)


def mx_hosts(domain: str) -> list:
    import dns.resolver
    _MX_UNDECIDED.discard(domain)
    try:
        ans = dns.resolver.resolve(domain, "MX", lifetime=6)
        hosts = [str(r.exchange).rstrip(".") for r in sorted(ans, key=lambda r: r.preference)]
        return [host for host in hosts if host]
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except Exception:  # noqa: BLE001 - cannot use the domain now, but this does not prove it has no mail server
        _MX_UNDECIDED.add(domain)
        return []


def _mx_resolves(hosts: list) -> bool | None:
    """True when any mail host has an address, False when none exists, None when DNS could not answer."""
    undecided = False
    for host in hosts[:4]:
        try:
            if socket.gethostbyname(host):
                return True
        except socket.gaierror as exc:
            undecided = undecided or exc.errno == socket.EAI_AGAIN
        except Exception:  # noqa: BLE001
            pass
    return None if undecided else False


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
        return "unknown" if domain_of(email) in _MX_UNDECIDED else "no_mx"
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
    resolves = _mx_resolves(hosts)
    if not resolves:
        return "unknown" if resolves is None else "no_mx"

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
            # This asks for a sign-in account. careers@/hr@ is often a distribution list or alias without one,
            # so the answer disproves a person's mailbox but not a role inbox.
            return "unknown" if is_recruiting_local(local, dom) else "invalid"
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
    # Older negatives may come from a DNS timeout or a role inbox without a Microsoft sign-in account: check them again
    # once. Bounced and opted-out addresses stay blocked by the suppression table.
    if not c.execute("SELECT 1 FROM kv WHERE key=?", (_NEGATIVE_CACHE_VERSION_KEY,)).fetchone():
        c.execute("DELETE FROM email_checks WHERE result IN ('invalid','no_mx')")
        c.execute("INSERT OR IGNORE INTO kv(key,value) VALUES(?,?)", (_NEGATIVE_CACHE_VERSION_KEY, "1"))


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
DOMAIN_RETRY_DAYS = 3    # "no website found" is an open question, not a permanent fact
GUESS_RETRY_DAYS = 14
TRUSTED_DOMAIN_SOURCES = ("search", "site")  # search result or job-supplied site that names the employer; never a guess
last_lookup: dict = {}   # what the latest find_contacts() call could and could not reach (see lookup_gap)


def _slug(company: str) -> str:
    c = re.sub(r"\b(pvt|private|ltd|limited|llp|inc|llc|corp|corporation|technologies|technology|solutions|services|software|"
               r"systems|india|global|group|consulting|infotech|labs?)\b\.?", " ",
               _GLUED_LEGAL_RX.sub(r"\1", company).lower())
    return re.sub(r"[^a-z0-9]", "", c)


def _company_tokens(company: str) -> list:
    company = _GLUED_LEGAL_RX.sub(r"\1", company)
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


def _site_names_employer(domain: str, company: str) -> bool:
    """Stricter than _site_mentions_company: every distinctive word of the name where a site says whose it is (title,
    main heading, site name, copyright line). A name elsewhere may be a client: agencies and vendors list those."""
    words = _distinctive_words(company)
    if is_unnamed_employer(company) or sum(map(len, words)) < 5:
        return False  # too short or generic to prove anything
    page = _fetch_page(domain, "") or _fetch_page("www." + domain, "")
    parts = re.findall(r"(?is)<(?:title|h1)\b[^>]*>(.*?)</(?:title|h1)>", page)
    parts += [tag for tag in re.findall(r"(?is)<meta\b[^>]*>", page) if re.search(r"site_name|application-name", tag, re.I)]
    parts += re.findall(r"(?i)(?:\u00a9|\bcopyright\b|\(c\)).{0,80}", _visible_text(page))
    return any(all(re.search(rf"\b{re.escape(w)}\b", _visible_text(part).strip() or part, re.I) for w in words) for part in parts)


def employer_host(url: str) -> str:
    """Host of a link on an employer's own site, '' for job boards, ATS tenants and shared hosting."""
    from career_apply_browser import _registrable_domain
    url = str(url or "").strip()
    try:
        host = (urlparse(url if "//" in url else "//" + url).hostname or "").removeprefix("www.")
    except ValueError:
        return ""
    base = _registrable_domain(host)
    return "" if not base or is_non_employer_domain(host) or is_non_employer_domain(base) else host


def _mail_domain(host: str, company: str = "") -> str:
    """The host, or its registrable parent (careers.acme.com -> acme.com), whichever receives mail. The parent must be
    the employer's too: acme.some-ats.com is a customer page, and some-ats.com is the software vendor."""
    from career_apply_browser import _registrable_domain
    if mx_hosts(host):
        return host
    parent = _registrable_domain(host)
    if parent and parent != host and mx_hosts(parent) and (
            not company or company_owns_domain(company, parent) or _site_names_employer(parent, company)):
        return parent
    return ""


def site_hint(job: dict) -> str:
    """The employer's website known from the job itself: its company site, else an application link on a domain that
    is the employer's name. '' when the links only lead to job boards or ATS tenants."""
    host = employer_host(job.get("company_site") or "")
    if host:
        return host
    company = job.get("company") or ""
    for url in (job.get("apply_url"), job.get("url")):
        host = employer_host(url or "")
        if host and company_owns_domain(company, host):
            return host
    return ""


def _stored_domain(company: str):
    with core.db() as c:
        return c.execute("SELECT domain, source, at FROM domains WHERE company=?", (company.strip().lower(),)).fetchone()


def _remember_site(company: str, domain: str) -> None:
    """Keep a job-supplied domain as employer evidence, unless a stored answer already covers this company."""
    row = _stored_domain(company)
    if row and row["domain"] and (row["source"] in TRUSTED_DOMAIN_SOURCES or row["domain"] == domain):
        return
    with core.db() as c:
        c.execute("INSERT OR REPLACE INTO domains(company,domain,source,at) VALUES(?,?,?,?)",
                  (company.strip().lower(), domain, "site", core.now_iso()))


def _younger_than(at: str, days: int) -> bool:
    try:
        when = datetime.fromisoformat(at)
        return datetime.now(when.tzinfo) - when < timedelta(days=days)
    except (TypeError, ValueError):
        return False


def resolve_domain(company: str, hint_url: str = "") -> str:
    """Company name -> its own website domain ('' if not confidently found). Cached; a miss is retried after days."""
    company = (company or "").strip()
    if hint_url:
        host = employer_host(hint_url)
        d = _mail_domain(host, company) if host else ""
        if d:
            if company and not company_owns_domain(company, d) and _site_names_employer(d, company):
                _remember_site(company, d)
            return d
    if not company or is_unnamed_employer(company):
        return ""
    row = _stored_domain(company)
    if row and row["domain"] and not employer_host(row["domain"]):
        row = None  # stored before job boards and ATS tenants were excluded
    if row and (row["source"] in TRUSTED_DOMAIN_SOURCES
                or _younger_than(row["at"], GUESS_RETRY_DAYS if row["domain"] else DOMAIN_RETRY_DAYS)):
        return row["domain"]
    dom, src, search_failed = "", "", False
    words = _company_tokens(company)
    name = " ".join(w for w in re.split(r"\s+", _GLUED_LEGAL_RX.sub(r"\1", company))
                    if re.sub(r"[^a-z0-9]", "", w.lower()) not in _LEGAL_WORDS) or company
    try:
        from ddgs import DDGS
        for hit in DDGS().text(f"{name} official website careers", max_results=8):
            host = employer_host(hit.get("href", ""))
            d = _mail_domain(host, company) if host else ""
            if not d:
                continue
            blurb = f"{hit.get('title', '')} {hit.get('body', '')}".lower()
            # Many large sites refuse a server's request; the employer's own domain name plus the result text is enough.
            if _site_mentions_company(host, company) or (company_owns_domain(company, d) and words
                                                         and all(w in blurb for w in words[:2])):
                dom, src = d, "search"
                break
    except Exception as exc:  # noqa: BLE001 - DDG rate-limits; fall through to guessing
        search_failed = "no results" not in str(exc).lower()
    if not dom:
        slug = _slug(company)
        if len(slug) >= 4:
            for tld in (".com", ".in", ".co.in", ".io", ".ai"):
                d = slug + tld
                if mx_hosts(d) and _site_mentions_company(d, company):
                    dom, src = d, "guess"
                    break
    if not dom and row and row["domain"]:
        dom, src = row["domain"], row["source"]
    last_lookup["search_failed"] = search_failed
    if dom or not search_failed:  # a failed search is not an answer: do not store it
        with core.db() as c:
            c.execute("INSERT OR REPLACE INTO domains(company,domain,source,at) VALUES(?,?,?,?)",
                      (company.lower(), dom, src, core.now_iso()))
    return dom


# ---- public pages
CONTACT_PATHS = ("/careers", "/contact", "/contact-us", "/about", "/jobs")
_PAGE_LINK_RX = re.compile(r"""href\s*=\s*["']([^"'#]+)""", re.I)
_PAGE_HINT_RX = re.compile(r"career|jobs?\b|join-?us|work-?with|hiring|vacanc|recruit|contact", re.I)
_NOT_APPLICANTS_RX = re.compile(r"(?:^|[._+\-])(?:sales|support|press|media|marketing|investors?|help|helpdesk|service|"
                                r"customer\w*|orders?|accounts?|finance)(?:$|[._+\-])", re.I)
_APPLY_TEXT_RX = re.compile(r"\b(?:resum[eé]s?|cvs?|curriculum vitae|job applications?|to apply|apply (?:at|by|via))\b", re.I)
_APPLICANT_ADDRESSES = set()  # general inboxes (info@...) where the employer's own page asks for applications


def _fetch_page(domain: str, path: str) -> str:
    """HTML of one public page ('' when it cannot be read); path may be a full link."""
    import html
    import requests
    try:
        r = requests.get(path if "://" in path else f"https://{domain}{path}", headers={"User-Agent": UA}, timeout=8)
        return html.unescape(r.text or "").replace("%40", "@") if r.status_code == 200 else ""
    except Exception:  # noqa: BLE001
        return ""


def _visible_text(page: str) -> str:
    page = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", page or "")
    return re.sub(r"\s+", " ", re.sub(r"<[^>]*>", " ", page))


def _asks_for_applications(text: str, email: str) -> bool:
    """The words right around the address ask candidates to apply there."""
    if _NOT_APPLICANTS_RX.search(email.split("@")[0]):
        return False
    text = deobfuscate(text)
    return any(_APPLY_TEXT_RX.search(text[max(0, m.start() - 160):m.end() + 60])
               for m in re.finditer(re.escape(email), text, re.I))


def crawl_site_emails(domain: str, max_pages: int = 4) -> list:
    """Addresses published on the company's own site: home, its linked careers/contact pages, then the usual paths."""
    from urllib.parse import urljoin
    found, host = [], domain
    home = _fetch_page(domain, "")
    if not home and not domain.startswith("www."):
        host = "www." + domain
        home = _fetch_page(host, "")
    last_lookup["site_reached"] = bool(home)
    linked = []
    for href in _PAGE_LINK_RX.findall(home):
        url = urljoin(f"https://{host}/", href.strip())
        parts = urlparse(url)
        if (parts.scheme == "https" and is_same_or_subdomain(parts.hostname or "", domain)
                and _PAGE_HINT_RX.search(parts.path) and url not in linked):
            linked.append(url)
    paths = linked[:3] + [p for p in CONTACT_PATHS if not any(urlparse(u).path.rstrip("/") == p for u in linked[:3])]
    for i, path in enumerate(["", *paths[:max_pages + 1]]):
        page = home if i == 0 else _fetch_page(host, path)
        if not page:
            continue
        last_lookup["site_reached"] = True
        text = _visible_text(page)
        for e in extract_emails(page):
            if not is_same_or_subdomain(domain_of(e), domain):
                continue
            if e not in found:
                found.append(e)
            if _asks_for_applications(text, e):
                _APPLICANT_ADDRESSES.add(e)
    return found


# ---------------------------------------------------------------- orchestration
CONF_ORDER = {"high": 0, "medium": 1, "low": 2}


def lookup_gap() -> str:
    """Why the latest find_contacts() call had nothing published to offer ('' when it did not run)."""
    if "domain" not in last_lookup:
        return ""
    if not last_lookup["domain"]:
        return "search_unavailable" if last_lookup.get("search_failed") else "no_company_website"
    return "no_published_address" if last_lookup.get("site_reached") else "site_unreachable"


def find_contacts(company: str, jd_text: str = "", site_hint: str = "", mail_from: str = "", probe: bool = True) -> list:
    """Return candidate recipients [{email, confidence, source, verify}] best first. Never returns suppressed addresses."""
    out, seen = [], set()
    last_lookup.clear()

    def add(email, conf, source, verify=""):
        if email in seen or is_suppressed(email):
            return
        seen.add(email)
        out.append({"email": email, "confidence": conf, "source": source, "verify": verify})

    for e in extract_emails(jd_text):  # 1. address in the JD itself: the poster asked for applications there
        dom = domain_of(e)
        if mx_hosts(dom):
            v = verify_email(e, mail_from)
            add(e, "high", "jd", v)
            # A trading name often differs from the mail domain: accept the domain when its own site names the employer.
            if (company and v in UNDECIDED_CHECKS and not is_personal(e) and not is_non_employer_domain(dom)
                    and not company_owns_domain(company, dom) and _site_names_employer(dom, company)):
                _remember_site(company, dom)
    domain = resolve_domain(company, site_hint)
    last_lookup["domain"] = domain
    if domain:
        for e in crawl_site_emails(domain):  # 2. published on the company site
            if is_recruiting_local(e.split("@")[0], domain) or e in _APPLICANT_ADDRESSES:
                v = verify_email(e, mail_from)
                add(e, "high", "site", v)
        if probe and not any(c["confidence"] == "high" and c["verify"] not in ("invalid", "no_mx") for c in out):  # 3. verified role inboxes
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
