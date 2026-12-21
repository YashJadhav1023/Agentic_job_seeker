"""Career-page scan via Jina Reader / Firecrawl / direct open-source."""

import json
import re
import sys
import time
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

SOCIAL_DOMAINS = ("twitter.com", "x.com", "linkedin.com", "facebook.com", "instagram.com", "youtube.com")

CAREER_RX = re.compile(r"/(careers?|jobs?|join-us|work-with-us|openings?|opportunities)(/|$|\?)", re.I)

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
            time.sleep(min(int(r.headers.get("Retry-After", 0) or 0) or 5 * (attempt + 1), 30))
            continue
        r.raise_for_status()
        return r.json()


_post = _default_post


def _is_post_mocked() -> bool:
    return _post is not _default_post


def scanner_provider() -> str:
    if _is_post_mocked():
        return "jina" if keys.get("jina") else "firecrawl"
    if keys.get("jina"):
        return "jina"
    if keys.get("firecrawl"):
        return "firecrawl"
    return "direct"


def api_key() -> str:
    if _is_post_mocked():
        return keys.get("firecrawl") or "mocked"
    return keys.get("jina") or keys.get("firecrawl")


def _fetch_direct(url: str, timeout: int = 25) -> tuple[str, list[str]]:
    ua = "Mozilla/5.0 (compatible; JobHubCareerScanner/1.0)"
    try:
        r = requests.get(url, headers={"User-Agent": ua}, timeout=timeout)
        r.raise_for_status()
    except Exception:
        return "", ""

    html = r.text

    abs_links: list[str] = []
    for m in re.finditer(r'href=["\']?(https?://[^\s"\' >]+)', html, re.I):
        abs_links.append(m.group(1).strip())

    parts: list[str] = []
    in_a = False
    a_href: str | None = None
    a_text_chars: list[str] = []

    i = 0
    n = len(html)
    while i < n:
        if html[i:i+1].lower() == "<a" and i + 1 < n and html[i+1] != "/":
            j = html.find(">", i + 1)
            if j == -1:
                j = n
            tag_body = html[i+1:j].strip()
            href_m = re.search(r'href=["\']([^"\']*)["\']', tag_body, re.I)
            if href_m:
                a_href = href_m.group(1)
                in_a = True
                k = j + 1
                while k < n and html[k] in " \t\n\r":
                    k += 1
                while k < n:
                    close = html[k:k+4].lower()
                    if close == "</a":
                        text = "".join(a_text_chars).strip()
                        href = a_href
                        if href and not href.startswith("http"):
                            href = urljoin(url, href)
                        if text:
                            parts.append(f"[{text}]({href})")
                        else:
                            parts.append(f"({href})")
                        in_a = False
                        a_href = None
                        a_text_chars = []
                        k += 4
                        while k < n and html[k] in " \t\n\r":
                            k += 1
                        continue
                    if html[k] == "<":
                        parts.append("".join(a_text_chars))
                        a_text_chars = []
                        j2 = html.find(">", k + 1)
                        if j2 == -1:
                            j2 = n
                        k = j2 + 1
                        continue
                    a_text_chars.append(html[k])
                    k += 1
                if in_a:
                    text = "".join(a_text_chars).strip()
                    if text:
                        parts.append(f"[{text}]({a_href})" if a_href else text)
                    in_a = False
                    a_href = None
                    a_text_chars = []
            else:
                j = html.find(">", i + 1)
                if j == -1:
                    j = n
                i = j + 1
                continue
        else:
            if in_a:
                if html[i] not in " \t\n\r":
                    a_text_chars.append(html[i])
            else:
                parts.append(html[i])
            i += 1

    markdown = "".join(parts)

    seen_links: set[str] = set()
    links: list[str] = []
    for u in abs_links:
        if u not in seen_links:
            seen_links.add(u)
            links.append(u)

    return markdown, links


def find_career_url(domain: str) -> str:
    prov = scanner_provider()

    if prov == "firecrawl":
        data = _post("/map", {"url": f"https://{domain}", "search": "careers jobs openings", "limit": 15})
        urls = [(item.get("url") if isinstance(item, dict) else item) for item in (data.get("links") or [])]
        urls = [u for u in urls if u and CAREER_RX.search(u)]
        return min(urls, key=len) if urls else ""

    if prov == "jina":
        target = f"https://{domain}" if not domain.startswith("http") else domain
        try:
            data = _get(target, json_format=True)
        except Exception:
            return ""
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
        exclude_domains = ("twitter.com", "x.com", "linkedin.com", "facebook.com", "instagram.com", "youtube.com")
        clean_domain = domain.lower().replace("https://", "").replace("http://", "").split("/")[0]
        urls = []
        for u in set(found_urls):
            if not u or not CAREER_RX.search(u):
                continue
            u_domain = urlparse(u).netloc.lower()
            if any(ex in u_domain for ex in exclude_domains) and clean_domain not in u_domain:
                continue
            urls.append(u)
        return min(urls, key=len) if urls else ""

    # direct
    target = f"https://{domain}" if not domain.startswith("http") else domain
    markdown, links = _fetch_direct(target)

    probed: list[str] = []
    for u in links:
        if CAREER_RX.search(u):
            probed.append(u)

    for m in re.finditer(r'\[[^\]]*\]\((/(careers|jobs|join-us|work-with-us|openings?|opportunities)([/\s]|$))', markdown, re.I):
        rel = m.group(1)
        full = urljoin(target, rel)
        if CAREER_RX.search(full):
            probed.append(full)

    if not probed:
        for probe in ("/careers", "/jobs", "/openings", "/work-with-us"):
            p = target.rstrip("/") + probe
            probed.append(p)

    clean_domain = domain.lower().replace("https://", "").replace("http://", "").split("/")[0]
    urls = []
    for u in set(probed):
        if not CAREER_RX.search(u):
            continue
        u_domain = urlparse(u).netloc.lower()
        if any(ex in u_domain for ex in SOCIAL_DOMAINS) and clean_domain not in u_domain:
            continue
        urls.append(u)

    return min(urls, key=len) if urls else ""


def extract_jobs(url: str) -> list:
    prov = scanner_provider()

    if prov == "firecrawl":
        data = _post("/scrape", {"url": url, "onlyMainContent": True, "timeout": 60000, "formats": [
            {"type": "json", "schema": SCHEMA,
             "prompt": "List every open job on this page with its title, location, absolute link and a short description."}]})
        return (((data.get("data") or {}).get("json")) or {}).get("jobs") or []

    if prov == "jina":
        try:
            markdown = _get(url, json_format=False)
        except Exception:
            return []
        if not markdown or len(markdown) < 50:
            return []
        prompt = (
            "Extract every open job position listed on this careers page into a JSON object.\n"
            'Return this exact JSON shape: {"jobs": [{"title": "...", "location": "...", "url": "...", "description": "..."}]}\n'
            "Include all job titles and their links. If location or description is missing, use empty string.\n\n"
            f"DATA:\n{markdown[:12000]}"
        )
        try:
            res = llm.chat_json(prompt)
            if isinstance(res, dict) and "jobs" in res and isinstance(res["jobs"], list):
                return res["jobs"]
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

    # direct
    try:
        markdown, links = _fetch_direct(url)
    except Exception:
        return []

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
            return res["jobs"]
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


def scan_company(profile: dict, company: str, per_company: int = 10) -> int:
    domain = company if "." in company else contacts.resolve_domain(company)
    if not domain:
        return 0
    page = find_career_url(domain)
    if not page:
        return 0
    saved = 0
    for j in extract_jobs(page):
        title = (j.get("title") or "").strip()
        if not title or not autopilot.title_ok(profile, title):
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


def default_companies(limit: int) -> list:
    with core.db() as c:
        rows = c.execute(
            "SELECT DISTINCT domain FROM hr_contacts WHERE domain NOT IN (SELECT company_site FROM jobs WHERE source='career') "
            "AND domain NOT LIKE '%gmail.%' AND domain NOT LIKE '%yahoo.%' AND domain NOT LIKE '%outlook.%' "
            "AND domain NOT LIKE '%hotmail.%' LIMIT ?", (limit,)).fetchall()
    return [r[0] for r in rows if r[0]]


def run(opts: dict) -> dict:
    prov = scanner_provider()
    if prov == "firecrawl":
        if not keys.get("firecrawl") and not _is_post_mocked():
            return {"error": "JOBHUB_FIRECRAWL_API_KEY is not set"}
        if keys.failed("firecrawl"):
            return {"error": keys.failed("firecrawl")}
    else:
        if prov == "jina" and not api_key():
            return {"error": "JOBHUB_JINA_API_KEY is not set"}
    p = core.load_profile()
    limit = int(opts.get("limit", 10))
    companies = opts.get("companies") or default_companies(limit)
    out = {"scanned": 0, "saved": 0, "failed": 0}
    for name in companies[:limit]:
        try:
            n = scan_company(p, name)
            out["scanned"] += 1
            out["saved"] += n
            print(f"[career] {name}: {n} new jobs", flush=True)
        except (ScannerUnavailable, FirecrawlUnavailable) as e:
            print(f"[career] stopped: {keys.redact(e)}", flush=True)
            out["stopped"] = keys.redact(e)
            break
        except Exception as e:
            out["failed"] += 1
            print(f"[career] {name}: failed ({keys.redact(e)[:100]})", flush=True)
    return out


if __name__ == "__main__":
    print("SUMMARY " + json.dumps(run(json.loads(sys.argv[1]) if len(sys.argv) > 1 else {}), indent=2), flush=True)