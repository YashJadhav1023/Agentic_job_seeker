"""Share posting identity with the vendored search framework without duplicating it."""
from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
import hashlib
import importlib.util
from pathlib import Path
import re
from urllib.parse import parse_qsl, urlsplit

_spec = importlib.util.spec_from_file_location(
    "_jobhub_posting_keys", Path(__file__).resolve().parent.parent / "ai-job-search" / "tools" / "job_key.py")
if _spec is None or _spec.loader is None:
    raise ImportError("The job search identity helper is missing")
_keys = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_keys)
canonical_posting_url = _keys.canonical_posting_url

# Applicant systems that many employers share: the employer and the vacancy are in the path, never in the host.
# Each pattern gives (employer, vacancy). The Copilot page scripts use the same patterns, so keep them valid in JavaScript.
SHARED_ATS = {
    "greenhouse": [r"^/embed/job_app/?\?(?!.*[?&]for=.*&for=)(?!.*[?&]token=.*&token=)(?=(?:.*&)?for=([\w-]+))(?=(?:.*&)?token=(\d+))",
                   r"^/(?!embed/)([\w-]+)/jobs/(\d+)"],
    "lever": [r"^/([\w.-]+)/([0-9a-f]{8}-[0-9a-f-]{27})"],
    "ashby": [r"^/([\w.%-]+)/([0-9a-f]{8}-[0-9a-f-]{27})"],
    "workable": [r"^/([\w-]+)/j/([\w-]+)"],
    "smartrecruiters": [r"^/oneclick-ui/company/([\w-]+)/publication/([\w-]+)", r"^/(?!oneclick-ui/)([\w-]+)/(\d+)"],
    "jobvite": [r"^/([\w-]+)/job/([\w-]+)"],
    "rippling": [r"^/(?:[a-z]{2}-[a-z]{2}/)?([\w-]+)/jobs/([\w-]+)"],
    "gem": [r"^/([\w-]+)/([\w-]{4,})"],
}
_UUID_RX = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
# Systems that number vacancies across all employers. The number alone names the vacancy, whichever board shows it.
_GLOBAL_ID = {"greenhouse": re.compile(r"\d{7,}"), "lever": _UUID_RX, "ashby": _UUID_RX}
# An employer's own careers page passes the applicant system's number in one of these parameters.
_EMBEDDED_ID = {"gh_jid": "greenhouse", "ashby_jid": "ashby"}


@lru_cache(maxsize=16384)
def requisition(url: str) -> tuple | None:
    """The employer requisition a link names: (system, employer, number), or None when the link does not prove one.

    The same vacancy keeps one value on every address of its applicant system: other host names, embedded forms, apply
    steps, tracking parameters and the employer's own page (?gh_jid=). No request is made. A Greenhouse short link is
    known by its own code until an attempt has stored the address it leads to."""
    import ats
    from ats import portals
    try:
        u = urlsplit(str(url or "").strip())
        host = (u.hostname or "").lower().rstrip(".")
        if u.scheme not in ("http", "https") or not host or u.username or u.password:
            return None
        query = parse_qsl(u.query)
    except ValueError:
        return None
    if host == "grnh.se":
        code = u.path.strip("/")
        return ("grnh.se", "", code) if re.fullmatch(r"[\w-]{4,}", code) else None
    kind, employer, number = ats.detect(url), "", ""
    if kind == "workday":
        import ats_preflight
        path = re.sub(r"/apply(?:/.*)?$", "", u.path, flags=re.I)
        endpoint = ats_preflight.endpoint(f"https://{host}{path}")
        found = ats_preflight.WORKDAY_REQ_RX.search(path)
        if endpoint and found:
            # "R-24022-1" is Workday's repost of R-24022: one vacancy, at most one application. "2026-15" is a year.
            repost = re.fullmatch(r"(.*?(\d+))-\d{1,2}", found[1])
            whole = repost and (len(repost[2]) > 4 or len(repost[2]) == 4 and not repost[2].startswith(("19", "20")))
            employer, number = urlsplit(endpoint).path.split("/")[3], repost[1] if whole else found[1]
    elif kind in SHARED_ATS:
        where = u.path + (f"?{u.query}" if u.query else "")
        found = next((m for rx in SHARED_ATS[kind] if (m := re.search(rx, where, re.I))), None)
        if found:
            employer, number = found[1], found[2]
    elif kind:
        employer, number = portals.identity(kind, url) or ("", "")
    if not number:
        # A Greenhouse form can be embedded without its board name; any other site passes the number on.
        names = {**_EMBEDDED_ID, **({"token": "greenhouse"} if kind == "greenhouse" else {})}
        ids = {(names[k.lower()], v.strip().lower()) for k, v in query if k.lower() in names}
        if len(ids) != 1:
            return None
        kind, number = next(iter(ids))
        return (kind, "", number) if _GLOBAL_ID[kind].fullmatch(number) else None
    number = number.lower()
    if kind in _GLOBAL_ID and _GLOBAL_ID[kind].fullmatch(number):
        employer = ""
    return kind, employer.lower(), number


def identity(job: dict) -> dict:
    source = str(job.get("source") or "").strip().lower().removesuffix("-search")
    identifier = str(job.get("ext_id") or "").strip()
    if source.startswith("jobspy-"):
        source = source.removeprefix("jobspy-")
        prefix = {"linkedin": "li-", "naukri": "nk-", "indeed": "in-", "glassdoor": "gd-"}.get(source)
        if prefix:
            identifier = identifier.removeprefix(prefix)
    result = _keys.make_identity(job.get("company") or "", job.get("title") or "", job.get("url") or "",
                                 portal=source, source_id=identifier)
    result["explicit_source"] = source if identifier else ""
    return result


class PostingIndex:
    """Use source IDs/URLs first, and legacy names only when an identifier is absent."""
    def __init__(self, rows=()):
        self.by_id = {}
        self.by_url = defaultdict(list)
        self.by_legacy = {}
        self.legacy_only = {}
        for row in rows:
            self.add(row)

    def add(self, row: dict) -> None:
        key = identity(row)
        if key["posting_id"]:
            self.by_id.setdefault(key["posting_id"], row)
        if key["canonical_url"]:
            self.by_url[key["canonical_url"]].append((key, row))
        if row.get("company") and row.get("title"):
            self.by_legacy.setdefault(key["archive_key"], row)
            if not key["posting_id"]:
                self.legacy_only.setdefault(key["archive_key"], row)

    def find(self, row: dict) -> dict | None:
        key = identity(row)
        if key["posting_id"] and key["posting_id"] in self.by_id:
            return self.by_id[key["posting_id"]]
        for existing, record in self.by_url.get(key["canonical_url"], ()):
            # Two explicitly identified requisitions stay distinct even when
            # providers supply a generic shared careers URL.
            if key["explicit_source"] and existing["explicit_source"]:
                continue
            return record
        if row.get("company") and row.get("title"):
            names = self.legacy_only if key["posting_id"] else self.by_legacy
            return names.get(key["archive_key"])
        return None


def description_fingerprint(description: str) -> str:
    """Return a short whitespace- and case-normalized hash of a posting description."""
    normalized = " ".join(str(description or "").split()).casefold()
    if not normalized:
        return ""
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


# The legal form behind a company's name: one board writes it, the next does not.
_LEGAL_FORM_RX = re.compile(r"(?:-(?:private|pvt|pte|pty|limited|ltd|llp|llc|inc|incorporated|corp|corporation|plc|gmbh|mbh|ag|kg|co-kg|se|sa|sas|sarl|srl|spa|bv|nv|ab|oy|as|aps))+$")
# The words around the number of a job in an employer's own address, and what may stand behind it.
_JOB_WORD_RX = re.compile(r"^(?:jobs?|vacanc(?:y|ies)|positions?|postings?|openings?|requisitions?|reqs?|roles?|details?|job-?details?|jobopenings?|careers?|stellen?|stellenangebote?|offres?|empleos?|vagas?|ofertas?|lavor[oi]|vacatures?|view)$", re.I)
_JOB_PARAM_RX = re.compile(r"^(?:job|jobs|job_?id|jobref|job_?req(?:uisition)?_?(?:id)?|jid|req|req_?id|requisition(?:_?id)?|vacancy(?:_?id)?|position(?:_?id)?|posting(?:_?id)?|opening(?:_?id)?|pid|id|ref)$", re.I)
_NUMBER_RX = re.compile(r"^(?:[a-z]{1,5}[-_]?)?\d{3,}$|^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$", re.I)


def site_number(url: str) -> str:
    """The number of the job in an address that no known applicant system explains; '' when none is clear. A number behind a
    job word counts first ("/org/1042/jobs/55555" is job 55555), and a year is none."""
    try:
        u = urlsplit(str(url or "").strip())
        query = parse_qsl(u.query)
    except ValueError:
        return ""
    asked = {v.strip().lower() for k, v in query if _JOB_PARAM_RX.match(k) and _NUMBER_RX.match(v.strip())}
    named = {v.strip().lower() for k, v in query if _JOB_PARAM_RX.match(k) and k.lower() not in ("id", "ref", "pid") and _NUMBER_RX.match(v.strip())}
    if len(named or asked) == 1:
        return (named or asked).pop()
    parts = [p for p in u.path.split("/") if p]
    behind, others = "", ""
    for i, part in enumerate(parts):
        found = part if _NUMBER_RX.match(part) else ""
        if not found and (m := re.search(r"(?:^|[-_])(\d{4,})$|^(\d{4,})[-_]", part)):  # "platform-engineer-4711", "4711-platform-engineer"
            found = m[1] or m[2]
        if not found or re.fullmatch(r"(?:19|20)\d\d", found) and not (i and _JOB_WORD_RX.match(parts[i - 1])):
            continue
        if i and _JOB_WORD_RX.match(parts[i - 1]):
            behind = found
        others = found
    return (behind or others).lower()


def site_job(url: str) -> tuple | None:
    """("site", host, number): one job of a site that is no known applicant system, whatever the rest of its address says."""
    number = site_number(url)
    if not number or requisition(url):
        return None
    host = (urlsplit(str(url).strip()).hostname or "").lower().rstrip(".").removeprefix("www.")
    return ("site", host, number) if host else None


def _company_slug(name: str) -> str:
    slug = _keys.slugify(name or "")
    return _LEGAL_FORM_RX.sub("", slug) or slug


def vacancy_parts(job: dict) -> tuple[str, str, str, str]:
    """Return normalized (company, title, location, description_fp) for conservative vacancy matching."""
    return (
        _company_slug(job.get("company") or ""),
        _keys.slugify(job.get("title") or ""),
        _keys.slugify(job.get("location") or ""),
        description_fingerprint(job.get("description") or ""),
    )


def vacancy_key(job: dict) -> str | None:
    """Return a deterministic same-vacancy key when company, title, and location or description exist."""
    company, title, location, desc_fp = vacancy_parts(job)
    if not (company and title and (location or desc_fp)):
        return None
    detail = f"loc:{location}" if location else f"desc:{desc_fp}"
    return f"{company}|{title}|{detail}"


# Boards write the same place differently ("MH, India" on Indeed, "Pune Division, Maharashtra, India" on LinkedIn).
_STATE_ABBR = {"mh": "maharashtra", "ka": "karnataka", "tn": "tamil nadu", "ts": "telangana", "tg": "telangana",
               "dl": "delhi", "hr": "haryana", "gj": "gujarat", "wb": "west bengal", "kl": "kerala", "rj": "rajasthan",
               "ap": "andhra pradesh", "mp": "madhya pradesh", "pb": "punjab", "ga": "goa"}
_CITY_ALIASES = {"bangalore": "bengaluru", "gurgaon": "gurugram", "bombay": "mumbai",
                  "madras": "chennai", "calcutta": "kolkata"}
_PLACE_NOISE = {"india", "division", "district", "area", "region", "metropolitan", "greater", "urban", "city", "state"}


def _place_tokens(location: str) -> set[str]:
    out: set[str] = set()
    for word in re.findall(r"[a-z]+", str(location or "").casefold()):
        word = _CITY_ALIASES.get(word, word)
        out.update(_STATE_ABBR.get(word, word).split())
    return {w for w in out if len(w) > 1 and w not in _PLACE_NOISE}


def _same_place(left: str, right: str) -> bool:
    """Places share a name and neither names a different city: 'MH, India' matches 'Pune, Maharashtra, India';
    'Mumbai, Maharashtra' does not match 'Pune, Maharashtra'."""
    lp, rp = _place_tokens(left), _place_tokens(right)
    shared = lp & rp
    return bool(shared) and not ((lp - shared) and (rp - shared))


def maybe_same_vacancy(left: dict, right: dict) -> bool:
    """Same company and title, and nothing tells them apart because one of them names no place (and their texts do not differ)."""
    lc, lt, ll, ld = vacancy_parts(left)
    rc, rt, rl, rd = vacancy_parts(right)
    return bool(lc and lt and lc == rc and lt == rt) and not (ll and rl) and not (ld and rd and ld != rd)


def same_vacancy(left: dict, right: dict) -> bool:
    """Match two job rows conservatively: same company and title, plus the same place or description."""
    lc, lt, ll, ld = vacancy_parts(left)
    rc, rt, rl, rd = vacancy_parts(right)
    if not (lc and lt and lc == rc and lt == rt):
        return False
    return bool((ll and rl and ll == rl) or (ld and rd and ld == rd)
                or _same_place(left.get("location") or "", right.get("location") or ""))


# ---------------------------------------------------------------- one opening under several names and addresses
# A career site glues its own words to the number: "ACME1GLOBALR152099EXTERNALENGLOBAL" is vacancy 152099.
_GLUED_NUMBER_RX = re.compile(r"(?:^|[^0-9])((?:20\d\d[-_])?\d{4,})(?:external[a-z_-]*|ext)$", re.I)
_PLAIN_NUMBER_RX = re.compile(r"^(?:(?:r|req|jr|job|j|id)[-_]?)?0*(\d{4,})(?:-\d{1,2})?$", re.I)
_YEAR_NUMBER_RX = re.compile(r"^(?:(?:r|req|jr|job|j|id)[-_]?)?(20\d\d)[-_]0*(\d{4,})(?:-\d{1,2})?$", re.I)
_DEPT_NUMBER_RX = re.compile(r"^([a-z]{2,8})[-_]0*(\d{4,})(?:-\d{1,2})?$", re.I)
_PATH_PREFIX_NUM_RX = re.compile(r"^((?:r|req|jr)[-_]?(?:20\d\d[-_]\d{4,}|\d{4,}))(?:[-_]|$)", re.I)
_SEQUENCE_PARAM_RX = re.compile(r"^(?:job_?seq_?(?:no|num|number)|gh_jid|ashby_jid|career_job_req_id|jobreqid)$", re.I)


def _strip_repost(digits: str, full: str) -> str:
    return digits.lstrip("0") or full


def _vacancy_number(token: str) -> str:
    """The normalized identifier that stays the same across addresses of one vacancy while keeping distinct years and
    department prefixes apart (e.g. R-2025-51382 != R-2026-51382, ENG-4711 != FIN-4711)."""
    token = str(token or "").strip().casefold()
    if not token or _UUID_RX.fullmatch(token):
        return token if len(token) >= 4 and re.search(r"\d", token) else ""
    if m := _GLUED_NUMBER_RX.search(token):
        raw = m[1].replace("_", "-")
        if "-" in raw:
            yr, num = raw.split("-", 1)
            return f"{yr}-{num.lstrip('0') or num}"
        return _strip_repost(raw, raw)
    if m := _YEAR_NUMBER_RX.match(token):
        return f"{m[1]}-{m[2].lstrip('0') or m[2]}"
    if m := _PLAIN_NUMBER_RX.match(token):
        if re.fullmatch(r"(?:19|20)\d\d", m[1]):
            return token if len(token) >= 4 else ""
        return _strip_repost(m[1], m[1])
    if m := _DEPT_NUMBER_RX.match(token):
        prefix, num = m[1], m[2].lstrip("0") or m[2]
        return f"{prefix}-{num}"
    return token if len(token) >= 4 and re.search(r"\d", token) else ""


def _path_number_token(part: str) -> str:
    if _NUMBER_RX.match(part) or _GLUED_NUMBER_RX.search(part):
        return part
    if m := _PATH_PREFIX_NUM_RX.match(part):
        return m[1]
    return ""


@lru_cache(maxsize=16384)
def vacancy_numbers(url: str) -> frozenset:
    """The number of the vacancy an address names, without what a system puts before or behind it; empty when none is clear.
    A number directly after a job word or inside the job slug counts before unrelated numbers or generic ref parameters."""
    try:
        u = urlsplit(str(url or "").strip())
        query = parse_qsl(u.query)
    except ValueError:
        return frozenset()
    known = requisition(url)
    if known:
        number = _vacancy_number(known[2])
        return frozenset({number} if number else ())
    named_param_rx = re.compile(r"^(?:job|jobs|job_?id|jobref|job_?req(?:uisition)?_?(?:id)?|jid|req|req_?id|requisition(?:_?id)?|vacancy(?:_?id)?|position(?:_?id)?|posting(?:_?id)?|opening(?:_?id)?)$", re.I)
    for rx in (_SEQUENCE_PARAM_RX, named_param_rx):
        asked = {_vacancy_number(v) for k, v in query if rx.match(k) and (_NUMBER_RX.match(v.strip()) or _GLUED_NUMBER_RX.search(v.strip()) or _YEAR_NUMBER_RX.match(v.strip()))} - {""}
        if len(asked) == 1:
            return frozenset(asked)
    behind, after_job, whole = "", "", ""
    saw_job_word = False
    parts = [p for p in u.path.split("/") if p]
    for i, part in enumerate(parts):
        if _JOB_WORD_RX.match(part):
            saw_job_word = True
            after_job = ""
            continue
        token = _path_number_token(part)
        if not token or re.fullmatch(r"(?:19|20)\d\d", token):
            continue
        if i and _JOB_WORD_RX.match(parts[i - 1]):
            behind = token
        elif saw_job_word:
            after_job = token
        else:
            whole = token
    if not (behind or after_job):
        slug_tok = site_number(urlsplit(url)._replace(query="").geturl())
        if slug_tok and saw_job_word:
            after_job = slug_tok
        elif not slug_tok:
            asked_fb = {_vacancy_number(v) for k, v in query if _JOB_PARAM_RX.match(k) and _NUMBER_RX.match(v.strip())} - {""}
            if len(asked_fb) == 1:
                return frozenset(asked_fb)
    if behind or after_job:
        number = _vacancy_number(behind or after_job)
        return frozenset({number} if number else ())
    number = _vacancy_number(whole or site_number(url))
    return frozenset({number} if number else ())


def job_numbers(job: dict, *more) -> set:
    learned = job.get("_learned_urls") or ()
    return set().union(*(vacancy_numbers(u) for u in (job.get("url"), job.get("apply_url"), *learned, *more) if u))


def _fold(text: str) -> str:
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFKD", str(text or "")) if not unicodedata.combining(c)).casefold()


def _employer_labels(company: str, *urls) -> frozenset:
    """Every employer name / address label candidate, keeping common qualifiers intact so 'Blue Tech' != 'Blue Systems'."""
    import career_resolve
    out = set()
    if str(company or "").strip():
        out.add(str(company).strip())
    for url in urls:
        label = career_resolve.address_tenant(url) or career_resolve.own_label(url)
        if label:
            out.add(label)
    return frozenset(out)


def _same_employer(left: dict, right: dict, *, allow_data_suffix: bool = False) -> bool:
    """True when both listings point to the same employer without conflating distinct qualifiers ('Blue Tech' vs
    'Blue Systems', 'Acme' vs 'Acme Health')."""
    import career_resolve
    left_urls = [str(u) for u in (left.get("url"), left.get("apply_url"), left.get("target_url"), *(left.get("_learned_urls") or ())) if u]
    right_urls = [str(u) for u in (right.get("url"), right.get("apply_url"), right.get("target_url"), *(right.get("_learned_urls") or ())) if u]
    ll = _employer_labels(left.get("company") or "", *left_urls)
    rl = _employer_labels(right.get("company") or "", *right_urls)
    if not ll or not rl:
        return False
    # Exact/near match using career_resolve's qualifier-aware rules.
    for a in ll:
        for b in rl:
            if career_resolve.name_fit(a, b) or career_resolve.tenant_fit(a, b) or career_resolve.tenant_fit(b, a):
                return True
    if allow_data_suffix:
        # Sharing a vacancy number lets "Quillmoor Data" match "Quillmoor" only when the extra word is a generic
        # corporate division word, never a distinct vertical like "Health" or competing qualifier like "Tech"/"Systems".
        for a in ll:
            for b in rl:
                ac, bc = career_resolve._company_name_cores(a), career_resolve._company_name_cores(b)
                if ac and bc and any(career_resolve._division_match(x, y) for x in ac for y in bc):
                    return True
    return False


@lru_cache(maxsize=16384)
def _employer_names(company: str, *urls) -> frozenset:
    """Every short name of the employer: his name, former names, the name in his own host and his name at an applicant system."""
    import career_resolve
    names = set(career_resolve.short_names(company))
    for url in urls:
        label = career_resolve.address_tenant(url) or career_resolve.own_label(url)
        names |= set(career_resolve.short_names(label)) if label else set()
    return frozenset(n for n in names if len(n) >= 3)


def _names_of(job: dict, *more) -> frozenset:
    learned = job.get("_learned_urls") or ()
    return _employer_names(str(job.get("company") or ""), *(str(u) for u in (job.get("url"), job.get("apply_url"), *learned, *more) if u))


def _same_words(left: dict, right: dict) -> bool:
    lt, rt = _keys.slugify(left.get("title") or ""), _keys.slugify(right.get("title") or "")
    return bool(lt) and lt == rt


def shared_number(left: dict, right: dict) -> bool:
    """Both name the same vacancy number AND point to the same employer."""
    shared = job_numbers(left, left.get("target_url")) & job_numbers(right, right.get("target_url"))
    if not shared:
        return False
    return _same_employer(left, right, allow_data_suffix=True)


def _towns(location: str) -> set:
    """The words of a place without its country and without words that name none ("Remote, India" -> nothing)."""
    from locale_options import _country
    parts = [p.strip() for p in str(location or "").split(",")]
    if len(parts[-1]) > 2 and _country(parts[-1]):  # "Austin, CA" ends in a state
        parts.pop()
    return {w for w in _place_tokens(_fold(" ".join(parts))) if w not in ("remote", "hybrid", "onsite", "anywhere", "worldwide")}


def same_opening(left: dict, right: dict) -> bool:
    """Would opening both mean one vacancy twice? Wider than same_vacancy: for a job nobody has started yet, when in doubt
    the answer is yes."""
    left_urls = {canonical_posting_url(u) for u in (left.get("url"), left.get("apply_url"), left.get("target_url"), *(left.get("_learned_urls") or ())) if u}
    right_urls = {canonical_posting_url(u) for u in (right.get("url"), right.get("apply_url"), right.get("target_url"), *(right.get("_learned_urls") or ())) if u}
    left_urls.discard("")
    right_urls.discard("")
    if left_urls & right_urls:
        return True
    if same_vacancy(left, right) or maybe_same_vacancy(left, right) or shared_number(left, right):
        return True
    if not _same_words(left, right) or not _same_employer(left, right, allow_data_suffix=True):
        return False
    here, there = _towns(left.get("location")), _towns(right.get("location"))
    return not here or not there or bool(here & there) and not ((here - there) and (there - here))
