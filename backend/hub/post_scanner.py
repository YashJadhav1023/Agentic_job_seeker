"""Scan LinkedIn for recent HIRING posts that fit the profile and publish an HR email or an application link.

Runs headless on the saved LinkedIn session. For each run:
  1. collect posts from LinkedIn content search (queries built from search.keywords x search.locations, rotated so
     successive runs cover every combination) and, if post_scan.include_feed is true, from the home feed;
  2. drop posts already seen in earlier runs (posts_seen table);
  3. analyse the rest with post_analyzer: regex gate -> LLM (kiro / ollama / openai, batched) -> profile hard rules,
     or profile rules alone when no LLM is configured;
  4. store published HR emails in hr_contacts (kind='post'; 'high' confidence when the post asks for CVs by email)
     and apply links in data/post_leads.jsonl, and send a Telegram alert per match if configured.
Only explicit auto-apply runs may request outreach, scoped to the matched posts.
"""
import asyncio, hashlib, html, json, os, re, sys, urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import requests  # noqa: E402

import contacts  # noqa: E402
import core  # noqa: E402
import notify  # noqa: E402
import post_analyzer  # noqa: E402

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/156.0.0.0 Safari/537.36")
ASKS_EMAIL = re.compile(
    r"(share|send|mail|email|drop|forward|reach\s*out|write\s*to)\w*\s+(your\s+|us\s+|the\s+)?(updated\s+)?(cv|resume|profile)s?|"
    r"(cv|resume|profile)s?\s+(to|at|on)\b|"
    r"email\s+(their\s+)?(cv|resume|profile)s?|"
    r"(write|reach\s*out)\s+to\s+us\s+at\b|"
    r"interested\s+candidates?\s+(can\s+)?(share|send|email|mail|drop|reach|write)|"
    r"drop\s+(your\s+)?profiles?\s+to\b|(?:e-?mail|contact|reach)\s+(?:me|us)\s+(?:at|on)\b",
    re.I,
)
EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
SKIP_LINK = re.compile(r"linkedin\.com/(in|company|feed/hashtag|search|school|showcase|groups)|lnkd\.in/?$|^mailto:", re.I)
# hosts that are never a job application page (chat invites, social media, link shorteners we could not open)
NOT_JOB_HOST = re.compile(r"(^|\.)(whatsapp\.com|wa\.me|t\.me|telegram\.(me|org)|instagram\.com|facebook\.com|youtube\.com|"
                          r"youtu\.be|twitter\.com|x\.com|lnkd\.in|linkedin\.com|bit\.ly|tinyurl\.com)$", re.I)
NOT_A_DOMAIN = re.compile(r"^(b|m)\.?(tech|e|sc|com|ca|ba)$|^(mca|bca|mba)$", re.I)  # "B.Tech" in a post became a link
AGGREGATOR_HOSTS = (
    "jobicy.com", "remotive.com", "remoteok.com", "himalayas.app", "weworkremotely.com",
    "flexjobs.com", "tealhq.com", "career.io", "simplyhired.com", "jooble.org", "talent.com",
)


def _is_aggregator(url: str) -> bool:
    host = (urllib.parse.urlparse(url or "").hostname or "").lower()
    return any(host == d or host.endswith("." + d) for d in AGGREGATOR_HOSTS)


def _unwrap_aggregator_link(url: str, http=None) -> str:
    """Resolve one unique outbound employer/ATS apply link from a job aggregator page (no bypass on 403/429)."""
    import career_resolve
    from bs4 import BeautifulSoup
    try:
        r = (http or requests.get)(url, headers={"User-Agent": "Mozilla/5.0 Chrome/130"}, timeout=10, allow_redirects=True)
    except Exception:  # noqa: BLE001
        return ""
    if getattr(r, "status_code", 0) != 200:
        return ""
    final_url = str(getattr(r, "url", "") or url)
    if final_url and not _is_aggregator(final_url) and career_resolve.names_one_posting(final_url):
        return clean_link(final_url, http=http)
    soup = BeautifulSoup(getattr(r, "text", "") or "", "html.parser")
    ats_links, apply_links = {}, {}
    for a in soup.select("a[href]"):
        raw = urllib.parse.urljoin(final_url, a.get("href", "").strip())
        if not raw.startswith("https://") or _is_aggregator(raw):
            continue
        cleaned = clean_link(raw, http=http)
        if not cleaned:
            continue
        host = (urllib.parse.urlparse(cleaned).hostname or "").lower()
        text = " ".join((a.get_text(" ") or "").split())
        if career_resolve.ATS_HOST_RX.search(host) and career_resolve.names_one_posting(cleaned):
            ats_links[cleaned] = cleaned
        elif re.search(r"\bapply\b", text, re.I) and career_resolve.names_one_posting(cleaned):
            apply_links[cleaned] = cleaned
    if len(ats_links) == 1:
        return next(iter(ats_links.values()))
    if not ats_links and len(apply_links) == 1:
        return next(iter(apply_links.values()))
    return ""


def clean_link(url: str, http=None) -> str:
    """Real target of a link in a post: unwrap linkedin.com/safety/go/?url=..., open lnkd.in short links, and return ""
    for links that cannot be an application page (WhatsApp channel, LinkedIn group, "http://B.Tech", ...)."""
    from urllib.parse import parse_qs, urlparse
    for _ in range(5):
        url = html.unescape(url or "").strip()
        try:
            u = urlparse(url)
            if u.scheme != "https" or u.username is not None or u.password is not None or u.port not in (None, 443):
                return ""
        except ValueError:
            return ""
        host = (u.hostname or "").lower()
        if (host == "linkedin.com" or host.endswith(".linkedin.com")) and u.path.startswith("/safety/go"):
            url = (parse_qs(u.query).get("url") or [""])[0]
            continue
        if host == "lnkd.in" and len(u.path) > 2:
            try:
                from bs4 import BeautifulSoup
                r = (http or requests.get)(url, headers={"User-Agent": "Mozilla/5.0 Chrome/130"}, timeout=10, allow_redirects=False)
                redirect = (getattr(r, "headers", {}) or {}).get("Location")
                if redirect:
                    url = urllib.parse.urljoin(url, redirect)
                else:
                    anchors = BeautifulSoup(r.text or "", "html.parser").select("a.artdeco-button[href]")
                    links = {a["href"] for a in anchors}
                    url = links.pop() if len(links) == 1 else ""
            except Exception:  # noqa: BLE001 - shortener unreachable: drop the link
                return ""
            continue
        break
    else:
        return ""
    from selected_apply import _web_url
    if not _web_url(url):
        return ""
    if host in ("linkedin.com", "www.linkedin.com") and re.fullmatch(r"/jobs/view/\d+/?", u.path):
        return _web_url(url)
    if NOT_A_DOMAIN.match(host) or NOT_JOB_HOST.search(host):
        return ""
    return url


def _post_mail(text, links, owner, asks):
    emails = set(contacts.extract_emails(text))
    for link in links:
        if not link.lower().startswith("mailto:"):
            continue
        path = urllib.parse.unquote(link[7:].split("?", 1)[0])
        for raw in re.split("[,;]", path):
            addr = raw.strip().lower()
            if contacts.EMAIL_RE.fullmatch(addr) and not contacts.is_junk_email(addr):
                emails.add(addr)
    return sorted(e for e in emails if e != owner and (asks or not contacts.is_personal(e)))


def _post_target(links):
    """Choose an individual posting, never the first of several different job destinations."""
    import career_resolve
    from posting_identity import canonical_posting_url
    choices = {}
    for raw in links:
        target = clean_link(raw)
        if not target or not career_resolve.names_one_posting(target):
            continue
        parsed = urllib.parse.urlsplit(target)
        if re.search(r"/(?:register|login|subscribe|about|contact|privacy|terms|job-categories)(?:/|$)", parsed.path, re.I):
            continue
        choices.setdefault(canonical_posting_url(target), target)
    return list(choices.values())
PERSONAL = ("gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "rediffmail.com", "icloud.com", "proton.me")
DEFAULTS = {"max_queries": 12, "scrolls": 30, "max_posts_per_query": 80, "include_feed": False, "feed_scrolls": 12,
            "date_posted": "past-week",
            "extra_queries": [], "companies": ["all"], "alert_telegram": True}


def scan_cfg(p: dict) -> dict:
    c = dict(DEFAULTS)
    c.update(p.get("post_scan") or {})
    return c


def relevant(text: str, p: dict) -> tuple:
    """Rules-only verdict (no LLM): hiring gate + profile title / years / location rules."""
    ok, why = post_analyzer.gate(text)
    if not ok:
        return False, why
    ok, why = post_analyzer.rules_verdict(p, text)
    if not ok:
        return False, why
    if not post_analyzer.location_ok(p, text):
        return False, "location outside search.locations"
    return True, "ok"


def min_years(text: str):
    return post_analyzer.min_years(text)


def city_of(text: str, p: dict) -> str:
    for loc in p["search"].get("locations") or []:
        if re.search(r"(?<![\w])" + re.escape(str(loc)) + r"(?![\w])", text, re.I):
            return str(loc)
    return ""


def company_of(text: str, author: str, dom: str) -> str:
    for line in text.splitlines()[:6]:
        m = re.search(r"(?:at|company|organization|client|hiring for)\s*[:\-|]\s*([A-Za-z0-9&., ]{3,40})", line, re.I)
        if m:
            c = m.group(1).strip()
            if not re.search(r"\b(we|our|the|urgent|immediate)\b", c, re.I):
                return c
    if dom and dom not in PERSONAL:
        return dom.split(".")[0].title()
    return author or "Hiring Company"


def role_of(text: str, p: dict) -> str:
    for line in text.splitlines():
        m = re.search(r"(?:role|position|designation|hiring(?: for)?)\s*[:\-|]\s*(.{4,60})", line, re.I)
        if m:
            r = re.split(r"\s\d|[.|,;!]|\s-\s", m.group(1))[0]
            return re.sub(r"[^\w /&()+-]", "", r).strip()[:60]
    for kw in p["search"].get("keywords") or []:
        if re.search(re.escape(kw), text, re.I):
            return kw
    return (p["search"].get("keywords") or ["Open role"])[0]


def fingerprint(text: str) -> str:
    return hashlib.sha1(re.sub(r"\W+", " ", text[:400].lower()).strip().encode()).hexdigest()


def already_seen(fp: str) -> bool:
    with core.db() as c:
        return c.execute("SELECT 1 FROM posts_seen WHERE fp=?", (fp,)).fetchone() is not None


def mark_seen(fp: str, verdict: str) -> None:
    with core.db() as c:
        c.execute("INSERT OR IGNORE INTO posts_seen(fp,at,verdict) VALUES(?,?,?)", (fp, core.now_iso(), verdict[:200]))


EXTRACT_JS = r"""() => [...document.querySelectorAll('h2')].filter(h => h.innerText.trim() === 'Feed post').map(h => {
  // A short post must never inherit another recruiter's email or application link.
  const single = node => [...node.querySelectorAll('h2')].filter(t => t.innerText.trim() === 'Feed post').length === 1;
  const card = h.closest('article, [data-urn^="urn:li:activity"], .feed-shared-update-v2, li');
  let c = card && single(card) ? card : h.parentElement;
  if (!c || !single(c)) return null;
  while (c !== card && c.innerText.length < 200 && c.parentElement &&
         c.parentElement !== document.body && single(c.parentElement)) c = c.parentElement;
  const links = [...c.querySelectorAll('a[href]')].map(a => a.href);
  const author = (c.innerText.split('\n').map(s => s.trim()).filter(Boolean)[1] || '').slice(0, 80);
  return {text: c.innerText.slice(0, 4000), links: [...new Set(links)], author};
}).filter(Boolean)"""
EXPAND_JS = """() => { for (const b of document.querySelectorAll('button, span[role=button]'))
    if (/^(…\\s*)?(see )?more$/i.test(b.innerText.trim())) b.click(); }"""


COUNT_JS = "() => [...document.querySelectorAll('h2')].filter(h => h.innerText.trim() === 'Feed post').length"
# LinkedIn renders results inside an inner scroller and loads 3-4 more posts each time the LAST post is scrolled into
# view; wheel events over the window stop working after the first batch (that is why a scan used to see 2-12 posts).
SCROLL_JS = """() => { const hs = [...document.querySelectorAll('h2')].filter(h => h.innerText.trim() === 'Feed post');
  if (hs.length) hs[hs.length - 1].scrollIntoView({block: 'end'}); window.scrollBy(0, 3000); }"""


async def _collect(page, url: str, scrolls: int, label: str, max_posts: int = 80) -> list:
    await page.goto(url, wait_until="domcontentloaded", timeout=60000)
    await page.wait_for_timeout(7000)
    import session_check
    state = session_check.classify("linkedin", {"url": page.url})[0]  # the path only: a search for "login" is no sign-in page
    if state == "challenge":
        raise PermissionError("LinkedIn wants to check that it is you - open its sign-in from the app and finish the check")
    if state == "expired":
        session_check.doubt("linkedin")
        raise PermissionError("LinkedIn session expired - run login_platform('linkedin')")
    last, stale = 0, 0
    for _ in range(max(1, scrolls)):
        n = await page.evaluate(COUNT_JS)
        if n >= max_posts:
            break
        stale = stale + 1 if n == last else 0
        if stale >= 4:  # nothing new after four more scrolls: the results are exhausted
            break
        last = n
        await page.evaluate(SCROLL_JS)
        await page.keyboard.press("End")
        await page.wait_for_timeout(1800)
    await page.evaluate(EXPAND_JS)
    await page.wait_for_timeout(1200)
    posts = (await page.evaluate(EXTRACT_JS))[:max_posts]
    for x in posts:
        x["source"] = label
    return posts


async def scan(queries, sc: dict | None = None):
    SCAN_STATS.update(queries=0, posts=0, new=0)
    import browser_runtime
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", browser_runtime.subprocess_browsers_path(core.ROOT))
    from playwright.async_api import async_playwright

    p = core.load_profile()
    sc = sc or scan_cfg(p)
    raw, seen_now = [], set()
    import login_helper
    import obscura_client
    login_helper.keep_session("linkedin", core.ROOT / ".profiles" / "linkedin")
    async with async_playwright() as pw:
        ctx = await obscura_client.async_obscura_context(pw, platform="linkedin", user_agent=UA, viewport={"width": 1366, "height": 900})
        if not ctx:
            ctx = await pw.chromium.launch_persistent_context(
                str(core.ROOT / ".profiles" / "linkedin"), headless=True, channel="chromium", user_agent=UA,
                viewport={"width": 1366, "height": 900})
        page = ctx.pages[0] if ctx.pages else await ctx.new_page()
        ctx.on("page", lambda x: asyncio.ensure_future(x.close()) if x is not page else None)
        targets = [("feed", "https://www.linkedin.com/feed/", sc["feed_scrolls"])] if sc["include_feed"] else []
        targets += [(q, "https://www.linkedin.com/search/results/content/?keywords=" + urllib.parse.quote(q)
                     + f"&datePosted=%22{sc['date_posted']}%22&sortBy=%22date_posted%22", sc["scrolls"]) for q in queries]
        for label, url, scrolls in targets:
            try:
                posts = await _collect(page, url, scrolls, label, int(sc.get("max_posts_per_query", 80)))
            except PermissionError as e:
                print(str(e), flush=True)
                break
            except Exception as e:  # noqa: BLE001
                print(f"[{label}] error: {str(e)[:120]}", flush=True)
                continue
            new = 0
            for post in posts:
                fp = fingerprint(post["text"])
                if fp in seen_now or already_seen(fp):
                    continue
                seen_now.add(fp)
                post["fp"] = fp
                raw.append(post)
                new += 1
            if posts:
                import session_check
                session_check.record_use("linkedin")  # posts are shown only to a signed-in member
            SCAN_STATS["queries"] += 1
            SCAN_STATS["posts"] += len(posts)
            SCAN_STATS["new"] += new
            print(f"[{label}] {len(posts)} posts, {new} not seen before", flush=True)
        await ctx.close()
    return process(p, raw, sc)


LAST_LEADS: list = []  # leads found by the latest process() call (read by auto_apply)
SCAN_STATS = {"queries": 0, "posts": 0, "new": 0}  # filled by scan(), read by build_post_details


def process(p: dict, posts: list, sc: dict) -> dict:
    """Analyse collected posts and store contacts / leads. Separate from the browser part so it is testable."""
    lead_file = core.ROOT / "data" / "post_leads.jsonl"
    lead_file.parent.mkdir(parents=True, exist_ok=True)
    verdicts = post_analyzer.analyze(p, [x["text"] for x in posts], log=lambda m: print(m, flush=True))
    kept = stored = alerts = 0
    leads = []
    LAST_LEADS.clear()
    me = p["applicant"]["email"].lower()
    for post, v in zip(posts, verdicts):
        fp = post.get("fp") or fingerprint(post["text"])
        if not v["match"]:
            mark_seen(fp, "skip " + v["reason"])
            continue
        kept += 1
        role = v.get("role") or role_of(post["text"], p)
        clean_text = contacts.deobfuscate(post["text"])
        asks = bool(ASKS_EMAIL.search(clean_text)) or bool(v.get("asks_email"))
        mails = _post_mail(clean_text, post.get("links", []), me, asks)
        print(f"  ✔ match [{role}] via {v['via']} by {post.get('author', '')}: {v['reason'][:100]}", flush=True)
        src = f"linkedin post by {post.get('author', '')} ({post.get('source', '')})"
        for m in sorted(mails):
            dom = m.split("@")[1]
            name = post.get("author", "").strip()
            company = v.get("company") or company_of(post["text"], name, dom)
            ver = contacts.verify_email(m)
            with core.db() as c:
                cur = c.execute(
                    "INSERT OR IGNORE INTO hr_contacts(email,name,role,company,domain,city,confidence,note,kind,found_at)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (m, name, role, company, dom, v.get("location") or city_of(post["text"], p),
                     "high" if (asks or ver in ("valid", "catch_all")) else "medium",
                     "public hiring post: " + src[:200], "post", core.now_iso()))
                if not cur.rowcount and asks:
                    contacts.record_publication(c, m, company, "post", "public hiring post: " + src[:200])
            if cur.rowcount:
                stored += 1
                print(f"  ✉️  {m}  [{role}]  asks_for_resume={asks}", flush=True)
        ext = [l for l in post.get("links", []) if l.startswith("https://") and not SKIP_LINK.search(l)
               and not re.fullmatch(r"https://(?:www\.)?linkedin\.com/?(?:\?.*)?", l, re.I)]
        if ext or mails:
            lead = {"role": role, "company": v.get("company", ""), "location": v.get("location", ""), "author": post.get("author", ""),
                    "links": ext[:5], "emails": sorted(mails), "query": post.get("source", ""), "via": v["via"],
                    "reason": v["reason"], "found_at": core.now_iso(), "excerpt": post["text"][:400]}
            leads.append(lead)
            LAST_LEADS.append(lead)
            with open(lead_file, "a") as f:
                f.write(json.dumps(lead, ensure_ascii=False) + "\n")
        mark_seen(fp, "match " + v["reason"])
        if sc.get("alert_telegram", True) and notify.post_alert(p, {**v, "role": role}, post.get("author", ""),
                                                                 post["text"], sorted(mails), ext):
            alerts += 1
    summary = {"analysed": len(posts), "matched": kept, "new_hr_emails": stored, "leads": len(leads), "alerts_sent": alerts,
               "by": sorted({v["via"] for v in verdicts}) if verdicts else []}
    print("DONE: " + json.dumps(summary), flush=True)
    return summary


def default_queries(p: dict) -> list:
    """Every keyword x location (+ a generic 'hiring <keyword>' query), plus post_scan.extra_queries."""
    s, sc = p["search"], scan_cfg(p)
    kws = [k for k in s.get("keywords") or [] if k]
    locs = [l for l in s.get("locations") or [] if l and str(l).lower() != "all"]
    qs = [f"hiring {k} {l}" for k in kws for l in locs] + [f"hiring {k}" for k in kws]
    return list(dict.fromkeys(list(sc.get("extra_queries") or []) + qs))


def queries_for_run(p: dict, sc: dict | None = None) -> list:
    return core.rotate("post_queries", default_queries(p), int((sc or scan_cfg(p))["max_queries"]))


def auto_apply(p: dict, leads: list, dry: bool, log=print) -> dict:
    """Act on what the scan found: email the HR addresses the posts published, and apply through their company links."""
    import autopilot
    import server  # lazy: server imports the other hub modules
    out = {"dry_run": dry, "destinations": []}
    ids = []
    for lead in leads:
        links = _post_target(lead.get("links", []))
        dest = {"links": links}
        out["destinations"].append(dest)
        if len(links) != 1:
            if links:
                dest["reason"] = "Multiple different job links. Choose the exact posting."
            elif lead.get("links"):
                dest["reason"] = "No direct job link found. A directory or social link cannot identify this job."
            continue
        link = links[0]
        if _is_aggregator(link):
            resolved = _unwrap_aggregator_link(link)
            if not resolved:
                dest["reason"] = "Aggregator listing did not expose a direct employer application page."
                continue
            link = resolved
            dest["resolved"] = True
        autopilot.save_job({"source": "post", "ext_id": "", "url": link, "title": lead.get("role") or "Hiring post",
                            "company": lead.get("company", ""), "location": lead.get("location", ""),
                            "posted": lead.get("found_at", ""), "description": lead.get("excerpt", ""), "apply_type": "external"})
        with core.db() as c:
            c.execute("BEGIN IMMEDIATE")
            row = c.execute("SELECT id, status, title, company FROM jobs WHERE url=?", (link,)).fetchone()
            if row and ((row["title"] or "").casefold() != (lead.get("role") or "Hiring post").casefold()
                        or (row["company"] or "").casefold() != (lead.get("company") or "").casefold()):
                dest["reason"] = "This link belongs to a different saved role. Check the posting."
                continue
            if row and row["status"] in ("new", "no_contact"):
                c.execute("UPDATE jobs SET status='scored', score=MAX(COALESCE(score,0),70), reason='matched a hiring post' WHERE id=?",
                          (row["id"],))
        if not row or row["status"] not in ("new", "scored", "no_contact"):
            dest["reason"] = "Duplicate or already handled job. Check its existing application."
        elif row["id"] in ids:
            dest["reason"] = "Duplicate link in this scan."
        elif len(ids) >= 10:
            dest["reason"] = "The post application limit for this scan was reached."
        else:
            dest["job_id"] = row["id"]
            ids.append(row["id"])
    if ids:
        out["jobs"] = server.apply_to_jobs({"job_ids": ids[:10], "dry_run": dry}, by_owner=False)
        log(f"[auto-apply] {len(ids)} post links -> {out['jobs'].get('run_id') or out['jobs'].get('error')}")
    recipients = list(dict.fromkeys(e.lower() for lead in leads for e in lead.get("emails", []) if EMAIL.fullmatch(e)))
    if recipients:
        out["emails"] = server.send_hr_emails({"dry_run": dry, "limit": 10, "post_recipients": recipients[:100]})
        log(f"[auto-apply] HR emails sent: {out['emails'].get('emails_sent', 0)}")
    return out


def build_post_details(summary: dict, leads: list, apply: dict | None, stats: dict | None = None) -> dict:
    """Plain-English notes and per-lead findings for the app's run breakdown."""
    stats = stats or SCAN_STATS
    jobs_res = apply.get("jobs") if isinstance(apply, dict) else None
    emails_res = apply.get("emails") if isinstance(apply, dict) else None
    destinations = (apply or {}).get("destinations")
    run_ids = (jobs_res or {}).get("job_run_ids") or {}
    refused = {s.get("job_id"): s.get("reason") for s in (jobs_res or {}).get("skipped", [])}
    sent = {r["to"].lower() for r in (emails_res or {}).get("results", []) if r.get("to") and r.get("result") == "sent"}
    jobs_ok = isinstance(jobs_res, dict) and not jobs_res.get("error")
    emails_ok = isinstance(emails_res, dict) and not emails_res.get("error")
    link_slot = 0
    findings = []
    for index, lead in enumerate(leads[:30]):
        dest = destinations[index] if destinations is not None and index < len(destinations) else {}
        links = [u for u in dest.get("links", lead.get("links") or []) if isinstance(u, str) and u.startswith("https://")]
        emails = [e for e in (lead.get("emails") or []) if isinstance(e, str)]
        channel = "both" if links and emails else "email" if emails else "link" if links else "none"
        link_queued = False
        if channel in ("link", "both"):
            link_queued = jobs_ok and link_slot < 10
            link_slot += 1
        extra = {}
        if destinations is not None:
            jid = dest.get("job_id")
            rid = run_ids.get(str(jid)) if jid else None
            reason = dest.get("reason") or refused.get(jid)
            emailed = any(e.lower() in sent for e in emails)
            if emails:
                extra["email_status"] = "sent" if emailed else "preview" if apply.get("dry_run") else "not_sent"
            if rid:
                extra.update(job_id=jid, application_run_id=rid)
                status = "dry_run" if apply.get("dry_run") else "queued"
            elif emailed:
                status = "emailed"
            elif apply.get("dry_run") and not reason and not (jobs_res or {}).get("error") and not (emails_res or {}).get("error"):
                status = "dry_run"
            else:
                status = "needs_review" if links or emails else "no_link"
                if jid:
                    reason = reason or (jobs_res or {}).get("error")
                if emails:
                    reason = reason or (emails_res or {}).get("error") or "No confirmed email send. Check recipient eligibility."
            if reason:
                extra["apply_reason"] = str(reason)[:280]
        elif apply is None:
            status = "not_requested"
        elif channel == "none":
            status = "no_link"
        elif apply.get("dry_run", True):
            status = "dry_run"
        elif channel == "email":
            status = "email_queued" if emails_ok else "needs_review"
        elif channel == "link":
            status = "queued" if link_queued else "needs_review"
        else:
            status = "queued" if (link_queued or emails_ok) else "needs_review"
        findings.append({**extra, "role": lead.get("role", ""), "company": lead.get("company", ""), "author": lead.get("author", ""),
                         "location": lead.get("location", ""), "emails": emails[:5],
                         "links": [core.redact_url(u) for u in links[:3]], "apply_channel": channel, "apply_status": status})
    return {"phase_notes": core.posts_phase_notes(stats["queries"], stats["posts"], stats["new"], summary, apply),
            "post_findings": findings}


if __name__ == "__main__":
    prof = core.load_profile()
    opts = json.loads(os.environ.get("JOBHUB_POST_OPTS") or "{}")
    cfg = scan_cfg(prof)
    for src, dst in (("max_posts", "max_posts_per_query"), ("scrolls", "scrolls"), ("max_queries", "max_queries")):
        if opts.get(src):
            cfg[dst] = int(opts[src])
    qs = json.loads(os.environ["JOBHUB_POST_QUERIES"]) if os.getenv("JOBHUB_POST_QUERIES") else queries_for_run(prof, cfg)
    summary = asyncio.run(scan(qs, cfg))
    applied = None
    if opts.get("auto_apply"):
        applied = auto_apply(prof, list(LAST_LEADS), bool(opts.get("dry_run", True)))
        # The detail view stores only redacted links. Keep resolved URLs and email bodies out of logs.
        dest_reasons: dict[str, int] = {}
        for d in applied.get("destinations") or []:
            r = str((d or {}).get("reason") or "").strip()
            if r:
                dest_reasons[r] = dest_reasons.get(r, 0) + 1
        summary_log = {k: ({key: v[key] for key in ("run_id", "error", "emails_sent") if key in v}
                           if isinstance(v, dict) else v)
                       for k, v in applied.items() if k != "destinations"}
        if dest_reasons:
            summary_log["destination_reasons"] = dest_reasons
        print("AUTO-APPLY " + json.dumps(summary_log, default=str), flush=True)
    core.save_run_summary({"details": build_post_details(summary, list(LAST_LEADS), applied)}, kind="posts")
