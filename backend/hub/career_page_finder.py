"""User-supplied career page and ATS board finder (b46-career).

Reads public http(s) career pages, ATS board links (Greenhouse, Lever, Ashby, Workday, SmartRecruiters, Workable)
or company domains, follows same-site pagination with a cap, scores every found job against the profile (with optional
role/location overrides), saves all found jobs to the Jobs pipeline without duplicates, and reports plain errors for
any page that could not be read (including bot checks, login walls, and refused private/local/metadata addresses).
"""
from __future__ import annotations

import copy
import ipaddress
import json
import os
import re
import socket
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qsl, unquote, urljoin, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import autopilot  # noqa: E402
import ats_directory  # noqa: E402
import career_resolve  # noqa: E402
import career_scan  # noqa: E402
import career_scrapy  # noqa: E402
import composer  # noqa: E402
import core  # noqa: E402
from posting_identity import canonical_posting_url  # noqa: E402

RESULTS = core.ROOT / "data" / "career_page_results"
BLOCKED_HOST_SUFFIXES = (".localhost", ".local", ".internal", ".home.arpa")
BLOCKED_HOSTS = frozenset({
    "localhost",
    "metadata",
    "metadata.google.internal",
    "metadata.azure.internal",
    "169.254.169.254",
    "fd00:ec2::254",
})
DEFAULT_MAX_PAGES = 5
MAX_PAGES_CAP = 10
DEFAULT_MAX_JOBS_PER_TARGET = 150
MAX_JOBS_PER_TARGET_CAP = 250
MAX_TARGETS_CAP = 20
MAX_ATS_JSON_BYTES = 10 * 1024 * 1024
WORKDAY_PAGE_SIZE = 20

_BOT_CHECK_RX = re.compile(
    r"cf-challenge|challenge-platform|just a moment\.\.\.|checking your browser|"
    r"ddos-guard|attention required!\s*\|\s*cloudflare|enable javascript and cookies to continue",
    re.I,
)
_CAPTCHA_RX = re.compile(
    r"g-recaptcha|h-captcha|cf-turnstile|verify you are human|are you a robot|"
    r"security verification|complete the captcha",
    re.I,
)
_NEXT_TEXT_RX = re.compile(r"^\s*(next(\s+page|\s+jobs)?|more\s+jobs|load\s+more|older|›|»|>)\s*$", re.I)
_PAGINATION_URL_RX = re.compile(r"([?&](?:page|p|pg|offset|start)=\d+|/page/\d+/?$)", re.I)
_GREENHOUSE_HOSTS = frozenset({
    "boards.greenhouse.io",
    "job-boards.greenhouse.io",
    "boards.eu.greenhouse.io",
    "job-boards.eu.greenhouse.io",
})
_LEVER_HOSTS = frozenset({"jobs.lever.co", "jobs.eu.lever.co"})
_WORKDAY_JOB_HOST_RX = re.compile(r"^([a-z0-9][a-z0-9-]*)\.wd\d+\.myworkdayjobs\.com$", re.I)
_WORKDAY_SITE_HOST_RX = re.compile(r"^(?:[a-z0-9][a-z0-9-]*\.)?wd\d+\.myworkdaysite\.com$", re.I)


def parse_targets(raw: str | list | None) -> list[str]:
    """Parse one or more URLs or company domains separated by commas, whitespace or newlines, deduplicated."""
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        items = [str(x) for x in raw]
    else:
        items = re.split(r"[\s,;]+", str(raw))
    out: list[str] = []
    seen: set[str] = set()
    for item in items:
        s = item.strip().strip("<>\"'")
        if not s:
            continue
        if "://" not in s:
            if ":" in s.split("/", 1)[0] and not s.split("/", 1)[0].startswith("["):
                candidate = s
            else:
                candidate = "https://" + s
        else:
            candidate = s
        key = candidate.rstrip("/").lower()
        if key not in seen:
            seen.add(key)
            out.append(candidate)
            if len(out) >= MAX_TARGETS_CAP:
                break
    return out


_NAT64 = ipaddress.ip_network("64:ff9b::/96")  # RFC 6052: the last 32 bits are the IPv4 address that is really reached


def real_ip(ip):
    """The address behind an IPv4 address written as IPv6: mapped (::ffff:a.b.c.d) or behind a NAT64 gateway, where every
    site without IPv6 has such an address. The guard has to judge that one."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return ip.ipv4_mapped
        if ip in _NAT64:
            return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return ip


def _ip_refusal(addr: str) -> str:
    """Return a plain refusal reason if `addr` is not a globally routable public IP, else ''."""
    try:
        ip = ipaddress.ip_address(addr.split("%", 1)[0])
    except ValueError:
        return "Refused: invalid IP address."
    ip = real_ip(ip)
    if ip.is_loopback:
        return "Refused: localhost/loopback address is not allowed."
    if ip.is_link_local:
        return "Refused: link-local or metadata address is not allowed."
    if ip.is_private:
        return "Refused: private network address is not allowed."
    if ip.is_multicast or ip.is_reserved or ip.is_unspecified or not ip.is_global:
        return "Refused: non-public IP address is not allowed."
    return ""


def _url_refusal(url: str) -> tuple[str | None, int, str]:
    """Validate URL syntax and literal host/IP safety without DNS. Returns (host, port, '') or (None, 0, reason)."""
    raw = str(url or "").strip()
    if not raw or "\\" in raw or any(ord(c) <= 32 or ord(c) == 127 for c in raw):
        return None, 0, "Refused: invalid URL."
    try:
        parsed = urlparse(raw)
        port = parsed.port
    except ValueError:
        return None, 0, "Refused: malformed URL."
    if parsed.scheme.lower() not in ("http", "https"):
        return None, 0, "Refused: only public http:// or https:// links are allowed."
    if parsed.username is not None or parsed.password is not None:
        return None, 0, "Refused: links with embedded credentials are not allowed."
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        return None, 0, "Refused: missing host name."
    if port == 0:
        return None, 0, "Refused: invalid port."
    if host in BLOCKED_HOSTS or host.endswith(BLOCKED_HOST_SUFFIXES):
        return None, 0, "Refused: localhost, internal, or metadata addresses are not allowed."
    try:
        ipaddress.ip_address(host)
        bad = _ip_refusal(host)
        if bad:
            return None, 0, bad
    except ValueError:
        if "." not in host:
            return None, 0, "Refused: hostname must be a public domain name."
        if all(re.fullmatch(r"(?:0x[0-9a-f]+|\d+)", part, re.I) for part in host.split(".")):
            try:
                packed = socket.inet_aton(host)
                bad = _ip_refusal(socket.inet_ntoa(packed))
            except OSError:
                bad = "Refused: invalid numeric IP address."
            if bad:
                return None, 0, bad
    target_port = port or (443 if parsed.scheme.lower() == "https" else 80)
    return host, target_port, ""


def validate_public_url(url: str) -> tuple[str | None, str]:
    """Validate that `url` is a public http(s) URL whose DNS results are ALL public IPs.

    Returns (pinned_ip, "") when safe, or (None, plain_reason) when refused.
    """
    host, target_port, err = _url_refusal(url)
    if err or not host:
        return None, err
    try:
        try:
            addresses = socket.getaddrinfo(host, target_port, type=socket.SOCK_STREAM)
        except socket.gaierror:
            time.sleep(1)  # a short resolver blip; one retry, then report it plainly
            addresses = socket.getaddrinfo(host, target_port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return None, f"Could not resolve host '{host}'."
    if not addresses:
        return None, f"Could not resolve host '{host}'."
    for entry in addresses:
        bad = _ip_refusal(entry[4][0])
        if bad:
            return None, bad
    return addresses[0][4][0], ""


def safe_fetch_page(
    url: str,
    timeout: int = 25,
    max_redirects: int = career_scan.MAX_DIRECT_REDIRECTS,
) -> tuple[bool, str, str, list[str], int, str]:
    """Fetch a public HTML page safely with DNS pinning and redirect re-validation."""
    ua = "Mozilla/5.0 (compatible; JobHubCareerScanner/1.0)"
    current = str(url or "").strip()
    for hop in range(max_redirects + 1):
        if autopilot.stopped():
            return False, current, "", [], 0, "Stopped."
        ip, err = validate_public_url(current)
        if not ip:
            return False, current, "", [], 0, err
        scheme = urlparse(current).scheme.lower()
        try:
            with career_scan._DirectSession() as session:
                session.mount(scheme + "://", career_scan._PinnedAdapter(ip))
                with session.get(
                    current,
                    headers={"User-Agent": ua},
                    timeout=timeout,
                    allow_redirects=False,
                    stream=True,
                ) as response:
                    status = response.status_code
                    if status in (301, 302, 303, 307, 308):
                        location = response.headers.get("Location")
                        if not location:
                            return False, current, "", [], status, f"Broken redirect (HTTP {status})."
                        if hop == max_redirects:
                            return False, current, "", [], status, f"Too many redirects (>{max_redirects})."
                        next_url = urljoin(current, location)
                        next_ip, next_err = validate_public_url(next_url)
                        if not next_ip:
                            return False, next_url, "", [], status, f"Redirect {next_err}"
                        current = next_url
                        continue
                    body = bytearray()
                    for chunk in response.iter_content(chunk_size=65536):
                        if len(body) + len(chunk) > career_scan.MAX_DIRECT_BYTES:
                            return False, current, "", [], status, "Page is too large to read safely."
                        body.extend(chunk)
                    html = body.decode(response.encoding or "utf-8", errors="replace")
                    if not 200 <= status < 300:
                        return False, current, html, [], status, f"HTTP {status}"
                    parser = career_scan._CareerHTMLParser(current)
                    parser.feed(html)
                    parser.close()
                    return True, current, html, list(dict.fromkeys(parser.links)), status, ""
        except Exception as exc:  # noqa: BLE001 - report plain failure per page
            return False, current, "", [], 0, f"Could not connect: {str(exc)[:140]}"
    return False, current, "", [], 0, "Too many redirects."


def safe_fetch_json(
    url: str,
    method: str = "GET",
    json_body: dict | None = None,
    timeout: int = 20,
    max_redirects: int = career_scan.MAX_DIRECT_REDIRECTS,
    max_bytes: int = MAX_ATS_JSON_BYTES,
) -> tuple[bool, object, int, str]:
    """Fetch a public JSON endpoint safely with DNS pinning and redirect re-validation."""
    headers = {"User-Agent": career_resolve.UA["User-Agent"], "Accept": "application/json"}
    current = str(url or "").strip()
    for hop in range(max_redirects + 1):
        if autopilot.stopped():
            return False, None, 0, "Stopped."
        ip, err = validate_public_url(current)
        if not ip:
            return False, None, 0, err
        scheme = urlparse(current).scheme.lower()
        try:
            with career_scan._DirectSession() as session:
                session.mount(scheme + "://", career_scan._PinnedAdapter(ip))
                fn = session.post if method.upper() == "POST" else session.get
                kwargs = {"headers": headers, "timeout": timeout, "allow_redirects": False, "stream": True}
                if method.upper() == "POST" and json_body is not None:
                    kwargs["json"] = json_body
                with fn(current, **kwargs) as response:
                    status = response.status_code
                    if status in (301, 302, 303, 307, 308):
                        location = response.headers.get("Location")
                        if not location or hop == max_redirects:
                            return False, None, status, f"Too many or broken redirects (HTTP {status})."
                        next_url = urljoin(current, location)
                        next_ip, next_err = validate_public_url(next_url)
                        if not next_ip:
                            return False, None, status, f"Redirect {next_err}"
                        current = next_url
                        continue
                    body = bytearray()
                    for chunk in response.iter_content(chunk_size=65536):
                        if len(body) + len(chunk) > max_bytes:
                            return False, None, status, "Response is too large to read safely."
                        body.extend(chunk)
                    if status == 404:
                        return False, None, status, "Board or page not found (HTTP 404)."
                    if status == 403:
                        return False, None, status, "Blocked by site protection (HTTP 403)."
                    if status == 429:
                        return False, None, status, "Rate limited by site (HTTP 429). Try again later."
                    if not 200 <= status < 300:
                        return False, None, status, f"HTTP {status}"
                    try:
                        return True, json.loads(body.decode("utf-8", errors="replace")), status, ""
                    except ValueError:
                        return False, None, status, "Response was not valid JSON."
        except Exception as exc:  # noqa: BLE001 - report plain failure per page
            return False, None, 0, f"Could not connect: {str(exc)[:140]}"
    return False, None, 0, "Too many redirects."


# ------------------------------------------------------------------ ATS board detection & readers
def detect_ats_board(url: str) -> tuple[str, dict] | None:
    """Return (provider, info) when `url` points to a supported ATS board, else None."""
    try:
        parsed = urlparse(str(url or "").strip())
    except ValueError:
        return None
    host = (parsed.hostname or "").lower().rstrip(".")
    segs = [unquote(p) for p in parsed.path.split("/") if p]
    if not host:
        return None
    if host in _GREENHOUSE_HOSTS and segs:
        return "greenhouse", {"slug": segs[0], "eu": ".eu." in host}
    if host in _LEVER_HOSTS and segs:
        return "lever", {"slug": segs[0], "eu": ".eu." in host}
    if host == "jobs.ashbyhq.com" and segs:
        return "ashby", {"slug": segs[0]}
    if _WORKDAY_JOB_HOST_RX.fullmatch(host):
        tenant = _WORKDAY_JOB_HOST_RX.fullmatch(host).group(1)
        idx = 1 if segs and re.fullmatch(r"[a-z]{2,3}-[a-z]{2}", segs[0], re.I) else 0
        if len(segs) > idx:
            return "workday", {"host": host, "tenant": tenant, "site": segs[idx], "recruiting": False}
    if _WORKDAY_SITE_HOST_RX.fullmatch(host):
        idx = 1 if segs and re.fullmatch(r"[a-z]{2,3}-[a-z]{2}", segs[0], re.I) else 0
        if len(segs) > idx + 2 and segs[idx].lower() == "recruiting":
            return "workday", {"host": host, "tenant": segs[idx + 1], "site": segs[idx + 2], "recruiting": True}
    if host in ("careers.smartrecruiters.com", "jobs.smartrecruiters.com") and segs:
        return "smartrecruiters", {"slug": segs[0]}
    if host == "apply.workable.com" and segs:
        return "workable", {"slug": segs[0]}
    return None


def _strip_html(raw: str) -> str:
    if not raw:
        return ""
    return " ".join(re.sub(r"<[^>]+>", " ", str(raw)).split())[:2000]


def _slug_company(slug: str) -> str:
    return re.sub(r"[-_]+", " ", str(slug or "")).strip().title()


def read_ats_board(
    provider: str,
    info: dict,
    max_pages: int = DEFAULT_MAX_PAGES,
    max_jobs: int = DEFAULT_MAX_JOBS_PER_TARGET,
) -> tuple[list[dict], str]:
    """Read open jobs from a supported public ATS API with pagination caps."""
    max_pages = max(1, min(int(max_pages or DEFAULT_MAX_PAGES), MAX_PAGES_CAP))
    max_jobs = max(1, min(int(max_jobs or DEFAULT_MAX_JOBS_PER_TARGET), MAX_JOBS_PER_TARGET_CAP))
    slug = str(info.get("slug") or info.get("tenant") or "")
    company_default = _slug_company(slug)
    jobs: list[dict] = []

    if provider == "greenhouse":
        api_host = "boards-api.eu.greenhouse.io" if info.get("eu") else "boards-api.greenhouse.io"
        ok, data, _st, err = safe_fetch_json(f"https://{api_host}/v1/boards/{slug}/jobs?content=true")
        if not ok and info.get("eu"):
            ok, data, _st, err = safe_fetch_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true")
        if not ok:
            return [], err
        raw_jobs = data.get("jobs") if isinstance(data, dict) else []
        for j in (raw_jobs or [])[:max_jobs]:
            if not isinstance(j, dict):
                continue
            title = str(j.get("title") or "").strip()
            link = str(j.get("absolute_url") or "").strip()
            if not title or not link:
                continue
            loc = (j.get("location") or {}).get("name", "") if isinstance(j.get("location"), dict) else str(j.get("location") or "")
            jobs.append({
                "title": title,
                "company": str(j.get("company_name") or company_default),
                "location": str(loc).strip(),
                "url": link,
                "ext_id": str(j.get("id") or ""),
                "posted": str(j.get("updated_at") or "")[:10],
                "description": _strip_html(j.get("content") or ""),
                "source": "career",
            })
        return jobs, ""

    if provider == "lever":
        api_host = "api.eu.lever.co" if info.get("eu") else "api.lever.co"
        ok, data, _st, err = safe_fetch_json(f"https://{api_host}/v0/postings/{slug}?mode=json")
        if not ok:
            return [], err
        raw_jobs = data if isinstance(data, list) else []
        for j in raw_jobs[:max_jobs]:
            if not isinstance(j, dict):
                continue
            title = str(j.get("text") or "").strip()
            link = str(j.get("hostedUrl") or j.get("applyUrl") or "").strip()
            if not title or not link:
                continue
            cats = j.get("categories") if isinstance(j.get("categories"), dict) else {}
            jobs.append({
                "title": title,
                "company": company_default,
                "location": str(cats.get("location") or "").strip(),
                "url": link,
                "ext_id": str(j.get("id") or ""),
                "description": _strip_html(j.get("descriptionPlain") or j.get("description") or ""),
                "source": "career",
            })
        return jobs, ""

    if provider == "ashby":
        ok, data, _st, err = safe_fetch_json(f"https://api.ashbyhq.com/posting-api/job-board/{slug}")
        if not ok:
            return [], err
        raw_jobs = data.get("jobs") if isinstance(data, dict) else []
        for j in (raw_jobs or [])[:max_jobs]:
            if not isinstance(j, dict):
                continue
            title = str(j.get("title") or "").strip()
            link = str(j.get("jobUrl") or j.get("applyUrl") or "").strip()
            if not title or not link:
                continue
            jobs.append({
                "title": title,
                "company": company_default,
                "location": str(j.get("location") or "").strip(),
                "url": link,
                "ext_id": str(j.get("id") or ""),
                "posted": str(j.get("publishedAt") or "")[:10],
                "description": _strip_html(j.get("descriptionPlain") or j.get("descriptionHtml") or ""),
                "source": "career",
            })
        return jobs, ""

    if provider == "workday":
        host = info["host"]
        tenant = info["tenant"]
        site = info["site"]
        recruiting = bool(info.get("recruiting"))
        endpoint = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
        base_prefix = f"https://{host}/recruiting/{tenant}/{site}" if recruiting else f"https://{host}/{site}"
        offset = 0
        for _page in range(max_pages):
            if autopilot.stopped() or len(jobs) >= max_jobs:
                break
            ok, data, _st, err = safe_fetch_json(
                endpoint,
                method="POST",
                json_body={"appliedFacets": {}, "limit": WORKDAY_PAGE_SIZE, "offset": offset, "searchText": ""},
            )
            if not ok:
                return (jobs, "") if jobs else ([], err)
            postings = data.get("jobPostings") if isinstance(data, dict) else []
            if not postings:
                break
            for j in postings:
                if not isinstance(j, dict):
                    continue
                title = str(j.get("title") or "").strip()
                ext_path = str(j.get("externalPath") or "").strip()
                if not title or not ext_path:
                    continue
                if not ext_path.startswith("/"):
                    ext_path = "/" + ext_path
                jobs.append({
                    "title": title,
                    "company": company_default,
                    "location": str(j.get("locationsText") or "").strip(),
                    "url": base_prefix + ext_path,
                    "ext_id": ext_path.rsplit("_", 1)[-1] if "_" in ext_path else "",
                    "posted": str(j.get("postedOn") or "")[:30],
                    "description": "",
                    "source": "career",
                })
                if len(jobs) >= max_jobs:
                    break
            total = int(data.get("total") or 0) if isinstance(data, dict) else 0
            offset += len(postings)
            if total and offset >= total:
                break
            if len(postings) < WORKDAY_PAGE_SIZE:
                break
        return jobs, ""

    if provider == "smartrecruiters":
        offset = 0
        for _page in range(max_pages):
            if autopilot.stopped() or len(jobs) >= max_jobs:
                break
            ok, data, _st, err = safe_fetch_json(
                f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100&offset={offset}"
            )
            if not ok:
                return (jobs, "") if jobs else ([], err)
            content = data.get("content") if isinstance(data, dict) else []
            if not content:
                break
            for j in content:
                if not isinstance(j, dict):
                    continue
                title = str(j.get("name") or "").strip()
                jid = str(j.get("id") or "").strip()
                if not title or not jid:
                    continue
                loc_obj = j.get("location") if isinstance(j.get("location"), dict) else {}
                loc = ", ".join(str(x).strip() for x in (loc_obj.get("city"), loc_obj.get("country")) if x)
                jobs.append({
                    "title": title,
                    "company": str((j.get("company") or {}).get("name") or company_default),
                    "location": loc,
                    "url": f"https://jobs.smartrecruiters.com/{slug}/{jid}",
                    "ext_id": jid,
                    "posted": str(j.get("releasedDate") or "")[:10],
                    "description": "",
                    "source": "career",
                })
                if len(jobs) >= max_jobs:
                    break
            total = int(data.get("totalFound") or 0) if isinstance(data, dict) else 0
            offset += len(content)
            if total and offset >= total:
                break
            if len(content) < 100:
                break
        return jobs, ""

    if provider == "workable":
        ok, data, _st, err = safe_fetch_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")
        if not ok:
            return [], err
        raw_jobs = data.get("jobs") if isinstance(data, dict) else []
        for j in (raw_jobs or [])[:max_jobs]:
            if not isinstance(j, dict):
                continue
            title = str(j.get("title") or "").strip()
            link = str(j.get("url") or j.get("application_url") or "").strip()
            if not title or not link:
                continue
            loc = ", ".join(str(x).strip() for x in (j.get("city"), j.get("country")) if x)
            jobs.append({
                "title": title,
                "company": str((data or {}).get("name") or company_default) if isinstance(data, dict) else company_default,
                "location": loc,
                "url": link,
                "ext_id": str(j.get("shortcode") or ""),
                "posted": str(j.get("published_on") or "")[:10],
                "description": "",
                "source": "career",
            })
        return jobs, ""

    return [], f"Unsupported ATS provider: {provider}"


# ------------------------------------------------------------------ generic career pages & pagination
def detect_page_blocker(status_code: int, html: str) -> str:
    """Return a plain reason when a page shows a bot check, captcha, or login wall. Never bypasses."""
    if status_code == 401:
        return "Sign-in required to read this page (HTTP 401)."
    if status_code == 403:
        return "Blocked by site protection (HTTP 403); open in browser to review."
    if status_code == 429:
        return "Rate limited by site (HTTP 429). Try again later."
    snippet = (html or "")[:50000]
    if _BOT_CHECK_RX.search(snippet):
        return "Bot check detected; open in browser to review."
    if _CAPTCHA_RX.search(snippet):
        return "CAPTCHA / human verification detected; open in browser to review."
    if re.search(r'<input[^>]+type=["\']password["\']', snippet, re.I) and "jobposting" not in snippet.lower():
        return "Sign-in required to read this page."
    return ""


class _NextPageParser(HTMLParser):
    def __init__(self, base_url: str):
        super().__init__(convert_charrefs=True)
        self.base_url = base_url
        self.rel_next: list[str] = []
        self.text_next: list[str] = []
        self._href: str | None = None
        self._text: list[str] = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        d = {k.lower(): v for k, v in attrs}
        href = d.get("href")
        if not href:
            return
        full = urljoin(self.base_url, href.strip())
        rel = (d.get("rel") or "").lower().split()
        if "next" in rel:
            self.rel_next.append(full)
        self._href = full
        self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            label = " ".join("".join(self._text).split())
            if _NEXT_TEXT_RX.match(label):
                self.text_next.append(self._href)
            self._href = None
            self._text = []


def _find_next_page_url(current_url: str, start_url: str, html: str, links: list[str], visited: set[str]) -> str:
    parser = _NextPageParser(current_url)
    try:
        parser.feed(html or "")
        parser.close()
    except Exception:
        pass
    candidates = [*parser.rel_next, *parser.text_next]
    for lk in links or []:
        if _PAGINATION_URL_RX.search(lk):
            candidates.append(lk)
    for cand in candidates:
        full = urljoin(current_url, cand).split("#", 1)[0]
        if not full.startswith(("http://", "https://")):
            continue
        norm = full.rstrip("/")
        if norm in visited:
            continue
        if not career_scan._on_target_host(start_url, full):
            continue
        return full
    return ""


def _company_from_url(url: str) -> str:
    host = (urlparse(url).hostname or "").lower().removeprefix("www.").removeprefix("careers.").removeprefix("jobs.")
    label = host.split(".")[0] if host else ""
    return _slug_company(label) or host


def read_career_page(
    url: str,
    max_pages: int = DEFAULT_MAX_PAGES,
    max_jobs: int = DEFAULT_MAX_JOBS_PER_TARGET,
    fallback_events: list[dict] | None = None,
) -> tuple[list[dict], int, str]:
    """Read a generic career page and follow same-site pagination with caps."""
    max_pages = max(1, min(int(max_pages or DEFAULT_MAX_PAGES), MAX_PAGES_CAP))
    max_jobs = max(1, min(int(max_jobs or DEFAULT_MAX_JOBS_PER_TARGET), MAX_JOBS_PER_TARGET_CAP))
    company_default = _company_from_url(url)
    visited: set[str] = set()
    seen_urls: set[str] = set()
    jobs: list[dict] = []
    current = url
    pages_read = 0

    for page_idx in range(max_pages):
        if autopilot.stopped() or len(jobs) >= max_jobs:
            break
        norm_cur = current.split("#", 1)[0].rstrip("/")
        if norm_cur in visited:
            break
        visited.add(norm_cur)
        ok, final_url, html, links, status, err = safe_fetch_page(current)
        blocker = detect_page_blocker(status, html)
        if blocker:
            return (jobs, pages_read, "") if jobs else ([], pages_read, blocker)
        if not ok:
            return (jobs, pages_read, "") if jobs else ([], pages_read, err or f"Could not read page ({status}).")
        pages_read += 1
        visited.add(final_url.split("#", 1)[0].rstrip("/"))

        page_jobs = career_scrapy._extract_jsonld_jobs(html, final_url)
        if not page_jobs and page_idx == 0:
            # Reuse existing Firecrawl -> Jina -> Scrapy -> Obscura -> direct fallback chain.
            page_jobs = career_scan.extract_jobs(final_url, fallback_events=fallback_events)
        elif not page_jobs:
            parser = career_scan._CareerHTMLParser(final_url)
            parser.feed(html)
            parser.close()
            page_jobs = career_scan._extract_from_markdown("".join(parser.parts).strip())

        for j in page_jobs or []:
            if not isinstance(j, dict):
                continue
            title = str(j.get("title") or "").strip()
            raw_link = str(j.get("url") or "").strip()
            if not title or not raw_link:
                continue
            full_link = urljoin(final_url, raw_link)
            if _url_refusal(full_link)[2]:
                continue
            canon = canonical_posting_url(full_link)
            if canon in seen_urls:
                continue
            seen_urls.add(canon)
            jobs.append({
                "title": title,
                "company": str(j.get("company") or company_default).strip(),
                "location": str(j.get("location") or "").strip(),
                "url": full_link,
                "description": _strip_html(j.get("description") or ""),
                "source": "career",
            })
            if len(jobs) >= max_jobs:
                break

        next_url = _find_next_page_url(final_url, url, html, links, visited)
        if not next_url:
            break
        current = next_url

    return jobs, pages_read, ""


def _resolve_domain_target(url: str) -> tuple[str, str, dict]:
    """For a bare domain URL, try ATS discovery first, then career_scan.find_career_url."""
    parsed = urlparse(url)
    domain = (parsed.hostname or "").lower().removeprefix("www.")
    company = _slug_company(domain.split(".")[0])
    slugs = [s for s in career_resolve.slugs(company, domain) if s]
    for ats, board_url in ats_directory.lookup(company, slugs):
        detected = detect_ats_board(board_url)
        if detected:
            return "ats", detected[0], detected[1]
    # Try finding a careers page URL via the existing Firecrawl/fallback finder.
    try:
        found = career_scan.find_career_url(domain)
    except Exception:
        found = ""
    if found:
        detected = detect_ats_board(found)
        if detected:
            return "ats", detected[0], detected[1]
        return "page", found, {}
    return "page", url, {}


# ------------------------------------------------------------------ scoring, matching & saving
def _split_list(val) -> list[str]:
    if not val:
        return []
    if isinstance(val, (list, tuple)):
        items = [str(x).strip() for x in val if str(x).strip()]
    else:
        items = [x.strip() for x in re.split(r"[,;\n]+", str(val)) if x.strip()]
    return list(dict.fromkeys(items))


def _evaluate_match(profile: dict, cfg: dict, rp: dict, job: dict, role_override: list[str], loc_override: list[str]) -> tuple[float, list[str], bool, str]:
    eff = copy.deepcopy(profile)
    search = eff.setdefault("search", {})
    if loc_override:
        search["locations"] = loc_override
    if role_override:
        search["keywords"] = role_override
        role_terms = [re.escape(r) for r in role_override]
        old_inc = str(search.get("title_include") or "").strip()
        search["title_include"] = "|".join(role_terms) if role_terms else old_inc
        # Do not let profile excludes drop a role the user explicitly typed ("" matches everything in regex).
        search["title_exclude"] = r"(?!)"
    min_score = float(cfg.get("min_score", 40))
    sc, matched, reason = autopilot.score_job(eff, cfg, rp, job)
    if role_override and not reason:
        return float(sc), matched, sc >= min_score, ("" if sc >= min_score else f"below min score ({sc:g} < {min_score:g})")
    if role_override and reason == "weak skill overlap":
        # User explicitly typed a target role; evaluate title + location similarity honestly.
        best_sim = max((career_resolve.title_similarity(r, job.get("title", "")) for r in role_override), default=0.0)
        if best_sim >= career_resolve.TITLE_MIN:
            import composer
            loc_bonus = 15 if (loc_override and not autopilot.location_mismatch(eff, job)) else 0
            parsed = composer.parse_jd(job.get("title", ""), job.get("company", ""), job.get("description") or "", eff)
            owner_years = composer.candidate_experience_years(eff, (rp or {}).get("text") or "")
            penalty = autopilot.experience_penalty(parsed.get("min_years"), owner_years)
            override_score = round(max(0.0, min(100.0, max(float(sc), 45.0 + 40.0 * best_sim + loc_bonus)) - penalty), 1)
            return override_score, matched, override_score >= min_score, ""
    if not reason and sc < min_score:
        return float(sc), matched, False, f"below min score ({sc:g} < {min_score:g})"
    return float(sc), matched, (not reason and sc >= min_score), reason


def _existing_job(url: str) -> dict | None:
    canon = canonical_posting_url(url)
    with core.db() as db:
        row = db.execute(
            "SELECT id, status, reason, score, matched FROM jobs WHERE url=? OR apply_url=? LIMIT 1",
            (url, url),
        ).fetchone()
        if row:
            return dict(row)
        for r in db.execute("SELECT id, status, reason, score, matched, url, apply_url FROM jobs"):
            if canonical_posting_url(r["url"]) == canon or canonical_posting_url(r["apply_url"] or "") == canon:
                return dict(r)
    return None


def _is_auto_eligible_job_url(target_url: str, job_url: str, target_kind: str = "page", target_info: dict | None = None) -> bool:
    """True only when a found job URL is on the scanned site's own domain or a known ATS posting for that company."""
    if _url_refusal(job_url)[2]:
        return False
    job_ats = detect_ats_board(job_url)
    if target_kind != "page" and target_info:
        want_slug = str(target_info.get("slug") or target_info.get("tenant") or "").strip().lower()
        if job_ats and job_ats[0] == target_kind:
            got_slug = str(job_ats[1].get("slug") or job_ats[1].get("tenant") or "").strip().lower()
            if want_slug and got_slug == want_slug:
                return True
        target_company = _slug_company(want_slug)
    else:
        if career_scan._on_target_host(target_url, job_url):
            return True
        target_company = _company_from_url(target_url)
    if not target_company:
        return False
    if job_ats:
        got_slug = str(job_ats[1].get("slug") or job_ats[1].get("tenant") or "").strip().lower()
        target_words = career_resolve._company_words(target_company) - career_resolve.WORKDAY_GENERIC_COMPANY_WORDS
        slug_tokens = {t for t in re.split(r"[^a-z0-9]+", got_slug) if t}
        if target_words and target_words.issubset(slug_tokens):
            return True
        joined = "".join(re.findall(r"[a-z0-9]+", career_resolve.SUFFIX_RX.sub(" ", target_company.lower())))
        if len(joined) >= 3 and re.sub(r"[^a-z0-9]", "", got_slug) == joined:
            return True
    import selected_apply
    return (
        selected_apply._ats_tenant_owned(job_url, target_company, career_resolve)
        and selected_apply._is_single_no_endpoint_posting(job_url, career_resolve)
    )


def _title_excluded_by_profile(profile: dict, title: str) -> bool:
    pat = str((profile.get("search") or {}).get("title_exclude") or "").strip()
    if not pat:
        return False
    try:
        return bool(re.search(pat, str(title or ""), re.I))
    except re.error:
        return False


def _save_job_record(
    j: dict,
    score: float,
    matched: list[str],
    matches_profile: bool,
    match_reason: str,
    auto_eligible: bool = True,
) -> tuple[int, bool, str]:
    """Save job without duplicates. Never overwrite an existing job's status. Returns (id, is_new, status)."""
    url = j["url"]
    if _url_refusal(url)[2]:
        return 0, False, "refused"
    inserted = autopilot.save_job({
        "source": j.get("source") or "career",
        "ext_id": str(j.get("ext_id") or ""),
        "url": url,
        "apply_url": url,
        "title": j["title"],
        "company": j.get("company") or "",
        "location": j.get("location") or "",
        "posted": str(j.get("posted") or "")[:30],
        "description": j.get("description") or "",
        "apply_type": "external",
    })
    if inserted:
        jid = autopilot._job_id(url)
        status = "scored" if (matches_profile and auto_eligible) else "skip"
        autopilot.set_job(
            jid,
            score=score,
            matched=json.dumps(matched),
            status=status,
            reason="" if (matches_profile and auto_eligible) else match_reason,
        )
        return jid, True, status
    existing = _existing_job(url)
    if existing:
        return int(existing["id"]), False, str(existing.get("status") or "scored")
    return 0, False, "new"


def _write_progress(run_id: str | None, payload: dict) -> None:
    if not run_id:
        return
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"{run_id}.json").write_text(json.dumps(payload, default=str))


def scan_pages(opts: dict, run_id: str | None = None, log=print) -> dict:
    """Scan user-supplied career page links / ATS boards / domains and return all found jobs."""
    raw_urls = opts.get("urls") if opts.get("urls") is not None else opts.get("targets")
    targets = parse_targets(raw_urls)
    if not targets:
        return {"error": "Enter at least one career page link, ATS board link, or company domain."}
    max_pages = max(1, min(int(opts.get("max_pages") or DEFAULT_MAX_PAGES), MAX_PAGES_CAP))
    max_jobs = max(1, min(int(opts.get("max_jobs_per_page") or DEFAULT_MAX_JOBS_PER_TARGET), MAX_JOBS_PER_TARGET_CAP))
    role_override = _split_list(opts.get("role") or opts.get("roles"))
    loc_override = _split_list(opts.get("location") or opts.get("locations"))

    profile = core.load_profile()
    cfg = autopilot.cfg(profile)
    rp = composer.resume_profile(profile)

    pages: list[dict] = []
    all_jobs: list[dict] = []
    seen_canon: set[str] = set()
    fallback_events: list[dict] = []
    saved_new = 0
    ok_pages = 0
    err_pages = 0

    for idx, target in enumerate(targets, 1):
        if autopilot.stopped():
            pages.append({"target": target, "status": "stopped", "found": 0, "pages_read": 0, "error": "Stopped."})
            break
        log(f"[career-page] ({idx}/{len(targets)}) Reading {target}")
        _write_progress(run_id, {
            "status": "running",
            "pages_done": idx - 1,
            "pages_total": len(targets),
            "current_target": target,
            "pages": pages,
            "jobs": all_jobs,
            "found": len(all_jobs),
            "matching": sum(1 for j in all_jobs if j.get("matches_profile")),
            "saved_new": saved_new,
        })

        ip, refusal = validate_public_url(target)
        if not ip:
            err_pages += 1
            pages.append({"target": target, "status": "error", "found": 0, "pages_read": 0, "error": refusal})
            log(f"[career-page] REFUSED {target}: {refusal}")
            continue

        effective_target = target
        target_info: dict | None = None
        detected = detect_ats_board(target)
        if detected:
            found, err = read_ats_board(detected[0], detected[1], max_pages=max_pages, max_jobs=max_jobs)
            pages_read = 1 if (found or not err) else 0
            kind = detected[0]
            target_info = detected[1]
        else:
            parsed = urlparse(target)
            if parsed.path in ("", "/"):
                kind, resolved, info = _resolve_domain_target(target)
                if kind == "ats":
                    found, err = read_ats_board(resolved, info, max_pages=max_pages, max_jobs=max_jobs)
                    pages_read = 1 if (found or not err) else 0
                    kind = resolved
                    target_info = info
                else:
                    r_ip, r_err = validate_public_url(resolved)
                    if not r_ip:
                        found, pages_read, err = [], 0, r_err
                    else:
                        effective_target = resolved
                        found, pages_read, err = read_career_page(
                            resolved, max_pages=max_pages, max_jobs=max_jobs, fallback_events=fallback_events
                        )
            else:
                kind = "page"
                found, pages_read, err = read_career_page(
                    target, max_pages=max_pages, max_jobs=max_jobs, fallback_events=fallback_events
                )

        if err and not found:
            err_pages += 1
            pages.append({"target": target, "status": "error", "found": 0, "pages_read": pages_read, "error": err, "kind": kind})
            log(f"[career-page] ERROR {target}: {err}")
            continue

        ok_pages += 1
        target_count = 0
        for j in found:
            if _url_refusal(j["url"])[2]:
                continue
            canon = canonical_posting_url(j["url"])
            if canon in seen_canon:
                continue
            seen_canon.add(canon)
            score, matched, matches_profile, match_reason = _evaluate_match(profile, cfg, rp, j, role_override, loc_override)
            auto_eligible = _is_auto_eligible_job_url(effective_target, j["url"], target_kind=kind, target_info=target_info)
            save_reason = match_reason
            if matches_profile and not auto_eligible:
                save_reason = "Link is outside the scanned site's domain; apply manually."
            elif matches_profile and role_override and _title_excluded_by_profile(profile, j["title"]):
                auto_eligible = False
                save_reason = "Excluded by profile title filter (matched via scan role override)."
            jid, is_new, db_status = _save_job_record(
                j, score, matched, matches_profile, save_reason, auto_eligible=auto_eligible
            )
            if db_status == "refused":
                continue
            if is_new:
                saved_new += 1
            target_count += 1
            all_jobs.append({
                "id": jid,
                "title": j["title"],
                "company": j.get("company") or "",
                "location": j.get("location") or "",
                "url": j["url"],
                "apply_url": j["url"],
                "source": j.get("source") or "career",
                "application_method": "career",
                "score": score,
                "matched": matched,
                "matches_profile": matches_profile,
                "auto_eligible": bool(matches_profile and auto_eligible),
                "match_reason": match_reason if not matches_profile else save_reason,
                "status": db_status,
                "already_saved": not is_new,
                "from_target": target,
            })
        pages.append({
            "target": target,
            "status": "ok",
            "found": target_count,
            "pages_read": pages_read,
            "error": err,
            "kind": kind,
        })
        log(f"[career-page] OK {target}: {target_count} job(s)")

    # Matching jobs first, highest score first.
    all_jobs.sort(key=lambda r: (0 if r.get("matches_profile") else 1, -(r.get("score") or 0), r.get("id") or 0))
    if ok_pages and err_pages:
        overall = "partial"
    elif ok_pages:
        overall = "ok"
    else:
        overall = "failed"
    out = {
        "status": overall,
        "pages": pages,
        "pages_done": len(pages),
        "pages_total": len(targets),
        "jobs": all_jobs,
        "found": len(all_jobs),
        "matching": sum(1 for j in all_jobs if j.get("matches_profile")),
        "saved_new": saved_new,
        "role": ", ".join(role_override),
        "location": ", ".join(loc_override),
        "finished": core.now_iso(),
    }
    if fallback_events:
        out["fallback_used"] = True
        out["fallbacks"] = fallback_events
    if overall == "failed" and pages:
        out["error"] = "; ".join(f"{p['target']}: {p['error']}" for p in pages if p.get("error"))[:400]
    _write_progress(run_id, out)
    return out


def results_for(run_id: str) -> dict:
    """Load saved results for a career_page_scan run and enrich with live DB application state."""
    rid = re.sub(r"[^A-Za-z0-9._-]", "", str(run_id or ""))
    f = RESULTS / f"{rid}.json"
    if not f.exists():
        st = core.run_status(rid, 5)
        if "error" in st:
            return st
        return {"error": "no results yet", "state": st.get("state"), "queued": st.get("queued", False)}
    out = json.loads(f.read_text())
    ids = [int(j["id"]) for j in out.get("jobs", []) if isinstance(j.get("id"), int) and j["id"] > 0]
    if ids:
        with core.db() as db:
            now = {
                r["id"]: dict(r)
                for r in db.execute(
                    f"SELECT id,status,reason,contact FROM jobs WHERE id IN ({','.join('?' * len(ids))})", ids
                )
            }
        for j in out["jobs"]:
            live = now.get(j.get("id"))
            if live:
                j.update({k: v for k, v in live.items() if k != "id"})
    import selected_apply
    selected_apply.reconcile()
    selected_apply.decorate(out.get("jobs", []))
    out["run_id"] = rid
    return out


if __name__ == "__main__":
    opts = json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}
    rid = os.environ.get("JOBHUB_RUN_ID") or f"career-page-{int(time.time())}"
    res = scan_pages(opts, run_id=rid)
    summary = {k: v for k, v in res.items() if k != "jobs"}
    print("SUMMARY " + json.dumps(summary, default=str), flush=True)
    sys.exit(1 if res.get("status") == "failed" and not res.get("jobs") else 0)
