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
