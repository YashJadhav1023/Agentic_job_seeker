"""The form of an applicant system that stands inside the employer's own posting: a frame, or a script that draws it.

Two questions are answered here. Does this frame belong to the chosen job (destination)? Is a form announced on the page that
has not drawn yet (announced)? A frame is accepted only when four things hold: the page is the posting itself on the employer's
own domain, the frame belongs to a known applicant system, something ties it to this job, and nothing names another one."""
from __future__ import annotations

import re
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit

# Systems that are mostly met inside an employer's page and are in no other list of this project: name, host, and where the
# address holds the employer (co) and the number of the job (no). Those of ats.detect are known as well.
_UID = r"[a-z0-9]{2,5}\.[a-z0-9]{2,5}"
_MORE = [
    ("comeet", r"www\.comeet\.com?", rf"/jobs/(?:(?P<name>[^/]+)/)?(?P<co>{_UID})/(?P<no>{_UID})/apply"),
    ("paylocity", r"recruiting\.paylocity\.com", r"/recruiting/jobs/(?:apply|details)/(?P<no>\d+)"),
    ("hibob", r"[a-z0-9-]+\.careers\.hibob\.com", r"/jobs/(?P<no>[0-9a-f-]{36})"),
    ("jobscore", r"careers\.jobscore\.com", r"/careers/(?P<co>[\w-]+)/jobs/(?P<no>[\w-]+)"),
    ("join", r"join\.com", r"/companies/(?P<co>[\w-]+)/(?P<no>\d+)"),
    ("softgarden", r"[a-z0-9-]+\.softgarden\.io", r"/job/(?P<no>\d+)"),
    ("trakstar", r"[a-z0-9-]+\.(?:hire\.trakstar|recruiterbox)\.com", r"/jobs/(?P<no>\w+)"),
    ("homerun", r"[a-z0-9-]+\.homerun\.co", r"/(?P<no>[\w-]{4,})"),
    ("factorial", r"[a-z0-9-]+\.factorialhr\.com", r"/(?:apply|job_posting)/[\w-]*?(?P<no>\d{3,})"),
    ("applicantpro", r"[a-z0-9-]+\.applicantpro\.com", r"/jobs/(?P<no>\d+)"),
    ("applicantstack", r"[a-z0-9-]+\.applicantstack\.com", r"/x/(?:detail|apply)/(?P<no>\w+)"),
    ("hireology", r"careers\.hireology\.com", r"/(?P<co>[\w-]+)/(?P<no>\d+)"),
    ("catsone", r"[a-z0-9-]+\.catsone\.com", r"/careers/.*jobs/(?P<no>\d+)"),
    ("polymer", r"jobs\.polymer\.co", r"/(?P<co>[\w-]+)/(?P<no>\d+)"),
    ("dover", r"app\.dover\.com", r"/apply/(?P<co>[^/]+)/(?P<no>[0-9a-f-]{36})"),
]
_MORE = [(name, re.compile(host), re.compile(path, re.I)) for name, host, path in _MORE]
# Their addresses hold a code for the employer, not his name: it can neither prove nor deny anything.
_CODED = {"comeet", "paylocity", "oracle", "successfactors", "taleo", "ukg"}
# Hosts that only serve the scripts of a system above.
_LOADER_RX = re.compile(r"(?:^|\.)(?:comeet\.com?|greenhouse\.io|lever\.co|ashbyhq\.com|workable\.com|bamboohr\.com|smartrecruiters\.com|recruitee\.com|recruiteecdn\.com|breezy\.hr|"
                        r"teamtailor(?:-cdn)?\.com|icims\.com|jobvite\.com|pinpointhq\.com|personio\.(?:de|com)|applytojob\.com|rippling(?:-ats)?\.com|jobscore\.com|hibob\.com|softgarden\.(?:io|de)|"
                        r"join\.com|homerun\.co|trakstar\.com|recruiterbox\.com|zohorecruit\.(?:com|in|eu)|freshteam\.com)$", re.I)


def _host(url: str) -> str:
    """The host of a plain https address without a user name or a port of its own, else ''."""
    try:
        u = urlsplit(str(url or ""))
        return (u.hostname or "").lower().rstrip(".") if u.scheme == "https" and u.username is None and u.password is None and u.port in (None, 443) else ""
    except ValueError:
        return ""


def frame_of(url: str) -> tuple[str, str, str] | None:
    """(system, employer, number of the job) of an address of a known applicant system; '' = the address does not say. None =
    no known system, or an address that contradicts itself."""
    import ats
    import posting_identity
    host = _host(url)
    if not host:
        return None
    u = urlsplit(url)
    pairs = parse_qsl(u.query, keep_blank_values=True)
    args = {re.sub(r"[\W_]+", "", k).lower(): v.strip() for k, v in pairs}
    if len({k for k, _ in pairs}) != len(pairs) or len(args) != len(pairs):
        return None  # one name with two values: nobody can tell which one counts
    for name, where, path in _MORE:
        if where.fullmatch(host):
            m = path.match(unquote(u.path))
            if not m:
                return None  # unrecognized path on a known embed host must not pass as an empty-id match
            found = m.groupdict()
            co, no = found.get("co", "").lower(), found.get("no", "").lower()
            if co and args.get("companyuid", co).lower() != co or no and args.get("positionuid", no).lower() != no:
                return None
            return name, co or ("" if name in _CODED or "co" in path.groupindex else host.split(".")[0]), no
    kind = ats.detect(url)
    if not kind:
        return None
    decoded_query = urlencode([(k, v) for k, v in pairs])
    where = unquote(u.path) + (f"?{decoded_query}" if decoded_query else "")
    for rx in posting_identity.SHARED_ATS.get(kind, ()):
        if m := re.search(rx, where, re.I):
            return kind, m[1].lower(), m[2].lower()
    known = posting_identity.requisition(url)
    employer = args.get("for", "") if kind in posting_identity.SHARED_ATS else host.split(".")[0]
    return kind, employer.lower(), known[2] if known else ""


def _company_fits(name: str, company: str, page_url: str, tied: bool) -> bool:
    """The employer's name in the form's address. Whole, or as the page's own domain has it. A longer or shorter form of the
    name ("acme-group") is only good when the number of the job proves the rest."""
    import career_apply_browser as cb
    import career_resolve

    def flat(text):
        return re.sub(r"[^a-z0-9]", "", str(text).lower())
    slug_raw = unquote(name).lower()
    slug = cb._TENANT_EXTRA_RX.sub("", slug_raw)
    slug_no_legal = cb._TENANT_EXTRA_RX.sub("", career_resolve._LEGAL_WORD_RX.sub(" ", slug_raw))
    own = {flat(company), flat(career_resolve._LEGAL_WORD_RX.sub(" ", company.lower())), flat(career_resolve._registrable_label(urlsplit(page_url).hostname or ""))} - {""}
    if flat(slug) in own or flat(slug_no_legal) in own:
        return True
    return tied and any(len(x) >= 3 and (x in flat(slug) or flat(slug) in x) for x in own) and len(flat(slug)) >= 3


def _is_the_posting(url: str, job: dict) -> bool:
    """The page is the address of the job itself (a slash, tracking or an anchor more or less), not another page of the site."""
    import career_apply_browser as cb
    import posting_identity

    def parts(address):
        u = urlsplit(cb._strip_tracking(address))
        return u.path.rstrip("/").lower(), sorted((k.lower(), v) for k, v in parse_qsl(u.query, keep_blank_values=True))
    path, asked = parts(url)
    norm_id_keys = {re.sub(r"[\W_]+", "", x) for x in _JOB_ID_KEYS}
    seen_ids: dict[str, set[str]] = {}
    for k, v in asked:
        nk = re.sub(r"[\W_]+", "", k)
        if nk in norm_id_keys:
            seen_ids.setdefault(nk, set()).add(v.strip().lower())
    if any(len(vs) > 1 for vs in seen_ids.values()):
        return False
    for source in (job.get("_verified_origin"), job.get("url")):
        if not source or not cb._same_brand_subdomain(source, url, str(job.get("company") or "")):
            continue
        before, wanted = parts(source)
        if path == before and all(pair in asked for pair in wanted):
            return True
        if path in (f"{before}/apply", f"{before}/application") and all(pair in asked for pair in wanted):
            return True
        number = posting_identity.site_number(source)
        if number and number == posting_identity.site_number(url) and all(pair in asked for pair in wanted):
            return True
    return False


_FRAMES_JS = "() => [...document.querySelectorAll('iframe')].map(f => f.src || f.getAttribute('data-src') || '')"
_HEADS_JS = r"""() => { const one = t => String(t || '').replace(/\s+/g, ' ').trim(), vis = e => !!e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
  return {heads: [...document.querySelectorAll('h1,h2,h3,h4')].filter(vis).map(e => one(e.innerText)).filter(Boolean).slice(0, 60),
    lines: String(document.body ? document.body.innerText : '').split('\n').map(one).filter(t => t && t.length < 120).slice(0, 1500)}; }"""


def _names_this_job(scope, job: dict) -> bool:
    """The exact title stands in the page's own identity (heading, name, job data); or as a heading or a line of its own while
    no other heading or line names another job."""
    import career_apply_browser as cb
    import posting_page
    if cb._exact_title(scope, job):
        return True
    try:
        seen = scope.evaluate(_HEADS_JS)
    except Exception:  # noqa: BLE001 - a page that is still moving proves nothing
        return False
    want = cb._title_keys(job)
    return any(any(cb._title_key(t) in want for t in seen[k]) and not any(posting_page.is_other_title(t, job, True) for t in seen[k]) for k in ("heads", "lines"))


def _names_another(scope, job: dict) -> bool:
    """The form's own heading or job data is the title of another job; another level of the same title counts."""
    import posting_page
    seen = posting_page.read(scope)
    return any(posting_page.is_other_title(t, job, True) for t in [*(str(p.get("title") or "") for p in seen.get("posts") or []), *(seen.get("h1") or [])])


_JOB_ID_KEYS = {"gh_jid", "ashby_jid", "jobid", "job", "positionuid", "position-uid", "req", "reqid", "career_job_req_id", "token", "opportunityid"}


def _page_job_tokens(page_url: str) -> list[str]:
    u = urlsplit(page_url)
    segs = [unquote(p).lower() for p in u.path.split("/") if p]
    qvals = [v.strip().lower() for k, v in parse_qsl(u.query) if re.sub(r"[\W_]+", "", k).lower() in {re.sub(r"[\W_]+", "", x) for x in _JOB_ID_KEYS}]
    return segs + qvals


def destination(job: dict, page, scope, known: tuple | None = None) -> tuple[str, str]:
    """(address of the form without anything private, "") when this frame holds the form of this job, else ("", why not).
    known: what frame_of said when the same frame was accepted before; a later step of the form need not prove it again."""
    import career_apply_browser as cb
    import career_resolve
    company, title = str(job.get("company") or "").strip(), str(job.get("title") or "").strip()
    try:
        what = frame_of(scope.url)
        if what is None:
            return "", "it does not belong to an application system the bot knows"
        if known and (what[0] != known[0] or any(a and b and a != b for a, b in zip(what[1:], known[1:]))):
            return "", "it changed to another job"
        if not title or not company or not _host(page.url) or not career_resolve.owned_registrable_domain(page.url, company):
            return "", "this page is not on the employer's own domain"
        if not _is_the_posting(page.url, job):
            return "", "this page has another address than the job"
        above = scope.parent_frame
        while above is not None and above != page.main_frame:
            if not cb._same_application_origin(page.url, above.url):
                return "", "it stands inside a page of somebody else"
            above = above.parent_frame
        system, employer, number = what
        here = _page_job_tokens(page.url)
        tied = len(number) > 2 and bool(re.search(r"\d", number)) and number in here  # "devops-engineer" is a name, no number
        if not tied and number:  # the page's address holds a number of the same system: then it must be this one
            import posting_identity
            named = posting_identity.requisition(page.url)
            if named and named[0] == system and named[2] != number or system == "comeet" and any(re.fullmatch(_UID, x) and all(re.search(r"\d", y) for y in x.split(".")) for x in here):
                return "", "the page and the form have different job numbers"
        if employer and system not in _CODED and not _company_fits(employer, company, page.url, tied):
            return "", "its address names another company"
        page_parts = urlsplit(page.url)
        page_q = sorted((k.lower(), v) for k, v in parse_qsl(cb._strip_tracking(page.url).split("?", 1)[1] if "?" in cb._strip_tracking(page.url) else ""))
        for key, value in parse_qsl(urlsplit(scope.url).query):
            key = re.sub(r"[\W_]+", "", key).lower()
            if key == "companyname" and not _company_fits(value, company, page.url, False):
                return "", "it names another company"
            if key in ("pageurl", "parenturl", "hosturl", "positionurl"):
                raw_said = unquote(value).strip()
                if raw_said.startswith("//"):
                    raw_said = "https:" + raw_said
                said = urlsplit(raw_said)
                if said.scheme:
                    said_q = sorted((k.lower(), v) for k, v in parse_qsl(cb._strip_tracking(raw_said).split("?", 1)[1] if "?" in cb._strip_tracking(raw_said) else ""))
                    same_path = said.path.rstrip("/") == page_parts.path.rstrip("/")
                    if (not cb._same_brand_subdomain(page.url, said.geturl(), company)
                            or (not same_path and not (len(number) > 2 and number in [p.lower() for p in said.path.split("/")]))
                            or (same_path and any(k in _JOB_ID_KEYS and (k, v) not in page_q for k, v in said_q if any(pk == k for pk, _ in page_q)))):
                        return "", "it was made for another page"
        # The tag in the page must ask for what the frame shows, and no second form of such a system may stand beside it.
        asked = urljoin(scope.parent_frame.url, scope.frame_element().get_attribute("src") or "")
        if frame_of(asked) is None and not cb._same_application_origin(page.url, asked):
            return "", "the page asked for another address"
        others = [f for f in page.frames if f != scope and f != page.main_frame and frame_of(f.url)]
        sources = [x for x in map(frame_of, [asked, *(urljoin(page.url, s) for s in page.evaluate(_FRAMES_JS) if s)]) if x and x[2]]
        if number and any(x[0] == system and (x[2] != number or (x[1] and employer and x[1] != employer)) for x in sources) or any(cb._looks_like_application(cb._collect(f)) for f in others):
            return "", "the page shows forms of several jobs"
        if _names_another(scope, job) or cb._shows_another_job(dict(job), {"submission_attempted": False}, page):
            return "", "it names another job"
        if not known and not tied and not _names_this_job(scope, job) and not _names_this_job(page, job):
            return "", "neither its number nor the exact job title ties it to this job"
    except Exception:  # noqa: BLE001 - a frame that is gone or a broken address can not be checked
        return "", "it could not be checked"
    keep = {"for", "token", "gh_jid", "ashby_jid", "jobid", "job", "company", "career_job_req_id", "opportunityid"} if system != "comeet" else set()
    u = urlsplit(scope.url)
    return u._replace(query=urlencode([(k, v) for k, v in parse_qsl(u.query) if k.lower() in keep]), fragment="").geturl(), ""


# ---------------------------------------------------------------- a form that is announced and not there yet
_BOXES = ("#grnhse_app,#ashby_embed,#whr_embed_hook,#BambooHR,#BambooHR-ATS,#icims_iframe,#icims_content_iframe,#lever-embed,#smartrecruiters-widget,#jv_careersite_iframe_id,"
          ".jv-careersite,.comeet-applyform,[data-teamtailor-widget],[data-recruitee-widget],[data-personio-widget]")
# The marks of a form that draws later: a script tag of a type no browser runs (the loader replaces it), the empty box of a
# known loader, an empty target of the Apply link, and the loader itself (weak: it may only draw a list of jobs).
_SIGNS_JS = r"""([boxes, targets]) => {
  const vis = e => !!e.getClientRects().length && getComputedStyle(e).visibility !== 'hidden';
  const all = (r, out = []) => { for (const e of r.querySelectorAll('*')) { out.push(e); if (e.shadowRoot) all(e.shadowRoot, out); } return out; };
  const empty = e => { const inside = [e, ...all(e), ...(e.shadowRoot ? all(e.shadowRoot) : [])];
    return !inside.some(x => x.matches('input:not([type=hidden]),select,textarea,button,iframe') && vis(x)) && String(e.innerText || '').trim().length < 60; };
  const marks = [...document.querySelectorAll('script[type]')].filter(s => /^[a-z]+(?:-[a-z]+)+$/i.test(s.type) && Object.keys(s.dataset).length);
  const drawn = [...document.querySelectorAll(boxes)].filter(empty);
  const aims = targets.map(t => document.getElementById(t) || document.getElementsByName(t)[0]).filter(e => e && !e.matches('body,html') && empty(e));
  return {marks: marks.length + drawn.length, aims: aims.length, scripts: [...document.scripts].map(s => s.src).filter(Boolean)};
}"""
_NO_FORM_RX = re.compile(r"/(?:social\w*|share|badge|button|refer\w*)(?:[/?]|$)", re.I)
_LITTLE_JS = "() => document.body ? document.body.innerText.trim().length < 60 && !document.querySelector('input:not([type=hidden]),select,textarea,button,a[href]') : true"


def targets_of(page_url: str, cands: list) -> list[str] | None:
    """The places on this page that its Apply links lead to; None when one of them leads anywhere else."""
    out = []
    for b in cands:
        href = str(b.get("href") or "")
        at = urlsplit(urljoin(page_url, href)) if href else None
        if at is None or b.get("data_urls") or not at.fragment or at.fragment.startswith(("/", "!")) or urlsplit(page_url)._replace(fragment="") != at._replace(fragment=""):
            return None
        out.append(unquote(at.fragment))
    return out


def announced(page, targets=(), pressed: bool = False) -> str:
    """"strong": a form is announced on this page and is not there yet. "weak": only a loader of such a form. "" = nothing.
    targets: where its Apply links lead to on this page. An empty one alone may only open when the link is pressed."""
    try:
        seen = page.evaluate(_SIGNS_JS, [_BOXES, list(targets)])
    except Exception:  # noqa: BLE001 - the page is moving: look again
        return "weak"
    if not isinstance(seen, dict):
        return ""
    for frame in getattr(page, "frames", ()):
        if frame == page.main_frame or _NO_FORM_RX.search(urlsplit(frame.url).path):
            continue
        try:
            if frame_of(frame.url) and frame.evaluate(_LITTLE_JS):
                return "strong"
        except Exception:  # noqa: BLE001 - it is loading right now
            continue
    loader = not _LOADER_RX.search(_host(page.url)) and any(_LOADER_RX.search(_host(s)) for s in seen.get("scripts") or [])
    if seen.get("marks") or seen.get("aims") and (pressed or loader):
        return "strong"
    return "weak" if loader else ""


def loader_failed(page, traffic) -> bool:
    """A script of a known application system did not arrive."""
    for request, status in list(getattr(traffic, "status", {}).items()):
        try:
            if (status == 0 or status >= 400) and request.resource_type == "script" and _LOADER_RX.search(_host(request.url)):
                return True
        except Exception:  # noqa: BLE001
            continue
    return False


def not_loaded(res: dict, seconds: float) -> None:
    res.update(status="error", reason_code="form_not_loaded",
               reason=f"The employer's page opened, but its application form did not load within {max(1, round(seconds))} seconds. Nothing was sent. It is tried again later.")
