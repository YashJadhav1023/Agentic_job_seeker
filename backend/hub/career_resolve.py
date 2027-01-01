"""Find a board job (LinkedIn / Indeed / Naukri / Google) on the company's OWN careers site, so the form filler can apply
there instead of stopping at "no eligible company-page jobs".

Order, cheapest first:
  1. the direct apply link the board already gave us (jobs.apply_url, from JobSpy's job_url_direct);
  2. the company's public ATS job board: Greenhouse, Lever, Ashby, SmartRecruiters and Workable have free JSON APIs keyed
     by a company slug (same providers career-ops scans, see vendor/career-ops/NOTICE.md);
  3. the company's careers page found and read through Firecrawl (only when JOBHUB_FIRECRAWL_API_KEY is set).

A role is accepted only when its title matches the board title closely (TITLE_MIN), so we never apply to a different job.
The result is stored on the job (apply_url, company_site) and the reason says how it was found.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import urljoin

sys.path.insert(0, str(Path(__file__).resolve().parent))
import requests  # noqa: E402

import core  # noqa: E402

TIMEOUT = 12
TITLE_MIN = 0.6
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"}
SUFFIX_RX = re.compile(r"\b(private|pvt|limited|ltd|llp|llc|inc|corp(oration)?|technologies|technology|solutions|software|"
                       r"services|systems|india|global|labs?|co)\b\.?", re.I)
STOP_WORDS = {"i", "ii", "iii", "the", "and", "of", "for", "a", "an", "to", "in", "at", "with", "-", "&", "/", "remote", "hybrid", "onsite"}
SYNONYMS = {"sr": "senior", "jr": "junior", "engg": "engineer", "eng": "engineer", "dev": "developer", "ops": "operations"}
SENIORITY = {"senior", "lead", "principal", "staff", "distinguished", "manager", "director", "head", "vp", "architect", "chief",
             "intern", "internship", "trainee"}


# ---------------------------------------------------------------- title matching
def _tokens(title: str) -> set:
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", (title or "").lower())
    out = set()
    for w in re.findall(r"[a-z0-9+#]+", t):
        w = SYNONYMS.get(w, w)
        if w not in STOP_WORDS:
            out.add(w)
    return out


def title_similarity(a: str, b: str) -> float:
    """Share of the board title's words found in the candidate title (Jaccard-weighted toward the board title).
    0 when the candidate adds a seniority level the board title does not have (Lead / Principal / Manager ...)."""
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb or (tb & SENIORITY) - ta:
        return 0.0
    inter = len(ta & tb)
    return 0.5 * inter / len(ta) + 0.5 * inter / len(ta | tb)


def best_match(title: str, jobs: list, location: str = "") -> dict:
    loc = (location or "").split(",")[0].strip().lower()
    scored = []
    for j in jobs:
        s = title_similarity(title, j.get("title", ""))
        if s >= TITLE_MIN:
            if loc and loc in str(j.get("location", "")).lower():
                s += 0.05
            scored.append((s, j))
    return max(scored, key=lambda x: x[0])[1] if scored else {}


# ---------------------------------------------------------------- public ATS boards
def slugs(company: str, domain: str = "") -> list:
    name = SUFFIX_RX.sub(" ", (company or "").lower())
    words = re.findall(r"[a-z0-9]+", name)
    out = []
    for s in ("".join(words), "-".join(words), words[0] if words else "", (domain or "").split(".")[0]):
        if s and len(s) >= 3 and s not in out:
            out.append(s)
    return out[:4]


def _get(url: str, http=None):
    r = (http or requests.get)(url, headers=UA, timeout=TIMEOUT)
    return r.json() if r.status_code == 200 else None


def ats_jobs(slug: str, http=None) -> tuple:
    """-> (provider, [{title, url, location}]) for the first ATS that knows this slug."""
    probes = [
        ("greenhouse", f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs",
         lambda d: [{"title": j.get("title"), "url": j.get("absolute_url"), "location": (j.get("location") or {}).get("name", "")}
                    for j in (d or {}).get("jobs", [])]),
        ("lever", f"https://api.lever.co/v0/postings/{slug}?mode=json",
         lambda d: [{"title": j.get("text"), "url": j.get("applyUrl") or j.get("hostedUrl"),
                     "location": (j.get("categories") or {}).get("location", "")} for j in (d if isinstance(d, list) else [])]),
        ("ashby", f"https://api.ashbyhq.com/posting-api/job-board/{slug}",
         lambda d: [{"title": j.get("title"), "url": j.get("applyUrl") or j.get("jobUrl"), "location": j.get("location", "")}
                    for j in (d or {}).get("jobs", [])]),
        ("smartrecruiters", f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100",
         lambda d: [{"title": j.get("name"), "url": f"https://jobs.smartrecruiters.com/{slug}/{j.get('id')}",
                     "location": (j.get("location") or {}).get("city", "")} for j in (d or {}).get("content", [])]),
        ("workable", f"https://apply.workable.com/api/v1/widget/accounts/{slug}",
         lambda d: [{"title": j.get("title"), "url": j.get("url") or j.get("application_url"), "location": j.get("city", "")}
                    for j in (d or {}).get("jobs", [])]),
    ]
    for name, url, parse in probes:
        try:
            d = _get(url, http)
        except (requests.RequestException, ValueError):
            continue
        jobs = [j for j in (parse(d) if d is not None else []) if j.get("title") and str(j.get("url") or "").startswith("http")]
        if jobs:
            return name, jobs
    return "", []


# ---------------------------------------------------------------- web search for the role on the company's own site
ATS_HOST_RX = re.compile(r"(^|\.)(myworkdayjobs\.com|myworkdaysite\.com|greenhouse\.io|lever\.co|smartrecruiters\.com|ashbyhq\.com|workable\.com|"
                         r"darwinbox\.in|successfactors\.(com|eu)|sapsf\.(com|eu)|taleo\.net|icims\.com|oraclecloud\.com|jobvite\.com|"
                         r"bamboohr\.com|breezy\.hr|recruitee\.com|keka\.com|zohorecruit\.(com|in)|freshteam\.com|"
                         r"eightfold\.ai|phenompeople\.com|avature\.net|teamtailor\.com|personio\.(de|com)|contactrh\.com|contacthr\.com|"
                         r"ripplehire\.com|rippling\.com)$", re.I)
JOBPAGE_RX = re.compile(r"(job|career|position|opening|requisition|vacanc|apply)", re.I)
WORKDAY_GENERIC_COMPANY_WORDS = {
    "software", "careers", "career", "jobs", "job", "global", "solutions", "technologies",
    "technology", "tech", "services", "systems", "group", "international", "india", "digital",
    "labs", "consulting", "data", "cloud", "info", "infotech", "enterprises", "industries",
    "company", "corp", "the",
}
_ENTITY_SUFFIX_RX = re.compile(r"\b(holdings?|group)\b\.?", re.I)
_CITY_NOISE_RX = re.compile(r"\b(?:metropolitan\s+region|metropolitan\s+area|division|area)\b", re.I)
# LinkedIn's "Greater Bengaluru Area": "greater" is noise only before an area or region ("Greater Noida" is a city)
_GREATER_AREA_RX = re.compile(r"^\s*greater\s+(?=.*\b(?:area|region)\s*$)", re.I)
_US_STATES = {
    "al": "alabama", "ak": "alaska", "az": "arizona", "ar": "arkansas", "ca": "california", "co": "colorado",
    "ct": "connecticut", "de": "delaware", "dc": "district of columbia", "fl": "florida", "ga": "georgia",
    "hi": "hawaii", "id": "idaho", "il": "illinois", "in": "indiana", "ia": "iowa", "ks": "kansas",
    "ky": "kentucky", "la": "louisiana", "me": "maine", "md": "maryland", "ma": "massachusetts", "mi": "michigan",
    "mn": "minnesota", "ms": "mississippi", "mo": "missouri", "mt": "montana", "ne": "nebraska", "nv": "nevada",
    "nh": "new hampshire", "nj": "new jersey", "nm": "new mexico", "ny": "new york", "nc": "north carolina",
    "nd": "north dakota", "oh": "ohio", "ok": "oklahoma", "or": "oregon", "pa": "pennsylvania", "ri": "rhode island",
    "sc": "south carolina", "sd": "south dakota", "tn": "tennessee", "tx": "texas", "ut": "utah", "vt": "vermont",
    "va": "virginia", "wa": "washington", "wv": "west virginia", "wi": "wisconsin", "wy": "wyoming",
}


def _company_words(company: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", SUFFIX_RX.sub(" ", (company or "").lower())) if len(w) >= 3}


def _without_country(name: str) -> str:
    """'Acme in India' -> 'Acme': a branch written as a sentence. Only a real country counts, so 'Made in Pune' stays."""
    from locale_options import _country
    m = re.search(r"^(.*\S)\s+in\s+([\w .'-]+?)\s*$", str(name or ""), re.I)
    # Two letters are a code only when they are the usual short name: "Leaders in AI" and "Partners in HR" name a trade.
    return m[1] if m and (len(m[2].strip(". ")) > 2 or m[2].replace(".", "").upper() in ("UK", "US")) and _country(m[2]) else str(name or "")


def _normalize_company_name(name: str) -> str:
    stripped = _ENTITY_SUFFIX_RX.sub(" ", SUFFIX_RX.sub(" ", _without_country(name).lower()))
    return re.sub(r"[^a-z0-9]", "", stripped)


# "Bengaluru / Pune", "Pune or Remote": several places in one location (a lower-case "or", so Oregon's "OR" stays)
_PLACE_SPLIT_RX = re.compile(r"\s*[/;|]\s*|\s+or\s+")


# Office codes employers put in Workday-style site names ("IND-BLR-Divyasree Technopolis"); read only next to India.
_INDIA_SITE_CODES = {"blr": "bengaluru", "pnq": "pune", "hyd": "hyderabad", "maa": "chennai", "bom": "mumbai",
                     "del": "delhi", "ccu": "kolkata", "amd": "ahmedabad", "cok": "kochi", "ggn": "gurugram"}
_INDIA_CITY_ALIASES = {"bangalore": "bengaluru", "gurgaon": "gurugram", "bombay": "mumbai", "madras": "chennai",
                       "calcutta": "kolkata", "new delhi": "delhi", "trivandrum": "thiruvananthapuram", "poona": "pune",
                       "mysore": "mysuru", "mangalore": "mangaluru"}
# Also a large city outside India: on its own it does not prove the country.
_AMBIGUOUS_INDIA_CITIES = {"hyderabad"}
_SITE_PREFIX_RX = re.compile(r"^\s*[A-Z]{2,3}-(?=\S)")


def _india_city_states() -> dict:
    """{city: state} from the same table the owner's location preferences use, so the two can never disagree."""
    from autopilot import _STATE_CITIES

    return {_INDIA_CITY_ALIASES.get(city, city): max((n for n in names if not n.startswith("nct")), key=len)
            for names, cities in _STATE_CITIES.items() for city in cities}


def _india_city(part: str, cities: dict, site_codes: bool) -> str:
    """The city a part names: 'pune city' -> 'pune', 'bangalore urban' -> 'bengaluru', 'blr' (with India) -> 'bengaluru'."""
    base = re.sub(r"\s+(?:city|district|urban|rural|east|west|north|south)$", "", part)
    base = _INDIA_CITY_ALIASES.get(base, base)
    if site_codes:
        base = _INDIA_SITE_CODES.get(base, base)
    return base if base in cities else ""


def _india_places(parts: list) -> list:
    """Every Indian city in the parts as [city, state, 'IN'], in whatever order they were written; [] if this is not
    clearly an Indian place. Other countries and unknown places keep the general rules."""
    from posting_identity import _STATE_ABBR

    has_country = "IN" in parts
    if not has_country and any(p.isupper() for p in parts):
        return []
    rest = [_STATE_ABBR.get(p, p) if has_country else p for p in parts if p != "IN"]
    cities = _india_city_states()
    named = [c for c in (_india_city(p, cities, has_country) for p in rest) if c]
    states = [p for p in rest if p in set(cities.values())]
    if not has_country:
        # Without a country every part must be a known Indian name: "Hyderabad" alone or "Salem, OR" proves nothing.
        rest = [_STATE_ABBR.get(p, p) for p in rest]
        states = [p for p in rest if p in set(cities.values())]
        if (not named or len(named) + len([s for s in states if s not in named]) < len(set(rest))
                or (not states and set(named) <= _AMBIGUOUS_INDIA_CITIES)):
            return []
    if not named:
        return []
    out = []
    for city in dict.fromkeys(named):
        own = cities[city]
        # One city keeps the state written next to it; several cities each have their own.
        state = next((s for s in states if s != city), own) if len(set(named)) == 1 else own
        out.append([city, state, "IN"])
    return out


def _places(location: str) -> list:
    """City first, with a canonical country code last when known: 'Pune, MH, India' -> [['pune', 'maharashtra', 'IN']].
    Employers also write it country first ('India - Pune', 'IND-BLR-Divyasree Technopolis')."""
    import unicodedata
    from locale_options import _country
    from posting_identity import _STATE_ABBR

    out = []
    for place in _PLACE_SPLIT_RX.split(re.sub(r"\([^)]*\)", " ", str(location or ""))):
        parts = []
        prefix = _SITE_PREFIX_RX.match(place)
        if prefix and _country(prefix.group(0).strip(" -")):
            place = place.replace("-", ",", 2)
        for p in re.split(r",|\s[-\u2013\u2014]\s", place):
            p = _CITY_NOISE_RX.sub(" ", _GREATER_AREA_RX.sub("", p))
            # Preserve vowel marks as well as letters in non-Latin names.
            words = "".join(c if c.isalnum() or unicodedata.category(c).startswith("M") else " " for c in p)
            if words.strip():
                parts.append(" ".join(words.split()))
        if not parts:
            continue
        country = _country(parts[-1])
        first = _country(parts[0]) if len(parts) > 1 and not country else None
        if first and (first == "IN" or (parts[0].casefold() not in _US_STATES and parts[0].casefold() != "georgia")):
            parts, country = parts[::-1], first
        parts = [p.casefold() for p in parts]
        # A trailing MH or MA after a city is usually a state. Reserve IN for India unless followed by US.
        if len(parts) == 2 and country != "IN" and (
                parts[-1] in _STATE_ABBR or parts[-1] in _US_STATES or parts[-1] == "georgia"):
            country = None
        if country:
            parts[-1] = country
        if len(parts) > 1:
            if country == "IN":
                parts[-2] = _STATE_ABBR.get(parts[-2], parts[-2])
            elif country == "US":
                parts[-2] = _US_STATES.get(parts[-2], parts[-2])
            elif not country:
                parts[-1] = _US_STATES.get(parts[-1], _STATE_ABBR.get(parts[-1], parts[-1]))
        out.extend(_india_places(parts) or [parts])
    return out


def _published_locations(body: dict) -> str:
    """Every place the employer lists for one posting. A job open in two cities names the second one separately
    (Workday additionalLocations, Ashby secondaryLocations, Lever allLocations)."""
    categories = body.get("categories") if isinstance(body.get("categories"), dict) else {}
    found = []
    for value in (body.get("location") or categories.get("location"), body.get("additionalLocations"),
                  body.get("secondaryLocations"), categories.get("allLocations")):
        for item in value if isinstance(value, list) else [value]:
            if isinstance(item, dict):
                item = item.get("name") or item.get("location") or item.get("descriptor")
            if isinstance(item, str) and item.strip() and item.strip() not in found:
                found.append(item.strip())
    return "; ".join(found)


def _locations_match(job_loc: str, published_loc: str) -> bool:
    """Allow missing locations, a wider area, or the same city without conflicting states or countries."""
    a, b = _places(job_loc), _places(published_loc)
    if not a or not b:
        return True

    def region(parts):
        # Only canonical country codes retain uppercase in _places.
        country = parts[-1] if parts[-1].isupper() else None
        rest = parts[1:-1] if country else parts[1:]
        return country, rest[-1] if rest else None

    def same(x, y):
        short, long_ = (x, y) if len(x) <= len(y) else (y, x)
        if long_[-len(short):] == short:
            return True
        if x[0] != y[0]:
            return False
        cx, sx = region(x)
        cy, sy = region(y)
        return not ((cx and cy and cx != cy) or (sx and sy and sx != sy))
    return any(same(x, y) for x in a for y in b)


def _ats_company_name(body: dict, raw_body: dict | None = None) -> str:
    """Extract a board or company name from an ATS JSON payload."""
    for src in (body, raw_body):
        if not isinstance(src, dict):
            continue
        for key in ("company_name", "companyName", "board_name", "boardName", "organization_name", "organizationName",
                    "company", "board"):
            val = src.get(key)
            if isinstance(val, dict):
                val = val.get("name")
            if isinstance(val, str) and val.strip():
                return val.strip()
    return ""


def owned_by(url: str, company: str) -> bool:
    """True when the page (or ATS company/board name) belongs to the company.

    Accepts a URL (own domain like amazon.jobs or known ATS like jobs.lever.co/acme) or a plain company/board name
    returned by an ATS API. Aggregators that copy the posting are rejected.
    """
    from urllib.parse import urlparse
    if not url or not company:
        return False
    if "://" not in str(url):
        na, nb = _normalize_company_name(str(url)), _normalize_company_name(company)
        return len(na) >= 2 and na == nb
    u = urlparse(url)
    host, path = (u.hostname or "").lower(), u.path.lower()
    words = _company_words(company)
    if not words:
        return False
    joined = "".join(sorted(words, key=len, reverse=True)[:1])
    labels = re.split(r"[.\-]", host)
    if ATS_HOST_RX.search(host):
        return any(w in host or w in path for w in words)
    # own domain: the registrable label (e.g. "statestreet" in careers.statestreet.com) is built from the company name
    name = re.sub(r"[^a-z0-9]", "", SUFFIX_RX.sub(" ", company.lower()))
    return any(lbl and len(lbl) >= 3 and (lbl == joined or lbl == name or (lbl in name and len(lbl) >= 5) or name.startswith(lbl) and len(lbl) >= 4)
               for lbl in labels[:-1])


_TWO_PART_SLDS = {
    "ac", "ad", "biz", "co", "com", "ed", "edu", "ernet", "firm", "gen",
    "go", "gob", "gouv", "gov", "gr", "ind", "info", "ltd", "me", "mil",
    "ne", "net", "nic", "nom", "or", "org", "plc", "res", "sch",
}
_DOMAIN_SUFFIX_RX = re.compile(
    r"(?:corp(?:oration)?|inc|ltd|limited|llc|llp|plc|pvt|careers?|jobs?)$"
)
_LEGAL_WORD_RX = re.compile(
    r"\b(private|pvt|limited|ltd|llp|llc|inc|corp|corporation|plc)\b\.?", re.I
)


def _registrable_label(host: str) -> str:
    """Return the registrable domain label of `host` (handling two-part ccTLD suffixes), or ''."""
    import ipaddress
    host = (host or "").strip().lower().rstrip(".")
    if not host or "." not in host:
        return ""
    try:
        ipaddress.ip_address(host)
        return ""
    except ValueError:
        pass
    parts = host.split(".")
    if any(not p for p in parts) or len(parts) < 2:
        return ""
    tld = parts[-1]
    if len(tld) < 2 or not tld.isalpha():
        return ""
    if len(tld) == 2 and parts[-2] in _TWO_PART_SLDS:
        return parts[-3] if len(parts) >= 3 else ""
    return parts[-2]


def hyphens_fit(label: str, company: str) -> bool:
    """A hyphen in a domain or tenant name stands where the company's own name has a space or a sign: quill-moor is
    "Quill Moor", never "Quillmoor"."""
    parts = [re.sub(r"[^a-z0-9]", "", p) for p in str(label or "").lower().split("-")]
    ends, at = {0}, 0
    for word in re.findall(r"[a-z0-9]+", _without_country(company).lower()):
        at += len(word)
        ends.add(at)
    seen = 0
    for part in parts[:-1]:
        seen += len(part)
        if seen < at and seen not in ends:
            return False
    return True


def owned_registrable_domain(url: str, company: str) -> bool:
    """True only when `url`'s registrable domain name is built from `company`'s name.

    Subdomains and hyphenated labels of another domain (e.g. acme.othercorp.example,
    acme-othercorp.com) are refused. Two-part public suffixes (co.in, co.uk, com.au)
    are handled.
    """
    from urllib.parse import urlparse
    if not url or not company or "://" not in str(url):
        return False
    u = urlparse(url)
    host = (u.hostname or "").lower().rstrip(".")
    if not host or ATS_HOST_RX.search(host):
        return False
    reg_label = _registrable_label(host)
    if not reg_label or not _company_words(company) or not hyphens_fit(reg_label, company):
        return False
    reg_alnum = re.sub(r"[^a-z0-9]", "", reg_label)
    if len(reg_alnum) < 3:
        return False
    reg_core = _DOMAIN_SUFFIX_RX.sub("", reg_alnum)
    raw_lower = _without_country(company).lower()
    base = re.sub(r"[^a-z0-9]", "", SUFFIX_RX.sub(" ", raw_lower))
    if len(base) < 3:
        return False
    norm_name = _normalize_company_name(company)
    candidates = {
        re.sub(r"[^a-z0-9]", "", raw_lower),
        re.sub(r"[^a-z0-9]", "", _LEGAL_WORD_RX.sub(" ", raw_lower)),
    }
    if base not in WORKDAY_GENERIC_COMPANY_WORDS:
        candidates.add(base)
    if norm_name not in WORKDAY_GENERIC_COMPANY_WORDS:
        candidates.add(norm_name)
    candidates = {c for c in candidates if len(c) >= 3 and c not in WORKDAY_GENERIC_COMPANY_WORDS}
    # acme.ai of "Acme AI": the ending is the last word of the name.
    ending = host.rsplit(reg_label + ".", 1)[-1].split(".")
    if (re.sub(r"[^a-z0-9]", "", raw_lower) == reg_alnum + ending[-1] and (len(ending) == 1 or ending[0] in ("co", "com"))  # acme.ac.uk is a university
            and reg_alnum not in WORKDAY_GENERIC_COMPANY_WORDS):
        return True
    return reg_alnum in candidates or (len(reg_core) >= 3 and reg_core in candidates)


_GENERIC_PATH_WORDS = {"careers", "career", "jobs", "job", "vacancies", "vacancy", "openings", "opportunities",
                       "search", "search-jobs", "job-search", "jobsearch", "join-us", "work-with-us", "home",
                       "index.html", "index.php"}
_LOCALE_RX = re.compile(r"[a-z]{2}(?:[-_][a-z]{2})?", re.I)


def names_one_posting(url: str) -> bool:
    """Reject generic careers indexes rather than filling their general forms."""
    from urllib.parse import parse_qsl, urlsplit
    u = urlsplit(url or "")
    segs = [s for s in u.path.split("/") if s and not _LOCALE_RX.fullmatch(s) and s.lower() not in _GENERIC_PATH_WORDS]
    return bool(segs) or any(re.search(r"\d", v) for _, v in parse_qsl(u.query))


def is_job_site(url: str, company: str = "") -> bool:
    """A site that shows other companies' jobs, from every list of job sites this project keeps. Its page is no proof of the
    employer and its Apply button is no application to him. A site's own job on its own site is none."""
    from urllib.parse import urlsplit
    try:
        host = (urlsplit(str(url or "")).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    if not host or ATS_HOST_RX.search(host) or company and owned_registrable_domain(url, company):
        return False
    import career_discovery
    import contacts
    import post_scanner
    if career_discovery.is_aggregator_url(url) or post_scanner._is_aggregator(url):
        return True
    return any(host == d or host.endswith("." + d) for d in contacts.AGGREGATOR_DOMAINS - {"google.com"})


def workday_posting(url: str, body) -> dict:
    """The exact Workday posting of this address, or {} (one rule for the preflight and the resolver)."""
    import ats_preflight
    return ats_preflight.workday_posting(url, body)


def workday_open(url: str, title: str = "", http=None) -> bool | None:
    """Workday's public answer for this address: True = this exact job is open, False = it takes no application any more,
    None = not proven."""
    import ats_preflight
    endpoint = ats_preflight.endpoint(url)
    if not endpoint:
        return None
    try:
        reply = (http or requests.get)(endpoint, timeout=(2, 5), allow_redirects=False, headers={"Accept": "application/json"})
        info = workday_posting(url, reply.json()) if reply.status_code == 200 else {}
    except (requests.RequestException, ValueError):
        return None
    if not info or title and not _same_title(title, info["title"]):
        return None
    return {True: True, False: False}.get(info.get("canApply"))


def _same_title(a, b) -> bool:
    return bool(a and b) and " ".join(str(a).casefold().split()) == " ".join(str(b).casefold().split())


def job_data(html: str) -> list[dict]:
    """The JobPosting blocks a page publishes about itself (schema.org), as the page wrote them."""
    import html as entities
    import json

    out = []

    def walk(node):
        for item in node if isinstance(node, list) else [node]:
            if isinstance(item, dict):
                kinds = item.get("@type")
                if "JobPosting" in (kinds if isinstance(kinds, list) else [kinds]):
                    out.append(item)
                walk(item.get("@graph") or [])
    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", str(html or ""), re.I | re.S)[:20]:
        for text in (block, entities.unescape(block)):
            try:
                walk(json.loads(text, strict=False))
                break
            except ValueError:
                continue
    return out


def names_company(posting: dict, company: str) -> bool:
    """The posting's hiring organisation is this company by its whole name (legal endings aside)."""
    org = posting.get("hiringOrganization")
    name = org.get("name") if isinstance(org, dict) else org

    def key(value):
        return re.sub(r"[^a-z0-9]", "", _LEGAL_WORD_RX.sub(" ", _without_country(value).lower()))
    return isinstance(name, str) and len(key(name)) >= 2 and key(name) == key(company)


def _posting_places(posting: dict) -> str:
    """'Pune, Maharashtra, IN; Delhi, IN' of a JobPosting."""
    out = []
    places = posting.get("jobLocation")
    for place in places if isinstance(places, list) else [places]:
        address = place.get("address") if isinstance(place, dict) else None
        if isinstance(address, dict):
            values = [address.get(k) for k in ("addressLocality", "addressRegion", "addressCountry")]
            values = [v.get("name") if isinstance(v, dict) else v for v in values]
            out.append(", ".join(str(v).strip() for v in values if v and str(v).strip()))
        elif isinstance(address, str):
            out.append(address)
    return "; ".join(p for p in out if p)


def _page_proves(job: dict, url: str, http=None) -> str:
    """'' when the public page itself proves this job of this company, else why not. All must hold: the exact title, the
    company by its whole name as hiring organisation, no other place, and whose page it is: the organisation's website is
    this very domain, or the page is one numbered job of a known applicant system. A job site that copies a posting names
    the employer's website, never its own."""
    from urllib.parse import urlsplit
    from ats import detect, portals
    if http:
        reply = http(url, headers=UA, timeout=(2, 8), allow_redirects=False)
        text = str(getattr(reply, "text", "") or "") if reply.status_code == 200 else ""
    else:
        import career_page_finder
        ok, final, text, _, _, _ = career_page_finder.safe_fetch_page(url, timeout=8, max_redirects=0)
        text = text if ok and final == url else ""
    host = (urlsplit(url).hostname or "").lower()
    kind = detect(url)
    numbered = bool(kind and ATS_HOST_RX.search(host) and all(portals.identity(kind, url) or ("",)))

    def site(value):
        h = (urlsplit(str(value or "")).hostname or "").lower().rstrip(".")
        label = _registrable_label(h)
        return h[h.rindex(label + "."):] if label else ""
    postings = [p for p in job_data(text) if _same_title(p.get("title"), job["title"])]
    if len(postings) != 1 or len(job_data(text)) != 1:
        return "not_public_ats"
    p = postings[0]
    org = p.get("hiringOrganization")
    links = [org.get("sameAs"), org.get("url")] if isinstance(org, dict) else []
    links = [x for v in links for x in (v if isinstance(v, list) else [v]) if x]
    # A job site's own page about the company ("jobsite.com/company/acme") is no website of the company.
    front = all(re.fullmatch(r"/?(?:[a-z]{2}(?:[-_][a-z]{2})?/?)?(?:(?:index|home)(?:\.\w+)?/?|careers?/?|jobs?/?)?", urlsplit(str(x)).path, re.I) for x in links)
    if not names_company(p, job["company"]) or not (numbered or links and front and all(site(x) == site(url) for x in links)):
        return "not_public_ats"
    return "" if _locations_match(str(job.get("location") or ""), _posting_places(p)) else "location_mismatch"


def _greenhouse_of_company_page(job: dict, url: str) -> str:
    """A link to the company's own https page that carries exactly one Greenhouse job number -> that posting's own address."""
    from urllib.parse import parse_qs, urlsplit
    u = urlsplit(url)
    numbers = parse_qs(u.query, keep_blank_values=True).get("gh_jid") or []
    if (u.scheme != "https" or u.username or u.password or u.port not in (None, 443) or len(numbers) != 1
            or not re.fullmatch(r"\d{4,}", numbers[0]) or not owned_registrable_domain(url, job["company"])):
        return ""
    import career_apply_browser
    return career_apply_browser._fallback_greenhouse_from_403(url, job)


_TEMPORARY_HTTP = {429, 500, 502, 503, 504}


def _get_with_retry(get, url: str, wait=None, **kwargs):
    """One more try after a busy or slow answer: a single hiccup must not turn a good posting into manual work."""
    import time

    for attempt in (1, 2):
        try:
            response = get(url, **kwargs)
        except requests.RequestException:
            if attempt == 2:
                raise
            delay = 1.0
        else:
            if attempt == 2 or response.status_code not in _TEMPORARY_HTTP:
                return response
            asked = str((getattr(response, "headers", None) or {}).get("Retry-After") or "")
            delay = min(5.0, float(asked)) if asked.isdigit() else 2.0
        (wait or time.sleep)(delay)


def verify_explicit_route(job: dict, value: str, http=None, detail: dict | None = None) -> str:
    """Verify only the exact employer link advertised by a platform posting.

    Public ATS links must identify the employer tenant and match the exact
    posting returned by that tenant. Other employer links need manual review.
    Never guess a new role or follow a redirect to discover a fallback.

    `detail` receives "why", the checked "target", for a mismatch the "listing" and "employer" values, and
    "temporary": True when the employer portal was only busy or unreachable.
    """
    from urllib.parse import unquote, urlsplit
    from selected_apply import _web_url
    import career_apply

    def fail(reason: str, listing="", employer="", temporary: bool = False) -> str:
        if detail is not None:
            detail["why"] = reason
            if listing or employer:
                detail.update(listing=str(listing or "")[:200], employer=str(employer or "")[:200])
            if temporary:
                detail["temporary"] = True
        return ""

    target = _web_url(value)
    if not target or not career_apply.is_company_page(target, job.get("company") or ""):
        return fail("not_company_page")
    if detail is not None:
        detail["target"] = target
    parsed = urlsplit(target)
    if parsed.scheme != "https" or parsed.port not in (None, 443) or not job.get("company") or not job.get("title"):
        return fail("not_https_or_identity")
    host = parsed.hostname or ""
    if host.lower().rstrip(".") == "grnh.se":
        # Greenhouse's own short link: read its one redirect (never follow it) and verify the board posting it names.
        try:
            hop = _get_with_retry(http or requests.get, target, timeout=(2, 5), allow_redirects=False)
        except requests.RequestException:
            return fail("request_error", temporary=True)
        if hop.status_code in _TEMPORARY_HTTP:
            return fail(f"http_{hop.status_code}", temporary=True)
        location = str((getattr(hop, "headers", None) or {}).get("Location") or "")
        next_host = (urlsplit(location).hostname or "").lower().rstrip(".")
        if (hop.status_code not in (301, 302, 303, 307, 308) or urlsplit(location).scheme != "https"
                or not (next_host == "greenhouse.io" or next_host.endswith(".greenhouse.io"))):
            # Or the employer's own page with Greenhouse's job number: the board itself then proves number, title, company.
            location = _greenhouse_of_company_page(job, location) if hop.status_code in (301, 302, 303, 307, 308) else ""
            if not location:
                return fail("short_link_unverified")
        return verify_explicit_route(job, location, http=http, detail=detail)
    parts = [unquote(s).lower() for s in parsed.path.split("/") if s]
    legal_suffix = re.compile(r"\b(private|pvt|limited|ltd|llp|llc|inc|corp|corporation)\b\.?", re.I)
    if ATS_HOST_RX.search(host):
        import ats_preflight
        workday = ats_preflight.is_workday_host(host)
        # Only documented public endpoints whose exact result can be verified
        # without opening the application form.
        endpoint = ats_preflight.endpoint(target)
        # A Greenhouse board is asked for the company it belongs to (below): its address may be a short form of the name.
        asked = "greenhouse.io" in (urlsplit(endpoint or "").hostname or "")
        if not workday and (not parts or not asked and not owned_by(target, job["company"])):
            return target if parts and _proven_page(job, target, http, detail) else fail("ats_not_owned")
        if not endpoint:
            return fail("no_endpoint")
        endpoint_parts = urlsplit(endpoint).path.split("/")
        if workday:
            company_words = [word for word in re.findall(r"[a-z0-9]+", job["company"].lower())
                             if not legal_suffix.fullmatch(word)]
            significant_words = [
                word for word in company_words
                if len(word) >= 3 and word.isalpha() and word not in WORKDAY_GENERIC_COMPANY_WORDS
            ]
            if not significant_words:
                return fail("tenant_mismatch")
            # The endpoint identifies tenant and site in /wday/cxs/<tenant>/<site>/job/...
            tenant = endpoint_parts[3].lower()
            site = endpoint_parts[4].lower()
            tokens = set(re.split(r"[_.0-9-]+", tenant)) | set(re.split(r"[_.0-9-]+", site))
            joined_slug = "".join(significant_words)
            tokens_without_suffix = {re.sub(r"(?:careers?|jobs?|external|software)$", "", token) for token in tokens}
            known = tokens | tokens_without_suffix
            # The whole company name as one token ('techmahindra') is the full identity too, generic words included.
            if ("".join(company_words) not in known and not set(significant_words).issubset(tokens)
                    and joined_slug not in known):
                return fail("tenant_mismatch")
        try:
            response = _get_with_retry(http or requests.get, endpoint, timeout=(2, 5), allow_redirects=False,
                                       headers={"Accept": "application/json"})
            if response.status_code != 200:
                return fail(f"http_{response.status_code}", temporary=response.status_code in _TEMPORARY_HTTP)
            raw_body = response.json()
        except (requests.RequestException, ValueError):
            return fail("request_error", temporary=True)
        expected = endpoint.split("?")[0].rsplit("/", 1)[-1]
        if workday:
            body = workday_posting(target, raw_body)
            if not body:
                return fail("posting_not_found")
            if body.get("canApply") is False:
                return fail("cannot_apply")
        elif urlsplit(endpoint).hostname == ats_preflight.ASHBY_API_HOST:
            body = ats_preflight.ashby_posting(target, raw_body)
            if not body:
                return fail("posting_not_found")
        else:
            body = raw_body
            if not isinstance(body, dict) or str(body.get("id")) != expected:
                return fail("posting_not_found")
        if not workday:
            company_slug = re.sub(r"[^a-z0-9]", "", legal_suffix.sub(" ", job["company"].lower()))
            board_slug = re.sub(r"[^a-z0-9]", "", parts[0])
            if board_slug != company_slug or not hyphens_fit(parts[0], job["company"]):
                ats_name = _ats_company_name(body, raw_body if isinstance(raw_body, dict) else None)
                if not ats_name or not owned_by(ats_name, job["company"]):
                    return fail("board_name_mismatch", job["company"], ats_name or parts[0])
        title = body.get("title") or body.get("text") or ""
        if not _same_title(title, job["title"]):
            return fail("title_mismatch", job["title"], title)
        # If both locations are known, a conflicting named city is not safe.
        published_location = _published_locations(body)
        if not _locations_match(str(job.get("location") or ""), published_location):
            return fail("location_mismatch", job.get("location"), published_location)
        if detail is not None:
            detail["why"] = "ok"
        return target
    if not owned_registrable_domain(target, job["company"]) and _proven_page(job, target, http, detail):
        return target
    return fail("not_public_ats")


def _proven_page(job: dict, target: str, http, detail: dict | None) -> bool:
    try:
        why = _page_proves(job, target, http)
    except requests.RequestException:
        why = "request_error"
    if not why and detail is not None:
        detail["why"] = "ok"
    return not why


def search_role(company: str, title: str, location: str = "", search=None) -> dict:
    """Web search (DuckDuckGo, free) for this role on the company's career site or ATS. -> {title, url} or {}."""
    import career_apply
    if search is None:
        from ddgs import DDGS

        def search(q):
            return DDGS().text(q, max_results=10)
    city = (location or "").split(",")[0].strip()
    for q in (f'"{company}" "{title}" careers apply', f"{company} {title} {city} job apply"):
        try:
            hits = list(search(q) or [])
        except Exception:  # noqa: BLE001 - search rate-limited: give up quietly, email path still runs
            return {}
        cands = []
        for h in hits:
            url, name = h.get("href") or "", (h.get("title") or "").split(" | ")[0].split(" - ")[0]
            if not url or not career_apply.is_company_page(url, company) or not JOBPAGE_RX.search(url) or not owned_by(url, company):
                continue
            cands.append({"title": h.get("title") or name, "url": url, "location": h.get("body") or ""})
        hit = best_match(title, cands, location)
        if hit:
            return hit
    return {}


# ---------------------------------------------------------------- resolve one job
def _employer_link(job: dict, key: str) -> bool:
    import career_apply
    link = job.get(key) or ""
    return career_apply.is_company_page(link, job.get("company") or "")


def _one_proven(job: dict, listed: list, http=None) -> str:
    """The one posting on a guessed board that is this job: same title, a place both sides name and agree on, no second one
    like it, and confirmed by the board itself (company, number, title). '' otherwise: then it stays a suggestion."""
    place = str(job.get("location") or "")
    same = [j for j in listed if _same_title(j.get("title"), job.get("title"))]
    here = [j for j in same if _places(place) and _places(str(j.get("location") or "")) and _locations_match(place, str(j["location"]))]
    try:
        return verify_explicit_route(job, here[0]["url"], http=http) if len(same) == 1 == len(here) else ""
    except Exception:  # noqa: BLE001 - a lookup that broke proves nothing; the posting stays a suggestion
        return ""


def resolve(job: dict, use_firecrawl: bool = True, http=None, domain_of=None, firecrawl=None, search=None) -> dict:
    """-> {"apply_url", "how", "domain"} or {"why": "..."} when the role cannot be found on the company site."""
    import career_apply
    company, title = (job.get("company") or "").strip(), job.get("title") or ""
    if _employer_link(job, "apply_url"):
        return {"apply_url": job["apply_url"], "how": "direct apply link from the job board"}
    if _employer_link(job, "url"):
        return {"apply_url": job["url"], "how": "already on the company site"}
    if not company:
        return {"why": "no company name"}
    domain = job.get("company_site") or ""
    if domain and "//" in domain:
        from urllib.parse import urlparse
        domain = urlparse(domain).netloc.removeprefix("www.")
    ats_note = ""
    for s in slugs(company, domain):
        provider, jobs = ats_jobs(s, http)
        if jobs:
            if proven := _one_proven(job, jobs, http):
                return {"apply_url": proven, "how": f"{provider} board '{s}' lists exactly this job", "domain": domain, "proven": True}
            hit = best_match(title, jobs, job.get("location", ""))
            if hit:
                return {"apply_url": hit["url"], "how": f"{provider} board '{s}': {hit['title']}", "domain": domain}
            ats_note = f"{provider} board '{s}' has {len(jobs)} roles, none matching '{title}'"
    if ats_note and search is False and domain_of is None and firecrawl is None:
        return {"why": ats_note, "domain": domain}
    if search is not False:
        hit = search_role(company, title, job.get("location", ""), search=search)
        if hit:
            return {"apply_url": hit["url"], "how": f"web search: {hit['title'][:80]}", "domain": domain}
    if not domain:
        try:
            import contacts
            domain = (domain_of or contacts.resolve_domain)(company)
        except Exception:  # noqa: BLE001 - search can rate-limit; treat as not found
            domain = ""
    if not domain:
        return {"why": ats_note or "company website not found"}
    if not use_firecrawl:
        return {"why": ats_note or "no public ATS board; careers page scan is off", "domain": domain}
    try:
        import autopilot
        import career_scan
        fc = firecrawl or career_scan
        if autopilot.stopped():
            return {"why": "careers page scan stopped", "domain": domain}
        page = fc.find_career_url(domain)
        if not page:
            return {"why": "; ".join(filter(None, (ats_note, f"no careers page found on {domain}"))), "domain": domain}
        listed = [{**j, "url": urljoin(page, j["url"])} for j in fc.extract_jobs(page) if j.get("url")]
        listed = [j for j in listed if career_apply.is_company_page(j["url"])]
        hit = best_match(title, listed, job.get("location", ""))
        if hit:
            return {"apply_url": hit["url"], "how": f"careers page {page}: {hit['title']}", "domain": domain}
        return {"why": f"careers page {page} lists no role matching '{title}'", "domain": domain}
    except Exception as e:  # noqa: BLE001 - Firecrawl out of credits / site broken: fall back to email
        return {"why": f"careers page scan failed: {str(e)[:120]}", "domain": domain}


def resolve_phase(job_ids: list | None = None, limit: int = 15, use_firecrawl: bool = True, log=print) -> dict:
    """Resolve missing or board-only apply links for eligible jobs, including explicit retries."""
    import autopilot
    with core.db() as db:
        if job_ids:
            q = ",".join("?" * len(job_ids))
            rows = [dict(r) for r in db.execute(f"SELECT * FROM jobs WHERE id IN ({q}) ORDER BY score DESC", job_ids)]
        else:
            rows = [dict(r) for r in db.execute(
                "SELECT * FROM jobs WHERE status IN ('scored','queued','no_contact') "
                "AND COALESCE(resolve_note,'')='' ORDER BY score DESC")]
    # A LinkedIn/Naukri posting may be routed externally only by the
    # selected runner's explicit link evidence. Do not bypass that decision
    # with guessed ATS tenants or web-search matches in the later form phase.
    from urllib.parse import urlsplit
    rows = [j for j in rows if j["status"] not in ("applied", "emailed", "form_submitted", "form_unconfirmed")
            and not any((urlsplit(j.get("url") or "").hostname or "").lower().endswith("." + board)
                        or (urlsplit(j.get("url") or "").hostname or "").lower() == board
                        for board in ("linkedin.com", "naukri.com"))
            and not _employer_link(j, "apply_url") and not _employer_link(j, "url")]
    out = {"checked": 0, "found": 0, "not_found": 0}
    for j in rows[:max(limit, len(job_ids or []))]:
        if autopilot.stopped():
            break
        out["checked"] += 1
        try:
            r = resolve(j, use_firecrawl=use_firecrawl)
        except Exception as exc:  # a failed lookup must not abort the entire application run
            out["not_found"] += 1
            log(f"[resolve] {j.get('title')} @ {j.get('company')}: lookup failed ({type(exc).__name__}); can retry")
            continue
        upd = {"resolve_note": (r.get("how") or r.get("why") or "")[:200]}
        if r.get("domain") and not j.get("company_site"):
            upd["company_site"] = r["domain"]
        if r.get("apply_url"):
            # Lookup results are suggestions, not permission to submit a
            # different posting. Only a direct, already advertised link is
            # an automatic route; exact platform fallbacks are verified by
            # the selected runner. A job the employer's own board proves is one too.
            if r.get("proven") or r.get("how") in ("direct apply link from the job board", "already on the company site"):
                upd["apply_url"] = r["apply_url"]
                if r.get("proven"):
                    upd["resolve_note"] = ("proven: " + str(r.get("how") or ""))[:200]  # selected_apply.route() goes there only with this word
            else:
                upd["resolve_note"] = ("Review suggested employer URL: " + str(r["apply_url"]))[:200]
            out["found"] += 1
            log(f"[resolve] {j.get('title')} @ {j.get('company')}: {r['how']}")
        else:
            out["not_found"] += 1
            log(f"[resolve] {j.get('title')} @ {j.get('company')}: {r.get('why')} - will use email")
        autopilot.set_job(j["id"], **upd)
    return out
