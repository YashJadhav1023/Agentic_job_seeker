"""Read-only Naukri discovery: search result cards -> each job page -> JSON line per job (with full JD text).

Uses the normal configured browser and stops at the first access or transport failure.
It never clicks Apply.
Usage: naukri_discover.py '<json params>'   params: queries [[keyword, location],...], per_query, max_total, skip_urls, age,
       experience (candidate years), pages (result pages per query, default 2)
Output: one line per job:  JOB {json}
"""
import json, os, random, re, subprocess, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import browser_runtime  # noqa: E402
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", browser_runtime.subprocess_browsers_path(ROOT))
from playwright.sync_api import Error as BrowserError, TimeoutError as BrowserTimeout, sync_playwright  # noqa: E402


def chrome_major() -> str:
    bpath = Path(browser_runtime.subprocess_browsers_path(ROOT))
    exe = next(bpath.glob("chromium-*/chrome-linux*/chrome"), None)
    if exe is None:
        try:
            exe = Path(browser_runtime.installed_executable())
        except Exception:  # noqa: BLE001
            exe = None
    if exe is None:
        return "156"
    try:
        return re.search(r"(\d+)\.", subprocess.run([str(exe), "--version"], capture_output=True, text=True, timeout=10).stdout).group(1)
    except Exception:  # noqa: BLE001
        return "156"


def log(msg):
    print(msg, file=sys.stderr, flush=True)


NAVIGATION_TIMEOUT_MS = 25_000

# A deferred script can stall DOMContentLoaded after the actual listing is readable.
# Keep waiting on empty shells and share a single deadline with the initial response.
_READY = """() => document.readyState === 'complete'
    || performance.getEntriesByType('navigation')[0]?.domContentLoadedEventStart > 0
    || /access denied/i.test(document.title)
    || !!document.querySelector(
        'div.srp-jobtuple-wrapper a.title, article.jobTuple a.title, [class*="dang-inner-html"], [class*="job-desc"]'
    )?.textContent.trim()"""


def _network_failure(exc):
    """Return a safe, low-detail reason for a failed Naukri navigation that should stop this batch."""
    message = f"{type(exc).__name__}: {exc}".casefold()
    if any(token in message for token in ("timeout", "timed out", "err_timed_out")):
        return "navigation timeout"
    if any(token in message for token in ("err_http2", "http/2", "http2", "internal_error")):
        return "HTTP/2 transport failure"
    if any(token in message for token in ("err_connection", "connection reset", "connection refused", "err_ssl")):
        return "connection failure"
    return ""


def _visit(page, url, settle_ms):
    """One navigation only. A timeout or transport failure is not evidence of a 403 or an expired login."""
    try:
        start = time.monotonic()
        response = page.goto(url, wait_until="commit", timeout=NAVIGATION_TIMEOUT_MS)
        if response is not None:
            if response.status == 403:
                return "access denied"
            if response.status == 429:
                wait = str((getattr(response, "headers", None) or {}).get("retry-after") or "").strip()
                return "rate limited" + (f" (retry-after {wait})" if wait.isdigit() else "")
            if response.status >= 500:
                return "service unavailable"
        remaining = NAVIGATION_TIMEOUT_MS - int((time.monotonic() - start) * 1000)
        if remaining <= 0:
            return "navigation timeout"
        page.wait_for_function(_READY, timeout=remaining)
        page.wait_for_timeout(settle_ms)
        return "access denied" if "access denied" in page.title().casefold() else ""
    except (BrowserTimeout, TimeoutError):
        return "navigation timeout"
    except BrowserError as exc:
        # Do not emit browser exception text, request URLs, or signed query parameters.
        return _network_failure(exc) or "navigation failed"
    except Exception as exc:  # noqa: BLE001
        failure = _network_failure(exc)
        if failure:
            return failure
        raise


def _says_jobs(page) -> bool:
    """The results page counts jobs in its title although no listing could be read."""
    try:
        counts = re.findall(r"(\d[\d,]*)\+?\s+[^|]*?(?:jobs?|vacanc)", str(page.title() or ""), re.I)
    except Exception:  # noqa: BLE001
        return False
    return any(int(n.replace(",", "")) > 0 for n in counts)


def _blocked(cards, remaining, reason="access denied"):
    """Hand off only listings already visible in the results. Never request another page."""
    for card in cards[:max(0, remaining)]:
        print("REVIEW " + json.dumps(card), flush=True)
    print(f"BLOCKED naukri {reason}", flush=True)


def with_employer_link(page, card, description):
    """Keep a public ATS Apply link that inner_text() would otherwise discard."""
    if "://" in description:
        return description
    import career_apply_browser
    import naukri_routes
    try:
        link = career_apply_browser._external_route(
            page, card, career_apply_browser._buttons(page), platform="naukri", dry=True)
        candidate = naukri_routes.advertised_ats({**card, "description": f"Apply here: {link}"})
    except Exception:  # A missing or changing control must not discard a visible listing.
        return description
    return f"{description}\nApply here: {candidate}".strip() if candidate else description


def main(params):
    skip = set(params.get("skip_urls", []))
    if not skip:
        try:
            sys.path.insert(0, str(ROOT / "hub"))
            import core
            with core.db() as conn:
                skip = {r[0] for r in conn.execute("SELECT url FROM jobs WHERE source='naukri'")}
        except Exception as e:
            log(f"naukri_discover: note: could not query existing jobs from db: {e}")
    per_query, max_total, age = params.get("per_query", 8), params.get("max_total", 30), params.get("age", 7)
    experience = int(params.get("experience", 0))
    found = 0
    seen_cards, unreadable, pages_read = 0, 0, 0
    inc = re.compile(params["include"], re.I) if params.get("include") else None
    exc = re.compile(params["exclude"], re.I) if params.get("exclude") else None
    sys.path.insert(0, str(ROOT / "hub"))
    import browser_runtime
    import obscura_client
    with sync_playwright() as p:
        import login_helper
        login_helper.keep_session("naukri")
        ctx = obscura_client.sync_obscura_context(p, platform="naukri")
        if not ctx:
            ctx = p.chromium.launch_persistent_context(
                str(ROOT / ".profiles" / "naukri"), headless=not bool(os.environ.get("DISPLAY")), channel="chromium",
                viewport={"width": 1280, "height": 800},
                args=browser_runtime.launch_args("naukri", base=()))
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        for kw, loc in params["queries"]:
            if found >= max_total:
                break
            slug = re.sub(r"[^a-z0-9]+", "-", kw.lower()).strip("-")
            lslug = re.sub(r"[^a-z0-9]+", "-", loc.lower()).strip("-")
            cards, blocked, blocked_reason = [], False, "access denied"
            for pg in range(1, int(params.get("pages", 2)) + 1):  # page 2 only when page 1 had too few new jobs
                if len(cards) >= per_query:
                    break
                suffix = "" if pg == 1 else f"-{pg}"
                url = f"https://www.naukri.com/{slug}-jobs-in-{lslug}{suffix}?jobAge={age}&experience={experience}"
                try:
                    blocked = _visit(page, url, 3500)
                    if blocked:
                        blocked_reason = blocked
                        break
                    listed = page.query_selector_all("div.srp-jobtuple-wrapper, article.jobTuple")[:25]
                    pages_read += 1
                    seen_cards += len(listed)
                    if not listed and _says_jobs(page):
                        unreadable += 1
                    for c in listed:
                        a = c.query_selector("a.title")
                        if not a or len(cards) >= per_query:
                            continue
                        t = a.inner_text().strip()
                        href = (a.get_attribute("href") or "").split("?")[0]
                        if not href or href in skip or any(x["url"] == href for x in cards):
                            continue  # known job: does not use up this query's budget
                        if (inc and not inc.search(t)) or (exc and exc.search(t)):
                            continue  # irrelevant title: do not even open the page
                        comp = c.query_selector("a.comp-name")
                        lo = c.query_selector("span.locWdth, li.location, span.loc")
                        cards.append({"url": href, "title": t, "company": comp.inner_text().strip() if comp else "",
                                      "location": lo.inner_text().strip() if lo else loc})
                except Exception as e:  # noqa: BLE001
                    failure = _network_failure(e)
                    if failure:
                        blocked, blocked_reason = True, failure
                        break
                    log(f"search failed {kw}/{loc} p{pg}: {type(e).__name__}")
                    break
            if blocked:
                log(f"Naukri search stopped: {blocked_reason}")
                _blocked(cards, max_total - found, blocked_reason)
                break
            log(f"{kw} / {loc}: {len(cards)} new cards")
            for index, card in enumerate(cards):
                if found >= max_total:
                    break
                if not card["url"] or card["url"] in skip:
                    continue
                try:
                    page.wait_for_timeout(int(random.uniform(2500, 5000)))
                    blocked = _visit(page, card["url"], 2500)
                    if blocked:
                        log(f"Naukri search stopped: {blocked}")
                        _blocked(cards[index:], max_total - found, blocked)
                        ctx.close()
                        return
                    jd_el = page.query_selector("[class*='dang-inner-html']") or page.query_selector("[class*='job-desc']")
                    jd = jd_el.inner_text().strip() if jd_el else ""
                    site = page.query_selector("a[href^='http']:has-text('website')")
                    btns = " | ".join(b.inner_text().strip().lower() for b in page.query_selector_all("button, a.apply-button")
                                      if "apply" in (b.inner_text() or "").lower())
                    apply_type = ("external" if "company site" in btns else "easy" if "apply" in btns and "login" not in btns
                                  else "login" if "login" in btns else "unknown")
                    if apply_type == "external":
                        jd = with_employer_link(page, card, jd)
                    rec = page.query_selector("[class*='recruiter-name'], [class*='recruiter'] a")
                    card.update({"source": "naukri", "ext_id": card["url"].rsplit("-", 1)[-1], "description": jd,
                                 "company_site": site.get_attribute("href") if site else "", "apply_type": apply_type,
                                 "recruiter": rec.inner_text().strip() if rec else ""})
                    print("JOB " + json.dumps(card), flush=True)
                    found += 1
                except Exception as e:  # noqa: BLE001
                    failure = _network_failure(e)
                    if failure:
                        log(f"Naukri search stopped: {failure}")
                        _blocked(cards[index:], max_total - found, failure)
                        ctx.close()
                        return
                    log(f"detail failed: {type(e).__name__}")
        ctx.close()
    # The caller must be able to tell a quiet day from a page this program can no longer read.
    print("PAGES " + json.dumps({"read": pages_read, "cards": seen_cards, "unreadable": unreadable}), flush=True)
    log(f"done: {found} jobs")


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] != "-":
        payload = json.loads(sys.argv[1])
    else:
        payload = json.loads(sys.stdin.read())
    main(payload)
