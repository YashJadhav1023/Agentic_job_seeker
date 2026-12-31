"""Career-page scan via Jina Reader / Firecrawl / direct open-source."""

import ipaddress
import json
import re
import socket
import sys
import time
from contextvars import ContextVar
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import requests  # noqa: E402

import autopilot  # noqa: E402
import contacts  # noqa: E402
import core  # noqa: E402
import keys  # noqa: E402
import llm  # noqa: E402

FIRECRAWL_API = "https://api.firecrawl.dev/v2"
JINA_API = "https://r.jina.ai"

CAREER_RX = re.compile(r"/(careers?|jobs?|join-us|work-with-us|openings?|opportunities)(/|$|\?)", re.I)
MAX_DIRECT_BYTES = 2 * 1024 * 1024
MAX_DIRECT_REDIRECTS = 5

SCHEMA = {
    "type": "object",
    "properties": {
        "jobs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "location": {"type": "string"},
                    "url": {"type": "string"},
                    "description": {"type": "string"},
                },
                "required": ["title", "url"],
            },
        }
    },
    "required": ["jobs"],
}


class ScannerUnavailable(Exception):
    pass


FirecrawlUnavailable = ScannerUnavailable
OutOfCredits = ScannerUnavailable


def _retry_delay(response, default: int, maximum: int) -> int:
    # Retry-After can also be an HTTP date; keep the bounded default in that case.
    try:
        delay = int(response.headers.get("Retry-After", 0) or 0)
    except (TypeError, ValueError):
        delay = 0
    return min(delay if delay > 0 else default, maximum)


def _default_post(path: str, body: dict, timeout: int = 90) -> dict:
    key = keys.get("firecrawl")
    if not key:
        raise FirecrawlUnavailable("JOBHUB_FIRECRAWL_API_KEY is not set")
    cooling = keys.failed("firecrawl")
    if cooling:
        raise FirecrawlUnavailable(cooling)
    for attempt in range(3):
        r = requests.post(FIRECRAWL_API + path, json=body, headers={"Authorization": f"Bearer {key}"}, timeout=timeout)
        kind = keys.classify(r.status_code, r.text[:300] if r.status_code >= 400 else "")
        if kind and kind != "rate_limited":
            keys.mark_failed("firecrawl", kind)
            raise FirecrawlUnavailable(keys.failed("firecrawl") or kind)
        if r.status_code == 429 or r.status_code >= 500 or kind == "rate_limited":
            if attempt == 2:
                raise FirecrawlUnavailable(f"Firecrawl busy (HTTP {r.status_code})")
            time.sleep(_retry_delay(r, 5 * (attempt + 1), 30))
            continue
        r.raise_for_status()
        return r.json()


_post = _default_post


def _is_post_mocked() -> bool:
    return _post is not _default_post


def scanner_provider() -> str:
    """Return the first available provider, including optional local providers."""
    return provider_chain()[0]


def api_key() -> str:
    return keys.get("jina")  # only used for Jina requests; Firecrawl reads its own key in _default_post


def _get(target_url: str, json_format: bool = False, timeout: int = 40):
    key = api_key()
    headers = {
        "Accept": "application/json" if json_format else "text/plain",
        "X-Timeout": "30",
    }
    if key:
        headers["Authorization"] = f"Bearer {key}"
    cooling = keys.failed("jina")
    if cooling:
        raise ScannerUnavailable(cooling)

    # Do not treat lookalike hosts as the Jina API and send our bearer token to them.
    url = target_url if target_url.startswith(JINA_API + "/") else f"{JINA_API}/{target_url}"
    for attempt in range(3):
        try:
            r = requests.get(url, headers=headers, timeout=timeout)
        except Exception as e:
            if attempt == 2:
                raise ScannerUnavailable(f"Scanner connection error: {str(e)[:100]}") from e
            time.sleep(2 * (attempt + 1))
            continue

        kind = keys.classify(r.status_code, r.text[:300] if r.status_code >= 400 else "")
        if kind and kind != "rate_limited":
            keys.mark_failed("jina", kind)
            raise ScannerUnavailable(keys.failed("jina") or kind)
        if r.status_code == 429 or r.status_code >= 500 or kind == "rate_limited":
            if attempt == 2:
                raise ScannerUnavailable(f"Scanner busy (HTTP {r.status_code})")
            time.sleep(_retry_delay(r, 3 * (attempt + 1), 20))
            continue
        r.raise_for_status()
        return r.json() if json_format else r.text
    raise ScannerUnavailable("Scanner unavailable")


def _http_url(url: str):
    """Parse an HTTP URL without credentials or ambiguous URL delimiters."""
    try:
        if not url or "\\" in url or any(ord(c) <= 32 or ord(c) == 127 for c in url):
            return None
        parsed = urlparse(url)
        if (parsed.scheme not in ("http", "https") or not parsed.hostname
                or parsed.username is not None or parsed.password is not None):
            return None
        # Accessing .port also rejects malformed and out-of-range ports.
        if parsed.port == 0:
            return None
        return parsed
    except (TypeError, ValueError):
        return None


def _resolve_public_ip(url: str) -> str | None:
    """Return a connection address only if all DNS results are publicly routable."""
    parsed = _http_url(url)
    if parsed is None:
        return None
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80),
                                       type=socket.SOCK_STREAM)
        if not addresses:
            return None
        for entry in addresses:
            ip = ipaddress.ip_address(entry[4][0])
            if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
                ip = ip.ipv4_mapped
            if (not ip.is_global or ip.is_private or ip.is_loopback or ip.is_link_local
                    or ip.is_multicast or ip.is_reserved or ip.is_unspecified):
                return None
        return addresses[0][4][0]
    except (OSError, ValueError, UnicodeError):
        return None


class _CareerHTMLParser(HTMLParser):
    """Collect readable text and links without loading scripts or parsing raw HTML by hand."""

    def __init__(self, url: str):
        super().__init__(convert_charrefs=True)
        self.url = url
        self.parts: list[str] = []
        self.links: list[str] = []
        self._href: str | None = None
        self._anchor: list[str] = []
        self._ignored: str | None = None

    def _finish_anchor(self):
        if self._href:
            text = " ".join("".join(self._anchor).split())
            self.parts.append(f"[{text}]({self._href})" if text else "")
        self._href = None
        self._anchor = []

    def handle_starttag(self, tag, attrs):
        if self._ignored:
            return
        if tag in ("script", "style"):
            self._ignored = tag
        elif tag == "a":
            self._finish_anchor()
            href = dict(attrs).get("href")
            if href:
                try:
                    candidate = urljoin(self.url, href.strip())
                    if _http_url(candidate):
                        self._href = candidate
                        self.links.append(candidate)
                except ValueError:
                    pass
        elif tag in ("br", "p", "div", "li", "section", "h1", "h2", "h3"):
            self.handle_data("\n")

    def handle_endtag(self, tag):
        if self._ignored:
            if tag == self._ignored:
                self._ignored = None
        elif tag == "a":
            self._finish_anchor()
            self.parts.append("\n")
        elif tag in ("p", "div", "li", "section", "h1", "h2", "h3"):
            self.handle_data("\n")

    def handle_data(self, data):
        if not self._ignored:
            (self._anchor if self._href else self.parts).append(data)

    def close(self):
        super().close()
        self._finish_anchor()


class _PinnedAdapter(requests.adapters.HTTPAdapter):
    def __init__(self, ip: str):
        super().__init__()
        self.ip = ip

    def build_connection_pool_key_attributes(self, request, verify, cert=None):
        # Only the socket uses the IP. Keep the original authority for HTTP and TLS.
        host, options = super().build_connection_pool_key_attributes(request, verify, cert)
        request.headers["Host"] = urlparse(request.url).netloc
        if host["scheme"] == "https":
            options.update(server_hostname=host["host"], assert_hostname=host["host"])
        host["host"] = self.ip
        return host, options


class _DirectSession(requests.Session):
    def __init__(self):
        super().__init__()
        # Do not let an environment proxy resolve the URL differently than our DNS check.
        self.trust_env = False

    def resolve_redirects(self, *args, **kwargs):
        # Requests normally reads the redirect body to prepare Response.next even
        # with allow_redirects=False. We handle the Location header ourselves.
        return iter(())


def _fetch_direct(url: str, timeout: int = 25) -> tuple[str, list[str]]:
    """Fetch a bounded public HTML page, checking DNS again before each redirect."""
    ua = "Mozilla/5.0 (compatible; JobHubCareerScanner/1.0)"
    try:
        for hop in range(MAX_DIRECT_REDIRECTS + 1):
            if autopilot.stopped():
                return "", []
            ip = _resolve_public_ip(url)
            if not ip:
                return "", []
            with _DirectSession() as session:
                session.mount(urlparse(url).scheme + "://", _PinnedAdapter(ip))
                with session.get(url, headers={"User-Agent": ua}, timeout=timeout,
                                 allow_redirects=False, stream=True) as response:
                    if response.status_code in (301, 302, 303, 307, 308):
                        location = response.headers.get("Location")
                        if not location or hop == MAX_DIRECT_REDIRECTS:
                            return "", []
                        url = urljoin(url, location)
                        continue
                    if not 200 <= response.status_code < 300:
                        return "", []
                    body = bytearray()
                    for chunk in response.iter_content(chunk_size=65536):
                        if len(body) + len(chunk) > MAX_DIRECT_BYTES:
                            return "", []
                        body.extend(chunk)
                    html = body.decode(response.encoding or "utf-8", errors="replace")
                    parser = _CareerHTMLParser(url)
                    parser.feed(html)
                    parser.close()
                    return "".join(parser.parts).strip(), list(dict.fromkeys(parser.links))
    except Exception:
        return "", []
    return "", []


def _on_target_host(target: str, url: str) -> bool:
    """Allow an employer's own subdomains without trusting sibling hosting tenants."""
    from career_apply_browser import _registrable_domain

    origin, candidate = _http_url(target), _http_url(url)
    if not origin or not candidate:
        return False
    source = origin.hostname.rstrip(".").removeprefix("www.")
    dest = candidate.hostname.rstrip(".").removeprefix("www.")
    if source == dest:
        return True
    domain = _registrable_domain(source)
    return bool(domain) and dest.endswith("." + source) and _registrable_domain(dest) == domain


def _career_links(target: str, links) -> list[str]:
    def is_career_link(url):
        parsed = urlparse(url)
        return CAREER_RX.search(parsed.path) or (
            parsed.path in ("", "/") and parsed.hostname.startswith(("careers.", "jobs.")))

    return sorted({u for u in links if u and _on_target_host(target, u) and is_career_link(u)},
                  key=lambda u: (len(u), u))


def _is_cooling(service: str) -> str:
    return keys.failed(service)


def provider_chain(primary: str | None = None) -> list[str]:
    """Prefer configured, available providers. Keep a direct fetch as last resort."""
    import career_scrapy
    import obscura_client

    if primary == "direct":
        return ["direct"]
    order = []
    if primary not in ("scrapy", "obscura"):
        preferred = primary or ("firecrawl" if _is_post_mocked() else "jina")
        for service in dict.fromkeys((preferred, "jina", "firecrawl")):
            if service not in ("jina", "firecrawl"):
                continue
            injected = service == "firecrawl" and _is_post_mocked()
            if (injected or keys.get(service)) and not _is_cooling(service):
                order.append(service)
    if primary != "obscura" and career_scrapy.is_available():
        order.append("scrapy")
    if obscura_client.is_cli_available():
        order.append("obscura")
    return [*order, "direct"]


# The one-argument provider hooks may run in overlapping scanner threads.
_CURRENT_FALLBACKS: ContextVar[list[dict] | None] = ContextVar("career_fallbacks", default=None)
_FIRECRAWL_BUDGET: ContextVar[dict | None] = ContextVar("firecrawl_budget", default=None)


def _consume_firecrawl_budget(path: str) -> None:
    """Enforce and log per-run Firecrawl /scrape and /map call caps when a budget is active."""
    budget = _FIRECRAWL_BUDGET.get()
    if budget is None:
        return
    used = int(budget.get("used", 0))
    cap = int(budget.get("max", 0))
    log = budget.get("log")
    if used >= cap:
        raise ScannerUnavailable(f"Firecrawl call cap reached ({cap}/run)")
    budget["used"] = used + 1
    if log:
        log(f"[career] firecrawl {path} ({budget['used']}/{cap})")


def _record_fallback(events: list[dict] | None, provider: str, reason: object) -> None:
    msg = keys.redact(str(reason))[:160]
    target = events if events is not None else _CURRENT_FALLBACKS.get()
    if target is not None:
        target.append({"from": provider, "reason": msg})
    print(f"[career] {provider} unavailable ({msg}); falling back", flush=True)


def _on_page(jobs: list, markdown: str) -> list:
    """Only what the page itself shows: a job whose title stands there, with a link taken from the page. The model reads
    the page; it does not know addresses."""
    links = [(" ".join(t.split()).casefold(), u) for t, u in re.findall(r"\[([^\]\n]{1,200})\]\(([^\s)]+)\)", markdown)]
    urls, page, out = {u for _, u in links} | set(re.findall(r"https?://[^\s)\]>\"']+", markdown)), " ".join(markdown.split()).casefold(), []
    for job in jobs:
        title = " ".join(str(job.get("title") or "").split()) if isinstance(job, dict) else ""
        if not title:
            continue
        if title.casefold() not in page:
            out.append({**job, "title": title, "url": "", "on_page": False})
            continue
        url = str(job.get("url") or "").strip()
        if url not in urls:
            named = list(dict.fromkeys(u for t, u in links if title.casefold() in t))
            url = named[0] if len(named) == 1 else ""
        out.append({**job, "title": title, "url": url})
    return out


def _extract_from_markdown(markdown: str) -> list:
    if not markdown or len(markdown) < 50:
        jobs: list = []
        seen = set()
        for m in re.finditer(r'\[([^\]\n]{4,80})\]\((https?://[^\s)]+)\)', markdown or ""):
            title, link = m.group(1).strip(), m.group(2).strip()
            t_lower = title.lower()
            if any(w in t_lower for w in ("engineer", "developer", "manager", "lead", "designer", "architect", "analyst", "intern", "specialist")):
                if link not in seen:
                    seen.add(link)
                    jobs.append({"title": title, "url": link, "location": "", "description": ""})
        return jobs
    prompt = (
        "Extract every open job position listed on this careers page into a JSON object.\n"
        'Return this exact JSON shape: {"jobs": [{"title": "...", "location": "...", "url": "...", "description": "..."}]}\n'
        "Include all job titles and their links. If location or description is missing, use empty string.\n\n"
        f"DATA:\n{markdown[:12000]}"
    )
    try:
        res = llm.chat_json(prompt)
        if isinstance(res, dict) and "jobs" in res and isinstance(res["jobs"], list):
            return _on_page(res["jobs"], markdown)
    except Exception:
        pass
    jobs = []
    seen = set()
    for m in re.finditer(r'\[([^\]\n]{4,80})\]\((https?://[^\s)]+)\)', markdown):
        title, link = m.group(1).strip(), m.group(2).strip()
        t_lower = title.lower()
        if any(w in t_lower for w in ("engineer", "developer", "manager", "lead", "designer", "architect", "analyst", "intern", "specialist")):
            if link not in seen:
                seen.add(link)
                jobs.append({"title": title, "url": link, "location": "", "description": ""})
    return jobs


def _parse_rendered(html: str, url: str) -> tuple[str, list[str], list[dict]]:
    """Turn rendered HTML into (markdown, links, JSON-LD jobs)."""
    import career_scrapy

    parser = _CareerHTMLParser(url)
    parser.feed(html)
    parser.close()
    return ("".join(parser.parts).strip(), list(dict.fromkeys(parser.links)),
            career_scrapy._extract_jsonld_jobs(html, url))


# Providers whose empty or failed result falls through to the next one instead of ending the scan.
_SOFT_PROVIDERS = ("scrapy", "obscura")


def _find_with_provider(prov: str, target: str) -> str:
    if prov == "firecrawl":
        _consume_firecrawl_budget("/map")
        data = _post("/map", {"url": target, "search": "careers jobs openings", "limit": 15})
        urls = [(item.get("url") if isinstance(item, dict) else item) for item in (data.get("links") or [])]
        urls = _career_links(target, urls)
        return urls[0] if urls else ""

    if prov == "jina":
        data = _get(target, json_format=True)
        content = data.get("data", {}).get("content", "") if isinstance(data, dict) else str(data)
        found_urls = re.findall(r'https?://[^\s)"]+', content)
        for rel in re.findall(r'\[[^\]]*\]\((/[^\s)]+)\)', content):
            found_urls.append(urljoin(target, rel))
        if isinstance(data, dict):
            links_dict = data.get("data", {}).get("links") or {}
            if isinstance(links_dict, dict):
                for lk in links_dict.values():
                    if isinstance(lk, str):
                        found_urls.append(urljoin(target, lk) if lk.startswith("/") else lk)
        urls = _career_links(target, found_urls)
        return urls[0] if urls else ""

    if prov == "scrapy":
        import career_scrapy

        markdown, links = career_scrapy.crawl_find(target)
        links += [urljoin(target, rel) for rel in re.findall(r'\[[^\]]*\]\((/[^\s)]+)\)', markdown)]
        urls = _career_links(target, links)
        return urls[0] if urls else ""

    if prov == "obscura":
        import obscura_client

        markdown, links, _jobs = _parse_rendered(obscura_client.fetch_rendered_html(target), target)
        links += [urljoin(target, rel) for rel in re.findall(r'\[[^\]]*\]\((/[^\s)]+)\)', markdown)]
        urls = _career_links(target, links)
        return urls[0] if urls else ""

    # direct
    markdown, links = _fetch_direct(target)
    links += [urljoin(target, rel) for rel in re.findall(r'\[[^\]]*\]\((/[^\s)]+)\)', markdown)]
    urls = _career_links(target, links)
    return urls[0] if urls else ""


def find_career_url(domain: str, fallback_events: list[dict] | None = None) -> str:
    """Find the shortest career/index URL for *domain*, falling back on unavailable providers."""
    target = domain if domain.startswith(("https://", "http://")) else f"https://{domain}"
    chain = provider_chain(scanner_provider())
    for idx, prov in enumerate(chain):
        try:
            url = _find_with_provider(prov, target)
            if url or prov == "direct" or idx == len(chain) - 1:
                return url
            # Scrapy/Obscura found nothing: try the next provider.
            if prov not in _SOFT_PROVIDERS:
                return ""
        except ScannerUnavailable as exc:
            _record_fallback(fallback_events, prov, exc)
            continue
        except Exception as exc:
            if prov in _SOFT_PROVIDERS:
                _record_fallback(fallback_events, prov, exc)
                continue
            return ""
    return ""


def _extract_with_provider(prov: str, url: str) -> list:
    if prov == "firecrawl":
        _consume_firecrawl_budget("/scrape")
        data = _post("/scrape", {"url": url, "onlyMainContent": True, "timeout": 60000, "formats": [
            {"type": "json", "schema": SCHEMA,
             "prompt": "List every open job on this page with its title, location, absolute link and a short description."}]})
        return (((data.get("data") or {}).get("json")) or {}).get("jobs") or []

    if prov == "jina":
        markdown = _get(url, json_format=False)
        return _extract_from_markdown(markdown)

    if prov == "scrapy":
        import career_scrapy

        markdown, _links, jsonld_jobs = career_scrapy.crawl_extract(url)
        if jsonld_jobs:
            return jsonld_jobs
        return _extract_from_markdown(markdown)

    if prov == "obscura":
        import obscura_client

        markdown, _links, jsonld_jobs = _parse_rendered(obscura_client.fetch_rendered_html(url), url)
        return jsonld_jobs or _extract_from_markdown(markdown)

    # direct
    markdown, _links = _fetch_direct(url)
    return _extract_from_markdown(markdown)


def extract_jobs(url: str, fallback_events: list[dict] | None = None) -> list:
    """Extract job listings from a career page, falling back automatically on credits/quota errors."""
    chain = provider_chain(scanner_provider())
    for idx, prov in enumerate(chain):
        try:
            jobs = _extract_with_provider(prov, url)
            if jobs or prov == "direct" or idx == len(chain) - 1:
                return jobs
            if prov not in _SOFT_PROVIDERS:
                return []
        except ScannerUnavailable as exc:
            _record_fallback(fallback_events, prov, exc)
            continue
        except Exception as exc:
            if prov in _SOFT_PROVIDERS:
                _record_fallback(fallback_events, prov, exc)
                continue
            return []
    return []


def scan_company(profile: dict, company: str, per_company: int = 10, fallback_events: list[dict] | None = None) -> int:
    """Save relevant open roles of one company (name or domain). Returns how many new jobs were saved."""
    domain = company if "." in company else contacts.resolve_domain(company)
    if not domain:
        return 0
    token = _CURRENT_FALLBACKS.set(fallback_events)
    try:
        page = find_career_url(domain)
        if not page:
            return 0
        saved = 0
        for j in extract_jobs(page):
            title = (j.get("title") or "").strip()
            if j.get("on_page") is False or not title or not autopilot.title_ok(profile, title) \
                    or autopilot.location_mismatch(profile, {"location": j.get("location") or ""}):
                continue
            url = urljoin(page, (j.get("url") or "").strip())
            if autopilot.save_job({"source": "career", "url": url, "title": title,
                                   "company": company if "." not in company else domain.split(".")[0].title(),
                                   "location": j.get("location") or "", "description": j.get("description") or "",
                                   "company_site": domain, "apply_type": "external"}):
                saved += 1
            if saved >= per_company:
                break
        return saved
    finally:
        _CURRENT_FALLBACKS.reset(token)


def default_companies(limit: int) -> list:
    """Companies we already know (from HR contacts) whose career page has not been scanned yet."""
    with core.db() as c:
        rows = c.execute(
            "SELECT DISTINCT domain FROM hr_contacts WHERE domain NOT IN (SELECT company_site FROM jobs WHERE source='career') "
            "AND domain NOT LIKE '%gmail.%' AND domain NOT LIKE '%yahoo.%' AND domain NOT LIKE '%outlook.%' "
            "AND domain NOT LIKE '%hotmail.%' LIMIT ?", (limit,)).fetchall()
    return [r[0] for r in rows if r[0]]


def run(opts: dict) -> dict:
    provider_warnings: list[str] = []
    for svc in ("jina", "firecrawl"):
        if keys.get(svc) or (svc == "firecrawl" and _is_post_mocked()):
            cooling = _is_cooling(svc)
            if cooling:
                provider_warnings.append(keys.redact(cooling)[:160])
    p = core.load_profile()
    limit = int(opts.get("limit", 10))
    companies = opts.get("companies") or default_companies(limit)
    out = {"scanned": 0, "saved": 0, "failed": 0}
    fallback_events: list[dict] = []
    for name in companies[:limit]:
        if autopilot.stopped():
            break
        try:
            n = scan_company(p, name, fallback_events=fallback_events)
            out["scanned"] += 1
            out["saved"] += n
            print(f"[career] {name}: {n} new jobs", flush=True)
        except Exception as e:
            out["failed"] += 1
            print(f"[career] {name}: failed ({keys.redact(e)[:100]})", flush=True)
    if provider_warnings:
        out["provider_warnings"] = provider_warnings
    if fallback_events:
        out["fallback_used"] = True
        out["fallbacks"] = fallback_events
    return out


if __name__ == "__main__":
    print("SUMMARY " + json.dumps(run(json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}), indent=2), flush=True)
