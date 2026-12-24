"""Bounded, low-RAM, SSRF-safe Scrapy subprocess fallback for static career pages.

Runs Scrapy in a short-lived child process so Twisted never conflicts with
FastAPI/Playwright and releases all RAM when each crawl ends.
"""

from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urljoin, urlparse

MAX_PAGES = 8
MAX_DEPTH = 1
MAX_SUBPROCESS_BYTES = 2 * 1024 * 1024
DEFAULT_TIMEOUT = 35
USER_AGENT = "Mozilla/5.0 (compatible; JobHubCareerScanner/1.0)"
PAGE_RX = re.compile(r"([?&]page=\d+|/page/\d+|/careers?|/jobs?)(/|$|\?)", re.I)


def is_available() -> bool:
    """Return True when the optional Scrapy package is installed."""
    return importlib.util.find_spec("scrapy") is not None


def _run_subprocess(payload: dict, timeout: int = DEFAULT_TIMEOUT) -> dict:
    """Execute one bounded crawl inside a clean Python subprocess."""
    import threading

    if not is_available():
        return {"available": False, "error": "scrapy not installed"}
    try:
        proc = subprocess.Popen(
            [sys.executable, str(Path(__file__).resolve())],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
    except OSError as exc:
        return {"available": False, "error": str(exc)[:120]}
    assert proc.stdin is not None and proc.stdout is not None and proc.stderr is not None
    try:
        proc.stdin.write(json.dumps(payload).encode("utf-8"))
        proc.stdin.close()
    except OSError:
        pass

    def _read_cap(stream, limit: int, out: list[bytes]) -> None:
        buf = bytearray()
        while len(buf) <= limit:
            chunk = stream.read(min(65536, limit + 1 - len(buf)))
            if not chunk:
                break
            buf.extend(chunk)
        out.append(bytes(buf))

    out_buf: list[bytes] = []
    err_buf: list[bytes] = []
    t_out = threading.Thread(target=_read_cap, args=(proc.stdout, MAX_SUBPROCESS_BYTES, out_buf), daemon=True)
    t_err = threading.Thread(target=_read_cap, args=(proc.stderr, 8192, err_buf), daemon=True)
    t_out.start()
    t_err.start()
    try:
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=5)
        return {"available": True, "error": f"scrapy timed out after {timeout}s"}
    finally:
        t_out.join(timeout=2)
        t_err.join(timeout=2)
        proc.stdout.close()
        proc.stderr.close()
    raw_bytes = out_buf[0] if out_buf else b""
    if len(raw_bytes) > MAX_SUBPROCESS_BYTES:
        return {"available": True, "error": "invalid scrapy output"}
    if rc != 0:
        err = (err_buf[0] if err_buf else raw_bytes).decode("utf-8", "replace").strip().splitlines()
        return {"available": True, "error": (err[-1] if err else f"exit {rc}")[:160]}
    raw = raw_bytes.decode("utf-8", "replace").strip()
    if not raw:
        return {"available": True, "error": "invalid scrapy output"}
    # Parse only the final marker line in case a dependency emitted a warning.
    for line in reversed(raw.splitlines()):
        if line.startswith("SCRAPY_RESULT "):
            try:
                data = json.loads(line.removeprefix("SCRAPY_RESULT "))
                return data if isinstance(data, dict) else {"available": True, "error": "bad json"}
            except json.JSONDecodeError:
                return {"available": True, "error": "malformed json"}
    return {"available": True, "error": "missing result marker"}


def crawl_find(target: str, timeout: int = 30) -> tuple[str, list[str]]:
    """Crawl a company homepage (and robots/sitemap hints) to collect same-host links."""
    res = _run_subprocess({"mode": "find", "url": target, "max_pages": 4, "timeout": timeout}, timeout=timeout + 10)
    if res.get("error"):
        raise RuntimeError(res["error"])
    return str(res.get("markdown") or ""), [str(u) for u in (res.get("links") or []) if u]


def crawl_extract(url: str, timeout: int = DEFAULT_TIMEOUT, max_pages: int = MAX_PAGES) -> tuple[str, list[str], list[dict]]:
    """Crawl static/SSR career pages and return (markdown, links, jsonld_jobs)."""
    res = _run_subprocess(
        {"mode": "extract", "url": url, "max_pages": max(1, min(int(max_pages), 12)), "timeout": timeout},
        timeout=timeout + 10,
    )
    if res.get("error"):
        raise RuntimeError(res["error"])
    return (
        str(res.get("markdown") or ""),
        [str(u) for u in (res.get("links") or []) if u],
        [j for j in (res.get("jobs") or []) if isinstance(j, dict)],
    )


def _extract_jsonld_jobs(html: str, base_url: str) -> list[dict]:
    """Extract Schema.org JobPosting entries from JSON-LD script blocks."""
    jobs: list[dict] = []
    seen: set[str] = set()
    for match in re.finditer(
        r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
        html,
        re.I | re.S,
    ):
        raw = match.group(1).strip()
        if not raw:
            continue
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            continue
        stack = parsed if isinstance(parsed, list) else [parsed]
        while stack:
            item = stack.pop(0)
            if isinstance(item, list):
                stack.extend(item)
                continue
            if not isinstance(item, dict):
                continue
            if "@graph" in item and isinstance(item["@graph"], list):
                stack.extend(item["@graph"])
            kind = item.get("@type")
            types = kind if isinstance(kind, list) else [kind]
            if not any(str(t).lower() == "jobposting" for t in types if t):
                continue
            title = str(item.get("title") or "").strip()
            link = urljoin(base_url, str(item.get("url") or base_url).strip())
            if not title or link in seen:
                continue
            seen.add(link)
            location = ""
            job_loc = item.get("jobLocation")
            if isinstance(job_loc, list) and job_loc:
                job_loc = job_loc[0]
            if isinstance(job_loc, dict):
                addr = job_loc.get("address")
                if isinstance(addr, dict):
                    parts = [addr.get("addressLocality"), addr.get("addressRegion"), addr.get("addressCountry")]
                    location = ", ".join(str(p).strip() for p in parts if p)
                elif isinstance(addr, str):
                    location = addr.strip()
            desc = re.sub(r"<[^>]+>", " ", str(item.get("description") or ""))
            desc = " ".join(desc.split())[:600]
            jobs.append({"title": title, "location": location, "url": link, "description": desc})
    return jobs


def _fetch_pinned(url: str, timeout: int = 20) -> tuple[str, int, bytes, dict]:
    """Fetch a single URL using career_scan's DNS-pinned, proxy-free, capped session."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import career_scan

    for hop in range(career_scan.MAX_DIRECT_REDIRECTS + 1):
        ip = career_scan._resolve_public_ip(url)
        if not ip:
            return url, 0, b"", {}
        with career_scan._DirectSession() as session:
            session.mount(urlparse(url).scheme + "://", career_scan._PinnedAdapter(ip))
            with session.get(
                url,
                headers={"User-Agent": USER_AGENT},
                timeout=timeout,
                allow_redirects=False,
                stream=True,
            ) as response:
                if response.status_code in (301, 302, 303, 307, 308):
                    location = response.headers.get("Location")
                    if not location or hop == career_scan.MAX_DIRECT_REDIRECTS:
                        return url, response.status_code, b"", dict(response.headers)
                    next_url = urljoin(url, location)
                    if not career_scan._http_url(next_url):
                        return url, 0, b"", {}
                    url = next_url
                    continue
                body = bytearray()
                for chunk in response.iter_content(chunk_size=65536):
                    if len(body) + len(chunk) > career_scan.MAX_DIRECT_BYTES:
                        return url, 0, b"", {}
                    body.extend(chunk)
                return url, response.status_code, bytes(body), dict(response.headers)
    return url, 0, b"", {}


def _run_spider(payload: dict) -> dict:
    """Subprocess entrypoint executing Scrapy with pinned SSRF-safe downloads."""
    import scrapy
    from scrapy.crawler import CrawlerProcess
    from scrapy.http import HtmlResponse, TextResponse
    from twisted.internet import threads

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import career_scan

    mode = str(payload.get("mode") or "extract")
    seed_url = str(payload.get("url") or "").strip()
    max_pages = max(1, min(int(payload.get("max_pages") or MAX_PAGES), 12))
    timeout = max(5, min(int(payload.get("timeout") or DEFAULT_TIMEOUT), 60))
    if not career_scan._resolve_public_ip(seed_url):
        return {"available": True, "markdown": "", "links": [], "jobs": []}

    class _PinnedHandler:
        def __init__(self, settings=None, *args, **kwargs):
            pass

        @classmethod
        def from_crawler(cls, crawler):
            return cls(crawler.settings)

        def download_request(self, request, spider=None):
            def _do():
                if not career_scan._on_target_host(seed_url, request.url):
                    return TextResponse(url=request.url, status=403, body=b"", request=request)
                final_url, status, body, headers = _fetch_pinned(request.url, timeout=min(20, timeout))
                if status == 0 or not career_scan._on_target_host(seed_url, final_url):
                    return TextResponse(url=final_url, status=0 if status == 0 else 403, body=b"", request=request)
                ctype = str(headers.get("Content-Type") or headers.get("content-type") or "").lower()
                cls = HtmlResponse if ("html" in ctype or not ctype) else TextResponse
                return cls(url=final_url, status=status, headers=headers, body=body, encoding="utf-8", request=request)

            return threads.deferToThread(_do)

        def close(self):
            return None

    collected_parts: list[str] = []
    collected_links: list[str] = []
    collected_jobs: list[dict] = []
    seen_links: set[str] = set()
    seen_jobs: set[str] = set()

    class _CareerSpider(scrapy.Spider):
        name = "career_fallback"
        start_urls = [seed_url]

        def parse(self, response):
            if not 200 <= response.status < 300:
                return
            html = response.text
            parser = career_scan._CareerHTMLParser(response.url)
            parser.feed(html)
            parser.close()
            text = "".join(parser.parts).strip()
            if text:
                collected_parts.append(text)
            for link in parser.links:
                if link not in seen_links:
                    seen_links.add(link)
                    collected_links.append(link)
            if mode == "extract":
                for job in _extract_jsonld_jobs(html, response.url):
                    if job["url"] not in seen_jobs:
                        seen_jobs.add(job["url"])
                        collected_jobs.append(job)
                # Follow same-host pagination and child career links within the page cap.
                for link in parser.links:
                    if not career_scan._on_target_host(seed_url, link):
                        continue
                    parsed = urlparse(link)
                    if PAGE_RX.search(parsed.path + ("?" + parsed.query if parsed.query else "")):
                        yield scrapy.Request(link, callback=self.parse)
            elif mode == "find":
                parsed_seed = urlparse(seed_url)
                sitemap_url = f"{parsed_seed.scheme}://{parsed_seed.netloc}/sitemap.xml"
                if response.url.rstrip("/") == seed_url.rstrip("/"):
                    yield scrapy.Request(sitemap_url, callback=self._parse_sitemap)

        def _parse_sitemap(self, response):
            if not 200 <= response.status < 300:
                return
            for loc in re.findall(r"<loc>\s*(https?://[^<\s]+)\s*</loc>", response.text, re.I):
                if career_scan._on_target_host(seed_url, loc) and loc not in seen_links:
                    seen_links.add(loc)
                    collected_links.append(loc)

    settings = {
        "LOG_ENABLED": False,
        "ROBOTSTXT_OBEY": True,
        "COOKIES_ENABLED": False,
        "TELNETCONSOLE_ENABLED": False,
        "REDIRECT_ENABLED": False,
        "CONCURRENT_REQUESTS": 2,
        "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
        "DOWNLOAD_DELAY": 0.25,
        "DEPTH_LIMIT": MAX_DEPTH,
        "CLOSESPIDER_PAGECOUNT": max_pages,
        "CLOSESPIDER_TIMEOUT": max(5, timeout - 5),
        "DOWNLOAD_MAXSIZE": career_scan.MAX_DIRECT_BYTES,
        "DOWNLOAD_TIMEOUT": min(20, timeout),
        "USER_AGENT": USER_AGENT,
        "HTTP_PROXY_ENABLED": False,
        "DOWNLOADER_MIDDLEWARES": {
            "scrapy.downloadermiddlewares.httpproxy.HttpProxyMiddleware": None,
            "scrapy.downloadermiddlewares.redirect.RedirectMiddleware": None,
            "scrapy.downloadermiddlewares.redirect.MetaRefreshMiddleware": None,
        },
        "DOWNLOAD_HANDLERS": {
            "http": _PinnedHandler,
            "https": _PinnedHandler,
        },
    }
    process = CrawlerProcess(settings=settings)
    process.crawl(_CareerSpider)
    process.start()
    return {
        "available": True,
        "markdown": "\n\n".join(collected_parts)[:12000],
        "links": collected_links[:300],
        "jobs": collected_jobs[:50],
    }


if __name__ == "__main__":
    try:
        req = json.loads(sys.stdin.read() or "{}")
        result = _run_spider(req)
    except Exception as exc:  # noqa: BLE001 - report cleanly to parent fallback chain
        result = {"available": True, "error": f"{type(exc).__name__}: {str(exc)[:140]}"}
    print("SCRAPY_RESULT " + json.dumps(result), flush=True)
